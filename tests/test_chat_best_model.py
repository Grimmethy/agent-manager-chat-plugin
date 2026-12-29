"""FF-17: owner-page chats start on the first Claude model of best_model.model_order()
and, on a usage limit, answer the same turn with the next Claude model of the order
before the local model. Chats other sessions start, and chats whose model a person
chose, keep their model. Fakes only; no real model is reached.

Run: python3 -m unittest -v tests.test_chat_best_model
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import accounts  # noqa: E402
import best_model  # noqa: E402
import chat_sessions  # noqa: E402
import claude_client  # noqa: E402
import model_stats_client  # noqa: E402

ORDER = ['opus', 'sonnet', 'local']


class OwnerPageRequestTest(unittest.TestCase):
    def test_true_only_for_a_page_start_with_no_model_and_not_read_only(self):
        self.assertTrue(chat_sessions.owner_page_request({'fromPage': True}))
        self.assertTrue(chat_sessions.owner_page_request({'fromPage': True, 'readOnly': False}))

    def test_false_for_other_starts(self):
        self.assertFalse(chat_sessions.owner_page_request({}))
        self.assertFalse(chat_sessions.owner_page_request({'fromPage': 'yes'}))
        self.assertFalse(chat_sessions.owner_page_request({'fromPage': True, 'model': 'sonnet'}))
        self.assertFalse(chat_sessions.owner_page_request({'fromPage': True, 'readOnly': True}))


class OwnerPageChatTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name) / 'store'
        self.root = tmp.name
        self.limited = set()
        self.calls = []
        self.local_calls = []

        def fake_generate(prompt, model=None, **_kw):
            self.calls.append(model)
            if model in self.limited:
                raise claude_client.ClaudeClientError('usage limit reached')
            return {'response': f'reply from {model}', 'thinking': '', 'sessionId': f'sid-{model}', 'model': model}

        def fake_local(session, message, result_box, context=''):
            self.local_calls.append(session)
            yield 'local answer'

        patches = [
            mock.patch.object(best_model, 'model_order', return_value=list(ORDER)),
            mock.patch.object(claude_client, 'generate', side_effect=fake_generate),
            mock.patch.object(chat_sessions, '_stream_local', side_effect=fake_local),
            mock.patch.object(accounts, 'load', return_value=[]),
            mock.patch.object(accounts, 'live_label', return_value=None),
            mock.patch.object(model_stats_client, 'record_call'),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def start(self, **kw):
        return chat_sessions.start_new_conversation(self.storage, [self.root], provider='claude', **kw)

    def turn(self, sid, text='hello'):
        events = list(chat_sessions.stream_message(self.storage, sid, text))
        final = [e for e in events if e.get('type') == 'final'][0]['session']
        return final['transcript'][-1]['text']

    def test_a_page_chat_starts_on_the_first_claude_model(self):
        s = self.start(model='sonnet', owner_page=True)
        self.assertEqual(s['model'], 'opus')
        self.assertTrue(s.get('ownerPage'))

    def test_a_grill_chat_keeps_its_model(self):
        s = self.start(model='sonnet')
        self.assertEqual(s['model'], 'sonnet')
        self.assertNotIn('ownerPage', s)

    def test_opus_limited_goes_on_with_sonnet_and_says_so(self):
        self.limited = {'opus'}
        sid = self.start(model='sonnet', owner_page=True)['id']
        reply = self.turn(sid)
        self.assertTrue(reply.startswith('Answered by sonnet because opus hit its usage limit.\n\n'))
        self.assertIn('reply from sonnet', reply)
        self.assertEqual(self.calls, ['opus', 'sonnet'])
        self.assertEqual(self.local_calls, [])

    def test_next_message_starts_at_opus_again(self):
        self.limited = {'opus'}
        sid = self.start(model='sonnet', owner_page=True)['id']
        self.turn(sid)
        self.limited = set()
        self.calls.clear()
        self.turn(sid, 'again')
        self.assertEqual(self.calls[0], 'opus')

    def test_both_claude_limited_goes_on_with_local(self):
        self.limited = {'opus', 'sonnet'}
        sid = self.start(model='sonnet', owner_page=True)['id']
        reply = self.turn(sid)
        self.assertIn('local answer', reply)
        self.assertEqual(len(self.local_calls), 1)

    def test_a_chosen_model_chat_keeps_its_model_and_does_not_retry(self):
        self.limited = {'sonnet'}
        sid = self.start(model='sonnet')['id']
        with self.assertRaises(claude_client.ClaudeClientError):
            self.turn(sid)
        self.assertEqual(set(self.calls), {'sonnet'})

    def test_a_non_usage_claude_error_still_raises(self):
        def boom(prompt, model=None, **_kw):
            raise claude_client.ClaudeClientError('boom: unexpected failure')
        with mock.patch.object(claude_client, 'generate', side_effect=boom):
            sid = self.start(model='sonnet', owner_page=True)['id']
            with self.assertRaises(claude_client.ClaudeClientError):
                self.turn(sid)

    def test_swap_session_removes_the_owner_mark(self):
        sid = self.start(model='sonnet', owner_page=True)['id']
        swapped = chat_sessions.swap_session(self.storage, sid, 'claude', 'sonnet')
        self.assertNotIn('ownerPage', swapped)


if __name__ == '__main__':
    unittest.main()
