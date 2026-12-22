'''Tests for Cletus's Discord replies. Run with: python -m unittest test_cletus_reply'''
import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_voice
import asyncio
import types
import unittest
from unittest import mock

import cletus_discord_config as cdc
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_reply as cr
import outgoing_filter

OWNER = '222'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # these tests are not about the freeze (an unconfigured freeze reads as frozen)
    cletus_guard_test_support.hermetic_guard_module()
    # These tests must not read this machine's voice file or file a task about it.
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class Channel:
    id = 111
    name = 'clanker-ai-tech'

    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        if self.fail:
            raise ConnectionError('send refused')
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


def message(channel, author=OWNER, text='hello there', bot=False):
    return types.SimpleNamespace(id=1, content=text, channel=channel, to_reference=lambda **k: 'ref', author=types.SimpleNamespace(id=int(author), bot=bot))


def model(text='Baa. Hello!'):
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': text}
    generate.calls = calls
    return generate


class ReplyTests(unittest.TestCase):
    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        self.check = allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def run_reply(self, msg, generate):
        asyncio.run(cr.make_handler(OWNER, generate, lambda: 'Busy lanes: 0').reply(msg))

    def test_owner_message_gets_one_reply_in_that_channel(self):
        channel, generate = Channel(), model()
        self.run_reply(message(channel, text='what are you?'), generate)
        self.assertEqual(channel.sent, ['Baa. Hello!'])
        self.assertIn('what are you?', generate.calls[0])
        self.assertIn('Cletus', generate.calls[0])

    def test_the_answer_is_a_discord_reply_that_notifies_the_asker_once(self):
        channel = Channel()
        sends = []

        async def send(text, **reply):
            sends.append(reply)
            return types.SimpleNamespace(id=len(sends))
        channel.send = send
        self.run_reply(message(channel), model('a' * 2500))
        self.assertEqual(sends, [{'reference': 'ref', 'mention_author': True}, {}])

    def test_member_bot_and_empty_messages_get_nothing(self):
        for msg_args in ({'author': '333'}, {'bot': True}, {'text': '   '}):
            channel, generate = Channel(), model()
            self.run_reply(message(channel, **msg_args), generate)
            self.assertEqual((channel.sent, generate.calls), ([], []))

    def test_a_reply_the_filter_blocks_is_not_sent(self):
        channel = Channel()
        # Only the model's words are blocked; the fixed notice that says so passes the guard like any other text.
        self.check.side_effect = lambda text, allowed='': types.SimpleNamespace(blocked='secret plan' in text)
        with mock.patch.object(outgoing_filter, 'rewrite', side_effect=lambda text, verdict, allowed='': None if verdict.blocked else text):
            self.run_reply(message(channel), model('the secret plan'))
        self.assertEqual(channel.sent, [cr.BLOCKED_NOTICE])

    def test_no_privacy_check_means_no_model_answer_and_a_fixed_notice(self):
        channel, generate = Channel(), model()
        self.check.side_effect = RuntimeError('fingerprint index unavailable')
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_reply(message(channel), generate)
        self.assertEqual((channel.sent, generate.calls), ([cr.UNAVAILABLE_NOTICE], []))
        self.assertEqual(cdc.get_status()['state'], 'error')

    def test_model_failure_is_said_in_the_channel_and_no_cloud_model_is_tried(self):
        calls = []

        def broken(prompt, num_predict=0):
            calls.append(prompt)
            raise OSError('model away')
        channel = Channel()
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_reply(message(channel), broken)
        self.assertEqual(len(calls), 1)
        self.assertIn("couldn't generate a reply", channel.sent[0])

    def test_send_failure_is_logged_and_shown_then_cleared_by_the_next_good_reply(self):
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_reply(message(Channel(fail=True)), model())
        self.assertEqual(cdc.get_status()['state'], 'error')
        self.assertIn('ConnectionError', cdc.get_status()['detail'])
        self.run_reply(message(Channel()), model())
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_long_reply_is_split_to_discord_limit(self):
        channel = Channel()
        self.run_reply(message(channel), model('a' * 4500))
        self.assertEqual([len(part) for part in channel.sent], [2000, 2000, 500])

    def test_a_gateway_event_is_answered(self):
        channel = Channel()

        async def run():
            handler = cr.make_handler(OWNER, model(), lambda: 'Busy lanes: 0')
            handler('message', message(channel))
            handler('reaction', None)
            await asyncio.gather(*[t for t in asyncio.all_tasks() if t is not asyncio.current_task()])
        asyncio.run(run())
        self.assertEqual(channel.sent, ['Baa. Hello!'])


if __name__ == '__main__':
    unittest.main()
