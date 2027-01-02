'''Tests for chat_rounds: the real chat store, reply code, answer delivery and hand-over queue. Only the call to the model is faked.'''
import os
import shutil
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import app
import chat_handoff
import chat_rounds
import chat_sessions
import config
import handoff_turns
import question_link


class ChatRoundsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.storage = self.root / 'chats'
        self.script, self.seen, self.log = {}, [], []
        for patch in (mock.patch.dict(os.environ, {chat_handoff.SWITCH: '1', chat_handoff.DIR_VAR: str(self.root / 'handoff')}),
                      mock.patch.object(app, 'CHAT_STORAGE_DIR', self.storage),
                      mock.patch.object(config, 'CORE_REPO_ROOT', self.root / 'core'),
                      mock.patch.object(config, 'FEATURES_DIR', self.root / 'features'),
                      mock.patch.object(chat_sessions, '_send_claude', self.model)):
            patch.start()
            self.addCleanup(patch.stop)
        self.manager, self.one, self.two = self.chat(), self.chat(), self.chat()
        self.gates = [threading.Event() for _ in range(3)]
        self.before = threading.enumerate()
        self.addCleanup(self.settle)

    def settle(self):
        for gate in self.gates:
            gate.set()
        end = time.monotonic() + 25
        while time.monotonic() < end and (left := [t for t in threading.enumerate() if t not in self.before]):
            left[0].join(1)  # a thread may start the next one: look again until none is left

    def wait(self, found):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if found():
                return
            time.sleep(0.01)
        self.fail('it did not happen in time')

    def chat(self):
        session = chat_sessions._new_session(['.'], None, 'claude', None, None)
        chat_sessions._write_session(self.storage, session)
        return session['id']

    def model(self, session, message, *args, **kwargs):
        '''The next scripted reply of this chat: a text, an exception, or a function that gives one.'''
        chat = session['id']
        self.log.append(chat)
        if chat == self.manager:
            stored = chat_sessions._read_session(self.storage, chat)['transcript']
            self.seen.append((chat_rounds.TEXT[:40] in message, sum(1 for row in stored if row.get('handoffId')), self.open_pieces()))
        reply = self.script[chat].pop(0) if self.script.get(chat) else 'done'
        reply = reply() if callable(reply) else reply
        if isinstance(reply, Exception):
            raise reply
        return reply

    def rows(self):
        with chat_handoff._locked() as folder:
            return chat_handoff._latest(chat_handoff._rows(folder)).values()

    def open_pieces(self):
        return sum(1 for r in self.rows() if r['from_chat'] == self.manager and r['state'] in chat_rounds.OPEN)

    def rounds(self):
        '''One (answers in the chat, open pieces) for each round that reached the model.'''
        return [(answers, still_open) for is_round, answers, still_open in self.seen if is_round]

    def say(self, chat=None):
        try:
            return list(chat_sessions.stream_message(self.storage, chat or self.manager, 'begin'))
        except RuntimeError:
            return []

    def on(self, chat=None):
        chat_rounds.set_on(chat or self.manager, True)

    def held(self, gate, reply='done'):
        return lambda: (self.gates[gate].wait(10), reply)[1]

    def patch(self, value, chat=None):
        return app.app.test_client().patch(f'/api/chat/{chat or self.manager}/auto-rounds', json={'on': value})

    def label(self):
        return app.app.test_client().get(f'/api/chat/{self.manager}/auto-rounds').get_json()

    def test_the_next_round_starts_once_when_the_last_chat_reported_back(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a\nhandoff {self.two}: b'], self.two: [self.held(0)]}
        self.say()
        self.wait(lambda: any(r['to_chat'] == self.one and r['state'] == 'sent' for r in self.rows()))
        self.wait(lambda: self.rounds())
        self.settle()
        self.assertEqual(self.rounds(), [(1, 1), (2, 0)])
        chat_rounds.check(self.storage)  # as after a restart
        self.settle()
        self.assertEqual(len(self.rounds()), 2)  # it handed nothing over, so the rounds rest
        self.assertIn('resting', self.label()['label'])

    def round_texts(self):
        stored = chat_sessions._read_session(self.storage, self.manager)['transcript']
        return [row['text'] for row in stored if row.get('role') == 'user' and chat_rounds.TEXT[:40] in row.get('text', '')]

    def start_with_one_slow_chat(self, *replies):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a\nhandoff {self.two}: b', *replies], self.two: [self.held(0)]}
        self.say()

    def test_one_slow_chat_does_not_hold_up_the_round(self):
        self.start_with_one_slow_chat()
        self.wait(lambda: self.rounds())
        time.sleep(0.3)
        self.assertEqual(self.rounds(), [(1, 1)])  # once, while the second chat still works
        text = self.round_texts()[0]
        self.assertIn(f'Still working: chat ({self.two}).', text)
        self.assertIn(f'free chats: chat ({self.one}).', text)
        self.settle()
        self.assertEqual(self.rounds(), [(1, 1), (2, 0)])  # its answer starts the next one

    def test_a_round_beside_a_slow_chat_gives_it_no_second_piece(self):
        self.start_with_one_slow_chat(f'handoff {self.two}: again\nhandoff {self.one}: c\nhandoff {self.one}: d')
        self.wait(lambda: self.log.count(self.one) == 2)
        time.sleep(0.3)
        self.assertEqual([(r['to_chat'], r['text']) for r in self.rows() if r['from_chat'] == self.manager],
                         [(self.one, 'a'), (self.two, 'b'), (self.one, 'c')])
        stored = chat_sessions._read_session(self.storage, self.manager)['transcript']
        self.assertEqual(sum('still has your earlier piece' in row.get('text', '') for row in stored), 2)

    def test_an_answer_that_comes_in_during_such_a_round_is_read_by_the_next(self):
        def while_the_slow_one_ends():
            self.gates[0].set()
            self.wait(lambda: sum(1 for r in self.rows() if r['state'] == 'sent' and r['from_chat'] == self.manager) == 2)
            self.assertEqual(self.open_pieces(), 0)
            return 'nothing to hand over'
        self.start_with_one_slow_chat(while_the_slow_one_ends)
        self.wait(lambda: len(self.rounds()) == 2)
        self.settle()
        self.assertEqual(self.rounds(), [(1, 1), (2, 0)])
        self.assertIn('Every chat you handed work to has reported back', self.round_texts()[1])

    def test_no_round_while_no_chat_is_free(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a\nhandoff {self.two}: b'], self.one: [self.held(0)], self.two: [self.held(1)]}
        self.say()
        self.wait(lambda: self.one in self.log and self.two in self.log)
        self.assertEqual(chat_rounds.why_not(self.storage, self.manager), 'chats are working')

    def test_a_round_may_hand_on_and_is_followed_by_the_next(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a', f'handoff {self.two}: more']}
        self.say()
        self.settle()
        self.assertEqual([c for c in self.log if c != self.manager], [self.one, self.two])
        self.assertEqual(self.rounds(), [(1, 0), (2, 0)])

    def test_a_turn_that_another_chat_or_an_answer_started_still_hands_nothing_on(self):
        self.on()
        session = chat_sessions._read_session(self.storage, self.manager)
        for mark in ({'handoff': {'from': self.one, 'id': 'x'}}, {'handoff': {'from': 'pipeline', 'id': 'x'}}, {'answer': {'who': 'rounds'}}, {'handoff': 'rounds'}):
            with self.subTest(mark=mark):
                session['transcript'] = [dict(mark, role='user', text='t')]
                handoff_turns._on_reply(self.storage, session, f'handoff {self.two}: b')
                self.settle()
                self.assertEqual(self.log, [])

    def test_a_round_of_a_chat_whose_switch_went_off_hands_nothing_on(self):
        self.on()

        def off_meanwhile():
            self.assertEqual(self.patch(False).status_code, 200)  # also while the chat replies
            return f'handoff {self.two}: b'
        self.script = {self.manager: [f'handoff {self.one}: a', off_meanwhile]}
        self.say()
        self.settle()
        self.assertEqual((len(self.rounds()), self.log.count(self.two)), (1, 0))

    def test_a_chat_whose_switch_is_off_gets_no_round(self):
        self.script = {self.manager: [f'handoff {self.one}: a']}
        self.say()
        self.settle()
        self.assertEqual((self.rounds(), self.label()), ([], {}))

    def test_pieces_that_failed_or_came_back_empty_are_followed_by_no_round(self):
        for reply in (RuntimeError('no model'), ''):
            with self.subTest(reply=reply):
                self.on()
                self.script = {self.manager: [f'handoff {self.one}: a'], self.one: [reply]}
                self.say()
                self.settle()
                self.assertEqual(self.rounds(), [])
                self.assertEqual([r['state'] for r in self.rows()][-1], 'failed')

    def test_one_round_after_the_owners_own_turn_handed_over_more(self):
        self.on()

        def owners_turn():
            self.gates[0].set()  # the first piece ends while the owner's turn runs
            self.wait(lambda: any(r['to_chat'] == self.one and r['state'] == 'sent' for r in self.rows()))
            return f'handoff {self.two}: b'
        self.script = {self.manager: [f'handoff {self.one}: a', owners_turn], self.one: [self.held(0)], self.two: [self.held(1)]}
        self.say()
        self.say()
        self.wait(lambda: self.rounds())  # the first answer is in and that chat is free: the slow one does not hold it up
        time.sleep(0.3)
        self.assertEqual(self.rounds(), [(1, 1)])
        self.settle()
        self.assertEqual(self.rounds(), [(1, 1), (2, 0)])

    def test_a_round_sees_every_answer_that_came_in_while_the_chat_was_busy(self):
        self.on()

        def owners_turn():
            self.gates[0].set()
            self.wait(lambda: sum(1 for r in self.rows() if r['state'] == 'sent') == 2)
            return 'ok'
        self.script = {self.manager: [f'handoff {self.one}: a\nhandoff {self.two}: b', owners_turn], self.one: [self.held(0)], self.two: [self.held(0)]}
        self.say()
        self.say()
        self.settle()
        self.assertEqual(self.rounds(), [(2, 0)])

    def test_the_owners_stop_starts_no_round(self):
        self.on()

        def owners_turn():
            self.gates[0].set()
            self.wait(lambda: any(r['to_chat'] == self.one and r['state'] == 'sent' for r in self.rows()))
            self.assertEqual(app.app.test_client().post(f'/api/chat/{self.manager}/stop').status_code, 200)
            return 'x'
        self.script = {self.manager: [f'handoff {self.one}: a', owners_turn], self.one: [self.held(0)]}
        self.say()
        app.app.test_client().post(f'/api/chat/{self.manager}/message', json={'message': 'hello'}).get_data()
        self.settle()
        self.assertEqual(self.rounds(), [])
        self.assertIn('failed or was stopped', self.label()['label'])

    def test_a_round_that_is_not_due_any_more_is_dropped_before_the_model_is_asked(self):
        self.on()
        for change in ('off', 'open'):
            with self.subTest(change=change):
                chat_handoff.enqueue(chat_rounds.SENDER, self.manager, chat_rounds.TEXT, f'round-{change}.now')
                if change == 'off':
                    chat_rounds.set_on(self.manager, False)
                else:
                    self.on()
                    chat_handoff.enqueue(self.manager, self.two, 'b', 'open')
                handoff_turns._drain_chat(self.storage, self.manager)
                self.assertEqual((self.rounds(), [r['state'] for r in self.rows() if r['id'] == f'round-{change}.now']), ([], ['failed']))

    def test_a_busy_chat_and_one_with_an_answer_on_its_way_are_not_due(self):
        self.on()
        self.assertEqual(chat_rounds.why_not(self.storage, self.manager, forced=True), '')
        with mock.patch.object(chat_sessions, '_busy_sessions', {self.manager}):
            self.assertEqual(chat_rounds.why_not(self.storage, self.manager, forced=True), 'it is replying')
        with mock.patch.dict(question_link._kept_returns, {'x': {'asking_chat': self.manager, 'message': {}}}):
            self.assertEqual(chat_rounds.why_not(self.storage, self.manager, forced=True), 'an answer is on its way')
        with mock.patch.dict(question_link._kept_returns, {'x': {'asking_chat': self.one, 'message': {}}}):
            self.assertEqual(chat_rounds.why_not(self.storage, self.manager, forced=True), '')

    def test_a_round_that_fails_before_it_is_stored_is_not_tried_again_for_the_same_answers(self):
        self.on()
        real, tries = chat_sessions._stream_message_turn, []

        def broken(storage, session, message, **kwargs):
            if chat_rounds.TEXT[:40] in message:
                tries.append(1)
                raise OSError('disk')
            return real(storage, session, message, **kwargs)
        self.script = {self.manager: [f'handoff {self.one}: a']}
        with mock.patch.object(chat_sessions, '_stream_message_turn', broken), mock.patch.object(chat_sessions, 'record_turn_error'):
            self.say()
            self.settle()
        self.assertEqual(len(tries), 1)
        self.assertIn('could not be started', self.label()['label'])
        self.script = {self.manager: [f'handoff {self.two}: b']}
        self.say()
        self.settle()
        self.assertEqual(len(self.rounds()), 1)  # a newer answer starts one again

    def test_what_is_written_between_the_last_answer_and_the_round_does_not_lose_it(self):
        answer = {'role': 'user', 'text': 'a', 'handoffId': 'good', 'answer': {}}
        own = [{'role': 'user', 'text': 'go'}, {'role': 'assistant', 'text': 'handed over'}]
        between = {'a turn of another chat': [{'role': 'user', 'text': 't', 'handoff': {'from': self.one}, 'answer': {}}, {'role': 'assistant', 'text': 'ok'}],
                   'an answer to a question': [{'role': 'user', 'text': 't', 'answer': {}}, {'role': 'assistant', 'text': 'ok'}],
                   'a text only put into the chat': [{'role': 'user', 'text': 't'}], 'a model change': [{'role': 'assistant', 'text': 'm', 'marker': True}], 'nothing': []}
        for name, rows in between.items():
            with self.subTest(name):
                reply, came_in = chat_rounds._last_own_reply(own + [answer] + rows)
                self.assertEqual((reply, came_in), (own[1], ['good']))
        failed = {'role': 'assistant', 'text': 'Error', 'error': True}
        self.assertEqual(chat_rounds._last_own_reply(own + [answer, {'role': 'user', 'text': 't', 'handoff': {'from': self.one}}, failed])[0], failed)
        round_turn = [{'role': 'user', 'text': 't', 'handoff': {'from': 'rounds'}, 'answer': {}}, {'role': 'assistant', 'text': 'rest'}]
        self.assertEqual(chat_rounds._last_own_reply(own + [answer] + round_turn), (round_turn[1], []))
        self.assertEqual(chat_rounds._last_own_reply([])[0], None)

    def limit_clock(self, now):
        '''A faked clock for chat_rounds; its one-shot wake-ups are recorded in self.timers instead of being run by a timer.'''
        self.now, self.timers = now, []
        for patch in (mock.patch.object(chat_rounds, '_now', lambda: self.now),
                      mock.patch.object(chat_rounds, '_start_timer', lambda delay, fn, *args: self.timers.append((delay, fn, args)))):
            patch.start()
            self.addCleanup(patch.stop)
        chat_rounds._timers.clear()

    def limit_error(self, reset, at=None, zone='UTC', stamp=None):
        '''The reply of a turn that fails on a usage limit: the error is kept in the chat as the page does, with the time it failed at, then the turn raises.'''
        text = f'usage_limit_reached: resets {reset} ({zone})' if reset else 'usage limit reached'
        if stamp is None and at is not None:
            stamp = at.isoformat().replace('+00:00', 'Z')

        def fail():
            if stamp is not None:  # the turn's placeholder keeps the time it was made, so the failure time is written into it
                session = chat_sessions._read_session(self.storage, self.manager)
                if session['transcript'] and session['transcript'][-1]['role'] == 'assistant':
                    session['transcript'][-1]['timestamp'] = stamp
                    chat_sessions._write_session(self.storage, session)
            chat_sessions.record_turn_error(self.storage, self.manager, text)
            return RuntimeError(text)
        return fail

    def test_a_usage_limit_waits_until_its_reset_time_and_then_one_round_starts(self):
        self.limit_clock(datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc))
        self.on()
        self.script = {self.manager: [self.limit_error('Jan 2 2027 11am')]}
        self.say()
        chat_rounds.check_safely(self.storage)
        self.settle()
        self.assertEqual(self.rounds(), [])
        self.assertIn('until 2027-01-02 11:01 UTC', self.label()['label'])
        self.assertEqual([delay for delay, _, _ in self.timers], [129660.0])
        self.now = datetime(2027, 1, 2, 11, 1, tzinfo=timezone.utc)
        _, wake, args = self.timers[0]
        wake(*args)  # the one-shot wake-up at the reset time
        self.wait(lambda: self.rounds())
        self.settle()
        self.assertEqual(len(self.rounds()), 1)
        chat_rounds.check_safely(self.storage)
        self.settle()
        self.assertEqual(len(self.rounds()), 1)

    def test_after_a_restart_the_round_still_starts_once_at_the_reset_time(self):
        self.limit_clock(datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc))
        self.on()
        self.script = {self.manager: [self.limit_error('Jan 2 2027 11am')]}
        self.say()
        chat_rounds.check_safely(self.storage)
        chat_rounds._timers.clear()  # a restart loses the in-memory wake-up
        self.now = datetime(2027, 1, 2, 11, 1, tzinfo=timezone.utc)
        chat_rounds.check_safely(self.storage)  # the start-up check
        self.wait(lambda: self.rounds())
        self.settle()
        self.assertEqual(len(self.rounds()), 1)

    def test_a_second_usage_limit_after_the_reset_waits_for_its_own_reset_time(self):
        self.limit_clock(datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc))
        self.on()
        self.script = {self.manager: [self.limit_error('Jan 2 2027 11am'), self.limit_error('Jan 5 2027 11am')]}
        self.say()
        chat_rounds.check_safely(self.storage)
        self.now = datetime(2027, 1, 2, 11, 1, tzinfo=timezone.utc)
        chat_rounds.check_safely(self.storage)
        self.wait(lambda: len(self.rounds()) == 1)
        self.settle()
        self.assertEqual(len(self.rounds()), 1)
        self.assertIn('until 2027-01-05 11:01 UTC', self.label()['label'])
        self.now = datetime(2027, 1, 5, 11, 1, tzinfo=timezone.utc)
        chat_rounds.check_safely(self.storage)
        self.wait(lambda: len(self.rounds()) == 2)
        self.settle()
        self.assertEqual(len(self.rounds()), 2)

    def test_a_usage_limit_without_a_reset_time_rests_and_says_so(self):
        self.on()
        self.script = {self.manager: [self.limit_error(None)]}
        self.say()
        self.settle()
        self.assertEqual(self.rounds(), [])
        self.assertIn('no reset time is known', self.label()['label'])

    def test_a_limit_reset_time_is_read_from_the_moment_the_reply_failed(self):
        failed = datetime(2026, 12, 31, 15, 41, tzinfo=timezone.utc)
        self.limit_clock(failed)
        self.on()
        self.script = {self.manager: [self.limit_error('11:10am', failed, 'America/Denver')]}
        self.say()
        chat_rounds.check_safely(self.storage)
        self.settle()
        self.assertEqual(self.rounds(), [])
        self.assertIn('until 2026-12-31 18:11 UTC', self.label()['label'])
        self.assertEqual([delay for delay, _, _ in self.timers], [9000.0])
        self.now = datetime(2026, 12, 31, 18, 11, tzinfo=timezone.utc)
        _, wake, args = self.timers[0]
        wake(*args)
        self.wait(lambda: self.rounds())
        self.settle()
        self.assertEqual(len(self.rounds()), 1)
        chat_rounds.check_safely(self.storage)
        self.settle()
        self.assertEqual(len(self.rounds()), 1)

    def test_after_a_restart_the_reset_time_read_from_the_failure_starts_one_round(self):
        failed = datetime(2026, 12, 31, 15, 41, tzinfo=timezone.utc)
        self.limit_clock(failed)
        self.on()
        self.script = {self.manager: [self.limit_error('11:10am', failed, 'America/Denver')]}
        self.say()
        chat_rounds.check_safely(self.storage)
        chat_rounds._timers.clear()  # a restart loses the in-memory wake-up
        self.now = datetime(2026, 12, 31, 19, 0, tzinfo=timezone.utc)
        chat_rounds.check_safely(self.storage)  # the first look after the restart
        self.wait(lambda: self.rounds())
        self.settle()
        self.assertEqual(len(self.rounds()), 1)
        chat_rounds.check_safely(self.storage)
        self.settle()
        self.assertEqual(len(self.rounds()), 1)

    def test_a_limit_without_a_readable_timestamp_gives_no_reset_time(self):
        self.on()
        self.script = {self.manager: [self.limit_error('11:10am', zone='America/Denver', stamp='not a time')]}
        self.say()
        self.settle()
        self.assertEqual(self.rounds(), [])
        self.assertIn('no reset time is known', self.label()['label'])

    def test_another_error_still_rests_the_rounds(self):
        self.on()
        self.script = {self.manager: [RuntimeError('no model')]}
        self.say()
        self.settle()
        self.assertEqual(self.rounds(), [])
        self.assertIn('failed or was stopped', self.label()['label'])

    def test_a_piece_cancelled_while_it_runs_is_still_open(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a'], self.one: [self.held(0)]}
        self.say()
        self.wait(lambda: self.one in self.log)
        app.app.test_client().post('/api/chat/handoffs/stop')
        self.patch(True)
        time.sleep(0.3)
        self.assertEqual(self.rounds(), [])
        self.settle()
        self.assertEqual(self.rounds(), [(1, 0)])

    def test_a_piece_cancelled_while_it_ran_is_not_open_after_a_restart(self):
        self.on()
        chat_handoff.enqueue(self.manager, self.one, 'a', 'x')
        with chat_handoff._locked() as folder:
            chat_handoff._append(folder, dict(chat_handoff._latest(chat_handoff._rows(folder))['x'], state='sending'))
        chat_handoff.cancel_queued()
        with mock.patch.object(chat_sessions, '_busy_sessions', {self.one}):
            self.assertEqual(chat_rounds.why_not(self.storage, self.manager, forced=True), 'chats are working')
            chat_handoff._loaded.clear()
            self.assertEqual(chat_handoff.load_once(), 0)
            self.assertEqual(chat_rounds.why_not(self.storage, self.manager, forced=True), '')

    def test_a_round_taken_back_does_not_use_up_its_answers(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a']}
        real, looks = chat_rounds._look, []

        def look(storage, chat, forced=False, sending=None, **more):
            if sending and not looks:
                looks.append(1)
                return 'it is replying', ''
            return real(storage, chat, forced, sending, **more)
        with mock.patch.object(chat_rounds, '_look', look):
            self.say()
            self.settle()
        self.assertEqual((looks, len(self.rounds())), ([1], 1))

    def test_the_stop_cancels_what_waits_also_when_the_switch_cannot_be_saved(self):
        chat_handoff.enqueue(self.manager, self.one, 'a', 'x')
        with mock.patch.object(chat_rounds, 'all_off', side_effect=OSError('disk')):
            self.assertEqual(app.app.test_client().post('/api/chat/handoffs/stop').status_code, 500)
        self.assertEqual([r['state'] for r in self.rows()], ['cancelled'])

    def test_the_stop_for_hand_overs_turns_the_rounds_off(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a\nhandoff {self.two}: b'], self.one: [self.held(0)], self.two: [self.held(1)]}
        self.say()
        self.wait(lambda: self.one in self.log and self.two in self.log)
        self.assertEqual(app.app.test_client().post('/api/chat/handoffs/stop').status_code, 200)
        self.settle()
        self.assertEqual((self.rounds(), self.label()['on']), ([], False))

    def test_a_failed_round_is_not_repeated_by_itself_and_turning_on_starts_one(self):
        self.on()
        self.script = {self.manager: [f'handoff {self.one}: a', RuntimeError('limit')]}
        self.say()
        self.settle()
        chat_rounds.check(self.storage)
        self.settle()
        self.assertEqual(len(self.rounds()), 1)
        self.assertIn('failed or was stopped', self.label()['label'])
        for count in (2, 3):
            self.assertEqual(self.patch(True).get_json(), {'ok': True, 'autoRounds': True})
            self.settle()
            self.assertEqual(len(self.rounds()), count)

    def test_turning_on_starts_a_round_in_that_chat_only_and_turning_off_none(self):
        self.on(self.two)
        self.patch(True)
        self.settle()
        self.assertEqual(self.log, [self.manager])
        self.patch(False)
        self.settle()
        self.assertEqual((self.log, self.label()), ([self.manager], {'on': False, 'label': 'Waits for you between rounds'}))

    def test_the_route_refuses_what_it_does_not_know(self):
        self.assertEqual([self.patch('yes').status_code, self.patch(True, 'chat-0-none').status_code], [400, 404])

    def test_nothing_happens_while_hand_overs_are_off(self):
        self.on()
        with mock.patch.dict(os.environ, {chat_handoff.SWITCH: ''}):
            self.assertEqual(chat_rounds.check(self.storage, self.manager, forced=True), 0)

    def test_an_error_in_the_check_ends_nothing(self):
        with mock.patch.object(chat_handoff, '_locked', side_effect=OSError('disk')), self.assertLogs('chat_rounds', 'ERROR'):
            chat_rounds.check_safely(self.storage)

    def test_a_damaged_switch_file_reads_as_off(self):
        self.on()
        (self.root / 'handoff' / 'rounds.json').write_text('{"')
        self.assertFalse(chat_rounds.is_on(self.manager))


if __name__ == '__main__':
    unittest.main()
