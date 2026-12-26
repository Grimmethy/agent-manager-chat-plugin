import asyncio
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import cletus_bot_turns as cbt
import cletus_discord_config as cdc
import discord_gateway as dg

BOT = '777'
OTHER_BOT = '888'
CLETUS = '999'
PERSON = '111'
CHANNEL = '222'


def _message(channel_id, content, author_id, bot=False, parent_id=None):
    channel = SimpleNamespace(id=int(channel_id), parent_id=None if parent_id is None else int(parent_id))
    author = SimpleNamespace(id=int(author_id), bot=bot)
    return SimpleNamespace(channel=channel, author=author, content=content, mentions=[])


class BotRoutingTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.gw = dg.CletusGateway(CHANNEL, '555', lambda kind, payload: self.events.append(payload))
        self.gw.owner_user_id = '1'
        self.gw.bot_turns = cbt.BotTurns({CHANNEL: [BOT]}, clock=lambda: 0.0)
        self.recorded = []
        self.gw.record = lambda thread_id, event: self.recorded.append(event)

    def run_msg(self, message):
        asyncio.run(self.gw.on_discord_message(message, CLETUS))

    def test_listed_bot_addressed_reaches_handler(self):
        self.run_msg(_message(CHANNEL, 'Cletus, hi', BOT, bot=True))
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.recorded[-1]['kind'], 'message')

    def test_unlisted_bot_not_routed(self):
        self.run_msg(_message(CHANNEL, 'Cletus, hi', OTHER_BOT, bot=True))
        self.assertEqual(self.events, [])
        self.assertEqual(self.recorded, [])

    def test_listed_bot_unaddressed_not_routed(self):
        self.run_msg(_message(CHANNEL, 'just chatting', BOT, bot=True))
        self.assertEqual(self.events, [])

    def test_own_message_recorded_never_routed(self):
        self.run_msg(_message(CHANNEL, 'Cletus, hi', CLETUS, bot=True))
        self.assertEqual(self.events, [])
        self.assertEqual(self.recorded[0]['direction'], 'out')

    def test_person_unaddressed_resets_bot_count(self):
        bt = cbt.BotTurns({CHANNEL: [BOT]}, clock=lambda: 100.0, max_turns=1, gap_seconds=0)
        self.gw.bot_turns = bt
        self.assertEqual(bt.decide(CHANNEL), 'answer')
        self.assertEqual(bt.decide(CHANNEL), 'close')
        self.run_msg(_message(CHANNEL, 'just chatting', PERSON))
        self.assertEqual(bt.decide(CHANNEL), 'answer')

    def test_no_bots_json_bot_dropped_and_gateway_starts(self):
        config = {'owner_user_id': '1', 'history_chars': 100, 'voice_file': '', 'pools_dir': '',
                  'channel_pools': {}, 'book': '', 'channel_id': CHANNEL, 'opt_in_role_id': '',
                  'extra_channel_ids': [], 'token': 'x'}
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {'HOME': home}), \
                mock.patch.object(cdc, 'load', return_value=config), \
                mock.patch.object(cdc, 'set_status'), \
                mock.patch.object(cdc, 'get_transcript_dir', side_effect=cdc.ConfigError('none')), \
                mock.patch.object(dg.cletus_reply, 'make_handler') as make_handler, \
                mock.patch.object(dg, 'build_discord_client', return_value=mock.MagicMock()), \
                mock.patch.object(dg, 'start_in_background', return_value='thread'):
            _, gateway = dg.start_discord_gateway(None)
        self.assertEqual(make_handler.call_args.kwargs['bot_turns'].table, {})
        self.assertFalse(gateway.bot_turns.listed(CHANNEL, None, BOT))
        asyncio.run(gateway.on_discord_message(_message(CHANNEL, 'Cletus, hi', BOT, bot=True), CLETUS))
        self.assertEqual(gateway.handled_count, 0)


if __name__ == '__main__':
    unittest.main()
