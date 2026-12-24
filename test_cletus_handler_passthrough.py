"""Tests for the handler handoff post text (FF-3). Run with: python -m pytest test_cletus_handler_passthrough.py

The question store (cletus_snapshot.file_request) and the handler check are faked. No network.
"""
import asyncio
import socket
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_orders as co
import cletus_reply as cr
import cletus_requests
import cletus_snapshot


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class FakeMessage:
    id = 42


class PassOnTests(NoNetworkTestCase):
    def setUp(self):
        # The loop's self-pipe socket is made before the socket patch, which would block it.
        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)
        super().setUp()

    def run_pass(self, handler_open, store_error=None):
        stored = []

        def fake_file_request(message, words, history, files, pass_sentence=''):
            if store_error is not None:
                raise store_error
            stored.append(pass_sentence)

        model = cr._LocalModel(generate=None, status=None, history='', voice_file='', order='build it', message=FakeMessage())
        with mock.patch.object(cletus_snapshot, 'attachments', mock.AsyncMock(return_value=[])), \
                mock.patch.object(cletus_snapshot, 'file_request', side_effect=fake_file_request), \
                mock.patch.object(cletus_requests, 'handler_waiting', return_value=handler_open):
            text = self.loop.run_until_complete(model._pass_on('build it'))
        return text, stored

    def test_open_chat_says_open_and_is_recorded_once(self):
        text, stored = self.run_pass(handler_open=True)
        self.assertIn('open', text)
        self.assertNotIn('closed', text)
        self.assertEqual(stored, ['build it'])

    def test_closed_chat_says_closed(self):
        text, stored = self.run_pass(handler_open=False)
        self.assertIn('closed', text)
        self.assertEqual(stored, ['build it'])

    def test_store_refusal_says_not_recorded_and_not_passed(self):
        text, _stored = self.run_pass(handler_open=True, store_error=OSError('store refused the entry'))
        self.assertIn('not recorded', text)
        self.assertNotIn('Passed to my handler', text)


class PassNoteTests(NoNetworkTestCase):
    def test_all_three_handoff_notes_are_stripped_from_model_text(self):
        for note in (co.PASSED, co.QUEUED, co.NOT_PASSED):
            cleaned, found = co.strip_pass_notes('Hello there.\n' + note)
            self.assertTrue(found, note)
            self.assertEqual(cleaned, 'Hello there.')


if __name__ == '__main__':
    unittest.main()
