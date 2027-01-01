'''on_ready and on_resumed must not report connected while a configured extra channel is unreadable. No network: a fake client.'''
import asyncio
import types
import unittest

import test_000_sandbox_home  # noqa: F401
import cletus_discord_config as cdc
import discord_gateway as dg


class Forbidden(Exception):
    '''Stands in for discord.Forbidden (a 403). Only the class name is used.'''


class FakeClient:
    def __init__(self, unreadable=(), error=Forbidden):
        self.unreadable = {str(c) for c in unreadable}
        self.error = error

    def get_channel(self, channel_id):
        return None

    async def fetch_channel(self, channel_id):
        if str(channel_id) in self.unreadable:
            raise self.error('403 Forbidden')
        return object()


def gateway_with(channel_ids):
    return types.SimpleNamespace(place={'channel_ids': list(channel_ids)})


class ReadyStatusTest(unittest.TestCase):
    def setUp(self):
        # The status is module-global: start every test from a known state.
        cdc.set_status('off', '')

    def test_unreadable_channel_is_degraded_and_named(self):
        client = FakeClient(unreadable=['222'])
        asyncio.run(dg.refresh_connected_status(client, gateway_with(['111', '222'])))
        status = cdc.get_status()
        self.assertNotEqual(status['state'], 'connected')
        self.assertEqual(status['state'], 'degraded')
        self.assertIn('222', status['detail'])
        self.assertIn('Forbidden', status['detail'])

    def test_every_unreadable_channel_is_named(self):
        client = FakeClient(unreadable=['111', '222'])
        asyncio.run(dg.refresh_connected_status(client, gateway_with(['111', '222', '333'])))
        status = cdc.get_status()
        self.assertEqual(status['state'], 'degraded')
        self.assertIn('111', status['detail'])
        self.assertIn('222', status['detail'])
        self.assertNotIn('333', status['detail'])

    def test_unreadable_first_channel_is_degraded(self):
        client = FakeClient(unreadable=['111'])
        asyncio.run(dg.refresh_connected_status(client, gateway_with(['111', '222'])))
        status = cdc.get_status()
        self.assertEqual(status['state'], 'degraded')
        self.assertIn('111', status['detail'])

    def test_non_forbidden_error_is_not_connected(self):
        client = FakeClient(unreadable=['222'], error=RuntimeError)
        asyncio.run(dg.refresh_connected_status(client, gateway_with(['111', '222'])))
        status = cdc.get_status()
        self.assertNotEqual(status['state'], 'connected')
        self.assertEqual(status['state'], 'degraded')
        self.assertIn('222', status['detail'])
        self.assertIn('RuntimeError', status['detail'])

    def test_degraded_clears_when_channel_becomes_readable(self):
        client = FakeClient(unreadable=['222'])
        gateway = gateway_with(['111', '222'])
        asyncio.run(dg.refresh_connected_status(client, gateway))
        self.assertEqual(cdc.get_status()['state'], 'degraded')
        client.unreadable.discard('222')
        asyncio.run(dg.refresh_connected_status(client, gateway))
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_all_readable_is_connected(self):
        client = FakeClient()
        asyncio.run(dg.refresh_connected_status(client, gateway_with(['111', '222'])))
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_resume_with_unreadable_channel_is_not_connected(self):
        client = FakeClient(unreadable=['333'])
        gw = dg.CletusGateway('111', '999', None, ['333'])
        asyncio.run(dg.refresh_connected_status(client, gw))
        gw.on_resumed()
        status = cdc.get_status()
        self.assertNotEqual(status['state'], 'connected')
        self.assertIn('333', status['detail'])

    def test_resume_with_all_readable_is_connected(self):
        client = FakeClient()
        gw = dg.CletusGateway('111', '999', None, ['333'])
        asyncio.run(dg.refresh_connected_status(client, gw))
        gw.on_resumed()
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_on_resumed_alone_does_not_set_connected(self):
        # on_resumed only logs; the status comes from the refresh that CletusClient.on_resumed runs first.
        cdc.set_status('degraded', 'cannot read channel(s): 333 (Forbidden)')
        gw = dg.CletusGateway('111', '999', None, ['333'])
        gw.on_resumed()
        self.assertEqual(cdc.get_status()['state'], 'degraded')

    def test_resume_after_channel_recovers_is_connected(self):
        client = FakeClient(unreadable=['333'])
        gw = dg.CletusGateway('111', '999', None, ['333'])
        asyncio.run(dg.refresh_connected_status(client, gw))
        self.assertEqual(cdc.get_status()['state'], 'degraded')
        client.unreadable.discard('333')
        asyncio.run(dg.refresh_connected_status(client, gw))
        gw.on_resumed()
        self.assertEqual(cdc.get_status()['state'], 'connected')


if __name__ == '__main__':
    unittest.main()
