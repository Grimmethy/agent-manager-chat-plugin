'''The private-code index and the filter reading it. Run with: python -m unittest test_outgoing_index'''
import json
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


SHARED = 'our goals come first and every plan names the goal that it serves\n'
ONLY_PRIVATE = 'the hidden margin table is applied before any offer reaches the seller\n'
NOT_YET_PUSHED = 'this draft about the quiet acquisition has not left the laptop yet at all\n'
MORE_RULES = {
    'secret': 'deploy with ' + 'AKIA' + 'A' * 16 + ' now',
    'client_data': 'we owe Zebulon Quartermaine a refund',
    'email': 'write to someone@' + 'example.org today',
    'abs_path': 'read /srv/' + 'vault/keys.pem first',
}
TOPIC = 'the moonshot budget'


def git(repo, *args):
    who = ['-c', 'user.name=t', '-c', 'user.email=t@localhost', '-c', 'commit.gpgsign=false']
    return subprocess.run(['git', '-C', repo, *who, *args], check=True, capture_output=True, text=True).stdout


def write(repo, name, text):
    with open(os.path.join(repo, name), 'w') as f:
        f.write(text)


def commit(repo, name, text):
    write(repo, name, text)
    git(repo, 'add', name)
    git(repo, 'commit', '-q', '-m', name)


class PublishedSubtractionTests(unittest.TestCase):
    '''Words already in the published files of a public repo are not private (owner 2026-12-21).'''

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.index = os.path.join(self.root, 'index.sqlite')
        self.origin = os.path.join(self.root, 'origin.git')
        self.private = os.path.join(self.root, 'repos', 'private')
        self.open = os.path.join(self.root, 'repos', 'open')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'trunk', self.origin], check=True)
        subprocess.run(['git', 'init', '-q', '-b', 'trunk', self.private], check=True)
        subprocess.run(['git', 'clone', '-q', self.origin, self.open], check=True, capture_output=True)
        git(self.open, 'checkout', '-q', '-b', 'trunk')
        commit(self.open, 'goals.md', SHARED)
        git(self.open, 'push', '-q', 'origin', 'trunk')
        self.keep_private('a.md', SHARED)
        self.keep_private('b.md', ONLY_PRIVATE)

    def keep_private(self, name, text):
        commit(self.private, name, text)

    def build(self, public=lambda repo: repo.endswith('open')):
        return bof.build(os.path.join(self.root, 'repos'), self.index, public=public)

    def blocked(self, text):
        with mock.patch.object(of, 'FINGERPRINT_INDEX', self.index):
            return bool(of._private_spans(text))

    def test_published_words_pass_and_private_only_words_block(self):
        self.build()
        self.assertFalse(self.blocked(SHARED))
        self.assertTrue(self.blocked(ONLY_PRIVATE))

    def test_an_index_emptied_by_the_subtraction_is_never_written(self):
        git(self.private, 'rm', '-q', 'b.md')
        with self.assertRaisesRegex(RuntimeError, 'empty'):
            self.build()
        self.assertFalse(os.path.exists(self.index))

    def test_unpublished_text_in_a_public_clone_is_not_subtracted(self):
        texts = {
            'side': 'words on a pushed side branch that is not the default branch here',
            'local': 'words committed on a local branch that was never pushed anywhere at all',
            'ahead': NOT_YET_PUSHED,
            'dirty': 'words edited into a tracked file but never committed by anybody so far',
            'untracked': 'words in a brand new file that git has not been told about yet',
        }
        for name, text in texts.items():
            self.keep_private(name + '.md', text)
        git(self.open, 'checkout', '-q', '-b', 'side')
        commit(self.open, 'side.md', texts['side'])
        git(self.open, 'push', '-q', 'origin', 'side')
        git(self.open, 'checkout', '-q', '-b', 'local', 'trunk')
        commit(self.open, 'local.md', texts['local'])
        git(self.open, 'checkout', '-q', 'trunk')
        commit(self.open, 'ahead.md', texts['ahead'])
        write(self.open, 'goals.md', SHARED + texts['dirty'])
        write(self.open, 'untracked.md', texts['untracked'])
        self.build()
        self.assertFalse(self.blocked(SHARED))
        for name, text in texts.items():
            self.assertTrue(self.blocked(text), name)

    def test_the_remote_is_read_not_a_stale_local_copy_of_it(self):
        other = os.path.join(self.root, 'other')
        subprocess.run(['git', 'clone', '-q', self.origin, other], check=True, capture_output=True)
        git(other, 'rm', '-q', 'goals.md')
        commit(other, 'new.md', ONLY_PRIVATE)
        git(other, 'push', '-q', 'origin', 'trunk')
        self.build()
        self.assertTrue(self.blocked(SHARED))
        self.assertFalse(self.blocked(ONLY_PRIVATE))

    def test_unknown_visibility_subtracts_nothing(self):
        self.build(public=lambda repo: False)
        self.assertTrue(self.blocked(SHARED))

    def test_a_remote_that_cannot_be_read_subtracts_nothing(self):
        os.rename(self.origin, self.origin + '.gone')
        self.build()
        self.assertTrue(self.blocked(SHARED))

    def test_a_failed_fetch_subtracts_nothing(self):
        real = bof._read_git

        def no_fetch(repo, *args, **kwargs):
            if 'fetch' in args:
                raise subprocess.CalledProcessError(1, 'git fetch')
            return real(repo, *args, **kwargs)

        with mock.patch.object(bof, '_read_git', no_fetch):
            self.build()
        self.assertTrue(self.blocked(SHARED))

    def test_a_local_replace_ref_cannot_stand_in_for_the_published_file(self):
        published = git(self.open, 'rev-parse', 'trunk:goals.md').strip()
        write(self.open, 'swap.txt', ONLY_PRIVATE)
        swapped = git(self.open, 'hash-object', '-w', 'swap.txt').strip()
        git(self.open, 'replace', published, swapped)
        self.build()
        self.assertTrue(self.blocked(ONLY_PRIVATE))
        self.assertFalse(self.blocked(SHARED))

    def test_the_other_rules_still_fire_on_text_that_is_also_public(self):
        lines = [*MORE_RULES.values(), TOPIC, SHARED]
        everything = ''.join(line.strip() + '\n' for line in lines)
        commit(self.open, 'all.md', everything)
        git(self.open, 'push', '-q', 'origin', 'trunk')
        self.keep_private('all.md', everything)
        self.build()
        self.assertFalse(self.blocked(everything))
        denylist = os.path.join(self.root, 'denylist.json')
        with open(denylist, 'w') as f:
            json.dump({'names': ['Zebulon Quartermaine'], 'client_keywords': [],
                       'private_topic_keywords': ['moonshot']}, f)
        of._cache.clear()
        self.addCleanup(of._cache.clear)
        log = os.path.join(self.root, 'block.log')
        with mock.patch.object(of, 'FINGERPRINT_INDEX', self.index), \
                mock.patch.object(of, 'DENYLIST_PATH', denylist), mock.patch.object(of, 'LOG_PATH', log):
            for category, line in MORE_RULES.items():
                self.assertEqual(of.check(line).categories, [category])
            self.assertTrue(of.private_topic_hit(TOPIC))


if __name__ == '__main__':
    unittest.main()
