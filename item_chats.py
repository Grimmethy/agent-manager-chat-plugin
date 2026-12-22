"""Each Feature Forge entry's own Developer chat (FF-1).

find_or_create(entry_slug, title, text) returns the chat linked to the entry, creating it on
the first call. archive(entry_slug) ends that chat. Nothing is deleted: an archived chat stays
on disk with status "ended" and can be restored later.

The link lives in the chat's own session file (field "itemSlug"), so there is no second index
to drift. A chat that is mid-turn cannot be archived safely; the archive is recorded as
pending and applied by the next call for that slug, once the turn has ended. Nothing here
polls or runs a timer.

Events (created, archive_deferred, archived, archive_dismissed) are kept in the chat's session
file; an archive for an entry with no chat is kept in a history file beside the sessions.
"""
import json
import threading
from pathlib import Path

import chat_sessions

PROFESSION = "developer"
PROVIDER = chat_sessions.PROVIDER_LOCAL
SLUG_FIELD = "itemSlug"
PENDING_FIELD = "pendingArchive"
EVENTS_FIELD = "itemChatEvents"
HISTORY_NAME = "item-chat-events.jsonl"

_lock = threading.Lock()


class ItemChatError(RuntimeError):
    """The chat store could not be read safely. Nothing was written."""


def _storage(storage_dir):
    if storage_dir is None:
        raise ValueError("item_chats needs storage_dir (the chat store directory)")
    return Path(storage_dir)


def _check_slug(entry_slug):
    if not isinstance(entry_slug, str) or not entry_slug.strip():
        raise ValueError(f"entry slug must be a non-empty string: {entry_slug!r}")
    return entry_slug.strip()


def _linked_sessions(storage, slug):
    """Every session file linked to this slug. A corrupt session file is an error, not a skip:
    skipping it could hide the chat that already exists and create a second one."""
    chat_sessions._migrate_legacy_store(storage)
    directory = chat_sessions.sessions_dir(storage)
    if not directory.is_dir():
        return []
    linked = []
    for path in sorted(directory.glob("*.json")):
        try:
            session = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ItemChatError(f"chat session file unreadable: {path.name}: {e}") from e
        if isinstance(session, dict) and session.get(SLUG_FIELD) == slug:
            linked.append(session)
    return linked


def _earliest(sessions):
    return min(sessions, key=lambda s: (s.get("startedAt") or "", s["id"]))


def _log(session, event, reason=None):
    entry = {"event": event, "at": chat_sessions._now_iso()}
    if reason:
        entry["reason"] = reason
    session.setdefault(EVENTS_FIELD, []).append(entry)


def _history(storage, event):
    directory = chat_sessions.sessions_dir(storage)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(directory / HISTORY_NAME, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def _create(storage, slug, title, text, roots):
    session = chat_sessions._new_session(
        [str(r) for r in roots] if roots else [str(storage)], None, PROVIDER, None, None)
    session[SLUG_FIELD] = slug
    session["profession"] = PROFESSION
    session["transcript"].append({
        "role": "user",
        "text": f"Feature Forge entry: {title or ''}\n\n{text or ''}".rstrip(),
        "timestamp": chat_sessions._now_iso(),
        "itemContext": True,
    })
    chat_sessions._touch(session)
    _log(session, "created")
    chat_sessions._write_session(storage, session)
    chat_sessions.set_edits(storage, session["id"], False)  # Edits off
    return chat_sessions._read_session(storage, session["id"])


def _archive_now(storage, session, reason):
    sid = session["id"]
    chat_sessions.end_session(storage, sid)  # ends the chat; never deletes it
    current = chat_sessions._read_session(storage, sid)
    if current is None:
        raise ItemChatError(f"chat session file vanished during archive: {sid}")
    current.pop(PENDING_FIELD, None)
    _log(current, "archived", reason)
    chat_sessions._write_session(storage, current)
    return current


def find_or_create(entry_slug, title, text, *, storage_dir=None, roots=None):
    """The Developer chat for this entry: the existing one, or a new one on the first call.
    Returns the session dict. An archive that was deferred while a turn ran is applied here
    once that turn has ended."""
    slug = _check_slug(entry_slug)
    storage = _storage(storage_dir)
    with _lock:
        linked = _linked_sessions(storage, slug)
        if not linked:
            return _create(storage, slug, title, text, roots)
        session = _earliest(linked)
        if (session.get(PENDING_FIELD) and session.get("status") == "active"
                and not chat_sessions.is_busy(session["id"])):
            _archive_now(storage, session, "deferred_archive_applied")
            session = chat_sessions._read_session(storage, session["id"])
        return session


def archive(entry_slug, *, storage_dir=None):
    """Archives the chat linked to this entry (ends it, never deletes it).
    While a turn of that chat is running the archive is recorded as pending and returned as
    'deferred'; the next call for the slug applies it. An entry with no chat is recorded in
    the history file and returned as 'dismissed'."""
    slug = _check_slug(entry_slug)
    storage = _storage(storage_dir)
    with _lock:
        linked = _linked_sessions(storage, slug)
        if not linked:
            _history(storage, {"event": "archive_dismissed", "reason": "no_link",
                               "slug": slug, "at": chat_sessions._now_iso()})
            return {"status": "dismissed", "reason": "no_link"}
        session = _earliest(linked)
        sid = session["id"]
        if session.get("status") != "active" and not session.get(PENDING_FIELD):
            return {"status": "already_archived", "chatId": sid}
        if chat_sessions.is_busy(sid):
            session[PENDING_FIELD] = True
            _log(session, "archive_deferred", "turn_running")
            chat_sessions._write_session(storage, session)
            return {"status": "deferred", "chatId": sid}
        _archive_now(storage, session, "archive_requested")
        return {"status": "archived", "chatId": sid}
