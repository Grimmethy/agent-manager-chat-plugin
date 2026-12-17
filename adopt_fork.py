"""Adopt a listed terminal session into a new chat by FORK (adopt entry FF-1, chat plugin side, no UI).

plan_fork(source_id, source_host, listed, new_session_id, profession=None) is pure: it reads nothing, starts nothing and signals
nothing. `listed` is the rows of GET /api/chat/terminal-sessions (each has 'id' and 'host'). The plan says what the caller starts:
the claude command line arguments `--resume <source id> --fork-session`, which continue the conversation under a NEW session id,
so the terminal session is never touched: copy_of_source is False, touches_source is False, and the plan holds no signal, no
input to the source and no file of the source. A refusal is returned as data {ok: False, refusal: <code>, text: <words for the row>}.
"""
import re

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _refuse(code, text):
    return {"ok": False, "refusal": code, "text": text}


def plan_fork(source_id, source_host, listed, new_session_id, profession=None):
    if not isinstance(source_id, str) or not _ID_RE.match(source_id):
        return _refuse("bad-source-id", "That terminal session id is not valid, so it was not adopted.")
    if not isinstance(source_host, str) or not source_host.strip():
        return _refuse("bad-host", "No host was named for that terminal session, so it was not adopted.")
    if not isinstance(new_session_id, str) or not _ID_RE.match(new_session_id):
        return _refuse("bad-new-id", "The new chat's session id is not valid, so nothing was forked.")
    if new_session_id == source_id:
        return _refuse("same-id", "The new chat must have its own session id, never the terminal session's.")
    if profession is not None and (not isinstance(profession, str) or not _ID_RE.match(profession)):
        return _refuse("bad-profession", "That profession is not valid, so nothing was forked.")
    rows = listed if isinstance(listed, list) else []
    if not any(isinstance(r, dict) and r.get("id") == source_id and r.get("host") == source_host for r in rows):
        return _refuse("not-listed", "That terminal session is not in the list on %s, so it was not adopted. The terminal is unchanged." % source_host)
    return {
        "ok": True,
        "source": {"id": source_id, "host": source_host},
        "new_session_id": new_session_id,
        "resume_from": source_id,
        "args": ["--resume", source_id, "--fork-session"],
        "profession": profession,
        "copy_of_source": False,
        "touches_source": False,
    }
