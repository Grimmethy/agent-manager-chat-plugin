import json
import logging
import os
import tempfile
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401
import cletus_discord_config as cdc
import cletus_outcome_ledger as ledger

LOG_NAME = 'cletus_outcome_ledger'
SENTINEL = 'SENTINEL-MEMBER-TEXT-7f3a'


class OutcomeLedgerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.token_file = os.path.join(self.root, 'token.env')
        with open(self.token_file, 'w', encoding='utf-8') as f:
            f.write('DISCORD_BOT_TOKEN=abc123\n')
        self.ledger_path = os.path.join(self.root, 'ledger.jsonl')
        self.config = self._write_config('config.toml', f'outcome_ledger_path = "{self.ledger_path}"\n')
        env = mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': self.config})
        env.start()
        self.addCleanup(env.stop)

    def _write_config(self, name, extra_lines=''):
        path = os.path.join(self.root, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(
                '[discord]\n'
                'channel_id = "111"\n'
                'owner_user_id = "222"\n'
                f'token_file = "{self.token_file}"\n'
                + extra_lines
            )
        return path

    def _lines(self):
        with open(self.ledger_path, encoding='utf-8') as f:
            return f.read().splitlines()

    def test_two_calls_append_two_lines_and_earlier_line_is_unchanged(self):
        ledger.record_outcome('m1', 'did', 'frozen')
        first = self._lines()
        ledger.record_outcome('m2', 'answered', 'reworded')
        lines = self._lines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], first[0])
        self.assertEqual(json.loads(lines[1])['message_id'], 'm2')

    def test_every_record_has_exactly_four_keys_and_no_message_text(self):
        message_text = SENTINEL  # the member's text stays in the caller; record_outcome never receives it
        ledger.record_outcome('m1', 'filed', 'filing_failed')
        ledger.record_outcome('m2', 'declined', 'privacy_blocked')
        with open(self.ledger_path, encoding='utf-8') as f:
            content = f.read()
        self.assertNotIn(message_text, content)
        for line in self._lines():
            record = json.loads(line)
            self.assertEqual(set(record), {'message_id', 'timestamp', 'outcome', 'reason'})

    def test_path_comes_from_config_key(self):
        state = os.path.join(self.root, 'state')
        os.makedirs(state)
        default_cfg = self._write_config('default.toml', f'state_dir = "{state}"\n')
        self.assertEqual(cdc.load(default_cfg)['outcome_ledger_path'], os.path.join(state, 'outcome-ledger.jsonl'))
        with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': default_cfg}):
            ledger.record_outcome('m1', 'did', 'frozen')
        self.assertTrue(os.path.isfile(os.path.join(state, 'outcome-ledger.jsonl')))
        self.assertFalse(os.path.exists(self.ledger_path))

    def test_write_failure_logs_error_sets_status_and_does_not_raise(self):
        bad = self._write_config('bad.toml', f'outcome_ledger_path = "{self.root}"\n')
        with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': bad}):
            with mock.patch.object(cdc, 'set_status') as set_status:
                with self.assertLogs(LOG_NAME, level=logging.ERROR) as logs:
                    ledger.record_outcome('m1', 'did', 'frozen')
        self.assertTrue(any('m1' in line for line in logs.output))
        set_status.assert_called_once()
        self.assertEqual(set_status.call_args[0][0], 'error')

    def test_missing_ledger_folder_is_created_and_no_error_status(self):
        nested_dir = os.path.join(self.root, 'not_yet_there')
        nested_path = os.path.join(nested_dir, 'ledger.jsonl')
        cfg = self._write_config('nested.toml', f'outcome_ledger_path = "{nested_path}"\n')
        self.assertFalse(os.path.exists(nested_dir))
        with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': cfg}):
            with mock.patch.object(cdc, 'set_status') as set_status:
                ledger.record_outcome('m1', 'did', 'frozen')
        self.assertTrue(os.path.isdir(nested_dir))
        with open(nested_path, encoding='utf-8') as f:
            lines = f.read().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])['message_id'], 'm1')
        for call in set_status.call_args_list:
            self.assertNotEqual(call[0][0], 'error')

    def test_uncreatable_ledger_folder_sets_error_and_does_not_raise(self):
        blocker = os.path.join(self.root, 'blocker_file')
        with open(blocker, 'w', encoding='utf-8') as f:
            f.write('not a folder\n')
        bad_path = os.path.join(blocker, 'sub', 'ledger.jsonl')
        cfg = self._write_config('uncreatable.toml', f'outcome_ledger_path = "{bad_path}"\n')
        with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': cfg}):
            with mock.patch.object(cdc, 'set_status') as set_status:
                with self.assertLogs(LOG_NAME, level=logging.ERROR):
                    ledger.record_outcome('m1', 'did', 'frozen')
        set_status.assert_called_once()
        self.assertEqual(set_status.call_args[0][0], 'error')

    def test_record_values_are_in_their_own_fields(self):
        ledger.record_outcome('m-42', 'answered', 'reworded')
        record = json.loads(self._lines()[0])
        self.assertEqual(record['message_id'], 'm-42')
        self.assertEqual(record['outcome'], 'answered')
        self.assertEqual(record['reason'], 'reworded')
        self.assertTrue(record['timestamp'].endswith('+00:00'))

    def test_failed_outcome_is_recorded_as_passed_in(self):
        ledger.record_outcome('m9', 'failed', 'filing_failed')
        record = json.loads(self._lines()[0])
        self.assertEqual(record['outcome'], 'failed')
        self.assertEqual(record['reason'], 'filing_failed')

    def test_second_outcome_for_same_message_is_appended(self):
        ledger.record_outcome('m9', 'failed', 'filing_failed')
        ledger.record_outcome('m9', 'did', 'retried')
        lines = self._lines()
        self.assertEqual(len(lines), 2)
        first, second = json.loads(lines[0]), json.loads(lines[1])
        self.assertEqual((first['outcome'], first['reason']), ('failed', 'filing_failed'))
        self.assertEqual((second['outcome'], second['reason']), ('did', 'retried'))


if __name__ == '__main__':
    unittest.main()
