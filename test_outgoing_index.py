'''The private-code index and the filter reading it. Run with: python -m unittest test_outgoing_index'''
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import build_outgoing_fingerprints as bof
import outgoing_filter as of

SECRET_TEXT = 'def quote_engine(lot): apply the hidden margin table before showing any offer to the seller today\n'


class IndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        for name, text in (('private', SECRET_TEXT), ('open', 'these words are public and anyone at all may read them here\n')):
            repo = os.path.join(self.root, 'repos', name)
            os.makedirs(repo)
            with open(os.path.join(repo, 'a.py'), 'w') as f:
                f.write(text)
            subprocess.run(['git', 'init', '-q', repo], check=True)
            subprocess.run(['git', '-C', repo, 'add', 'a.py'], check=True)
        self.index = os.path.join(self.root, 'index.sqlite')

    def build(self, public=lambda repo: repo.endswith('open')):
        return bof.build(os.path.join(self.root, 'repos'), self.index, public=public)

    def spans(self, text):
        with mock.patch.object(of, 'FINGERPRINT_INDEX', self.index):
            return of._private_spans(text)

    def test_private_text_is_found_and_public_text_is_not(self):
        repos, count = self.build()
        self.assertEqual(repos, 1)
        self.assertGreater(count, 0)
        self.assertTrue(self.spans('He said: ' + SECRET_TEXT))
        self.assertEqual(self.spans('these words are public and anyone at all may read them here'), [])

    def test_bare_keys_are_secrets_and_ordinary_words_are_not(self):
        for key in ('sk-ant-' + 'api03-' + 'A' * 40, 'xoxb-' + '1' * 20, 'M' + 'a' * 25 + '.' + 'b' * 6 + '.' + 'c' * 30):
            self.assertEqual([s.category for s in of._secret_spans('use ' + key + ' now')], ['secret'], key[:8])
        self.assertEqual(of._secret_spans('a risk-averse, desk-bound goat with a task list. See skills-and-plugins-directory.'), [])

    def test_an_empty_index_is_never_written(self):
        with self.assertRaisesRegex(RuntimeError, 'empty'):
            self.build(public=lambda repo: True)
        self.assertFalse(os.path.exists(self.index))

    def test_a_missing_index_makes_the_check_unavailable(self):
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            self.spans('hello')

    def test_a_repo_without_a_github_origin_counts_as_private(self):
        self.assertFalse(bof.is_public(os.path.join(self.root, 'repos', 'private')))


if __name__ == '__main__':
    unittest.main()
