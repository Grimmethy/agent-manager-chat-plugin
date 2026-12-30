'''The handler chat asks the owner with a button: real list, real queue, real chat store and real gateway code; Discord and the model are stand-ins.'''
import asyncio
import json
import os
import threading
import time
import types
import unittest
from unittest import mock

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
        self.offered, self.frozen = [], False
        for patch in (mock.patch.dict(os.environ, {cletus_handler_wake.BUTTONS: '1'}),
                      mock.patch.object(cletus_handler_wake, 'offer_owner', self.offered.append),
                      mock.patch.object(cletus_freeze_gate, 'is_frozen', lambda: self.frozen)):
            patch.start()
            self.addCleanup(patch.stop)

    def _ask(self, line=f'I need a yes.\nask the owner (post in {WHERE}): {POST}', **given):
        self.reply = line
        self._add(**given)
        return self.offered[-1] if self.offered else None

    def _press(self, ask, action=0, account=7):
        return cletus_asks.press(cletus_asks.button_ids(ask)[action], account, '7')

    def _tell(self, ask, reply='done'):
        self.reply = reply
        told = cletus_handler_wake.answered(ask)
        for thread in self.threads:
            thread.join(20)
        return told

    def test_a_question_reaches_the_owner_once_and_the_request_waits(self):
        ask = self._ask()
        self.assertEqual([(a['text'], a['request'], a['chat'], a['place']) for a in self.offered], [(POST, '1001', wake_tests.CHAT, WHERE)])
        self.assertIn('tickets are $5.\nBring your dice.', cletus_asks.message(ask))
        self.assertIn(WHERE, cletus_asks.message(ask))
        self.assertEqual(self.told, [])
        self.assertFalse(any(row.get('failed') for row in cletus_requests.open_requests()))

    def test_an_approval_wakes_the_handler_with_exactly_that_text(self):
        ask = self._ask()
        answered, said = self._press(ask)
        self.assertEqual((answered['state'], answered['by']), ('approved', '7'))
        self.assertIn('Approved', said)
        self.assertTrue(self._tell(answered, lambda: self._close('1001') or 'done'))
        self.assertEqual(len(self.seen), 2)
        self.assertIn('pressed Approve', self.seen[1])
        self.assertIn(json.dumps(cletus_asks.words(ask)), self.seen[1])
        self.assertNotIn('approves nothing', self.seen[1])
        self.assertEqual(self.told, [])

    def test_a_refusal_says_do_not(self):
        answered, _ = self._press(self._ask(), action=1)
        self.assertEqual(answered['state'], 'refused')
        self._tell(answered)
        self.assertIn('Do not post it', self.seen[1])
        self.assertNotIn('pressed Approve', self.seen[1])
        self.assertIn('approves nothing', self.seen[1])

    def test_only_the_owners_account_counts(self):
        ask = self._ask()
        for account, owner in ((8, '7'), (None, '7'), (7, ''), ('', ''), (7, None)):
            with self.subTest(account=account, owner=owner), self.assertLogs(cletus_asks.log):
                self.assertIsNone(cletus_asks.press(cletus_asks.button_ids(ask)[0], account, owner)[0])
        self.assertEqual(len(cletus_asks.waiting('1001')), 1)

    def test_only_a_stored_press_makes_an_approval(self):
        ask = self._ask()
        good = f"cletus-1001{cletus_handler_wake.PRESSED}{ask['id']}"
        self.assertIsNone(cletus_handler_wake.approval(good))  # nobody pressed yet
        self._press(ask)
        self.assertIn('pressed Approve', cletus_handler_wake.approval(good))
        for wrong in ('cletus-1001', f"cletus-1002{cletus_handler_wake.PRESSED}{ask['id']}", f'cletus-1001{cletus_handler_wake.PRESSED}', good + 'x'):
            self.assertIsNone(cletus_handler_wake.approval(wrong))
        self.reply = 'done'
        with cletus_asks._locked() as path:
            cletus_asks._append(path, dict(ask, state='waiting'))
        self._tell(dict(ask, state='approved'))  # a hand-over that says approved without a stored press
        self.assertIn('approves nothing', self.seen[-1])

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

    def test_only_a_post_gets_a_button(self):
        for place in ('plugins.json', '~/.bashrc', 'the terminal', 'the bank transfer form', 'GitHub main branch', '#events after making Bob an admin', '#a (b)',
                      '#events, then delete the old post', '#', '# a', '#a\u0430', '#a\n'):
            self.assertFalse(cletus_asks.by_button(place, 'hello'), place)
        self.assertEqual(cletus_asks.parse('ask the owner (post in #a (b)): x'), [('#a (b)', 'x')])
        for line in ('(other): remove all old messages for good', '(public): make Bob an admin', '(money): transfer 500 to Bob', '(dashboard): turn on the auto poster',
                     '(): x', '(posting in #a): x', '(post in ): x', '(post in #a): ', '(post in `#a`): x', '(post in #a\u200b): x', f"(post in {'a' * 81}): x",
                     f"(post in #a): {'a' * 1701}", '(post in #a): a ``` b', '(post in #a): left \u202e right', '(post in #a): a\u3164b', '(post in #a): a\U000e0141b', '(post in #a): a\u034fb', '(post in #a): \\n\\n', '(post in #a): \\n\\nhello', '(post in #a): a\u2028b',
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
        self.assertIn('the channel of the request', cletus_asks.message(self._ask(f'ask the owner (post in the channel of the request): {POST}')))

    def test_two_quick_answers_give_no_false_notice(self):
        self._ask(f'ask the owner (post in {WHERE}): A\nask the owner (post in {WHERE}): B')
        first, second = [self._press(ask)[0] for ask in self.offered]
        self._tell(first, 'did A')
        self.assertEqual(self.told, [])
        self._tell(second, lambda: self._close('1001') or 'did B')
        self.assertEqual(self.told, [])

    def test_an_answer_cut_off_by_a_restart_is_handed_over_once(self):
        self._press(self._ask())
        self.reply = lambda: self._close('1001') or 'done'
        for _ in range(2):
            cletus_handler_wake.resume_answers()
            for thread in self.threads:
                thread.join(20)
        self.assertEqual(len(self.seen), 2)
        self.assertIn('pressed Approve', self.seen[1])

    def test_a_freeze_or_the_switch_holds_back_an_approval_on_its_way(self):
        for name in ('frozen', 'switch'):
            with self.subTest(name):
                self.offered.clear(), self.told.clear(), self.seen.clear()
                request = '2001' if name == 'frozen' else '2002'
                answered = self._press(self._ask(request_id=request))[0]
                if name == 'frozen':
                    self.frozen = True
                else:
                    os.environ[cletus_handler_wake.BUTTONS] = ''
                with self.assertLogs(cletus_handler_wake.log):
                    self._tell(answered)
                self.assertEqual(len(self.seen), 1)
                self.assertIn(f'Your answer for request {request} did not get through', self.told[-1])
                self.frozen = False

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
        answered = self._press(self._ask())[0]
        with open(os.path.join(self.lists, 'asks.jsonl'), 'ab') as f:
            f.write(b'\xff\xfe\n')
        with self.assertLogs(cletus_handler_wake.log):
            self._tell(answered)
        self.assertEqual(len(self.seen), 1)
        self.assertIn('1001', self.told[-1])
        self._add('1008')
        self.assertIn('1008', self.told[-1])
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

    def _gateway_press(self, pressed_id, account=7, guild=None):
        gateway = discord_gateway.CletusGateway('111', '')
        gateway.owner_user_id = '7'
        press = types.SimpleNamespace(guild_id=guild, data={'custom_id': pressed_id}, user=types.SimpleNamespace(id=account),
                                      response=mock.AsyncMock(), message=mock.AsyncMock())
        self.reply = lambda: self._close('1001') or 'done'
        asyncio.run(gateway.on_press(press))
        for thread in self.threads:
            thread.join(20)
        return press.message

    def test_a_press_in_discord_goes_the_whole_way(self):
        yes, _ = cletus_asks.button_ids(self._ask())
        stranger = self._gateway_press(yes, 8)
        stranger.edit.assert_not_awaited()
        self._gateway_press(yes, guild=5).edit.assert_not_awaited()
        self.assertEqual(len(self.seen), 1)
        message = self._gateway_press(yes)
        message.edit.assert_awaited_once_with(view=None)
        self.assertIn('Approved', message.reply.call_args[0][0])
        self.assertEqual(len(self.seen), 2)
        self.assertEqual(cletus_requests.open_requests(), [])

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
                user.send.assert_awaited_once_with(cletus_asks.message(ask), view=cletus_asks.button_ids(ask))
                user.send.side_effect = ValueError('refused')
                with self.assertRaises(ValueError):
                    offer(ask)
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join(20)

    def test_an_id_fits_a_discord_button(self):
        self.assertTrue(all(len(one) <= 100 for one in cletus_asks.button_ids(self._ask())))

    def test_the_gateway_is_wired(self):
        source = open(discord_gateway.__file__, encoding='utf-8').read()
        self.assertIn('cletus_handler_wake.offer_owner = make_owner_offer(gateway)', source)
        self.assertIn('asyncio.to_thread(cletus_handler_wake.resume_answers)', source)


if __name__ == '__main__':
    unittest.main()
