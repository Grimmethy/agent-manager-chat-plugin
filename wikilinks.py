"""Wikilinks owner for review history.

This module owns:
- The review-history pages directory (one page per reviewed task)
- The link-findings.json file (unresolved or slow links)

A wikilink is a [[task-id]] reference. When a task is reviewed, we write
a page for it. Each run validates all wikilinks in all pages. Unresolved
or slow links are reported as findings.

The directory and threshold come from env config:
- REVIEW_HISTORY_DIR (default: .review-history)
- AGENT_MANAGER_LINK_SLOW_MS (default: 500)

Nothing is specific to a host or a person.
"""
import json
import os
import re
import time
from pathlib import Path
from typing import Any

# Default config
DEFAULT_HISTORY_DIR = ".review-history"
DEFAULT_LINK_SLOW_MS = 500

# Regex to find [[task-id]] wikilinks
WIKILINK_PATTERN = re.compile(r"\[\[([A-Z]+-\d+)\]\]")


class Wikilinks:
    """Owns review-history pages and link-findings.json."""

    def __init__(self, repo_root: Path | None = None):
        self.repo_root = repo_root or Path.cwd()
        self.history_dir = self.repo_root / os.environ.get(
            "REVIEW_HISTORY_DIR", DEFAULT_HISTORY_DIR
        )
        self.slow_ms = int(
            os.environ.get("AGENT_MANAGER_LINK_SLOW_MS", str(DEFAULT_LINK_SLOW_MS))
        )
        self.findings_file = self.history_dir / "link-findings.json"
        self.history_dir.mkdir(parents=True, exist_ok=True)

    def index_task(self, task_id: str, title: str, summary: str) -> dict[str, Any]:
        """Index a reviewed task by writing one page.

        Returns the page path and status.
        """
        page_path = self.history_dir / f"{task_id}.md"
        content = f"# {title}\n\n{summary}\n\nTask ID: {task_id}\n"
        page_path.write_text(content, encoding="utf-8")
        return {"taskId": task_id, "page": str(page_path), "status": "indexed"}

    def search(self, query: str) -> list[dict[str, Any]]:
        """Search pages by id, title, or body text."""
        results = []
        if not query:
            return results

        query_lower = query.lower()
        for page_path in self.history_dir.glob("*.md"):
            content = page_path.read_text(encoding="utf-8")
            # Check if task_id, title, or body contains query
            if (
                query_lower in page_path.stem.lower()
                or query_lower in content.lower()
            ):
                # Extract title from first line
                title = content.split("\n")[0].lstrip("# ").strip()
                results.append(
                    {
                        "taskId": page_path.stem,
                        "title": title,
                        "page": str(page_path),
                    }
                )
        return results

    def get_page(self, task_id: str) -> str | None:
        """Get a page by task_id. Returns None if not found."""
        # Path traversal protection
        if ".." in task_id or "/" in task_id or "\\" in task_id:
            return None
        page_path = self.history_dir / f"{task_id}.md"
        if page_path.exists():
            return page_path.read_text(encoding="utf-8")
        return None

    def validate(self) -> list[dict[str, Any]]:
        """Validate all wikilinks in all pages.

        Returns a list of findings (unresolved or slow links).
        """
        findings = []
        pages = list(self.history_dir.glob("*.md"))

        for page_path in pages:
            content = page_path.read_text(encoding="utf-8")
            links = WIKILINK_PATTERN.findall(content)

            for link in links:
                # Skip self-references
                if link == page_path.stem:
                    continue

                target_path = self.history_dir / f"{link}.md"
                start = time.monotonic()

                if not target_path.exists():
                    findings.append(
                        {
                            "type": "unresolved",
                            "taskId": link,
                            "sourcePage": str(page_path),
                            "message": f"[[{link}]] does not exist",
                        }
                    )
                else:
                    # Check resolution time
                    elapsed_ms = (time.monotonic() - start) * 1000
                    if elapsed_ms > self.slow_ms:
                        findings.append(
                            {
                                "type": "slow",
                                "taskId": link,
                                "sourcePage": str(page_path),
                                "elapsedMs": round(elapsed_ms, 2),
                                "message": f"[[{link}]] resolved in {elapsed_ms:.2f}ms (threshold: {self.slow_ms}ms)",
                            }
                        )

        # Save findings to file
        self.findings_file.write_text(
            json.dumps(findings, indent=2), encoding="utf-8"
        )
        return findings

    def get_findings(self) -> list[dict[str, Any]]:
        """Get current findings from link-findings.json."""
        if self.findings_file.exists():
            return json.loads(self.findings_file.read_text(encoding="utf-8"))
        return []
