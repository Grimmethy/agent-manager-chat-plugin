'''JobDiscord: thread create and post through the gateway loop, with a fake client on a real event loop.

Run: .venv/bin/python -m unittest tests.test_job_discord
The fake client never reaches Discord. When discord.py cannot be found, a small stand-in module is put into sys.modules
for each test and removed afterwards. The tests that compare with the real library run only when it can be found.
'''
import asyncio
import importlib.util
import sys
import threading
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import job_discord  # noqa: E402

HAS_DISCORD = importlib.util.find_spec('discord') is not None
CHANNEL = '1001'
OWNER = '42'


def _stand_in_discord():
    mod = types.ModuleType('discord')

    class AllowedMentions:
        def __init__(self, everyone=True, roles=True, users=True):
            self.everyone = everyone
            self.roles = roles
            self.users = users

    class Object:
        def __init__(self, id):
            self.id = id

    class ChannelType:
        public_thread = 'public_thread'
        private_thread = 'private_thread'

    mod.AllowedMentions = AllowedMentions
    mod.Object = Object
    mod.ChannelType = ChannelType
    return mod


def _blocks_secret(text):
    return SimpleNamespace(blocked='SECRET' in text)


class FakeChannel:
    def __init__(self, sent, created):
        self.sent = sent
        self.created = created

    async def send(self, text, allowed_mentions=None):
        self.sent.append((text, allowed_mentions))

    async def create_thread(self, name, type=None):
        self.created.append((name, type))
        return SimpleNamespace(id=5550001)


class FakeClient:
    '''Has only get_channel and fetch_channel, both of which discord.Client has.'''

    def __init__(self):
        self.sent = []
        self.created = []
        self.fetched = []
        self.cached = True
        self.channel = FakeChannel(self.sent, self.created)

    def get_channel(self, channel_id):
        return self.channel if self.cached else None

    async def fetch_channel(self, channel_id):
        self.fetched.append(channel_id)
        return self.channel


class LoopThread:
    '''A real asyncio loop running in a background thread. stop() may be called more than once.'''

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.stopped = False

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()


class JobDiscordTest(unittest.TestCase):
    def setUp(self):
        self._install_stand_in()
        self.loop_thread = LoopThread()
        self.addCleanup(self.loop_thread.stop)
        self.client = FakeClient()
        self.gateway = SimpleNamespace(client_loop=self.loop_thread.loop, discord_client=self.client)
        self.jd = job_discord.JobDiscord(self.gateway, owner_id=OWNER)
        patcher = mock.patch.object(job_discord.outgoing_filter, 'check', side_effect=_blocks_secret)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _install_stand_in(self):
        if HAS_DISCORD:
            return
        saved = sys.modules.get('discord')
        sys.modules['discord'] = _stand_in_discord()

        def restore():
            if saved is None:
                sys.modules.pop('discord', None)
            else:
                sys.modules['discord'] = saved
        self.addCleanup(restore)

    def test_create_thread_passes_public_type_and_returns_id_as_text(self):
        import discord
        thread_id = self.jd.create_thread(CHANNEL, 'job-7 progress')
        self.assertIsInstance(thread_id, str)
        self.assertEqual(thread_id, '5550001')
        self.assertEqual(self.client.created, [('job-7 progress', discord.ChannelType.public_thread)])

    def test_thread_name_is_cut_to_100_characters(self):
        self.jd.create_thread(CHANNEL, 'x' * 150)
        self.assertEqual(len(self.client.created[0][0]), 100)

    def test_blocked_thread_name_is_replaced_by_the_neutral_line(self):
        self.jd.create_thread(CHANNEL, 'SECRET job')
        self.assertEqual(self.client.created[0][0], job_discord.HELD_BACK_LINE)

    def test_blocked_text_is_never_posted_and_neutral_line_is_posted_instead(self):
        self.jd.post_message(CHANNEL, 'the SECRET value')
        self.assertEqual(len(self.client.sent), 1)
        self.assertEqual(self.client.sent[0][0], job_discord.HELD_BACK_LINE)
        self.assertNotIn('SECRET', self.client.sent[0][0])

    def test_clean_text_is_posted_as_is(self):
        self.jd.post_message(CHANNEL, 'job-7 merged')
        self.assertEqual(self.client.sent[0][0], 'job-7 merged')

    def test_member_mention_pings_only_the_owner(self):
        self.jd.post_message(CHANNEL, 'hello <@999> and <@&888> @everyone')
        _, allowed = self.client.sent[0]
        self.assertFalse(allowed.everyone)
        self.assertFalse(allowed.roles)
        self.assertEqual([u.id for u in allowed.users], [42])

    def test_filter_error_posts_nothing(self):
        with mock.patch.object(job_discord.outgoing_filter, 'check', side_effect=RuntimeError('index down')):
            with self.assertRaises(RuntimeError):
                self.jd.post_message(CHANNEL, 'anything')
        self.assertEqual(self.client.sent, [])

    def test_stopped_loop_raises_for_create_and_post(self):
        self.loop_thread.stop()
        with self.assertRaises(RuntimeError):
            self.jd.create_thread(CHANNEL, 'job-7')
        with self.assertRaises(RuntimeError):
            self.jd.post_message(CHANNEL, 'job-7 merged')
        self.assertEqual(self.client.created, [])
        self.assertEqual(self.client.sent, [])

    def test_missing_loop_raises(self):
        self.gateway.client_loop = None
        with self.assertRaises(RuntimeError):
            self.jd.post_message(CHANNEL, 'job-7 merged')

    def test_channel_missing_from_cache_is_fetched_before_thread(self):
        self.client.cached = False
        self.jd.create_thread(CHANNEL, 'job-7')
        self.assertEqual(self.client.fetched, [1001])
        self.assertEqual(len(self.client.created), 1)

    def test_channel_missing_from_cache_is_fetched_before_post(self):
        self.client.cached = False
        self.jd.post_message(CHANNEL, 'job-7 merged')
        self.assertEqual(self.client.fetched, [1001])
        self.assertEqual(len(self.client.sent), 1)

    def test_discord_error_from_send_propagates(self):
        with mock.patch.object(self.client.channel, 'send', side_effect=RuntimeError('Discord refused')):
            with self.assertRaises(RuntimeError):
                self.jd.post_message(CHANNEL, 'job-7 merged')


@unittest.skipUnless(HAS_DISCORD, 'discord.py is not installed here; the operator runs these with the bot python')
class RealLibraryTest(unittest.TestCase):
    def test_client_methods_used_exist_on_discord_client(self):
        import discord
        for name in ('get_channel', 'fetch_channel'):
            self.assertTrue(hasattr(discord.Client, name), name)

    def test_discord_client_has_no_create_thread(self):
        import discord
        self.assertFalse(hasattr(discord.Client, 'create_thread'))

    def test_text_channel_has_create_thread(self):
        import discord
        self.assertTrue(hasattr(discord.TextChannel, 'create_thread'))


if __name__ == '__main__':
    unittest.main()
