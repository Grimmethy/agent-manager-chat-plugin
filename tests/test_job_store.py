import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401
import cletus_requests  # noqa: E402
import job_store  # noqa: E402


class JobStoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, 'jobs.json')

    def tearDown(self):
        self._tmp.cleanup()

    def test_job_survives_reopen(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan-9', False)
        job = job_store.JobStore(self.path).by_task('T1')
        self.assertIsNotNone(job)
        self.assertEqual(job['job_id'], 'T1')
        self.assertEqual(job['project'], 'proj')
        self.assertEqual(job['source_channel_id'], 'chan-9')
        self.assertFalse(job['private'])

    def test_link_twice_keeps_thread_id(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan-9', False)
        store.set_thread_id('T1', 'thread-5')
        store.link('T1', 'other', 'chan-1', True)
        self.assertEqual(store.get_thread_id('T1'), 'thread-5')
        job = job_store.JobStore(self.path).by_task('T1')
        self.assertEqual(job['thread_id'], 'thread-5')
        self.assertEqual(job['project'], 'proj')

    def test_unknown_task_is_none(self):
        store = job_store.JobStore(self.path)
        self.assertIsNone(store.by_task('nope'))
        self.assertIsNone(store.get_thread_id('nope'))

    def test_damaged_file_raises_and_is_kept(self):
        damaged = b'{"jobs": {"T1": '
        with open(self.path, 'wb') as fh:
            fh.write(damaged)
        with self.assertRaises(ValueError):
            job_store.JobStore(self.path)
        with open(self.path, 'rb') as fh:
            self.assertEqual(fh.read(), damaged)
        self.assertEqual(os.listdir(self._tmp.name), ['jobs.json'])

    def test_failed_write_keeps_old_file(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan', False)
        with open(self.path, 'rb') as fh:
            before = fh.read()
        with mock.patch.object(job_store.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                store.link('T2', 'proj', 'chan', False)
        with open(self.path, 'rb') as fh:
            self.assertEqual(fh.read(), before)
        self.assertIsNone(store.by_task('T2'))
        self.assertEqual(os.listdir(self._tmp.name), ['jobs.json'])

    def test_add_comment_bad_kind_raises(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan', False)
        with self.assertRaises(ValueError):
            store.add_comment('T1', 'u1', 'hi', 'admin')
        store.add_comment('T1', 'u1', 'hi', 'owner')
        job = job_store.JobStore(self.path).by_task('T1')
        self.assertEqual([c['kind'] for c in job['comments']], ['owner'])

    def test_thread_error_round_trip(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan', False)
        store.record_thread_error('T1', 'Missing Permissions')
        job = job_store.JobStore(self.path).by_task('T1')
        self.assertEqual(job['thread_error'], 'Missing Permissions')

    def test_reopen_keeps_private_true(self):
        store = job_store.JobStore(self.path)
        store.link('T2', 'proj', 'chan-9', True)
        job = job_store.JobStore(self.path).by_task('T2')
        self.assertIsNotNone(job)
        self.assertIs(job['private'], True)

    def test_relink_does_not_overwrite_channel_or_private(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan-9', False)
        store.link('T1', 'other', 'chan-1', True)
        job = job_store.JobStore(self.path).by_task('T1')
        self.assertEqual(job['source_channel_id'], 'chan-9')
        self.assertIs(job['private'], False)
        self.assertEqual(job['project'], 'proj')

    def test_get_thread_id_none_when_unset(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan-9', False)
        self.assertIsNone(store.get_thread_id('T1'))
        self.assertIsNone(job_store.JobStore(self.path).get_thread_id('T1'))

    def test_by_thread_finds_linked_job(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan-9', False)
        store.set_thread_id('T1', 'thread-5')
        job = job_store.JobStore(self.path).by_thread('thread-5')
        self.assertIsNotNone(job)
        self.assertEqual(job['job_id'], 'T1')
        self.assertIsNone(store.by_thread('nope'))

    def test_comments_append_in_order(self):
        store = job_store.JobStore(self.path)
        store.link('T1', 'proj', 'chan', False)
        store.add_comment('T1', 'u1', 'first', 'owner')
        store.add_comment('T1', 'u2', 'second', 'member')
        job = job_store.JobStore(self.path).by_task('T1')
        self.assertEqual(len(job['comments']), 2)
        self.assertEqual([c['text'] for c in job['comments']], ['first', 'second'])
        self.assertEqual([c['kind'] for c in job['comments']], ['owner', 'member'])


class DefaultStoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': self._tmp.name})
        self._env.start()
        job_store._default_store = None

    def tearDown(self):
        job_store._default_store = None
        self._env.stop()
        self._tmp.cleanup()

    def test_two_calls_return_same_object(self):
        self.assertIs(job_store.default_store(), job_store.default_store())

    def test_path_is_jobs_json_in_state_dir(self):
        store = job_store.default_store()
        expected = os.path.join(cletus_requests.state_dir(), 'jobs.json')
        self.assertEqual(store._path, expected)
        self.assertEqual(store._path, os.path.join(self._tmp.name, 'jobs.json'))

    def test_concurrent_calls_share_one_instance(self):
        import threading
        barrier = threading.Barrier(8)
        results = []

        def worker():
            barrier.wait()
            results.append(job_store.default_store())

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 8)
        self.assertEqual(len({id(r) for r in results}), 1)


if __name__ == '__main__':
    unittest.main()
