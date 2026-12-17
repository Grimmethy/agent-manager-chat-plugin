"""Routes for the dashboard sidebar's state (dashboard-sidebar entry FF-1, chat plugin side). No UI.

GET  /api/chat/sidebar-state -> {flags, source, warning, shown, hidden, toStop, stopCount}; the Stop all list only names chats, it stops none
POST /api/chat/sidebar-state -> body {showAllChats?: bool, showMinis?: bool}; 200 with the same body, or 400 with the reason (nothing written)
"""
from flask import Blueprint, jsonify, request

import sidebar_state

sidebar_state_bp = Blueprint("sidebar-state-bp", __name__)


def _body(storage):
    from chat_sessions import list_sessions
    rows = list_sessions(storage)
    loaded = sidebar_state.load_flags(storage)
    stop = sidebar_state.stop_all_list(rows)
    return {
        "flags": loaded["flags"], "source": loaded["source"], "warning": loaded["warning"],
        **sidebar_state.chats_shown(rows, loaded["flags"]),
        "toStop": stop["toStop"], "stopCount": stop["count"],
    }


@sidebar_state_bp.route("/api/chat/sidebar-state", methods=["GET"])
def api_sidebar_state():
    from app import CHAT_STORAGE_DIR
    return jsonify(_body(CHAT_STORAGE_DIR))


@sidebar_state_bp.route("/api/chat/sidebar-state", methods=["POST"])
def api_sidebar_state_set():
    from app import CHAT_STORAGE_DIR
    result = sidebar_state.save_flags(CHAT_STORAGE_DIR, request.get_json(silent=True))
    if not result["ok"]:
        return jsonify({"ok": False, "reason": result["reason"]}), 400
    return jsonify(_body(CHAT_STORAGE_DIR))
