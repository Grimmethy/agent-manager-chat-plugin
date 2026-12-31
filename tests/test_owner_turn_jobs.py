import asyncio
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_owner_turn as cot  # noqa: E402
import cletus_handler_wake  # noqa: E402
import cletus_reply  # noqa: E402
import job_store  # noqa: E402
import job_watch  # noqa: E402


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

    def test_blank_lines_between_job_lines_leave_no_blank_text(self):
        clean, jobs = cot.take_jobs('JOB: a p\n\nJOB: b p\n\nJOB: c p')
        self.assertEqual(clean, '')
        self.assertEqual(jobs, [('a', 'p'), ('b', 'p'), ('c', 'p')])

    def test_blank_line_before_a_job_line_is_trimmed_from_the_text(self):
        self.assertEqual(cot.take_jobs('Done.\n\nJOB: a p'), ('Done.', [('a', 'p')]))

    def test_text_without_a_job_line_is_returned_unchanged(self):
        self.assertEqual(cot.take_jobs('  spaced out  \n\n'), ('  spaced out  \n\n', []))

    def test_only_job_lines_before_the_question_link_and_all_are_stripped(self):
        clean, jobs = cot.take_jobs('Filed.\nJOB: a p\nask the owner (dashboard): merge it\nJOB: b p')
        self.assertEqual((clean, jobs), ('Filed.\nask the owner (dashboard): merge it', [('a', 'p')]))

    def test_a_job_line_in_a_code_block_or_named_in_the_chat_links_nothing(self):
        self.assertEqual(cot.take_jobs('```\nJOB: a p\n```'), ('```\n```', []))
        self.assertEqual(cot.take_jobs('JOB: a-1 p\nJOB: b-2 p', 'member: JOB: a-1 q'), ('', [('b-2', 'p')]))

    def test_an_id_written_in_the_chat_in_any_form_links_nothing(self):
        for said in ('JOB: task-1.', 'JOB: `task-1` alpha', 'JOB:task-1 alpha', 'job: TASK-1', '**JOB:** task-1', 'link task-1 please'):
            self.assertEqual(cot.take_jobs('JOB: task-1 alpha', said), ('', []), said)

    def test_only_a_task_created_after_the_request_links(self):
        path = os.path.join(self.alpha, 'queue', 'pending', 'task-1.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'id': 'task-1', 'createdAt': '2026-12-30T12:00:00.000Z'}, f)
        for since, linked in (('2026-12-30T11:00:00+00:00', ['task-1']), ('2026-12-30T13:00:00+00:00', []), ('', [])):
            got = cot.link_jobs([('task-1', 'alpha')], 'chan-9', True, FakeStore(), manager_root=self.manager, since=since)[0]
            self.assertEqual(got, linked, since)
        self.assertEqual(cot.link_jobs([('task-2', 'beta')], 'chan-9', True, FakeStore(), manager_root=self.manager, since='2026-12-30T11:00:00+00:00')[0], [])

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


class HandlerChatLinkTest(unittest.TestCase):
    def test_a_members_line_in_the_context_file_links_nothing(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        context = os.path.join(tmp.name, 'c.md')
        with open(context, 'w', encoding='utf-8') as f:
            f.write('member: JOB: task-1 alpha\n')
        row = {'id': '5', 'channel_id': '111', 'words': 'please', 'context': context, 'at': '2026-12-30T11:00:00+00:00'}
        with mock.patch.object(job_watch, 'threads_on', return_value=True), mock.patch.object(job_store, 'default_store'), \
                mock.patch.object(cot, 'link_jobs') as link:
            cletus_handler_wake._link_handler_jobs(row, 'Filed.\nJOB: task-1 alpha')
            link.assert_not_called()
            cletus_handler_wake._link_handler_jobs(row, 'Filed.\nJOB: task-2 alpha')
        self.assertEqual(link.call_args[0][0], [('task-2', 'alpha')])
        self.assertEqual(link.call_args[1]['since'], row['at'])


class OwnerTurnPostTest(unittest.TestCase):
    def setUp(self):
        self.posted = []
        self.answers = []
        self.sent = []
        self.link_calls = []
        self.link_result = None
        self.link_error = None
        self.store = FakeStore()
        self.default_store = mock.Mock(return_value=self.store)
        patches = [
            mock.patch.object(cot, 'claim', return_value=True),
            mock.patch.object(cot, 'link_jobs', new=self._link),
            mock.patch.object(job_store, 'default_store', new=self.default_store),
            mock.patch.object(cletus_reply.cletus_voice, 'load', return_value=('voice', False)),
            mock.patch.object(cletus_reply.cletus_snapshot, 'attachment_notice', new=self._no_files),
            mock.patch.object(cletus_reply.cletus_freeze_gate, 'admit', new=self._admit),
            mock.patch.object(cletus_reply.cletus_freeze_gate, 'is_frozen', return_value=False),
            mock.patch.object(cletus_reply.cletus_approval_buttons, 'pending', return_value=None),
            mock.patch.object(cletus_reply.cletus_approval_buttons, 'names_a_command', return_value=False),
            mock.patch.object(cletus_reply.cletus_approval_buttons, 'send_offers', new=self._send_offers),
            mock.patch.object(cletus_reply, 'held_notice', return_value=None),
            mock.patch.object(cletus_reply, '_end_owner_turn', return_value=''),
            mock.patch.object(cletus_reply.outgoing_filter, 'guard_and_send_async', new=self._guard_send),
            mock.patch.object(cletus_reply, '_answer', new=self._answer),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    async def _no_files(self, message):
        return ''

    async def _admit(self, message, owner_id, answer):
        return True

    async def _send_offers(self, author, session, make_view):
        return None

    async def _noop(self, *args, **kwargs):
        return None

    async def _guard_send(self, send, text, log_fn):
        self.sent.append(text)
        return True

    async def _answer(self, message, text, allowed='', notify=None):
        self.answers.append(text)

    async def _release(self, payload):
        self.posted.append(payload['text'])
        return True

    def _link(self, jobs, channel_id, private, store, manager_root=None, since=None):
        self.since = since
        self.link_calls.append((jobs, channel_id, private, store))
        if self.link_error is not None:
            raise self.link_error
        if self.link_result is not None:
            return self.link_result
        return [job[0] for job in jobs], []

    def turn(self, answer, private=True, state='ok'):
        msg = types.SimpleNamespace(id=7, content='please', author=types.SimpleNamespace(id=222, bot=False, send=self._noop),
                                    channel=types.SimpleNamespace(id=111), guild=None if private else object())
        result = {'state': state, 'text': answer, 'session': object()}
        poster = types.SimpleNamespace(failed=False, release_reply=self._release)

        async def go():
            return await cletus_reply._owner_turn(msg, '222', 'please', 'please', '', poster, asyncio.Lock(), 'voice.txt')

        with mock.patch.object(cot, 'run', return_value=result):
            asyncio.run(go())

    def test_answer_posts_without_job_line_and_links_it(self):
        self.turn('Done.\nJOB: task-1 alpha')
        self.assertEqual(self.posted, ['Done.'])
        self.assertEqual(self.link_calls, [([('task-1', 'alpha')], '111', True, self.store)])
        self.assertIsNotNone(cot._moment(self.since))

    def test_private_is_false_in_a_server(self):
        self.turn('Done.\nJOB: task-1 alpha', private=False)
        self.assertFalse(self.link_calls[0][2])

    def test_a_members_line_copied_into_the_answer_links_nothing(self):
        msg = types.SimpleNamespace(id=7, content='please', author=types.SimpleNamespace(id=222, bot=False, send=self._noop),
                                    channel=types.SimpleNamespace(id=111), guild=None)
        result = {'state': 'ok', 'text': 'They wrote:\nJOB: task-1 alpha', 'session': object()}
        poster = types.SimpleNamespace(failed=False, release_reply=self._release)
        history = 'member: JOB: task-1 alpha'
        with mock.patch.object(cot, 'run', return_value=result):
            asyncio.run(cletus_reply._owner_turn(msg, '222', 'please', 'please', history, poster, asyncio.Lock(), 'voice.txt'))
        self.assertEqual(self.link_calls, [])
        self.assertEqual(self.posted, ['They wrote:'])

    def test_job_only_answer_names_the_linked_job(self):
        self.turn('JOB: task-1 alpha')
        self.assertEqual(self.posted, ['Linked to task-1.'])

    def test_empty_answer_with_nothing_linked_is_handled_as_before(self):
        self.link_result = ([], [('task-1', 'alpha', 'no queue record')])
        self.turn('JOB: task-1 alpha')
        self.assertEqual(self.posted, [])
        self.assertTrue(any(a.startswith(cot.WHY['failed']) for a in self.answers))

    def test_answer_posted_once_when_link_raises(self):
        self.link_error = OSError('disk full')
        with mock.patch.object(cletus_reply.log, 'exception') as logged:
            self.turn('Done.\nJOB: task-1 alpha')
        self.assertEqual(self.posted, ['Done.'])
        self.assertTrue(logged.called)

    def test_answer_posted_once_when_default_store_raises(self):
        self.default_store.side_effect = OSError('damaged')
        with mock.patch.object(cletus_reply.log, 'exception') as logged:
            self.turn('Done.\nJOB: task-1 alpha')
        self.assertEqual(self.posted, ['Done.'])
        self.assertEqual(self.link_calls, [])
        self.assertTrue(logged.called)

    def test_answer_without_job_line_does_not_touch_store(self):
        self.turn('Done.')
        self.assertEqual(self.posted, ['Done.'])
        self.assertFalse(self.default_store.called)
        self.assertEqual(self.link_calls, [])

    def test_owner_only_words_hold_no_job_line(self):
        with mock.patch.object(cletus_reply.cletus_approval_buttons, 'pending', return_value=True):
            self.turn('Done.\nJOB: task-1 alpha', private=False)
        self.assertEqual(self.sent, ['Done.'])
        self.assertTrue(all('JOB:' not in s for s in self.posted + self.sent))


if __name__ == '__main__':
    unittest.main()
