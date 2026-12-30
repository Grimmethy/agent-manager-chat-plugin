'''FF-7: a handler turn for an owner request offers the owner the approval buttons for the commands it proposed. Fakes only:
no Discord, no model, no real chat store.'''
import asyncio
import threading
import types
import unittest
from unittest import mock

import cletus_approval_buttons
import cletus_discord_config
import cletus_handler_wake
import cletus_requests
import chat_sessions
import discord_gateway
import manager_link

CHAT = 'chat-1-handler'
SESSION = {'id': CHAT, 'transcript': [{'role': 'assistant', 'commandProposals': [{'status': 'pending', 'proposalId': 'p1'}]}]}
OWNER_ROW = {'id': 'r1', 'asker': 'owner', 'asker_id': '7'}
MEMBER_ROW = {'id': 'r1', 'asker': 'member', 'asker_id': '9'}


class HandlerOfferTests(unittest.TestCase):
    def setUp(self):
        self.offers, self.told = [], []
        self.row = OWNER_ROW
        for patch in (
                mock.patch.object(cletus_handler_wake, '_untold', []),
                mock.patch.object(cletus_discord_config, 'load', lambda path=None: {'owner_user_id': '7'}),
                mock.patch.object(manager_link, 'default_storage_dir', lambda: '/unused'),
                mock.patch.object(cletus_handler_wake, 'handler_chat', lambda folder=None: CHAT),
                mock.patch.object(chat_sessions, '_read_session', lambda folder, chat_id: SESSION),
                mock.patch.object(cletus_requests, 'all_requests', lambda: [self.row]),
                mock.patch.object(cletus_requests, 'open_requests', lambda: []),
                mock.patch.object(cletus_handler_wake, 'tell_owner', lambda text: self.told.append(text)),
                mock.patch.object(cletus_handler_wake, 'send_owner_offers', self._send)):
            patch.start()
            self.addCleanup(patch.stop)

    def _send(self, session):
        self.offers.append(session)

    def test_owner_request_with_one_proposal_is_offered_once(self):
        cletus_handler_wake._returned('cletus-r1', 'done', True)
        self.assertEqual(self.offers, [SESSION])
        self.assertEqual(self.told, [])

    def test_member_request_with_one_proposal_gets_no_offer_and_no_notice(self):
        self.row = MEMBER_ROW
        cletus_handler_wake._returned('cletus-r1', 'done', True)
        self.assertEqual(self.offers, [])
        self.assertEqual(self.told, [])

    def test_owner_offer_that_cannot_be_sent_posts_not_sent_once(self):
        def refuse(session):
            raise RuntimeError('discord refused')
        with mock.patch.object(cletus_handler_wake, 'send_owner_offers', refuse):
            cletus_handler_wake._returned('cletus-r1', 'done', True)
        self.assertEqual(self.told, [cletus_approval_buttons.NOT_SENT])

    def test_turn_that_did_not_finish_makes_no_offer(self):
        cletus_handler_wake._returned('cletus-r1', 'failed', False)
        self.assertEqual(self.offers, [])
        self.assertEqual(self.told, [])


class OwnerOfferSenderTests(unittest.TestCase):
    def setUp(self):
        self.loop = asyncio.new_event_loop()
        thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        thread.start()
        self.addCleanup(self._stop, thread)
        self.user = object()
        self.fetched = []
        live = types.SimpleNamespace(get_user=lambda uid: None, fetch_user=self._fetch)
        self.gateway = types.SimpleNamespace(client_loop=self.loop, discord_client=live)

    def _stop(self, thread):
        self.loop.call_soon_threadsafe(self.loop.stop)
        thread.join(5)
        self.loop.close()

    async def _fetch(self, uid):
        self.fetched.append(uid)
        return self.user

    def test_sender_fetches_the_owner_and_passes_make_view(self):
        calls = []

        async def fake_send(user, session, make_view):
            calls.append((user, session, make_view))
        with mock.patch.object(cletus_approval_buttons, 'send_offers', fake_send):
            discord_gateway.make_owner_offer_sender(self.gateway, '7')(SESSION)
        self.assertEqual(self.fetched, [7])
        self.assertEqual(calls, [(self.user, SESSION, cletus_approval_buttons.make_view)])

    def test_sender_raises_when_discord_refuses(self):
        async def refuse(user, session, make_view):
            raise RuntimeError('discord refused')
        with mock.patch.object(cletus_approval_buttons, 'send_offers', refuse):
            with self.assertRaises(RuntimeError):
                discord_gateway.make_owner_offer_sender(self.gateway, '7')(SESSION)

    def test_sender_raises_when_the_loop_is_not_running(self):
        self.gateway.client_loop = None
        with self.assertRaises(RuntimeError):
            discord_gateway.make_owner_offer_sender(self.gateway, '7')(SESSION)


if __name__ == '__main__':
    unittest.main()
