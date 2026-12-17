"""Restore plan (chat-restore entry FF-2, chat plugin side, no UI): what comes back after a restart.

build_plan(storage_dir) READS the saved layout (sidebar_state.load_flags), the session index (session_index.list_rows) and each open
chat's own session file, and returns the plan as data. It starts nothing, stops nothing, writes nothing and calls no host: a chat that
was running continues from its saved session when the session host is asked to resume it, which is a separate step.

A chat is open when its index row is live and its state is 'active'. For each open chat the plan carries its slot, profession and
toggles as saved in its session file (edits is false when the key is absent; premium, critical, browser and cloud are None until a
session records them; slot and profession are None until they are wired). Failure states are data:
  - a chat whose session file is missing or unreadable is listed in couldNotRestore with the reason and, when its file is in the
    archive, inArchive true (the Open archive link); the other chats still restore;
  - an unreadable layout gives the default flags and the layout's warning.
Until the layout records one, active is the open chat used most recently and the others are minis (layout.source says which rule gave it).
"""
import json
from pathlib import Path

import session_index
import sidebar_state
from chat_sessions import SESSIONS_DIRNAME

TOGGLES = ("edits", "premium", "critical", "browser", "cloud")


def _read_session_file(storage_dir, session_id):
    path = Path(storage_dir) / SESSIONS_DIRNAME / (session_id + ".json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, "the session file is missing"
    except (OSError, ValueError) as exc:
        return None, "the session file cannot be read (%s)" % exc.__class__.__name__
    if not isinstance(data, dict) or data.get("id") != session_id:
        return None, "the session file does not hold this session"
    return data, None


def _toggles(session):
    out = {"edits": bool(session.get("edits"))}
    for key in TOGGLES[1:]:
        out[key] = session.get(key)
    return out


def build_plan(storage_dir):
    loaded = sidebar_state.load_flags(storage_dir)
    rows = [r for r in session_index.list_rows(storage_dir, archived=False) if r.get("state") == "active"]
    chats, missing = [], []
    for row in rows:
        session, reason = _read_session_file(storage_dir, row["id"])
        if session is None:
            missing.append({"id": row["id"], "title": row.get("title"), "reason": reason,
                            "inArchive": session_index.archived_path(storage_dir, row["id"]) is not None})
            continue
        chats.append({
            "id": row["id"], "title": row.get("title"), "time": row.get("time"),
            "slot": session.get("slot"), "profession": session.get("profession"),
            "toggles": _toggles(session), "mini": False,
        })
    chats.sort(key=lambda c: (c["slot"] is None, c["slot"] if isinstance(c["slot"], int) else 0))
    active = None
    if chats:
        active = max(chats, key=lambda c: c["time"] or "")["id"]
    for c in chats:
        c["mini"] = c["id"] != active
    shown = sidebar_state.chats_shown(chats, loaded["flags"])
    return {
        "layout": {"flags": loaded["flags"], "source": loaded["source"], "warning": loaded["warning"],
                   "active": active, "activeRule": "most recently used open chat", "shown": shown["shown"], "hidden": shown["hidden"]},
        "chats": chats,
        "couldNotRestore": missing,
        "startsNothing": True,
    }
