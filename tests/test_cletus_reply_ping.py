import asyncio
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_snapshot  # noqa: E402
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
    def __init__(self, id_, name, bot=False):
        self.id = id_
        self.name = name
        self.display_name = name
        self.bot = bot
        self.mention = f'<@{id_}>'


class _Server:
    def __init__(self, members):
        self.members = members


class _FakeChannel:
    def __init__(self, guild):
        self.guild = guild
        self.sent = []  # list of (content, allowed_mentions)

    async def send(self, content, allowed_mentions=None):
        self.sent.append((content, allowed_mentions))


class _Message:
    def __init__(self, content, author, channel, id_=900):
        self.content = content
        self.author = author
        self.channel = channel
        self.id = id_
        self.webhook_id = None


class _RecordingClient:
    '''Stands in for the Discord client; records nothing the handler needs, and reaches nothing.'''

    def __init__(self):
        self.calls = []


OWNER_ID = '1'
OWNER = _Obj(1, 'owner')
MEMBER = _Obj(42, 'alice')
STRANGER = _Obj(7, 'stranger')
BOT = _Obj(2, 'botty', bot=True)


def _run_command(content, author=OWNER, resolve_result=(MEMBER, None)):
    '''Drive handle_ping_command with recording fakes only. Returns (handled, channel, file_request stub, message).'''
    channel = _FakeChannel(guild=_Server([MEMBER]))
    message = _Message(content, author, channel)
    client = _RecordingClient()
    fake_resolve = mock.Mock(return_value=resolve_result)
    file_request = mock.Mock(name='file_request')
    attachments = mock.AsyncMock(return_value=[])
    with mock.patch.dict(sys.modules, {'discord': FAKE_DISCORD}), \
            mock.patch.object(cletus_reply, 'resolve_member', fake_resolve), \
            mock.patch.object(cletus_snapshot, 'file_request', file_request), \
            mock.patch.object(cletus_snapshot, 'attachments', attachments), \
            mock.patch.object(outgoing_filter, '_terms', return_value=[]), \
            mock.patch.object(outgoing_filter, '_private_spans', return_value=[]), \
            mock.patch.object(outgoing_filter, 'private_topic_hit', return_value=False):
        handled = asyncio.run(cletus_reply.handle_ping_command(message, OWNER_ID, client))
    return handled, channel, file_request, message


class HandlePingCommandTests(unittest.TestCase):

    def test_owner_human_ping_posts_and_is_not_dropped(self):
        handled, channel, file_request, _ = _run_command('!ping alice')
        self.assertIs(handled, True)
        self.assertEqual(len(channel.sent), 1)
        self.assertEqual(channel.sent[0][0], 'Pinging <@42>')
        self.assertEqual(file_request.call_args_list, [])

    def test_owner_bare_ping_posts_exact_text(self):
        handled, channel, _, _ = _run_command('!ping alice')
        self.assertIs(handled, True)
        self.assertEqual([content for content, _ in channel.sent], ['Pinging <@42>'])

    def test_owner_ping_with_text_posts_exact_text(self):
        handled, channel, _, _ = _run_command('!ping alice hello there')
        self.assertIs(handled, True)
        self.assertEqual([content for content, _ in channel.sent], ['Pinging <@42>: hello there'])

    def test_owner_ping_allowed_mentions_are_exact(self):
        _, channel, _, _ = _run_command('!ping alice')
        self.assertEqual(len(channel.sent), 1)
        am = channel.sent[0][1]
        self.assertEqual((am.everyone, am.roles, am.users), (False, False, [MEMBER]))

    def test_non_owner_ping_is_refused_and_filed_exactly(self):
        handled, channel, file_request, message = _run_command('!ping alice', author=STRANGER)
        self.assertIs(handled, True)
        self.assertEqual(channel.sent, [])
        self.assertEqual(file_request.call_args_list, [mock.call(message, '!ping alice', files=[], asker='member')])

    def test_no_member_named_is_refused_and_filed_exactly(self):
        handled, channel, file_request, message = _run_command('!ping')
        self.assertIs(handled, True)
        self.assertEqual(channel.sent, [])
        self.assertEqual(file_request.call_args_list, [mock.call(message, '!ping', files=[], asker='owner')])

    def test_not_found_asks_owner_and_files_exactly(self):
        handled, channel, file_request, message = _run_command('!ping nobody', resolve_result=(None, 'not_found'))
        self.assertIs(handled, True)
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertNotIn(MEMBER.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertEqual(file_request.call_args_list, [mock.call(message, '!ping nobody', files=[], asker='owner')])

    def test_ambiguous_asks_owner_and_files_exactly(self):
        handled, channel, file_request, message = _run_command('!ping alice', resolve_result=(None, 'ambiguous'))
        self.assertIs(handled, True)
        self.assertEqual(len(channel.sent), 1)
        content, am = channel.sent[0]
        self.assertIn(OWNER.mention, content)
        self.assertNotIn(MEMBER.mention, content)
        self.assertEqual(am.users, [OWNER])
        self.assertEqual(file_request.call_args_list, [mock.call(message, '!ping alice', files=[], asker='owner')])

    def test_bot_author_short_circuits_and_files_nothing(self):
        handled, channel, file_request, _ = _run_command('!ping alice', author=BOT)
        self.assertIs(handled, False)
        self.assertEqual(channel.sent, [])
        self.assertEqual(file_request.call_args_list, [])

    def test_no_path_enables_everyone_or_here(self):
        for result in [(MEMBER, None), (None, 'not_found'), (None, 'ambiguous')]:
            _, channel, _, _ = _run_command('!ping alice', resolve_result=result)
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
