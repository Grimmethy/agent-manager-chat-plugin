import asyncio
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config as cdc  # noqa: E402
import cletus_freeze_test_support  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply  # noqa: E402
import cletus_voice  # noqa: E402


OWNER = '222'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # not about the freeze gate
    cletus_guard_test_support.hermetic_guard_module()  # the real filter runs, on temporary settings
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


def message(channel, text='hello there'):
    def to_reference(**kwargs):
        return 'ref'
    return types.SimpleNamespace(id=1, content=text, channel=channel,
                                 author=types.SimpleNamespace(id=int(OWNER), bot=False), to_reference=to_reference)


def model(text='Baa. Hello!'):
    def generate(prompt, num_predict=0):
        return {'response': text}
    return generate


class Channel:
    id = 111
    name = 'clanker-ai-tech'

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        return types.SimpleNamespace(id=1)


class OwnerNoticeTests(unittest.TestCase):

    def setUp(self):
        cdc.set_status('connected')
        # The outgoing check passes on the pre-check, then fails once the profile handler is running.
        self.in_profile = False
        self.check_calls = []

        def fake_check(*args, **kwargs):
            self.check_calls.append(args)
            if self.in_profile:
                raise RuntimeError('fingerprint index is gone')
            return None

        async def fake_handle(profile_self, *args, **kwargs):
            self.in_profile = True
            cletus_reply.outgoing_filter.check('send')  # raises RuntimeError

        for target, name, value in (
                (cletus_reply.outgoing_filter, 'check', fake_check),
                (cletus_reply.ccp.CletusCommunityProfile, 'handle_message', fake_handle)):
            patcher = mock.patch.object(target, name, new=value)
            self.addCleanup(patcher.stop)
            patcher.start()

    def run_reply(self, answer_fake):
        patcher = mock.patch.object(cletus_reply, '_answer', new=answer_fake)
        self.addCleanup(patcher.stop)
        patcher.start()
        msg = message(Channel())
        handler = cletus_reply.make_handler(OWNER, model(), lambda: 'Busy lanes: 0', bot_user_id='999')
        asyncio.run(handler.reply(msg))

    def test_owner_is_told_when_the_filter_fails_mid_reply(self):
        calls = []

        async def answer(message, text, allowed='', notify=None):
            calls.append(text)

        with mock.patch.object(cletus_reply.log, 'exception') as logged:
            self.run_reply(answer)

        self.assertIn(cletus_reply.UNAVAILABLE_NOTICE, calls)
        self.assertEqual(cdc.get_status()['state'], 'error')
        self.assertTrue(logged.called)

    def test_failing_notice_is_logged_and_does_not_escape(self):
        async def answer(message, text, allowed='', notify=None):
            raise RuntimeError('send failed too')

        with mock.patch.object(cletus_reply.log, 'exception') as logged:
            self.run_reply(answer)  # must not raise

        self.assertEqual(cdc.get_status()['state'], 'error')
        self.assertGreaterEqual(logged.call_count, 2)


if __name__ == '__main__':
    unittest.main()
