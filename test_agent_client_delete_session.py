"""Regression test: _delete_session_from_host must pass the Host object to read_token."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import agent_client


class _FakeHost:
    def __init__(self, name):
        self.name = name
        self.url = "http://127.0.0.1:9"


class DeleteSessionReadTokenTest(unittest.TestCase):
    def setUp(self):
        self.host = _FakeHost("stale-host")
        self.get_host = mock.Mock(return_value=self.host)
        self.read_token = mock.Mock(return_value=None)
        self.resp = mock.Mock()
        self.resp.raise_for_status = mock.Mock()
        self.delete = mock.Mock(return_value=self.resp)

        import agent_hosts
        self._patches = [
            mock.patch.object(agent_hosts, "get_host", self.get_host),
            mock.patch.object(agent_hosts, "read_token", self.read_token),
            mock.patch.object(agent_client.requests, "delete", self.delete),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_read_token_receives_host_object_not_string(self):
        result = agent_client._delete_session_from_host("stale-host", "sess-1")
        self.assertTrue(result)
        self.read_token.assert_called_once()
        arg = self.read_token.call_args[0][0]
        self.assertIs(arg, self.host)
        self.assertNotIsInstance(arg, str)
        self.delete.assert_called_once()

    def test_stale_zero_turn_session_cleanup_does_not_raise(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
        sessions = [{"id": "sess-2", "host": "stale-host",
                     "createdAt": old, "lastActivityAt": None}]
        deleted = agent_client._cleanup_stale_sessions(sessions)
        self.assertEqual(deleted, 1)
        self.read_token.assert_called_once()
        self.assertIs(self.read_token.call_args[0][0], self.host)


if __name__ == "__main__":
    unittest.main()
