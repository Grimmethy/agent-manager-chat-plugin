'''Tests for the Cletus Discord gateway (FF-2). Run with: python -m unittest test_discord_gateway'''
import asyncio
import os
import socket
import tempfile
import threading
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_community_profile as ccp
import cletus_discord_config as cdc
import cletus_bot_turns as cbt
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


class RestartTests(unittest.TestCase):
    '''A failed start is retried with a fresh client from the factory; the reconnect sets the status back to connected.'''

    class FlakyClient(FakeDiscordClient):
        def __init__(self, gateway, fail):
            super().__init__()
            self.gateway = gateway
            self.fail = fail

        async def start(self, token):
            self.started_with = token
            if self.fail:
                raise ConnectionError('network dropped')
            await dg.refresh_connected_status(self, self.gateway)

    def test_failed_start_builds_fresh_client_and_status_returns_to_connected(self):
        gateway = dg.CletusGateway(CHANNEL, '9')
        built = []

        def factory():
            client = self.FlakyClient(gateway, fail=False)
            built.append(client)
            return client

        first = self.FlakyClient(gateway, fail=True)
        thread = dg.start_in_background(first, 'tok', gateway=gateway, client_factory=factory, backoff=(0, 0))
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(built), 1)
        self.assertEqual(built[0].started_with, 'tok')
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_stop_during_backoff_ends_loop_without_a_new_attempt(self):
        gateway = dg.CletusGateway(CHANNEL, '9')
        stop = threading.Event()
        built = []

        class StopThenFail(FakeDiscordClient):
            async def start(self, token):
                stop.set()
                raise ConnectionError('network dropped')

        def factory():
            built.append(1)
            return self.FlakyClient(gateway, fail=False)

        thread = dg.start_in_background(StopThenFail(), 'tok', gateway=gateway, client_factory=factory,
                                        stop_event=stop, backoff=(60, 60))
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(built, [])

    def test_failed_start_sets_status_to_error_with_failure_description(self):
        '''When a start fails, the status is set to 'error' with a description of the failure.'''
        gateway = dg.CletusGateway(CHANNEL, '9')
        stop = threading.Event()

        class FailingClient(FakeDiscordClient):
            async def start(self, token):
                raise ConnectionError('network dropped')

        def factory():
            return FailingClient()

        thread = dg.start_in_background(FailingClient(), 'tok', gateway=gateway, client_factory=factory,
                                        stop_event=stop, backoff=(0, 0))
        # Let it run a couple attempts, then stop
        import time
        time.sleep(0.5)
        stop.set()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        # Give a moment for the status to be set
        time.sleep(0.1)
        status = cdc.get_status()
        self.assertEqual(status['state'], 'error')
        # describe_failure uses the exception type name, not the message
        self.assertIn('ConnectionError', status['detail'])

    def test_backoff_delay_is_clamped_to_maximum(self):
        '''The delay between restart attempts is clamped to the configured maximum.'''
        gateway = dg.CletusGateway(CHANNEL, '9')
        delays = []
        stop = threading.Event()

        class FailingClient(FakeDiscordClient):
            async def start(self, token):
                raise ConnectionError('network dropped')

        def factory():
            return FailingClient()

        # Create a custom event that records the timeout
        class RecordingEvent(threading.Event):
            def wait(self, timeout=None):
                delays.append(timeout)
                return stop.is_set()

        recording_event = RecordingEvent()
        thread = dg.start_in_background(FailingClient(), 'tok', gateway=gateway, client_factory=factory,
                                        stop_event=recording_event, backoff=(5, 10))
        # Let it run a few attempts
        import time
        time.sleep(0.5)
        stop.set()
        thread.join(timeout=5)

        # All delays should be clamped to max (10 seconds)
        if delays:
            self.assertTrue(all(d <= 10 for d in delays), f'Delays {delays} should all be <= 10')

    def test_backoff_follows_exponential_growth(self):
        '''The delay grows exponentially: min * 2^(attempt-1), capped at max.'''
        gateway = dg.CletusGateway(CHANNEL, '9')
        stop = threading.Event()
        attempt_delays = []

        class FailingClient(FakeDiscordClient):
            async def start(self, token):
                raise ConnectionError('network dropped')

        def factory():
            return FailingClient()

        # Create a custom event that records the timeout
        class RecordingEvent(threading.Event):
            def wait(self, timeout=None):
                attempt_delays.append(timeout)
                if len(attempt_delays) >= 4:
                    self.set()
                return False

        recording_event = RecordingEvent()
        thread = dg.start_in_background(FailingClient(), 'tok', gateway=gateway, client_factory=factory,
                                        stop_event=recording_event, backoff=(5, 300))
        thread.join(timeout=5)

        # Expected delays: 5*2^0=5, 5*2^1=10, 5*2^2=20, 5*2^3=40
        # All should be <= 300 (max)
        self.assertEqual(len(attempt_delays), 4)
        self.assertEqual(attempt_delays[0], 5)
        self.assertEqual(attempt_delays[1], 10)
        self.assertEqual(attempt_delays[2], 20)
        self.assertEqual(attempt_delays[3], 40)

    def test_first_wait_uses_minimum(self):
        '''The first wait uses the minimum delay.'''
        gateway = dg.CletusGateway(CHANNEL, '9')
        stop = threading.Event()
        first_delay = []

        class FailingClient(FakeDiscordClient):
            async def start(self, token):
                raise ConnectionError('network dropped')

        def factory():
            return FailingClient()

        # Create a custom event that records the timeout
        class RecordingEvent(threading.Event):
            def wait(self, timeout=None):
                if not first_delay:
                    first_delay.append(timeout)
                self.set()
                return False

        recording_event = RecordingEvent()
        thread = dg.start_in_background(FailingClient(), 'tok', gateway=gateway, client_factory=factory,
                                        stop_event=recording_event, backoff=(7, 300))
        thread.join(timeout=5)

        self.assertEqual(first_delay, [7])

    def test_later_waits_are_capped_at_maximum(self):
        '''Later waits are capped at the configured maximum.'''
        gateway = dg.CletusGateway(CHANNEL, '9')
        stop = threading.Event()
        delays = []

        class FailingClient(FakeDiscordClient):
            async def start(self, token):
                raise ConnectionError('network dropped')

        def factory():
            return FailingClient()

        # Create a custom event that records the timeout
        class RecordingEvent(threading.Event):
            def wait(self, timeout=None):
                delays.append(timeout)
                if len(delays) >= 5:
                    self.set()
                return False

        recording_event = RecordingEvent()
        thread = dg.start_in_background(FailingClient(), 'tok', gateway=gateway, client_factory=factory,
                                        stop_event=recording_event, backoff=(100, 200))
        thread.join(timeout=5)

        # Expected: 100*2^0=100, 100*2^1=200, 100*2^2=400->200 (capped), 100*2^3=800->200 (capped), 100*2^4=1600->200 (capped)
        self.assertEqual(delays, [100, 200, 200, 200, 200])


class ConfigDefaultsTests(unittest.TestCase):
    '''Tests for ack_window_seconds and restart_backoff config defaults.'''

    def test_ack_window_seconds_returns_default_when_config_missing(self):
        '''When the config is missing, ack_window_seconds returns ACK_WINDOW_DEFAULT (10).'''
        result = cdc.ack_window_seconds(path='/nonexistent/path.toml')
        self.assertEqual(result, cdc.ACK_WINDOW_DEFAULT)
        self.assertEqual(result, 10)

    def test_ack_window_seconds_returns_configured_value(self):
        '''When the config has ack_window_seconds, that value is returned.'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'ack_window_seconds = 20\n')
            result = cdc.ack_window_seconds(path=config_path)
            self.assertEqual(result, 20)

    def test_ack_window_seconds_returns_default_when_config_has_negative_value(self):
        '''When ack_window_seconds is negative, the function returns the default (load raises ConfigError, which is caught).'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'ack_window_seconds = -5\n')
            # ack_window_seconds catches ConfigError and returns the default
            result = cdc.ack_window_seconds(path=config_path)
            self.assertEqual(result, cdc.ACK_WINDOW_DEFAULT)
            self.assertEqual(result, 10)

    def test_restart_backoff_returns_defaults_when_config_missing(self):
        '''When the config is missing, restart_backoff returns (RESTART_MIN_DEFAULT, RESTART_MAX_DEFAULT).'''
        result = cdc.restart_backoff(path='/nonexistent/path.toml')
        self.assertEqual(result, (cdc.RESTART_MIN_DEFAULT, cdc.RESTART_MAX_DEFAULT))
        self.assertEqual(result, (5, 300))

    def test_restart_backoff_returns_configured_values(self):
        '''When the config has restart_min_seconds and restart_max_seconds, those values are returned.'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'restart_min_seconds = 10\n')
                f.write(f'restart_max_seconds = 600\n')
            result = cdc.restart_backoff(path=config_path)
            self.assertEqual(result, (10, 600))

    def test_restart_backoff_returns_defaults_when_min_is_negative(self):
        '''When restart_min_seconds is negative, load raises ConfigError and restart_backoff returns defaults.'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'restart_min_seconds = -5\n')
                f.write(f'restart_max_seconds = 600\n')
            # restart_backoff catches ConfigError and returns the defaults
            result = cdc.restart_backoff(path=config_path)
            self.assertEqual(result, (cdc.RESTART_MIN_DEFAULT, cdc.RESTART_MAX_DEFAULT))
            self.assertEqual(result, (5, 300))

    def test_restart_backoff_returns_defaults_when_max_is_negative(self):
        '''When restart_max_seconds is negative, load raises ConfigError and restart_backoff returns defaults.'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'restart_min_seconds = 10\n')
                f.write(f'restart_max_seconds = -600\n')
            # restart_backoff catches ConfigError and returns the defaults
            result = cdc.restart_backoff(path=config_path)
            self.assertEqual(result, (cdc.RESTART_MIN_DEFAULT, cdc.RESTART_MAX_DEFAULT))
            self.assertEqual(result, (5, 300))

    def test_restart_backoff_load_raises_on_negative_min(self):
        '''load() itself raises ConfigError for negative restart_min_seconds.'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'restart_min_seconds = -5\n')
                f.write(f'restart_max_seconds = 600\n')
            with self.assertRaises(cdc.ConfigError):
                cdc.load(config_path)

    def test_restart_backoff_load_raises_on_negative_max(self):
        '''load() itself raises ConfigError for negative restart_max_seconds.'''
        with tempfile.TemporaryDirectory() as d:
            token_file = os.path.join(d, 'token.env')
            with open(token_file, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN="tok-123"')
            config_path = os.path.join(d, 'config.toml')
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('[discord]\n')
                f.write(f'channel_id = "111"\n')
                f.write(f'owner_user_id = "222"\n')
                f.write(f'token_file = "{token_file}"\n')
                f.write(f'restart_min_seconds = 10\n')
                f.write(f'restart_max_seconds = -600\n')
            with self.assertRaises(cdc.ConfigError):
                cdc.load(config_path)


class DownWatchWiringTests(unittest.TestCase):
    class RecordingWatch:
        def __init__(self):
            self.calls = []

        def mark_down(self, now=None):
            self.calls.append('down')

        def mark_up(self):
            self.calls.append('up')

    def test_disconnect_marks_down_and_stamps_since(self):
        gateway = dg.CletusGateway(CHANNEL, '9')
        watch = self.RecordingWatch()
        gateway.down_watch = watch
        gateway.on_disconnect()
        status = cdc.get_status()
        self.assertEqual(watch.calls, ['down'])
        self.assertEqual(status['state'], 'disconnected')
        self.assertIsNotNone(status['since'])

    def test_mark_up_reaches_the_watch(self):
        gateway = dg.CletusGateway(CHANNEL, '9')
        watch = self.RecordingWatch()
        gateway.down_watch = watch
        gateway.mark_up()
        self.assertEqual(watch.calls, ['up'])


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


class FakeAuthor:
    def __init__(self, author_id, bot):
        self.id = author_id
        self.bot = bot


class FakeChannel:
    def __init__(self, channel_id, parent_id=None):
        self.id = channel_id
        self.parent_id = parent_id


class FakeMessage:
    def __init__(self, author, channel, content, webhook_id=None):
        self.id = 'm1'
        self.author = author
        self.channel = channel
        self.content = content
        self.webhook_id = webhook_id


class ListedBotTests(unittest.TestCase):
    LISTED = '555'
    OWN = '999'

    def setUp(self):
        self.seen = []
        self.gw = dg.CletusGateway(CHANNEL, '9', on_allowed_event=lambda kind, payload: self.seen.append(kind))
        self.gw.owner_user_id = '222'
        self.gw.bot_turns = cbt.BotTurns({CHANNEL: [self.LISTED]}, clock=lambda: 0)

    def msg(self, author_id, content='Cletus, hi', bot=False, webhook_id=None):
        return FakeMessage(FakeAuthor(author_id, bot), FakeChannel(CHANNEL), content, webhook_id)

    def run_msg(self, message):
        asyncio.run(self.gw.on_discord_message(message, self.OWN))

    def test_listed_bot_addressed_to_cletus_is_routed_and_recorded(self):
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=True), \
                mock.patch.object(self.gw, 'record') as record:
            self.run_msg(self.msg(self.LISTED, bot=True))
        self.assertEqual(self.seen, ['message'])
        record.assert_called_once_with(CHANNEL, {'direction': 'in', 'content': 'Cletus, hi', 'user': self.LISTED, 'kind': 'message'})

    def test_unlisted_bot_is_not_routed(self):
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=True):
            self.run_msg(self.msg('777', bot=True))
        self.assertEqual(self.seen, [])

    def test_webhook_is_not_routed_even_with_a_listed_id(self):
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=True):
            self.run_msg(self.msg(self.LISTED, bot=True, webhook_id='wh1'))
        self.assertEqual(self.seen, [])

    def test_own_message_is_recorded_and_never_routed(self):
        self.gw.bot_turns = cbt.BotTurns({CHANNEL: [self.LISTED, self.OWN]}, clock=lambda: 0)
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=True), \
                mock.patch.object(self.gw, 'record') as record:
            self.run_msg(self.msg(self.OWN, content='Done.', bot=True))
        self.assertEqual(self.seen, [])
        record.assert_called_once_with(CHANNEL, {'direction': 'out', 'content': 'Done.', 'user': self.OWN, 'kind': 'reply'})

    def test_person_unaddressed_message_resets_the_count(self):
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=False), \
                mock.patch.object(self.gw.bot_turns, 'note_human') as note:
            self.run_msg(self.msg('333', content='just chatting'))
        note.assert_called_once_with(CHANNEL)
        self.assertEqual(self.seen, [])

    def test_missing_bots_json_routes_no_bot(self):
        with tempfile.TemporaryDirectory() as d:
            self.gw.bot_turns = dg.load_bot_turns(os.path.join(d, 'bots.json'))
        self.assertEqual(self.gw.bot_turns.table, {})
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=True):
            self.run_msg(self.msg(self.LISTED, bot=True))
        self.assertEqual(self.seen, [])

    def test_bad_bots_json_gives_an_empty_table(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'bots.json')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('not json')
            with self.assertLogs('cletus_reply', level='ERROR'):
                table = dg.load_bot_turns(path).table
        self.assertEqual(table, {})

    def test_listed_bot_in_another_channel_is_dropped(self):
        other = FakeMessage(FakeAuthor(self.LISTED, True), FakeChannel('444'), 'Cletus, hi')
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=True), \
                mock.patch.object(self.gw, 'record') as record:
            self.run_msg(other)
        self.assertEqual(self.seen, [])
        record.assert_not_called()

    def test_human_message_resets_the_real_turn_count(self):
        self.gw.bot_turns = cbt.BotTurns({CHANNEL: [self.LISTED]}, clock=lambda: 0, max_turns=1, gap_seconds=0)
        turns = self.gw.bot_turns
        outcomes = [turns.decide(CHANNEL), turns.decide(CHANNEL)]
        with mock.patch.object(dg.cletus_reply, 'is_addressed_to_cletus', return_value=False):
            self.run_msg(self.msg('333', content='just chatting'))
        outcomes.append(turns.decide(CHANNEL))
        self.assertEqual(outcomes, ['answer', 'close', 'answer'])
