"""Tests for the local hand-off window (AC-121): handoff.py must follow the pinned Ollama num_ctx.

Run from the repo root:  python3 -m unittest -v test_handoff_window.py
No network and no model: urllib's urlopen is mocked for the generate() request check.
"""
import json
import os
import unittest
from unittest import mock

import handoff
import ollama_client

WINDOW_ENV = "AGENT_MANAGER_CHAT_LOCAL_WINDOW_TOKENS"
LANE_ENV = "AGENT_MANAGER_LANE_NUM_CTX"


def _env_without(*names):
    return {k: v for k, v in os.environ.items() if k not in names}


def _row(text):
    return {"role": "user", "text": text, "timestamp": "2026-01-01T00:00:00Z"}


class LocalWindowTest(unittest.TestCase):
    def test_local_window_equals_pinned_num_ctx_when_env_unset(self):
        with mock.patch.dict(os.environ, _env_without(WINDOW_ENV, LANE_ENV), clear=True):
            self.assertEqual(handoff.window_tokens("local"), ollama_client.pinned_num_ctx())
            self.assertEqual(handoff.window_tokens("local"), 49152)

    def test_invalid_or_nonpositive_local_env_falls_back_to_pinned(self):
        for bad in ("not-a-number", "0", "-5"):
            env = _env_without(LANE_ENV)
            env[WINDOW_ENV] = bad
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(handoff.window_tokens("local"), ollama_client.pinned_num_ctx())

    def test_local_threshold_is_half_the_pinned_window(self):
        with mock.patch.dict(os.environ, _env_without(WINDOW_ENV, LANE_ENV), clear=True):
            half_tokens = ollama_client.pinned_num_ctx() // 2
            half_chars = half_tokens * 4  # estimate_tokens = ceil(chars / 4)
            self.assertFalse(handoff.needs_summary([_row("x" * (half_chars - 4))], "local"))
            self.assertFalse(handoff.needs_summary([_row("x" * half_chars)], "local"))
            self.assertTrue(handoff.needs_summary([_row("x" * (half_chars + 4))], "local"))


class GenerateRequestOptionTest(unittest.TestCase):
    def test_generate_request_option_is_pinned_value(self):
        fake = mock.MagicMock()
        fake.__enter__.return_value.read.return_value = b'{"response": "ok", "done_reason": "stop"}'
        with mock.patch.dict(os.environ, _env_without(LANE_ENV), clear=True), \
                mock.patch("ollama_client.urllib.request.urlopen", return_value=fake) as urlopen:
            ollama_client.generate("hi")
            pinned = ollama_client.pinned_num_ctx()
        req = urlopen.call_args[0][0]
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body["options"]["num_ctx"], pinned)
        self.assertEqual(pinned, 49152)


if __name__ == "__main__":
    unittest.main()
