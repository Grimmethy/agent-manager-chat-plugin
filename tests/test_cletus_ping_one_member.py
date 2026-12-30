'''Tests for the owner's "!ping <member> [text]" command. Run with: python -m unittest tests.test_cletus_ping_one_member
Nothing here touches live Discord: the client, server, channel and messages are fakes, and the request list is a temp folder.'''
import asyncio
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_freeze_test_support  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply  # noqa: E402
import outgoing_filter  # noqa: E402
import cletus_requests  # noqa: E402

OWNER_ID = '1'


class _FakeAllowedMentions:
    '''Stands in for discord.AllowedMentions; keeps the constructor kwargs.'''

    def __init__(self, **kwargs):
        self.everyone = kwargs.get('everyone', False)
        self.roles = kwargs.get('roles', False)
        self.users = kwargs.get('users', [])


FAKE_DISCORD = types.ModuleType('discord')
FAKE_DISCORD.AllowedMentions = _FakeAllowedMentions


class _Person:
    def __init__(self, id_, name, display_name=None, bot=False):
        self.id = id_
        self.name = name
        self.display_name = display_name or name
        self.bot = bot
        self.mention = f'<@{id_}>'


class _Server:
    def __init__(self, members):
        self.members = members


class _Channel:
    def __init__(self, guild, id_=500):
        self.guild = guild
        self.id = id_
        self.sent = []  # (content, allowed_mentions)

    async def send(self, content, allowed_mentions=None):
        self.sent.append((content, allowed_mentions))


class _Message:
    def __init__(self, content, author, channel, id_=900):
        self.content = content
        self.author = author
        self.channel = channel
        self.id = id_
        self.webhook_id = None


OWNER = _Person(1, 'owner')
ALICE = _Person(42, 'alice', 'Alice A')
BOB = _Person(43, 'bob')
OTHER_ALICE = _Person(45, 'alicia', 'Alice A')
STRANGER = _Person(7, 'stranger')


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(cletus_requests, 'state_dir', lambda: self.tmp.name)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.dict(sys.modules, {'discord': FAKE_DISCORD})
        patch.start()
        self.addCleanup(patch.stop)
        # The outgoing privacy guard reads its denylist and fingerprint index; these tests are about the ping, so stub them.
        for patch in (mock.patch.object(outgoing_filter, '_terms', return_value=[]),
                      mock.patch.object(outgoing_filter, '_private_spans', return_value=[]),
                      mock.patch.object(outgoing_filter, 'private_topic_hit', return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)
        cletus_freeze_test_support.unfrozen(self)  # these tests are about the ping, not the freeze
        cletus_guard_test_support.hermetic_guard(self)

    def ping(self, content, author=OWNER, members=(ALICE, BOB)):
        channel = _Channel(_Server(list(members)))
        handled = asyncio.run(cletus_reply.handle_ping_command(_Message(content, author, channel), OWNER_ID))
        return handled, channel

    def filed(self):
        return cletus_requests.all_requests()


class ResolveMemberTests(unittest.TestCase):
    def resolve(self, query, members):
        return cletus_reply.resolve_member(None, _Server(members), query)

    def test_valid_id(self):
        self.assertEqual(self.resolve('42', [ALICE, BOB]), (ALICE, None))

    def test_valid_name_and_display_name_ignoring_case(self):
        self.assertEqual(self.resolve('ALICE', [ALICE, BOB]), (ALICE, None))
        self.assertEqual(self.resolve('alice a', [ALICE, BOB]), (ALICE, None))

    def test_no_match(self):
        self.assertEqual(self.resolve('zed', [ALICE, BOB]), (None, 'not_found'))
        self.assertEqual(self.resolve('99', [ALICE, BOB]), (None, 'not_found'))

    def test_ambiguous_match(self):
        self.assertEqual(self.resolve('Alice A', [ALICE, OTHER_ALICE]), (None, 'ambiguous'))


class ParsePingTests(unittest.TestCase):
    def test_member_and_text(self):
        self.assertEqual(cletus_reply.parse_ping('!ping alice come look at this'), ('alice', 'come look at this'))
        self.assertEqual(cletus_reply.parse_ping('  !PING 42'), ('42', ''))

    def test_not_a_ping(self):
        for text in ('hello', '!pingpong alice', 'please !ping alice', '', None):
            self.assertIsNone(cletus_reply.parse_ping(text), text)

    def test_bare_ping_names_nobody(self):
        self.assertEqual(cletus_reply.parse_ping('!ping'), ('', ''))


class OwnerPingTests(_Base):
    def test_pings_exactly_the_one_member_and_says_who(self):
        handled, channel = self.ping('!ping alice dinner is ready')
        self.assertTrue(handled)
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(ALICE.mention, content)
        self.assertIn('dinner is ready', content)
        self.assertEqual(am.users, [ALICE])
        self.assertFalse(am.everyone)
        self.assertFalse(am.roles)
        self.assertEqual(self.filed(), [])

    def test_by_id(self):
        _, channel = self.ping('!ping 43')
        self.assertEqual(channel.sent[0][1].users, [BOB])

    def test_text_cannot_widen_the_ping(self):
        _, channel = self.ping('!ping alice @everyone @here <@43>')
        self.assertEqual(channel.sent[0][1].users, [ALICE])
        self.assertFalse(channel.sent[0][1].everyone)

    def test_not_found_asks_owner_and_is_filed(self):
        handled, channel = self.ping('!ping zed')
        self.assertTrue(handled)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertEqual([r['words'] for r in self.filed()], ['!ping zed'])

    def test_ambiguous_lists_display_names_and_is_filed(self):
        handled, channel = self.ping('!ping alice', members=(_Person(1, 'alice', 'Ally'), _Person(2, 'Alice', 'Alicia')))
        content, am = channel.sent[0]
        self.assertIn('Ally, Alicia', content)
        self.assertEqual(am.users, [OWNER])
        self.assertEqual(len(self.filed()), 1)

    def test_bare_ping_is_filed_and_nobody_pinged(self):
        handled, channel = self.ping('!ping')
        self.assertTrue(handled)
        self.assertEqual(channel.sent, [])
        self.assertEqual(len(self.filed()), 1)


class NotOwnerTests(_Base):
    def test_other_member_is_refused_filed_and_nobody_pinged(self):
        handled, channel = self.ping('!ping alice hi', author=STRANGER)
        self.assertTrue(handled)
        self.assertEqual(channel.sent, [])
        record = self.filed()[0]
        self.assertEqual((record['asker_id'], record['channel_id'], record['id'], record['words']), ('7', '500', '900', '!ping alice hi'))
        self.assertEqual(record['asker'], 'member')

    def test_a_bot_is_ignored(self):
        handled, channel = self.ping('!ping alice', author=_Person(8, 'bot', bot=True))
        self.assertFalse(handled)
        self.assertEqual((channel.sent, self.filed()), ([], []))


class MakeHandlerTests(_Base):
    def run_reply(self, content, author=OWNER):
        channel = _Channel(_Server([ALICE, BOB]))
        generate = mock.AsyncMock(side_effect=AssertionError('the model must not answer a ping command'))
        handler = cletus_reply.make_handler(OWNER_ID, generate=generate, status=lambda: '')
        asyncio.run(handler.reply(_Message(content, author, channel)))
        return channel

    def test_reply_pings_before_the_model_path(self):
        channel = self.run_reply('!ping alice')
        self.assertEqual(channel.sent[0][1].users, [ALICE])

    def test_reply_passes_the_gateway_client(self):
        handler = cletus_reply.make_handler(OWNER_ID, status=lambda: '')
        handler.client = object()
        seen = []

        async def fake(client, channel, owner, query, text=''):
            seen.append(client)

        with mock.patch.object(cletus_reply, 'handle_ping_one_member', fake):
            asyncio.run(handler.reply(_Message('!ping alice', OWNER, _Channel(_Server([ALICE])))))
        self.assertIs(seen[0], handler.client)

    def test_non_owner_ping_in_reply_is_filed_without_a_model_call(self):
        self.run_reply('!ping alice', author=STRANGER)
        self.assertEqual(len(self.filed()), 1)


class GatewayTests(unittest.TestCase):
    def test_gateway_gives_the_handler_the_client_and_keeps_no_ping_default(self):
        try:
            import discord
        except ImportError:
            self.skipTest('discord.py is not installed')
        import discord_gateway
        gateway = discord_gateway.CletusGateway('123', '456', None)
        client = discord_gateway.build_discord_client(gateway)  # builds the object; never connects
        self.assertFalse(client.allowed_mentions.everyone)
        self.assertFalse(client.allowed_mentions.roles)
        self.assertFalse(client.allowed_mentions.users)

    def test_start_attaches_client_to_a_reply_handler(self):
        import discord_gateway
        handler = cletus_reply.make_handler(OWNER_ID, status=lambda: '')
        config = {'owner_user_id': OWNER_ID, 'channel_id': '123', 'opt_in_role_id': '', 'extra_channel_ids': [], 'token': 't'}
        fake_client = object()
        with mock.patch.object(discord_gateway.cdc, 'load', return_value=config), \
                mock.patch.object(discord_gateway, 'build_discord_client', return_value=fake_client), \
                mock.patch.object(discord_gateway, 'start_in_background', return_value=None):
            discord_gateway.start_discord_gateway(on_allowed_event=handler)
        self.assertIs(handler.client, fake_client)


if __name__ == '__main__':
    unittest.main()
