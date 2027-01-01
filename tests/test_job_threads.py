'''FF-6 job progress/final builders and the job thread handler.

Run: .venv/bin/python -m unittest tests.test_job_threads
'''
import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_000_sandbox_home  # noqa: F401
import job_messages  # noqa: E402
import cletus_community_profile as ccp  # noqa: E402
import job_threads  # noqa: E402

CONFIG = {'owner_id': '42'}
THREAD_CONFIG = {
    'owner_id': '42',
    'clankers_channel_id': 'clankers-1',
    'private_channel_id': 'private-1',
}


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


class FakeDiscord:
    def __init__(self, log, thread_id='thread-1', error=None):
        self.log = log
        self.thread_id = thread_id
        self.error = error
        self.created = []
        self.posts = []

    def create_thread(self, channel_id, name):
        self.created.append((channel_id, name))
        if self.error is not None:
            raise self.error
        return self.thread_id

    def post_message(self, channel_id, text):
        self.log.append('post')
        self.posts.append((channel_id, text))


class FakeStore:
    def __init__(self, log):
        self.log = log
        self.threads = {}
        self.errors = {}
        self.set_calls = 0

    def get_thread_id(self, job_id):
        return self.threads.get(job_id)

    def set_thread_id(self, job_id, thread_id):
        self.log.append('set')
        self.set_calls += 1
        self.threads[job_id] = thread_id

    def record_thread_error(self, job_id, reason):
        self.errors[job_id] = reason


class HandleTaskEventTest(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.discord = FakeDiscord(self.log)
        self.store = FakeStore(self.log)

    def test_repeated_event_for_same_job_creates_one_thread(self):
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        job_threads.handle_task_event(event('in_review'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(len(self.discord.created), 1)
        self.assertEqual(self.store.set_calls, 1)
        self.assertEqual([c for c, _ in self.discord.posts],
                         ['thread-1', 'thread-1'])

    def test_stored_thread_is_reused_without_create(self):
        self.store.threads['job-7'] = 'thread-old'
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.discord.created, [])
        self.assertEqual(self.discord.posts[0][0], 'thread-old')

    def test_thread_id_is_stored_before_progress_post(self):
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.log[0], 'set')
        self.assertEqual(self.log[1], 'post')

    def test_public_progress_is_built_by_job_messages(self):
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(
            self.discord.posts[0],
            ('thread-1', job_messages.build_progress_text(
                event('building'), THREAD_CONFIG)))

    def test_merged_public_job_also_posts_final_text(self):
        ev = event('merged', merged_summary='done')
        job_threads.handle_task_event(ev, THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.discord.posts[1],
                         ('thread-1', job_messages.build_final_text(ev)))

    def test_private_job_opens_no_thread_and_posts_only_to_private(self):
        ev = event('building', private=True)
        job_threads.handle_task_event(ev, THREAD_CONFIG, self.discord, self.store)
        self.assertEqual(self.discord.created, [])
        self.assertEqual(self.store.set_calls, 0)
        self.assertEqual(self.store.threads, {})
        self.assertEqual(self.discord.posts, [(
            'private-1',
            job_messages.build_progress_text(ev, THREAD_CONFIG))])

    def test_thread_failure_posts_to_source_and_records_reason(self):
        self.discord.error = RuntimeError('discord 500')
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.discord.posts, [(
            'chan-1',
            job_messages.build_progress_text(event('building'), THREAD_CONFIG))])
        self.assertEqual(self.store.errors, {'job-7': 'discord 500'})
        self.assertEqual(self.store.threads, {})
        self.assertEqual(len(self.discord.created), 1)

    def test_thread_returning_no_id_is_a_failure(self):
        self.discord.thread_id = None
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.discord.posts[0][0], 'chan-1')
        self.assertEqual(self.store.errors,
                         {'job-7': 'create_thread returned no id'})

    def test_thread_is_created_in_clankers_channel_with_job_name(self):
        job_threads.handle_task_event(event('building'), THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.discord.created, [('clankers-1', 'job-job-7')])

    def test_stopped_public_job_also_posts_final_text(self):
        ev = event('stopped', stop_reason='reviewer rejected the change')
        job_threads.handle_task_event(ev, THREAD_CONFIG,
                                      self.discord, self.store)
        self.assertEqual(self.discord.posts[1],
                         ('thread-1', job_messages.build_final_text(ev)))

    def test_unknown_state_raises_before_any_call(self):
        with self.assertRaises(ValueError):
            job_threads.handle_task_event(event('bogus'), THREAD_CONFIG,
                                          self.discord, self.store)
        self.assertEqual(self.discord.created, [])
        self.assertEqual(self.discord.posts, [])


class FakeModel:
    def __init__(self):
        self.calls = []

    async def generate(self, prompt, max_tokens=None, model=None):
        self.calls.append(prompt)
        return {'text': 'a reply'}


class FakeOutreach:
    guards_sends = True

    def __init__(self):
        self.queued = []
        self.released = []

    def queue_reply(self, draft):
        self.queued.append(draft)

    async def release_reply(self, draft):
        self.released.append(draft)
        return 'msg-1'


JOB_THREAD = {
    'id': 'thread-7',
    'channel_id': 'thread-7',
    'parent_id': ccp.CLANKERS_CHANNEL_ID,
}


def make_profile(job_map):
    return ccp.CletusCommunityProfile(
        owner_id='42', outreach_poster=FakeOutreach(),
        model_client=FakeModel(), job_map=job_map)


def message(author_id, text, thread_id='thread-7'):
    return {'id': 'm-1', 'content': text, 'author_id': author_id,
            'thread_id': thread_id}


class ProfileHandleMessageTest(unittest.TestCase):
    def test_owner_comment_in_job_thread_is_recorded_on_job(self):
        jobs = {'thread-7': {'job_id': 'job-7'}}
        profile = make_profile(jobs)
        result = asyncio.run(profile.handle_message(
            JOB_THREAD, message('42', 'ship it')))
        self.assertIsNone(result)
        self.assertEqual(jobs['thread-7']['comments'],
                         [{'author_id': '42', 'text': 'ship it'}])
        self.assertEqual(profile.model_client.calls, [])
        self.assertEqual(profile.outreach.queued, [])
        self.assertEqual(profile.outreach.released, [])

    def test_member_comment_in_job_thread_is_information_only(self):
        jobs = {'thread-7': {'job_id': 'job-7'}}
        profile = make_profile(jobs)
        result = asyncio.run(profile.handle_message(
            JOB_THREAD, message('77', 'can it do X?')))
        self.assertIsNone(result)
        self.assertEqual(jobs['thread-7']['member_comments'],
                         [{'author_id': '77', 'text': 'can it do X?'}])
        self.assertNotIn('comments', jobs['thread-7'])
        self.assertEqual(profile.model_client.calls, [])
        self.assertEqual(profile.outreach.released, [])

    def test_job_thread_message_never_reaches_draft_reply(self):
        jobs = {'thread-7': {'job_id': 'job-7'}}
        profile = make_profile(jobs)

        async def boom(thread, msg):
            raise AssertionError('reached _draft_reply')

        profile._draft_reply = boom
        asyncio.run(profile.handle_message(JOB_THREAD, message('42', 'a')))
        asyncio.run(profile.handle_message(JOB_THREAD, message('77', 'b')))
        self.assertEqual(len(jobs['thread-7']['comments']), 1)
        self.assertEqual(len(jobs['thread-7']['member_comments']), 1)

    def test_ordinary_thread_still_gets_a_reply(self):
        profile = make_profile({'thread-9': {'job_id': 'job-9'}})
        with mock.patch('outgoing_filter.check',
                        return_value=SimpleNamespace(blocked=False)):
            result = asyncio.run(profile.handle_message(
                JOB_THREAD, message('77', 'hello')))
        self.assertEqual(result, 'msg-1')
        self.assertEqual(len(profile.model_client.calls), 1)
        self.assertEqual(len(profile.outreach.released), 1)

    def test_no_job_map_keeps_reply_path(self):
        profile = make_profile(None)
        with mock.patch('outgoing_filter.check',
                        return_value=SimpleNamespace(blocked=False)):
            result = asyncio.run(profile.handle_message(
                JOB_THREAD, message('42', 'hello')))
        self.assertEqual(result, 'msg-1')
        self.assertEqual(len(profile.model_client.calls), 1)


class OrderedOutreach(FakeOutreach):
    def __init__(self, log, guards_sends=True):
        super().__init__()
        self.log = log
        self.guards_sends = guards_sends

    def queue_reply(self, draft):
        self.log.append('queue')
        super().queue_reply(draft)

    async def release_reply(self, draft):
        self.log.append('release')
        return await super().release_reply(draft)


class CommunityProfileReplyTest(unittest.TestCase):
    def _profile(self, log, guards_sends=True):
        outreach = OrderedOutreach(log, guards_sends=guards_sends)
        return ccp.CletusCommunityProfile(
            owner_id='42', outreach_poster=outreach,
            model_client=FakeModel(), job_map=None)

    def test_draft_is_authored_by_owner_and_stays_in_its_thread(self):
        profile = self._profile([])
        with mock.patch('outgoing_filter.check',
                        return_value=SimpleNamespace(blocked=False)):
            draft = asyncio.run(profile._draft_reply(
                JOB_THREAD, message('77', 'hello', thread_id='thread-7')))
        self.assertEqual(draft['author_id'], '42')
        self.assertEqual(draft['thread_id'], 'thread-7')
        self.assertEqual(draft['text'], 'a reply')

    def test_publish_queues_the_draft_before_releasing_it(self):
        log = []
        profile = self._profile(log, guards_sends=True)
        draft = {'text': 'a reply', 'thread_id': 'thread-7', 'author_id': '42'}
        result = asyncio.run(profile._publish_reply(draft, JOB_THREAD))
        self.assertEqual(result, 'msg-1')
        self.assertEqual(log, ['queue', 'release'])
        self.assertEqual(profile.outreach.queued, [draft])
        self.assertEqual(profile.outreach.released[0]['text'], 'a reply')
        self.assertEqual(profile.outreach.released[0]['thread_id'], 'thread-7')

    def test_unguarded_publish_sends_through_the_privacy_guard(self):
        log = []
        profile = self._profile(log, guards_sends=False)
        draft = {'text': 'a reply', 'thread_id': 'thread-7', 'author_id': '42'}
        guard = mock.AsyncMock(return_value='msg-2')
        with mock.patch('outgoing_filter.guard_and_send_async', guard):
            result = asyncio.run(profile._publish_reply(draft, JOB_THREAD))
        self.assertEqual(result, 'msg-2')
        self.assertEqual(log, ['queue'])
        self.assertEqual(profile.outreach.queued, [draft])
        guard.assert_awaited_once()
        args = guard.await_args.args
        self.assertEqual(args[1], 'a reply')
        self.assertEqual(args[3], '')
        self.assertEqual(profile.outreach.released, [])


if __name__ == '__main__':
    unittest.main()
