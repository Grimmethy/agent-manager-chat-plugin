"""Routes for the command allowlist (chat-toggles entry FF-2). No UI, and nothing here runs a command.

GET   /api/chat/command-allowlist                   -> {'commands': [{name, enabled, confirm}], 'warning'}
PATCH /api/chat/command-allowlist/<name>            -> body {register?, enabled?, confirm?} (true/false); 200 with the command, 400 with the reason
GET   /api/chat/command-allowlist/<name>/decision   -> {'decision': allow|ask|refuse, 'reason', 'command'}
"""
from flask import Blueprint, jsonify, request

import command_allowlist

command_allowlist_bp = Blueprint("command-allowlist-bp", __name__)


@command_allowlist_bp.route("/api/chat/command-allowlist", methods=["GET"])
def api_allowlist():
    from app import CHAT_STORAGE_DIR
    return jsonify(command_allowlist.listing(CHAT_STORAGE_DIR))


@command_allowlist_bp.route("/api/chat/command-allowlist/<name>", methods=["PATCH"])
def api_allowlist_update(name):
    from app import CHAT_STORAGE_DIR
    result = command_allowlist.update(CHAT_STORAGE_DIR, name, request.get_json(silent=True))
    if not result["ok"]:
        return jsonify(result), 400
    return jsonify(result)


@command_allowlist_bp.route("/api/chat/command-allowlist/<name>/decision", methods=["GET"])
def api_allowlist_decision(name):
    from app import CHAT_STORAGE_DIR
    return jsonify(command_allowlist.decide(CHAT_STORAGE_DIR, name))
