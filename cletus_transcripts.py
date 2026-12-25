"""Cletus transcripts: every conversation saved on the HDD, one file per thread per day.

Transcripts are stored under /media/model-cache/transcripts/YYYY/MM/DD/<thread_id>.jsonl.
Each line is a JSON object representing one event: a message in, a message out, a filter
block, or an engagement event. Transcripts are a source for Outreach's daily summary (FF-23).

Nothing here runs on a timer. Events are appended as they happen.

The state directory is configurable for tests: tests pass state_dir= to set_transcript_dir().
"""
import glob
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_STATE_DIR = Path("/media/model-cache")
TRANSCRIPTS_SUBDIR = "transcripts"

_state_dir = DEFAULT_STATE_DIR
_lock = threading.Lock()


def set_transcript_dir(path):
    """Set the root directory for transcript storage. Tests use this to point at a temp dir."""
    global _state_dir
    _state_dir = Path(path)


def get_transcript_dir():
    """Return the current root directory for transcript storage."""
    return _state_dir


def transcript_path(thread_id, date=None):
    """Return the path for a transcript file: <state_dir>/transcripts/YYYY/MM/DD/<thread_id>.jsonl"""
    if date is None:
        date = datetime.now(timezone.utc).date()
    return _state_dir / TRANSCRIPTS_SUBDIR / date.strftime("%Y") / date.strftime("%m") / date.strftime("%d") / f"{thread_id}.jsonl"


def append_event(thread_id, event, date=None):
    """Append a single event to the transcript for thread_id on date.

    event is a dict with at least:
      - direction: "in" or "out"
      - content: the message text or event description
      - user: identifier of the user/bot
    Optional:
      - filter_block: reason if the message was blocked, or None
      - engagement_event: type of engagement event, or None
      - brain_dump: content of a brain-dump entry, or None
      - timestamp: ISO 8601 string, or auto-generated
    """
    if "direction" not in event or event["direction"] not in ("in", "out"):
        raise ValueError("event must have direction 'in' or 'out'")
    if "content" not in event:
        raise ValueError("event must have content")
    if "user" not in event:
        raise ValueError("event must have user")

    if "timestamp" not in event:
        event["timestamp"] = datetime.now(timezone.utc).isoformat()

    path = transcript_path(thread_id, date)
    path.parent.mkdir(parents=True, exist_ok=True)

    with _lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


STATUS_OK = "ok"
STATUS_FAILED = "failed"
STATUS_NOT_FOUND = "not_found"
ARCHIVE_SUBDIR = "archive"

_pending_removals = {}


def safe_append_event(thread_id, event, alert, file_failure):
    """append_event that never raises on disk failure.

    Returns STATUS_OK or STATUS_FAILED. On OSError, calls alert(text) and
    file_failure(thread_id, error); callback errors are contained. No retry timer:
    the next call simply tries the write again. ValueError (bad event) propagates.
    """
    try:
        append_event(thread_id, event)
        return STATUS_OK
    except OSError as exc:
        text = f"transcript write failed for thread {thread_id}: {type(exc).__name__}"
        for cb, args in ((alert, (text,)), (file_failure, (thread_id, exc))):
            if cb is None:
                continue
            try:
                cb(*args)
            except Exception:
                pass
        return STATUS_FAILED


def request_removal(thread_id, member):
    """Store a pending per-member removal and return a notice for the owner."""
    request_id = uuid.uuid4().hex
    with _lock:
        _pending_removals[request_id] = {
            "thread_id": thread_id,
            "member": member,
            "created": datetime.now(timezone.utc).isoformat(),
        }
    return {
        "request_id": request_id,
        "thread_id": thread_id,
        "member": member,
        "text": (
            f"Removal requested for member {member} in thread {thread_id}. "
            f"Confirming archives that member's lines, then removes them from the "
            f"active transcript. Request id: {request_id}"
        ),
    }


def confirm_removal(request_id):
    """Archive the member's lines under <root>/transcripts/archive/, then remove them
    from the active file. Returns a status dict."""
    with _lock:
        req = _pending_removals.pop(request_id, None)
        if req is None:
            return {"status": STATUS_NOT_FOUND}
        thread_id, member = req["thread_id"], req["member"]
        safe_member = re.sub(r"[^A-Za-z0-9_-]", "_", str(member))
        base = _state_dir / TRANSCRIPTS_SUBDIR
        archived = kept = skipped = 0
        archive_paths = []
        try:
            pattern = f"*/*/*/{glob.escape(str(thread_id))}.jsonl"
            for active in sorted(base.glob(pattern)):
                if active.parent.parts[-3] == ARCHIVE_SUBDIR:
                    continue
                with open(active, "r", encoding="utf-8") as f:
                    lines = f.read().splitlines(keepends=True)
                match, keep = [], []
                for line in lines:
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        if line.strip():
                            skipped += 1
                        keep.append(line)
                        continue
                    if isinstance(obj, dict) and "user" in obj and obj["user"] == member:
                        match.append(line)
                    else:
                        keep.append(line)
                if not match:
                    kept += len(keep)
                    continue
                y, m, d = active.parent.parts[-3:]
                adir = base / ARCHIVE_SUBDIR / y / m / d
                adir.mkdir(parents=True, exist_ok=True)
                apath = adir / f"{thread_id}.{safe_member}.{request_id}.jsonl"
                with open(apath, "a", encoding="utf-8") as af:
                    for line in match:
                        af.write(line if line.endswith("\n") else line + "\n")
                    af.flush()
                    os.fsync(af.fileno())
                tmp = active.with_name(active.name + ".tmp")
                with open(tmp, "w", encoding="utf-8") as tf:
                    tf.writelines(keep)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp, active)
                archived += len(match)
                kept += len(keep)
                archive_paths.append(str(apath))
        except OSError as exc:
            _pending_removals[request_id] = req
            return {"status": STATUS_FAILED, "error": type(exc).__name__,
                    "archived_count": archived}
    return {
        "status": STATUS_OK,
        "archived_count": archived,
        "kept_count": kept,
        "skipped_unparseable": skipped,
        "archive_path": archive_paths[0] if len(archive_paths) == 1 else archive_paths,
    }


def read_transcript(thread_id, date=None):
    """Read all events from a transcript file. Returns list of dicts."""
    path = transcript_path(thread_id, date)
    if not path.exists():
        return []
    events = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    return events


def clear_transcript(thread_id, date=None):
    """Remove a transcript file. Returns True if it existed, False otherwise."""
    path = transcript_path(thread_id, date)
    if path.exists():
        path.unlink()
        return True
    return False
