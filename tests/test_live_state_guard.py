'''A test run cannot use the live state folders, however it was started and whatever it did to the environment.

os.makedirs is replaced in every test that asks for a live folder, so a broken guard fails here without touching that folder.
'''
import test_000_sandbox_home  # noqa: F401 -- first: keeps the tests off the live folders

import os
import pwd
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


if __name__ == '__main__':
    unittest.main()
