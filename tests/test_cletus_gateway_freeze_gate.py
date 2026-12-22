'''Tests for the freeze gate (cletus_freeze_gate) and its call at the top of cletus_reply's handler. Fakes only: no Discord, no model.'''
import asyncio
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_freeze  # noqa: E402
import cletus_freeze_gate  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply  # noqa: E402

OWNER = '7' * 18  # fake IDs built at runtime
MEMBER = '5' * 18


class _Author:
    def __init__(self, id_):
        self.id = id_
        self.bot = False


class _Channel:
    id = 11
    parent_id = None

    def __init__(self):
        self.sent = []

    async def send(self, text, **kwargs):
        self.sent.append(text)


class _Message:
    _next = 100

    def __init__(self, author_id, content, channel):
        _Message._next += 1
        self.id = _Message._next
        self.author = _Author(author_id)
        self.content = content
        self.channel = channel
        self.webhook_id = None

    def to_reference(self, fail_if_not_exists=False):
        return None


class GateBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = os.path.join(tmp.name, 'freeze.json')
        self.config = os.path.join(tmp.name, 'freeze.toml')
        with open(self.config, 'w', encoding='utf-8') as f:
            f.write('state_path = ' + json.dumps(self.state) + '\nowner_user_id = ' + json.dumps(OWNER) + '\n')
        patch = mock.patch.dict(os.environ, {cletus_freeze.CONFIG_ENV: self.config})
        patch.start()
        self.addCleanup(patch.stop)
        cletus_freeze_gate._noticed = None
        cletus_guard_test_support.hermetic_guard(self)  # a reply that gets through the gate reads the privacy settings
        self.channel = _Channel()
        self.sent = []

    async def send(self, message, text):
        self.sent.append(text)

    def msg(self, author, content):
        return _Message(author, content, self.channel)

    def admit(self, author, content):
        return asyncio.run(cletus_freeze_gate.admit(self.msg(author, content), OWNER, self.send))

    def freeze(self, reason='test'):
        cletus_freeze.freeze(reason)


class GateTests(GateBase):
    def test_unfrozen_passes_everything(self):
        self.assertTrue(self.admit(MEMBER, 'hello'))
        self.assertTrue(self.admit(OWNER, 'hello'))
        self.assertTrue(self.admit(OWNER, '!release'))
        self.assertEqual(self.sent, [])

    def test_frozen_drops_a_member_message_without_any_notice(self):
        self.freeze()
        self.assertFalse(self.admit(MEMBER, 'hello'))
        self.assertFalse(self.admit(MEMBER, '!release'))
        self.assertEqual(self.sent, [])

    def test_frozen_drops_an_owner_message_that_is_not_a_command(self):
        self.freeze()
        self.assertFalse(self.admit(OWNER, 'hello'))
        self.assertEqual(self.sent, [cletus_freeze_gate.FROZEN_NOTICE])

    def test_frozen_owner_release_and_freeze_commands_pass(self):
        self.freeze()
        self.assertTrue(self.admit(OWNER, '!release'))
        self.assertTrue(self.admit(OWNER, '!FREEZE leak seen'))
        self.assertEqual(self.sent, [])

    def test_one_notice_per_freeze_and_a_new_freeze_notifies_again(self):
        self.freeze('first')
        self.admit(OWNER, 'a')
        self.admit(OWNER, 'b')
        self.assertEqual(len(self.sent), 1)
        cletus_freeze.release(OWNER)
        self.assertTrue(self.admit(OWNER, 'c'))
        self.freeze('second')
        self.admit(OWNER, 'd')
        self.admit(OWNER, 'e')
        self.assertEqual(len(self.sent), 2)

    def test_unreadable_state_fails_closed_with_one_notice(self):
        with open(self.state, 'w', encoding='utf-8') as f:
            f.write('{not json')
        with self.assertLogs('cletus_freeze', 'ERROR'):
            self.assertFalse(self.admit(MEMBER, 'hello'))
            self.assertFalse(self.admit(OWNER, 'hello'))
            self.assertFalse(self.admit(OWNER, 'again'))
        self.assertEqual(self.sent, [cletus_freeze_gate.FROZEN_NOTICE])

    def test_a_missing_config_file_fails_closed_for_everyone_but_the_owner_commands(self):
        missing = os.path.join(os.path.dirname(self.config), 'absent', 'freeze.toml')
        with mock.patch.dict(os.environ, {cletus_freeze.CONFIG_ENV: missing}), self.assertLogs('cletus_freeze', 'ERROR'):
            self.assertFalse(self.admit(MEMBER, 'hello'))
            self.assertFalse(self.admit(OWNER, 'hello'))
        self.assertEqual(self.sent, [cletus_freeze_gate.FROZEN_NOTICE])

    def test_a_state_check_that_raises_fails_closed(self):
        with mock.patch.object(cletus_freeze, 'get_state', side_effect=RuntimeError('boom')), self.assertLogs('cletus_freeze_gate', 'ERROR'):
            self.assertFalse(self.admit(OWNER, 'hello'))
        self.assertEqual(len(self.sent), 1)

    def test_a_failed_notice_send_is_recorded_and_still_drops(self):
        self.freeze()

        async def broken(message, text):
            raise OSError('no send')
        with mock.patch.object(cletus_freeze_gate.cdc, 'set_status') as status, self.assertLogs('cletus_freeze_gate', 'ERROR'):
            self.assertFalse(asyncio.run(cletus_freeze_gate.admit(self.msg(OWNER, 'hi'), OWNER, broken)))
        self.assertEqual(status.call_args[0][0], 'error')

    def test_a_bot_with_the_owner_id_is_not_the_owner(self):
        self.freeze()
        message = self.msg(OWNER, '!release')
        message.author.bot = True
        self.assertFalse(asyncio.run(cletus_freeze_gate.admit(message, OWNER, self.send)))

    def test_command_matcher(self):
        for text in ('!release', '  !Freeze now', '!RELEASE x'):
            self.assertTrue(cletus_freeze_gate.is_release_or_freeze_command(text), text)
        for text in ('', None, 'release', 'please !release', '!released', '!ping a'):
            self.assertFalse(cletus_freeze_gate.is_release_or_freeze_command(text), text)


class HandlerWiringTests(GateBase):
    '''Through the real handler's reply(): a frozen Cletus never reaches the model, the ping command or a member answer.'''

    def run_reply(self, author, content):
        calls = []

        def generate(*args, **kwargs):
            calls.append(args)
            raise AssertionError('the model must not be called')
        handler = cletus_reply.make_handler(OWNER, generate=generate, status=lambda *a, **k: calls.append('status'))
        with mock.patch.object(cletus_reply, 'handle_ping_command', mock.AsyncMock(return_value=False)) as ping, \
                mock.patch.object(cletus_reply, 'answer_member_message', mock.AsyncMock(return_value=True)) as member:
            asyncio.run(handler.reply(self.msg(author, content)))
        return calls, ping, member

    def test_frozen_member_message_reaches_nothing(self):
        self.freeze()
        calls, ping, member = self.run_reply(MEMBER, 'cletus hello')
        self.assertEqual(calls, [])
        ping.assert_not_called()
        member.assert_not_called()
        self.assertEqual(self.channel.sent, [])

    def test_frozen_owner_message_gets_the_notice_only_once(self):
        self.freeze()
        for text in ('hello', '!ping alice hi'):
            calls, ping, member = self.run_reply(OWNER, text)
            self.assertEqual(calls, [])
            ping.assert_not_called()
            member.assert_not_called()
        self.assertEqual(self.channel.sent, [cletus_freeze_gate.FROZEN_NOTICE])

    def test_unfrozen_message_goes_on_to_the_old_path(self):
        calls, ping, member = self.run_reply(MEMBER, 'hello')
        ping.assert_called_once()
        member.assert_called_once()
        self.assertEqual(self.channel.sent, [])


if __name__ == '__main__':
    unittest.main()
