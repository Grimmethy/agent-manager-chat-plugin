"""A chat raises a question up the chain (Feature Forge 'Questions and work go up a chain...', owner 2026-12-20).

parse() finds the lines a model's reply marked as questions, send() files one on the dashboard's question route, and INSTRUCTION is what
tells a model how to write such a line. question_link.py keeps what each chat asked and brings the answer back.
"""
import re

import internal_api_client
import manager_link

MARKER = "QUESTION-UP:"
INSTRUCTION = (
    "Asking your manager: if you cannot go on without a decision or a fact that you do not have and cannot look up, end your reply with "
    "one line that starts QUESTION-UP: followed by the whole question, written so that someone who has not read this chat understands "
    "it. One question per line. Only for a real blocker: keep doing the work that does not depend on it, and never guess the answer. Do "
    "not start a line that way for any other reason. The answer comes back into this chat later."
)
TIMEOUT_S = 10      # work-chain item FF-11: a dashboard that does not answer is shown as "Question not sent" by 10 seconds
TITLE_CHARS = 80    # one line of a card on the 375 px waiting questions page

# The marker at the start of a line, allowing the list and bold marks a model puts around it.
_LINE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?QUESTION-UP:(?:\*\*)?[ \t]*(.*?)\s*$", re.IGNORECASE)


class QuestionNotSent(RuntimeError):
    """A question that did not reach the dashboard, or a role route that refused it.

    status: the HTTP status the dashboard answered with, or None when it could not be reached.
    reason: the text the chat is shown.
    """

    def __init__(self, message, status=None, reason=None):
        super().__init__(message)
        self.status = status
        self.reason = reason or message


def applies(session: dict) -> bool:
    """Is this chat told how to ask? A chat with a profession that does work, that is not a read-only session."""
    return session.get("profession") not in (None, "", "conversational") and not session.get("readOnly")


def parse(reply: str) -> list:
    """The marked questions in a reply, in order. Lines inside a fenced code block are quotations, not questions."""
    found, fenced = [], False
    for line in (reply or "").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        match = None if fenced else _LINE.match(line)
        if match and match.group(1) and match.group(1) not in found:
            found.append(match.group(1))
    return found


def title_of(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= TITLE_CHARS else one_line[:TITLE_CHARS - 1] + "\u2026"


def send(chat_id: str, profession: str, text: str, context: str = "") -> dict:
    """Files the question as the chat's profession. Returns {"id", "holder"}; raises QuestionNotSent."""
    if not manager_link.connected(chat_id):
        # A cut-off chat files nothing: the question stays in the chat as not_sent, with its text kept.
        raise QuestionNotSent("chat is cut off from its manager; question kept in this chat")
    body = text if not context else f"{text}\n\nThe last thing this chat was asked:\n{context}"
    try:
        response = internal_api_client._request(
            "POST", f"{internal_api_client.CORE_DASHBOARD_URL}/api/questions", timeout=TIMEOUT_S,
            json={"fromRole": profession or "conversational", "chatId": chat_id, "title": title_of(text), "body": body})
        reply = response.json()
        return {"id": str(reply["id"]), "holder": str(reply["holder"])}
    except (internal_api_client.InternalApiError, ValueError, KeyError, TypeError) as e:
        raise QuestionNotSent(str(e)) from e


def _capture(seen: list):
    """A response hook: keeps the response, so a refusal's body can be read after _request has raised on its status."""
    def hook(response, *args, **kwargs):
        seen.append(response)
        return None
    return hook


def _refusal_reason(response) -> str:
    """The dashboard's own 'reason' text, or the status alone. The raw body is never passed on."""
    try:
        reason = response.json().get("reason")
    except (ValueError, AttributeError):
        reason = None
    if isinstance(reason, str) and reason.strip():
        return reason.strip()
    return f"Dashboard refused (HTTP {response.status_code})"


def _role_route(route: str, question_id: str, session: dict, body: dict) -> dict:
    """POSTs to a dashboard role route with the session's own identity. Returns the reply object; raises QuestionNotSent."""
    import item_chats  # local import: chat_sessions imports question_ask, so a module-level import here is circular
    seen = []
    try:
        response = internal_api_client._request(
            "POST", f"{internal_api_client.CORE_DASHBOARD_URL}/api/questions/{question_id}/{route}",
            headers=internal_api_client._headers(), timeout=TIMEOUT_S,
            json={"profession": item_chats.PROFESSION, "itemSlug": session.get(item_chats.SLUG_FIELD) or "",
                  "chatId": session["id"], **body},
            hooks={"response": [_capture(seen)]})
        reply = internal_api_client._json_body(response)
        if not isinstance(reply, dict):
            raise ValueError("the reply is not an object")
        return reply
    except (internal_api_client.InternalApiError, ValueError, KeyError, TypeError) as e:
        status = seen[-1].status_code if seen else None
        if status is not None and status >= 400:
            raise QuestionNotSent(f"{route} refused (HTTP {status})", status=status,
                                  reason=_refusal_reason(seen[-1])) from e
        if status is not None:
            raise QuestionNotSent(f"{route} answered HTTP {status} in an unexpected form", status=status,
                                  reason="The dashboard answered in an unexpected form.") from e
        raise QuestionNotSent(str(e), reason="The dashboard could not be reached.") from e


def answer_held(question_id: str, session: dict, text: str) -> dict:
    """Answers a question this chat holds, through the dashboard's role-answer route. Raises QuestionNotSent when refused or not sent."""
    return _role_route("role-answer", question_id, session, {"text": text})


def pass_up_held(question_id: str, session: dict) -> dict:
    """Passes up a question this chat holds, through the dashboard's role-pass-up route. Raises QuestionNotSent when refused or not sent."""
    return _role_route("role-pass-up", question_id, session, {})


def open_questions() -> list:
    """The dashboard's waiting questions (who holds each now, since when). Raises QuestionNotSent when it cannot be read."""
    try:
        response = internal_api_client._request("GET", f"{internal_api_client.CORE_DASHBOARD_URL}/api/questions", timeout=3)
        return list(response.json()["questions"])
    except (internal_api_client.InternalApiError, ValueError, KeyError, TypeError) as e:
        raise QuestionNotSent(str(e)) from e
