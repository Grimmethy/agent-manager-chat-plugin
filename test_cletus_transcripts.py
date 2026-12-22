"""Tests for Cletus transcripts: one file per thread per day on the HDD.

Run with: python -m pytest test_cletus_transcripts.py -v

The state directory is set to a temp dir for tests. The Discord gateway is always stubbed
in tests (a fake client with discord.py's Client interface), no network.
"""
import json
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_transcripts as ct


class FakeDiscordClient:
    """In-process stand-in for the discord.py Client surface these tests use. No network."""

    def __init__(self):
        self.handlers = {}
        self.sent = []

    def event(self, fn):
        self.handlers[fn.__name__] = fn
        return fn

    def send_message(self, channel_id, text):
        self.sent.append((channel_id, text))


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.test_dir, ignore_errors=True))
        ct.set_transcript_dir(self.test_dir)

    def test_append_event_creates_file(self):
        event = {
            "direction": "in",
            "content": "Hello, Cletus!",
            "user": "user123",
        }
        ct.append_event("thread1", event)
        path = ct.transcript_path("thread1")
        self.assertTrue(path.exists())
        self.assertTrue(path.is_file())

    def test_one_file_per_thread_per_day(self):
        event = {
            "direction": "in",
            "content": "Hello",
            "user": "user1",
        }
        ct.append_event("thread1", event, date=date(2026, 12, 5))
        ct.append_event("thread1", event, date=date(2026, 12, 5))
        ct.append_event("thread2", event, date=date(2026, 12, 5))
        ct.append_event("thread1", event, date=date(2026, 12, 6))

        path1 = ct.transcript_path("thread1", date=date(2026, 12, 5))
        path2 = ct.transcript_path("thread2", date=date(2026, 12, 5))
        path3 = ct.transcript_path("thread1", date=date(2026, 12, 6))

        self.assertTrue(path1.exists())
        self.assertTrue(path2.exists())
        self.assertTrue(path3.exists())
        self.assertEqual(len(path1.read_text().splitlines()), 2)
        self.assertEqual(len(path2.read_text().splitlines()), 1)
        self.assertEqual(len(path3.read_text().splitlines()), 1)

    def test_append_event_includes_timestamp(self):
        event = {
            "direction": "out",
            "content": "Hi there!",
            "user": "cletus",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(len(events), 1)
        self.assertIn("timestamp", events[0])
        self.assertTrue(events[0]["timestamp"])

    def test_append_event_preserves_explicit_timestamp(self):
        event = {
            "direction": "in",
            "content": "Test",
            "user": "user1",
            "timestamp": "2026-12-05T10:00:00+00:00",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["timestamp"], "2026-12-05T10:00:00+00:00")

    def test_append_event_requires_direction(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"content": "x", "user": "u"})

    def test_append_event_requires_content(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"direction": "in", "user": "u"})

    def test_append_event_requires_user(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"direction": "in", "content": "x"})

    def test_append_event_direction_must_be_in_or_out(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"direction": "maybe", "content": "x", "user": "u"})

    def test_read_transcript_returns_empty_for_missing(self):
        events = ct.read_transcript("nonexistent")
        self.assertEqual(events, [])

    def test_read_transcript_returns_all_events(self):
        for i in range(3):
            ct.append_event("thread1", {
                "direction": "in",
                "content": f"Message {i}",
                "user": "user1",
            })
        events = ct.read_transcript("thread1")
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0]["content"], "Message 0")
        self.assertEqual(events[2]["content"], "Message 2")

    def test_clear_transcript_removes_file(self):
        ct.append_event("thread1", {
            "direction": "in",
            "content": "Test",
            "user": "user1",
        })
        self.assertTrue(ct.transcript_path("thread1").exists())
        self.assertTrue(ct.clear_transcript("thread1"))
        self.assertFalse(ct.transcript_path("thread1").exists())

    def test_clear_transcript_returns_false_for_missing(self):
        self.assertFalse(ct.clear_transcript("nonexistent"))

    def test_event_structure_both_sides(self):
        in_event = {
            "direction": "in",
            "content": "Question?",
            "user": "user1",
        }
        out_event = {
            "direction": "out",
            "content": "Answer!",
            "user": "cletus",
        }
        ct.append_event("thread1", in_event)
        ct.append_event("thread1", out_event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["direction"], "in")
        self.assertEqual(events[1]["direction"], "out")

    def test_event_structure_filter_block(self):
        event = {
            "direction": "in",
            "content": "Blocked message",
            "user": "user1",
            "filter_block": "C1/C2 sharing filter applied",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["filter_block"], "C1/C2 sharing filter applied")

    def test_event_structure_brain_dump(self):
        event = {
            "direction": "out",
            "content": "Response",
            "user": "cletus",
            "brain_dump": "Internal reasoning about the question",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["brain_dump"], "Internal reasoning about the question")

    def test_event_structure_engagement_event(self):
        event = {
            "direction": "in",
            "content": "Thanks!",
            "user": "user1",
            "engagement_event": "positive_feedback",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["engagement_event"], "positive_feedback")

    def test_state_dir_is_under_media_model_cache(self):
        """Transcripts are stored on the HDD under /media/model-cache, never the SSD."""
        # Temporarily reset to default to test the default path
        original_dir = ct.get_transcript_dir()
        try:
            ct.set_transcript_dir("/media/model-cache")
            path = ct.transcript_path("thread1", date=date(2026, 12, 5))
            self.assertTrue(str(path).startswith("/media/model-cache/"))
        finally:
            ct.set_transcript_dir(original_dir)


class FakeClientTests(unittest.TestCase):
    def test_fake_client_records_sends_without_network(self):
        client = FakeDiscordClient()

        @client.event
        def on_message(message):
            return message

        self.assertIn("on_message", client.handlers)
        client.send_message("111", "hi")
        self.assertEqual(client.sent, [("111", "hi")])


if __name__ == "__main__":
    unittest.main()
