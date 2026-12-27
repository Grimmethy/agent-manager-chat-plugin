'''Tests for the owner-only address rule: Cletus answers an owner message in a server only when it names him, mentions him or replies to his message. Run with: python -m unittest test_cletus_owner_address'''
import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import asyncio
import datetime
import types
import unittest
from unittest import mock

import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_reply as cr
import cletus_voice
import outgoing_filter as of

OWNER, ME, MEMBER = 222, 999, 333
SERVER = object()  # a message in a server has a guild; a direct message has none


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()
    cletus_guard_test_support.hermetic_guard_module()
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class Channel:
    id = 1
    name = 'clanker-ai-tech'

    def __init__(self):
        self.sent = []

    async def history(self, limit=None, before=None):
        for _ in ():
            yield _

    async def send(self, text, **reply):
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


def message(words, server=True, mentions=(), reference=None, attachments=()):
    channel = Channel()
    m = types.SimpleNamespace(id=30, content=words, jump_url='https://discord.test/c/1/30', attachments=list(attachments),
                              created_at=datetime.datetime(2026, 12, 27, 10, 30),
                              author=types.SimpleNamespace(id=OWNER, display_name='Owner', bot=False),
                              mentions=list(mentions), reference=reference, channel=channel, flags=None,
                              to_reference=lambda **k: 'ref')
    if server:
        m.guild = SERVER
    return m


def run(msg):
    """Send one owner message through the handler; return (generate calls, sent texts)."""
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': 'Sure.'}
    with mock.patch.object(of, 'check', return_value=types.SimpleNamespace(blocked=False)):
        asyncio.run(cr.make_handler(str(OWNER), generate, lambda: 'Busy lanes: 0', bot_user_id=ME).reply(msg))
    return calls, msg.channel.sent


class OwnerAddressTests(unittest.TestCase):

    def test_an_unnamed_owner_message_gets_no_reply_and_no_model_call(self):
        with self.assertLogs('cletus_reply', level='INFO') as logs:
            calls, sent = run(message('what did I say about terminals?'))
        self.assertEqual(calls, [])
        self.assertEqual(sent, [])
        self.assertTrue(any('stayed quiet' in line for line in logs.output))

    def test_the_quiet_log_line_has_no_message_text(self):
        with self.assertLogs('cletus_reply', level='INFO') as logs:
            run(message('secret words about the plan'))
        self.assertFalse(any('secret words' in line for line in logs.output))

    def test_a_name_at_the_start_is_answered(self):
        calls, _ = run(message('Cletus, what did I say about terminals?'))
        self.assertEqual(len(calls), 1)

    def test_a_name_in_the_middle_is_answered(self):
        calls, _ = run(message('hey Cletus what is up'))
        self.assertEqual(len(calls), 1)

    def test_a_mention_of_him_is_answered(self):
        calls, _ = run(message('what did I say?', mentions=[types.SimpleNamespace(id=ME)]))
        self.assertEqual(len(calls), 1)

    def test_a_reply_to_his_message_is_answered(self):
        ref = types.SimpleNamespace(resolved=types.SimpleNamespace(author=types.SimpleNamespace(id=ME)), cached_message=None)
        calls, _ = run(message('and what about that?', reference=ref))
        self.assertEqual(len(calls), 1)

    def test_an_owner_reply_to_another_person_without_his_name_is_quiet(self):
        ref = types.SimpleNamespace(resolved=types.SimpleNamespace(author=types.SimpleNamespace(id=MEMBER)), cached_message=None)
        calls, sent = run(message('I agree with that', reference=ref))
        self.assertEqual(calls, [])
        self.assertEqual(sent, [])

    def test_only_the_message_content_counts_for_the_name(self):
        att = [types.SimpleNamespace(filename='Cletus-notes.txt')]
        calls, _ = run(message('what did I say about terminals?', attachments=att))
        self.assertEqual(calls, [])

    def test_a_direct_message_is_always_answered(self):
        calls, _ = run(message('what did I say about terminals?', server=False))
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()
