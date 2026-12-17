"""Allowlist for commands a chat may run, owner-enabled and Confirm-gated (chat-toggles entry FF-2, chat plugin side, no UI).

The data file <storage>/command-allowlist.json holds
    {"version": 1, "commands": {<name>: {"enabled": bool, "confirm": bool}}}
No command name is built into the code: every name comes from that file. `enabled` is the owner's switch for that command and
`confirm` its persisted Confirm. decide() answers:
    refuse  the command is not in the file, is not enabled, or the file cannot be read (nothing is allowed when the list is unknown)
    ask     the command is enabled but its Confirm is not persisted (the chat shows the command card with Confirm)
    allow   the command is enabled AND its Confirm is persisted
Turning a command off also clears its Confirm, so enabling it again asks again. This module runs nothing, calls nothing and only
reads and writes its own file; the caller that runs a command must first get 'allow' from decide().
"""
import json
import os
import re
import tempfile
from pathlib import Path

FILE_NAME = "command-allowlist.json"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _valid_name(name):
    return isinstance(name, str) and bool(_NAME_RE.match(name))


def load(storage_dir):
    """{'commands': {name: {enabled, confirm}}, 'warning': str|None, 'readable': bool}. A missing file is an empty list; an unreadable one
    is an empty list with a warning and readable False."""
    path = Path(storage_dir) / FILE_NAME
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"commands": {}, "warning": None, "readable": True}
    except OSError as exc:
        return {"commands": {}, "warning": "the allowlist could not be read (%s)" % exc.__class__.__name__, "readable": False}
    try:
        data = json.loads(raw)
        cmds = data["commands"]
        if not isinstance(cmds, dict):
            raise ValueError("commands is not an object")
        out = {}
        for name, entry in cmds.items():
            if not _valid_name(name) or not isinstance(entry, dict) or not isinstance(entry.get("enabled"), bool) or not isinstance(entry.get("confirm"), bool):
                raise ValueError("bad entry")
            out[name] = {"enabled": entry["enabled"], "confirm": entry["confirm"]}
    except (ValueError, KeyError, TypeError):
        return {"commands": {}, "warning": "the allowlist file is not valid, so nothing is allowed until it is fixed", "readable": False}
    return {"commands": out, "warning": None, "readable": True}


def _save(storage_dir, commands):
    folder = Path(storage_dir)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".command-allowlist.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"version": 1, "commands": commands}, fh)
            os.replace(tmp, folder / FILE_NAME)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError as exc:
        return "the allowlist could not be saved, the last state is kept (%s)" % exc.__class__.__name__
    return None


def update(storage_dir, name, changes):
    """Change one command. changes: {'register': True} adds a new command (disabled, no Confirm); {'enabled': bool} and/or {'confirm': bool}
    change a listed one. Returns {'ok': True, 'command': {...}} or {'ok': False, 'reason': ...}; a refusal writes nothing. An unlisted
    command cannot be enabled or confirmed, and a Confirm cannot be set on a command that is not enabled."""
    if not _valid_name(name):
        return {"ok": False, "reason": "not a valid command name"}
    if not isinstance(changes, dict) or not changes:
        return {"ok": False, "reason": "give register, enabled and/or confirm"}
    unknown = sorted(str(k) for k in changes if k not in ("register", "enabled", "confirm"))
    if unknown:
        return {"ok": False, "reason": "unknown setting: " + ", ".join(unknown)}
    if not all(isinstance(v, bool) for v in changes.values()):
        return {"ok": False, "reason": "each setting must be true or false"}
    loaded = load(storage_dir)
    if not loaded["readable"]:
        return {"ok": False, "reason": loaded["warning"]}
    commands = loaded["commands"]
    if changes.get("register") is True:
        if name in commands:
            return {"ok": False, "reason": "already on the allowlist"}
        commands[name] = {"enabled": False, "confirm": False}
    elif name not in commands:
        return {"ok": False, "reason": "not on the allowlist: register it first"}
    entry = commands[name]
    if "enabled" in changes:
        entry["enabled"] = changes["enabled"]
        if not entry["enabled"]:
            entry["confirm"] = False
    if "confirm" in changes:
        if changes["confirm"] and not entry["enabled"]:
            return {"ok": False, "reason": "enable the command before confirming it"}
        entry["confirm"] = changes["confirm"]
    problem = _save(storage_dir, commands)
    if problem:
        return {"ok": False, "reason": problem}
    return {"ok": True, "command": {"name": name, **entry}}


def decide(storage_dir, name):
    """{'decision': 'allow'|'ask'|'refuse', 'reason': text, 'command': name}. Always refuses an unlisted command."""
    loaded = load(storage_dir)
    if not loaded["readable"]:
        return {"decision": "refuse", "reason": loaded["warning"], "command": name}
    entry = loaded["commands"].get(name) if _valid_name(name) else None
    if entry is None:
        return {"decision": "refuse", "reason": "not on the allowlist", "command": name}
    if not entry["enabled"]:
        return {"decision": "refuse", "reason": "the owner has not enabled this command", "command": name}
    if not entry["confirm"]:
        return {"decision": "ask", "reason": "enabled, but its Confirm is not persisted", "command": name}
    return {"decision": "allow", "reason": "enabled and confirmed", "command": name}


def listing(storage_dir):
    loaded = load(storage_dir)
    return {"commands": [{"name": n, **e} for n, e in sorted(loaded["commands"].items())], "warning": loaded["warning"]}
