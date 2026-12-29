import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cletus_owner_turn  # noqa: E402

ON = {'CLETUS_OWNER_ACTS': 'on'}
OWNER = 42


class _Author:
    def __init__(self, id, name='someone', bot=False):
        self.id = id
        self.display_name = name
        self.bot = bot


class _Channel:
    def __init__(self, id=7):
        self.id = id


class _Message:
    def __init__(self, id, content, author_id=OWNER, channel=None):
        self.id = id
        self.content = content
        self.author = _Author(author_id)
        self.channel = channel or _Channel()
        self.reference = None


class OwnerTurnTests(unittest.TestCase):
    def setUp(self):
        cletus_owner_turn._seen_message_ids.clear()
        self.posts = []
        self.adds = []

    def _run(self, coro):
        return __import__('asyncio').run(coro)

    def _patch(self, send_result=None, send_side_effect=None):
        async def fake_post(channel, text):
            self.posts.append(text)
        self.send = mock.Mock(return_value=send_result or {'state': 'ok', 'text': 'hello owner', 'session': {}}, side_effect=send_side_effect)
        self.add = mock.Mock(side_effect=lambda *a, **k: self.adds.append(a) or True)
        return mock.patch.multiple(cletus_owner_turn, _post=fake_post),  mock.patch.object(cletus_owner_turn.chat_sessions, 'send', self.send), mock.patch.object(cletus_owner_turn.cletus_requests, 'add', self.add)

    def _start(self, message, env=ON, **patch_kwargs):
        p1, p2, p3 = self._patch(**patch_kwargs)
        with p1, p2, p3:
            return self._run(cletus_owner_turn.start_owner_turn(message, OWNER, message.channel, env=env))

    def test_switch_accepts_only_true_values(self):
        for value in ['1', 'true', 'on', 'yes', ' YES ', 'True']:
            self.assertTrue(cletus_owner_turn.owner_acts_on({'CLETUS_OWNER_ACTS': value}), value)
        for value in ['0', '', 'off', 'no', 'maybe', 'enabled']:
            self.assertFalse(cletus_owner_turn.owner_acts_on({'CLETUS_OWNER_ACTS': value}), value)
        self.assertFalse(cletus_owner_turn.owner_acts_on({}))

    def test_switch_off_does_not_send(self):
        self.assertFalse(self._start(_Message(1, 'hi'), env={}))
        self.send.assert_not_called() if hasattr(self, 'send') else None
        p1, p2, p3 = self._patch()
        with p1, p2, p3:
            result = self._run(cletus_owner_turn.start_owner_turn(_Message(2, 'hi'), OWNER, _Channel(), env={}))
        self.assertFalse(result)
        self.send.assert_not_called()

    def test_non_owner_does_not_send(self):
        p1, p2, p3 = self._patch()
        with p1, p2, p3:
            result = self._run(cletus_owner_turn.start_owner_turn(_Message(3, 'hi', author_id=99), OWNER, _Channel(), env=ON))
        self.assertFalse(result)
        self.send.assert_not_called()

    def test_empty_words_do_not_send(self):
        p1, p2, p3 = self._patch()
        with p1, p2, p3:
            result = self._run(cletus_owner_turn.start_owner_turn(_Message(4, '   '), OWNER, _Channel(), env=ON))
        self.assertFalse(result)
        self.send.assert_not_called()

    def test_repeated_message_id_sends_once(self):
        msg = _Message(5, 'do it')
        p1, p2, p3 = self._patch()
        with p1, p2, p3:
            first = self._run(cletus_owner_turn.start_owner_turn(msg, OWNER, msg.channel, env=ON))
            second = self._run(cletus_owner_turn.start_owner_turn(msg, OWNER, msg.channel, env=ON))
        self.assertTrue(first)
        self.assertTrue(second)
        self.assertEqual(self.send.call_count, 1)

    def test_ok_posts_reply_and_passes_info_blocks(self):
        msg = _Message(6, 'hello')
        p1, p2, p3 = self._patch()
        with p1, p2, p3:
            self._run(cletus_owner_turn.start_owner_turn(msg, OWNER, msg.channel, env=ON))
        self.assertEqual(self.posts, ['hello owner'])
        self.assertEqual(self.add.call_count, 0)
        kwargs = self.send.call_args.kwargs
        self.assertEqual(self.send.call_args.args[2], 'hello')
        kinds = [kind for kind, _ in kwargs['info_blocks']]
        self.assertEqual(kinds, ['member', 'bot', 'owner_quote'])

    def test_busy_posts_notice_and_keeps_request(self):
        msg = _Message(7, 'later please')
        p1, p2, p3 = self._patch(send_result={'state': 'busy', 'text': '', 'session': None})
        with p1, p2, p3:
            self._run(cletus_owner_turn.start_owner_turn(msg, OWNER, msg.channel, env=ON))
        self.assertEqual(self.posts, [cletus_owner_turn._BUSY_NOTICE])
        self.assertEqual(self.adds, [(7, OWNER, 7, 'later please')])

    def test_limit_posts_notice_and_keeps_request(self):
        msg = _Message(8, 'again')
        p1, p2, p3 = self._patch(send_result={'state': 'limit', 'text': '', 'session': None})
        with p1, p2, p3:
            self._run(cletus_owner_turn.start_owner_turn(msg, OWNER, msg.channel, env=ON))
        self.assertEqual(self.posts, [cletus_owner_turn._BUSY_NOTICE])
        self.assertEqual(len(self.adds), 1)

    def test_send_error_propagates(self):
        msg = _Message(9, 'bad')
        p1, p2, p3 = self._patch(send_side_effect=ValueError('malformed info block'))
        with p1, p2, p3:
            with self.assertRaises(ValueError):
                self._run(cletus_owner_turn.start_owner_turn(msg, OWNER, msg.channel, env=ON))
        self.assertEqual(self.posts, [])


if __name__ == '__main__':
    unittest.main()
