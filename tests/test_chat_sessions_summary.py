"""Tests for chat_sessions.summarize_older -- the local summary of older turns.

The summarizer is always a fake; storage is a temp folder; the provider window is
patched through handoff.window_tokens. Nothing here reaches Ollama.

Run: .venv/bin/python -m unittest tests.test_chat_sessions_summary -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

import chat_sessions  # noqa: E402

RECENT = chat_sessions.CHAT_RECENT_TURNS_KEPT


def _rows(count, marker_upto=0):
    """Alternating user/assistant rows; the first `marker_upto` rows carry a marker (non-plain)."""
    rows = []
    for i in range(count):
        row = {"role": "user" if i % 2 == 0 else "assistant", "text": "m%d " % i + "x" * 200}
        if i < marker_upto:
            row["marker"] = True
        rows.append(row)
    return rows


def _session(transcript, status="active"):
    return {
        "id": "chat-summary-session",
        "status": status,
        "provider": "local",
        "transcript": transcript,
        "startedAt": "2026-12-18T10:00:00Z",
        "lastActivityAt": "2026-12-18T10:00:00Z",
    }


class _Recorder:
    """Fake summarizer: records every text it is given and returns a fixed summary."""

    def __init__(self, reply="SUMMARY"):
        self.calls = []
        self.reply = reply

    def __call__(self, text):
        self.calls.append(text)
        return self.reply


class SummarizeOlderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name)
        # A small window makes the transcript exceed the summary gate.
        patch = mock.patch.object(chat_sessions.handoff, "window_tokens", return_value=100)
        patch.start()
        self.addCleanup(patch.stop)

    def _store(self, session):
        chat_sessions._write_sessions(self.storage, {session["id"]: session})

    def _run(self, session, summarizer):
        self._store(session)
        return chat_sessions.summarize_older(self.storage, session["id"], summarizer=summarizer)

    def test_summary_stored_with_up_to_index_and_no_row_removed(self):
        session = _session(_rows(RECENT + 5))
        fake = _Recorder("SUMMARY")
        result = self._run(session, fake)
        self.assertEqual(result["summary"]["upToIndex"], 5)
        self.assertEqual(result["summary"]["text"], "SUMMARY")
        self.assertIn("at", result["summary"])
        stored = chat_sessions._read_session(self.storage, session["id"])
        self.assertEqual(stored["summary"]["upToIndex"], 5)
        self.assertEqual(len(stored["transcript"]), RECENT + 5)

    def test_summarizer_receives_only_older_plain_rows(self):
        session = _session(_rows(RECENT + 5))
        fake = _Recorder()
        self._run(session, fake)
        self.assertEqual(len(fake.calls), 1)
        text = fake.calls[0]
        self.assertIn("m0 ", text)
        self.assertIn("m4 ", text)
        self.assertNotIn("m5 ", text)
        self.assertNotIn("m24 ", text)

    def test_skipped_when_transcript_fits_window(self):
        with mock.patch.object(chat_sessions.handoff, "window_tokens", return_value=10 ** 9):
            session = _session(_rows(RECENT + 5))
            fake = _Recorder()
            result = self._run(session, fake)
        self.assertEqual(fake.calls, [])
        self.assertIsNone(result.get("summary"))

    def test_skipped_when_no_older_row_is_plain(self):
        session = _session(_rows(RECENT + 5, marker_upto=5))
        fake = _Recorder()
        result = self._run(session, fake)
        self.assertEqual(fake.calls, [])
        self.assertIsNone(result.get("summary"))

    def test_skipped_when_no_older_rows(self):
        session = _session(_rows(RECENT))
        fake = _Recorder()
        result = self._run(session, fake)
        self.assertEqual(fake.calls, [])
        self.assertIsNone(result.get("summary"))

    def test_inactive_session_is_left_alone(self):
        session = _session(_rows(RECENT + 5), status="stopped")
        fake = _Recorder()
        result = self._run(session, fake)
        self.assertEqual(fake.calls, [])
        self.assertIsNone(result.get("summary"))


if __name__ == "__main__":
    unittest.main()
