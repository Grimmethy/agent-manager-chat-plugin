'''Step-limit replies keep the text Claude wrote in that reply (claude_client.py helpers).'''
import json
import os
import tempfile
import unittest
from pathlib import Path

import claude_client

SID = '11111111-2222-3333-4444-555555555555'


def _line(row):
    return json.dumps(row) + '\n'


def _text_row(text):
    return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}}


def _tool_row():
    return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 't1', 'name': 'Read', 'input': {}}]}}


class StepLimitTextTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get('CLAUDE_CONFIG_DIR')
        os.environ['CLAUDE_CONFIG_DIR'] = self._tmp.name
        self.project = Path(self._tmp.name) / 'projects' / 'proj-a'
        self.project.mkdir(parents=True)
        self.session_file = self.project / (SID + '.jsonl')
        self.session_file.write_text(_line(_text_row('earlier reply text')) + _line({'type': 'user', 'message': {'role': 'user', 'content': 'hi'}}), encoding='utf-8')

    def tearDown(self):
        if self._old is None:
            os.environ.pop('CLAUDE_CONFIG_DIR', None)
        else:
            os.environ['CLAUDE_CONFIG_DIR'] = self._old
        self._tmp.cleanup()

    def _append(self, text):
        with open(self.session_file, 'a', encoding='utf-8') as f:
            f.write(text)

    def test_step_limit_text_is_only_what_this_reply_wrote(self):
        before = claude_client.session_file_size(SID)
        self._append(_line(_tool_row()) + _line(_text_row('found the first part')) + _line(_text_row('and the second part')))
        text = claude_client.assistant_text_since(SID, before)
        self.assertEqual(text, 'found the first part\n\nand the second part')
        self.assertNotIn('earlier reply text', text)
        self.assertTrue(claude_client.is_step_limit('claude failed: Reached maximum number of turns (20)'))

    def test_earlier_reply_text_is_excluded_when_nothing_new_was_written(self):
        before = claude_client.session_file_size(SID)
        self.assertEqual(claude_client.assistant_text_since(SID, before), '')

    def test_draft_turn_limit_is_a_step_limit(self):
        self.assertTrue(claude_client.is_step_limit('Draft turn limit exceeded'))

    def test_other_failures_are_not_step_limits(self):
        for message in ['claude -p (via claude-client.js) went silent for 300s and was stopped', 'account token file is not readable', '', None]:
            self.assertFalse(claude_client.is_step_limit(message), message)

    def test_missing_session_file_gives_no_text(self):
        self.assertIsNone(claude_client.session_file_size('no-such-session'))
        self.assertEqual(claude_client.assistant_text_since('no-such-session', None), '')
        self.assertEqual(claude_client.assistant_text_since(None, 0), '')

    def test_unreadable_session_file_gives_no_text(self):
        other = '66666666-7777-8888-9999-000000000000'
        (self.project / (other + '.jsonl')).mkdir()
        self.assertEqual(claude_client.assistant_text_since(other, None), '')

    def test_reply_with_no_text_gives_no_text(self):
        before = claude_client.session_file_size(SID)
        self._append(_line(_tool_row()))
        self.assertEqual(claude_client.assistant_text_since(SID, before), '')

    def test_same_session_file_is_still_found_after_a_step_limit(self):
        self._append(_line(_text_row('partial')))
        self.assertEqual(claude_client.claude_session_file(SID)(), str(self.session_file))


if __name__ == '__main__':
    unittest.main()
