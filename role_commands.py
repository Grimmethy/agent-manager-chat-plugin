"""Gate for the commands a role chat may run (FF-1).

check(role, command) answers allow or refuse, with a reason. It runs nothing and writes nothing.
It is Python for the same reason as command_allowlist.py (P-2): both read a JSON data file the same way.

The lists live in role-commands.json (repo root by default):
    {"roles": {<role>: {"allow": [<command>, ...], "ask_owner": [<command>, ...]}}}
The file is read on every call: there is no cache, no watcher and no timer. A missing, invalid or badly
shaped file refuses every command ("role list unreadable").

Order of checks, first decision wins:
  1. the list file is readable
  2. the raw command has no shell join or substitution (; & | ` $( < > or a newline)
  3. the command is exactly 'file-request' or exactly two tokens 'manager-act <action>'
  4. the role is listed
  5. the whole command is on the role's ask_owner list -> refuse "ask the owner"
  6. the whole command is on the role's allow list -> allow
  7. anything else -> refuse
"""
import json
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / "role-commands.json"
SHELL_MARKS = (";", "&", "|", "`", "$(", "<", ">", "\n", "\r")


def _load(roles_path):
    """{role: {'allow': set, 'ask_owner': set}}, or None when the file cannot be trusted."""
    try:
        data = json.loads(Path(roles_path).read_text(encoding="utf-8"))
        roles = data["roles"]
        if not isinstance(roles, dict):
            return None
        out = {}
        for name, entry in roles.items():
            if not isinstance(name, str) or not isinstance(entry, dict):
                return None
            allow = entry.get("allow")
            ask = entry.get("ask_owner")
            if not isinstance(allow, list) or not isinstance(ask, list):
                return None
            if not all(isinstance(item, str) for item in allow + ask):
                return None
            if set(allow) & set(ask):
                return None
            out[name] = {"allow": set(allow), "ask_owner": set(ask)}
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _result(decision, reason, role, command):
    return {"decision": decision, "reason": reason, "role": role, "command": command}


def check(role, command, roles_path=None):
    """{'decision': 'allow'|'refuse', 'reason': text, 'role': role, 'command': command}."""
    roles = _load(DEFAULT_PATH if roles_path is None else roles_path)
    if roles is None:
        return _result("refuse", "role list unreadable", role, command)
    if not isinstance(command, str) or not command.strip():
        return _result("refuse", "unknown command", role, command)
    if any(mark in command for mark in SHELL_MARKS):
        return _result("refuse", "shell joins and substitutions are not allowed", role, command)
    normalized = " ".join(command.split())
    tokens = normalized.split(" ")
    shaped = normalized == "file-request" or (len(tokens) == 2 and tokens[0] == "manager-act")
    if not shaped:
        return _result("refuse", "unknown command", role, command)
    entry = roles.get(role) if isinstance(role, str) else None
    if entry is None:
        return _result("refuse", "unknown role", role, command)
    if normalized in entry["ask_owner"]:
        return _result("refuse", "ask the owner", role, command)
    if normalized in entry["allow"]:
        return _result("allow", "on the %s list" % role, role, command)
    return _result("refuse", "not on the %s list" % role, role, command)
