"""Questions a chat sends up the chain, and the answers coming back (question_link.py holds the rules).

The answer route is for agent-manager's question store alone. It asks for a header the dashboard's plugin proxy never forwards, so a page
opened through the dashboard cannot post an answer in the owner's or a manager's name.
"""
import json

from flask import Blueprint, Response, jsonify, request, stream_with_context

import chat_sessions
import item_chats
import question_ask
import question_link

questions_bp = Blueprint("questions-bp", __name__)

DELIVERY_HEADER = "X-Question-Delivery"
KEEPALIVE_S = 20   # a quiet stream writes this often, so a page that went away is noticed and its thread freed


def _storage():
    from app import CHAT_STORAGE_DIR
    return CHAT_STORAGE_DIR


def _active(chat_id):
    session = chat_sessions.get_session(_storage(), chat_id)
    return session if session and session.get("status") == "active" else None


def _holder(session):
    """The holder a developer chat's questions are filed under: 'developer', or 'developer:<slug>' for an item chat."""
    slug = session.get(item_chats.SLUG_FIELD) or ""
    return f"{item_chats.PROFESSION}:{slug}" if slug else item_chats.PROFESSION


def _error(message, code):
    return jsonify({"ok": False, "error": message}), code


@questions_bp.route("/api/chat/<session_id>/ask", methods=["POST"])
def api_chat_ask(session_id):
    """The "Ask my manager" button. Body {"question": text}. 502 when the dashboard does not take it: the text is kept."""
    data = request.get_json(silent=True) or {}
    text = data.get("question")
    text = text.strip() if isinstance(text, str) else ""
    if not text:
        return _error("Type the question first.", 400)
    session = _active(session_id)
    if session is None:
        return _error("Session not found or no longer active", 404)
    row, send_it = question_link.record(_storage(), session_id, text)
    if send_it:
        row = question_link.file(_storage(), session, row)
    if row["state"] == "not_sent":
        return jsonify({"ok": False, "error": "Question not sent: " + row["error"], "question": row}), 502
    return jsonify({"ok": True, "question": row})


@questions_bp.route("/api/chat/<session_id>/questions", methods=["GET"])
def api_chat_questions(session_id):
    """What this chat asked and is still waiting for, on whom. With ?opened=1 (a screen that just opened the chat) an answer that could
    not be put in the chat is tried again. A refresh caused by an event must not retry: the retry's own failure is an event."""
    session = _active(session_id)
    if session is None:
        return _error("Session not found or no longer active", 404)
    note = question_link.refresh_holders(_storage(), session_id)
    if request.args.get("opened") == "1":
        question_link.deliver(_storage(), session_id)
    # An answer already in the transcript is not waited for, also while the reply to it still runs.
    session = _active(session_id) or session
    placed = {(t.get("answer") or {}).get("questionId") for t in session.get("transcript") or []}
    rows = [r for r in question_link.entries(_storage(), session_id) if r["state"] != "delivered" and not (r["id"] and r["id"] in placed)]
    to_answer, to_answer_unavailable = question_link.to_answer(session, _holder(session))
    return jsonify({"ok": True, "questions": rows, "note": note, "busy": question_link.replying(session_id),
                    "turns": len(session.get("transcript") or []), "toAnswer": to_answer,
                    "toAnswerUnavailable": to_answer_unavailable})


@questions_bp.route("/api/chat/<session_id>/answer", methods=["POST"])
def api_chat_answer(session_id):
    """An answer from the question store. Body {questionId, title, by, answer}. 410 when the chat is closed."""
    if request.headers.get(DELIVERY_HEADER) != "1":
        return _error("Only the question store delivers answers.", 403)
    data = request.get_json(silent=True) or {}
    fields = {k: data.get(k) for k in ("questionId", "title", "by", "answer")}
    if not all(isinstance(v, str) and v.strip() for v in fields.values()):
        return _error("questionId, title, by and answer are required", 400)
    if _active(session_id) is None:
        return _error("That chat is closed.", 410)
    result = question_link.receive(_storage(), session_id, fields["questionId"], fields["title"], fields["by"], fields["answer"])
    question_link.deliver(_storage(), session_id)
    return jsonify({"ok": True, "result": result}), 202


def _held_session(session_id):
    """(session, None) for an active developer chat, else (None, the refusal)."""
    session = _active(session_id)
    if session is None:
        return None, _error("Session not found or no longer active", 404)
    if session.get("profession") != item_chats.PROFESSION:
        return None, _error("Only a developer chat holds questions.", 403)
    return session, None


def _held_check(session, question_id):
    """None when this chat holds the question, else the refusal. Reads the dashboard's question list (question_link.to_answer); no role route is called."""
    rows, unavailable = question_link.to_answer(session, _holder(session))
    if unavailable:
        return _error("The dashboard could not be reached.", 502)
    if question_id not in {r.get("id") for r in rows}:
        return _error("This chat does not hold that question.", 409)
    return None


def _held_refused(e):
    """A dashboard refusal (403 or 409) comes back as 409 with its reason; any other failure as 502."""
    return _error(e.reason, 409 if e.status in (403, 409) else 502)


@questions_bp.route("/api/chat/<session_id>/held/<question_id>/answer", methods=["POST"])
def api_chat_held_answer(session_id, question_id):
    """Answers a question this developer chat holds. Body {text} only: profession, slug, chat id and holder come from the stored session."""
    session, refusal = _held_session(session_id)
    if refusal is not None:
        return refusal
    data = request.get_json(silent=True) or {}
    text = data.get("text")
    text = text.strip() if isinstance(text, str) else ""
    if not text:
        return _error("Type the answer first.", 400)
    refusal = _held_check(session, question_id)
    if refusal is not None:
        return refusal
    try:
        reply = question_ask.answer_held(question_id, session, text)
    except question_ask.QuestionNotSent as e:
        return _held_refused(e)
    question_link.notify(session_id)
    return jsonify({"ok": True, "state": str(reply.get("state", ""))})


@questions_bp.route("/api/chat/<session_id>/held/<question_id>/pass-up", methods=["POST"])
def api_chat_held_pass_up(session_id, question_id):
    """Passes up a question this developer chat holds. No body is read."""
    session, refusal = _held_session(session_id)
    if refusal is not None:
        return refusal
    refusal = _held_check(session, question_id)
    if refusal is not None:
        return refusal
    try:
        reply = question_ask.pass_up_held(question_id, session)
    except question_ask.QuestionNotSent as e:
        return _held_refused(e)
    question_link.notify(session_id)
    return jsonify({"ok": True, "state": str(reply.get("state", ""))})


def events(since: int = 0, keepalive_s: float = KEEPALIVE_S):
    """One frame at once, then one per change. The comment in between lets a closed page be noticed."""
    version, changed = question_link.wait_for_change(since, 0)
    # poll-ok: nothing is polled; the thread sleeps on a condition that a change signals, and wakes on the timeout only to write a keepalive
    while True:
        yield f"data: {json.dumps({'chats': changed})}\n\n"
        since = version
        version, changed = question_link.wait_for_change(since, keepalive_s)
        while version == since:
            yield ": waiting\n\n"
            version, changed = question_link.wait_for_change(since, keepalive_s)


@questions_bp.route("/api/chat/question-events", methods=["GET"])
def api_chat_question_events():
    """Server-sent events naming the chats whose questions or answer turns changed, so an open page need not ask again and again."""
    return Response(stream_with_context(events()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
