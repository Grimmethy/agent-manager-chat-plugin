'''The owner's approval button in Discord. The real chat store and the real decision code run; Discord and the command runner are stand-ins.'''
import asyncio
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import discord  # noqa: F401
except ImportError:  # the test box has no discord.py: a stand-in with the attributes the buttons use
    discord = types.ModuleType('discord')

    class _View:
        def __init__(self, timeout=None):
            self.children = []

        def add_item(self, item):
            self.children.append(item)

    class _Button:
        def __init__(self, label, style, custom_id):
            self.label, self.style, self.custom_id = label, style, custom_id

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

    discord.Client = _Client
    discord.Intents = types.SimpleNamespace(none=lambda: types.SimpleNamespace())
    discord.ui = types.SimpleNamespace(View=_View, Button=_Button)
    discord.ButtonStyle = types.SimpleNamespace(danger='danger', secondary='secondary')
    discord.__getattr__ = lambda name: mock.MagicMock(name=name)  # any other name build_discord_client reads
    sys.modules['discord'] = discord

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import chat_sessions  # noqa: E402
import cletus_approval_buttons as buttons  # noqa: E402
import cletus_freeze_test_support  # noqa: E402
import cletus_reply  # noqa: E402
import command_runs  # noqa: E402
import discord_gateway  # noqa: E402
import internal_api_client  # noqa: E402
import manager_link  # noqa: E402
from tests import test_owner_acts as acts  # noqa: E402

OWNER, CHAT, PID = '222', 'chat-1798508747-d1173b05', 'cmd-1798521035343-abcdef12'
RAN = {'ok': True, 'exitCode': 0, 'stdout': 'pushed', 'stderr': '', 'durationMs': 5}


def setUpModule():
    acts.setUpModule()
    cletus_freeze_test_support.unfrozen_module()


def session(kind='public', argv=('git', 'push'), why='publish the page', status='active', pid=PID):
    entry = {'role': 'assistant', 'text': 'May I?'}
    command_runs.record_proposals(entry, [{'proposalId': pid, 'repo': 'site', 'argv': list(argv), 'why': why, 'kind': kind}])
    return {'id': CHAT, 'status': status, 'provider': 'claude', 'transcript': [{'role': 'user', 'text': 'go'}, entry]}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = pathlib.Path(tmp.name)
        self.patch(mock.patch.dict(os.environ, {'CLETUS_OWNER_ACTS': 'on', 'CHAT_HANDLER_STATE': tmp.name}))
        self.run = self.patch(mock.patch.object(internal_api_client, 'run_command', return_value=RAN))
        self.save(session())

    def patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def save(self, made):
        chat_sessions._write_session(self.store, made)
        self.approve = buttons.custom_id('approve', CHAT, made['transcript'][1]['commandProposals'][0])
        self.refuse = buttons.custom_id('deny', CHAT, made['transcript'][1]['commandProposals'][0])

    def entry(self):
        return chat_sessions.get_session(self.store, CHAT)['transcript'][1]

    def status(self):
        return self.entry()['commandProposals'][0]['status']

    def press(self, pressed=None, account=222):
        return buttons.press(self.store, pressed or self.approve, account, OWNER)

    def nothing_ran(self, status='pending'):
        self.run.assert_not_called()
        self.assertEqual(self.status(), status)


class Press(Base):
    def test_the_owners_approve_runs_the_command_once(self):
        def on_disk_first(*args):
            stored = json.loads(next(self.store.rglob(f'{CHAT}*.json')).read_text())
            self.assertEqual(stored['transcript'][1]['commandProposals'][0]['status'], 'confirmed')
            return RAN
        self.run.side_effect = on_disk_first
        self.assertEqual(self.press(), (True, 'Done.\npushed'))
        self.assertEqual(self.run.call_args[0][:3], (['git', 'push'], 'site', PID))
        self.assertEqual(self.status(), 'ran')
        self.assertEqual(self.press(), (False, 'this proposal is already ran.'))
        self.run.assert_called_once()

    def test_another_account_decides_nothing_for_any_kind_and_is_recorded(self):
        for kind in command_runs.PROPOSAL_KINDS:
            for account in (333, None, ''):
                with self.subTest(kind=kind, account=account):
                    self.save(session(kind))
                    for pressed in (self.approve, self.refuse):
                        self.assertFalse(self.press(pressed, account)[0])
                    self.nothing_ran()
                    self.assertEqual([a['accountId'] for a in self.entry()['commandAttempts']], [str(account)] * 2)

    def test_with_no_owner_set_nobody_is_the_owner(self):
        for account in ('', None, 222):
            self.assertFalse(buttons.press(self.store, self.approve, account, '')[0])
        self.nothing_ran()

    def test_a_changed_command_needs_a_new_press(self):
        shown = self.approve
        self.save(session(argv=('git', 'push', '--force')))
        self.assertFalse(self.press(shown)[0])
        self.nothing_ran()
        self.assertEqual(self.entry()['commandAttempts'][0]['reason'], 'the proposal changed since it was shown')
        self.assertTrue(self.press()[0])

    def test_refuse_ends_it_and_a_later_approve_does_nothing(self):
        self.assertTrue(self.press(self.refuse)[0])
        self.assertFalse(self.press()[0])
        self.nothing_ran('denied')

    def test_a_switched_off_or_frozen_cletus_decides_nothing(self):
        with mock.patch.dict(os.environ, {'CLETUS_OWNER_ACTS': ''}):
            self.assertFalse(self.press()[0])
        with mock.patch.object(buttons.cletus_freeze_gate, 'is_frozen', return_value=True):
            self.assertFalse(self.press()[0])
        self.nothing_ran()

    def test_a_busy_chat_decides_nothing_and_the_button_still_works_after(self):
        with chat_sessions.hold_session(self.store, CHAT):
            self.assertIn('busy', self.press()[1])
        self.nothing_ran()
        self.assertTrue(self.press()[0])

    def test_an_ended_or_missing_chat_and_a_made_up_button_do_nothing(self):
        self.save(session(status='ended'))
        self.assertFalse(self.press()[0])
        self.assertFalse(self.press(self.approve.replace(CHAT, 'chat-0'))[0])
        for made_up in ('cmd1:', self.approve + '0', self.approve.replace(CHAT, '../x'), 'cmd1:x' + self.approve[6:]):
            self.assertFalse(self.press(made_up)[0])
        self.run.assert_not_called()

    def test_a_decision_that_cannot_be_stored_runs_nothing(self):
        for error in (PermissionError('disk'), OSError('full')):
            with mock.patch.object(chat_sessions, '_write_session', side_effect=error), self.assertRaises(OSError):
                self.press()
        self.nothing_ran()

    def test_a_command_that_failed_or_never_started_says_so(self):
        self.run.return_value = {'ok': False, 'exitCode': 2, 'stdout': '', 'stderr': 'no remote'}
        self.assertEqual(self.press(), (True, 'It ended with exit code 2.\nno remote'))
        for reply, start, said in (({'ok': False, 'refused': 'not on the list'}, 'It did not run.', 'not on the list'),
                                   ({'ok': False, 'exitCode': None, 'stdout': '3 of 9 written', 'stderr': 'killed'}, 'It was started and then stopped', '3 of 9 written\nkilled')):
            self.save(session())
            self.run.return_value = reply
            text = self.press()[1]
            self.assertTrue(text.startswith(start) and text.endswith(said), text)
        self.save(session())
        self.run.side_effect = internal_api_client.InternalApiError('timed out')
        self.assertIn('I do not know whether it ran', self.press()[1])


class Offer(Base):
    def offered(self, made):
        return buttons.offer(CHAT, made['transcript'][1]['commandProposals'][0])

    def test_the_whole_command_is_shown_and_words_stay_apart(self):
        text, approve, refuse = self.offered(session(argv=('x', 'a b')))
        self.assertIn('["x", "a b"]', text)
        self.assertIn('Kind: public', text)
        inside = self.offered(session(why='||[x](http://a.b)'))[0].split('```')
        self.assertIn('||[x]', inside[1])
        self.assertNotIn('||', inside[0] + inside[2])
        self.assertEqual((approve[:7], refuse[:7]), ('cmd1:a:', 'cmd1:d:'))
        self.assertIn('\\u202e', self.offered(session(argv=('x', '\u202egpj')))[0])

    def test_a_command_that_cannot_be_shown_whole_gets_no_button(self):
        for made in (session(argv=('x', 'y' * 2000)), session(argv=('x', '```')), session(why='```'), session(pid='cmd-' + 'a' * 80), session(pid='a b')):
            text, approve, refuse = self.offered(made)
            self.assertEqual((approve, refuse), (None, None))
            self.assertIn('dashboard', text)

    def test_only_open_commands_of_the_last_reply_are_offered(self):
        made = session()
        self.assertEqual(len(buttons.pending(made)), 1)
        made['transcript'][1]['commandProposals'][0]['status'] = 'denied'
        self.assertEqual(buttons.pending(made), [])
        made = session()
        made['transcript'].append({'role': 'assistant', 'text': 'later'})
        self.assertEqual(buttons.pending(made), [])
        self.assertEqual(buttons.pending(None), [])
        self.assertEqual(buttons.pending({'transcript': ['broken']}), [])

    def test_the_real_buttons_carry_the_ids(self):
        async def build():
            return [(i.label, i.custom_id) for i in buttons.make_view(self.approve, self.refuse).children]
        self.assertEqual(asyncio.run(build()), [('Approve', self.approve), ('Refuse', self.refuse)])


class Gateway(Base):
    def interaction(self, pressed, user=222):
        message = types.SimpleNamespace(edit=mock.AsyncMock(), reply=mock.AsyncMock())
        return types.SimpleNamespace(data={'custom_id': pressed}, user=types.SimpleNamespace(id=user), message=message,
                                     response=types.SimpleNamespace(defer=mock.AsyncMock()))

    def pressed(self, interaction):
        gateway = discord_gateway.CletusGateway('111', '')
        gateway.owner_user_id = OWNER
        with mock.patch.object(manager_link, 'default_storage_dir', return_value=self.store):
            asyncio.run(gateway.on_press(interaction))
        return interaction

    def test_a_press_is_acknowledged_judged_and_answered_and_a_settled_one_loses_its_buttons(self):
        stranger = self.pressed(self.interaction(self.approve, 333))
        stranger.message.edit.assert_not_called()
        self.nothing_ran()
        owner = self.pressed(self.interaction(self.approve))
        owner.response.defer.assert_awaited_once()
        owner.message.edit.assert_awaited_once_with(view=None)
        owner.message.reply.assert_awaited_once_with('Done.\npushed')

    def test_other_buttons_are_left_alone(self):
        for other in ('sgc_opt_in_role_toggle', None):
            self.pressed(self.interaction(other)).response.defer.assert_not_called()

    def test_a_lost_acknowledgement_or_a_fault_does_not_hide_the_outcome(self):
        lost = self.interaction(self.approve)
        lost.response.defer.side_effect = RuntimeError('late')
        self.pressed(lost).message.reply.assert_awaited_once_with('Done.\npushed')
        self.save(session())
        stuck = self.interaction(self.approve)
        stuck.message.edit.side_effect = RuntimeError('gone')
        self.pressed(stuck).message.reply.assert_awaited_once_with('Done.\npushed')
        with mock.patch.object(buttons, 'press', return_value=(True, 'x' * 5000)):
            self.assertLess(len(self.pressed(self.interaction(self.approve)).message.reply.call_args[0][0]), 2000)
        with mock.patch.object(buttons, 'press', side_effect=OSError('full')):
            self.assertIn('Something went wrong', self.pressed(self.interaction(self.approve)).message.reply.call_args[0][0])

    def test_the_real_client_passes_presses_on(self):
        gateway = discord_gateway.CletusGateway('111', '')
        gateway.on_press = mock.AsyncMock()

        async def go():
            await discord_gateway.build_discord_client(gateway).on_interaction('it')
        asyncio.run(go())
        gateway.on_press.assert_awaited_once_with('it')


class OwnerTurn(Base):
    def turn(self, text='Shall I?', send=None, guild=None):
        self.patch(mock.patch.object(acts.turn, '_chat', return_value=CHAT))
        self.patch(mock.patch.object(chat_sessions, 'send', return_value={'state': 'ok', 'text': text, 'session': session()}))
        message = acts.message(number=len(text) + 7)
        message.guild = guild
        message.author.send = send or mock.AsyncMock()
        asyncio.run(cletus_reply.make_handler(OWNER, mock.Mock(), lambda: '', bot_user_id='999', ack_window=60).reply(message))
        return message

    def test_the_button_goes_to_the_owner_directly_and_the_command_never_to_the_channel(self):
        message = self.turn(text='I would like to run git push in site.', guild=object())
        self.assertEqual(message.channel.sent[-1], cletus_reply.ASKS_FIRST)
        message.author.send.assert_awaited_once()
        self.assertIn('"push"', message.author.send.call_args[0][0])
        self.assertEqual([i.custom_id for i in message.author.send.call_args[1]['view'].children], [self.approve, self.refuse])
        self.assertNotIn('push', ' '.join(message.channel.sent))

    def test_a_reply_with_a_command_and_no_words_is_not_a_failure(self):
        self.assertEqual(self.turn(text='').channel.sent[-1], cletus_reply.ASKS_FIRST)
        self.assertEqual(acts.cletus_requests.all_requests(), [])

    def test_a_button_that_cannot_be_sent_is_said(self):
        self.assertEqual(self.turn(send=mock.AsyncMock(side_effect=RuntimeError('closed'))).channel.sent[-1], buttons.NOT_SENT)


if __name__ == '__main__':
    unittest.main()
