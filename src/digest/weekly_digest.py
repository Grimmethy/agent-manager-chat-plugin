"""Build a weekly digest from daily summaries.

Groups brain-dump entries by project and thread. Each entry includes member,
link, routing, content, and timestamp.
"""
from collections import defaultdict
from datetime import datetime, timezone


def build_weekly_digest(daily_summaries):
    """Build a weekly digest from a list of daily summaries.

    Args:
        daily_summaries: list of dicts, each representing a daily summary.
            Each dict should have:
                - "entries": list of brain-dump entry dicts
                - "timestamp": ISO format timestamp

    Returns:
        A dict grouped by project and thread:
            {
                "generated_at": ISO timestamp,
                "summary_count": int,
                "project_count": int,
                "projects": {
                    "project_name": {
                        "thread": [
                            {
                                "member": str,
                                "link": str,
                                "routing": str,
                                "content": str,
                                "timestamp": str
                            }
                        ]
                    }
                }
            }
    """
    if not daily_summaries:
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary_count": 0,
            "project_count": 0,
            "projects": {}
        }

    # Collect all entries from the last 7 daily summaries
    all_entries = []
    for summary in daily_summaries[-7:]:
        if "entries" in summary:
            all_entries.extend(summary["entries"])

    # Group by project and thread
    projects = defaultdict(lambda: defaultdict(list))
    for entry in all_entries:
        project = entry.get("project", "untagged")
        thread = entry.get("thread", "untagged")
        
        # Build the entry dict with required fields
        entry_dict = {
            "member": entry.get("person", "unknown"),
            "link": entry.get("link", f"discord://thread/{entry.get('thread', '')}"),
            "routing": entry.get("routing", "brain-dump"),
            "content": entry.get("content", ""),
            "timestamp": entry.get("timestamp", datetime.now(timezone.utc).isoformat())
        }
        
        projects[project][thread].append(entry_dict)

    # Convert to regular dict
    projects_dict = {}
    for project, threads in projects.items():
        projects_dict[project] = dict(threads)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary_count": len(daily_summaries),
        "project_count": len(projects),
        "projects": projects_dict
    }
