'''Tests for cletus_grill_store: one grill record per Discord channel or thread, in a temporary state folder only.'''
import test_000_sandbox_home  # noqa: F401 -- must be the first local import; it moves HOME and guards the live service

import importlib
import os
import tempfile
import unittest
from unittest import mock

import cletus_grill_store as store

KEY = '123456789'
QUESTIONS = [{'id': 'q1', 'text': 'Who is it for?', 'recommended_answer': 'The members'}]


class GrillStoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = folder.name
        self.path = os.path.join(self.state, 'grills', KEY + '.json')

    def start(self, idea='a grill on the rota'):
        return store.start_grill(self.state, KEY, idea, '42')

    def read_bytes(self):
        with open(self.path, 'rb') as f:
            return f.read()

    def test_start_creates_an_open_record(self):
        rec = self.start()
        self.assertEqual(rec['state'], 'open')
        self.assertEqual(rec['idea'], 'a grill on the rota')
        self.assertEqual(rec['started_by'], '42')
        self.assertEqual(rec['rounds'], [])
        self.assertTrue(os.path.isfile(self.path))

    def test_start_refuses_a_second_grill_while_one_is_open(self):
        self.start()
        before = self.read_bytes()
        with self.assertRaises(store.GrillStoreError) as ctx:
            store.start_grill(self.state, KEY, 'another idea', '43')
        self.assertIn('a grill on the rota', str(ctx.exception))
        self.assertIn('42', str(ctx.exception))
        self.assertEqual(self.read_bytes(), before)

    def test_start_works_again_after_the_grill_ended(self):
        self.start()
        store.stop_grill(self.state, KEY, 'owner moved on')
        rec = store.start_grill(self.state, KEY, 'a new idea', '43')
        self.assertEqual(rec['idea'], 'a new idea')
        self.assertEqual(rec['state'], 'open')

    def test_start_refuses_a_key_that_is_not_digits(self):
        with self.assertRaises(store.GrillStoreError):
            store.start_grill(self.state, 'general', 'idea', '42')

    def test_add_round_sets_waiting_for_yes(self):
        self.start()
        rec = store.add_round(self.state, KEY, QUESTIONS)
        self.assertEqual(rec['state'], 'waiting_for_yes')
        self.assertEqual(len(rec['rounds']), 1)
        self.assertEqual(rec['rounds'][0][0]['recommended_answer'], 'The members')

    def test_add_round_refuses_a_question_without_a_recommended_answer(self):
        self.start()
        with self.assertRaises(store.GrillStoreError):
            store.add_round(self.state, KEY, [{'id': 'q1', 'text': 'Who?'}])

    def test_add_round_refuses_once_the_grill_is_handed_over(self):
        self.start()
        store.set_state(self.state, KEY, 'handed_over')
        with self.assertRaises(store.GrillStoreError):
            store.add_round(self.state, KEY, QUESTIONS)

    def test_record_answer_keeps_the_message_id_and_the_state(self):
        self.start()
        store.add_round(self.state, KEY, QUESTIONS)
        rec = store.record_answer(self.state, KEY, 'q1', 'The members only', 555)
        self.assertEqual(rec['answers'], [{'question_id': 'q1', 'text': 'The members only', 'message_id': '555'}])
        self.assertEqual(rec['state'], 'waiting_for_yes')

    def test_record_answer_refuses_a_missing_message_id(self):
        self.start()
        store.add_round(self.state, KEY, QUESTIONS)
        for bad in (None, '', '   '):
            with self.assertRaises(store.GrillStoreError):
                store.record_answer(self.state, KEY, 'q1', 'The members', bad)

    def test_record_answer_refuses_an_unknown_question(self):
        self.start()
        store.add_round(self.state, KEY, QUESTIONS)
        with self.assertRaises(store.GrillStoreError):
            store.record_answer(self.state, KEY, 'q9', 'The members', 555)

    def test_set_state_moves_the_grill_and_read_open_stops_returning_it(self):
        self.start()
        store.set_state(self.state, KEY, 'handed_over')
        self.assertIsNone(store.read_open_grill(self.state, KEY))
        self.assertEqual(store.set_state.__name__, 'set_state')
        with self.assertRaises(store.GrillStoreError):
            store.set_state(self.state, KEY, 'open')

    def test_set_state_refuses_stopped_so_the_reason_is_kept(self):
        self.start()
        with self.assertRaises(store.GrillStoreError):
            store.set_state(self.state, KEY, 'stopped')

    def test_stop_grill_keeps_the_file_with_the_reason(self):
        self.start()
        rec = store.stop_grill(self.state, KEY, 'owner moved on')
        self.assertEqual(rec['state'], 'stopped')
        self.assertEqual(rec['stop_reason'], 'owner moved on')
        self.assertTrue(os.path.isfile(self.path))
        self.assertIsNone(store.read_open_grill(self.state, KEY))

    def test_stop_grill_refuses_a_grill_that_already_ended(self):
        self.start()
        store.stop_grill(self.state, KEY, 'owner moved on')
        with self.assertRaises(store.GrillStoreError):
            store.stop_grill(self.state, KEY, 'again')

    def test_read_open_grill_returns_the_open_record_or_none(self):
        self.assertIsNone(store.read_open_grill(self.state, KEY))
        self.start()
        self.assertEqual(store.read_open_grill(self.state, KEY)['idea'], 'a grill on the rota')

    def test_damaged_file_is_reported_and_kept(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        for garbage in (b'{not json', b'{"version": 1}'):
            with open(self.path, 'wb') as f:
                f.write(garbage)
            with self.assertRaises(store.GrillStoreError) as ctx:
                store.read_open_grill(self.state, KEY)
            self.assertIn(self.path, str(ctx.exception))
            with self.assertRaises(store.GrillStoreError):
                store.start_grill(self.state, KEY, 'idea', '42')
            with self.assertRaises(store.GrillStoreError):
                store.add_round(self.state, KEY, QUESTIONS)
            self.assertEqual(self.read_bytes(), garbage)

    def test_restart_in_the_middle_of_a_grill_reads_the_same_record(self):
        self.start()
        store.add_round(self.state, KEY, QUESTIONS)
        store.record_answer(self.state, KEY, 'q1', 'The members only', 555)
        importlib.reload(store)  # a fresh process would start with no state; the module must not keep any
        rec = store.read_open_grill(self.state, KEY)
        self.assertEqual(rec['state'], 'waiting_for_yes')
        self.assertEqual(rec['rounds'][0][0]['id'], 'q1')
        self.assertEqual(rec['answers'][0]['message_id'], '555')
        store.record_answer(self.state, KEY, 'q1', 'A second note', 556)
        self.assertEqual(len(store.read_open_grill(self.state, KEY)['answers']), 2)

    def test_a_crash_during_write_keeps_the_old_record_and_no_temp_file(self):
        self.start()
        before = self.read_bytes()
        with mock.patch('cletus_grill_store.os.replace', side_effect=OSError('disk gone')):
            with self.assertRaises(OSError):
                store.add_round(self.state, KEY, QUESTIONS)
        self.assertEqual(self.read_bytes(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), [KEY + '.json'])


if __name__ == '__main__':
    unittest.main()
