import contextlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

import chat_handoff  # noqa: E402
import chat_rounds  # noqa: E402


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


class FakeModelClient:
    '''Records each prompt it is asked to answer. Only a Manager round asks it.'''

    def __init__(self):
        self.calls = []

    def generate(self, prompt):
        self.calls.append(prompt)
        return 'model reply'


class DirectHandoffTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = self._tmp.name
        self.job_path = os.path.join(self.folder, 'jobs.json')
        self.client = FakeModelClient()
        self.sent = []
        # Everything that would reach a live system is replaced: the job list, the chat, the model, the counter folder.
        self.manager_round = self._patch(chat_rounds, 'check', side_effect=lambda *a: self.client.generate('manager round'))
        self._patch(chat_rounds, '_job_list_path', return_value=self.job_path)
        self._patch(chat_rounds.chat_sessions, 'add_system_row', side_effect=self._add_row)
        self._patch(chat_handoff, '_locked', side_effect=self._fake_locked)

    def tearDown(self):
        self._tmp.cleanup()

    def _patch(self, owner, name, **kwargs):
        p = mock.patch.object(owner, name, **kwargs)
        started = p.start()
        self.addCleanup(p.stop)
        return started

    @contextlib.contextmanager
    def _fake_locked(self):
        yield self.folder

    def _add_row(self, storage_dir, chat_id, text):
        self.sent.append((chat_id, text))
        return {'transcript': []}

    def _write_jobs(self, jobs):
        with open(self.job_path, 'w', encoding='utf-8') as f:
            json.dump(jobs, f)

    def test_switch_off_starts_a_manager_round(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=False)
        self._write_jobs([{'chat_id': '1', 'text': 'ok', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.manager_round.assert_called_once_with(self.folder, '1', False)
        self.assertEqual(self.client.calls, ['manager round'])
        self.assertEqual(self.sent, [])

    def test_switch_on_hands_the_job_text_over_with_zero_model_calls(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=True)
        self._write_jobs([{'chat_id': '1', 'text': 'ok', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.assertEqual(self.sent, [('1', 'ok')])
        self.assertEqual(self.client.calls, [])
        self.manager_round.assert_not_called()

    def test_handed_off_payload_carries_only_job_text_and_chat_id(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=True)
        self._write_jobs([{'chat_id': '1', 'text': 'ok', 'patch': 'secret', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.assertEqual(self.sent, [('1', 'ok')])
        self.assertNotIn('secret', self.sent[0][1])
        self.assertEqual(set(chat_rounds._handoff_payload({'chat_id': '1', 'text': 'ok', 'patch': 'secret'}, '1')), {'chat_id', 'text'})

    def test_unreadable_job_list_starts_the_manager_round(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=True)
        chat_rounds.check_safely(self.folder, '1')  # no jobs.json in the folder
        self.manager_round.assert_called_once_with(self.folder, '1', False)
        self.assertEqual(self.sent, [])

    def test_saved_rounds_rises_by_one_per_handoff_and_rounds_status_returns_it(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=True)
        self.assertEqual(chat_rounds.rounds_status_data(), 0)
        self._write_jobs([{'chat_id': '1', 'text': 'one', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.assertEqual(chat_rounds.rounds_status_data(), 1)
        self._write_jobs([{'chat_id': '1', 'text': 'two', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.assertEqual(chat_rounds.rounds_status_data(), 2)
        self.assertEqual(self.sent, [('1', 'one'), ('1', 'two')])
        self.manager_round.assert_not_called()

    def test_a_handoff_that_raises_takes_the_manager_round_and_counts_nothing(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=True)
        self._patch(chat_rounds.chat_sessions, 'add_system_row', side_effect=RuntimeError('busy'))
        self._write_jobs([{'chat_id': '1', 'text': 'ok', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.manager_round.assert_called_once_with(self.folder, '1', False)
        self.assertEqual(chat_rounds.rounds_status_data(), 0)

    def test_a_chat_that_returns_no_session_takes_the_manager_round_and_counts_nothing(self):
        self._patch(chat_handoff, 'handoff_enabled', return_value=True)
        self._patch(chat_rounds.chat_sessions, 'add_system_row', return_value=None)
        self._write_jobs([{'chat_id': '1', 'text': 'ok', 'waits_for': []}])
        chat_rounds.check_safely(self.folder, '1')
        self.manager_round.assert_called_once_with(self.folder, '1', False)
        self.assertEqual(chat_rounds.rounds_status_data(), 0)

    def test_a_scan_without_a_chat_skips_entries_that_are_not_jobs_or_have_no_chat_id(self):
        jobs = ['not a job', {'text': 'no chat', 'waits_for': []}, {'chat_id': '1', 'text': 'ok', 'waits_for': []}]
        self.assertTrue(chat_rounds._hand_off_job(self.folder, None, jobs))
        self.assertEqual(self.sent, [('1', 'ok')])


if __name__ == '__main__':
    unittest.main()
