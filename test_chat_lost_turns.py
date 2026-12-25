"""Tests for the `lost` flag on stored assistant turns (HUB0028 1/3).

An assistant turn stored empty or footer-only carries lost: true; a normal reply
carries lost: false; user turns never carry the key.

Run: .venv/bin/python -m unittest test_chat_lost_turns -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import chat_sessions  # noqa: E402
import app  # noqa: E402


class LostFlagTest(unittest.TestCase):
    def setUp(self):
        self._stats_patch = mock.patch.object(chat_sessions.model_stats_client, "record_call")
        self._stats_patch.start()
        self.addCleanup(self._stats_patch.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.storage_dir = Path(self.tmp.name)

    def _seed(self):
        root = str(app.CORE_REPO_ROOT)
        session = {
            "id": "chat-lost-session",
            "provider": "local",
            "repoRoot": root,
            "roots": [root],
            "transcript": [],
            "status": "active",
        }
        chat_sessions._write_sessions(self.storage_dir, {session["id"]: session})
        return session["id"]

    def _run_turn(self, events):
        session_id = self._seed()

        def fake_stream(**kwargs):
            yield from events

        with mock.patch.object(chat_sessions.local_tool_client, "stream_plan_with_tools", fake_stream):
            list(chat_sessions.stream_message(self.storage_dir, session_id, "hi"))
        return chat_sessions._read_sessions(self.storage_dir)[session_id]["transcript"]

    def test_empty_reply_is_stored_lost(self):
        transcript = self._run_turn([
            {"type": "final", "response": "", "turnsUsed": 1, "forcedSummary": False},
        ])
        assistant = transcript[-1]
        self.assertEqual(assistant["role"], "assistant")
        self.assertIs(assistant["lost"], True)

    def test_footer_only_reply_is_stored_lost(self):
        footer = "TASK-REF: HUB0293"
        transcript = self._run_turn([
            {"type": "chunk", "text": footer},
            {"type": "final", "response": footer, "turnsUsed": 1, "forcedSummary": False},
        ])
        assistant = transcript[-1]
        self.assertEqual(assistant["role"], "assistant")
        self.assertIs(assistant["lost"], True)

    def test_normal_reply_is_stored_not_lost(self):
        reply = "This is a complete answer with real text in it."
        transcript = self._run_turn([
            {"type": "chunk", "text": reply},
            {"type": "final", "response": reply, "turnsUsed": 2, "forcedSummary": False},
        ])
        assistant = transcript[-1]
        self.assertIs(assistant["lost"], False)

    def test_user_turn_never_carries_lost(self):
        reply = "This is a complete answer with real text in it."
        transcript = self._run_turn([
            {"type": "chunk", "text": reply},
            {"type": "final", "response": reply, "turnsUsed": 2, "forcedSummary": False},
        ])
        user = [t for t in transcript if t.get("role") == "user"]
        self.assertTrue(user)
        for row in user:
            self.assertNotIn("lost", row)


if __name__ == "__main__":
    unittest.main()
