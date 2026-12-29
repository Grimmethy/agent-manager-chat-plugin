"""When a cut-off chat is connected again, the manager gets a note of what was said while it was cut off (Feature Forge FF-21).

summary() picks the owner and reply turns written at or after the cut-off time, one short line each. post() files them as one note on
the dashboard's question route, for the manager to open the chat. If the post fails, the lines are kept in a pending file in the links
folder and sent with the next reconnect; a sent file moves to the archive folder and is never deleted. Each decision not to post is a
line in summary-ledger.jsonl. Nothing here polls or runs on a timer: on_reconnect() is called from the PATCH route on a cut-off to
connected change.
"""
import json
import os
import sys
import tempfile
import time

import internal_api_client
import manager_link
import question_ask

TITLE = "Chat connected again: summary for the manager"
HEADER = "This chat is connected again. What was said while it was cut off:"
ARCHIVE_DIRNAME = "archive"
LEDGER_NAME = "summary-ledger.jsonl"
SKIP_FLAGS = ("marker", "pending", "error")


def _warn(chat_id, reason):
    print(f"manager_summary: chat {chat_id}: {reason}", file=sys.stderr)


def _ledger(storage_dir, chat_id, reason, **extra):
    """One line per decision not to post, so a wrongly dropped case can be found."""
    try:
        folder = manager_link.links_dir(storage_dir)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        entry = {"chatId": chat_id, "reason": reason,
                 "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **extra}
        with open(folder / LEDGER_NAME, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as e:
        _warn(chat_id, f"ledger not written ({e})")


def summary(session, since) -> dict:
    """Owner and reply turns with timestamp >= since, one line each. Returns {"lines": [...], "noTimestamp": count}."""
    lines, no_time = [], 0
    for row in (session or {}).get("transcript") or []:
        if not isinstance(row, dict) or row.get("role") not in ("user", "assistant"):
            continue
        if any(row.get(flag) for flag in SKIP_FLAGS):
            continue
        stamp = row.get("timestamp")
        if not isinstance(stamp, str) or not stamp:
            no_time += 1
            continue
        if stamp < since:
            continue
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        who = "Owner" if row["role"] == "user" else "Reply"
        answer = row.get("answer")
        if row["role"] == "user" and isinstance(answer, dict):  # it came from another chat or role (question_link.py), not from the owner
            who, text = f"Answer from {answer.get('who') or 'another chat'}", str(answer.get("text") or text)
        lines.append(f"{who}: {question_ask.title_of(text)}")
    return {"lines": lines, "noTimestamp": no_time}


def told_for(chat_id, storage_dir=None) -> bool:
    """True when no summary is waiting for the manager. The toggle shows 'Manager not told' otherwise."""
    return not manager_link.pending_path(chat_id, storage_dir).exists()


def _pending_lines(chat_id, storage_dir):
    """The lines of the waiting summary: [] when none, None when the file cannot be read (it is left in place)."""
    path = manager_link.pending_path(chat_id, storage_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as e:
        _warn(chat_id, f"pending summary cannot be read ({e}); not sent")
        _ledger(storage_dir, chat_id, "unreadable_pending")
        return None
    try:
        lines = json.loads(raw)["lines"]
        if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
            raise ValueError("lines is not a list of text")
    except (ValueError, KeyError, TypeError) as e:
        _warn(chat_id, f"pending summary is not valid ({e}); not sent")
        _ledger(storage_dir, chat_id, "unreadable_pending")
        return None
    return lines


def _write_pending(chat_id, storage_dir, payload):
    """Saves the summary atomically (the same write pattern as manager_link.set_connected)."""
    target = manager_link.pending_path(chat_id, storage_dir)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".pending.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _archive_pending(chat_id, storage_dir) -> bool:
    """Moves a sent pending file to the archive folder. True when none was waiting or it was moved. Never deletes it."""
    src = manager_link.pending_path(chat_id, storage_dir)
    if not src.exists():
        return True
    try:
        dest_dir = manager_link.links_dir(storage_dir) / ARCHIVE_DIRNAME
        dest_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.replace(src, dest_dir / f"{chat_id}.{time.time_ns()}.json")
        return True
    except OSError as e:
        _warn(chat_id, f"sent summary could not be archived; kept as pending ({e})")
        return False


def post(payload) -> bool:
    """One POST to the dashboard's question route, with the question_ask timeout and no retry. True when it was filed."""
    try:
        internal_api_client._request(
            "POST", f"{internal_api_client.CORE_DASHBOARD_URL}/api/questions", timeout=question_ask.TIMEOUT_S,
            json={"fromRole": payload["fromRole"], "chatId": payload["chatId"], "title": TITLE,
                  "body": "\n".join([HEADER, *payload["lines"]])})
        return True
    except (internal_api_client.InternalApiError, KeyError, TypeError) as e:
        _warn(payload.get("chatId"), f"summary not posted ({e})")
        return False


def on_reconnect(chat_id, since, session, storage_dir=None) -> bool:
    """Called on a cut-off to connected change. Returns told: True when the manager has the summary or none was due."""
    session = session or {}
    if since is None:
        _warn(chat_id, "changedAt unreadable; no summary sent")
        _ledger(storage_dir, chat_id, "unreadable_changed_at")
        return told_for(chat_id, storage_dir)
    found = summary(session, since)
    if found["noTimestamp"]:
        _ledger(storage_dir, chat_id, "no_timestamp", count=found["noTimestamp"])
    prior = _pending_lines(chat_id, storage_dir)
    if prior is None:
        return False
    lines = prior + found["lines"]
    if not lines:
        _ledger(storage_dir, chat_id, "nothing_to_send")
        return True
    payload = {"chatId": chat_id, "fromRole": session.get("profession") or "conversational", "lines": lines}
    if post(payload):
        return _archive_pending(chat_id, storage_dir)
    try:
        _write_pending(chat_id, storage_dir, payload)
    except OSError as e:
        _warn(chat_id, f"pending summary not kept ({e})")
    _ledger(storage_dir, chat_id, "post_failed", lines=len(lines))
    return False
