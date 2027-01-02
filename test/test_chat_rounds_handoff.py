import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

import app  # noqa: E402
import chat_handoff  # noqa: E402
import chat_news  # noqa: E402
import chat_rounds  # noqa: E402
import chat_sessions  # noqa: E402
from tests import test_chat_rounds as base  # noqa: E402


class HandoffGateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_hand_next_job_returns_only_a_job_that_names_the_chat_has_text_and_waits_for_nothing(self):
        good = {'chat_id': '1', 'text': 'ok', 'waits_for': []}
        jobs = [
            {'chat_id': '2', 'text': 'other chat', 'waits_for': []},
            {'chat_id': '1', 'text': '   ', 'waits_for': []},
            {'chat_id': '1', 'text': 'waits', 'waits_for': ['3']},
            good,
        ]
        self.assertIs(chat_rounds.hand_next_job(jobs, '1'), good)
        self.assertIsNone(chat_rounds.hand_next_job(jobs, '9'))
        self.assertIsNone(chat_rounds.hand_next_job([], '1'))
        self.assertIsNone(chat_rounds.hand_next_job([{'text': 'no chat'}], '1'))

    def test_payload_has_exactly_chat_id_and_text(self):
        payload = chat_rounds._handoff_payload({'chat_id': '1', 'text': 'ok', 'patch': 'secret'}, '1')
        self.assertEqual(set(payload), {'chat_id', 'text'})
        self.assertEqual(payload['text'], 'ok')

    def test_read_job_list_returns_none_for_missing_path_and_the_list_for_valid_file(self):
        self.assertIsNone(chat_rounds.read_job_list(os.path.join(self.folder, 'missing.json')))
        path = os.path.join(self.folder, 'jobs.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump([{'chat_id': '1', 'text': 'ok'}], f)
        self.assertEqual(chat_rounds.read_job_list(path), [{'chat_id': '1', 'text': 'ok'}])

    def test_handoff_is_off_when_the_flag_is_unset(self):
        self.assertFalse(chat_handoff.handoff_enabled(env={}))

    def test_rounds_status_data_is_zero_for_a_fresh_folder_and_reads_the_counter(self):
        self.assertEqual(chat_rounds.rounds_status_data(self.folder), 0)
        with open(os.path.join(self.folder, 'rounds.json'), 'w', encoding='utf-8') as f:
            json.dump({chat_rounds.SAVED_ROUNDS: 3}, f)
        self.assertEqual(chat_rounds.rounds_status_data(self.folder), 3)

    def test_hand_next_job_skips_a_non_dict_entry_and_a_job_without_a_chat_id(self):
        good = {'chat_id': 'None', 'text': 'ok', 'waits_for': []}
        jobs = ['not a job', {'chat_id': None, 'text': 'ok', 'waits_for': []}, good]
        self.assertIs(chat_rounds.hand_next_job(jobs, 'None'), good)

    def test_hand_next_job_skips_a_job_whose_text_is_not_a_string(self):
        good = {'chat_id': '1', 'text': 'ok', 'waits_for': []}
        jobs = [{'chat_id': '1', 'text': None, 'waits_for': []}, {'chat_id': '1', 'text': 5, 'waits_for': []}, good]
        self.assertIs(chat_rounds.hand_next_job(jobs, '1'), good)

    def test_hand_next_job_skips_a_job_that_waits_even_with_text(self):
        waiting = {'chat_id': '1', 'text': 'ok', 'waits_for': ['3']}
        good = {'chat_id': '1', 'text': 'ok', 'waits_for': []}
        self.assertIs(chat_rounds.hand_next_job([waiting, good], '1'), good)

    def test_rounds_status_data_ignores_a_negative_or_non_integer_count(self):
        path = os.path.join(self.folder, 'rounds.json')
        for value in (-2, 0, True, 'x', 2.5):
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({chat_rounds.SAVED_ROUNDS: value}, f)
            self.assertEqual(chat_rounds.rounds_status_data(self.folder), 0, value)


class DirectHandoffTest(unittest.TestCase):
    '''The real chat store, hand-over queue, reply code and answer delivery. Only the call to the model is faked.'''
    setUp = base.ChatRoundsTest.setUp
    settle, wait, chat, model = base.ChatRoundsTest.settle, base.ChatRoundsTest.wait, base.ChatRoundsTest.chat, base.ChatRoundsTest.model
    rows, open_pieces, rounds = base.ChatRoundsTest.rows, base.ChatRoundsTest.open_pieces, base.ChatRoundsTest.rounds
    say, on, held, patch, label = (base.ChatRoundsTest.say, base.ChatRoundsTest.on, base.ChatRoundsTest.held, base.ChatRoundsTest.patch,
                                   base.ChatRoundsTest.label)

    def start(self, jobs=None, jobs_on=True):
        '''The manager chat has handed work to chat two before, which is idle again, so a round is due whenever something came in. It has
        replied since, its rounds are on, and then its list is written.'''
        self.script = {self.manager: [f'handoff {self.two}: earlier']}
        self.say()
        self.settle_now()
        self.say()
        self.on()
        if jobs_on:
            chat_rounds.set_jobs_on(self.manager, True)
        if jobs is not None:
            self.write(jobs)
        self.settle_now()
        self.log.clear()

    def settle_now(self):
        end = time.monotonic() + 10
        while time.monotonic() < end and (left := [t for t in threading.enumerate() if t not in self.before]):
            left[0].join(1)

    def write(self, jobs):
        with open(chat_rounds.job_list_path(self.manager), 'w', encoding='utf-8') as f:
            f.write(jobs if isinstance(jobs, str) else json.dumps(jobs))

    def job(self, key, to, **more):
        return dict({'id': key, 'chat_id': to, 'text': 'do ' + key, 'waits_for': []}, **more)

    def run_checks(self):
        chat_rounds.check_safely(self.storage)
        self.settle_now()

    def sent(self):
        return sorted((r['to_chat'], r['text'], r['state']) for r in self.rows() if r['id'].startswith('job-'))

    def received(self, chat):
        return [r['text'] for r in chat_sessions._read_session(self.storage, chat)['transcript'] if r.get('role') == 'user']

    def test_switch_off_starts_the_manager_round_and_hands_no_job_out(self):
        self.script = {self.manager: [f'handoff {self.one}: a']}
        self.on()
        self.write([self.job('j1', self.two)])
        self.say()
        self.settle_now()
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.log, [self.manager, self.one, self.manager])

    def test_a_ready_job_reaches_its_chat_as_a_turn_and_the_manager_is_not_asked(self):
        self.start([self.job('j1', self.one, patch='secret patch')])
        self.script = {self.one: [self.held(0, 'built it')]}
        chat_rounds.check_safely(self.storage)
        self.wait(lambda: self.one in self.log)
        self.gates[0].set()
        self.wait(lambda: [s for _, _, s in self.sent()] == ['sent'])
        self.settle_now()
        self.assertIn('do j1', self.received(self.one)[-1])
        self.assertNotIn('secret', self.received(self.one)[-1])
        answers = [r for r in chat_sessions._read_session(self.storage, self.manager)['transcript'] if str(r.get('handoffId')).startswith('job-')]
        self.assertEqual([r['answer']['text'] for r in answers], ['built it'])
        self.assertEqual(chat_rounds.rounds_status_data(), 1)
        self.assertEqual(self.label()['savedRounds'], 1)
        self.assertIn('rounds saved so far: 1', self.label()['label'])

    def test_the_next_job_goes_out_without_a_round_and_the_round_starts_when_the_list_has_none(self):
        self.start([self.job('j1', self.one), self.job('j2', self.one)])
        self.script = {self.one: ['first', self.held(0, 'second')]}
        chat_rounds.check_safely(self.storage)
        self.wait(lambda: self.log.count(self.one) == 2)
        time.sleep(0.3)
        self.assertNotIn(self.manager, self.log)
        self.gates[0].set()
        self.wait(lambda: self.manager in self.log)
        self.settle_now()
        self.assertEqual(self.log.count(self.manager), 1)
        self.assertEqual(chat_rounds.rounds_status_data(), 2)

    def test_a_job_goes_out_once(self):
        self.start([self.job('j1', self.one), {'chat_id': self.two, 'text': 'no id'}])
        self.run_checks()
        self.run_checks()
        self.assertEqual(self.sent(), sorted([(self.one, 'do j1', 'sent'), (self.two, 'no id', 'sent')]))
        self.assertEqual(chat_rounds.rounds_status_data(), 2)

    def test_a_waiting_job_and_the_writers_own_patch_are_not_handed_out(self):
        self.start([self.job('j1', self.one, waits_for=['j0']), self.job('j2', self.one, writer=self.one),
                    self.job('j3', self.two, writer=self.one)])
        self.run_checks()
        self.assertEqual(self.sent(), [(self.two, 'do j3', 'sent')])

    def test_a_failed_job_starts_the_round_and_holds_back_that_chats_next_job(self):
        self.start([self.job('j1', self.one), self.job('j2', self.one)])
        self.script = {self.one: [RuntimeError('broke')], self.manager: [self.held(1)]}
        chat_rounds.check_safely(self.storage)
        self.wait(lambda: self.manager in self.log)
        time.sleep(0.3)
        self.assertEqual(self.sent(), [(self.one, 'do j1', 'failed')])

    def test_a_list_that_cannot_be_read_leaves_the_round_as_today(self):
        for broken in ('not json', '{"jobs": {}}'):
            with self.subTest(broken):
                self.script = {self.manager: [f'handoff {self.one}: a']}
                self.say()
                self.settle_now()
                self.on()
                chat_rounds.set_jobs_on(self.manager, True)
                self.write(broken)
                self.log.clear()
                self.script = {self.manager: [f'handoff {self.one}: b']}
                self.say()
                self.settle_now()
                self.assertEqual(self.log, [self.manager, self.one, self.manager])
                self.assertEqual(self.sent(), [])

    def test_news_starts_the_round_even_when_the_list_keeps_the_chat_busy(self):
        self.start([self.job('j1', self.one), self.job('j2', self.one)])
        self.script = {self.one: ['first', self.held(0)]}
        with mock.patch.object(chat_rounds, '_fresh', return_value=['x']), mock.patch.object(chat_rounds.chat_news, 'text_for', return_value=''):
            chat_rounds.check_safely(self.storage)
            self.wait(lambda: self.manager in self.log)
        self.assertFalse(self.gates[0].is_set())

    def test_a_stopped_manager_reply_hands_nothing_out(self):
        self.start()
        chat_sessions.record_turn_error(self.storage, self.manager, 'stopped')
        self.write([self.job('j1', self.one)])
        self.run_checks()
        self.assertEqual(self.sent(), [])

    def test_the_weekly_pace_holds_the_jobs(self):
        self.start([self.job('j1', self.one)])
        later = datetime.now(timezone.utc) + timedelta(hours=1)
        with mock.patch.object(chat_rounds.weekly_pace, 'check', return_value=(later, 'fast')), \
                mock.patch.object(chat_rounds, '_start_timer') as timer:
            chat_rounds._timers.clear()
            self.run_checks()
        self.assertEqual(self.sent(), [])
        self.assertEqual(timer.call_count, 1)

    def test_a_chat_that_becomes_free_gets_its_job(self):
        self.start()
        self.script = {self.one: [self.held(0)]}
        busy = threading.Thread(target=self.say, args=(self.one,))
        busy.start()
        self.wait(lambda: chat_sessions.is_busy(self.one))
        self.write([self.job('j1', self.one)])
        chat_rounds.check_safely(self.storage)
        self.assertEqual(self.sent(), [])
        self.gates[0].set()
        self.wait(lambda: [s for _, _, s in self.sent()] == ['sent'])

    def test_the_stop_for_handovers_turns_the_jobs_off(self):
        self.start([self.job('j1', self.one)])
        chat_rounds.all_off()
        self.assertFalse(chat_rounds.jobs_on())
        self.run_checks()
        self.assertEqual(self.sent(), [])

    def test_the_switch_route_and_the_round_text_name_the_list_and_the_chat_may_write_it(self):
        client = app.app.test_client()
        url = f'/api/chat/{self.manager}/hand-jobs'
        self.assertEqual(client.patch(url, json={'on': 'yes'}).status_code, 400)
        self.assertEqual(client.patch('/api/chat/chat-none/hand-jobs', json={'on': True}).status_code, 404)
        self.say()
        self.on()
        self.assertFalse(chat_rounds.jobs_on(self.manager))
        self.assertNotIn('job list', chat_rounds._text(self.storage, self.manager))
        self.assertEqual(client.patch(url, json={'on': True}).get_json(), {'ok': True, 'handJobs': True, 'autoRounds': True})
        self.wait(lambda: self.log.count(self.manager) == 2)
        self.assertIn(chat_rounds.job_list_path(self.manager), self.received(self.manager)[-1])

    def test_a_written_job_list_wakes_the_watch(self):
        folders = chat_news._folders()
        self.assertIn(chat_news.jobs_folder(), folders)
        os.makedirs(chat_news._critical_dir(), exist_ok=True)
        watch = chat_news._open_watch(folders)
        self.addCleanup(os.close, watch)
        self.write([])
        self.assertTrue(chat_news._read(os.read(watch, 65536))[0])


if __name__ == '__main__':
    unittest.main()
