"""Tests for review_history routes via Flask test client.

Run: .venv/bin/python -m unittest test.test_review_history_routes -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import app
from wikilinks import Wikilinks


class TestReviewHistoryRoutes(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        os.environ["REVIEW_HISTORY_DIR"] = self.tmp_dir
        # Re-initialize the wikilinks singleton in the routes module
        import routes.review_history as rh
        rh._wikilinks = Wikilinks(repo_root=Path(self.tmp_dir))
        self.client = app.app.test_client()

    def tearDown(self):
        if "REVIEW_HISTORY_DIR" in os.environ:
            del os.environ["REVIEW_HISTORY_DIR"]

    def test_search_returns_filtered_results(self):
        # Index a task first
        self.client.post(
            "/api/review-history/index",
            json={"taskId": "TASK-1", "title": "Test", "summary": "Summary"},
        )
        resp = self.client.get("/api/review-history/search?q=Test")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["taskId"], "TASK-1")

    def test_page_returns_404_for_unknown_id(self):
        resp = self.client.get("/api/review-history/page/NONEXISTENT")
        self.assertEqual(resp.status_code, 404)

    def test_page_returns_404_for_path_traversal(self):
        resp = self.client.get("/api/review-history/page/../../etc/passwd")
        self.assertEqual(resp.status_code, 404)

    def test_findings_reflect_current_findings(self):
        # Create two tasks, one referencing the other
        self.client.post(
            "/api/review-history/index",
            json={"taskId": "TASK-1", "title": "Task 1", "summary": "See [[TASK-2]]"},
        )
        self.client.post(
            "/api/review-history/index",
            json={"taskId": "TASK-2", "title": "Task 2", "summary": "Here"},
        )
        resp = self.client.get("/api/review-history/findings")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        # TASK-2 exists, so no unresolved findings
        unresolved = [f for f in data if f["type"] == "unresolved"]
        self.assertEqual(len(unresolved), 0)

    def test_index_returns_error_for_missing_task_id(self):
        resp = self.client.post(
            "/api/review-history/index",
            json={"title": "No ID", "summary": "Summary"},
        )
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
