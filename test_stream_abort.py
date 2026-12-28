"""Unit tests for the mid-stream abort signal in internal_api_client.stream_local_turn,
and the chat route's handling of it.

`requests` is mocked throughout; nothing reaches a real dashboard. The route test runs the
real chat route -> chat_sessions.stream_message -> local_tool_client -> stream_local_turn
chain, with only the HTTP response and the preempt call faked.

Run: python3 -m unittest -v test_stream_abort
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import internal_api_client as iac  # noqa: E402
from internal_api_client import InternalApiError, StreamAbortedError  # noqa: E402

TOKEN = "test-token-not-real"
SID = "chat-stream-abort-test"


def _fake_response(lines, raise_after=None):
    """A context-manager response whose iter_lines yields `lines`, then raises
    `raise_after` if given (simulating a dropped connection mid-stream)."""
    resp = mock.MagicMock()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    resp.raise_for_status.return_value = None

    def _iter(decode_unicode=True):
        for line in lines:
            yield line
        if raise_after is not None:
            raise raise_after

    resp.iter_lines.side_effect = _iter
    return resp


def _session():
    root = str(app.CORE_REPO_ROOT)
    return {
        "id": SID, "provider": "local", "model": "fake-model", "effort": None,
        "roots": [root], "repoRoot": root, "instancesDir": None, "claudeSessionId": None,
        "transcript": [{"role": "user", "text": "hello"}],
        "status": "active", "startedAt": "2026-10-26T00:00:00Z", "endedAt": None, "reserved": False,
    }


def _frames(chunks):
    return [json.loads(c[len("data: "):]) for c in "".join(chunks).split("\n\n") if c.startswith("data: ")]


class StreamLocalTurnAbortTests(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {"AGENT_MANAGER_INTERNAL_TOKEN": TOKEN})
        self._env.start()
        self.addCleanup(self._env.stop)

    def test_mid_stream_drop_raises_stream_aborted_error(self):
        drop = requests.exceptions.ChunkedEncodingError("connection broken")
        resp = _fake_response(['data: {"type": "chunk", "text": "hi"}'], raise_after=drop)
        with mock.patch.object(iac.requests, "request", return_value=resp):
            items = []
            with self.assertRaises(StreamAbortedError) as cm:
                for item in iac.stream_local_turn(prompt="x"):
                    items.append(item)
        self.assertIsInstance(cm.exception, InternalApiError)
        self.assertEqual(items, [{"type": "chunk", "text": "hi"}])
        self.assertIs(cm.exception.__cause__, drop)
        self.assertNotIn(TOKEN, str(cm.exception))

    def test_existing_internal_api_error_handler_still_catches_abort(self):
        drop = requests.exceptions.ConnectionError("reset")
        resp = _fake_response([], raise_after=drop)
        caught = None
        with mock.patch.object(iac.requests, "request", return_value=resp):
            try:
                for _ in iac.stream_local_turn(prompt="x"):
                    pass
            except InternalApiError as e:
                caught = e
        self.assertIsInstance(caught, StreamAbortedError)

    def test_clean_stream_completes_without_raising(self):
        lines = [
            'data: {"type": "chunk", "text": "a"}',
            "",
            'data: {"type": "final", "text": "a"}',
        ]
        resp = _fake_response(lines)
        with mock.patch.object(iac.requests, "request", return_value=resp):
            items = list(iac.stream_local_turn(prompt="x"))
        self.assertEqual([i["type"] for i in items], ["chunk", "final"])

    def test_connection_phase_failure_is_not_a_stream_abort(self):
        with mock.patch.object(iac.requests, "request",
                               side_effect=requests.exceptions.ConnectionError("refused")):
            with self.assertRaises(InternalApiError) as cm:
                list(iac.stream_local_turn(prompt="x"))
        self.assertNotIsInstance(cm.exception, StreamAbortedError)


class ChatRouteAbortTests(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {"AGENT_MANAGER_INTERNAL_TOKEN": TOKEN})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.storage = Path(tempfile.mkdtemp())
        for target, value in ((app, "CHAT_STORAGE_DIR"),):
            p = mock.patch.object(target, value, self.storage)
            p.start()
            self.addCleanup(p.stop)
        chat_sessions._write_sessions(self.storage, {SID: _session()})
        p2 = mock.patch.object(iac, "preempt", return_value=[])
        p2.start()
        self.addCleanup(p2.stop)
        self.client = app.app.test_client()

    def test_mid_stream_drop_sends_exactly_one_error_frame_and_nothing_after(self):
        drop = requests.exceptions.ChunkedEncodingError("connection broken")
        resp = _fake_response(['data: {"type": "chunk", "text": "hi"}'], raise_after=drop)
        with mock.patch.object(iac.requests, "request", return_value=resp):
            r = self.client.post(f"/api/chat/{SID}/message", json={"message": "hi"}, buffered=False)
            chunks = [bytes(c).decode() for c in r.response]
        frames = _frames(chunks)
        self.assertEqual([f["type"] for f in frames][-1:], ["error"], chunks)
        self.assertEqual(sum(1 for f in frames if f["type"] == "error"), 1)
        self.assertIn("stream aborted mid-stream", frames[-1]["error"])
        self.assertNotIn(TOKEN, "".join(chunks))


if __name__ == "__main__":
    unittest.main()
