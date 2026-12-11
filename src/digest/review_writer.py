"""Write a review digest to the brain-dump review area.

Writes the digest in JSON format to the specified review area path.
"""
import json
import os
from datetime import datetime, timezone


def write_review_digest(digest, review_area_path):
    """Write a digest to the brain-dump review area.

    Args:
        digest: dict with the digest structure from build_weekly_digest
        review_area_path: str, path to write the digest file

    Returns:
        str, the path where the digest was written
    """
    # Ensure the directory exists
    os.makedirs(os.path.dirname(review_area_path) if os.path.dirname(review_area_path) else ".", exist_ok=True)

    # Add metadata
    digest_with_metadata = {
        "generated_at": digest.get("generated_at", datetime.now(timezone.utc).isoformat()),
        "summary_count": digest.get("summary_count", 0),
        "project_count": digest.get("project_count", 0),
        "projects": digest.get("projects", {})
    }

    # Write to file
    with open(review_area_path, 'w', encoding='utf-8') as f:
        json.dump(digest_with_metadata, f, indent=2, ensure_ascii=False)

    return review_area_path
