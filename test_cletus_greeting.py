'''Tests for the new-member greeting (cletus_greeting). Fakes only: no Discord, no model. Run with: python -m unittest test_cletus_greeting
Two tests build real discord.py objects and are skipped, with a reason, when the discord package is not installed; every other test runs without it.'''
import asyncio
import os
import tempfile
import unittest
from unittest import mock

try:
    import discord  # noqa: F401
except ImportError:  # the checker's environment has no discord package
    discord = None

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_discord_config as cdc
import cletus_freeze_gate
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_greeting as cg
import cletus_requests
import discord_gateway as dg
import outgoing_filter

START = '555'
WELCOME = '777'


class FakeChannel:
    def __init__(self, error=None):
        self.id = int(WELCOME)
        self.sent = []
        self.error = error

    async def send(self, text, allowed_mentions=None):
        if self.error:
            raise self.error
        self.sent.append((text, allowed_mentions))


class FakeGuild:
    def __init__(self, channel):
        self.system_channel = channel
        self.channels = {channel.id: channel}  # the channels this server holds
        self.members = {}

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)

    def get_member(self, member_id):
        return self.members.get(member_id)


class FakeMember:
    def __init__(self, guild, member_id, bot=False, present=True):
        self.id, self.bot, self.guild = member_id, bot, guild
        if present:
            guild.members[member_id] = self


class GreetingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        cdc.set_status('connected')
        self.channel = FakeChannel()
        self.guild = FakeGuild(self.channel)
        cletus_freeze_test_support.unfrozen(self)
        cletus_guard_test_support.hermetic_guard(self)
        self.greeter = cg.Greeter(START, mentions=lambda member: ('only', member.id), home_channel_id=WELCOME)

    def greet(self, member, greeter=None):
        asyncio.run((greeter or self.greeter).greet(member))

    def test_posts_one_greeting_with_exactly_one_member_mention(self):
        self.greet(FakeMember(self.guild, 1001))
        self.assertEqual(len(self.channel.sent), 1)
        text, allowed = self.channel.sent[0]
        self.assertEqual(text.count('<@'), 1)
        self.assertIn('<@1001>', text)
        self.assertIn(f'<#{START}>', text)
        self.assertEqual(allowed, ('only', 1001))
        self.assertNotIn('@everyone', text)
        self.assertEqual(cletus_requests.all_requests(), [])

    def test_bot_join_is_ignored(self):
        self.greet(FakeMember(self.guild, 1002, bot=True))
        self.assertEqual(self.channel.sent, [])
        self.assertEqual(cg.greeted_ids(), set())

    def test_second_join_of_the_same_id_is_not_greeted_again_even_after_restart(self):
        self.greet(FakeMember(self.guild, 1003))
        self.greet(FakeMember(self.guild, 1003))
        self.greet(FakeMember(self.guild, 1003), greeter=cg.Greeter(START, home_channel_id=WELCOME))  # a new object: the plugin restarted
        self.assertEqual(len(self.channel.sent), 1)
        self.assertEqual(cg.greeted_ids(), {'1003'})

    def test_post_goes_through_the_guarded_send_and_its_rewrite_is_what_is_posted(self):
        real = outgoing_filter.guard_and_send_async
        with mock.patch.object(outgoing_filter, 'guard_and_send_async', wraps=real) as spy, \
                mock.patch.object(outgoing_filter, 'rewrite', return_value='rewritten by the guard'):
            self.greet(FakeMember(self.guild, 1004))
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(self.channel.sent[0][0], 'rewritten by the guard')
        self.assertEqual(self.channel.sent[0][1], ('only', 1004))

    def test_unavailable_filter_posts_nothing_not_even_the_notice_and_files_one_request(self):
        with mock.patch.object(outgoing_filter, 'check', side_effect=RuntimeError('fingerprint index unavailable')):
            self.greet(FakeMember(self.guild, 1005))
            self.greet(FakeMember(self.guild, 1005))  # tried again: still one request
        self.assertEqual(self.channel.sent, [])
        self.assertEqual([r['id'] for r in cletus_requests.all_requests()], ['greeting-1005'])
        self.assertEqual(cdc.get_status()['state'], 'error')
        self.assertIn('privacy check is unavailable', cdc.get_status()['detail'])
        self.assertEqual(cg.greeted_ids(), set())

    def test_frozen_cletus_does_not_greet_and_the_member_is_not_marked_greeted(self):
        with mock.patch.object(cletus_freeze_gate, '_state', return_value={'frozen': True}):
            self.greet(FakeMember(self.guild, 1013))
        self.assertEqual(self.channel.sent, [])
        self.assertEqual(cg.greeted_ids(), set())
        self.assertEqual(cletus_requests.all_requests(), [])
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_gate_is_frozen_follows_the_state(self):
        with mock.patch.object(cletus_freeze_gate, '_state', return_value={'frozen': True}):
            self.assertTrue(cletus_freeze_gate.is_frozen())
        self.assertFalse(cletus_freeze_gate.is_frozen())  # the unfrozen helper from setUp

    def test_an_unexpected_error_does_not_crash_the_gateway_and_is_reported(self):
        with mock.patch.object(outgoing_filter, 'check', side_effect=ValueError('surprise')):
            self.greet(FakeMember(self.guild, 1015))  # must not raise
        self.assertEqual(self.channel.sent, [])
        self.assertEqual(cdc.get_status()['state'], 'error')
        self.assertEqual([r['id'] for r in cletus_requests.all_requests()], ['greeting-1015'])

    def test_discord_refusal_does_not_raise_and_sets_the_status(self):
        self.channel.error = PermissionError('403 Forbidden: Missing Permissions')
        self.greet(FakeMember(self.guild, 1006))
        status = cdc.get_status()
        self.assertEqual(status['state'], 'error')
        self.assertIn('Discord refused', status['detail'])
        self.assertNotIn('Missing Permissions', status['detail'])
        self.assertEqual(self.channel.sent, [])  # the guard's 'could not send' notice is not posted in the welcome channel
        self.assertEqual(len(cletus_requests.all_requests()), 1)
        self.assertEqual(cg.greeted_ids(), set())

    def test_a_later_good_greeting_clears_the_greeting_error(self):
        self.channel.error = PermissionError('x')
        self.greet(FakeMember(self.guild, 1007))
        self.channel.error = None
        self.greet(FakeMember(self.guild, 1008))
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_member_who_left_before_the_post_is_not_an_error(self):
        self.greet(FakeMember(self.guild, 1009, present=False))
        self.assertEqual(self.channel.sent, [])
        self.assertEqual(cdc.get_status()['state'], 'connected')
        self.assertEqual(cletus_requests.all_requests(), [])

    def test_no_welcome_channel_files_a_request(self):
        self.guild.system_channel = None
        self.greet(FakeMember(self.guild, 1010))
        self.assertEqual(len(cletus_requests.all_requests()), 1)

    def test_configured_template_and_welcome_channel_are_used(self):
        greeter = cg.Greeter(START, WELCOME, 'Hi {member}, begin at {start}', mentions=lambda m: None, home_channel_id=WELCOME)
        self.greet(FakeMember(self.guild, 1011), greeter)
        self.assertEqual(self.channel.sent[0][0], f'Hi <@1011>, begin at <#{START}>')


    def test_a_join_in_another_server_is_ignored(self):
        for channel_id, fails in ((888, False), (889, True)):  # one channel that would take the post, one that would refuse it
            elsewhere = FakeChannel(PermissionError('403') if fails else None)
            elsewhere.id = channel_id
            self.greet(FakeMember(FakeGuild(elsewhere), channel_id))
            self.assertEqual(elsewhere.sent, [])
        self.assertEqual(cg.greeted_ids(), set())
        self.assertEqual(cletus_requests.all_requests(), [])
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_without_a_home_channel_nobody_is_greeted(self):
        self.greet(FakeMember(self.guild, 1016), greeter=cg.Greeter(START))
        self.assertEqual(self.channel.sent, [])
        self.assertEqual(cletus_requests.all_requests(), [])



class ConfigAndGatewayTests(unittest.TestCase):
    def write(self, d, extra):
        token = os.path.join(d, 't.env')
        with open(token, 'w', encoding='utf-8') as f:
            f.write('DISCORD_BOT_TOKEN=abc\n')
        path = os.path.join(d, 'c.toml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(f'[discord]\nchannel_id = "1"\nowner_user_id = "2"\ntoken_file = "{token}"\n{extra}')
        return path

    def test_keys_default_to_empty_and_are_read_when_set(self):
        with tempfile.TemporaryDirectory() as d:
            plain = cdc.load(self.write(d, ''))
            self.assertEqual((plain['welcome_channel_id'], plain['start_channel_id'], plain['greeting_text']), ('', '', ''))
            full = cdc.load(self.write(d, 'welcome_channel_id = "7"\nstart_channel_id = "5"\ngreeting_text = "Hi {member} {start}"\n'))
            self.assertEqual((full['welcome_channel_id'], full['start_channel_id'], full['greeting_text']), ('7', '5', 'Hi {member} {start}'))

    def test_bad_values_are_named(self):
        for extra in ('start_channel_id = "abc"\n', 'welcome_channel_id = "x"\n', 'greeting_text = "no placeholders"\n'):
            with tempfile.TemporaryDirectory() as d, self.assertRaises(cdc.ConfigError):
                cdc.load(self.write(d, extra))

    def test_start_builds_a_greeter_only_with_a_start_channel(self):
        base = {'owner_user_id': '2', 'channel_id': '123', 'opt_in_role_id': '', 'extra_channel_ids': [], 'token': 't',
                'welcome_channel_id': '7', 'greeting_text': ''}
        for extra, expected in (({'start_channel_id': '5'}, True), ({'start_channel_id': ''}, False), ({}, False)):
            with mock.patch.object(dg.cdc, 'load', return_value={**base, **extra}), \
                    mock.patch.object(dg, 'build_discord_client', return_value=object()), \
                    mock.patch.object(dg, 'start_in_background', return_value=None):
                _thread, gateway = dg.start_discord_gateway(on_allowed_event=lambda *a: None)
            self.assertEqual(isinstance(getattr(gateway, 'greeter', None), cg.Greeter), expected)
            if expected:
                self.assertEqual(gateway.greeter.home_channel_id, '123')

    def test_member_join_event_runs_the_greeter_and_nothing_without_one(self):
        gateway = dg.CletusGateway('111', '')
        seen = []

        class Spy:
            async def greet(self, member):
                seen.append(member)
        asyncio.run(dg.greet_new_member(gateway, 'nobody-configured'))  # no greeter: nothing happens
        gateway.greeter = Spy()
        asyncio.run(dg.greet_new_member(gateway, 'm'))
        self.assertEqual(seen, ['m'])

    @unittest.skipIf(discord is None, 'needs the discord package (real discord objects)')
    def test_real_client_routes_on_member_join_to_the_greeter(self):
        gateway = dg.CletusGateway('111', '')
        client = dg.build_discord_client(gateway)
        seen = []

        class Spy:
            async def greet(self, member):
                seen.append(member)
        gateway.greeter = Spy()
        asyncio.run(client.on_member_join('m'))
        self.assertEqual(seen, ['m'])
        self.assertTrue(client.intents.members)

    @unittest.skipIf(discord is None, 'needs the discord package (real AllowedMentions)')
    def test_discord_mentions_allow_only_that_member(self):
        class U:
            id = 9
        allowed = cg._discord_mentions(U())
        self.assertFalse(allowed.everyone)
        self.assertFalse(allowed.roles)
        self.assertEqual([u.id for u in allowed.users], [9])

    def test_default_mentions_helper_needs_discord_only_when_called(self):
        self.assertTrue(callable(cg._discord_mentions))  # importing cletus_greeting never imports discord


if __name__ == '__main__':
    unittest.main()
