"""Routes for a chat's link to its manager (manager_link.py holds the flag and the rules).

GET/PATCH /api/chat/<id>/manager-link read and set the "talk to me" flag. POST /api/chat/<id>/from-manager puts manager text into the
chat as a user turn (no model call), and answers 409 while the chat is cut off. Every route is request-driven; nothing is polled.
"""
from flask import Blueprint, jsonify, request

import chat_sessions
import manager_link

manager_link_bp = Blueprint("manager-link-bp", __name__)


def _storage():
    from app import CHAT_STORAGE_DIR
    return CHAT_STORAGE_DIR


def _error(message, code):
    return jsonify({"ok": False, "error": message}), code


@manager_link_bp.route("/api/chat/<session_id>/manager-link", methods=["GET"])
def api_chat_manager_link_get(session_id):
    try:
        on = manager_link.connected(session_id, _storage())
    except ValueError:
        return _error("Invalid chat id", 400)
    return jsonify({"ok": True, "connected": on})


@manager_link_bp.route("/api/chat/<session_id>/manager-link", methods=["PATCH"])
def api_chat_manager_link_set(session_id):
    data = request.get_json(silent=True)
    value = data.get("connected") if isinstance(data, dict) else None
    if not isinstance(value, bool):
        return _error("Body must be {\"connected\": true or false}", 400)
    try:
        manager_link.set_connected(session_id, value, _storage())
    except ValueError:
        return _error("Invalid chat id", 400)
    except OSError as e:
        return _error(f"Could not save the flag: {e}", 500)
    return jsonify({"ok": True, "connected": value})


@manager_link_bp.route("/api/chat/<session_id>/from-manager", methods=["POST"])
def api_chat_from_manager(session_id):
    """Body {"text": str}. 409 while the chat is cut off from its manager; 404 when the chat is missing or closed."""
    data = request.get_json(silent=True)
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        return _error("text is required", 400)
    try:
        refused = manager_link.check(session_id, "incoming", _storage())
        if refused is not None:
            return _error(refused, 409)
        session = chat_sessions.inject_user_message(_storage(), session_id, text.strip())
    except ValueError:
        return _error("Invalid chat id", 400)
    if session is None:
        return _error("Session not found or no longer active", 404)
    return jsonify({"ok": True, "turns": len(session.get("transcript") or [])})
