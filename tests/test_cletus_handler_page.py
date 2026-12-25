'''Checks cletus_handler_page with its three inputs replaced by stand-ins: no real profiles/ folder or requests file is read.'''
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402  (must run before any Cletus import)
import cletus_handler_page  # noqa: E402

PROFILE = {'name': 'cletus-handler', 'persona': 'cletus-handler.persona.txt'}
RECORDS = [
    {'id': '11', 'asker': 'owner', 'asker_id': '1', 'channel_id': '900', 'words': 'first', 'at': '2026-01-01T00:00:00+00:00'},
    {'id': '12', 'asker': 'member', 'asker_id': '2', 'channel_id': '901', 'words': 'second', 'at': '2026-01-01T00:01:00+00:00'},
]
MAPPED = [
    {'id': '11', 'asker': 'owner', 'asker_id': '1', 'words': 'first', 'since': '2026-01-01T00:00:00+00:00'},
    {'id': '12', 'asker': 'member', 'asker_id': '2', 'words': 'second', 'since': '2026-01-01T00:01:00+00:00'},
]


class IsHandlerChatTest(unittest.TestCase):
    def test_match(self):
        self.assertTrue(cletus_handler_page.is_handler_chat({'profession': 'cletus-handler'}))

    def test_mismatch(self):
        self.assertFalse(cletus_handler_page.is_handler_chat({'profession': 'conversational'}))

    def test_missing_profession(self):
        self.assertFalse(cletus_handler_page.is_handler_chat({}))

    def test_no_session(self):
        self.assertFalse(cletus_handler_page.is_handler_chat(None))


class HandlerPageTest(unittest.TestCase):
    def _run(self, load=None, persona=None, requests=None):
        load = load or mock.Mock(return_value=(PROFILE, None))
        persona = persona or mock.Mock(return_value='PAGE TEXT')
        requests = requests or mock.Mock(return_value=RECORDS)
        with mock.patch.object(cletus_handler_page.cletus_profiles, 'load_profile', load), \
             mock.patch.object(cletus_handler_page.cletus_profiles, 'resolve_persona', persona), \
             mock.patch.object(cletus_handler_page.cletus_requests, 'open_requests', requests):
            return cletus_handler_page.handler_page()

    def test_happy_path(self):
        out = self._run()
        self.assertEqual(out, {'page': 'PAGE TEXT', 'waiting': MAPPED, 'errors': []})

    def test_profile_load_failure(self):
        out = self._run(load=mock.Mock(return_value=(None, 'invalid JSON')))
        self.assertEqual(out['page'], '')
        self.assertEqual(len(out['errors']), 1)
        self.assertIn('invalid JSON', out['errors'][0])
        self.assertEqual(out['waiting'], MAPPED)

    def test_persona_oserror(self):
        out = self._run(persona=mock.Mock(side_effect=OSError('gone')))
        self.assertEqual(out['page'], '')
        self.assertEqual(len(out['errors']), 1)
        self.assertEqual(out['waiting'], MAPPED)

    def test_requests_oserror(self):
        out = self._run(requests=mock.Mock(side_effect=OSError('unreadable')))
        self.assertEqual(out['page'], 'PAGE TEXT')
        self.assertEqual(out['waiting'], [])
        self.assertEqual(len(out['errors']), 1)


if __name__ == '__main__':
    unittest.main()
