"""Tests for the weekly community-ideas digest (FF-8).

Run with: python -m pytest tests/test_weekly_digest.py

The Discord gateway is always stubbed in tests (a fake client with discord.py's Client interface),
no network.
"""
import json
import os
import socket
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_community_profile as ccp
from src.digest import build_weekly_digest, write_review_digest, record_decision


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class BuildWeeklyDigestTests(NoNetworkTestCase):
    def test_empty_summaries_returns_empty_digest(self):
        digest = build_weekly_digest([])
        self.assertEqual(digest["summary_count"], 0)
        self.assertEqual(digest["project_count"], 0)
        self.assertEqual(digest["projects"], {})
        self.assertIn("generated_at", digest)

    def test_groups_entries_by_project_and_thread(self):
        summaries = [
            {
                "entries": [
                    {"person": "Alice", "thread": "thread-1", "project": "proj-1", "content": "Idea 1", "timestamp": "2026-01-01T00:00:00Z"},
                    {"person": "Bob", "thread": "thread-2", "project": "proj-1", "content": "Idea 2", "timestamp": "2026-01-01T00:00:00Z"},
                ]
            },
            {
                "entries": [
                    {"person": "Carol", "thread": "thread-1", "project": "proj-2", "content": "Idea 3", "timestamp": "2026-01-02T00:00:00Z"},
                ]
            },
        ]
        digest = build_weekly_digest(summaries)
        self.assertEqual(digest["summary_count"], 2)
        self.assertEqual(digest["project_count"], 2)
        self.assertIn("proj-1", digest["projects"])
        self.assertIn("proj-2", digest["projects"])
        self.assertEqual(len(digest["projects"]["proj-1"]["thread-1"]), 1)
        self.assertEqual(len(digest["projects"]["proj-1"]["thread-2"]), 1)
        self.assertEqual(len(digest["projects"]["proj-2"]["thread-1"]), 1)

    def test_entry_has_required_fields(self):
        summaries = [
            {
                "entries": [
                    {"person": "Alice", "thread": "thread-1", "project": "proj-1", "content": "Idea 1", "timestamp": "2026-01-01T00:00:00Z"},
                ]
            },
        ]
        digest = build_weekly_digest(summaries)
        entry = digest["projects"]["proj-1"]["thread-1"][0]
        self.assertIn("member", entry)
        self.assertIn("link", entry)
        self.assertIn("routing", entry)
        self.assertIn("content", entry)
        self.assertIn("timestamp", entry)
        self.assertEqual(entry["member"], "Alice")
        self.assertEqual(entry["content"], "Idea 1")

    def test_only_last_7_summaries_are_included(self):
        summaries = []
        for i in range(10):
            summaries.append({
                "entries": [
                    {"person": f"Person{i}", "thread": "thread-1", "project": "proj-1", "content": f"Idea {i}", "timestamp": f"2026-01-0{i+1}T00:00:00Z"},
                ]
            })
        digest = build_weekly_digest(summaries)
        self.assertEqual(digest["summary_count"], 10)
        # Only the last 7 should be included
        entries = digest["projects"]["proj-1"]["thread-1"]
        self.assertEqual(len(entries), 7)
        self.assertEqual(entries[0]["member"], "Person3")
        self.assertEqual(entries[-1]["member"], "Person9")

    def test_untagged_entries_go_to_untagged_project(self):
        summaries = [
            {
                "entries": [
                    {"person": "Alice", "thread": "thread-1", "content": "Idea 1", "timestamp": "2026-01-01T00:00:00Z"},
                ]
            },
        ]
        digest = build_weekly_digest(summaries)
        self.assertIn("untagged", digest["projects"])


class WriteReviewDigestTests(NoNetworkTestCase):
    def test_writes_json_to_file(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            temp_path = f.name
        
        try:
            digest = {
                "generated_at": "2026-01-01T00:00:00Z",
                "summary_count": 7,
                "project_count": 2,
                "projects": {"proj-1": {"thread-1": []}}
            }
            result_path = write_review_digest(digest, temp_path)
            self.assertEqual(result_path, temp_path)
            
            with open(temp_path, 'r') as f:
                written = json.load(f)
            
            self.assertEqual(written["generated_at"], "2026-01-01T00:00:00Z")
            self.assertEqual(written["summary_count"], 7)
            self.assertEqual(written["project_count"], 2)
        finally:
            os.unlink(temp_path)

    def test_creates_directory_if_needed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            review_path = os.path.join(tmpdir, "subdir", "digest.json")
            digest = {
                "generated_at": "2026-01-01T00:00:00Z",
                "summary_count": 0,
                "project_count": 0,
                "projects": {}
            }
            result_path = write_review_digest(digest, review_path)
            self.assertTrue(os.path.exists(result_path))


class RecordDecisionTests(NoNetworkTestCase):
    def test_records_keep_decision(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            temp_path = f.name
        
        try:
            decision = record_decision("entry-1", "keep", "owner-1", temp_path)
            self.assertEqual(decision["decision"], "keep")
            self.assertEqual(decision["owner_id"], "owner-1")
            self.assertIn("timestamp", decision)
            
            # Verify it was written to file
            with open(temp_path, 'r') as f:
                data = json.load(f)
            self.assertEqual(data["decisions"]["entry-1"]["decision"], "keep")
        finally:
            os.unlink(temp_path)

    def test_records_drop_decision(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            temp_path = f.name
        
        try:
            decision = record_decision("entry-1", "drop", "owner-1", temp_path)
            self.assertEqual(decision["decision"], "drop")
        finally:
            os.unlink(temp_path)

    def test_invalid_decision_raises_value_error(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            temp_path = f.name
        
        try:
            with self.assertRaises(ValueError):
                record_decision("entry-1", "maybe", "owner-1", temp_path)
        finally:
            os.unlink(temp_path)

    def test_accumulates_decisions(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            temp_path = f.name
        
        try:
            record_decision("entry-1", "keep", "owner-1", temp_path)
            record_decision("entry-2", "drop", "owner-1", temp_path)
            
            with open(temp_path, 'r') as f:
                data = json.load(f)
            self.assertEqual(len(data["decisions"]), 2)
            self.assertEqual(data["decisions"]["entry-1"]["decision"], "keep")
            self.assertEqual(data["decisions"]["entry-2"]["decision"], "drop")
        finally:
            os.unlink(temp_path)


class DailySummaryTriggerTests(NoNetworkTestCase):
    def test_on_daily_summary_increments_counter(self):
        handler_called = []
        def handler():
            handler_called.append(True)
        
        profile = ccp.CletusCommunityProfile(
            owner_id="owner-1",
            outreach_poster=None,
            weekly_digest_handler=handler
        )
        
        # First 6 summaries should not trigger
        for i in range(6):
            result = profile.on_daily_summary()
            self.assertFalse(result)
            self.assertEqual(len(handler_called), 0)
        
        # 7th summary should trigger
        result = profile.on_daily_summary()
        self.assertTrue(result)
        self.assertEqual(len(handler_called), 1)

    def test_counter_resets_after_trigger(self):
        handler_called = []
        def handler():
            handler_called.append(True)
        
        profile = ccp.CletusCommunityProfile(
            owner_id="owner-1",
            outreach_poster=None,
            weekly_digest_handler=handler
        )
        
        # Trigger first digest
        for i in range(7):
            profile.on_daily_summary()
        self.assertEqual(len(handler_called), 1)
        
        # Next 6 should not trigger
        for i in range(6):
            profile.on_daily_summary()
        self.assertEqual(len(handler_called), 1)
        
        # 7th after reset should trigger again
        profile.on_daily_summary()
        self.assertEqual(len(handler_called), 2)


if __name__ == "__main__":
    unittest.main()
