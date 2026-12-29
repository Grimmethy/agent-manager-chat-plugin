"""FF-6 step 2: job progress and final message builders.

Run: python3 -m unittest tests.test_job_threads
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import job_messages  # noqa: E402

CONFIG = {'owner_id': '42'}


def event(state, **extra):
    base = {
        'job_id': 'job-7',
        'task_id': 'task-9',
        'state': state,
        'private': False,
        'source_channel_id': 'chan-1',
        'stop_reason': None,
        'merged_summary': None,
    }
    base.update(extra)
    return base


class FinalTextTest(unittest.TestCase):
    def test_merged_names_the_merged_summary(self):
        text = job_messages.build_final_text(
            event('merged', merged_summary='Added the progress builder'))
        self.assertIn('Added the progress builder', text)
        self.assertIn('job-7', text)

    def test_stopped_names_the_stop_reason(self):
        text = job_messages.build_final_text(
            event('stopped', stop_reason='reviewer rejected the change'))
        self.assertIn('reviewer rejected the change', text)
        self.assertIn('job-7', text)

    def test_missing_summary_and_reason_are_said_explicitly(self):
        self.assertIn('no summary given',
                      job_messages.build_final_text(event('merged')))
        self.assertIn('no stop reason given',
                      job_messages.build_final_text(event('stopped')))

    def test_unknown_state_raises(self):
        with self.assertRaises(ValueError):
            job_messages.build_final_text(event('building'))
        with self.assertRaises(ValueError):
            job_messages.build_final_text(event('bogus'))


class ProgressTextTest(unittest.TestCase):
    def test_each_state_gives_text_with_job_id(self):
        for state in ('building', 'in_review', 'merged', 'stopped'):
            text = job_messages.build_progress_text(event(state), CONFIG)
            self.assertTrue(text)
            self.assertIn('job-7', text)

    def test_unknown_state_raises(self):
        with self.assertRaises(ValueError):
            job_messages.build_progress_text(event('bogus'), CONFIG)

    def test_private_job_omits_task_id(self):
        text = job_messages.build_progress_text(
            event('building', private=True), CONFIG)
        self.assertIn('job-7', text)
        self.assertNotIn('task-9', text)

    def test_public_job_includes_task_id(self):
        text = job_messages.build_progress_text(event('building'), CONFIG)
        self.assertIn('task-9', text)

    def test_owner_mention_comes_from_config(self):
        text = job_messages.build_progress_text(event('merged'), CONFIG)
        self.assertIn('<@42>', text)


if __name__ == '__main__':
    unittest.main()
