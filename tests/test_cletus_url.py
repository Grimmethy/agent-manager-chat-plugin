"""Cletus's _default_post and ollama_client.generate must both read the Ollama URL per call.

The HTTP send (urllib.request.urlopen) is replaced with a fake that records the URL, so
no test reaches a live host.
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

# Make the repo root importable when run as `python3 -m unittest tests.test_cletus_url`
# from the root or from this folder.
_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import test_000_sandbox_home  # noqa: F401
import cletus_model  # noqa: E402
import ollama_client  # noqa: E402

_BODY = json.dumps({"response": "ok", "message": {"content": "ok"}, "done": True}).encode("utf-8")


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._body.splitlines(True))

    def read(self):
        return self._body


class CletusUrlTests(unittest.TestCase):
    def setUp(self):
        self.urls = []

        def fake_urlopen(req, timeout=None):
            self.urls.append(req.get_full_url())
            return _FakeResponse(_BODY)

        patcher = mock.patch("urllib.request.urlopen", fake_urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _post_chat(self):
        return list(cletus_model._default_post({"model": "m", "messages": [], "stream": True}))

    def _generate(self):
        return ollama_client.generate("hi")

    def test_env_change_after_import_is_used_by_both_paths(self):
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://new-host.test:9999"}, clear=False):
            self._post_chat()
            self._generate()
        chat_url, gen_url = self.urls
        self.assertTrue(chat_url.startswith("http://new-host.test:9999"), chat_url)
        self.assertTrue(chat_url.endswith("/api/chat"), chat_url)
        self.assertTrue(gen_url.startswith("http://new-host.test:9999"), gen_url)
        self.assertTrue(gen_url.endswith("/api/generate"), gen_url)

    def test_unset_env_defaults_both_paths_to_localhost(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self._post_chat()
            self._generate()
        chat_url, gen_url = self.urls
        self.assertEqual(chat_url, "http://localhost:11434/api/chat")
        self.assertEqual(gen_url, "http://localhost:11434/api/generate")

    def test_chat_url_is_exact_with_env_override(self):
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://new-host.test:9999"}, clear=False):
            self._post_chat()
        self.assertEqual(self.urls[-1], "http://new-host.test:9999/api/chat")

    def test_generate_url_is_exact_with_env_override(self):
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://new-host.test:9999"}, clear=False):
            self._generate()
        self.assertEqual(self.urls[-1], "http://new-host.test:9999/api/generate")

    def test_each_call_rereads_env(self):
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://host-a.test:1111"}, clear=False):
            self._post_chat()
            self._generate()
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://host-b.test:2222"}, clear=False):
            self._post_chat()
            self._generate()
        self.assertEqual(self.urls[2], "http://host-b.test:2222/api/chat")
        self.assertEqual(self.urls[3], "http://host-b.test:2222/api/generate")

    def test_both_paths_resolve_same_scheme_and_host(self):
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://same-host.test:7777"}, clear=False):
            self._post_chat()
            self._generate()
        chat_url, gen_url = self.urls
        chat_parts = urlsplit(chat_url)
        gen_parts = urlsplit(gen_url)
        self.assertEqual(chat_parts.scheme, gen_parts.scheme)
        self.assertEqual(chat_parts.netloc, gen_parts.netloc)


if __name__ == "__main__":
    unittest.main()
