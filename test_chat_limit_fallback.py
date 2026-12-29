"""A Claude usage limit continues the same turn once on the local model (profile fallbackProvider = local). The chat keeps its provider.
A failing local run surfaces its error with no second retry. Stubbed providers; a temporary store; no network.

Run: python3 -m unittest test_chat_limit_fallback -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import accounts  # noqa: E402
import chat_sessions  # noqa: E402
import claude_client  # noqa: E402
import model_stats_client  # noqa: E402


class LimitFallbackTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name) / 'store'
        self.root = tmp.name
        self.sid = chat_sessions.start_new_conversation(self.storage, [self.root], provider='claude', model='sonnet')['id']
        chat = chat_sessions._read_session(self.storage, self.sid)
        chat['fallbackProvider'] = 'local'
        chat_sessions._write_session(self.storage, chat)

    def run_turn(self, claude_error, local_items=None, local_error=None):
        local_calls = []

        def fake_local(session, message, result_box, context=''):
            local_calls.append(session)
            if local_error is not None:
                raise local_error
            for item in local_items or ['local answer']:
                yield item

        def fake_generate(prompt, **_kw):
            raise claude_client.ClaudeClientError(claude_error)

        patches = [
            mock.patch.object(claude_client, 'generate', side_effect=fake_generate),
            mock.patch.object(chat_sessions, '_stream_local', side_effect=fake_local),
            mock.patch.object(accounts, 'load', return_value=[]),
            mock.patch.object(accounts, 'live_label', return_value=None),
            mock.patch.object(model_stats_client, 'record_call'),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return local_calls

    def test_a_usage_limit_continues_the_turn_once_on_local_and_says_so(self):
        local_calls = self.run_turn('Claude usage limit reached for this account')
        events = list(chat_sessions.stream_message(self.storage, self.sid, 'hello'))
        final = [e for e in events if e.get('type') == 'final'][0]['session']
        self.assertEqual(len(local_calls), 1)
        self.assertEqual(local_calls[0]['provider'], 'local')
        self.assertIsNone(local_calls[0]['model'])
        self.assertEqual(final['provider'], 'claude')
        reply = final['transcript'][-1]['text']
        self.assertIn('Claude hit its usage limit', reply)
        self.assertIn('local answer', reply)

    def test_when_the_local_run_also_fails_the_error_surfaces_with_no_second_retry(self):
        local_calls = self.run_turn('Claude usage limit reached', local_error=RuntimeError('local down'))
        with self.assertRaises(RuntimeError):
            list(chat_sessions.stream_message(self.storage, self.sid, 'hello'))
        self.assertEqual(len(local_calls), 1)


if __name__ == '__main__':
    unittest.main()
