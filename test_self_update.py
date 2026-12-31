import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import self_update  # noqa: E402


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name, text):
    (Path(repo) / name).write_text(text)
    git(repo, 'add', name)
    git(repo, 'commit', '-m', text)
    return git(repo, 'rev-parse', 'HEAD')


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / 'clone'
        self.repo.mkdir()
        git(self.repo, 'init', '-q')
        self.old = commit(self.repo, 'a.txt', 'one')
        self.new = commit(self.repo, 'a.txt', 'two')
        git(self.repo, 'branch', 'merged', self.new)
        git(self.repo, 'reset', '--hard', self.old)
        self.records = Path(self._tmp.name) / 'records'
        self.events = []
        self.told = []

    def run_update(self, healthy=lambda rev: True, quiet=True):
        def wait_quiet(timeout):
            self.events.append('wait')
            return quiet

        def restart():
            self.events.append('restart')

        def health(timeout):
            rev = git(self.repo, 'rev-parse', 'HEAD')
            self.events.append('health')
            return healthy(rev)
        return self_update.perform_self_update(self.repo, 'merged', wait_quiet=wait_quiet, restart=restart, health=health,
                                               notify=self.told.append, record_dir=self.records, drain_deadline_s=1,
                                               health_timeout_s=1)

    def test_good_commit_is_picked_up_after_replies_finish(self):
        result = self.run_update()
        self.assertEqual(result['status'], 'updated')
        self.assertEqual(git(self.repo, 'rev-parse', 'HEAD'), self.new)
        self.assertEqual(self.events, ['wait', 'restart', 'health'])

    def test_busy_replies_mean_no_change(self):
        result = self.run_update(quiet=False)
        self.assertEqual(result['status'], 'busy')
        self.assertEqual(git(self.repo, 'rev-parse', 'HEAD'), self.old)
        self.assertNotIn('restart', self.events)

    def test_broken_commit_is_rolled_back_and_filed(self):
        result = self.run_update(healthy=lambda rev: rev != self.new)
        self.assertEqual(result['status'], 'rolled-back')
        self.assertEqual(git(self.repo, 'rev-parse', 'HEAD'), self.old)
        self.assertEqual(len(list(self.records.glob('rollback-*.json'))), 1)
        self.assertEqual(self.events.count('restart'), 2)
        self.assertIn('went back', self.told[-1])

    def test_rollback_that_is_also_unhealthy_is_reported(self):
        result = self.run_update(healthy=lambda rev: False)
        self.assertEqual(result['status'], 'rollback-unhealthy')
        self.assertEqual(len(list(self.records.glob('rollback-*.json'))), 1)

    def test_dirty_clone_is_left_alone(self):
        (self.repo / 'a.txt').write_text('local edit')
        (self.repo / 'new.txt').write_text('untracked')
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.repo.iterdir() if p.is_file()}
        result = self.run_update()
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.repo.iterdir() if p.is_file()}
        self.assertEqual(result['status'], 'dirty')
        self.assertEqual(before, after)
        self.assertEqual(git(self.repo, 'rev-parse', 'HEAD'), self.old)
        self.assertEqual(self.events, [])
        self.assertEqual(len(self.told), 1)

    def test_already_current_does_nothing(self):
        git(self.repo, 'merge', '--ff-only', 'merged')
        self.assertEqual(self.run_update()['status'], 'current')
        self.assertEqual(self.events, [])


if __name__ == '__main__':
    unittest.main()
