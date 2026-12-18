"""Session index and archive (chat-restore entry FF-1, chat plugin side, no UI).

The index file <storage>/sessions-index.json holds one small row per session so a list never has to open every session file:
    {"version": 1, "rows": {id: {id, title, profession, slot, state, time, archived, archivedAt}}, "stubs": [{file, reason}]}
`state` is the session's own status, `time` its lastActivityAt or startedAt; profession and slot stay None until sessions carry them.

archive_session MOVES one session file into <storage>/sessions-archive/ and marks its index row archived. It never deletes: it
refuses an unsafe id, a symlink, a path that resolves outside the storage folder and a destination that already exists, and it
returns the reason as data; when the move fails the file stays where it was and the row stays live. An archived session is still
listed (list_rows(archived=True), with an optional text search) and its file can be opened with archived_path. No age limit is
decided here: finished_ids names the sessions that are not active, and the caller chooses which to archive.
"""
import json
import os
import re
import tempfile
from pathlib import Path

from chat_sessions import SESSIONS_DIRNAME

INDEX_NAME = "sessions-index.json"
ARCHIVE_DIRNAME = "sessions-archive"
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _paths(storage_dir):
    storage = Path(storage_dir)
    return storage / INDEX_NAME, storage / SESSIONS_DIRNAME, storage / ARCHIVE_DIRNAME


def _title(session):
    for turn in session.get("transcript") or []:
        if isinstance(turn, dict) and turn.get("role") == "user" and (turn.get("text") or "").strip():
            text = " ".join(turn["text"].split())
            return text if len(text) <= 200 else text[:199] + "…"
    return "New chat"


def _row(session, archived=False, archived_at=None):
    return {
        "id": session["id"],
        "title": _title(session),
        "profession": session.get("profession"),
        "slot": session.get("slot"),
        "state": session.get("status"),
        "time": session.get("lastActivityAt") or session.get("startedAt"),
        "archived": archived,
        "archivedAt": archived_at,
    }


def _write_index(storage_dir, index):
    path = _paths(storage_dir)[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sessions-index.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(index, fh, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _scan(folder, archived):
    """Rows for every readable session file in `folder`, plus a stub per unreadable one."""
    rows, stubs = {}, []
    if not folder.is_dir():
        return rows, stubs
    for p in sorted(folder.glob("*.json")):
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            stubs.append({"file": p.name, "reason": "cannot be read: %s" % exc.__class__.__name__})
            continue
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not _ID_RE.match(s["id"]):
            stubs.append({"file": p.name, "reason": "holds no valid session id"})
            continue
        rows[s["id"]] = _row(s, archived=archived)
    return rows, stubs


def rebuild_index(storage_dir):
    """Read every live and archived session file once and write the index. Returns the index."""
    _, live, archive = _paths(storage_dir)
    rows, stubs = _scan(live, False)
    arows, astubs = _scan(archive, True)
    rows.update(arows)
    index = {"version": 1, "rows": rows, "stubs": stubs + astubs}
    _write_index(storage_dir, index)
    return index


def load_index(storage_dir):
    """The index as written, or None when the file is missing or unreadable (the caller then calls rebuild_index)."""
    try:
        data = json.loads(_paths(storage_dir)[0].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("rows"), dict):
        return None
    data.setdefault("stubs", [])
    return data


def _index(storage_dir):
    return load_index(storage_dir) or rebuild_index(storage_dir)


def list_rows(storage_dir, archived=False, query=None):
    """Index rows (live or archived), newest first; query is a case-insensitive text match on the title. Reads the index, not the files."""
    rows = [r for r in _index(storage_dir)["rows"].values() if bool(r.get("archived")) == archived]
    if query:
        needle = str(query).lower()
        rows = [r for r in rows if needle in (r.get("title") or "").lower()]
    rows.sort(key=lambda r: r.get("time") or "", reverse=True)
    return rows


def stubs(storage_dir):
    """Files the last rebuild could not read, each named with the reason."""
    return list(_index(storage_dir)["stubs"])


def finished_ids(storage_dir):
    """Ids of live sessions whose state is not 'active'."""
    return sorted(r["id"] for r in _index(storage_dir)["rows"].values() if not r.get("archived") and r.get("state") != "active")


def archived_path(storage_dir, session_id):
    """Where an archived session's file is (so it can be opened), or None."""
    if not isinstance(session_id, str) or not _ID_RE.match(session_id):
        return None
    p = _paths(storage_dir)[2] / (session_id + ".json")
    return p if p.is_file() else None


def archive_session(storage_dir, session_id, now):
    """Move one live session file into the archive folder. Returns {ok, id, reason}; never raises for a refusal and never deletes."""
    if not isinstance(session_id, str) or not _ID_RE.match(session_id):
        return {"ok": False, "id": session_id, "reason": "not a valid session id"}
    _, live, archive = _paths(storage_dir)
    src = live / (session_id + ".json")
    dst = archive / (session_id + ".json")
    if src.is_symlink():
        return {"ok": False, "id": session_id, "reason": "the session file is a symlink"}
    if not src.is_file():
        return {"ok": False, "id": session_id, "reason": "no such live session"}
    storage_real = Path(storage_dir).resolve()
    try:
        src.resolve().relative_to(storage_real)
        archive.resolve().relative_to(storage_real)
    except ValueError:
        return {"ok": False, "id": session_id, "reason": "the path is outside the plugin's own data folder"}
    if dst.exists() or dst.is_symlink():
        return {"ok": False, "id": session_id, "reason": "an archived session with this id already exists"}
    try:
        archive.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
    except OSError as exc:
        return {"ok": False, "id": session_id, "reason": "the move failed, the session stays in the live list: %s" % exc.__class__.__name__}
    index = _index(storage_dir)
    row = index["rows"].get(session_id)
    if row is None:
        try:
            row = _row(json.loads(dst.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            row = {"id": session_id, "title": "New chat", "profession": None, "slot": None, "state": None, "time": None}
    row["archived"] = True
    row["archivedAt"] = now
    index["rows"][session_id] = row
    try:
        _write_index(storage_dir, index)
    except OSError as exc:
        return {"ok": True, "id": session_id, "reason": "archived, but the index was not updated (%s); rebuild_index fixes it" % exc.__class__.__name__}
    return {"ok": True, "id": session_id, "reason": None}


def restore_session(storage_dir, session_id):
    """Move one archived session file back into the live folder. Returns {ok, id, reason}; never raises for a refusal, never deletes
    and never overwrites a live session with the same id (the restore is refused and both files stay where they are)."""
    if not isinstance(session_id, str) or not _ID_RE.match(session_id):
        return {"ok": False, "id": session_id, "reason": "not a valid session id"}
    _, live, archive = _paths(storage_dir)
    src = archive / (session_id + ".json")
    dst = live / (session_id + ".json")
    if src.is_symlink():
        return {"ok": False, "id": session_id, "reason": "the archived session file is a symlink"}
    if not src.is_file():
        return {"ok": False, "id": session_id, "reason": "no such archived session"}
    storage_real = Path(storage_dir).resolve()
    try:
        src.resolve().relative_to(storage_real)
        live.resolve().relative_to(storage_real)
    except ValueError:
        return {"ok": False, "id": session_id, "reason": "the path is outside the plugin's own data folder"}
    if dst.exists() or dst.is_symlink():
        return {"ok": False, "id": session_id, "reason": "a live session with this id already exists"}
    try:
        live.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
    except OSError as exc:
        return {"ok": False, "id": session_id, "reason": "the move failed, the session stays archived: %s" % exc.__class__.__name__}
    index = _index(storage_dir)
    row = index["rows"].get(session_id)
    if row is None:
        try:
            row = _row(json.loads(dst.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            row = {"id": session_id, "title": "New chat", "profession": None, "slot": None, "state": None, "time": None}
    row["archived"] = False
    row["archivedAt"] = None
    index["rows"][session_id] = row
    try:
        _write_index(storage_dir, index)
    except OSError as exc:
        return {"ok": True, "id": session_id, "reason": "restored, but the index was not updated (%s); rebuild_index fixes it" % exc.__class__.__name__}
    return {"ok": True, "id": session_id, "reason": None}
