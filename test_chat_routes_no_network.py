"""Route tests that must never reach the network: unknown/ended chat sessions return 404
without calling the core reservation client, and closing a reserved session releases it
through internal_api_client.reserve(session_id, on=False) with no socket opened.

internal_api_client.reserve is replaced with a fake that records its calls, and
socket.create_connection is replaced with a function that fails the test if reached.

Run: .venv/bin/python -m unittest -v test_chat_routes_no_network
"""
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import internal_api_client  # noqa: E402

SID = "chat-no-network-test"


def _session(reserved):
    root = str(app.CORE_REPO_ROOT)
    return {
        "id": SID, "provider": "local", "model": "fake-model", "effort": None,
        "roots": [root], "repoRoot": root, "instancesDir": None, "claudeSessionId": None,
        "transcript": [{"role": "user", "text": "hello"}],
        "status": "active", "startedAt": "2026-10-26T00:00:00Z", "endedAt": None,
        "reserved": reserved,
    }


def _no_socket(*args, **kwargs):
    raise AssertionError("a network connection was attempted during a route test")


class NoNetworkRouteTest(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.app.test_client()
        self.fake_reserve = mock.Mock(return_value={"ok": True})
        patcher = mock.patch.object(internal_api_client, "reserve", self.fake_reserve)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(socket, "create_connection", _no_socket)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_get_unknown_session_is_404_and_never_reserves(self):
        resp = self.client.get("/api/chat/no-such-chat")
        self.assertEqual(resp.status_code, 404)
        self.fake_reserve.assert_not_called()

    def test_close_unknown_session_is_404_and_never_reserves(self):
        resp = self.client.post("/api/chat/no-such-chat/close")
        self.assertEqual(resp.status_code, 404)
        self.fake_reserve.assert_not_called()

    def test_closing_a_reserved_session_releases_once_with_on_false(self):
        chat_sessions._write_sessions(self.storage, {SID: _session(reserved=True)})
        resp = self.client.post(f"/api/chat/{SID}/close")
        self.assertLess(resp.status_code, 500)
        self.fake_reserve.assert_called_once_with(SID, on=False)
        ended = chat_sessions.get_session(self.storage, SID)
        self.assertTrue(ended is None or ended.get("status") != "active")


if __name__ == "__main__":
    unittest.main()
