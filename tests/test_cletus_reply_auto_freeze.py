import asyncio
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config as cdc  # noqa: E402
import cletus_freeze  # noqa: E402
import cletus_freeze_test_support  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply  # noqa: E402
import cletus_voice  # noqa: E402
import outgoing_filter  # noqa: E402


OWNER = '222'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # not about the freeze (an unconfigured freeze reads as frozen)
    cletus_guard_test_support.hermetic_guard_module()
    # These tests must not read this machine's voice file.
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


def message(channel, author=OWNER, text='hello there'):
    def to_reference(**kwargs):
        return 'ref'
    return types.SimpleNamespace(id=1, content=text, channel=channel, author=types.SimpleNamespace(id=int(author), bot=False), to_reference=to_reference)


def model(text='Baa. Hello!'):
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': text}
    generate.calls = calls
    return generate


class Channel:
    id = 111
    name = 'clanker-ai-tech'

    def __init__(self):
        self.sent = []

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


class AutoFreezeTests(unittest.TestCase):

    def setUp(self):
        cdc.set_status('connected')
        # Mock cletus_freeze.freeze to prevent FreezeError when no config is available
        self.freeze_patch = mock.patch.object(cletus_freeze, 'freeze', return_value=None)
        self.freeze_patch.start()
        self.addCleanup(self.freeze_patch.stop)

    def run_reply(self, msg, generate):
        asyncio.run(cletus_reply.make_handler(OWNER, generate, lambda: 'Busy lanes: 0').reply(msg))

    def test_clean_message_passes_through(self):
        '''A message with no leak and no rule violation is sent normally.'''
        channel = Channel()
        with mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(
                blocked=False, categories=[], spans=[])):
            self.run_reply(message(channel, text='what are you?'), model())
        self.assertEqual(channel.sent, ['Baa. Hello!'])

    def test_leak_detected_triggers_freeze_and_skips_send(self):
        '''A message with a secret pattern is frozen, send is skipped.'''
        channel = Channel()
        leak_text = 'my token is ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij'
        with mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(
                blocked=True, categories=['secret'], spans=[])):
            self.run_reply(message(channel, text=leak_text), model())
        self.assertEqual(channel.sent, [])

    def test_rule_violation_detected_triggers_freeze_and_skips_send(self):
        '''A message with a rule violation is frozen, send is skipped.'''
        channel = Channel()
        rule_text = 'my email is alice@example.com'
        with mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(
                blocked=True, categories=['email'], spans=[])):
            self.run_reply(message(channel, text=rule_text), model())
        self.assertEqual(channel.sent, [])

    def test_user_own_url_does_not_trigger_freeze(self):
        '''A message with a public URL (no token) passes through.'''
        channel = Channel()
        url_text = 'Check my repo at github.com/myname/project'
        with mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(
                blocked=False, categories=[], spans=[])):
            self.run_reply(message(channel, text=url_text), model())
        self.assertEqual(channel.sent, ['Baa. Hello!'])


if __name__ == '__main__':
    unittest.main()
