"""Routes for the session index and archive (chat-restore entry FF-1). No UI.

GET  /api/chat/session-index?archived=0|1&q=<text> -> {'rows': [...], 'stubs': [...]} read from the index, not from every file
POST /api/chat/sessions/<id>/archive               -> {'ok', 'id', 'reason'}; 200 when archived, 409 with the reason when refused
POST /api/chat/sessions/<id>/restore               -> {'ok', 'id', 'reason'}; 200 when moved back to the live list, 409 with the reason when refused
Nothing is deleted; an archived session stays listed and searchable.
"""
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

import session_index

session_index_bp = Blueprint("session-index-bp", __name__)


@session_index_bp.route("/api/chat/session-index", methods=["GET"])
def api_session_index():
    from app import CHAT_STORAGE_DIR
    archived = request.args.get("archived") in ("1", "true")
    rows = session_index.list_rows(CHAT_STORAGE_DIR, archived=archived, query=request.args.get("q"))
    return jsonify({"rows": rows, "stubs": session_index.stubs(CHAT_STORAGE_DIR)})


@session_index_bp.route("/api/chat/sessions/<session_id>/archive", methods=["POST"])
def api_archive_session(session_id):
    from app import CHAT_STORAGE_DIR
    now = datetime.now(timezone.utc).isoformat()
    result = session_index.archive_session(CHAT_STORAGE_DIR, session_id, now)
    return jsonify(result), (200 if result["ok"] else 409)


@session_index_bp.route("/api/chat/sessions/<session_id>/restore", methods=["POST"])
def api_restore_session(session_id):
    from app import CHAT_STORAGE_DIR
    result = session_index.restore_session(CHAT_STORAGE_DIR, session_id)
    return jsonify(result), (200 if result["ok"] else 409)
