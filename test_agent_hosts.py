"""Unit tests for agent_hosts. Fixture env and temp files only; fake tokens; no network."""
import os
import tempfile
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


class HostsTests(unittest.TestCase):
    def test_non_empty_plural_returned_and_singular_ignored(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=MULTI,
                  AGENT_MANAGER_SESSION_AGENT_URL="http://singular.example"):
            names = [h.name for h in agent_hosts.hosts()]
            urls = [h.url for h in agent_hosts.hosts()]
            self.assertEqual(names, ["a", "b"])
            self.assertNotIn("http://singular.example", urls)
            self.assertNotIn("default", names)

    def test_empty_plural_falls_back_to_singular(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS="   ",
                  AGENT_MANAGER_SESSION_AGENT_URL="http://singular.example/"):
            hs = agent_hosts.hosts()
            self.assertEqual(len(hs), 1)
            self.assertEqual(hs[0].name, "default")
            self.assertEqual(hs[0].url, "http://singular.example")

    def test_invalid_plural_json_yields_no_hosts(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS="not json"):
            self.assertEqual(agent_hosts.hosts(), [])

    def test_non_list_plural_yields_no_hosts(self):
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS='{"host": "a", "url": "http://a"}'):
            self.assertEqual(agent_hosts.hosts(), [])

    def test_first_duplicate_host_name_wins(self):
        raw = ('[{"host": "a", "url": "http://first.example/"}, '
               '{"host": "a", "url": "http://second.example"}]')
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=raw):
            hs = agent_hosts.hosts()
            self.assertEqual(len(hs), 1)
            self.assertEqual(hs[0].url, "http://first.example")

    def test_entries_missing_host_or_url_are_skipped(self):
        raw = ('[{"host": "", "url": "http://x"}, {"url": "http://y"}, '
               '{"host": "ok", "url": "http://ok.example"}, "junk"]')
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=raw):
            self.assertEqual([h.name for h in agent_hosts.hosts()], ["ok"])

    def test_token_file_key_is_read_into_host(self):
        raw = '[{"host": "a", "url": "http://a", "tokenFile": "/tmp/fake-token"}]'
        with _env(AGENT_MANAGER_SESSION_AGENT_URLS=raw):
            self.assertEqual(agent_hosts.hosts()[0].token_file, "/tmp/fake-token")


class ReadTokenTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "token.txt")

    def _write(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_readable_token_file_wins_over_static_and_is_reread(self):
        host = agent_hosts.Host(name="a", url="http://a", token_file=self.path,
                                token="static-fake")
        self._write("file-fake-1\n")
        self.assertEqual(agent_hosts.read_token(host), "file-fake-1")
        self._write("file-fake-2")
        self.assertEqual(agent_hosts.read_token(host), "file-fake-2")

    def test_unreadable_token_file_yields_none_not_static(self):
        host = agent_hosts.Host(name="a", url="http://a",
                                token_file=os.path.join(self._tmp.name, "missing"),
                                token="static-fake")
        self.assertIsNone(agent_hosts.read_token(host))

    def test_empty_token_file_yields_none(self):
        host = agent_hosts.Host(name="a", url="http://a", token_file=self.path,
                                token="static-fake")
        self._write("   \n")
        self.assertIsNone(agent_hosts.read_token(host))

    def test_static_token_used_when_no_token_file(self):
        host = agent_hosts.Host(name="a", url="http://a", token_file=None,
                                token="static-fake")
        self.assertEqual(agent_hosts.read_token(host), "static-fake")

    def test_no_token_anywhere_yields_none(self):
        host = agent_hosts.Host(name="a", url="http://a", token_file=None, token=None)
        self.assertIsNone(agent_hosts.read_token(host))


if __name__ == "__main__":
    unittest.main()
