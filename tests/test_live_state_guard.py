'''A test run cannot use the live state folders, however it was started and whatever it did to the environment.

os.makedirs is replaced in every test that asks for a live folder, so a broken guard fails here without touching that folder.
'''
import test_000_sandbox_home  # noqa: F401 -- first: keeps the tests off the live folders

import os
import pwd
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import chat_handoff
import cletus_requests
import job_store
import live_state_guard

LIVE = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, '.local', 'state')
REFUSED = 'may not use the live state folder'


class LiveStateGuardTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(os, 'makedirs')
        self.makedirs = patcher.start()
        self.addCleanup(patcher.stop)

    def _refused(self, call):
        with self.assertRaisesRegex(RuntimeError, REFUSED):
            call()
        self.makedirs.assert_not_called()

    def test_an_emptied_environment_does_not_reach_the_live_request_list(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self._refused(cletus_requests.state_dir)

    def test_the_job_store_is_refused_too(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(job_store, '_default_store', None):
            self._refused(job_store.default_store)

    def test_the_chat_handoff_folder_is_refused_too(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self._refused(chat_handoff._folder)

    def test_a_variable_that_names_the_live_folder_is_refused(self):
        with mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': os.path.join(LIVE, 'chat-handler')}):
            self._refused(cletus_requests.state_dir)

    def test_a_scratch_folder_is_allowed(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': folder}):
            self.assertEqual(cletus_requests.state_dir(), folder)

    def test_a_process_with_no_test_module_of_this_repo_is_not_under_test(self):
        root = live_state_guard._ROOT
        modules = {'a': types.SimpleNamespace(__file__=root + 'cletus_requests.py'),
                   'b': types.SimpleNamespace(__file__='/usr/lib/python3/test_other.py'), 'c': types.SimpleNamespace()}
        self.assertFalse(live_state_guard._under_test(modules))

    def test_a_test_file_run_as_a_script_is_under_test(self):
        modules = {'__main__': types.SimpleNamespace(__file__=live_state_guard._ROOT + 'tests/test_x.py')}
        self.assertTrue(live_state_guard._under_test(modules))

    def test_a_child_of_a_test_with_an_emptied_environment_is_refused(self):
        code = ('import os, sys; sys.path.insert(0, sys.argv[1]); os.makedirs = lambda *a, **k: None\n'
                'import cletus_requests; cletus_requests.state_dir()')
        done = subprocess.run([sys.executable, '-c', code, live_state_guard._ROOT], env={}, capture_output=True, text=True)
        self.assertIn(REFUSED, done.stderr)

    def test_only_a_test_run_counts_as_a_test_command(self):
        root = live_state_guard._ROOT
        for argv in (['python3', '-m', 'unittest', 'x'], ['python', '-B', '-m', 'pytest'], ['/v/bin/python', '/v/bin/pytest'], ['python3', 'tests/test_x.py']):
            self.assertTrue(live_state_guard._is_test_command(argv, root), argv)
        for argv in (['python3', 'app.py'], ['python3', '-c', 'pass', '-m', 'unittest'], ['bash', '-c', 'python -m unittest'], ['python3', '/tmp/test_x.py'], []):
            self.assertFalse(live_state_guard._is_test_command(argv, root), argv)

    def test_a_library_test_file_in_the_venv_is_not_a_test_run(self):
        path = live_state_guard._ROOT + '.venv/lib/site-packages/aiohttp/test_utils.py'
        self.assertFalse(live_state_guard._under_test({'a': types.SimpleNamespace(__file__=path)}))


if __name__ == '__main__':
    unittest.main()
