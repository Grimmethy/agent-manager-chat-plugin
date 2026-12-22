'''Tests for the owner's freeze and release commands (cletus_freeze_commands) and their call in cletus_reply's handler. Fakes only: no Discord, no model.'''
import asyncio
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_freeze  # noqa: E402
import cletus_freeze_commands  # noqa: E402
import cletus_reply  # noqa: E402
from test_cletus_gateway_freeze_gate import GateBase, OWNER, MEMBER  # noqa: E402


class CommandBase(GateBase):
    '''A temp freeze config (CLETUS_FREEZE_CONFIG) and a real handler whose model, ping and member paths are fakes that count their calls.'''

    def run_reply(self, author, content, owner_id=OWNER):
        self.model_calls = []

        def generate(*args, **kwargs):
            self.model_calls.append(args)
            raise AssertionError('the model must not be called')
        handler = cletus_reply.make_handler(owner_id, generate=generate, status=lambda *a, **k: self.model_calls.append('status'))
        with mock.patch.object(cletus_reply, 'handle_ping_command', mock.AsyncMock(return_value=False)) as ping, \
                mock.patch.object(cletus_reply, 'answer_member_message', mock.AsyncMock(return_value=True)) as member:
            asyncio.run(handler.reply(self.msg(author, content)))
        return ping, member

    def assert_not_reached(self, ping, member):
        self.assertEqual(self.model_calls, [])
        ping.assert_not_called()
        member.assert_not_called()


class OwnerFreezeTests(CommandBase):
    def test_freeze_with_a_reason_freezes_and_confirms_once(self):
        ping, member = self.run_reply(OWNER, '!freeze leak seen in a draft')
        state = cletus_freeze.get_state()
        self.assertTrue(state['frozen'])
        self.assertEqual(state['reason'], 'leak seen in a draft')
        self.assertEqual(state['message_id'], str(_last_id()))
        self.assertEqual(self.channel.sent, [cletus_freeze_commands.FROZEN_CONFIRMATION])
        self.assert_not_reached(ping, member)

    def test_freeze_without_a_reason_uses_the_default_reason(self):
        self.run_reply(OWNER, '!Freeze')
        self.assertEqual(cletus_freeze.get_state()['reason'], cletus_freeze_commands.DEFAULT_REASON)
        self.assertEqual(self.channel.sent, [cletus_freeze_commands.FROZEN_CONFIRMATION])

    def test_release_while_frozen_releases_and_confirms_once(self):
        cletus_freeze.freeze('test')
        ping, member = self.run_reply(OWNER, '!release')
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [cletus_freeze_commands.RELEASED_CONFIRMATION])
        self.assert_not_reached(ping, member)

    def test_a_message_that_is_not_a_command_goes_on_to_the_old_path(self):
        for text in ('hello', 'please !freeze', '!released', '!ping alice hi'):
            self.model_calls = []
            ping, member = self.run_reply(OWNER, text)
            ping.assert_called_once()
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [])


class NotTheOwnerTests(CommandBase):
    def test_a_member_freeze_is_ignored_when_not_frozen(self):
        ping, member = self.run_reply(MEMBER, '!freeze now')
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [])
        self.assert_not_reached(ping, member)

    def test_a_member_release_is_dropped_by_the_gate_when_frozen(self):
        cletus_freeze.freeze('test')
        ping, member = self.run_reply(MEMBER, '!release')
        self.assertTrue(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [])
        self.assert_not_reached(ping, member)

    def test_the_handler_itself_ignores_a_member_release(self):
        cletus_freeze.freeze('test')
        message = self.msg(MEMBER, '!release')
        self.assertTrue(asyncio.run(cletus_freeze_commands.handle(message, OWNER, self.send)))
        self.assertTrue(cletus_freeze.is_frozen())
        self.assertEqual(self.sent, [])

    def test_a_bot_with_the_owner_id_is_not_the_owner(self):
        message = self.msg(OWNER, '!freeze')
        message.author.bot = True
        self.assertTrue(asyncio.run(cletus_freeze_commands.handle(message, OWNER, self.send)))
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertEqual(self.sent, [])


class FailureTests(CommandBase):
    def test_a_refused_freeze_sends_one_failure_notice_and_changes_nothing(self):
        with mock.patch.object(cletus_freeze, 'freeze', side_effect=cletus_freeze.FreezeError('no')), self.assertLogs('cletus_freeze_commands', 'WARNING'):
            ping, member = self.run_reply(OWNER, '!freeze x')
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [cletus_freeze_commands.FAILED_NOTICE])
        self.assert_not_reached(ping, member)

    def test_any_other_error_sends_one_failure_notice(self):
        cletus_freeze.freeze('test')
        with mock.patch.object(cletus_freeze, 'release', side_effect=OSError('disk')), self.assertLogs('cletus_freeze_commands', 'ERROR'):
            ping, member = self.run_reply(OWNER, '!release')
        self.assertTrue(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [cletus_freeze_commands.FAILED_NOTICE])
        self.assert_not_reached(ping, member)

    def test_a_release_by_an_id_that_is_not_the_configured_owner_is_refused(self):
        cletus_freeze.freeze('test')
        other = '3' * 18  # the handler thinks this account is the owner, the freeze config does not
        # frozen, so the gate lets only an owner command through: the handler's owner is `other`, whose release the state refuses
        with self.assertLogs('cletus_freeze', 'WARNING'), self.assertLogs('cletus_freeze_commands', 'WARNING'):
            ping, member = self.run_reply(other, '!release', owner_id=other)
        self.assertTrue(cletus_freeze.is_frozen())
        self.assertEqual(self.channel.sent, [cletus_freeze_commands.FAILED_NOTICE])

    def test_a_confirmation_that_cannot_be_sent_sets_the_error_status_and_is_not_sent_twice(self):
        calls = []

        async def broken(message, text):
            calls.append(text)
            raise OSError('no send')
        with mock.patch.object(cletus_freeze_commands.cdc, 'set_status') as status, self.assertLogs('cletus_freeze_commands', 'ERROR'):
            self.assertTrue(asyncio.run(cletus_freeze_commands.handle(self.msg(OWNER, '!freeze'), OWNER, broken)))
        self.assertEqual(calls, [cletus_freeze_commands.FROZEN_CONFIRMATION])
        self.assertEqual(status.call_args[0][0], 'error')
        self.assertTrue(cletus_freeze.is_frozen())


def _last_id():
    from test_cletus_gateway_freeze_gate import _Message
    return _Message._next


if __name__ == '__main__':
    unittest.main()
