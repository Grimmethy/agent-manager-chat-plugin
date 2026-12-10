'''Tests for the Cletus Discord gateway (FF-2). Run with: python -m unittest test_discord_gateway'''
import asyncio
import os
import socket
import tempfile
import unittest
from unittest import mock

import cletus_community_profile as ccp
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


class SecretsTests(NoNetworkTestCase):
    def test_missing_secrets_file_raises_clear_message(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(RuntimeError, 'is missing'):
                dg.load_secrets(os.path.join(d, 'secrets.toml'))

    def test_present_secrets_return_discord_table(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'secrets.toml')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('discord = { bot_token = "t", opt_in_role_id = "9" }')
            section = dg.load_secrets(path)
            self.assertEqual(section['bot_token'], 't')
            self.assertEqual(section['opt_in_role_id'], '9')

    def test_missing_token_raises_without_echoing_values(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'secrets.toml')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('discord = { opt_in_role_id = "9" }')
            with self.assertRaisesRegex(RuntimeError, 'bot_token'):
                dg.load_secrets(path)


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

    def test_channel_and_thread_events_are_handled(self):
        self.assertTrue(self.gw.handle_event('message', CHANNEL, None))
        self.assertTrue(self.gw.handle_event('message', '333', CHANNEL))
        self.assertEqual(self.gw.handled_count, 2)
        self.assertEqual(self.seen, ['message', 'message'])


class IntentTests(unittest.TestCase):
    def test_only_required_intents(self):
        self.assertEqual(dg.REQUIRED_INTENTS, ('guilds', 'guild_messages', 'guild_reactions', 'message_content'))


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
