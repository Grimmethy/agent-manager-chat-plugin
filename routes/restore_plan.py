"""Read-only route for the restore plan (chat-restore entry FF-2). No UI.

GET /api/chat/restore-plan -> restore_plan.build_plan: the open chats with slot, profession, toggles and layout, plus couldNotRestore.
It starts and stops nothing and writes nothing.
"""
from flask import Blueprint, jsonify

import restore_plan

restore_plan_bp = Blueprint("restore-plan-bp", __name__)


@restore_plan_bp.route("/api/chat/restore-plan", methods=["GET"])
def api_restore_plan():
    from app import CHAT_STORAGE_DIR
    return jsonify(restore_plan.build_plan(CHAT_STORAGE_DIR))
