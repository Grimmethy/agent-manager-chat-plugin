"""Read-only route for the spend and limits report (accounts entry FF-1).

GET /api/chat/spend-report?lanes=<n> -> spend_report.build_report output. The lane count is passed in by the caller (the query
string); it is not stored here. Usage is read per account by usage.read_usage, exactly as GET /api/chat/accounts does. The route
writes nothing and returns no token, token path or file path. No UI is part of this change.
"""
import os
import time

from flask import Blueprint, jsonify, request

import accounts
from spend_report import build_report
from statusline_writer import DEFAULT_DIR
from usage import read_usage

spend_report_bp = Blueprint("spend-report-bp", __name__)


def _lanes_from_query():
    """The lanes query value as an int, or the raw text when it is not a whole number (the report then says so), or None when absent."""
    raw = request.args.get("lanes")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return raw


@spend_report_bp.route("/api/chat/spend-report", methods=["GET"])
def api_chat_spend_report():
    from app import CHAT_STORAGE_DIR  # lazy: app.py imports this module (see routes/accounts.py)
    usage_dir = os.environ.get("AM_STATUSLINE_DIR", DEFAULT_DIR)
    now = time.time()
    registered = accounts.public_view(accounts.load(CHAT_STORAGE_DIR))
    usages = {a["label"]: read_usage(usage_dir, a["label"], now) for a in registered}
    return jsonify(build_report(registered, usages, _lanes_from_query()))
