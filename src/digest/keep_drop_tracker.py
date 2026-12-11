"""Track owner's keep/drop decisions on digest entries.

Records decisions in the brain-dump review area alongside the digest.
"""
import json
import os
from datetime import datetime, timezone


def record_decision(entry_id, decision, owner_id, review_area_path):
    """Record an owner's keep/drop decision on a digest entry.

    Args:
        entry_id: str, unique identifier for the entry
        decision: str, "keep" or "drop"
        owner_id: str, the owner's ID making the decision
        review_area_path: str, path to the review area file

    Returns:
        dict with the recorded decision

    Raises:
        ValueError: if decision is not "keep" or "drop"
    """
    if decision not in ("keep", "drop"):
        raise ValueError(f"Decision must be 'keep' or 'drop', got {decision!r}")

    # Load existing decisions or create new
    decisions = {}
    if os.path.exists(review_area_path) and os.path.getsize(review_area_path) > 0:
        try:
            with open(review_area_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                decisions = data.get("decisions", {})
        except (json.JSONDecodeError, ValueError):
            # If the file is corrupted, start fresh
            decisions = {}

    # Add the new decision
    decisions[entry_id] = {
        "decision": decision,
        "owner_id": owner_id,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    # Ensure the directory exists
    os.makedirs(os.path.dirname(review_area_path) if os.path.dirname(review_area_path) else ".", exist_ok=True)

    # Write back
    with open(review_area_path, 'w', encoding='utf-8') as f:
        json.dump({"decisions": decisions}, f, indent=2, ensure_ascii=False)

    return decisions[entry_id]
