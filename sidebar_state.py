"""Sidebar state for the dashboard's chat controls (dashboard-sidebar entry FF-1, chat plugin side, no UI).

Three controls live on the dashboard host page: show or hide all chats, show or hide the mini chats, and Stop all. This module is
their state, as pure functions plus one small saved file <storage>/chat-layout.json:
    {"version": 1, "showAllChats": bool, "showMinis": bool}
Both flags default to true (shown). An unreadable or invalid file gives the defaults and a warning, never an error, and a bad update
is refused as data without touching the file. `rows` are session rows as chat_sessions.list_sessions returns them ('id', 'status',
'busy'; a row may also carry 'mini': true once the layout work records it).
stop_all_list only LISTS the chats a Stop all would stop (the running ones: status active and busy); it stops nothing, signals
nothing and writes nothing. still_running names the ones that are still running after a Stop all, for an End button each.
"""
import json
import os
import tempfile
from pathlib import Path

FILE_NAME = "chat-layout.json"
FLAGS = ("showAllChats", "showMinis")


def _defaults():
    return {"showAllChats": True, "showMinis": True}


def load_flags(storage_dir):
    """{'flags': {...}, 'source': 'saved'|'default', 'warning': str|None}."""
    path = Path(storage_dir) / FILE_NAME
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"flags": _defaults(), "source": "default", "warning": None}
    except OSError as exc:
        return {"flags": _defaults(), "source": "default", "warning": "the saved layout could not be read (%s); showing the defaults" % exc.__class__.__name__}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not all(isinstance(data.get(k), bool) for k in FLAGS):
            raise ValueError("flags are not both true or false")
    except ValueError:
        return {"flags": _defaults(), "source": "default", "warning": "the saved layout is not valid; showing the defaults"}
    return {"flags": {k: data[k] for k in FLAGS}, "source": "saved", "warning": None}


def save_flags(storage_dir, updates):
    """Change one or both flags. Returns {'ok': True, 'flags': ...} or {'ok': False, 'reason': ...}; a refusal writes nothing."""
    if not isinstance(updates, dict) or not updates:
        return {"ok": False, "reason": "give showAllChats and/or showMinis"}
    unknown = sorted(str(k) for k in updates if k not in FLAGS)
    if unknown:
        return {"ok": False, "reason": "unknown setting: " + ", ".join(unknown)}
    if not all(isinstance(v, bool) for v in updates.values()):
        return {"ok": False, "reason": "each setting must be true or false"}
    flags = load_flags(storage_dir)["flags"]
    flags.update(updates)
    folder = Path(storage_dir)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".chat-layout.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"version": 1, **flags}, fh)
            os.replace(tmp, folder / FILE_NAME)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError as exc:
        return {"ok": False, "reason": "the layout could not be saved, the last state is kept (%s)" % exc.__class__.__name__}
    return {"ok": True, "flags": flags}


def _rows(rows):
    return [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and isinstance(r.get("id"), str)]


def chats_shown(rows, flags):
    """{'shown': [ids], 'hidden': [ids]} in the order given. Hide all hides every chat; hide minis hides the rows marked mini."""
    shown, hidden = [], []
    for r in _rows(rows):
        hide = (not flags.get("showAllChats", True)) or (r.get("mini") is True and not flags.get("showMinis", True))
        (hidden if hide else shown).append(r["id"])
    return {"shown": shown, "hidden": hidden}


def _running(r):
    return r.get("status") == "active" and r.get("busy") is True


def stop_all_list(rows):
    """The chats a Stop all would stop. Lists only; stops nothing."""
    ids = [r["id"] for r in _rows(rows) if _running(r)]
    return {"toStop": ids, "count": len(ids), "stopsNothing": True}


def still_running(stopped_ids, rows):
    """Of the ids a Stop all was asked to stop, those still running in `rows` (each gets an End button)."""
    wanted = set(stopped_ids or [])
    return [r["id"] for r in _rows(rows) if r["id"] in wanted and _running(r)]
