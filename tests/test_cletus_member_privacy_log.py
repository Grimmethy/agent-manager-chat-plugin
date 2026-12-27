'''Regression test: a member's text refused by the privacy check must not reach the log.
Run from the repo root: python -m unittest tests.test_cletus_member_privacy_log
Nothing here reaches Discord, a model or the disk.'''
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cletus_member  # noqa: E402

SECRET = 'distinctive-member-text-7f3a'


class PrivacyRejectLogTests(unittest.TestCase):
    def test_blocked_member_text_is_not_logged(self):
        generate = mock.Mock()
        file_task = mock.Mock()
        privacy_ok = mock.Mock(return_value=False)
        with self.assertLogs('cletus_reply', level='ERROR') as logs:
            result = cletus_member.answer_member(SECRET, generate, privacy_ok, file_task)
        self.assertIsNone(result)
        generate.assert_not_called()
        file_task.assert_not_called()
        self.assertEqual(len(logs.records), 1)
        record = logs.records[0]
        self.assertEqual(record.levelname, 'ERROR')
        self.assertNotIn(SECRET, record.getMessage())
        self.assertNotIn(SECRET, str(record.args))


if __name__ == '__main__':
    unittest.main()
