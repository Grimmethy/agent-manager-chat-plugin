'''Tests for job_watch: the switch, the watcher pass over journal files, the two-stops rule, and the long-text posting.

No test reaches Discord or the live queue: the Discord side is a fake, the journal, task records and job store are in a
temporary folder, and the queue roots are pointed at that folder.
'''
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401
import job_discord  # noqa: E402
import job_events  # noqa: E402
import job_store  # noqa: E402
import job_watch  # noqa: E402


class FakeDiscord(object):
    def __init__(self):
        self.threads = []  # (channel id, name)
        self.posts = []    # (channel id, text)
        self.direct = []   # private messages to the owner
        self.fail = None   # raised by every post while set

    def create_thread(self, channel_id, name):
        self.threads.append((str(channel_id), name))
        return 'T%d' % len(self.threads)

    def post_to_owner(self, text):
        self.direct.append(text)

    def post_message(self, channel_id, text):
        if self.fail:
            raise self.fail
        self.posts.append((str(channel_id), text))


class WatchCase(unittest.TestCase):
    def setUp(self):
        job_events._delivered.clear()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'repo')
        os.makedirs(os.path.join(self.root, 'queue-events'))
        self.journal = os.path.join(self.root, 'queue-events', 'journal.jsonl')
        open(self.journal, 'w').close()
        patcher = mock.patch.object(job_watch, '_queue_roots_of', lambda project: [self.root])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.store = job_store.JobStore(os.path.join(self.tmp, 'jobs.json'))
        self.positions = os.path.join(self.tmp, 'positions.json')
        self.discord = FakeDiscord()
        self.config = {'owner_id': '1', 'clankers_channel_id': 'PUB', 'private_channel_id': 'PRIV'}

    def watcher(self, config=None):
        gateway = SimpleNamespace(client_loop=None, notify_owner=None, discord_client=None)
        watcher = job_watch._Watcher(gateway, config or self.config, self.store, self.positions)
        watcher.discord = self.discord
        return watcher

    def append(self, rows):
        with open(self.journal, 'a', encoding='utf-8') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')

    def record_title(self, task_id, title):
        folder = os.path.join(self.root, 'queue', 'merged')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, task_id + '.json'), 'w', encoding='utf-8') as fh:
            json.dump({'title': title}, fh)


class SwitchTests(unittest.TestCase):
    def test_threads_on_only_for_exactly_one(self):
        with mock.patch.dict(os.environ, {'CLETUS_JOB_THREADS': '1'}):
            self.assertTrue(job_watch.threads_on())
        for value in ('0', 'true', '', ' 1', '2'):
            with mock.patch.dict(os.environ, {'CLETUS_JOB_THREADS': value}):
                self.assertFalse(job_watch.threads_on(), value)

    def test_absent_is_off_even_when_owner_acts_is_on(self):
        with mock.patch.dict(os.environ, {'CLETUS_OWNER_ACTS': '1'}, clear=True):
            self.assertFalse(job_watch.threads_on())


class WatchTests(WatchCase):
    def test_linked_job_opens_one_thread_and_ends_with_merged_message(self):
        self.store.link('HUB0001', 'proj', 'SRC', False)
        w = self.watcher()
        w.run_pass()  # first start: the journal is read from its end
        self.record_title('HUB0001', 'Fix the thing')
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0001', 'at': '2026-12-30T10:00:00Z'}])
        w.run_pass()
        self.assertEqual(len(self.discord.threads), 1)
        channels = {c for c, _ in self.discord.posts}
        self.assertEqual(channels, {'T1'})
        self.assertGreaterEqual(len(self.discord.posts), 2)  # progress, then the final message

    def test_job_linked_after_start_gets_its_earlier_rows_at_once(self):
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0004', 'at': 't0'}])
        w = self.watcher()
        w.run_pass()
        self.store.link('HUB0004', 'proj', 'SRC', False)
        w.run_pass()
        self.assertEqual(len(self.discord.threads), 1)

    def test_after_restart_nothing_is_posted_twice(self):
        self.store.link('HUB0005', 'proj', 'SRC', False)
        w = self.watcher()
        w.run_pass()
        self.record_title('HUB0005', 'Another thing')
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0005', 'at': 't1'}])
        w.run_pass()
        before = (len(self.discord.threads), len(self.discord.posts))
        job_events._delivered.clear()  # a new process: the in-memory dedupe is gone
        again = self.watcher()
        again.run_pass()
        again.run_pass()
        self.assertEqual((len(self.discord.threads), len(self.discord.posts)), before)

    def test_private_job_posts_to_no_public_channel(self):
        self.store.link('HUB0002', 'proj', 'SRC', True)
        w = self.watcher()
        w.run_pass()
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0002', 'at': 't2'}])
        w.run_pass()
        self.assertEqual(self.discord.threads, [])
        channels = {c for c, _ in self.discord.posts}
        self.assertIn('PRIV', channels)
        self.assertEqual(channels, {'PRIV'})

    def test_private_job_without_private_channel_goes_to_the_owner_only(self):
        self.store.link('HUB0006', 'proj', 'SRC', True)
        config = {'owner_id': '1', 'clankers_channel_id': 'PUB', 'private_channel_id': None}
        w = self.watcher(config)
        w.run_pass()
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0006', 'at': 't3'}])
        w.run_pass()
        self.assertEqual(self.discord.threads, [])
        self.assertEqual(self.discord.posts, [])
        self.assertEqual(len(self.discord.direct), 1)

    def test_a_failed_post_is_kept_over_a_restart_and_posted_in_order(self):
        self.store.link('HUB0007', 'proj', 'SRC', False)
        w = self.watcher()
        w.run_pass()
        self.discord.fail = RuntimeError('the gateway loop is not running')
        self.append([{'type': 'task_stalled', 'taskId': 'HUB0007', 'stage': 'blocked', 'reason': 'first', 'at': 't1'}])
        w.run_pass()
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0007', 'at': 't2'}])
        w.run_pass()
        self.assertEqual(self.discord.posts, [])
        self.discord.fail = None
        job_events._delivered.clear()
        again = self.watcher()
        again.run_pass()
        texts = [text for _, text in self.discord.posts]
        self.assertEqual(len(texts), 4)  # stop and merge, each with its closing message
        self.assertIn('first', ' '.join(texts[:2]))
        self.assertNotIn('first', ' '.join(texts[2:]))
        again.run_pass()
        self.assertEqual(len(self.discord.posts), 4)

    def test_a_post_refused_for_good_is_given_up_and_the_owner_is_told(self):
        self.store.link('HUB0008', 'proj', 'SRC', False)
        w = self.watcher()
        w.run_pass()
        told = []
        w._alert_owner = told.append
        self.discord.fail = type('Forbidden', (Exception,), {'status': 403})()
        self.append([{'type': 'branch_merged', 'taskId': 'HUB0008', 'at': 't1'}])
        w.run_pass()
        self.assertEqual((told, w.unsent), ([job_watch.REFUSED_TEXT], []))

    def test_a_damaged_positions_file_is_set_aside_and_the_watch_starts(self):
        for text in ('{half', '{"journals": {"a": "x"}, "known": []}', '[]'):
            with open(self.positions, 'w', encoding='utf-8') as fh:
                fh.write(text)
            w = self.watcher()
            self.assertIsNone(w.known)
            self.assertFalse(os.path.exists(self.positions))
            w.run_pass()
        self.assertEqual(len([n for n in os.listdir(self.tmp) if '.damaged-' in n]), 3)


class TwoStopsTests(WatchCase):
    def test_two_stops_at_different_times_give_two_events_same_row_gives_one(self):
        self.store.link('HUB0003', 'proj', 'SRC', False)
        stop1 = {'type': 'task_stalled', 'taskId': 'HUB0003', 'stage': 'blocked', 'reason': 'first', 'at': 't1'}
        stop2 = dict(stop1, at='t2', reason='second')
        self.assertIsNotNone(job_events.to_event(stop1, self.store, None))
        self.assertIsNotNone(job_events.to_event(stop2, self.store, None))
        self.assertIsNone(job_events.to_event(stop2, self.store, None))


class FirstReadyTests(unittest.TestCase):
    def test_the_watch_starts_once_when_the_client_is_ready(self):
        import discord_gateway
        ready = []

        async def none(*args):
            return None

        async def twice():
            gateway = discord_gateway.CletusGateway('1', None, None, [])
            gateway.at_first_ready = lambda: ready.append(gateway.client_loop is not None)
            client = discord_gateway._new_discord_client(gateway, None, {'channel_id': '1', 'opt_in_role_id': None})
            client._on_ready_hook = None
            await client.on_ready()
            await client.on_ready()
        fake = types.ModuleType('discord')
        fake.Intents = SimpleNamespace(none=lambda: SimpleNamespace())
        fake.AllowedMentions = SimpleNamespace(none=lambda: None)
        fake.Client = type('Client', (object,), {'__init__': lambda self, intents, allowed_mentions: None})
        with mock.patch.dict(sys.modules, {'discord': fake}), \
                mock.patch.object(discord_gateway, 'refresh_connected_status', none), \
                mock.patch.object(discord_gateway.cletus_handler_wake, 'tell_waiting'), \
                mock.patch.object(discord_gateway.cletus_handler_wake, 'resume_answers'):
            asyncio.run(twice())
        self.assertEqual(ready, [True])


class _Chan(object):
    def __init__(self, sent):
        self.sent = sent

    async def send(self, content, allowed_mentions=None):
        self.sent.append(content)


class _Client(object):
    def __init__(self, chan):
        self.chan = chan

    def get_channel(self, cid):
        return self.chan


class LongTextTests(WatchCase):
    def _loop(self):
        loop = asyncio.new_event_loop()
        thread = threading.Thread(target=loop.run_forever, daemon=True)
        thread.start()

        def stop():
            loop.call_soon_threadsafe(loop.stop)
            thread.join(5)
            loop.close()
        self.addCleanup(stop)
        return loop

    def _discord(self, sent):
        fake = types.ModuleType('discord')
        fake.AllowedMentions = lambda **kw: kw
        fake.Object = lambda id: id
        gateway = SimpleNamespace(client_loop=self._loop(), discord_client=_Client(_Chan(sent)))
        return job_discord.JobDiscord(gateway, '1'), fake

    def test_long_text_is_posted_whole_in_parts(self):
        sent = []
        jd, fake = self._discord(sent)
        passes = lambda text, **kw: SimpleNamespace(blocked=False)  # the real filter needs an index file this test does not have
        with mock.patch.dict(sys.modules, {'discord': fake}), \
                mock.patch.object(job_discord.outgoing_filter, 'check', passes):
            jd.post_message('12345', 'word ' * 600)
        self.assertGreaterEqual(len(sent), 2)
        self.assertTrue(all(len(part) <= 2000 for part in sent))

    def test_refused_text_posts_only_the_neutral_line(self):
        sent = []
        jd, fake = self._discord(sent)
        refuse = lambda text, **kw: SimpleNamespace(blocked=True)
        with mock.patch.dict(sys.modules, {'discord': fake}), \
                mock.patch.object(job_discord.outgoing_filter, 'check', refuse):
            jd.post_message('12345', 'word ' * 600)
        self.assertEqual(sent, [job_discord.HELD_BACK_LINE])


if __name__ == '__main__':
    unittest.main()
