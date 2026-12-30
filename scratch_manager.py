'''Scratch folders for chat sessions: one owner for creating, finding, listing and removing them.

A session's scratch folder lives under the primary root (inside the user's home). If the primary root cannot be used, the fallback root
under /tmp is used instead. Nothing is created at import time; every function reads Path.home() and the root constants when it is called.
'''
from __future__ import annotations

import os
import shutil
import sys
import threading
from pathlib import Path

# Primary root, relative to the home directory. Joined to Path.home() inside _primary_root().
PRIMARY_ROOT_RELATIVE = Path('.local/state/agent-manager-chat-plugin/scratch')
# Fallback root, used only when the primary root cannot be written.
FALLBACK_ROOT = Path('/tmp/agent-manager-chat-scratch')

_LOCK = threading.Lock()


def _log(msg):
    '''Write one diagnostic line to stderr, prefixed for grep.'''
    sys.stderr.write('[scratch-manager] ' + str(msg) + '\n')


def _primary_root():
    return Path.home() / PRIMARY_ROOT_RELATIVE


def _roots():
    '''Primary root first, then fallback root.'''
    return [_primary_root(), Path(FALLBACK_ROOT)]


def _validate_session_id(session_id):
    '''Raise ValueError unless session_id is a single, plain path component.'''
    if not isinstance(session_id, str):
        raise ValueError('session id must be a string')
    if session_id == '':
        raise ValueError('session id is empty')
    if '/' in session_id or '\\' in session_id:
        raise ValueError('session id may not contain a path separator')
    if '\x00' in session_id:
        raise ValueError('session id may not contain a NUL character')
    if session_id in ('.', '..') or '..' in session_id:
        raise ValueError('session id may not contain ".."')
    if os.path.basename(session_id) != session_id:
        raise ValueError('session id escapes its scratch root')
    return session_id


def ensure_scratch_dir(session_id) -> Path:
    '''Create (if needed) and return the session's scratch folder. Falls back to FALLBACK_ROOT when the primary root fails.
    Raises OSError if neither root can be used.'''
    _validate_session_id(session_id)
    with _LOCK:
        primary = _primary_root() / session_id
        try:
            primary.mkdir(parents=True, exist_ok=True)
            return primary
        except OSError as exc:
            _log('primary root unavailable (' + str(exc) + '); using fallback root')
        fallback = Path(FALLBACK_ROOT) / session_id
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def scratch_path(session_id) -> str | None:
    '''The session's scratch folder as a string if it exists under either root, else None.'''
    _validate_session_id(session_id)
    for root in _roots():
        candidate = root / session_id
        if candidate.is_dir():
            return str(candidate)
    return None


def cleanup_scratch(session_id) -> bool:
    '''Remove the session's scratch folder from whichever root holds it. True if anything was removed, else False.'''
    _validate_session_id(session_id)
    removed = False
    with _LOCK:
        for root in _roots():
            candidate = root / session_id
            if candidate.is_symlink():
                candidate.unlink()
                removed = True
            elif candidate.is_dir():
                shutil.rmtree(candidate)
                removed = True
    return removed


def list_scratch_dirs() -> list[Path]:
    '''Every session scratch folder under either root. Empty list when neither root exists.'''
    found = []
    with _LOCK:
        for root in _roots():
            if not root.is_dir():
                continue
            for child in sorted(root.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    found.append(child)
    return found
