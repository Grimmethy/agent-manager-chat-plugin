"""Tests for the wakeOnEvents chat setting accessors in chat_sessions.py.

Run: .venv/bin/python -m unittest tests.test_chat_sessions_wakeonevents -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

import chat_sessions  # noqa: E402


def _active(chat_id):
    return {
        "id": chat_id,
        "status": "active",
        "startedAt": "2026-12-18T10:00:00Z",
        "lastActivityAt": "2026-12-18T10:00:00Z",
        "transcript": [],
    }


class WakeOnEventsGetter(unittest.TestCase):
    def test_missing_field_is_off(self):
        self.assertFalse(chat_sessions.wake_on_events({"id": "chat-a"}))

    def test_stored_true_reads_true(self):
        self.assertTrue(chat_sessions.wake_on_events({"id": "chat-a", "wakeOnEvents": True}))

    def test_stored_false_reads_false(self):
        self.assertFalse(chat_sessions.wake_on_events({"id": "chat-a", "wakeOnEvents": False}))

    def test_truthy_non_bool_is_off(self):
        self.assertFalse(chat_sessions.wake_on_events({"id": "chat-a", "wakeOnEvents": "yes"}))
        self.assertFalse(chat_sessions.wake_on_events({"id": "chat-a", "wakeOnEvents": 1}))


class WakeOnEventsSetter(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.storage = Path(self._tmp.name)
        chat_sessions._write_sessions(self.storage, {"chat-a": _active("chat-a")})

    def _stored(self):
        return chat_sessions._read_session(self.storage, "chat-a")

    def test_set_true_is_read_back_true_from_storage(self):
        result = chat_sessions.set_wake_on_events(self.storage, "chat-a", True)
        self.assertIn("session", result)
        self.assertIs(result["session"]["wakeOnEvents"], True)
        self.assertTrue(chat_sessions.wake_on_events(self._stored()))

    def test_stored_true_survives_reload_from_disk(self):
        chat_sessions._write_sessions(self.storage, {"chat-a": {**_active("chat-a"), "wakeOnEvents": True}})
        self.assertTrue(chat_sessions.wake_on_events(self._stored()))

    def test_set_false_after_true_reads_false_from_storage(self):
        chat_sessions.set_wake_on_events(self.storage, "chat-a", True)
        chat_sessions.set_wake_on_events(self.storage, "chat-a", False)
        self.assertFalse(chat_sessions.wake_on_events(self._stored()))

    def test_non_true_value_stores_off(self):
        chat_sessions.set_wake_on_events(self.storage, "chat-a", True)
        chat_sessions.set_wake_on_events(self.storage, "chat-a", "yes")
        self.assertIs(self._stored()["wakeOnEvents"], False)
        self.assertFalse(chat_sessions.wake_on_events(self._stored()))

    def test_busy_session_returns_busy_and_changes_nothing(self):
        with mock.patch.object(chat_sessions, "_busy_sessions", {"chat-a"}):
            result = chat_sessions.set_wake_on_events(self.storage, "chat-a", True)
        self.assertEqual(result, {"busy": True})
        self.assertFalse(chat_sessions.wake_on_events(self._stored()))

    def test_missing_session_returns_none(self):
        self.assertIsNone(chat_sessions.set_wake_on_events(self.storage, "chat-missing", True))

    def test_inactive_session_returns_none_and_stays_off(self):
        ended = {**_active("chat-b"), "status": "archived"}
        chat_sessions._write_sessions(self.storage, {"chat-b": ended})
        self.assertIsNone(chat_sessions.set_wake_on_events(self.storage, "chat-b", True))
        self.assertFalse(chat_sessions.wake_on_events(chat_sessions._read_session(self.storage, "chat-b")))


if __name__ == "__main__":
    unittest.main()
