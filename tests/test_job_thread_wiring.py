import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import job_messages  # noqa: E402
import job_thread_wiring  # noqa: E402
from job_store import JobStore  # noqa: E402


class FakeDiscord(object):
    def __init__(self):
        self.posts = []
        self.threads = []

    def create_thread(self, channel_id, name):
        tid = 'thread-%d' % (len(self.threads) + 1)
        self.threads.append((channel_id, name, tid))
        return tid

    def post_message(self, channel_id, text):
        self.posts.append((channel_id, text))


def make_event(job_id='job-1', state='building', private=False, source='src-chan'):
    return {
        'job_id': job_id,
        'task_id': 'T1',
        'state': state,
        'private': private,
        'source_channel_id': source,
    }


class JobThreadWiringTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, 'jobs.json')
        self.config = {
            'public_threads_enabled': True,
            'job_store_path': self.path,
            'clankers_channel_id': 'public-chan',
            'private_channel_id': 'priv-chan',
        }
        self.fake = FakeDiscord()

    def tearDown(self):
        self._tmp.cleanup()

    def test_gate_values_other_than_true_post_nothing(self):
        store = JobStore(self.path)
        cases = [False, None, 'True', 1]
        for value in cases:
            cfg = dict(self.config)
            cfg['public_threads_enabled'] = value
            for private in (False, True):
                job_thread_wiring.on_task_event(make_event(private=private), cfg, self.fake, store)
        cfg = dict(self.config)
        del cfg['public_threads_enabled']
        job_thread_wiring.on_task_event(make_event(), cfg, self.fake, store)
        self.assertEqual(self.fake.posts, [])
        self.assertEqual(self.fake.threads, [])

    def test_gate_true_positive_control_posts(self):
        store = JobStore(self.path)
        store.link('job-1', 'proj', 'src-chan', False)
        job_thread_wiring.on_task_event(make_event(), self.config, self.fake, store)
        self.assertEqual(len(self.fake.threads), 1)
        self.assertTrue(self.fake.posts)

    def test_private_event_goes_only_to_private_channel(self):
        store = JobStore(self.path)
        job_thread_wiring.on_task_event(make_event(private=True), self.config, self.fake, store)
        self.assertTrue(self.fake.posts)
        self.assertTrue(all(ch == 'priv-chan' for ch, _ in self.fake.posts))
        self.assertEqual(self.fake.threads, [])

    def test_private_event_without_private_channel_is_dropped(self):
        store = JobStore(self.path)
        cfg = dict(self.config)
        del cfg['private_channel_id']
        with self.assertLogs(level='WARNING'):
            job_thread_wiring.on_task_event(make_event(private=True), cfg, self.fake, store)
        self.assertEqual(self.fake.posts, [])
        self.assertEqual(self.fake.threads, [])

    def test_two_events_make_one_thread_also_after_reopen(self):
        store = job_thread_wiring.build_job_threads(self.config)
        store.link('job-1', 'proj', 'src-chan', False)
        job_thread_wiring.on_task_event(make_event(state='building'), self.config, self.fake, store)
        job_thread_wiring.on_task_event(make_event(state='in_review'), self.config, self.fake, store)
        self.assertEqual(len(self.fake.threads), 1)
        reopened = job_thread_wiring.build_job_threads(self.config)
        job_thread_wiring.on_task_event(make_event(state='merged'), self.config, self.fake, reopened)
        self.assertEqual(len(self.fake.threads), 1)
        thread_posts = [text for ch, text in self.fake.posts if ch == 'thread-1']
        self.assertEqual(len(thread_posts), 4)

    def test_missing_config_key_gives_none(self):
        cfg = dict(self.config)
        del cfg['job_store_path']
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(job_thread_wiring.build_job_threads(cfg))

    def test_missing_file_starts_an_empty_store(self):
        self.assertIsInstance(job_thread_wiring.build_job_threads(self.config), JobStore)

    def test_damaged_file_gives_none_and_logs_class_name(self):
        with open(self.path, 'wb') as fh:
            fh.write(b'\x00garbage not json {')
        with self.assertLogs(level='WARNING') as cm:
            self.assertIsNone(job_thread_wiring.build_job_threads(self.config))
        self.assertTrue(any('JSONDecodeError' in line for line in cm.output))

    def test_store_none_non_private_progress_goes_to_source_channel(self):
        event = make_event(state='building', source='src-chan')
        job_thread_wiring.on_task_event(event, self.config, self.fake, None)
        expected = job_messages.build_progress_text(event, self.config)
        self.assertEqual(self.fake.posts, [('src-chan', expected)])
        self.assertEqual(self.fake.threads, [])

    def test_store_none_private_event_goes_to_private_channel(self):
        job_thread_wiring.on_task_event(make_event(private=True), self.config, self.fake, None)
        self.assertTrue(self.fake.posts)
        self.assertTrue(all(ch == 'priv-chan' for ch, _ in self.fake.posts))


if __name__ == '__main__':
    unittest.main()
