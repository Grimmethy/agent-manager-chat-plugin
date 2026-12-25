'''outgoing_filter: blocks private code, secrets and emails, rewrites blocked replies, and logs each block by hash.'''
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import outgoing_filter as of  # noqa: E402

PRIVATE = (
    'def merge_ledgers(a, b):\n'
    '    out = dict(a)\n'
    '    for k, v in b.items():\n'
    '        out[k] = out.get(k, 0) + v\n'
    '    return out\n'
)
PUBLIC = (
    'Example from the MIT-licensed docs: the helper add(a, b) returns a plus b for every numeric input '
    'and is shown here unchanged for readers.\n'
)
URL = 'https://example.org/docs/add'
PATH = 'src/add.py'
COMMIT = 'a' * 40
LICENCE = 'MIT'


class OutgoingFilterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.log = d / 'outgoing_filter.log.jsonl'
        fp = d / 'fingerprints.json'
        fp.write_text(json.dumps({'window': 8, 'hashes': [h for h, _, _ in of.window_hashes(PRIVATE, 8)]}))
        denylist = d / 'denylist.json'
        denylist.write_text(json.dumps({'names': [], 'client_keywords': []}))
        attribution = d / 'attribution.json'
        attribution.write_text(json.dumps({'url': URL, 'path': PATH, 'commit': COMMIT, 'licence': LICENCE}))
        of._cache.clear()
        self.addCleanup(of._cache.clear)
        for name, value in (('LOG_PATH', str(self.log)), ('FINGERPRINT_INDEX', str(fp)),
                            ('DENYLIST_PATH', str(denylist)), ('ATTRIBUTION_INDEX', str(attribution))):
            patcher = mock.patch.object(of, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_private_snippet_is_blocked_and_rewrite_carries_reason(self):
        verdict = of.check(PRIVATE)
        self.assertTrue(verdict.blocked)
        self.assertIn('private_code', verdict.categories)
        out = of.rewrite(PRIVATE, verdict)
        self.assertIn('Removed: private_code.', out)
        self.assertNotIn('merge_ledgers', out)
        self.assertNotIn('out.get(k, 0)', out)

    def test_public_snippet_passes_with_attribution(self):
        verdict = of.check(PUBLIC)
        self.assertFalse(verdict.blocked)
        attribution = of.attribution_line()
        for part in (URL, PATH, COMMIT, LICENCE):
            self.assertIn(part, attribution)

    def test_token_string_is_blocked_and_not_logged_raw(self):
        token = 'AKIA' + 'A' * 16
        text = 'deploy config ' + token
        verdict = of.check(text)
        self.assertTrue(verdict.blocked)
        self.assertIn('secret', verdict.categories)
        self.assertNotIn(token, of.rewrite(text, verdict))
        self.assertNotIn(token, self.log.read_text())

    def test_double_block_returns_fallback(self):
        blocked = of.Verdict(blocked=True, spans=[of.Span(0, 4, 'secret')], categories=['secret'])
        with mock.patch.object(of, 'check', return_value=blocked):
            self.assertEqual(of.rewrite('secret text', blocked), 'I cannot share that.')

    def test_each_block_logs_hash_not_raw_span(self):
        verdict = of.check(PRIVATE)
        raw = PRIVATE[verdict.spans[0].start:verdict.spans[0].end]
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        self.assertEqual(entry['category'], 'private_code')
        self.assertIn('span_sha256', entry)
        self.assertNotIn(raw, self.log.read_text())

    def test_block_row_goes_to_state_folder_and_repo_folder_is_unchanged(self):
        before = sorted(p.name for p in Path(of.HERE).iterdir())
        with tempfile.TemporaryDirectory() as state:
            log = Path(state) / 'outgoing_filter.log.jsonl'
            with mock.patch.object(of, 'LOG_PATH', str(log)):
                verdict = of.check(PRIVATE)
            self.assertTrue(verdict.blocked)
            rows = log.read_text().splitlines()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0])['category'], 'private_code')
        self.assertEqual(sorted(p.name for p in Path(of.HERE).iterdir()), before)

    def test_unwritable_log_folder_returns_same_verdict(self):
        writable = of.check(PRIVATE)
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / 'a_file'
            blocker.write_text('x')
            with mock.patch.object(of, 'LOG_PATH', str(blocker / 'log.jsonl')):
                verdict = of.check(PRIVATE)
        self.assertEqual(verdict.blocked, writable.blocked)
        self.assertEqual(verdict.categories, writable.categories)
        self.assertEqual(verdict.spans, writable.spans)


class LocalClientListTest(unittest.TestCase):
    '''The client-name list lives in a local file outside the repo; the tracked file is a template with no names.'''

    def setUp(self):
        of._cache.clear()
        self.addCleanup(of._cache.clear)

    def test_default_list_path_is_outside_the_repo(self):
        self.assertFalse(of.DENYLIST_PATH.startswith(of.HERE))
        self.assertTrue(of.DENYLIST_PATH.endswith('outgoing_denylist.json'))
        self.assertTrue(Path(of.DENYLIST_PATH).is_absolute())

    def test_tracked_template_has_no_names_and_the_real_name_is_ignored_by_git(self):
        repo = Path(of.HERE)
        data = json.loads((repo / 'outgoing_denylist.example.json').read_text())
        self.assertEqual(data['names'], [])
        self.assertEqual(data['client_keywords'], [])
        self.assertIn('outgoing_denylist.json', (repo / '.gitignore').read_text().split())

    def test_environment_variable_moves_the_list(self):
        import importlib
        with tempfile.TemporaryDirectory() as d, mock.patch.dict('os.environ', {'CLETUS_OUTGOING_DENYLIST': str(Path(d) / 'mine.json')}):
            self.addCleanup(importlib.reload, of)
            importlib.reload(of)
            self.assertEqual(of.DENYLIST_PATH, str(Path(d) / 'mine.json'))

    def test_a_listed_name_in_the_local_list_is_blocked_as_client_data(self):
        with tempfile.TemporaryDirectory() as d:
            lst = Path(d) / 'list.json'
            lst.write_text(json.dumps({'names': ['Zzyzx Fixture Co'], 'client_keywords': []}))
            with mock.patch.object(of, 'DENYLIST_PATH', str(lst)), mock.patch.object(of, 'LOG_PATH', str(Path(d) / 'log.jsonl')):
                self.assertEqual(of._client_spans('we shipped it to zzyzx fixture co today')[0].category, 'client_data')
                self.assertEqual(of._client_spans('nothing listed here'), [])

    def test_a_missing_local_list_raises_unavailable(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(of, 'DENYLIST_PATH', str(Path(d) / 'absent.json')):
            with self.assertRaises(RuntimeError) as cm:
                of._client_spans('anything')
            self.assertIn('denylist unavailable', str(cm.exception))


if __name__ == '__main__':
    unittest.main()
