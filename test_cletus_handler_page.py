"""The handler page: the persona, the open requests in order, and the errors; and the chat GET carrying it for a handler chat only.
Temporary profile and request-log folders and fixture logs; no model, no network, no live service.

Run: .venv/bin/python -m unittest test_cletus_handler_page -v
"""
import datetime
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import test_000_sandbox_home  # noqa: F401,E402  (must run before any Cletus import)
import app  # noqa: E402
import chat_sessions  # noqa: E402
import cletus_handler_page  # noqa: E402
import cletus_requests  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)

T0 = datetime.datetime(2026, 1, 1, 9, 0, tzinfo=datetime.timezone.utc)
PERSONA_TEXT = 'You are the handler. Answer plainly.\n'
PROFILE = {
    'name': 'cletus-handler', 'persona': 'handler.txt', 'tools': [], 'sources': [], 'sharing': 'closed',
    'allowedUrls': [], 'approval': {'start': 'owner-starts', 'send': 'auto'},
}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.state = self.tmp / 'state'
        self.profiles = self.tmp / 'profiles'
        self.profiles.mkdir()
        (self.profiles / 'handler.txt').write_text(PERSONA_TEXT, encoding='utf-8')
        self.profile_path = self.profiles / 'cletus-handler.json'
        self.profile_path.write_text(json.dumps(PROFILE), encoding='utf-8')
        env = mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': str(self.state)})
        env.start()
        self.addCleanup(env.stop)
        for name, value in (('PROFILE_PATH', str(self.profile_path)), ('PROFILES_DIR', str(self.profiles))):
            patch = mock.patch.object(cletus_handler_page, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, message_id, asker, words, minutes):
        cletus_requests.add(message_id, 'a-' + message_id, 'c-1', words, asker=asker, now=T0 + datetime.timedelta(minutes=minutes))

    def log(self, entries):
        self.state.mkdir(parents=True, exist_ok=True)
        with open(self.state / 'log.jsonl', 'a', encoding='utf-8') as f:
            for e in entries:
                f.write(json.dumps(e) + '\n')


class WaitingListTest(Base):
    def test_owner_is_listed_before_member_with_asker_and_since(self):
        self.ask('1', 'member', 'member first in time', 0)
        self.ask('2', 'owner', 'owner later in time', 5)
        page = cletus_handler_page.handler_page()
        self.assertEqual([w['id'] for w in page['waiting']], ['2', '1'])
        self.assertEqual(page['waiting'][0]['asker'], 'owner')
        self.assertEqual(page['waiting'][0]['since'], (T0 + datetime.timedelta(minutes=5)).isoformat(timespec='seconds'))
        self.assertEqual(page['waiting'][1]['asker'], 'member')
        self.assertEqual(page['errors'], [])

    def test_a_closed_request_is_not_listed(self):
        self.ask('1', 'owner', 'already answered', 0)
        self.ask('2', 'owner', 'still waiting', 1)
        self.log([{'message': '1', 'outcome': 'answered'}])
        page = cletus_handler_page.handler_page()
        self.assertEqual([w['id'] for w in page['waiting']], ['2'])

    def test_an_unreadable_list_gives_one_error_line_and_the_profile_still_loads(self):
        # requests.jsonl as a folder: it cannot be read as a file.
        (self.state / 'requests.jsonl').mkdir(parents=True)
        page = cletus_handler_page.handler_page()
        self.assertEqual(len(page['errors']), 1)
        self.assertTrue(page['errors'][0].startswith('requests: '))
        self.assertEqual(page['waiting'], [])
        self.assertEqual(page['page'], PERSONA_TEXT)

    def test_an_unreadable_profile_gives_one_error_line_and_the_waiting_list_still_shows(self):
        self.ask('1', 'owner', 'still waiting', 0)
        self.profile_path.unlink()
        page = cletus_handler_page.handler_page()
        self.assertEqual(len(page['errors']), 1)
        self.assertTrue(page['errors'][0].startswith('handler profile: '))
        self.assertEqual(page['page'], '')
        self.assertEqual([w['id'] for w in page['waiting']], ['1'])


class HandlerChatTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = app.app.test_client()
        storage = mock.patch.object(app, 'CHAT_STORAGE_DIR', tmp.name)
        storage.start()
        self.addCleanup(storage.stop)

    def session(self, profession):
        return {'id': 's-1', 'status': 'active', 'profession': profession}

    def test_a_handler_chat_carries_handler_page_and_the_stored_session_does_not_change(self):
        stored = self.session('cletus-handler')
        with mock.patch.object(chat_sessions, 'get_session', return_value=stored), \
                mock.patch.object(cletus_handler_page, 'handler_page', return_value={'page': 'P', 'waiting': [], 'errors': []}):
            res = self.client.get('/api/chat/s-1')
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body['handlerPage'], {'page': 'P', 'waiting': [], 'errors': []})
        self.assertNotIn('handlerPage', stored)

    def test_another_profession_gets_no_handler_page(self):
        with mock.patch.object(chat_sessions, 'get_session', return_value=self.session('security')):
            res = self.client.get('/api/chat/s-1')
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('handlerPage', res.get_json())


if __name__ == '__main__':
    unittest.main()
