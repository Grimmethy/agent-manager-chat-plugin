'''The handler chat asks the owner with a button: real list, real queue, real chat store and real gateway code; Discord and the model are stand-ins.'''
import asyncio
import contextlib
import os
import shutil
import tempfile
import pathlib
import threading
import time
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401
import cletus_approval_buttons
import cletus_asks
import cletus_freeze_gate
import cletus_handler_wake
import cletus_requests
import discord_gateway
from tests import test_cletus_handler_wake as wake_tests

POST = 'We are "open" Friday at six, tickets are $5.\\nBring your dice.'
WHERE = '#events'


class AskTests(wake_tests.WakeTests):
    '''Every test of the wake-up runs here again with the buttons switched on.'''

    def setUp(self):
        super().setUp()
        self.offered, self.frozen, self.places = [], False, []

        def place(name, asked_in):
            self.places.append((name, asked_in))
            return 555, 'events on Our Server'
        for patch in (mock.patch.dict(os.environ, {cletus_handler_wake.BUTTONS: '1'}),
                      mock.patch.object(cletus_handler_wake, 'offer_owner', self.offered.append),
                      mock.patch.object(cletus_handler_wake, 'find_place', place),
                      mock.patch.object(cletus_handler_wake.outgoing_filter, 'check', lambda text: types.SimpleNamespace(blocked='secret' in text)),
                      mock.patch.object(cletus_freeze_gate, 'is_frozen', lambda: self.frozen)):
            patch.start()
            self.addCleanup(patch.stop)

    def _ask(self, line=f'I need a yes.\nask the owner (post in {WHERE}): {POST}', **given):
        self.reply = line
        self._add(**given)
        return self.offered[-1] if self.offered else None

    def _press(self, ask, action=0, account=7):
        return cletus_asks.press(cletus_asks.button_ids(ask)[action], account, '7')

    def _tell(self, ask, reply='done', state=cletus_asks.POSTED):
        self.reply = reply
        ask = cletus_asks.settle(ask, state)[0]
        told = cletus_handler_wake.answered(ask)
        for thread in self.threads:
            thread.join(20)
        return told

    def test_a_question_reaches_the_owner_once_and_the_request_waits(self):
        ask = self._ask()
        self.assertEqual([(a['text'], a['request'], a['chat'], a['place']) for a in self.offered], [(POST, '1001', wake_tests.CHAT, WHERE)])
        self.assertIn('tickets are $5.\nBring your dice.', cletus_asks.message(ask))
        self.assertIn('Request 1001: may I post this in `events on Our Server`?', cletus_asks.message(ask))
        self.assertEqual((ask['channel'], self.places[0][0], len(self.places)), ('555', WHERE, 1))
        self.assertEqual(self.told, [])
        self.assertFalse(any(row.get('failed') for row in cletus_requests.open_requests()))

    def test_an_approval_wakes_the_handler_with_what_came_of_it(self):
        ask = self._ask()
        answered, said = self._press(ask)
        self.assertEqual((answered['state'], answered['by']), ('approved', '7'))
        self.assertIn('Approved', said)
        self.assertTrue(self._tell(answered, lambda: self._close('1001') or 'done'))
        self.assertEqual(len(self.seen), 2)
        self.assertIn('posted already. Do not post it again', self.seen[1])
        self.assertIn('approves nothing', self.seen[1])
        self.assertEqual(self.told, [])

    def test_a_refusal_says_do_not(self):
        answered, _ = self._press(self._ask(), action=1)
        self.assertEqual(answered['state'], 'refused')
        self._tell(answered)
        self.assertIn('Do not post it', self.seen[1])
        self.assertNotIn('posted already', self.seen[1])
        self.assertIn('approves nothing', self.seen[1])

    def test_only_the_owners_account_counts(self):
        ask = self._ask()
        for account, owner in ((8, '7'), (None, '7'), (7, ''), ('', ''), (7, None)):
            with self.subTest(account=account, owner=owner), self.assertLogs(cletus_asks.log):
                self.assertIsNone(cletus_asks.press(cletus_asks.button_ids(ask)[0], account, owner)[0])
        self.assertEqual(len(cletus_asks.waiting('1001')), 1)

    def test_only_an_approved_question_is_settled_and_once(self):
        ask = self._ask()
        self.assertEqual(cletus_asks.settle(ask, cletus_asks.POSTED)[0]['state'], 'waiting')
        answered = self._press(ask)[0]
        self.assertEqual(cletus_asks.settle(answered, cletus_asks.POSTED)[1], True)
        now, changed = cletus_asks.settle(answered, cletus_asks.NOT_POSTED)
        self.assertEqual((now['state'], changed), (cletus_asks.POSTED, False))

    def test_a_place_without_a_channel_and_a_held_back_text_get_no_button(self):
        for error, words in ((LookupError('I know no channel of that name'), 'I know no channel'), (RuntimeError('secret detail'), 'look up the channel')):
            with self.subTest(words), mock.patch.object(cletus_handler_wake, 'find_place', side_effect=error), self.assertLogs(cletus_handler_wake.log):
                self._ask(request_id='41' + str(len(self.told)))
                self.assertIn(words, self.told[-1])
                self.assertNotIn('secret detail', self.told[-1])
        with self.assertLogs(cletus_handler_wake.log):
            self._ask(f'ask the owner (post in {WHERE}): a\\nsecret', request_id='4200')
        self.assertIn('sharing filter', self.told[-1])
        with mock.patch.object(cletus_handler_wake.outgoing_filter, 'check', side_effect=RuntimeError('no index')), self.assertLogs(cletus_handler_wake.log):
            self._ask(request_id='4300')
        self.assertIn('4300', self.told[-1])
        self.assertIn('could not check the text', self.told[-1])
        self.assertEqual(self.offered, [])

    def test_a_question_is_answered_once(self):
        ask = self._ask()
        write = cletus_asks._append
        slow = mock.patch.object(cletus_asks, '_append', lambda path, row: time.sleep(0.05) or write(path, row))
        slow.start()
        self.addCleanup(slow.stop)
        got, gate = [], threading.Barrier(8)

        def go(action):
            gate.wait()
            got.append(self._press(ask, action)[0])
        threads = [threading.Thread(target=go, args=(n % 2,)) for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        self.assertEqual(sum(answer is not None for answer in got), 1)
        self.assertIn('already', self._press(ask)[1])

    def test_a_press_is_refused_when_it_may_not_count(self):
        ask = self._ask()
        yes, no = cletus_asks.button_ids(ask)
        cases = {'frozen': lambda: setattr(self, 'frozen', True), 'switch off': lambda: os.environ.pop(cletus_handler_wake.BUTTONS),
                 'closed request': lambda: self._close('1001')}
        self.assertIsNone(cletus_asks.press(yes[:-1] + ('0' if yes[-1] != '0' else '1'), 7, '7')[0])
        for wrong in ('ask1:a', yes + '0', yes.replace(ask['id'], '0' * 16), 'cmd1:a:x:y:0'):
            self.assertIsNone(cletus_asks.press(wrong, 7, '7')[0])
        for name, change in cases.items():
            with self.subTest(name):
                change()
                self.assertIsNone(self._press(ask)[0])
                self.frozen = False
                os.environ[cletus_handler_wake.BUTTONS] = '1'
        self.assertEqual(len(cletus_asks.waiting('1001')), 1)

    def test_a_text_changed_after_it_was_shown_does_not_count(self):
        ask = self._ask()
        with cletus_asks._locked() as path:
            cletus_asks._append(path, dict(ask, text='post something else'))
        self.assertIsNone(self._press(ask)[0])
        with cletus_asks._locked() as path:
            cletus_asks._append(path, dict(ask, channel='556'))
        self.assertIsNone(self._press(ask)[0])

    def test_only_a_post_gets_a_button(self):
        for place in ('plugins.json', '~/.bashrc', 'the terminal', 'the bank transfer form', 'GitHub main branch', '#events after making Bob an admin', '#a (b)',
                      '#events, then delete the old post', '#', '# a', '#a`b', '#a\u200b', '#a\n'):
            self.assertFalse(cletus_asks.by_button(place, 'hello'), place)
        self.assertEqual(cletus_asks.parse('ask the owner (post in #a (b)): x'), [('#a (b)', 'x')])
        for line in ('(other): remove all old messages for good', '(public): make Bob an admin', '(money): transfer 500 to Bob', '(dashboard): turn on the auto poster',
                     '(): x', '(posting in #a): x', '(post in ): x', '(post in #a): ', '(post in `#a`): x', '(post in #a\u200b): x', f"(post in #{'a' * 101}): x",
                     f"(post in #a): {'a' * 1701}", '(post in #a): a ``` b', '(post in #a): left \u202e right', '(post in #a): a\u3164b', '(post in #a): a\U000e0141b', '(post in #a): a\u034fb', '(post in #a): a\ufe01b', '(post in #a): \\n\\n', '(post in #a): \\n\\nhello', '(post in #a): a\u2028b',
                     '(post in #a): Hello all,\nyour order is ready.', '(post in #a): Hello all,\n\nyour order is ready.', '(post in #a): a\x0bb', '(post in #a): a\x85b'):
            with self.subTest(line[:60]):
                asked = cletus_asks.parse('ask the owner ' + line)
                self.assertEqual(len(asked), 1)
                self.assertFalse(cletus_asks.by_button(*asked[0]))
        self.assertIsNone(self._ask('ask the owner (other): delete the old list'))
        self.assertEqual(len(self.told), 1)
        self.assertIn('1001', self.told[0])
        self.assertIn('dashboard', self.told[0])

    def test_ordinary_shop_posts_get_a_button(self):
        self.assertTrue(cletus_asks.by_button('#📣-général.neu', 'Hallo ❤️'))
        for text in ('We are setting up the tables at six', 'It is paid entry, bring your tokens', 'You can buy it in the store', 'ask the owner (post in #x): y'):
            self.assertTrue(cletus_asks.by_button(*cletus_asks.parse(f'ask the owner (post in {WHERE}): {text}')[0]))

    def test_a_question_that_cannot_be_sent_is_told_and_its_button_is_dead(self):
        sent = []

        def refuse(ask):
            sent.append(ask)
            raise RuntimeError('closed')
        with mock.patch.object(cletus_handler_wake, 'offer_owner', refuse), self.assertLogs(cletus_handler_wake.log):
            self._ask()
        self.assertIn('could not send you the button', self.told[0])
        self.assertIsNone(self._press(sent[0])[0])
        self.assertEqual(cletus_asks.waiting('1001'), [])

    def test_a_line_in_a_code_block_or_a_sentence_is_no_question(self):
        self.assertEqual(cletus_asks.parse('```\nask the owner (post in a): a\n```\nI ask the owner (post in a): b\n> ask the owner (post in a): c'), [])
        self.assertEqual(cletus_asks.parse('ask the owner (post in a): x\r\n\nAsk the owner (Post in b c): y\n'), [('a', 'x'), ('b c', 'y')])

    def test_a_question_asked_again_gets_no_second_button(self):
        line = f'ask the owner (post in {WHERE}): B'
        self._ask(f'ask the owner (post in {WHERE}): A\n{line}\n{line}')
        self.assertEqual([ask['text'] for ask in self.offered], ['A', 'B'])
        self._tell(self._press(self.offered[0])[0], f'did A\n{line}')
        self.assertEqual(len(self.offered), 2)

    def test_an_answered_question_gets_no_new_button(self):
        for action, request in ((0, '3001'), (1, '3002')):
            with self.subTest(action=action):
                self.offered.clear(), self.told.clear()
                line = f'ask the owner (post in {WHERE}): {POST}'
                self._tell(self._press(self._ask(line, request_id=request), action)[0], line)
                self.assertEqual(len(self.offered), 1)
                self.assertIn('already answered', self.told[-1])

    def test_a_question_whose_answer_is_on_the_way_is_left_alone(self):
        self._ask(f'ask the owner (post in {WHERE}): A\nask the owner (post in {WHERE}): B')
        first, _ = [self._press(ask)[0] for ask in self.offered]
        self._tell(first, f'did A\nask the owner (post in {WHERE}): B')
        self.assertEqual((len(self.offered), self.told), (2, []))

    def test_the_channel_of_the_request_is_a_place(self):
        self._ask(f'ask the owner (post in the channel of the request): {POST}')
        self.assertEqual(self.places, [(cletus_asks.HERE, cletus_requests.open_requests()[0]['channel_id'])])

    def test_two_quick_answers_give_no_false_notice(self):
        self._ask(f'ask the owner (post in {WHERE}): A\nask the owner (post in {WHERE}): B')
        first, second = [self._press(ask)[0] for ask in self.offered]
        self._tell(first, 'did A')
        self.assertEqual(self.told, [])
        self._tell(second, lambda: self._close('1001') or 'did B')
        self.assertEqual(self.told, [])

    def _resume(self):
        self.reply = lambda: self._close('1001') or 'done'
        for _ in range(2):
            cletus_handler_wake.resume_answers()
            for thread in self.threads:
                thread.join(20)

    def test_a_post_cut_off_by_a_restart_is_told_and_never_tried_again(self):
        ask = self._press(self._ask())[0]
        cletus_handler_wake.posting[ask['id']] = 1  # another thread posts it right now: that is no cut
        try:
            self._resume()
        finally:
            cletus_handler_wake.posting.clear()
        self.assertEqual((len(self.seen), self.told), (1, []))
        self._resume()
        self.assertEqual((len(self.seen), len(self.told)), (2, 1))
        self.assertIn('cut off while posting', self.told[0])
        self.assertIn('Do not post it yourself', self.seen[1])

    def test_a_post_that_ends_while_the_list_is_read_is_not_called_cut_off(self):
        ask = self._press(self._ask())[0]
        with mock.patch.object(cletus_asks, 'cut_off', lambda: [cletus_asks.settle(ask, cletus_asks.POSTED) and ask]):
            self._resume()
        self.assertEqual(self.told, [])

    def test_a_reconnect_between_the_press_and_the_post_changes_nothing(self):
        ask, press = self._ask(), cletus_asks.press

        def press_then_reconnect(*given):
            answer = press(*given)
            cletus_handler_wake.resume_answers()
            return answer
        with mock.patch.object(cletus_asks, 'press', press_then_reconnect):
            message = self._gateway_press(cletus_asks.button_ids(ask)[0])
        self.assertIn('It is posted in', message.reply.call_args[0][0])
        self.assertEqual((self.told, cletus_asks.find(ask['id'])['state'], len(self.seen)), ([], cletus_asks.POSTED, 2))

    def test_a_client_that_stops_during_the_post_is_told_at_the_next_connect(self):
        ask = self._ask()
        with self.assertRaises(asyncio.CancelledError):
            self._gateway_press(cletus_asks.button_ids(ask)[0], error=asyncio.CancelledError())
        self._resume()
        self.assertEqual(len(self.told), 1)
        self.assertIn('cut off while posting', self.told[0])

    def test_an_answer_that_was_not_handed_over_is_handed_over_once(self):
        cletus_asks.settle(self._press(self._ask())[0], cletus_asks.POSTED)
        self._resume()
        self.assertEqual((len(self.seen), self.told), (2, []))
        self.assertIn('posted already', self.seen[1])

    def test_a_handler_turn_that_fails_after_the_answer_is_told(self):
        ask = self._press(self._ask())[0]
        cletus_asks.settle(ask, cletus_asks.POSTED)
        with self.assertLogs(cletus_handler_wake.log):
            cletus_handler_wake._returned(cletus_handler_wake._name(ask), 'the model failed', False)
        self.assertIn('Your answer for request 1001 counts', self.told[-1])

    def test_a_question_for_a_closed_request_is_told(self):
        self._ask(lambda: self._close('1001') or f'ask the owner (post in {WHERE}): {POST}')
        self.assertEqual(self.offered, [])
        self.assertIn('closed already', self.told[0])

    def test_a_write_cut_off_by_a_crash_swallows_nothing(self):
        ask = self._ask()
        with open(os.path.join(self.lists, 'asks.jsonl'), 'a', encoding='utf-8') as f:
            f.write('{"id": "half')
        self.assertIsNotNone(self._press(ask)[0])
        self.assertEqual(cletus_asks.find(ask['id'])['state'], 'approved')
        self.assertIsNone(self._press(ask)[0])

    def test_an_unreadable_file_is_told_and_stops_no_ordinary_request(self):
        self._press(self._ask())
        with open(os.path.join(self.lists, 'asks.jsonl'), 'ab') as f:
            f.write(b'\xff\xfe\n')
        with self.assertLogs(cletus_handler_wake.log):
            cletus_handler_wake.resume_answers()
        self.assertEqual(len(self.seen), 1)
        self._add('1008')
        self.assertIn('1008', self.told[-1])
        self.assertTrue([row for row in cletus_requests.open_requests() if row['id'] == '1008'][0].get('failed'))
        os.environ[cletus_handler_wake.BUTTONS] = ''
        self._add('1009')
        self.assertIn('Request 1009', self.seen[-1])

    def test_a_turn_that_failed_asks_nothing(self):
        self._ask('nothing')
        with self.assertLogs(cletus_handler_wake.log):
            cletus_handler_wake._returned('cletus-1001', f'ask the owner (post in {WHERE}): {POST}', False)
        self.assertEqual(self.offered, [])

    def test_only_the_handler_chat_has_buttons(self):
        self.assertTrue(cletus_handler_wake.buttons_for(wake_tests.CHAT))
        for other in ('chat-2', '', None):
            self.assertFalse(cletus_handler_wake.buttons_for(other))

    def test_a_members_request_offers_nothing(self):
        self._ask(asker='member', asker_id='8')
        cletus_handler_wake._returned('cletus-1001', f'ask the owner (post in {WHERE}): {POST}', True)
        self.assertEqual(self.offered, [])

    def test_switched_off_nothing_changes(self):
        os.environ[cletus_handler_wake.BUTTONS] = ''
        self.assertIsNone(self._ask())
        self.assertEqual(len(self.told), 1)
        self.assertNotIn('ask the owner', self.seen[0])

    def test_the_handler_is_told_how_to_ask(self):
        self._ask()
        self.assertIn('ask the owner (post in #channel)', self.seen[0])

    def test_a_second_question_keeps_the_request_waiting(self):
        self._ask(f'ask the owner (post in {WHERE}): A\nask the owner (post in {WHERE}): B')
        first, second = self.offered
        self._tell(self._press(first)[0], 'did the first')
        self.assertEqual(self.told, [])
        self.assertEqual([ask['id'] for ask in cletus_asks.waiting('1001')], [second['id']])

    def test_a_turn_that_leaves_an_answered_request_open_is_told(self):
        answered, _ = self._press(self._ask())
        with self.assertLogs(cletus_handler_wake.log):
            self._tell(answered, 'I forgot to close it')
        self.assertEqual(len(self.told), 1)

    def _gateway_press(self, pressed_id, account=7, guild=None, error=None):
        gateway = discord_gateway.CletusGateway('111', '')
        gateway.owner_user_id = '7'
        self.channel = mock.AsyncMock()
        self.channel.send.side_effect = error
        gateway.discord_client = types.SimpleNamespace(get_channel=lambda number: self.channel if number == 555 else None, fetch_channel=mock.AsyncMock())
        press = types.SimpleNamespace(guild_id=guild, data={'custom_id': pressed_id}, user=types.SimpleNamespace(id=account),
                                      response=mock.AsyncMock(), message=mock.AsyncMock())
        self.reply = lambda: self._close('1001') or 'done'
        asyncio.run(gateway.on_press(press))
        for thread in self.threads:
            thread.join(20)
        return press.message

    def test_a_press_in_discord_goes_the_whole_way(self):
        ask = self._ask()
        yes, _ = cletus_asks.button_ids(ask)
        for account, guild in ((8, None), (7, 5)):
            self._gateway_press(yes, account, guild).edit.assert_not_awaited()
            self.channel.send.assert_not_awaited()
        self.assertEqual(len(self.seen), 1)
        message = self._gateway_press(yes)
        message.edit.assert_awaited_once_with(view=None)
        self.assertIn('Approved. It is posted in events on Our Server.', message.reply.call_args[0][0])
        self.channel.send.assert_awaited_once_with(cletus_asks.words(ask), nonce=int(ask['id'], 16))
        self._gateway_press(yes)
        self.channel.send.assert_not_awaited()
        self.assertEqual(len(self.seen), 2)
        self.assertEqual(cletus_requests.open_requests(), [])

    def test_a_post_that_fails_is_said_and_not_tried_again(self):
        ask = self._ask()
        yes, no = cletus_asks.button_ids(ask)
        with self.assertLogs(discord_gateway.log):
            self.assertIn('could not see it go out', self._gateway_press(yes, error=RuntimeError('x')).reply.call_args[0][0])
        self.assertEqual((cletus_asks.find(ask['id'])['state'], cletus_handler_wake.posting[ask['id']]), (cletus_asks.NOT_POSTED, 0))
        self.assertIn('Do not post it yourself', self.seen[1])

    def test_a_refusal_in_discord_posts_nothing(self):
        self._gateway_press(cletus_asks.button_ids(self._ask())[1])
        self.channel.send.assert_not_awaited()
        self.assertIn('Do not post it and do not ask', self.seen[1])

    def test_a_place_is_one_real_channel_that_may_be_written_in(self):
        def channel(name, number, write=True, **more):
            allowed = types.SimpleNamespace(view_channel=True, send_messages=write, send_messages_in_threads=not write)
            return types.SimpleNamespace(name=name, id=number, permissions_for=lambda me: allowed, **more)
        guild = types.SimpleNamespace(name='Our `Server`', me='me')
        guild.text_channels = [channel('events', 1, guild=guild), channel('twice', 2, guild=guild), channel('twice', 3, guild=guild), channel('closed', 4, False, guild=guild)]
        others = {5: channel('dm', 5), 6: channel('a thread', 6, False, guild=guild, parent_id=1)}
        client = types.SimpleNamespace(guilds=[guild], get_channel=others.get, fetch_channel=mock.AsyncMock())
        with mock.patch.object(discord_gateway, '_on_client_loop', lambda gateway, call, *given: asyncio.run(call(*given))):
            find = discord_gateway.make_place_finder(types.SimpleNamespace(discord_client=client))
            self.assertEqual(find('#events', '5'), (1, '#events on Our  Server '))
            self.assertEqual(find(cletus_asks.HERE, '6')[0], 6)
            for place, asked_in in (('#twice', '1'), ('#closed', '1'), ('#none', '1'), (cletus_asks.HERE, '5')):
                with self.subTest(place), self.assertRaises(LookupError):
                    find(place, asked_in)

    def test_a_handler_that_cannot_be_told_is_said(self):
        yes, _ = cletus_asks.button_ids(self._ask())
        with mock.patch.object(cletus_handler_wake.chat_handoff, 'enqueue', side_effect=OSError), self.assertLogs(cletus_handler_wake.log):
            self.assertIn('could not be told', self._gateway_press(yes).reply.call_args[0][0])

    def test_the_question_is_sent_to_the_owner_as_a_private_message(self):
        ask = self._ask()
        user, loop = mock.AsyncMock(), asyncio.new_event_loop()
        self.addCleanup(loop.close)
        thread = threading.Thread(target=loop.run_forever, daemon=True)
        client = types.SimpleNamespace(get_user=lambda number: user if number == 7 else None, fetch_user=mock.AsyncMock())
        gateway = types.SimpleNamespace(discord_client=client, owner_user_id='7', client_loop=loop)
        offer = discord_gateway.make_owner_offer(gateway)
        with self.assertRaises(RuntimeError):
            offer(ask)
        thread.start()
        try:
            with mock.patch.object(cletus_approval_buttons, 'make_view', lambda *ids: ids):
                offer(ask)
                user.send.assert_awaited_once_with(cletus_asks.message(ask), view=(*cletus_asks.button_ids(ask), cletus_asks.change_id(ask)))
                user.send.side_effect = ValueError('refused')
                with self.assertRaises(ValueError):
                    offer(ask)
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join(20)

    def test_a_change_button_has_the_fixed_form(self):
        self.assertEqual(cletus_asks.change_id({'id': '123', 'digest': 'abc'}), 'ask1:c:123:abc')
        ask = self._ask()
        self.assertEqual(cletus_asks.change_id(ask), f"ask1:c:{ask['id']}:{cletus_asks.digest(ask)}")

    def _submit(self, gateway, ask, sender, text='Another text.'):
        response, followup, old_message = mock.AsyncMock(), mock.AsyncMock(), mock.AsyncMock()
        pressed = cletus_asks.change_id(ask)
        gateway.__dict__['change_messages'] = {pressed: old_message}
        interaction = types.SimpleNamespace(guild_id=None, data={'custom_id': 'change-modal:' + pressed, 'components': [{'components': [{'value': text}]}]},
                                            user=types.SimpleNamespace(id=7), response=response, followup=followup)
        with mock.patch.object(discord_gateway, 'make_owner_sender', return_value=sender):
            asyncio.run(gateway.on_press(interaction))
        return response, followup, old_message

    def _owner_gateway(self):
        gateway = discord_gateway.CletusGateway('111', '')
        gateway.owner_user_id = '7'
        return gateway

    def test_a_change_of_the_owner_sends_the_new_question_and_then_takes_the_old_buttons_off(self):
        ask, sender = self._ask(), mock.AsyncMock()
        _, followup, old_message = self._submit(self._owner_gateway(), ask, sender)
        new = sender.await_args.args[0]
        self.assertEqual((cletus_asks.words(new), cletus_asks.find(new['id'])['state']), ('Another text.', cletus_asks.WAITING))
        self.assertEqual(cletus_asks.find(ask['id'])['state'], cletus_asks.CHANGED)
        old_message.edit.assert_awaited_once_with(view=None)
        self.assertIn('Changed.', followup.send.await_args.args[0])

    def test_a_changed_question_that_cannot_be_sent_brings_the_old_one_back_with_its_buttons(self):
        ask, sender = self._ask(), mock.AsyncMock(side_effect=RuntimeError('no connection'))
        with self.assertLogs(discord_gateway.log):
            _, followup, old_message = self._submit(self._owner_gateway(), ask, sender)
        self.assertEqual(cletus_asks.find(ask['id'])['state'], cletus_asks.WAITING)
        self.assertEqual(cletus_asks.find(sender.await_args.args[0]['id'])['state'], cletus_asks.UNSENT)
        old_message.edit.assert_not_awaited()
        self.assertIn('Restored.', followup.send.await_args.args[0])

    def test_a_change_that_cannot_be_saved_is_told_to_the_owner_and_sends_nothing(self):
        ask, sender = self._ask(), mock.AsyncMock()
        with mock.patch.object(cletus_asks, 'apply_change', side_effect=OSError('disk full')), self.assertLogs(discord_gateway.log):
            response, _, old_message = self._submit(self._owner_gateway(), ask, sender)
        self.assertIn('could not be saved', response.send_message.await_args.args[0])
        sender.assert_not_awaited()
        old_message.edit.assert_not_awaited()

    def _changed_and_stopped(self):
        ask = self._ask()
        with self.assertRaises(asyncio.CancelledError):
            self._submit(self._owner_gateway(), ask, mock.AsyncMock(side_effect=asyncio.CancelledError()))
        del self.offered[:]
        return cletus_asks.waiting('1001')[0]

    def test_a_change_cut_off_before_its_send_is_sent_at_the_next_start_once(self):
        new = self._changed_and_stopped()
        cletus_handler_wake.resume_answers()
        cletus_handler_wake.resume_answers()
        self.assertEqual([ask['id'] for ask in self.offered], [new['id']])

    def test_a_cut_off_change_that_still_cannot_be_sent_is_told_to_the_owner(self):
        new = self._changed_and_stopped()
        with mock.patch.object(cletus_handler_wake, 'offer_owner', side_effect=RuntimeError('no connection')), self.assertLogs(cletus_handler_wake.log):
            cletus_handler_wake.resume_answers()
        self.assertEqual(cletus_asks.find(new['id'])['state'], cletus_asks.UNSENT)
        self.assertIn('changed question', self.told[-1])

    def test_an_approval_during_a_resend_that_then_fails_is_not_told_as_a_missing_question(self):
        new = self._changed_and_stopped()
        del self.told[:]

        def offer(ask):
            self._press(ask)
            raise RuntimeError('no connection')
        with mock.patch.object(cletus_handler_wake, 'offer_owner', offer), self.assertLogs(cletus_handler_wake.log):
            cletus_handler_wake.resume_answers()
        self.assertEqual(cletus_asks.find(new['id'])['state'], cletus_asks.APPROVED)
        self.assertEqual([text for text in self.told if 'changed question' in text], [])

    def test_an_approval_during_a_first_send_that_then_fails_is_not_told_as_a_missing_button(self):
        got = []

        def offer(ask):
            got.append(self._press(ask)[0])
            raise TimeoutError()
        with mock.patch.object(cletus_handler_wake, 'offer_owner', offer), self.assertLogs(cletus_handler_wake.log):
            self._ask()
        self.assertEqual(cletus_asks.find(got[0]['id'])['state'], cletus_asks.APPROVED)
        self.assertEqual([text for text in self.told if 'could not send you the button' in text or 'did not finish' in text], [])

    def test_a_sent_change_and_one_being_sent_are_not_sent_again(self):
        ask = self._ask()

        async def sender(new):
            del self.offered[:]
            await asyncio.to_thread(cletus_handler_wake.resume_answers)
        self._submit(self._owner_gateway(), ask, sender)
        cletus_handler_wake.resume_answers()
        self.assertEqual(self.offered, [])

    def test_a_reconnect_while_the_change_form_is_answered_sends_nothing_a_second_time(self):
        ask, sender = self._ask(), mock.AsyncMock()
        real = cletus_asks.apply_change
        del self.offered[:]

        def apply_then_reconnect(*given):
            done = real(*given)
            cletus_handler_wake.resume_answers()
            return done
        with mock.patch.object(cletus_asks, 'apply_change', side_effect=apply_then_reconnect):
            self._submit(self._owner_gateway(), ask, sender)
        self.assertEqual((self.offered, sender.await_count), ([], 1))

    def test_a_second_start_while_a_resend_waits_sends_nothing(self):
        new, calls = self._changed_and_stopped(), []

        def slow(ask):
            calls.append(ask['id'])
            if len(calls) == 1:
                cletus_handler_wake.resume_answers()
        with mock.patch.object(cletus_handler_wake, 'offer_owner', side_effect=slow):
            cletus_handler_wake.resume_answers()
        self.assertEqual(calls, [new['id']])

    def test_a_sent_mark_that_cannot_be_written_leaves_the_delivered_question_waiting(self):
        ask, sender, real = self._ask(), mock.AsyncMock(), cletus_asks._append

        def disk_full_for_the_mark(path, *rows):
            if any(row.get('sent') is True for row in rows):
                raise OSError('disk full')
            real(path, *rows)
        with mock.patch.object(cletus_asks, '_append', side_effect=disk_full_for_the_mark), self.assertLogs(cletus_asks.log):
            _, followup, _ = self._submit(self._owner_gateway(), ask, sender)
        new = sender.await_args.args[0]
        self.assertEqual((cletus_asks.find(new['id'])['state'], cletus_asks.find(ask['id'])['state']), (cletus_asks.WAITING, cletus_asks.CHANGED))
        self.assertNotIn('could not be sent', followup.send.await_args.args[0])

    def test_a_space_or_a_new_line_at_the_end_of_a_change_is_dropped(self):
        sender = mock.AsyncMock()
        self._submit(self._owner_gateway(), self._ask(), sender, text='Another text. \n')
        self.assertEqual(cletus_asks.words(sender.await_args.args[0]), 'Another text.')

    def test_a_change_submitted_by_another_account_or_in_a_server_is_refused_and_writes_nothing(self):
        ask = self._ask()
        path = os.path.join(cletus_requests.state_dir(), 'asks.jsonl')
        before = pathlib.Path(path).read_bytes()
        gateway = discord_gateway.CletusGateway('111', '')
        gateway.owner_user_id = '7'
        for account, guild in ((8, None), (7, 5)):
            with self.subTest(account=account, guild=guild):
                response, followup = mock.AsyncMock(), mock.AsyncMock()
                interaction = types.SimpleNamespace(guild_id=guild, data={'components': [{'components': [{'value': 'Another text.'}]}]},
                                                    user=types.SimpleNamespace(id=account), response=response, followup=followup)
                with self.assertLogs(cletus_asks.log) if guild is None else contextlib.nullcontext():
                    asyncio.run(gateway._change_submit(interaction, cletus_asks.change_id(ask)))
                response.send_message.assert_awaited_once()
                self.assertTrue(response.send_message.call_args.kwargs.get('ephemeral'))
                response.defer.assert_not_awaited()
                followup.send.assert_not_awaited()
                self.assertEqual(pathlib.Path(path).read_bytes(), before)
        self.assertEqual(cletus_asks.find(ask['id'])['state'], cletus_asks.WAITING)

    def test_a_change_press_decides_nothing_and_writes_nothing(self):
        ask = self._ask()
        path = os.path.join(cletus_requests.state_dir(), 'asks.jsonl')
        before = pathlib.Path(path).read_bytes()
        answered, said = cletus_asks.press(cletus_asks.change_id(ask), 7, '7')
        self.assertIsNone(answered)
        self.assertIn('nothing was decided', said)
        self.assertEqual(pathlib.Path(path).read_bytes(), before)

    def test_a_change_by_another_account_is_refused(self):
        ask = self._ask()
        path = os.path.join(cletus_requests.state_dir(), 'asks.jsonl')
        before = pathlib.Path(path).read_bytes()
        with self.assertLogs(cletus_asks.log):
            new, said = cletus_asks.apply_change(cletus_asks.change_id(ask), 8, '7', POST)
        self.assertIsNone(new)
        self.assertIn('Only the owner', said)
        self.assertEqual(pathlib.Path(path).read_bytes(), before)
        self.assertEqual(cletus_asks.find(ask['id'])['state'], cletus_asks.WAITING)

    def _change(self, ask, text='Another text, once.'):
        return cletus_asks.apply_change(cletus_asks.change_id(ask), 7, '7', text)

    def test_a_valid_change_closes_the_old_question_and_waits_a_new_one_in_one_write(self):
        ask = self._ask()
        with mock.patch.object(cletus_asks, '_append', wraps=cletus_asks._append) as write:
            new, _ = self._change(ask, 'One\r\ntwo')
        self.assertEqual(write.call_count, 1)
        self.assertEqual(cletus_asks.find(ask['id'])['state'], cletus_asks.CHANGED)
        self.assertEqual([row['id'] for row in cletus_asks.waiting('1001')], [new['id']])
        self.assertEqual(cletus_asks.words(cletus_asks.find(new['id'])), 'One\ntwo')
        self.assertIsNone(self._press(ask)[0])
        self.assertIsNone(self._change(ask)[0])

    def test_the_sharing_filter_reads_a_change_as_it_would_be_posted(self):
        import outgoing_filter
        ask, read = self._ask(), []
        with mock.patch.object(outgoing_filter, 'check', lambda text: read.append(text) or types.SimpleNamespace(blocked=True)):
            new, said = self._change(ask, 'hi\nsecret')
        self.assertEqual((new, read), (None, ['hi\nsecret']))
        self.assertIn('sharing filter', said)
        self.assertEqual(cletus_asks.find(ask['id'])['state'], cletus_asks.WAITING)

    def test_a_change_that_is_not_kept_leaves_the_old_question_alone_waiting(self):
        ask, sync, failed = self._ask(), os.fsync, []

        def once(fd):
            if not failed:
                failed.append(fd)
                raise OSError('disk')
            sync(fd)
        with mock.patch.object(cletus_asks.os, 'fsync', once), self.assertRaises(OSError):
            self._change(ask)
        self.assertEqual([row['id'] for row in cletus_asks.waiting('1001')], [ask['id']])
        self.assertIsNotNone(self._press(ask)[0])

    def test_a_press_with_a_message_stores_it_on_the_answered_row(self):
        ask = self._ask()
        answered, _ = cletus_asks.press(cletus_asks.button_ids(ask)[0], 7, '7', message='a note')
        self.assertEqual(answered['message'], 'a note')
        self.assertEqual(cletus_asks.find(ask['id'])['message'], 'a note')

    def test_a_press_without_a_message_writes_no_message_field(self):
        answered, _ = self._press(self._ask())
        self.assertNotIn('message', answered)

    def test_an_id_fits_a_discord_button(self):
        self.assertTrue(all(len(one) <= 100 for one in cletus_asks.button_ids(self._ask())))

    def test_the_gateway_is_wired(self):
        source = pathlib.Path(discord_gateway.__file__).read_text(encoding='utf-8')
        self.assertIn('cletus_handler_wake.offer_owner = make_owner_offer(gateway)', source)
        self.assertIn('cletus_handler_wake.find_place = make_place_finder(gateway)', source)
        self.assertIn('asyncio.to_thread(cletus_handler_wake.resume_answers)', source)


class RestoreChangeTests(unittest.TestCase):
    '''restore_change on its own: the ask ledger lives in a temporary folder, no Discord and no model.'''

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        patch = mock.patch.object(cletus_requests, 'state_dir', lambda: self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def _rows(self):
        with open(os.path.join(self.folder, 'asks.jsonl'), encoding='utf-8') as f:
            return f.read().splitlines()

    def _new_and_old(self):
        old = cletus_asks.add('1001', wake_tests.CHAT, WHERE, POST, '555', 'events on Our Server')
        with cletus_asks._locked() as path:
            cletus_asks._append(path, dict(old, state=cletus_asks.CHANGED))
        new = cletus_asks.add('1001', wake_tests.CHAT, WHERE, POST + ' v2', '555', 'events on Our Server')
        return old, new

    def test_a_waiting_new_question_goes_unsent_and_the_old_one_waiting_in_one_write(self):
        old, new = self._new_and_old()
        writes = []
        real_append = cletus_asks._append

        def append(path, *rows):
            writes.append(rows)
            real_append(path, *rows)
        with mock.patch.object(cletus_asks, '_append', append):
            result, said = cletus_asks.restore_change(new, old)
        self.assertEqual(len(writes), 1)
        self.assertEqual([row['id'] for row in writes[0]], [new['id'], old['id']])
        self.assertEqual([row['state'] for row in writes[0]], [cletus_asks.UNSENT, cletus_asks.WAITING])
        latest = cletus_asks._latest()
        self.assertEqual(latest[new['id']]['state'], 'unsent')
        self.assertEqual(latest[old['id']]['state'], 'waiting')
        self.assertEqual(result['state'], 'unsent')
        self.assertIn('Restored', said)

    def test_a_new_question_not_waiting_writes_nothing_and_says_it_did_not_apply(self):
        old, new = self._new_and_old()
        cletus_asks.unsent(new)
        before = self._rows()
        result, said = cletus_asks.restore_change(new, old)
        self.assertIsNone(result)
        self.assertIn('did not apply', said)
        self.assertEqual(self._rows(), before)
        self.assertEqual(cletus_asks._latest()[old['id']]['state'], 'changed')

    def test_the_check_and_the_write_both_run_inside_the_lock(self):
        old, new = self._new_and_old()
        events = []
        real_append = cletus_asks._append
        real_latest = cletus_asks._latest

        @contextlib.contextmanager
        def recorder():
            events.append('enter')
            yield os.path.join(self.folder, 'asks.jsonl')
            events.append('exit')

        def append(path, *rows):
            events.append('write')
            real_append(path, *rows)

        def latest():
            events.append('read')
            return real_latest()
        with mock.patch.object(cletus_asks, '_locked', recorder), \
                mock.patch.object(cletus_asks, '_append', append), \
                mock.patch.object(cletus_asks, '_latest', latest):
            cletus_asks.restore_change(new, old)
        self.assertEqual(events, ['enter', 'read', 'write', 'exit'])


if __name__ == '__main__':
    unittest.main()
