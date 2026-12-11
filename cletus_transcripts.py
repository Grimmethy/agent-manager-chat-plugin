"""Cletus transcripts: every conversation saved on the HDD, one file per thread per day.

Transcripts are stored under /media/model-cache/transcripts/YYYY/MM/DD/<thread_id>.jsonl.
Each line is a JSON object representing one event: a message in, a message out, a filter
block, or an engagement event. Transcripts are a source for Outreach's daily summary (FF-23).

Nothing here runs on a timer. Events are appended as they happen.

The state directory is configurable for tests: tests pass state_dir= to set_transcript_dir().
"""
import json
import os
import threading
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
