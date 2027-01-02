"""Tests for wikilinks.py: indexing, search, and link validation.

Run: .venv/bin/python -m unittest test.test_wikilinks -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from wikilinks import Wikilinks


class TestWikilinksIndexing(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.wikilinks = Wikilinks(repo_root=Path(self.tmp_dir))

    def test_index_task_writes_one_page_per_task_id(self):
        result = self.wikilinks.index_task("TASK-1", "Test Task", "Summary")
        self.assertEqual(result["status"], "indexed")
        self.assertTrue((self.wikilinks.history_dir / "TASK-1.md").exists())

    def test_reindexing_updates_the_page(self):
        self.wikilinks.index_task("TASK-1", "Old Title", "Old Summary")
        self.wikilinks.index_task("TASK-1", "New Title", "New Summary")
        content = (self.wikilinks.history_dir / "TASK-1.md").read_text()
        self.assertIn("New Title", content)
        self.assertIn("New Summary", content)

    def test_search_finds_by_task_id(self):
        self.wikilinks.index_task("TASK-42", "Task", "Summary")
        results = self.wikilinks.search("TASK-42")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["taskId"], "TASK-42")

    def test_search_finds_by_title(self):
        self.wikilinks.index_task("TASK-1", "My Task Title", "Summary")
        results = self.wikilinks.search("My Task")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["taskId"], "TASK-1")

    def test_search_finds_by_body_text(self):
        self.wikilinks.index_task("TASK-1", "Title", "Important content here")
        results = self.wikilinks.search("Important content")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["taskId"], "TASK-1")

    def test_search_empty_query_returns_no_results(self):
        self.wikilinks.index_task("TASK-1", "Title", "Summary")
        results = self.wikilinks.search("")
        self.assertEqual(len(results), 0)


class TestWikilinksValidation(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.wikilinks = Wikilinks(repo_root=Path(self.tmp_dir))

    def test_unresolved_link_is_reported_as_finding(self):
        self.wikilinks.index_task("TASK-1", "Task", "See [[TASK-999]]")
        findings = self.wikilinks.validate()
        unresolved = [f for f in findings if f["type"] == "unresolved"]
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(unresolved[0]["taskId"], "TASK-999")

    def test_unresolved_finding_is_dropped_when_target_exists(self):
        self.wikilinks.index_task("TASK-1", "Task", "See [[TASK-2]]")
        # First validate: TASK-2 doesn't exist yet, so there should be an unresolved finding
        findings1 = self.wikilinks.validate()
        unresolved1 = [f for f in findings1 if f["type"] == "unresolved"]
        self.assertEqual(len(unresolved1), 1, "TASK-2 should be unresolved initially")
        # Now create TASK-2
        self.wikilinks.index_task("TASK-2", "Target", "Here")
        # Second validate: TASK-2 now exists, so no unresolved findings
        findings2 = self.wikilinks.validate()
        unresolved2 = [f for f in findings2 if f["type"] == "unresolved"]
        self.assertEqual(len(unresolved2), 0, "TASK-2 should be resolved after indexing")

    def test_slow_link_is_reported_as_finding(self):
        # Set a very low threshold to trigger slow findings
        os.environ["AGENT_MANAGER_LINK_SLOW_MS"] = "0"
        try:
            self.wikilinks = Wikilinks(repo_root=Path(self.tmp_dir))
            self.wikilinks.index_task("TASK-1", "Task", "See [[TASK-2]]")
            self.wikilinks.index_task("TASK-2", "Target", "Here")
            findings = self.wikilinks.validate()
            slow = [f for f in findings if f["type"] == "slow"]
            self.assertTrue(len(slow) > 0)
        finally:
            del os.environ["AGENT_MANAGER_LINK_SLOW_MS"]

    def test_self_reference_is_skipped(self):
        self.wikilinks.index_task("TASK-1", "Task", "See [[TASK-1]]")
        findings = self.wikilinks.validate()
        unresolved = [f for f in findings if f["type"] == "unresolved"]
        self.assertEqual(len(unresolved), 0)


if __name__ == "__main__":
    unittest.main()
