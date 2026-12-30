'''Tests for scratch_manager. HOME and the fallback root are redirected into a temporary directory, so no test touches the real home or /tmp.'''
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

import scratch_manager  # noqa: E402


class _ScratchCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        self.fallback = self.root / 'fallback'
        env = mock.patch.dict(os.environ, {'HOME': str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        fb = mock.patch.object(scratch_manager, 'FALLBACK_ROOT', self.fallback)
        fb.start()
        self.addCleanup(fb.stop)

    def primary(self):
        return self.home / '.local' / 'state' / 'agent-manager-chat-plugin' / 'scratch'


class EnsureScratchDirTests(_ScratchCase):
    def test_creates_and_returns_path(self):
        result = scratch_manager.ensure_scratch_dir('s1')
        self.assertIsInstance(result, Path)
        self.assertTrue(result.is_dir())
        self.assertEqual(result, self.primary() / 's1')

    def test_primary_failure_falls_back(self):
        blocker = self.root / 'blocker'
        blocker.write_text('not a directory')
        with mock.patch.dict(os.environ, {'HOME': str(blocker / 'home')}):
            result = scratch_manager.ensure_scratch_dir('s1')
        self.assertTrue(str(result).startswith(str(self.fallback)))
        self.assertTrue(result.is_dir())

    def test_both_roots_failing_raises_oserror(self):
        blocker = self.root / 'blocker'
        blocker.write_text('not a directory')
        with mock.patch.dict(os.environ, {'HOME': str(blocker / 'home')}), \
                mock.patch.object(scratch_manager, 'FALLBACK_ROOT', blocker / 'fb'):
            with self.assertRaises(OSError):
                scratch_manager.ensure_scratch_dir('s1')

    def test_dotdot_id_raises_and_creates_nothing(self):
        before = sorted(os.listdir(self.root))
        with self.assertRaises(ValueError):
            scratch_manager.ensure_scratch_dir('../x')
        self.assertEqual(sorted(os.listdir(self.root)), before)
        self.assertFalse((self.root / 'x').exists())
        self.assertFalse((self.primary().parent / 'x').exists())
        self.assertFalse(self.primary().exists())


class ImportSideEffectTests(unittest.TestCase):
    def test_import_with_empty_home_leaves_it_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty_home = os.path.join(tmp, 'home')
            os.mkdir(empty_home)
            env = dict(os.environ, HOME=empty_home)
            proc = subprocess.run([sys.executable, '-c', 'import scratch_manager'],
                                  cwd=REPO_ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(os.listdir(empty_home), [])


class ScratchPathTests(_ScratchCase):
    def test_returns_none_then_str(self):
        self.assertIsNone(scratch_manager.scratch_path('s1'))
        scratch_manager.ensure_scratch_dir('s1')
        value = scratch_manager.scratch_path('s1')
        self.assertIsInstance(value, str)
        self.assertEqual(value, str(self.primary() / 's1'))


class CleanupScratchTests(_ScratchCase):
    def test_true_then_false(self):
        scratch_manager.ensure_scratch_dir('s1')
        self.assertTrue(scratch_manager.cleanup_scratch('s1'))
        self.assertFalse(scratch_manager.cleanup_scratch('s1'))
        self.assertFalse((self.primary() / 's1').exists())


class ValidationTests(_ScratchCase):
    def test_invalid_ids_raise_value_error(self):
        for bad in ['', 'a/b', 'a\\b', '..', '.', 'a\x00b']:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    scratch_manager.ensure_scratch_dir(bad)
                with self.assertRaises(ValueError):
                    scratch_manager.scratch_path(bad)
                with self.assertRaises(ValueError):
                    scratch_manager.cleanup_scratch(bad)


class ListScratchDirsTests(_ScratchCase):
    def test_lists_exactly_the_created_sessions(self):
        self.assertEqual(scratch_manager.list_scratch_dirs(), [])
        a = scratch_manager.ensure_scratch_dir('s1')
        b = scratch_manager.ensure_scratch_dir('s2')
        self.assertEqual(sorted(scratch_manager.list_scratch_dirs()), sorted([a, b]))


if __name__ == '__main__':
    unittest.main()
