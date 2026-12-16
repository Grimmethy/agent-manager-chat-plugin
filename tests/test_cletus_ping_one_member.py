import asyncio
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cletus_reply  # noqa: E402


class _FakeAllowedMentions:
    '''Stands in for discord.AllowedMentions; keeps the constructor kwargs.'''

    def __init__(self, **kwargs):
        self.everyone = kwargs.get('everyone', False)
        self.roles = kwargs.get('roles', False)
        self.users = kwargs.get('users', [])


FAKE_DISCORD = types.ModuleType('discord')
FAKE_DISCORD.AllowedMentions = _FakeAllowedMentions


class _Obj:
    def __init__(self, id_, name, display_name=None):
        self.id = id_
        self.name = name
        self.display_name = display_name or name
        self.mention = f'<@{id_}>'


class _FakeChannel:
    def __init__(self, guild):
        self.guild = guild
        self.sent = []  # list of (content, allowed_mentions)

    async def send(self, content, allowed_mentions=None):
        self.sent.append((content, allowed_mentions))


OWNER = _Obj(1, 'owner')
MEMBER_ALICE = _Obj(42, 'alice')
MEMBER_BOB = _Obj(43, 'bob')
MEMBER_CHARLIE = _Obj(44, 'charlie')


def _make_server(members):
    '''Create a fake server with the given members.'''
    server = mock.Mock()
    server.members = members
    return server


def _run_resolve(query, members):
    '''Run resolve_member with a fake server and return (member, error).'''
    server = _make_server(members)
    return cletus_reply.resolve_member(None, server, query)


def _run_handle(query, result):
    '''Run handle_ping_one_member with mocked resolve_member and return the channel.'''
    channel = _FakeChannel(guild=object())
    with mock.patch.dict(sys.modules, {'discord': FAKE_DISCORD}), \
            mock.patch.object(cletus_reply, 'resolve_member', return_value=result):
        asyncio.run(cletus_reply.handle_ping_one_member(None, channel, OWNER, query))
    return channel


class ResolveMemberTests(unittest.TestCase):

    def test_valid_id(self):
        member, error = _run_resolve('42', [MEMBER_ALICE, MEMBER_BOB])
        self.assertIsNone(error)
        self.assertEqual(member, MEMBER_ALICE)

    def test_valid_name(self):
        member, error = _run_resolve('alice', [MEMBER_ALICE, MEMBER_BOB])
        self.assertIsNone(error)
        self.assertEqual(member, MEMBER_ALICE)

    def test_valid_display_name(self):
        charlie_with_dn = _Obj(44, 'charlie', display_name='Charlie Display')
        member, error = _run_resolve('Charlie Display', [charlie_with_dn, MEMBER_BOB])
        self.assertIsNone(error)
        self.assertEqual(member, charlie_with_dn)

    def test_no_match(self):
        member, error = _run_resolve('zzzzzzz', [MEMBER_ALICE, MEMBER_BOB])
        self.assertEqual(error, 'not_found')
        self.assertIsNone(member)

    def test_ambiguous_match(self):
        member, error = _run_resolve('alice', [MEMBER_ALICE, _Obj(45, 'alice')])
        self.assertEqual(error, 'ambiguous')
        self.assertIsNone(member)

    def test_case_insensitive(self):
        member, error = _run_resolve('ALICE', [MEMBER_ALICE, MEMBER_BOB])
        self.assertIsNone(error)
        self.assertEqual(member, MEMBER_ALICE)


class HandlePingOneMemberTests(unittest.TestCase):

    def test_success_pings_only_the_member(self):
        channel = _run_handle('alice', (MEMBER_ALICE, None))
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn('Pinging', content)
        self.assertIn(MEMBER_ALICE.mention, content)
        self.assertEqual(am.users, [MEMBER_ALICE])
        self.assertFalse(am.everyone)
        self.assertFalse(am.roles)

    def test_not_found_asks_owner(self):
        channel = _run_handle('zzzzzzz', (None, 'not_found'))
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertNotIn(MEMBER_ALICE.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertFalse(am.everyone)

    def test_ambiguous_asks_owner(self):
        channel = _run_handle('alice', (None, 'ambiguous'))
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertNotIn(MEMBER_ALICE.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertFalse(am.everyone)

    def test_no_path_enables_everyone_or_here(self):
        for result in [(MEMBER_ALICE, None), (None, 'not_found'), (None, 'ambiguous')]:
            channel = _run_handle('alice', result)
            for content, am in channel.sent:
                self.assertFalse(am.everyone, f'everyone should be False for {result}')
                self.assertFalse(am.roles, f'roles should be False for {result}')
                self.assertNotIn('@everyone', content)
                self.assertNotIn('@here', content)


if __name__ == '__main__':
    unittest.main()
