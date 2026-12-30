import json
import os
import shutil
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import job_events  # noqa: E402
from job_store import JobStore  # noqa: E402


class _StubStore(object):
    def __init__(self, jobs):
        self._jobs = jobs

    def by_task(self, task_id):
        return self._jobs.get(task_id)


class ToEventTests(unittest.TestCase):
    def setUp(self):
        job_events._delivered.clear()
        self.dir = tempfile.mkdtemp(prefix='job_events_test-')
        self.store = JobStore(os.path.join(self.dir, 'jobs.json'))
        self.store.link('abc-1', '/x', 'chan-1', False)
        self.store.link('priv-1', '/x', 'chan-2', True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_branch_merged_gives_merged_with_title(self):
        row = {'type': 'branch_merged', 'taskId': 'abc-1', 'at': '2026-12-30T04:00:00.000Z'}
        event = job_events.to_event(row, self.store, title_of=lambda t: 'Title ' + t)
        self.assertEqual(event['state'], 'merged')
        self.assertEqual(event['job_id'], 'abc-1')
        self.assertEqual(event['merged_summary'], 'Title abc-1')
        self.assertFalse(event['private'])
        self.assertEqual(event['source_channel_id'], 'chan-1')

    def test_branch_merged_without_title_of_has_no_summary(self):
        row = {'type': 'branch_merged', 'taskId': 'abc-1'}
        event = job_events.to_event(row, self.store)
        self.assertEqual(event['state'], 'merged')
        self.assertIsNone(event['merged_summary'])

    def test_real_verdict_row_gives_in_review(self):
        row = {"at": "2026-12-30T04:12:28.002Z", "type": "verdict_recorded", "branch": "agent/abc-1",
               "taskId": None, "sha": "b0cc", "verdict": "merge", "source": "worker", "project": "/x"}
        event = job_events.to_event(row, self.store)
        self.assertEqual(event['state'], 'in_review')
        self.assertEqual(event['job_id'], 'abc-1')
        self.assertEqual(event['task_id'], 'abc-1')

    def test_verdict_for_unknown_task_gives_none(self):
        row = {"type": "verdict_recorded", "branch": "agent/nope-9", "taskId": None, "verdict": "merge"}
        self.assertIsNone(job_events.to_event(row, self.store))

    def test_stalled_blocked_gives_stopped_with_reason(self):
        row = {'type': 'task_stalled', 'taskId': 'abc-1', 'stage': 'blocked', 'reason': 'waiting on creds'}
        event = job_events.to_event(row, self.store)
        self.assertEqual(event['state'], 'stopped')
        self.assertEqual(event['stop_reason'], 'waiting on creds')

    def test_stalled_needs_clarification_gives_stopped(self):
        row = {'type': 'task_stalled', 'taskId': 'abc-1', 'stage': 'needs-clarification', 'reason': 'which db?'}
        event = job_events.to_event(row, self.store)
        self.assertEqual(event['state'], 'stopped')
        self.assertEqual(event['stop_reason'], 'which db?')

    def test_stalled_other_stage_gives_none(self):
        row = {'type': 'task_stalled', 'taskId': 'abc-1', 'stage': 'review', 'reason': 'slow'}
        self.assertIsNone(job_events.to_event(row, self.store))

    def test_unknown_task_gives_none(self):
        row = {'type': 'branch_merged', 'taskId': 'nope-9'}
        self.assertIsNone(job_events.to_event(row, self.store))

    def test_same_merged_row_twice_gives_one_event(self):
        row = {'type': 'branch_merged', 'taskId': 'abc-1'}
        self.assertIsNotNone(job_events.to_event(row, self.store))
        self.assertIsNone(job_events.to_event(row, self.store))

    def test_second_verdict_for_same_job_gives_none(self):
        row = {"type": "verdict_recorded", "branch": "agent/abc-1", "taskId": None, "verdict": "merge"}
        self.assertIsNotNone(job_events.to_event(row, self.store))
        self.assertIsNone(job_events.to_event(row, self.store))

    def test_private_job_gives_private_and_its_channel(self):
        row = {"type": "verdict_recorded", "branch": "agent/priv-1", "taskId": None, "verdict": "merge"}
        event = job_events.to_event(row, self.store)
        self.assertTrue(event['private'])
        self.assertEqual(event['source_channel_id'], 'chan-2')

    def test_job_without_private_key_is_private(self):
        store = _StubStore({'abc-1': {'job_id': 'abc-1', 'source_channel_id': 'chan-9'}})
        row = {'type': 'branch_merged', 'taskId': 'abc-1'}
        event = job_events.to_event(row, store)
        self.assertTrue(event['private'])
        self.assertEqual(event['source_channel_id'], 'chan-9')

    def test_non_dict_row_gives_none(self):
        self.assertIsNone(job_events.to_event(['not', 'a', 'row'], self.store))


class ReadNewTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='job_events_read-')
        self.path = os.path.join(self.dir, 'journal.jsonl')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, data):
        with open(self.path, 'ab') as fh:
            fh.write(data)

    def test_valid_json_without_newline_waits_then_returns_once(self):
        self._write(b'{"type":"branch_merged","taskId":"abc-1"}')
        rows, pos = job_events.read_new(self.path, 0)
        self.assertEqual(rows, [])
        self.assertEqual(pos, 0)
        self._write(b'\n')
        rows, pos = job_events.read_new(self.path, pos)
        self.assertEqual(rows, [{'type': 'branch_merged', 'taskId': 'abc-1'}])
        self.assertEqual(pos, os.path.getsize(self.path))
        rows, pos2 = job_events.read_new(self.path, pos)
        self.assertEqual(rows, [])
        self.assertEqual(pos2, pos)

    def test_shorter_file_gives_no_rows_and_file_size(self):
        self._write(b'{"type":"branch_merged","taskId":"abc-1"}\n')
        size = os.path.getsize(self.path)
        rows, pos = job_events.read_new(self.path, size + 100)
        self.assertEqual(rows, [])
        self.assertEqual(pos, size)

    def test_blank_line_counts_in_position(self):
        self._write(b'{"type":"branch_merged","taskId":"abc-1"}\n\n')
        rows, pos = job_events.read_new(self.path, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(pos, os.path.getsize(self.path))

    def test_bad_json_row_is_skipped(self):
        self._write(b'{not json\n{"type":"branch_merged","taskId":"abc-1"}\n')
        rows, pos = job_events.read_new(self.path, 0)
        self.assertEqual(rows, [{'type': 'branch_merged', 'taskId': 'abc-1'}])
        self.assertEqual(pos, os.path.getsize(self.path))

    def test_missing_file_gives_no_rows(self):
        rows, pos = job_events.read_new(os.path.join(self.dir, 'absent.jsonl'), 5)
        self.assertEqual(rows, [])
        self.assertEqual(pos, 5)


if __name__ == '__main__':
    unittest.main()
