'''outgoing_filter choke point: abs-path category, private_topic_hit, guard_and_send. Standard library only; run directly or by unittest.'''
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import outgoing_filter as of  # noqa: E402

CLIENT = 'Zzyzx Fixture Co'
TOPIC = 'blue heron project'
PRIVATE_LINE = 'That is not something I can talk about.'
SECRET = 'AKIA' + 'ABCDEFGHIJKLMNOP'
KEYS_PATH = '/srv/x/' + 'keys.pem'
URL = 'https:' + '//example.org/docs/add'


class ChokePointTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.write_list({'names': [CLIENT], 'client_keywords': [], 'private_topic_keywords': [TOPIC], 'private_line': PRIVATE_LINE})
        for name, value in (('LOG_PATH', str(self.dir / 'log.jsonl')), ('FINGERPRINT_INDEX', str(self.dir / 'none.sqlite')),
                            ('ATTRIBUTION_INDEX', str(self.dir / 'none.json'))):
            patcher = mock.patch.object(of, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(of, '_indexed_spans', lambda text: [])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(of._cache.clear)
        self.sent, self.notes = [], []

    def write_list(self, data):
        path = self.dir / 'denylist.json'
        path.write_text(json.dumps(data))
        of._cache.clear()
        patcher = mock.patch.object(of, 'DENYLIST_PATH', str(path))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_guard(self, text, send=None):
        return of.guard_and_send(send or self.sent.append, text, self.notes.append)

    def test_a_path_is_blocked_and_a_url_is_not(self):
        self.assertIn('abs_path', of.check('the key is at ' + KEYS_PATH).categories)
        self.assertFalse(of.check('see ' + URL + ' for more').blocked)
        self.assertFalse(of.check('open src/a/b and and/or').blocked)

    def test_planted_secret_client_name_and_path_are_not_sent(self):
        out = self.run_guard('token %s for %s stored in %s' % (SECRET, CLIENT, KEYS_PATH))
        self.assertEqual(len(self.sent), 1)
        for leaked in (SECRET, CLIENT, KEYS_PATH):
            self.assertNotIn(leaked, self.sent[0])
        self.assertIn('Removed:', self.sent[0])
        self.assertEqual(out, self.sent[0])
        self.assertEqual(self.notes, [])

    def test_clean_text_is_sent_unchanged(self):
        self.run_guard('Hello there, see ' + URL)
        self.assertEqual(self.sent, ['Hello there, see ' + URL])

    def test_a_listed_keyword_sends_only_the_private_line(self):
        original = 'Tell me about the Blue Heron Project plans and the roof'
        self.assertTrue(of.private_topic_hit(original))
        self.run_guard(original)
        self.assertEqual(self.sent, [PRIVATE_LINE])
        self.assertEqual(self.notes, [])

    def test_unlisted_text_is_not_a_hit(self):
        self.assertFalse(of.private_topic_hit('a blue bird and a heron'))
        self.write_list({'names': [], 'client_keywords': [], 'private_topic_keywords': [], 'private_line': ''})
        self.assertFalse(of.private_topic_hit(TOPIC))

    def test_missing_private_topic_keywords_fails_closed(self):
        self.write_list({'names': [], 'client_keywords': []})
        with self.assertRaises(RuntimeError):
            of.private_topic_hit('anything')
        self.assertIsNone(self.run_guard('anything at all'))
        self.assertEqual(self.sent, [])
        self.assertEqual(len(self.notes), 1)

    def test_non_list_private_topic_keywords_fails_closed(self):
        self.write_list({'names': [], 'client_keywords': [], 'private_topic_keywords': TOPIC, 'private_line': PRIVATE_LINE})
        with self.assertRaises(RuntimeError):
            of.private_topic_hit(TOPIC)
        self.run_guard(TOPIC)
        self.assertEqual(self.sent, [])
        self.assertEqual(len(self.notes), 1)

    def test_a_hit_with_no_private_line_sends_nothing(self):
        self.write_list({'names': [], 'client_keywords': [], 'private_topic_keywords': [TOPIC]})
        self.run_guard(TOPIC)
        self.assertEqual(self.sent, [])
        self.assertEqual(len(self.notes), 1)

    def test_check_raising_sends_nothing_and_notifies_once(self):
        with mock.patch.object(of, '_indexed_spans', side_effect=RuntimeError('fingerprint index unavailable: x')):
            self.assertIsNone(self.run_guard('hello'))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.notes, ['fingerprint index unavailable: x'])

    def test_a_send_exception_produces_the_fixed_notice(self):
        calls = []

        def send(text):
            calls.append(text)
            if len(calls) == 1:
                raise ConnectionError('down')
        out = self.run_guard('hello', send)
        self.assertEqual(calls, ['hello', of.SEND_FAILED_NOTICE])
        self.assertEqual(out, of.SEND_FAILED_NOTICE)
        self.assertEqual(self.notes, [])

    def test_a_notice_that_also_fails_notifies_the_owner(self):
        def send(text):
            raise ConnectionError('down')
        self.assertIsNone(self.run_guard('hello', send))
        self.assertEqual(len(self.notes), 1)

    def test_the_template_has_both_new_keys_empty(self):
        data = json.loads((Path(of.HERE) / 'outgoing_denylist.example.json').read_text())
        self.assertEqual(data['private_topic_keywords'], [])
        self.assertEqual(data['private_line'], '')


if __name__ == '__main__':
    unittest.main()
