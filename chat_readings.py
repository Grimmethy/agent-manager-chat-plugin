"""Which chat read which build (merge rule, step 1: record only; nothing reads this to merge).

The chat service mints a token for each chat turn and hands it to that turn's environment. A reading posted with the token is
stored under the id of the chat whose turn it is: the reader is never a value the chat types. One jsonl row per reading:
{"at", "chat", "kind": "fit" | "not-fit" | "wrote", "branch", "head"}.

Limit: a process of the same user can read another process's environment, so this is a record, not a lock.

Run from a chat turn: python3 chat_readings.py <fit|not-fit|wrote> <agent/branch> <full head sha>
"""
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request

import chat_handoff

KINDS = ("fit", "not-fit", "wrote")
FILE_NAME = "readings.jsonl"
TOKEN_VAR = "CHAT_READING_TOKEN"
URL_VAR = "CHAT_READING_URL"
TOKEN_HEADER = "X-Chat-Reading-Token"

_lock = threading.Lock()
_tokens = {}   # chat id -> the token of its running turn


def turn_env(chat_id):
    """A fresh token for this chat's turn, as the environment the turn gets."""
    with _lock:
        token = _tokens[chat_id] = secrets.token_urlsafe(24)
    port = os.environ.get("AGENT_MANAGER_CHAT_PLUGIN_PORT", "7442")
    return {TOKEN_VAR: token, URL_VAR: f"http://127.0.0.1:{port}/api/chat/readings"}


def revoke(chat_id):
    with _lock:
        _tokens.pop(chat_id, None)


def _chat_of(token):
    with _lock:
        for chat_id, held in _tokens.items():
            if token and secrets.compare_digest(held.encode(), str(token).encode()):
                return chat_id
    return None


def record(token, kind, branch, head):
    """Stores one reading for the chat that holds the token. PermissionError: no running turn has it. ValueError: a bad value."""
    chat_id = _chat_of(token)
    if chat_id is None:
        raise PermissionError("no running chat turn has this token")
    if kind not in KINDS:
        raise ValueError("kind must be one of: " + ", ".join(KINDS))
    if not isinstance(branch, str) or not re.fullmatch(r"agent/[A-Za-z0-9._/-]+", branch):
        raise ValueError("branch must be an agent/ branch name")
    if not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("head must be the full 40 character commit id")
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "chat": chat_id, "kind": kind, "branch": branch, "head": head}
    with _lock:
        with open(os.path.join(chat_handoff._folder(), FILE_NAME), "a", encoding="utf-8") as out:
            out.write(json.dumps(row) + "\n")
    return row


def blueprint():
    """The service's route. Flask is imported here: a chat's shell runs this file with a python that has no Flask."""
    from flask import Blueprint, jsonify, request

    bp = Blueprint("chat_readings", __name__)

    @bp.route("/api/chat/readings", methods=["POST"])
    def post_reading():
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        try:
            row = record(request.headers.get(TOKEN_HEADER), body.get("kind"), body.get("branch"), body.get("head"))
        except PermissionError as error:
            return jsonify({"ok": False, "error": str(error)}), 403
        except ValueError as error:
            return jsonify({"ok": False, "error": str(error)}), 400
        return jsonify({"ok": True, "reading": row})

    return bp


def main(argv):
    if len(argv) != 3:
        print("usage: chat_readings.py <fit|not-fit|wrote> <agent/branch> <full head sha>", file=sys.stderr)
        return 2
    token, url = os.environ.get(TOKEN_VAR), os.environ.get(URL_VAR)
    if not token or not url:
        print("not in a chat turn: the chat service gave no reading token", file=sys.stderr)
        return 1
    post = urllib.request.Request(url, data=json.dumps(dict(zip(("kind", "branch", "head"), argv))).encode(),
                                  headers={"Content-Type": "application/json", TOKEN_HEADER: token})
    try:
        with urllib.request.urlopen(post, timeout=20) as reply:
            print(reply.read().decode())
        return 0
    except urllib.error.HTTPError as error:
        print(error.read().decode(), file=sys.stderr)
    except OSError as error:
        print(f"the chat service did not answer: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
