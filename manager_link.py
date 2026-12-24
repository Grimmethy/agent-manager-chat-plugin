"""Which chats are cut off from their manager (Feature Forge 'Questions and work go up a chain...', work-chain item FF-13).

This module is the single owner of the "cut off" flag. One small JSON file per chat, {"connected": bool, "changedAt": iso8601}, in its
own side folder beside the session files (never inside them, and never question_link.py's folder). A chat with no saved flag is
connected. A saved flag that cannot be read (missing folder rights, bad JSON, a value that is not a bool) also counts as connected, in the
same call, with a warning on stderr.

check() is the one gate the rest of the plugin calls: question_ask.send asks it before filing a question ("ask"), and the incoming manager
text path asks it before putting an answer into a chat ("incoming"). Nothing here polls or watches: the flag is read only when check() or
connected() is called and written only when set_connected() is called by the per-chat toggle.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import chat_sessions

LINKS_DIRNAME = ".agent-manager-chat-links"
ASK_OWNER = "ask the owner"
REFUSED = "refused: chat is cut off from its manager"
DIRECTIONS = ("ask", "incoming")

__all__ = ["connected", "changed_at", "set_connected", "check", "links_dir", "pending_path", "ASK_OWNER", "REFUSED", "LINKS_DIRNAME", "DIRECTIONS"]


def default_storage_dir() -> Path:
    """The chat store, from the same setting app.py reads (AGENT_MANAGER_CHAT_STORAGE_DIR, else the per-user state folder)."""
    return Path(os.environ.get(
        "AGENT_MANAGER_CHAT_STORAGE_DIR",
        str(Path.home() / ".local/state/agent-manager-chat-plugin/sessions"),
    )).resolve()


def _path(chat_id: str, storage_dir=None) -> Path:
    base = Path(storage_dir) if storage_dir is not None else default_storage_dir()
    chat_sessions._session_path(base, chat_id)  # refuses an id that could leave the folder (ValueError)
    return base / LINKS_DIRNAME / f"{chat_id}.json"


def _warn(chat_id: str, reason: str):
    print(f"manager_link: flag for chat {chat_id} cannot be read ({reason}); counting it as connected", file=sys.stderr)


def connected(chat_id: str, storage_dir=None) -> bool:
    """Is this chat linked to its manager? True when never set, and True when the saved flag cannot be read."""
    path = _path(chat_id, storage_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return True
    except (OSError, UnicodeDecodeError) as e:
        _warn(chat_id, f"{type(e).__name__}: {e}")
        return True
    try:
        saved = json.loads(raw)
    except ValueError as e:
        _warn(chat_id, f"bad JSON: {e}")
        return True
    value = saved.get("connected") if isinstance(saved, dict) else None
    if not isinstance(value, bool):
        _warn(chat_id, f"no boolean 'connected' in {raw[:80]!r}")
        return True
    return value


def _warn_time(chat_id: str, reason: str):
    print(f"manager_link: changedAt for chat {chat_id} cannot be read ({reason}); no summary will be sent", file=sys.stderr)


def changed_at(chat_id: str, storage_dir=None):
    """When the flag was last saved ("%Y-%m-%dT%H:%M:%SZ"), or None when it cannot be read. Read-only."""
    path = _path(chat_id, storage_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as e:
        _warn_time(chat_id, f"{type(e).__name__}: {e}")
        return None
    try:
        value = json.loads(raw).get("changedAt")
        time.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError, AttributeError) as e:
        _warn_time(chat_id, f"no valid 'changedAt': {e}")
        return None
    return value


def links_dir(storage_dir=None) -> Path:
    """The side folder for flag files, pending summaries and the summary ledger. The only place these live."""
    base = Path(storage_dir) if storage_dir is not None else default_storage_dir()
    return base / LINKS_DIRNAME


def pending_path(chat_id: str, storage_dir=None) -> Path:
    """Where a summary that could not be posted is kept until the next reconnect. Validates the chat id."""
    _path(chat_id, storage_dir)  # refuses an unsafe id (ValueError)
    return links_dir(storage_dir) / f"{chat_id}.pending.json"


def set_connected(chat_id: str, on: bool, storage_dir=None) -> None:
    """Saves the flag atomically. A failed write raises, so no caller believes a chat is cut off when it is not saved."""
    if not isinstance(on, bool):
        raise TypeError(f"on must be True or False, not {on!r}")
    target = _path(chat_id, storage_dir)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".link.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"connected": on, "changedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, f)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def check(chat_id: str, direction: str, storage_dir=None):
    """The gate. None means go ahead. While the chat is cut off: "ask" (question_ask.send) gets ASK_OWNER, and "incoming" (manager text
    arriving for the chat) gets REFUSED. An unreadable flag counts as connected, so it returns None."""
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {DIRECTIONS}, not {direction!r}")
    if connected(chat_id, storage_dir):
        return None
    return ASK_OWNER if direction == "ask" else REFUSED
