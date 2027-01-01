"""Regression and branch tests for _delete_session_from_host and the 24h cleanup cutoff."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import requests

import agent_client

_NOW = datetime(2026, 1, 2, 12, 0, 0, tzinfo=timezone.utc)


class _FixedDatetime(datetime):
    """datetime subclass whose now() returns a fixed instant, for the cleanup cutoff."""

    @classmethod
    def now(cls, tz=None):
        return _NOW if tz is None else _NOW.astimezone(tz)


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

    def _run_cleanup(self, sessions):
        """Run _cleanup_stale_sessions with the clock fixed at _NOW."""
        with mock.patch.object(agent_client, "datetime", _FixedDatetime):
            return agent_client._cleanup_stale_sessions(sessions)

    @staticmethod
    def _session(created_at, last_activity=None, sid="sess-x"):
        return {"id": sid, "host": "stale-host",
                "createdAt": created_at.isoformat(),
                "lastActivityAt": last_activity}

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

    def test_bearer_header_sent_when_token_present(self):
        self.read_token.return_value = "fake-token-123"
        result = agent_client._delete_session_from_host("stale-host", "sess-1")
        self.assertTrue(result)
        headers = self.delete.call_args[1]["headers"]
        self.assertEqual(headers.get("Authorization"), "Bearer fake-token-123")

    def test_no_authorization_header_when_token_none(self):
        self.read_token.return_value = None
        result = agent_client._delete_session_from_host("stale-host", "sess-1")
        self.assertTrue(result)
        headers = self.delete.call_args[1]["headers"]
        self.assertNotIn("Authorization", headers)

    def test_missing_host_returns_false_without_delete(self):
        self.get_host.return_value = None
        result = agent_client._delete_session_from_host("stale-host", "sess-1")
        self.assertFalse(result)
        self.delete.assert_not_called()

    def test_connection_error_returns_false(self):
        self.delete.side_effect = requests.ConnectionError("refused")
        result = agent_client._delete_session_from_host("stale-host", "sess-1")
        self.assertFalse(result)

    def test_http_error_returns_false(self):
        self.resp.raise_for_status.side_effect = requests.HTTPError("500")
        result = agent_client._delete_session_from_host("stale-host", "sess-1")
        self.assertFalse(result)

    def test_session_exactly_24h_old_is_kept(self):
        # created_at == cutoff: the >= comparison keeps it.
        deleted = self._run_cleanup([self._session(_NOW - timedelta(hours=24))])
        self.assertEqual(deleted, 0)
        self.delete.assert_not_called()

    def test_session_older_than_24h_is_deleted(self):
        deleted = self._run_cleanup(
            [self._session(_NOW - timedelta(hours=24, seconds=1))])
        self.assertEqual(deleted, 1)
        self.delete.assert_called_once()

    def test_session_just_under_24h_is_kept(self):
        deleted = self._run_cleanup(
            [self._session(_NOW - timedelta(hours=23, minutes=59, seconds=59))])
        self.assertEqual(deleted, 0)
        self.delete.assert_not_called()

    def test_session_with_last_activity_is_kept_even_when_old(self):
        deleted = self._run_cleanup(
            [self._session(_NOW - timedelta(hours=72),
                           last_activity=(_NOW - timedelta(hours=70)).isoformat())])
        self.assertEqual(deleted, 0)
        self.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
