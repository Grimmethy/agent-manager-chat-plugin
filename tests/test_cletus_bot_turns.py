import logging
import os
import shutil
import tempfile
import unittest

import test_000_sandbox_home  # noqa: F401  (must run before any Cletus import)
import cletus_bot_turns
from cletus_bot_turns import BotTurns, load_table

BOT = '999'
OTHER_BOT = '888'
CHANNEL = 'c1'
OTHER_CHANNEL = 'c2'
THREAD = 't1'
TABLE = {CHANNEL: [BOT]}


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


class BotTurnRuleTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.turns = BotTurns(TABLE, self.clock)

    def advance(self, seconds=31):
        self.clock.now += seconds

    def test_sixth_answer_then_one_close_then_silence(self):
        results = []
        for _ in range(9):
            results.append(self.turns.decide(CHANNEL))
            self.advance()
        self.assertEqual(results, ['answer'] * 6 + ['close', 'silent', 'silent'])

    def test_human_message_resets_the_count(self):
        for _ in range(7):
            self.turns.decide(CHANNEL)
            self.advance()
        self.assertEqual(self.turns.decide(CHANNEL), 'silent')
        self.turns.note_human(CHANNEL)
        self.assertEqual(self.turns.decide(CHANNEL), 'answer')

    def test_note_human_makes_next_decide_answer_again(self):
        for _ in range(6):
            self.turns.decide(CHANNEL)
            self.advance()
        self.assertEqual(self.turns.decide(CHANNEL), 'close')
        self.advance()
        self.turns.note_human(CHANNEL)
        self.assertEqual(self.turns.decide(CHANNEL), 'answer')

    def test_call_inside_gap_is_silent_then_answer_after_gap(self):
        self.assertEqual(self.turns.decide(CHANNEL), 'answer')
        self.clock.now += 10
        self.assertEqual(self.turns.decide(CHANNEL), 'silent')
        self.clock.now += 20  # 30 seconds after the last answer
        self.assertEqual(self.turns.decide(CHANNEL), 'answer')

    def test_two_channels_are_counted_apart(self):
        table = {CHANNEL: [BOT], OTHER_CHANNEL: [BOT]}
        turns = BotTurns(table, self.clock)
        for _ in range(6):
            self.assertEqual(turns.decide(CHANNEL), 'answer')
            self.advance()
        self.assertEqual(turns.decide(CHANNEL), 'close')
        self.advance()
        self.assertEqual(turns.decide(OTHER_CHANNEL), 'answer')

    def test_listed_bot_in_listed_channel_is_listed(self):
        self.assertTrue(self.turns.listed(CHANNEL, None, BOT))

    def test_listed_bot_in_thread_of_listed_channel_is_listed(self):
        self.assertTrue(self.turns.listed(THREAD, CHANNEL, BOT))

    def test_unlisted_bot_is_not_listed(self):
        self.assertFalse(self.turns.listed(CHANNEL, None, OTHER_BOT))

    def test_bot_in_unlisted_channel_is_not_listed(self):
        self.assertFalse(self.turns.listed(OTHER_CHANNEL, None, BOT))

    def test_bot_in_thread_of_unlisted_channel_is_not_listed(self):
        self.assertFalse(self.turns.listed(THREAD, OTHER_CHANNEL, BOT))


class LoadTableTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.home, name)
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(text)
        return path

    def test_missing_file_is_empty_with_no_error_record(self):
        path = os.path.join(self.home, 'absent.json')
        logger = logging.getLogger('cletus_reply')
        records = []

        class Collect(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = Collect(level=logging.DEBUG)
        logger.addHandler(handler)
        try:
            result = load_table(path)
        finally:
            logger.removeHandler(handler)
        self.assertEqual(result, {})
        self.assertEqual([r for r in records if r.levelno >= logging.ERROR], [])

    def test_malformed_json_is_empty_with_one_error(self):
        path = self.write('bad.json', '{not json')
        with self.assertLogs('cletus_reply', level='ERROR') as cm:
            result = load_table(path)
        self.assertEqual(result, {})
        self.assertEqual(len(cm.records), 1)
        self.assertEqual(cm.records[0].levelno, logging.ERROR)

    def test_wrong_shape_is_empty_with_one_error(self):
        path = self.write('shape.json', '{"c1": "999"}')
        with self.assertLogs('cletus_reply', level='ERROR') as cm:
            result = load_table(path)
        self.assertEqual(result, {})
        self.assertEqual(len(cm.records), 1)
        self.assertEqual(cm.records[0].levelno, logging.ERROR)

    def test_valid_file_is_loaded(self):
        path = self.write('ok.json', '{"c1": ["999"]}')
        self.assertEqual(load_table(path), {'c1': ['999']})


if __name__ == '__main__':
    unittest.main()
