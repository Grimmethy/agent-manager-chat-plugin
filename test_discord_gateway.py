'''Tests for the Cletus Discord gateway (FF-2). Run with: python -m unittest test_discord_gateway'''
import asyncio
import os
import socket
import tempfile
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_community_profile as ccp
import cletus_discord_config as cdc
import discord_gateway as dg

CHANNEL = '111'


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, 'socket', side_effect=RuntimeError('network use in test'))
        patcher.start()
        self.addCleanup(patcher.stop)


class FakeRole:
    def __init__(self, role_id):
        self.id = role_id


class FakeMember:
    def __init__(self):
        self.added = []
        self.removed = []

    async def add_roles(self, role):
        self.added.append(role.id)

    async def remove_roles(self, role):
        self.removed.append(role.id)


class FakeDiscordClient:
    '''Stand-in for the discord.py Client surface the gateway uses. No network.'''
    def __init__(self):
        self.started_with = None

    async def start(self, token):
        self.started_with = token


class ConfigTests(NoNetworkTestCase):
    TOKEN = 'tok-' + 'abc123'

    def write(self, d, **values):
        token_file = os.path.join(d, 'token.env')
        with open(token_file, 'w', encoding='utf-8') as f:
            f.write(f'OTHER=1\nDISCORD_BOT_TOKEN="{self.TOKEN}"\n')
        settings = {'channel_id': CHANNEL, 'owner_user_id': '222', 'token_file': token_file, **values}
        path = os.path.join(d, 'config.toml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('[discord]\n' + ''.join(f'{k} = "{v}"\n' for k, v in settings.items()))
        return path

    def test_full_config_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            config = cdc.load(self.write(d))
        self.assertEqual((config['channel_id'], config['owner_user_id'], config['token']), (CHANNEL, '222', self.TOKEN))
        self.assertEqual(config['opt_in_role_id'], '')

    def test_each_missing_value_is_named_in_error_and_status(self):
        for name in ('channel_id', 'owner_user_id', 'token_file'):
            with tempfile.TemporaryDirectory() as d:
                path = self.write(d, **{name: ''})
                with self.assertRaisesRegex(RuntimeError, name):
                    dg.start_discord_gateway(path)
            self.assertEqual(cdc.get_status()['state'], 'off')
            self.assertIn(name, cdc.get_status()['detail'])

    def test_missing_file_and_non_numeric_id_and_missing_token_key(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(cdc.ConfigError, 'is missing'):
                cdc.load(os.path.join(d, 'nope.toml'))
            with self.assertRaisesRegex(cdc.ConfigError, 'numeric'):
                cdc.load(self.write(d, owner_user_id='someone'))
            with self.assertRaisesRegex(cdc.ConfigError, 'NO_SUCH_KEY'):
                cdc.load(self.write(d, token_key='NO_SUCH_KEY'))


class ConnectionTests(unittest.TestCase):
    '''These run an event loop, which needs a local socket pair, so the no-network guard does not apply. The client is fake.'''

    TOKEN = ConfigTests.TOKEN
    write = ConfigTests.write

    def test_gateway_starts_with_the_configured_channel_and_fake_client(self):
        fake = FakeDiscordClient()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(dg, 'build_discord_client', return_value=fake), \
                mock.patch.dict(ccp.PLACE):
            thread, gateway = dg.start_discord_gateway(self.write(d))
            thread.join(timeout=5)
            self.assertEqual(ccp.PLACE['channel_id'], CHANNEL)
        self.assertEqual(fake.started_with, self.TOKEN)
        self.assertEqual(gateway.owner_user_id, '222')
        self.assertEqual(gateway.on_allowed_event.__name__, 'on_event')

    def test_rejected_token_shows_in_status_and_never_in_a_log_line(self):
        token = self.TOKEN

        class LoginFailure(Exception):
            pass

        class Rejecting(FakeDiscordClient):
            async def start(self, given):
                raise LoginFailure(f'bad token {token}')

        with self.assertLogs('discord_gateway', level='ERROR') as logs:
            dg.start_in_background(Rejecting(), token).join(timeout=5)
        self.assertNotIn(token, '\n'.join(logs.output))
        self.assertEqual(cdc.get_status()['detail'], 'Discord rejected the token')
        self.assertNotIn(token, str(cdc.get_status()))


class PlaceholderTests(NoNetworkTestCase):
    def test_placeholder_channel_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, 'placeholder'):
            dg.CletusGateway('OWNER_SET_CHANNEL_ID', '9')

    def test_real_channel_id_is_accepted(self):
        dg.CletusGateway(CHANNEL, '9')


class RoutingTests(NoNetworkTestCase):
    def setUp(self):
        super().setUp()
        self.seen = []
        self.gw = dg.CletusGateway(CHANNEL, '9', on_allowed_event=lambda kind, payload: self.seen.append(kind))

    def test_event_outside_allowlist_is_ignored_and_counted(self):
        self.assertFalse(self.gw.handle_event('message', '222', None))
        self.assertEqual(self.gw.ignored_count, 1)
        self.assertEqual(self.seen, [])

    def test_thread_of_another_channel_is_ignored(self):
        self.assertFalse(self.gw.handle_event('message', '333', '444'))
        self.assertEqual(self.gw.ignored_count, 1)

    def test_extra_channels_and_their_forum_posts_are_handled(self):
        gw = dg.CletusGateway(CHANNEL, '9', on_allowed_event=lambda kind, payload: self.seen.append(kind), extra_channel_ids=['700', '800'])
        self.assertTrue(gw.handle_event('message', '700', None))
        self.assertTrue(gw.handle_event('message', '901', '800'))
        self.assertFalse(gw.handle_event('message', '902', '999'))
        self.assertEqual((gw.handled_count, gw.ignored_count), (2, 1))

    def test_channel_and_thread_events_are_handled(self):
        self.assertTrue(self.gw.handle_event('message', CHANNEL, None))
        self.assertTrue(self.gw.handle_event('message', '333', CHANNEL))
        self.assertEqual(self.gw.handled_count, 2)
        self.assertEqual(self.seen, ['message', 'message'])


class PrivilegedIntentWordingTests(NoNetworkTestCase):
    class PrivilegedIntentsRequired(Exception):
        pass

    def test_privileged_refusal_names_both_intents(self):
        text = dg.describe_failure(self.PrivilegedIntentsRequired(0))
        self.assertIn('Server Members', text)
        self.assertIn('Message Content', text)
        self.assertNotIn('Message Content Intent is off', text)

    def test_non_privileged_failure_keeps_its_text(self):
        class LoginFailure(Exception):
            pass
        self.assertEqual(dg.describe_failure(LoginFailure('x')), 'Discord rejected the token')

    def test_unknown_failure_keeps_its_text(self):
        self.assertEqual(dg.describe_failure(ValueError('x')), 'connection stopped (ValueError)')


class IntentTests(unittest.TestCase):
    def test_only_required_intents(self):
        self.assertEqual(dg.REQUIRED_INTENTS, ('guilds', 'guild_messages', 'guild_reactions', 'message_content', 'members'))


class RoleTests(unittest.TestCase):
    def test_opt_in_role_can_be_added_and_removed(self):
        gw = dg.CletusGateway(CHANNEL, '9')
        member = FakeMember()
        asyncio.run(gw.set_opt_in_role(member, FakeRole('9'), add=True))
        asyncio.run(gw.set_opt_in_role(member, FakeRole('9'), add=False))
        self.assertEqual(member.added, ['9'])
        self.assertEqual(member.removed, ['9'])

    def test_other_role_is_refused(self):
        gw = dg.CletusGateway(CHANNEL, '9')
        member = FakeMember()
        with self.assertRaises(PermissionError):
            asyncio.run(gw.set_opt_in_role(member, FakeRole('5'), add=True))
        self.assertEqual(member.added, [])


class DisconnectTests(NoNetworkTestCase):
    def test_disconnect_is_logged(self):
        gw = dg.CletusGateway(CHANNEL, '9')
        with self.assertLogs('discord_gateway', level='WARNING') as cm:
            gw.on_disconnect()
        self.assertIn('disconnected', cm.output[0])


class StartTests(unittest.TestCase):
    def test_start_in_background_runs_client_with_token(self):
        fake = FakeDiscordClient()
        thread = dg.start_in_background(fake, 'tok')
        thread.join(timeout=5)
        self.assertEqual(fake.started_with, 'tok')


class RestartLoopTests(unittest.TestCase):
    TOKEN = 'secret-token-123'

    def setUp(self):
        super().setUp()
        self.calls = []
        for name in ('mark_down', 'mark_up'):
            patcher = mock.patch.object(dg.cletus_down_watch, name, side_effect=lambda n=name: self.calls.append(n))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.gw = dg.CletusGateway(CHANNEL, '9')

    def test_failed_start_builds_a_new_client_and_returns_to_connected(self):
        gw, token = self.gw, self.TOKEN
        statuses = []

        class Failing(FakeDiscordClient):
            async def start(self, given):
                raise ConnectionError(f'dropped {token}')

        class Working(FakeDiscordClient):
            async def start(self, given):
                self.started_with = given
                statuses.append(cdc.get_status()['since'])
                cdc.set_status('connected')
                gw.on_ready()

        built = []

        def factory():
            built.append(Working())
            return built[-1]

        with self.assertLogs('discord_gateway', level='ERROR') as logs:
            thread = dg.start_in_background(Failing(), token, client_factory=factory, backoff=(0, 0))
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(built), 1)
        self.assertEqual(built[0].started_with, token)
        self.assertEqual(cdc.get_status()['state'], 'connected')
        self.assertNotEqual(statuses[0], cdc.get_status()['since'])
        self.assertEqual(self.calls, ['mark_down', 'mark_up'])
        self.assertNotIn(token, '\n'.join(logs.output))

    def test_disconnect_marks_down_and_resume_marks_up(self):
        self.gw.on_disconnect()
        state = cdc.get_status()
        self.assertEqual(state['state'], 'disconnected')
        self.assertIsNotNone(state['since'])
        self.gw.on_resumed()
        self.assertEqual(self.calls, ['mark_down', 'mark_up'])

    def test_stop_event_ends_the_loop_while_the_client_keeps_failing(self):
        stop, token = dg.threading.Event(), self.TOKEN
        attempts = []

        class Failing(FakeDiscordClient):
            async def start(self, given):
                attempts.append(1)
                stop.set()
                raise ConnectionError(f'dropped {token}')

        with self.assertLogs('discord_gateway', level='ERROR') as logs:
            thread = dg.start_in_background(Failing(), token, client_factory=Failing, stop_event=stop, backoff=(60, 60))
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.calls, ['mark_down'])
        self.assertNotIn(token, '\n'.join(logs.output))

    def test_a_failing_down_watch_does_not_stop_the_gateway(self):
        with mock.patch.object(dg.cletus_down_watch, 'mark_up', side_effect=RuntimeError('boom')):
            with self.assertLogs('discord_gateway', level='ERROR'):
                self.gw.on_ready()
