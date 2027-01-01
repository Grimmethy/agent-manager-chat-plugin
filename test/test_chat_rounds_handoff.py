import json
import os
import sys
import tempfile
import unittest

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


if __name__ == '__main__':
    unittest.main()
