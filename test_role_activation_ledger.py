"""Tests for role_activation_ledger and the chat-turn wiring. No network, no live model."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import chat_sessions
import config
import role_activation_ledger as ledger


def _row(role='Editor', model_id='m1'):
    return {'role': role, 'task_class': 'chat', 'model_id': model_id, 'pages_loaded': ['editing.md'], 'duration': 12}


def _read_lines(path):
    return [ln for ln in Path(path).read_text(encoding='utf-8').splitlines() if ln.strip()]


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / 'role-activations' / 'ledger.jsonl'
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        os.environ.pop('AGENT_MANAGER_CHAT_ROLE_LEDGER', None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_append_activation_writes_one_row(self):
        rid = ledger.append_activation(self.path, _row())
        lines = _read_lines(self.path)
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        for key in ('id', 'role', 'task_class', 'model_id', 'pages_loaded', 'duration', 'timestamp', 'first_try'):
            self.assertIn(key, rec)
        self.assertEqual(rec['id'], rid)
        self.assertEqual(rec['role'], 'Editor')
        self.assertEqual(rec['task_class'], 'chat')
        self.assertEqual(rec['model_id'], 'm1')
        self.assertEqual(rec['pages_loaded'], ['editing.md'])
        self.assertEqual(rec['duration'], 12)
        self.assertIsNone(rec['first_try'])

    def test_record_activation_returns_answer_and_counts_miss_on_write_failure(self):
        with mock.patch.object(ledger, 'append_activation', side_effect=OSError('disk full')):
            out = ledger.record_activation(self.path, _row(), 'the answer')
        self.assertEqual(out, 'the answer')
        counts = json.loads((self.dir / 'role-activations' / 'ledger.counts.json').read_text(encoding='utf-8'))
        self.assertEqual(counts['missed_count'], 1)

    def test_mark_judged_sets_first_try_and_keeps_row_count(self):
        rid = ledger.append_activation(self.path, _row())
        ledger.append_activation(self.path, _row(role='Writer'))
        self.assertTrue(ledger.mark_judged(self.path, rid, True))
        lines = _read_lines(self.path)
        self.assertEqual(len(lines), 2)
        self.assertIs(json.loads(lines[0])['first_try'], True)

    def test_mark_judged_unknown_id_adds_no_row_and_counts_sweep(self):
        ledger.append_activation(self.path, _row())
        self.assertFalse(ledger.mark_judged(self.path, 'nope', False))
        self.assertEqual(len(_read_lines(self.path)), 1)
        counts = json.loads((self.dir / 'role-activations' / 'ledger.counts.json').read_text(encoding='utf-8'))
        self.assertEqual(counts['next_sweep_count'], 1)

    def test_summarize_by_role_counts_and_skips_malformed(self):
        ledger.append_activation(self.path, dict(_row(), timestamp='2026-01-02T00:00:00+00:00'))
        ledger.append_activation(self.path, dict(_row(), timestamp='2026-01-01T00:00:00+00:00'))
        ledger.append_activation(self.path, dict(_row(role='Writer'), timestamp='2026-01-03T00:00:00+00:00'))
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write('not json\n')
        out = ledger.summarize_by_role(self.path)
        self.assertEqual(out['roles']['Editor']['count'], 2)
        self.assertEqual(out['roles']['Editor']['first_activation_timestamp'], '2026-01-01T00:00:00+00:00')
        self.assertEqual(out['roles']['Writer']['count'], 1)
        self.assertEqual(out['skipped'], 1)


class ChatTurnTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = Path(self._tmp.name)
        self.ledger_file = self.storage / 'role-activations' / 'ledger.jsonl'
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        os.environ.pop('AGENT_MANAGER_CHAT_ROLE_LEDGER', None)
        self._cfg = mock.patch.object(config, 'ROLE_ACTIVATION_LEDGER', None)
        self._cfg.start()

    def tearDown(self):
        self._cfg.stop()
        self._env.stop()
        self._tmp.cleanup()

    def _session(self, profession='Editor'):
        return {'id': 's1', 'provider': chat_sessions.PROVIDER_LOCAL, 'model': 'm1', 'profession': profession,
                'persona': 'You edit.', 'transcript': [], 'status': 'active', 'startedAt': '2026-01-01T00:00:00+00:00'}

    def _run(self, session, reply_pieces):
        def fake_local(*args, **kwargs):
            for piece in reply_pieces:
                yield piece
        with mock.patch.object(chat_sessions, '_stream_local', fake_local), \
                mock.patch.object(chat_sessions, '_profession_context', return_value='### Editing [editing.md]\nbody'):
            return list(chat_sessions._stream_message_turn(self.storage, session, 'hi'))

    def test_successful_chat_turn_adds_one_row(self):
        self._run(self._session(), ['hello there'])
        lines = _read_lines(self.ledger_file)
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertEqual(rec['role'], 'Editor')
        self.assertEqual(rec['task_class'], 'chat')
        self.assertEqual(rec['model_id'], 'm1')
        self.assertEqual(rec['pages_loaded'], ['editing.md'])
        self.assertIsNone(rec['first_try'])

    def test_error_turn_adds_no_row(self):
        self._run(self._session(), [])
        self.assertFalse(self.ledger_file.exists())

    def test_chat_without_profession_adds_no_row(self):
        self._run(self._session(profession=None), ['hello there'])
        self.assertFalse(self.ledger_file.exists())


if __name__ == '__main__':
    unittest.main()
