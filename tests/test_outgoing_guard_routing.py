'''Routing of the Discord sends in cletus_reply through outgoing_filter.guard_and_send_async.
Offline: discord is stubbed, the channel and messages are fakes, the denylist is a temp file, and no model is called.
Run: python3 -m unittest tests.test_outgoing_guard_routing'''
import asyncio
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_freeze_test_support  # noqa: E402,F401
import cletus_reply  # noqa: E402
import outgoing_filter as of  # noqa: E402

CLIENT = 'Zzyzx Fixture Co'
TOPIC = 'blue heron project'
PRIVATE_LINE = 'That is not something I can talk about.'
SECRET = 'AKIA' + 'ABCDEFGHIJKLMNOP'
KEYS_PATH = '/srv/x/' + 'keys.pem'
FORBIDDEN = (SECRET, CLIENT, KEYS_PATH)


class _FakeAllowedMentions:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


FAKE_DISCORD = types.ModuleType('discord')
FAKE_DISCORD.AllowedMentions = _FakeAllowedMentions


class FakeChannel:
    '''Records every send. With fail_first, the first send raises and the rest succeed.'''

    def __init__(self, fail_first=False):
        self.sent = []
        self.fail_first = fail_first
        self.guild = types.SimpleNamespace(id=1)

    async def send(self, content=None, **kwargs):
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError('discord unavailable (test)')
        self.sent.append(content)
        return types.SimpleNamespace(id=len(self.sent))


class FakeMessage:
    def __init__(self, channel):
        self.channel = channel

    def to_reference(self, fail_if_not_exists=True):
        return 'REF'


REAL_GUARD = getattr(of, 'guard_and_send_async', None)


class GuardRoutingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.denylist = d / 'denylist.json'
        self.denylist.write_text(json.dumps({
            'names': [CLIENT],
            'client_keywords': [],
            'private_topic_keywords': [TOPIC],
            'private_line': PRIVATE_LINE,
        }), encoding='utf-8')
        self.notify = mock.Mock()
        spy_patch = mock.patch.object(of, 'guard_and_send_async', create=True, wraps=REAL_GUARD)
        patches = [
            mock.patch.object(of, 'DENYLIST_PATH', str(self.denylist)),
            mock.patch.object(of, 'LOG_PATH', str(d / 'log.jsonl')),
            mock.patch.object(of, 'ATTRIBUTION_INDEX', str(d / 'none.json')),
            mock.patch.object(of, '_private_spans', return_value=[]),
            mock.patch.dict(sys.modules, {'discord': FAKE_DISCORD}),
            mock.patch.object(cletus_reply, '_log_guard_unavailable', self.notify),
            spy_patch,
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.spy = getattr(of, 'guard_and_send_async')

    def test_answer_goes_through_guard(self):
        ch = FakeChannel()
        asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Hello there.'))
        self.assertEqual(self.spy.call_count, 1)
        self.assertEqual(ch.sent, ['Hello there.'])

    def test_release_reply_routes_every_part_through_guard(self):
        ch = FakeChannel()
        draft = {'text': 'x' * (cletus_reply.MESSAGE_LIMIT + 5)}
        asyncio.run(cletus_reply._ChannelPoster(FakeMessage(ch)).release_reply(draft))
        self.assertEqual(self.spy.call_count, 2)
        self.assertEqual(len(ch.sent), 2)

    def test_ping_ask_goes_through_guard(self):
        ch = FakeChannel()
        owner = types.SimpleNamespace(mention='<@1>')
        with mock.patch.object(cletus_reply, 'resolve_member', return_value=(None, 'not_found')):
            asyncio.run(cletus_reply.handle_ping_one_member(None, ch, owner, 'nobody'))
        self.assertEqual(self.spy.call_count, 1)
        self.assertEqual(ch.sent, ['<@1> I could not pick one member for that. Who do you mean?'])

    def test_ping_found_goes_through_guard(self):
        ch = FakeChannel()
        owner = types.SimpleNamespace(mention='<@1>')
        member = types.SimpleNamespace(mention='<@2>')
        with mock.patch.object(cletus_reply, 'resolve_member', return_value=(member, None)):
            asyncio.run(cletus_reply.handle_ping_one_member(None, ch, owner, 'someone'))
        self.assertEqual(self.spy.call_count, 1)
        self.assertEqual(ch.sent, ['Pinging <@2>'])

    def test_privacy_check_unavailable_posts_only_the_fixed_notice_and_tells_owner_once(self):
        ch = FakeChannel()
        with mock.patch.object(of, '_private_spans', side_effect=RuntimeError('fingerprint index unavailable (test)')):
            result = asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Hello there.'))
        self.assertIsNone(result)
        self.assertEqual(ch.sent, [of.UNAVAILABLE_NOTICE])
        self.assertEqual(self.notify.call_count, 1)

    def test_missing_or_non_list_private_topic_keywords_posts_only_the_notice(self):
        for bad in ({'names': [], 'client_keywords': [], 'private_line': PRIVATE_LINE},
                    {'names': [], 'client_keywords': [], 'private_topic_keywords': 'x', 'private_line': PRIVATE_LINE}):
            self.denylist.write_text(json.dumps(bad), encoding='utf-8')
            of._cache.clear()
            ch = FakeChannel()
            self.notify.reset_mock()
            asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Hello there.'))
            self.assertEqual(ch.sent, [of.UNAVAILABLE_NOTICE])
            self.assertEqual(self.notify.call_count, 1)

    def test_a_listed_word_in_a_status_quote_is_not_kept_but_allowed_text_is_let_through(self):
        ch = FakeChannel()
        with mock.patch.object(of, '_private_spans', side_effect=lambda t: [of.Span(0, len(t), 'private_code')]):
            asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Busy lanes: 1', allowed='Busy lanes: 1'))
        self.assertEqual(ch.sent, ['Busy lanes: 1'])

    def test_profile_publish_reply_goes_through_guard_when_the_poster_does_not(self):
        import cletus_community_profile as ccp
        import outreach_posting as op
        client = op.FakeDiscordClient()
        profile = ccp.CletusCommunityProfile(owner_id='1', outreach_poster=op.OutreachPoster(client, channel_id='9'), model_client=None)
        asyncio.run(profile._publish_reply({'text': 'Here %s for %s at %s' % (SECRET, CLIENT, KEYS_PATH), 'thread_id': 't'}, {}))
        self.assertEqual(self.spy.call_count, 1)
        self.assertEqual(len(client.sent_messages), 1)
        for bad in FORBIDDEN:
            self.assertNotIn(bad, client.sent_messages[0]["content"])
        asyncio.run(profile._publish_reply({'text': 'Tell me about the ' + TOPIC, 'thread_id': 't'}, {}))
        self.assertIn(PRIVATE_LINE, client.sent_messages[1]["content"])

    def test_private_topic_sends_only_private_line(self):
        ch = FakeChannel()
        asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Tell me about the ' + TOPIC + ' please.'))
        self.assertEqual(ch.sent, [PRIVATE_LINE])

    def test_planted_secret_client_and_path_are_not_sent(self):
        ch = FakeChannel()
        asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Here %s for %s at %s' % (SECRET, CLIENT, KEYS_PATH)))
        self.assertEqual(len(ch.sent), 1)
        for bad in FORBIDDEN:
            self.assertNotIn(bad, ch.sent[0])

    def test_failed_send_sends_fixed_notice(self):
        ch = FakeChannel(fail_first=True)
        asyncio.run(cletus_reply._answer(FakeMessage(ch), 'Hello there.'))
        self.assertEqual(ch.sent, [of.SEND_FAILED_NOTICE])


if __name__ == '__main__':
    unittest.main()
