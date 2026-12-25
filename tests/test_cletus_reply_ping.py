import asyncio
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import outgoing_filter  # noqa: E402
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
    def __init__(self, id_, name):
        self.id = id_
        self.name = name
        self.mention = f'<@{id_}>'


class _FakeChannel:
    def __init__(self, guild):
        self.guild = guild
        self.sent = []  # list of (content, allowed_mentions)

    async def send(self, content, allowed_mentions=None):
        self.sent.append((content, allowed_mentions))


OWNER = _Obj(1, 'owner')
MEMBER = _Obj(42, 'alice')


def _run(result):
    channel = _FakeChannel(guild=object())
    fake_resolve = mock.Mock(return_value=result)
    with mock.patch.dict(sys.modules, {'discord': FAKE_DISCORD}), \
            mock.patch.object(cletus_reply, 'resolve_member', fake_resolve), \
            mock.patch.object(outgoing_filter, '_terms', return_value=[]), \
            mock.patch.object(outgoing_filter, '_private_spans', return_value=[]), \
            mock.patch.object(outgoing_filter, 'private_topic_hit', return_value=False):
        asyncio.run(cletus_reply.handle_ping_one_member(object(), channel, OWNER, 'alice'))
    return channel


def _all_mentions(channel):
    return [am for _, am in channel.sent]


class HandlePingOneMemberTests(unittest.TestCase):

    def test_success_pings_only_the_member(self):
        channel = _run((MEMBER, None))
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn('Pinging', content)
        self.assertIn(MEMBER.mention, content)
        self.assertEqual(am.users, [MEMBER])
        self.assertFalse(am.everyone)

    def test_not_found_asks_owner_and_pings_no_member(self):
        channel = _run((None, 'not_found'))
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertNotIn(MEMBER.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertNotIn(MEMBER, am.users)

    def test_ambiguous_asks_owner_and_pings_no_member(self):
        channel = _run((None, 'ambiguous'))
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertNotIn(MEMBER.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertNotIn(MEMBER, am.users)

    def test_no_path_enables_everyone_or_here(self):
        for result in [(MEMBER, None), (None, 'not_found'), (None, 'ambiguous')]:
            channel = _run(result)
            for content, am in channel.sent:
                self.assertFalse(am.everyone)
                self.assertNotIn('@everyone', content)
                self.assertNotIn('@here', content)


FAKE_ID = '9' * 18  # a fake id built at runtime


class _SendChannel:
    def __init__(self):
        self.sent = []

    async def send(self, content, **kwargs):
        self.sent.append(content)


class _ReplyMessage:
    def __init__(self):
        self.channel = _SendChannel()

    def to_reference(self, fail_if_not_exists=False):
        return None


def _send_model_reply(reply):
    '''Send a model reply through the real sender (_ChannelPoster.release_reply); return what the channel received.'''
    message = _ReplyMessage()
    with mock.patch.dict(sys.modules, {'discord': FAKE_DISCORD}), \
            mock.patch.object(outgoing_filter, '_terms', return_value=[]), \
            mock.patch.object(outgoing_filter, '_private_spans', return_value=[]), \
            mock.patch.object(outgoing_filter, 'private_topic_hit', return_value=False):
        asyncio.run(cletus_reply._ChannelPoster(message).release_reply({'text': reply}))
    return message.channel.sent


class ModelReplyMentionTests(unittest.TestCase):

    def test_model_written_user_mention_is_not_sent(self):
        sent = _send_model_reply('<@' + FAKE_ID + '> I don\'t know what "it" refers to')
        self.assertEqual(len(sent), 1)
        self.assertNotIn('<@' + FAKE_ID + '>', sent[0])
        self.assertIn('I don\'t know what "it" refers to', sent[0])

    def test_everyone_and_here_are_not_sent(self):
        sent = _send_model_reply('Ask @everyone or @here about it')
        self.assertEqual(len(sent), 1)
        self.assertNotIn('@everyone', sent[0])
        self.assertNotIn('@here', sent[0])

    def test_reply_without_mention_is_sent_unchanged(self):
        text = 'Plain reply, no mention.'
        self.assertEqual(_send_model_reply(text), [text])


if __name__ == '__main__':
    unittest.main()
