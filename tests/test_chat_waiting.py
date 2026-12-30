'''Tests for chat_waiting: a message posted while a reply runs is kept and sent when that reply ends. Only the call to the model is faked.'''
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import chat_waiting  # noqa: E402
import config  # noqa: E402


class ChatWaitingTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.storage = self.root / 'chats'
        self.seen, self.gate = [], threading.Event()
        for patch in (mock.patch.object(app, 'CHAT_STORAGE_DIR', self.storage),
                      mock.patch.object(config, 'CORE_REPO_ROOT', self.root / 'core'),
                      mock.patch.object(config, 'FEATURES_DIR', self.root / 'features'),
                      mock.patch.object(chat_sessions, '_send_claude', self.model)):
            patch.start()
            self.addCleanup(patch.stop)
        self.chat_id = self.new_chat()
        self.addCleanup(self.gate.set)

    def new_chat(self):
        session = chat_sessions._new_session(['.'], None, 'claude', None, None)
        chat_sessions._write_session(self.storage, session)
        return session['id']

    def model(self, session, message, *args, **kwargs):
        '''The model call is faked: the first turn is held until the test lets it go, a message ending in boom fails.'''
        self.seen.append(message)
        if message.endswith('first'):
            self.gate.wait(10)
        if message.endswith('boom'):
            raise RuntimeError('no model')
        return 'done'

    def busy(self):
        threading.Thread(target=lambda: list(chat_sessions.stream_message(self.storage, self.chat_id, 'first')), daemon=True).start()
        self.wait(lambda: chat_sessions.is_busy(self.chat_id))

    def post(self, body):
        return app.app.test_client().post(f'/api/chat/{self.chat_id}/message', json=body)

    def rows(self):
        return chat_waiting._read(self.storage, self.chat_id)

    def states(self):
        return [r['state'] for r in self.rows()]

    def delivered(self, text):
        return [m for m in self.seen if m.endswith(text)]

    def wait(self, found):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if found():
                return
            time.sleep(0.01)
        self.fail('it did not happen in time')

    def test_busy_with_wait_gives_202_and_the_message_is_sent_once_with_the_note_when_the_reply_ends(self):
        self.busy()
        response = self.post({'message': 'hello', 'wait': True, 'clientId': 'c1'})
        self.assertEqual((response.status_code, response.get_json()), (202, {'waiting': True}))
        self.assertEqual(self.states(), ['waiting'])
        self.gate.set()
        self.wait(lambda: self.states() == ['sent'])
        self.assertEqual(len(self.delivered('hello')), 1)
        self.assertTrue(self.delivered('hello')[0].startswith(chat_waiting.NOTE))

    def test_the_same_client_id_twice_gives_one_row_and_one_sent_turn(self):
        self.busy()
        self.post({'message': 'hello', 'wait': True, 'clientId': 'c1'})
        self.post({'message': 'hello', 'wait': True, 'clientId': 'c1'})
        self.assertEqual(len(self.rows()), 1)
        self.gate.set()
        self.wait(lambda: self.states() == ['sent'])
        time.sleep(0.2)
        self.assertEqual(len(self.delivered('hello')), 1)

    def test_a_turn_that_ends_between_the_check_and_the_store_still_sends_the_message(self):
        calls = []

        def busy_then_free(session_id):
            calls.append(session_id)
            return len(calls) == 1
        with mock.patch.object(chat_sessions, 'is_busy', busy_then_free):
            response = self.post({'message': 'hello', 'wait': True, 'clientId': 'c1'})
            self.assertEqual(response.status_code, 202)
            self.wait(lambda: self.states() == ['sent'])
        self.assertEqual(len(self.delivered('hello')), 1)

    def test_after_a_restart_a_waiting_row_is_sent_and_a_sending_row_only_when_its_id_is_not_in_the_transcript(self):
        session = chat_sessions._read_session(self.storage, self.chat_id)
        session['transcript'].append({'role': 'user', 'text': 'x', 'clientId': 'held'})
        chat_sessions._write_session(self.storage, session)
        chat_waiting._write(self.storage, self.chat_id, [
            {'clientId': 'a', 'text': 'waiting-one', 'state': 'waiting', 'chat': self.chat_id},
            {'clientId': 'b', 'text': 'sending-one', 'state': 'sending', 'chat': self.chat_id},
            {'clientId': 'held', 'text': 'held-one', 'state': 'sending', 'chat': self.chat_id}])
        chat_waiting.replay_on_start(self.storage)
        self.wait(lambda: self.states() == ['sent', 'sent', 'sent'])
        self.assertEqual((len(self.delivered('waiting-one')), len(self.delivered('sending-one')), len(self.delivered('held-one'))), (1, 1, 0))

    def test_stop_cancels_the_waiting_rows_with_their_text_and_sends_nothing(self):
        self.busy()
        self.post({'message': 'hello', 'wait': True, 'clientId': 'c1'})
        app.app.test_client().post(f'/api/chat/{self.chat_id}/stop')
        self.gate.set()
        time.sleep(0.3)
        self.assertEqual((self.states(), self.rows()[0]['text'], self.delivered('hello')), (['cancelled'], 'hello', []))

    def test_a_send_that_fails_leaves_a_failed_row_with_its_text(self):
        self.busy()
        self.post({'message': 'boom', 'wait': True, 'clientId': 'c1'})
        self.gate.set()
        self.wait(lambda: self.states() == ['failed'])
        self.assertEqual(self.rows()[0]['text'], 'boom')

    def test_without_wait_a_busy_chat_still_answers_409_and_stores_nothing(self):
        self.busy()
        response = self.post({'message': 'hello'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.rows(), [])
        self.gate.set()


if __name__ == '__main__':
    unittest.main()
