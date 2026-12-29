"""Tests for chat_sessions info_blocks rendering and the send() result states.

Run: python3 -m unittest test_chat_sessions_send
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import chat_sessions  # noqa: E402


def _claude_session(root):
    return {
        "id": "sess-send-test",
        "repoRoot": root,
        "roots": [root],
        "claudeSessionId": "cli-sid",
        "claudeWrites": True,
        "transcript": [],
    }


class InfoBlocksRenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.gen = mock.patch.object(chat_sessions.claude_client, "generate",
                                     return_value={"response": "ok", "sessionId": "cli-sid", "model": "m"})
        self.mock_gen = self.gen.start()
        self.addCleanup(self.gen.stop)
        for target in (
            mock.patch.object(chat_sessions.model_stats_client, "record_call"),
            mock.patch.object(chat_sessions.accounts, "live_label", return_value=None),
            mock.patch.object(chat_sessions.claude_client, "claude_session_file", return_value=None),
        ):
            target.start()
            self.addCleanup(target.stop)

    def _prompt(self):
        return self.mock_gen.call_args[0][0]

    def test_without_info_blocks_prompt_is_unchanged(self):
        chat_sessions._send_claude(_claude_session(self.tmp), "hello", Path(self.tmp))
        prompt = self._prompt()
        self.assertNotIn(chat_sessions._INFO_BLOCKS_LABEL, prompt)
        self.assertTrue(prompt.endswith("hello"))

    def test_info_blocks_are_labelled_in_prompt(self):
        chat_sessions._send_claude(_claude_session(self.tmp), "hello", Path(self.tmp),
                                   info_blocks=[("note", "x")])
        prompt = self._prompt()
        self.assertIn(chat_sessions._INFO_BLOCKS_LABEL, prompt)
        self.assertIn("[note] x", prompt)
        self.assertTrue(prompt.endswith("hello"))

    def test_malformed_info_block_raises(self):
        with self.assertRaises(ValueError):
            chat_sessions._send_claude(_claude_session(self.tmp), "hello", Path(self.tmp),
                                       info_blocks=["x"])


class SendStatesTest(unittest.TestCase):
    def _send_with(self, stream_mock):
        with mock.patch.object(chat_sessions, "stream_message", stream_mock):
            return chat_sessions.send(Path("/tmp"), "sid", "hi")

    def test_ok_state_for_completed_turn(self):
        events = [{"type": "final", "session": {"transcript": [{"role": "assistant", "text": "hi there"}]}}]
        result = self._send_with(mock.Mock(return_value=iter(events)))
        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["text"], "hi there")

    def test_busy_state_without_raising(self):
        result = self._send_with(mock.Mock(side_effect=chat_sessions.ChatBusyError("busy")))
        self.assertEqual(result["state"], "busy")

    def test_limit_state_without_raising(self):
        result = self._send_with(mock.Mock(side_effect=RuntimeError("usage limit reached")))
        self.assertEqual(result["state"], "limit")

    def test_other_errors_propagate(self):
        with self.assertRaises(RuntimeError):
            self._send_with(mock.Mock(side_effect=RuntimeError("boom")))


class StreamMessageBusyLockTest(unittest.TestCase):
    def test_stream_message_still_raises_when_busy(self):
        sid = "sess-busy-lock"
        session = {"id": sid, "status": "active", "transcript": []}
        chat_sessions._busy_sessions.add(sid)
        self.addCleanup(chat_sessions._busy_sessions.discard, sid)
        with mock.patch.object(chat_sessions, "_read_session", return_value=session):
            with self.assertRaises(chat_sessions.ChatBusyError):
                list(chat_sessions.stream_message(Path(tempfile.mkdtemp()), sid, "hi"))


if __name__ == "__main__":
    unittest.main()
