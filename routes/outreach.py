"""POST /api/outreach/post: the Outreach posting route (FF-3).

Outreach calls this local route (127.0.0.1) to publish a released post. The route:
  - Accepts a release dict with type, content, and optional project fields
  - Posts a daily summary with the opt-in role mention (one ping per day)
  - Creates a thread for a project (one per project, remembered)
  - Posts a quiet update in a project's thread
  - Returns message and thread ids

The Discord client is injected so tests can use a fake. The route is local-only:
it should be bound to 127.0.0.1 in production.
"""
import asyncio
import json

from flask import Blueprint, jsonify, request

import outreach_posting as op

outreach_bp = Blueprint("outreach-bp", __name__)

# The Discord client is injected here so tests can use a fake.
# In production, this would be the real discord.py Client.
client = None
channel_id = None
opt_in_role_id = None


def set_client(c, ch, role):
    """Set the Discord client, channel, and opt-in role. For tests and production."""
    global client, channel_id, opt_in_role_id
    client = c
    channel_id = ch
    opt_in_role_id = role


@outreach_bp.route("/api/outreach/post", methods=["POST"])
def post():
    """Post a released outreach item."""
    if client is None:
        return jsonify({"error": "not_configured"}), 503

    try:
        body = request.get_json(force=True)
    except Exception:
        return jsonify({"error": "bad_request"}), 400

    if not isinstance(body, dict):
        return jsonify({"error": "bad_request"}), 400

    release = body.get("release")
    if not release:
        return jsonify({"error": "bad_request", "detail": "missing release"}), 400

    try:
        result = asyncio.run(op.post_released_outreach(client, channel_id, opt_in_role_id, release))
    except op.NoReleaseError as e:
        return jsonify({"error": "bad_request", "detail": str(e)}), 400
    except op.AlreadyPingedToday as e:
        return jsonify({"error": "already_pinged", "detail": str(e)}), 409
    except op.PostingError as e:
        return jsonify({"error": "posting_error", "detail": str(e)}), 400

    return jsonify(result), 200
