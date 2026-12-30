"""Tests for the owner's approval buttons (cletus_approval_buttons). Run with: python -m unittest test_cletus_approval_buttons

The discord module is replaced by a fake for these tests, so no Discord install or network is needed.
"""
import socket
import sys
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_approval_buttons as ab


def make_fake_discord():
    discord = types.ModuleType('discord')
    discord.ButtonStyle = types.SimpleNamespace(danger='danger', secondary='secondary')

    class Button:
        def __init__(self, label, style, custom_id):
            self.label = label
            self.style = style
            self.custom_id = custom_id

    class View:
        def __init__(self, timeout=None):
            self.timeout = timeout
            self.children = []

        def add_item(self, item):
            self.children.append(item)

    discord.ui = types.SimpleNamespace(Button=Button, View=View)
    return discord


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, 'socket', side_effect=RuntimeError('network use in test'))
        patcher.start()
        self.addCleanup(patcher.stop)
        fake = mock.patch.dict(sys.modules, {'discord': make_fake_discord()})
        fake.start()
        self.addCleanup(fake.stop)


def summarise(view):
    return [(child.label, child.style, child.custom_id) for child in view.children]


class MakeViewTests(NoNetworkTestCase):
    def test_two_ids_give_the_same_two_buttons_as_before(self):
        view = ab.make_view('cmd1:a:s:p:0123', 'cmd1:d:s:p:0123')
        expected = [
            ('Approve', 'danger', 'cmd1:a:s:p:0123'),
            ('Refuse', 'secondary', 'cmd1:d:s:p:0123'),
        ]
        self.assertEqual(summarise(view), expected)
        self.assertIsNone(view.timeout)

    def test_third_id_adds_a_change_button(self):
        view = ab.make_view('cmd1:a:s:p:0123', 'cmd1:d:s:p:0123', 'cmd1:c:s:p:0123')
        self.assertEqual(len(view.children), 3)
        self.assertEqual(view.children[2].label, 'Change')
        self.assertEqual(view.children[2].custom_id, 'cmd1:c:s:p:0123')


class SendOffersTests(NoNetworkTestCase):
    def test_one_direct_message_per_pending_proposal_with_two_argument_make_view(self):
        class FakeUser:
            def __init__(self):
                self.sent = []

            async def send(self, text, view=None):
                self.sent.append((text, view))

        def fake_offer(session_id, proposal):
            pid = proposal['proposalId']
            return ('text ' + pid, 'a-' + pid, 'd-' + pid)

        user = FakeUser()
        proposals = [{'proposalId': 'p1'}, {'proposalId': 'p2'}]
        session = {'id': 's1'}
        with mock.patch.object(ab, 'pending', return_value=proposals), mock.patch.object(ab, 'offer', side_effect=fake_offer):
            coro = ab.send_offers(user, session, ab.make_view)
            try:
                coro.send(None)
            except StopIteration:
                pass
            else:
                self.fail('send_offers suspended; the fake user must not await real I/O')
        self.assertEqual(len(user.sent), 2)
        self.assertEqual(user.sent[0][0], 'text p1')
        self.assertEqual(summarise(user.sent[1][1])[0], ('Approve', 'danger', 'a-p2'))


if __name__ == '__main__':
    unittest.main()
