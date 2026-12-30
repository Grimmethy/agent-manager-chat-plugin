import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import cletus_owner_turn as cot  # noqa: E402


class FakeStore(object):
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def link(self, task_id, project, source_channel_id, private):
        if self.fail is not None:
            raise self.fail
        self.calls.append((task_id, project, source_channel_id, private))


def make_record(root, state, task_id):
    '''Create root/queue/<state>/<task_id>.json; state may be a path such as drafting/worker-x.'''
    folder = os.path.join(root, 'queue', *state.split('/'))
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, task_id + '.json'), 'w', encoding='utf-8') as f:
        json.dump({'id': task_id}, f)


class OwnerTurnJobsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.manager = os.path.join(self.tmp, 'manager')
        self.alpha = os.path.join(self.tmp, 'alpha')
        self.beta_dir = os.path.join(self.tmp, 'beta-pipeline')
        self.other = os.path.join(self.tmp, 'other-pipeline')
        for d in (self.manager, self.alpha, self.beta_dir, self.other):
            os.makedirs(d)
        make_record(self.alpha, 'pending', 'task-1')
        make_record(self.beta_dir, 'pending', 'task-2')
        projects = [
            {'label': 'alpha', 'repoRoot': self.alpha},
            {'label': 'beta', 'pipelineDir': self.beta_dir, 'repoRoot': '/nowhere/beta'},
        ]
        with open(os.path.join(self.manager, 'projects.json'), 'w', encoding='utf-8') as f:
            json.dump(projects, f)
        # The live service sets this to agent-manager's folder; the lookup must ignore it.
        self.env = mock.patch.dict(os.environ, {'AGENT_MANAGER_PIPELINE_DIR': self.other})
        self.env.start()
        self.addCleanup(self.env.stop)

    def link(self, jobs, store=None, private=False):
        store = FakeStore() if store is None else store
        linked, skipped = cot.link_jobs(jobs, 'chan-9', private, store, manager_root=self.manager)
        return linked, skipped, store

    def test_take_jobs_strips_lines_and_parses_tuples(self):
        text = 'Done.\nJOB: task-1 alpha\nMore\nJOB: HUB0002 beta'
        clean, jobs = cot.take_jobs(text)
        self.assertEqual(clean, 'Done.\nMore')
        self.assertEqual(jobs, [('task-1', 'alpha'), ('HUB0002', 'beta')])

    def test_take_jobs_drops_malformed_lines(self):
        clean, jobs = cot.take_jobs('JOB: onlyone\nkeep\nJOB: a b c')
        self.assertEqual(clean, 'keep')
        self.assertEqual(jobs, [])

    def test_link_jobs_links_valid_jobs_only(self):
        linked, skipped, store = self.link([('task-1', 'alpha'), ('task-2', 'nope')])
        self.assertEqual(linked, ['task-1'])
        self.assertEqual(skipped, [('task-2', 'nope', 'unknown project')])
        self.assertEqual(store.calls, [('task-1', 'alpha', 'chan-9', False)])

    def test_link_jobs_reports_missing_queue_record(self):
        linked, skipped, store = self.link([('task-3', 'alpha')])
        self.assertEqual(linked, [])
        self.assertEqual(skipped, [('task-3', 'alpha', 'no queue record')])
        self.assertEqual(store.calls, [])

    def test_link_jobs_rejects_invalid_task_id(self):
        linked, skipped, store = self.link([('../evil', 'alpha')])
        self.assertEqual(linked, [])
        self.assertEqual(skipped, [('../evil', 'alpha', 'invalid task id')])
        self.assertEqual(store.calls, [])

    def test_link_jobs_catches_oserror_from_store(self):
        linked, skipped, _ = self.link([('task-1', 'alpha')], store=FakeStore(fail=OSError('disk full')))
        self.assertEqual(linked, [])
        self.assertEqual(skipped, [('task-1', 'alpha', 'store write failed')])

    def test_second_project_pipeline_dir_task_links(self):
        linked, skipped, store = self.link([('task-2', 'beta')])
        self.assertEqual(linked, ['task-2'])
        self.assertEqual(skipped, [])
        self.assertEqual(store.calls, [('task-2', 'beta', 'chan-9', False)])

    def test_same_id_under_wrong_project_is_skipped(self):
        linked, skipped, store = self.link([('task-2', 'alpha')])
        self.assertEqual(linked, [])
        self.assertEqual(skipped, [('task-2', 'alpha', 'no queue record')])
        self.assertEqual(store.calls, [])

    def test_drafting_lane_task_links(self):
        make_record(self.beta_dir, 'drafting/worker-x', 'task-4')
        linked, skipped, _ = self.link([('task-4', 'beta')])
        self.assertEqual(linked, ['task-4'])
        self.assertEqual(skipped, [])

    def test_entry_without_pipeline_dir_uses_repo_root(self):
        linked, skipped, _ = self.link([('task-1', 'alpha')])
        self.assertEqual(linked, ['task-1'])
        self.assertEqual(skipped, [])

    def test_result_unchanged_with_other_env_pipeline_dir(self):
        make_record(self.other, 'pending', 'task-1')
        linked, skipped, _ = self.link([('task-1', 'alpha'), ('task-2', 'beta'), ('task-9', 'beta')])
        self.assertEqual(linked, ['task-1', 'task-2'])
        self.assertEqual(skipped, [('task-9', 'beta', 'no queue record')])

    def test_unknown_project_reported_even_when_record_exists(self):
        make_record(self.alpha, 'pending', 'task-5')
        linked, skipped, store = self.link([('task-5', 'gamma')])
        self.assertEqual(linked, [])
        self.assertEqual(skipped, [('task-5', 'gamma', 'unknown project')])
        self.assertEqual(store.calls, [])

    def test_unreadable_queue_folder_is_skipped_and_logged(self):
        with mock.patch('cletus_owner_turn.os.listdir', side_effect=OSError('denied')):
            with self.assertLogs('cletus_owner_turn', level='WARNING') as logs:
                linked, skipped, store = self.link([('task-1', 'alpha')])
        self.assertEqual(linked, [])
        self.assertEqual(skipped, [('task-1', 'alpha', 'no queue record')])
        self.assertEqual(store.calls, [])
        self.assertTrue(any('could not read queue folder' in line for line in logs.output))

    def test_root_helper_prefers_env_var(self):
        self.assertEqual(cot.agent_manager_root({'AGENT_MANAGER_REPO_ROOT': '/custom/root'}), '/custom/root')

    def test_root_helper_falls_back_to_sibling(self):
        expected = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(cot.__file__))), 'agent-manager')
        self.assertEqual(cot.agent_manager_root({}), expected)


if __name__ == '__main__':
    unittest.main()
