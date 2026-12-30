'''Tests for linking the handler chat's pipeline tasks to their request, and for keeping job-thread comments.

Temp files and fakes only: no Discord, no network.
'''
import asyncio
import os
import tempfile
import unittest
from unittest import mock

import cletus_community_profile as ccp
import cletus_discord_config
import cletus_handler_wake as wake
import cletus_owner_turn
import job_store
import job_watch

OWNER = '42'


def _owner_row(request_id='r1', channel='555'):
    return {'id': request_id, 'asker': 'owner', 'asker_id': OWNER, 'channel_id': channel, 'words': 'x'}


def _member_row(request_id='r2'):
    return {'id': request_id, 'asker': 'member', 'asker_id': '99', 'channel_id': '555', 'words': 'x'}


class _Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = job_store.JobStore(os.path.join(tmp.name, 'jobs.json'))
        env = mock.patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def _start(self, target, attr, **kw):
        patcher = mock.patch.object(target, attr, **kw)
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked


class HandlerLinkTests(_Base):
    def setUp(self):
        super().setUp()
        self.threads = self._start(job_watch, 'threads_on', return_value=True)
        self._start(job_store, 'default_store', return_value=self.store)
        self._start(cletus_discord_config, 'load', return_value={'owner_user_id': OWNER})
        self.mark_failed = self._start(wake.cletus_requests, 'mark_failed')
        self.all_rows = self._start(wake.cletus_requests, 'all_requests', return_value=[_owner_row()])
        self.open_rows = self._start(wake.cletus_requests, 'open_requests', return_value=[])

    def test_owner_job_line_links_closed_request(self):
        link = self._start(cletus_owner_turn, 'link_jobs', return_value=(['T1'], []))
        wake._returned('cletus-r1', 'Done.\nJOB: T1 proj', True)
        link.assert_called_once()
        args = link.call_args[0]
        self.assertEqual(args[0], [('T1', 'proj')])
        self.assertEqual(args[1], '555')
        self.assertIs(args[2], True)  # private: the row keeps no guild flag, so it cannot be told
        self.assertIs(args[3], self.store)
        self.mark_failed.assert_not_called()

    def test_member_request_links_nothing(self):
        self.all_rows.return_value = [_member_row()]
        self.open_rows.return_value = [_member_row()]
        link = self._start(cletus_owner_turn, 'link_jobs', return_value=([], []))
        wake._returned('cletus-r2', 'Done.\nJOB: T1 proj', True)
        link.assert_not_called()

    def test_failed_turn_links_nothing(self):
        link = self._start(cletus_owner_turn, 'link_jobs', return_value=([], []))
        wake._returned('cletus-r1', 'JOB: T1 proj', False)
        link.assert_not_called()

    def test_invented_task_id_links_nothing(self):
        # No projects.json in the root: the real link_jobs skips every job, so the store stays empty.
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        env = mock.patch.dict(os.environ, {'AGENT_MANAGER_REPO_ROOT': root.name})
        env.start()
        self.addCleanup(env.stop)
        wake._returned('cletus-r1', 'JOB: INVENTED proj', True)
        self.assertEqual(self.store.job_ids(), set())

    def test_link_failure_is_logged_and_request_goes_on(self):
        self.open_rows.return_value = [_owner_row()]
        self._start(cletus_owner_turn, 'link_jobs', side_effect=RuntimeError('boom'))
        with self.assertLogs(wake.log, 'ERROR') as logs:
            wake._returned('cletus-r1', 'JOB: T1 proj', True)  # must not raise
        self.assertTrue(any('RuntimeError' in line for line in logs.output))
        # The request goes on as before: still open after the turn, so it is marked failed.
        self.mark_failed.assert_called_once_with('r1')

    def test_switch_off_nothing_changes(self):
        self.threads.return_value = False
        link = self._start(cletus_owner_turn, 'link_jobs', return_value=([], []))
        wake._returned('cletus-r1', 'JOB: T1 proj', True)
        link.assert_not_called()
        self.assertNotIn('JOB:', wake.text_for('r1'))

    def test_switch_on_asks_for_job_lines(self):
        self.assertIn('JOB: <task id>', wake.text_for('r1'))


class JobStoreByThreadTests(_Base):
    def test_by_thread_returns_copy_or_none(self):
        self.store.link('T1', 'proj', '555', True)
        self.store.set_thread_id('T1', '777')
        found = self.store.by_thread('777')
        self.assertEqual(found['job_id'], 'T1')
        found['thread_id'] = 'changed'
        self.assertEqual(self.store.by_thread('777')['job_id'], 'T1')
        self.assertIsNone(self.store.by_thread('nope'))


class ProfileCommentTests(_Base):
    def setUp(self):
        super().setUp()
        self.store.link('T1', 'proj', '555', True)
        self.store.set_thread_id('T1', '777')
        self.thread = {'id': '777', 'channel_id': '555', 'parent_id': None, 'name': ''}

    def _message(self, author):
        return {'id': 'm1', 'content': 'hello', 'author_id': author}

    def test_owner_comment_kept_as_owner_and_not_answered(self):
        profile = ccp.CletusCommunityProfile(owner_id=OWNER, outreach_poster=mock.Mock(), job_map=self.store)
        draft = mock.AsyncMock(return_value=None)
        with mock.patch.object(profile, '_draft_reply', draft):
            result = asyncio.run(profile.handle_message(self.thread, self._message(OWNER)))
        self.assertIsNone(result)
        draft.assert_not_awaited()
        comments = self.store.by_task('T1')['comments']
        self.assertEqual([c['kind'] for c in comments], ['owner'])

    def test_member_comment_kept_as_member_and_not_answered(self):
        profile = ccp.CletusCommunityProfile(owner_id=OWNER, outreach_poster=mock.Mock(), job_map=self.store)
        draft = mock.AsyncMock(return_value=None)
        with mock.patch.object(profile, '_draft_reply', draft):
            result = asyncio.run(profile.handle_message(self.thread, self._message('99')))
        self.assertIsNone(result)
        draft.assert_not_awaited()
        comments = self.store.by_task('T1')['comments']
        self.assertEqual([c['kind'] for c in comments], ['member'])

    def test_failed_save_is_logged_and_thread_goes_on(self):
        profile = ccp.CletusCommunityProfile(owner_id=OWNER, outreach_poster=mock.Mock(), job_map=self.store)
        with mock.patch.object(self.store, 'add_comment', side_effect=OSError('disk')):
            with self.assertLogs(ccp.log, 'ERROR') as logs:
                result = asyncio.run(profile.handle_message(self.thread, self._message('99')))
        self.assertIsNone(result)
        self.assertTrue(any('OSError' in line for line in logs.output))

    def test_no_job_map_reaches_the_reply_path(self):
        profile = ccp.CletusCommunityProfile(owner_id=OWNER, outreach_poster=mock.Mock(), job_map=None)
        draft = mock.AsyncMock(return_value=None)
        with mock.patch.object(profile, '_draft_reply', draft):
            asyncio.run(profile.handle_message(self.thread, self._message('99')))
        draft.assert_awaited_once()


if __name__ == '__main__':
    unittest.main()
