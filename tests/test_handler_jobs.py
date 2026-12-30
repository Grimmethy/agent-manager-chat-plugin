'''Tests for linking the handler chat's pipeline tasks to their request, and for keeping job-thread comments.

Temp files and fakes only: no Discord, no network.
'''
import test_000_sandbox_home  # first: keeps the tests off the live folders
import asyncio
import json
import os
import tempfile
import types
import unittest
from unittest import mock

import cletus_asks
import cletus_discord_config
import cletus_handler_wake as wake
import cletus_owner_turn
import cletus_reply
import cletus_requests
import cletus_snapshot
import discord_gateway
import job_store
import job_threads
import job_watch
import outgoing_filter
import test_cletus_reply as replies

OWNER = replies.OWNER
MEMBER = '99'
setUpModule = replies.setUpModule  # unfrozen, privacy guard and voice file of the reply tests


def _owner_row(request_id='r1', channel='555'):
    return {'id': request_id, 'asker': 'owner', 'asker_id': OWNER, 'channel_id': channel, 'words': 'x'}


def _member_row(request_id='r2'):
    return {'id': request_id, 'asker': 'member', 'asker_id': '99', 'channel_id': '555', 'words': 'x'}


class _Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = job_store.JobStore(os.path.join(tmp.name, 'jobs.json'))
        env = mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': tmp.name}, clear=True)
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
        self.assertIs(args[2], True)  # private: this row does not say what kind of channel it was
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
        self.assertIn('Never put a JOB line', wake.text_for('r1'))

    def test_a_job_line_after_the_question_leaves_the_question_whole(self):
        self.open_rows.return_value = [_owner_row()]
        self._start(cletus_owner_turn, 'link_jobs', return_value=([], []))
        asked = self._start(wake, '_asked', return_value=True)
        wake._returned('cletus-r1', 'ask the owner (post in #general): hello\nJOB: T1 proj', True)
        self.assertEqual(cletus_asks.parse(asked.call_args[0][1]), [('#general', 'hello')])


class JobStoreByThreadTests(_Base):
    def test_by_thread_returns_copy_or_none(self):
        self.store.link('T1', 'proj', '555', True)
        self.store.set_thread_id('T1', '777')
        found = self.store.by_thread('777')
        self.assertEqual(found['job_id'], 'T1')
        found['thread_id'] = 'changed'
        self.assertEqual(self.store.by_thread('777')['job_id'], 'T1')
        self.assertIsNone(self.store.by_thread('nope'))


class JobThreadMessageTests(_Base):
    '''Messages in a job's thread, through the real reply path: make_handler(...).reply.'''

    def setUp(self):
        super().setUp()
        os.environ['CLETUS_JOB_THREADS'] = '1'
        self.default = self._start(job_store, 'default_store', return_value=self.store)
        self._start(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        self.store.link('T1', 'proj', '555', False)
        self.store.set_thread_id('T1', str(replies.Channel.id))

    def send(self, author=OWNER, text='a comment', guild=True, channel=None):
        channel = channel or replies.Channel()
        message = replies.message(channel, author=author, text=text)
        message.guild = object() if guild else None
        asyncio.run(cletus_reply.make_handler(OWNER, replies.model(), lambda: 'Busy lanes: 0').reply(message))
        return channel.sent

    def kept(self):
        return [(c['kind'], c['text']) for c in self.store.by_task('T1')['comments']]

    def test_an_owner_comment_needs_no_name_and_gets_no_answer(self):
        self.assertEqual(self.send(text='please look at the tests'), [])
        self.assertEqual(self.kept(), [('owner', 'please look at the tests')])

    def test_an_owner_comment_with_the_name_is_not_answered_as_blocked(self):
        self.assertEqual(self.send(text='Cletus, note this'), [])
        self.assertEqual(self.kept(), [('owner', 'Cletus, note this')])

    def test_a_member_comment_is_kept_and_not_answered(self):
        self.assertEqual(self.send(MEMBER, 'Cletus what is this'), [])
        self.assertEqual(self.send(MEMBER, 'no name here'), [])
        self.assertEqual(self.kept(), [('member', 'Cletus what is this'), ('member', 'no name here')])

    def test_a_damaged_job_store_does_not_silence_the_owner(self):
        self.default.side_effect = ValueError('damaged')
        with self.assertLogs(cletus_reply.log, 'ERROR') as logs:
            self.assertTrue(self.send(text='Cletus hello'))
        self.assertTrue(any('ValueError' in line for line in logs.output))

    def test_with_the_switch_off_the_thread_is_like_any_channel(self):
        os.environ['CLETUS_JOB_THREADS'] = '0'
        self.assertTrue(self.send(text='Cletus hello'))
        self.assertEqual(self.kept(), [])

    def test_the_gateway_routes_a_thread_message_without_the_name(self):
        seen = []
        gateway = discord_gateway.CletusGateway(str(replies.Channel.id), 'role', on_allowed_event=lambda kind, message: seen.append(message))
        gateway.owner_user_id = OWNER
        self._start(gateway, 'record')
        thread = replies.Channel()
        message = replies.message(thread, author=MEMBER, text='no name here')
        message.author.bot = False
        asyncio.run(gateway.on_discord_message(message, '1000'))
        self.assertEqual(seen, [message])
        thread.id, thread.parent_id = 222, replies.Channel.id  # a thread of a handled channel that is no job's
        asyncio.run(gateway.on_discord_message(message, '1000'))
        self.assertEqual(len(seen), 1)  # no job thread: dropped as before


class PublicRequestToThreadTests(_Base):
    '''A request from the stored row to a thread, with stand-ins for Discord.'''

    def setUp(self):
        super().setUp()
        os.environ['CLETUS_JOB_THREADS'] = '1'
        os.environ['CLETUS_HANDLER_BUTTONS'] = '0'
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        root = state.name
        os.makedirs(os.path.join(root, 'queue', 'adhoc'))
        with open(os.path.join(root, 'queue', 'adhoc', 'T9.json'), 'w') as f:
            json.dump({'id': 'T9', 'createdAt': '2999-01-01T00:00:00Z'}, f)  # filed after the request
        with open(os.path.join(root, 'projects.json'), 'w') as f:
            json.dump([{'label': 'proj', 'repoRoot': root}], f)
        os.environ['AGENT_MANAGER_REPO_ROOT'] = root
        self._start(cletus_requests, 'state_dir', return_value=root)
        self._start(cletus_snapshot, '_write', return_value='')
        self._start(job_store, 'default_store', return_value=self.store)
        self._start(cletus_discord_config, 'load', return_value={'owner_user_id': OWNER})

    def ask(self, guild):
        message = replies.message(replies.Channel(), text='please build it')
        message.guild = object() if guild else None
        cletus_snapshot.file_request(message, 'please build it')
        wake._returned(f'cletus-{message.id}', 'Filed it.\nJOB: T9 proj', True)
        return self.store.by_task('T9')

    def test_a_public_request_gets_a_thread(self):
        job = self.ask(guild=True)
        self.assertIs(job['private'], False)
        discord = mock.Mock()
        discord.create_thread.return_value = '777'
        job_threads.handle_task_event({'job_id': 'T9', 'task_id': 'T9', 'state': 'building', 'private': job['private'],
                                       'source_channel_id': job['source_channel_id']},
                                      {'clankers_channel_id': '111', 'private_channel_id': None}, discord, self.store)
        discord.create_thread.assert_called_once()
        self.assertEqual(self.store.by_thread('777')['job_id'], 'T9')

    def test_a_direct_message_stays_private(self):
        self.assertIs(self.ask(guild=False)['private'], True)


if __name__ == '__main__':
    unittest.main()
