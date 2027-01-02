"""Flask routes for review history.

Endpoints:
- GET /api/review-history/search?q=... - Search pages
- GET /api/review-history/page/<task_id> - Get a page (404 for unknown or path-traversal)
- GET /api/review-history/findings - Get link findings
- POST /api/review-history/index - Index a task (called by wikilink command)
"""
import json
from flask import Blueprint, jsonify, request

from wikilinks import Wikilinks

review_history_bp = Blueprint("review_history", __name__)

# Initialize the wikilinks owner (uses env config)
_wikilinks = Wikilinks()


@review_history_bp.route("/api/review-history/search", methods=["GET"])
def search():
    """Search review history pages."""
    query = request.args.get("q", "")
    results = _wikilinks.search(query)
    return jsonify(results)


@review_history_bp.route("/api/review-history/page/<task_id>", methods=["GET"])
def get_page(task_id: str):
    """Get a review history page by task_id."""
    content = _wikilinks.get_page(task_id)
    if content is None:
        return jsonify({"error": "Page not found"}), 404
    return jsonify({"taskId": task_id, "content": content})


@review_history_bp.route("/api/review-history/findings", methods=["GET"])
def get_findings():
    """Get current link findings."""
    findings = _wikilinks.get_findings()
    return jsonify(findings)


@review_history_bp.route("/api/review-history/index", methods=["POST"])
def index_task():
    """Index a reviewed task (called by wikilink command)."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400

    task_id = data.get("taskId")
    title = data.get("title", "")
    summary = data.get("summary", "")

    if not task_id:
        return jsonify({"error": "Missing taskId"}), 400

    result = _wikilinks.index_task(task_id, title, summary)

    # Trigger validation after index
    try:
        _wikilinks.validate()
    except Exception as e:
        return jsonify({"error": f"Validation failed: {str(e)}"}), 500

    return jsonify(result)
