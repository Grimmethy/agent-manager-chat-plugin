"""Unit tests for agent_hosts.resolve_host. Fixture env only; no network."""
import os
import unittest
from unittest import mock

import agent_hosts

MULTI = '[{"host": "a", "url": "http://a.example"}, {"host": "b", "url": "http://b.example"}]'


def _env(**kw):
    return mock.patch.dict(os.environ, kw, clear=True)


class ResolveHostTests(unittest.TestCase):
    def test_known_name_returns_host(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=MULTI):
            self.assertEqual(agent_hosts.resolve_host("b").url, "http://b.example")

    def test_none_with_one_host_returns_it(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URL="http://only.example"):
            host = agent_hosts.resolve_host(None)
            self.assertEqual(host.name, "default")
            self.assertEqual(host.url, "http://only.example")

    def test_none_with_several_hosts_raises_value_error(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=MULTI):
            with self.assertRaises(ValueError) as cm:
                agent_hosts.resolve_host(None)
            self.assertEqual(
                str(cm.exception),
                "2 session agents are configured; pass host=<name> to pick one")

    def test_unknown_name_raises_value_error(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=MULTI):
            with self.assertRaises(ValueError) as cm:
                agent_hosts.resolve_host("zzz")
            self.assertEqual(str(cm.exception), "unknown session agent host 'zzz'")

    def test_none_with_no_hosts_raises_value_error(self):
        with _env():
            with self.assertRaises(ValueError) as cm:
                agent_hosts.resolve_host(None)
            self.assertEqual(
                str(cm.exception),
                "0 session agents are configured; pass host=<name> to pick one")


if __name__ == "__main__":
    unittest.main()
