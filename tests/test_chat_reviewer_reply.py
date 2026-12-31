"""waiting_since / waitingSince: the chat panel reports when the last user turn
started if the assistant has not replied yet.

Covers acceptance lines 1 and 2 of the parent task:
  1. ``waiting_since(transcript)`` returns the timestamp of the last user entry
     when no assistant entry follows it, ``None`` otherwise.
  2. ``get_session`` exposes that value as ``waitingSince`` on the session dict.

Pattern: same as ``test_chat_turn_timings.py`` -- ``tempfile.TemporaryDirectory`` for
storage, ``mock.patch.object`` for the test-patched targets. The reviewer profession
comes from ``tests/test_chat_sessions_profession.py`` (``"developer"``).
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import chat_sessions  # noqa: E402


REVIEWER_PROFESSION = "developer"  # from tests/test_chat_sessions_profession.py


def _make_session(transcript=None, profession=None):
    """Build a minimal active session with the given transcript (default empty)."""
    session = {
        "id": "s1",
        "title": "t",
        "repoRoot": "/tmp",
        "roots": ["/tmp"],
        "provider": "local",
        "status": "active",
        "transcript": transcript or [],
        "createdAt": "2026-12-18T10:00:00Z",
        "updatedAt": "2026-12-18T10:00:00Z",
    }
    if profession is not None:
        session["profession"] = profession
    return session


class WaitingSinceHelperTest(unittest.TestCase):
    """Unit tests for the pure ``waiting_since`` helper (acceptance line 1)."""

    def test_empty_transcript_returns_none(self):
        self.assertIsNone(chat_sessions.waiting_since([]))

    def test_none_transcript_returns_none(self):
        self.assertIsNone(chat_sessions.waiting_since(None))

    def test_last_entry_is_assistant_returns_none(self):
        """A reply already followed the user turn -- no waiting state."""
        transcript = [
            {"role": "user", "text": "hi", "timestamp": "2026-12-18T10:00:00Z"},
            {"role": "assistant", "text": "hello", "timestamp": "2026-12-18T10:00:01Z"},
        ]
        self.assertIsNone(chat_sessions.waiting_since(transcript))

    def test_last_entry_is_user_returns_its_timestamp(self):
        """The user spoke and the assistant has not replied yet."""
        ts = "2026-12-18T10:00:00Z"
        transcript = [
            {"role": "assistant", "text": "earlier", "timestamp": "2026-12-18T09:00:00Z"},
            {"role": "user", "text": "hi", "timestamp": ts},
        ]
        self.assertEqual(chat_sessions.waiting_since(transcript), ts)

    def test_only_user_entry_returns_its_timestamp(self):
        transcript = [
            {"role": "user", "text": "hi", "timestamp": "2026-12-18T10:00:00Z"},
        ]
        self.assertEqual(
            chat_sessions.waiting_since(transcript), "2026-12-18T10:00:00Z"
        )

    def test_user_then_assistant_then_user_returns_last_user_timestamp(self):
        """A new user turn after a reply resets the waiting state."""
        ts = "2026-12-18T11:00:00Z"
        transcript = [
            {"role": "user", "text": "first", "timestamp": "2026-12-18T10:00:00Z"},
            {"role": "assistant", "text": "reply", "timestamp": "2026-12-18T10:00:01Z"},
            {"role": "user", "text": "follow-up", "timestamp": ts},
        ]
        self.assertEqual(chat_sessions.waiting_since(transcript), ts)

    def test_system_entries_between_user_and_end_are_skipped(self):
        """A system note after the user turn does not count as an assistant reply."""
        ts = "2026-12-18T10:00:00Z"
        transcript = [
            {"role": "user", "text": "hi", "timestamp": ts},
            {"role": "system", "text": "note"},
        ]
        self.assertEqual(chat_sessions.waiting_since(transcript), ts)

    def test_user_entry_without_timestamp_is_skipped(self):
        """A malformed user entry without a timestamp falls through to an earlier one."""
        transcript = [
            {"role": "user", "text": "old", "timestamp": "2026-12-18T09:00:00Z"},
            {"role": "user", "text": "no-ts"},
        ]
        self.assertEqual(chat_sessions.waiting_since(transcript), "2026-12-18T09:00:00Z")


class WaitingSinceSessionStateTest(unittest.TestCase):
    """``get_session`` carries ``waitingSince`` on the returned dict (acceptance line 2)."""

    def setUp(self):
        self._stats = mock.patch.object(chat_sessions.model_stats_client, "record_call")
        self._stats.start()
        self.addCleanup(self._stats.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.storage = Path(self.tmp.name)

    def _store(self, session):
        chat_sessions._write_sessions(self.storage, {"s1": session})

    def test_waiting_since_exposed_when_last_entry_is_user(self):
        ts = "2026-12-18T10:00:00Z"
        session = _make_session(
            transcript=[
                {"role": "user", "text": "hi", "timestamp": ts},
            ],
            profession=REVIEWER_PROFESSION,
        )
        self._store(session)
        result = chat_sessions.get_session(self.storage, "s1")
        self.assertIsNotNone(result)
        self.assertEqual(result["waitingSince"], ts)

    def test_waiting_since_is_none_when_last_entry_is_assistant(self):
        """A reply already followed the user turn -- the state is not 'waiting'."""
        session = _make_session(
            transcript=[
                {"role": "user", "text": "hi", "timestamp": "2026-12-18T10:00:00Z"},
                {"role": "assistant", "text": "hello", "timestamp": "2026-12-18T10:00:01Z"},
            ],
            profession=REVIEWER_PROFESSION,
        )
        self._store(session)
        result = chat_sessions.get_session(self.storage, "s1")
        self.assertIsNotNone(result)
        self.assertIsNone(result["waitingSince"])

    def test_waiting_since_is_none_for_empty_transcript(self):
        session = _make_session(transcript=[], profession=REVIEWER_PROFESSION)
        self._store(session)
        result = chat_sessions.get_session(self.storage, "s1")
        self.assertIsNotNone(result)
        self.assertIsNone(result["waitingSince"])

    def test_key_present_even_when_none(self):
        """The key is always set on the session dict, never absent."""
        session = _make_session(
            transcript=[
                {"role": "assistant", "text": "hi", "timestamp": "2026-12-18T10:00:00Z"},
            ],
            profession=REVIEWER_PROFESSION,
        )
        self._store(session)
        result = chat_sessions.get_session(self.storage, "s1")
        self.assertIn("waitingSince", result)
        self.assertIsNone(result["waitingSince"])

    def test_nonexistent_session_returns_none(self):
        self.assertIsNone(chat_sessions.get_session(self.storage, "ghost"))


if __name__ == "__main__":
    unittest.main()
