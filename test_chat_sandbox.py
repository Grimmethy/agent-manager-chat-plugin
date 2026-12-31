"""Tests for chat_sandbox.py (the Edits-off policy), chat_sessions.set_edits and the /api/chat/<id>/edits routes.

Nothing here reaches a live service or writes outside a temporary folder: the policy only decides, the session storage is a temp dir.

Run: .venv/bin/python -m unittest test_chat_sandbox -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import chat_sandbox as sb  # noqa: E402
import chat_sessions  # noqa: E402

SID = 'chat-sandbox-test'


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, 'repo')
        self.scratch = os.path.join(self.tmp.name, 'scratch')
        os.makedirs(self.repo)
        os.makedirs(self.scratch)
        self.off = sb.resolve_policy(False, 'developer', self.scratch)

    def test_edits_off_is_a_sandbox_with_the_scratch_folder_and_no_mark(self):
        self.assertEqual(self.off, {'edits': False, 'mode': 'sandbox', 'mark': None, 'scratch': self.scratch, 'note': None})

    def test_edits_on_is_open_with_the_red_mark(self):
        on = sb.resolve_policy(True, 'developer', self.scratch)
        self.assertEqual((on['edits'], on['mode'], on['mark'], on['note']), (True, 'open', 'red', None))

    def test_a_cletus_profession_is_always_off_and_the_note_says_why(self):
        for profession in sb.ALWAYS_OFF_PROFESSIONS:
            with self.subTest(profession=profession):
                got = sb.resolve_policy(True, profession, self.scratch)
                self.assertEqual((got['edits'], got['mode'], got['mark']), (False, 'sandbox', None))
                self.assertIn('always off', got['note'])
        self.assertEqual(sb.edits_locked('property-forager')[0], True)
        self.assertEqual(sb.edits_locked('developer'), (False, None))

    def test_a_sandbox_that_cannot_start_leaves_the_chat_read_only_with_the_reason(self):
        got = sb.resolve_policy(False, 'developer', self.scratch, sandbox_error='bwrap not found')
        self.assertEqual((got['edits'], got['mode'], got['scratch']), (False, 'read-only', None))
        self.assertIn('bwrap not found', got['note'])
        self.assertIn('read-only', got['note'])
        self.assertFalse(sb.check_write(got, os.path.join(self.scratch, 'a.txt'))['allowed'])
        self.assertIn('bwrap not found', sb.check_write(got, self.repo)['reason'])

    def test_with_edits_on_the_sandbox_error_is_not_needed_and_writes_are_open(self):
        got = sb.resolve_policy(True, 'developer', self.scratch, sandbox_error='x')
        self.assertEqual(got['mode'], 'open')
        self.assertTrue(sb.check_write(got, os.path.join(self.repo, 'f.py'))['allowed'])

    def test_writes_are_allowed_only_inside_the_scratch_folder(self):
        self.assertTrue(sb.check_write(self.off, os.path.join(self.scratch, 'notes.txt'))['allowed'])
        self.assertTrue(sb.check_write(self.off, os.path.join(self.scratch, 'sub', 'deep', 'x'))['allowed'])
        self.assertTrue(sb.check_write(self.off, self.scratch)['allowed'])
        for path in (os.path.join(self.repo, 'f.py'), self.repo, os.path.join(self.tmp.name, 'elsewhere.txt'),
                     os.path.join(self.tmp.name, 'scratch-sibling', 'x')):
            with self.subTest(path=path):
                got = sb.check_write(self.off, path)
                self.assertFalse(got['allowed'])
                self.assertIn('scratch', got['reason'])

    def test_a_dot_dot_path_or_a_link_out_of_the_scratch_folder_is_not_scratch(self):
        self.assertFalse(sb.check_write(self.off, os.path.join(self.scratch, '..', 'repo', 'f.py'))['allowed'])
        link = os.path.join(self.scratch, 'to-repo')
        os.symlink(self.repo, link)
        self.assertFalse(sb.check_write(self.off, os.path.join(link, 'f.py'))['allowed'])

    def test_a_change_reaches_a_repo_only_through_the_pipeline_or_an_allowlisted_command(self):
        self.assertTrue(sb.check_change(self.off, 'pipeline', 'queue_reviewed_task')['allowed'])
        self.assertTrue(sb.check_change(self.off, 'allowlist', 'record_sale', allowlist=['record_sale'])['allowed'])
        for route, command, allow in (('pipeline', 'other_command', ()), ('allowlist', 'record_sale', ()), ('allowlist', 'record_sale', ['x']),
                                      ('git', 'push', ['push']), ('allowlist', 'queue_reviewed_task', ())):
            with self.subTest(route=route, command=command):
                got = sb.check_change(self.off, route, command, allowlist=allow)
                self.assertFalse(got['allowed'])
                self.assertIn('queue_reviewed_task', got['reason'])

    def test_a_read_only_chat_refuses_even_the_pipeline_and_an_open_chat_allows_a_change(self):
        ro = sb.resolve_policy(False, None, self.scratch, sandbox_error='no sandbox')
        self.assertFalse(sb.check_change(ro, 'pipeline', 'queue_reviewed_task')['allowed'])
        self.assertTrue(sb.check_change(sb.resolve_policy(True, None, self.scratch), 'git', 'commit')['allowed'])

    def test_the_scratch_folder_is_the_one_scratch_manager_owns(self):
        made = os.path.join(self.tmp.name, 'owned', SID)
        with mock.patch.object(sb.scratch_manager, 'ensure_scratch_dir', return_value=Path(made)) as ensure:
            got = sb.scratch_dir_for(SID)
        ensure.assert_called_once_with(SID)
        self.assertEqual(got, made)

    def test_the_policy_module_starts_nothing_and_the_model_clients_do_not_use_it(self):
        here = Path(__file__).parent
        text = (here / 'chat_sandbox.py').read_text(encoding='utf-8')
        for word in ('subprocess', 'socket', 'requests', 'os.system'):
            self.assertNotIn('import ' + word, text)
        for fn in ('claude_client.py', 'local_tool_client.py'):
            self.assertNotIn('chat_sandbox', (here / fn).read_text(encoding='utf-8'), fn)


def _session(**extra):
    root = str(app.CORE_REPO_ROOT)
    base = {
        'id': SID, 'provider': 'claude', 'model': None, 'effort': None, 'roots': [root], 'repoRoot': root, 'instancesDir': None,
        'claudeSessionId': None, 'transcript': [], 'status': 'active', 'startedAt': '2026-10-18T00:00:00Z', 'endedAt': None, 'reserved': False,
    }
    base.update(extra)
    return base


class EditsStateAndRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.storage = Path(self.tmp.name)
        patcher = mock.patch.object(app, 'CHAT_STORAGE_DIR', self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.app.test_client()

    def store(self, **extra):
        chat_sessions._write_sessions(self.storage, {SID: _session(**extra)})

    def test_a_new_chat_has_edits_off(self):
        self.store()
        got = self.client.get('/api/chat/' + SID + '/edits')
        self.assertEqual(got.status_code, 200)
        body = got.get_json()
        self.assertEqual((body['ok'], body['edits'], body['policy']['mode'], body['policy']['mark']), (True, False, 'sandbox', None))

    def test_turning_edits_on_persists_the_flag_the_note_and_shows_the_red_mark(self):
        self.store()
        got = self.client.patch('/api/chat/' + SID + '/edits', json={'on': True})
        self.assertEqual(got.status_code, 200)
        body = got.get_json()
        self.assertEqual((body['edits'], body['policy']['mode'], body['policy']['mark']), (True, 'open', 'red'))
        stored = chat_sessions.get_session(self.storage, SID)
        self.assertIs(stored['edits'], True)
        self.assertEqual(stored['transcript'][-1], {'role': 'system', 'text': 'Edits turned on (red mark)'})
        again = self.client.get('/api/chat/' + SID + '/edits').get_json()
        self.assertEqual((again['edits'], again['policy']['mark']), (True, 'red'))

    def test_turning_edits_off_again_persists_and_notes(self):
        self.store(edits=True)
        body = self.client.patch('/api/chat/' + SID + '/edits', json={'on': False}).get_json()
        self.assertEqual((body['edits'], body['policy']['mode']), (False, 'sandbox'))
        stored = chat_sessions.get_session(self.storage, SID)
        self.assertIs(stored['edits'], False)
        self.assertEqual(stored['transcript'][-1]['text'], 'Edits turned off (read-only)')

    def test_a_cletus_profession_cannot_turn_edits_on_and_nothing_is_written(self):
        self.store(profession='property-forager')
        got = self.client.patch('/api/chat/' + SID + '/edits', json={'on': True})
        self.assertEqual(got.status_code, 403)
        self.assertIn('always off', got.get_json()['error'])
        stored = chat_sessions.get_session(self.storage, SID)
        self.assertNotIn('edits', stored)
        self.assertEqual(stored['transcript'], [])
        self.assertEqual(self.client.patch('/api/chat/' + SID + '/edits', json={'on': False}).status_code, 200)

    def test_a_bad_body_an_unknown_chat_and_an_ended_chat_are_refused(self):
        self.store()
        for body in ({}, {'on': 'yes'}, {'on': 1}, {'on': None}):
            with self.subTest(body=body):
                self.assertEqual(self.client.patch('/api/chat/' + SID + '/edits', json=body).status_code, 400)
        self.assertEqual(self.client.patch('/api/chat/nope/edits', json={'on': True}).status_code, 404)
        self.assertEqual(self.client.get('/api/chat/nope/edits').status_code, 404)
        self.store(status='ended')
        self.assertEqual(self.client.patch('/api/chat/' + SID + '/edits', json={'on': True}).status_code, 404)
        self.assertNotIn('edits', chat_sessions.get_session(self.storage, SID))

    def test_set_edits_itself_keeps_a_locked_profession_off_and_refuses_an_ended_chat(self):
        self.store(profession='property-forager')
        result = chat_sessions.set_edits(self.storage, SID, True)
        self.assertIs(result['session']['edits'], False)
        self.assertEqual((result['policy']['edits'], result['policy']['mark']), (False, None))
        self.assertEqual(result['session']['transcript'][-1]['text'], 'Edits turned off (read-only)')
        self.store(status='ended')
        self.assertIsNone(chat_sessions.set_edits(self.storage, SID, True))
        self.assertNotIn('edits', chat_sessions.get_session(self.storage, SID))

    def test_set_edits_returns_none_for_an_unknown_chat_and_writes_nothing_outside_the_storage_dir(self):
        self.assertIsNone(chat_sessions.set_edits(self.storage, 'missing', True))
        self.store()
        chat_sessions.set_edits(self.storage, SID, True)
        names = sorted(p.name for p in self.storage.iterdir())
        self.assertNotIn('scratch', names)


if __name__ == '__main__':
    unittest.main()
