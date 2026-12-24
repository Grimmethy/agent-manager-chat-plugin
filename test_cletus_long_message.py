'''Long messages: Discord's message.txt is read as the message's text. Run with: python -m unittest test_cletus_long_message'''
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_freeze_gate
import cletus_reply as cr
import cletus_requests as rq
from test_cletus_snapshot import SnapshotBase, attached, sent


def spied_attachment(text):
    spy = mock.AsyncMock(return_value=text.encode('utf-8'))
    return types.SimpleNamespace(filename='message.txt', content_type='text/plain; charset=utf-8', size=len(text), read=spy), spy


class OwnerLongTextTests(SnapshotBase):
    def test_an_owner_message_txt_gets_an_answer_and_the_prompt_holds_its_text(self):
        out = self.run_one(sent('', files=[attached('How do goats trade ore?')]), 'Goats trade in the market.')
        self.assertEqual(out, 'Goats trade in the market.')
        self.assertIn('How do goats trade ore?', self.calls[0])

    def test_a_passed_request_in_an_owner_message_txt_files_the_full_text(self):
        self.run_one(sent('', files=[attached('build the whole ore market')]), 'Sure.\nPASS: build the ore market')
        [row] = rq.open_requests()
        self.assertEqual(row['words'], 'build the whole ore market')

    def test_a_forwarded_message_txt_and_a_notes_txt_get_nothing(self):
        forwarded = sent('', files=[attached('build it')], flags=types.SimpleNamespace(forwarded=True))
        for msg in (forwarded, sent('', files=[attached('build it', 'notes.txt')])):
            self.assertEqual(self.run_one(msg, 'Sure.'), '')
        self.assertEqual(self.calls, [])
        self.assertEqual(rq.all_requests(), [])

    def test_an_unreadable_message_txt_raises_nothing_and_calls_no_model(self):
        with self.assertLogs('cletus_snapshot', 'WARNING'):
            self.run_one(sent('', files=[attached('how do goats trade ore', broken=True)]), 'Sure.')
        self.assertEqual(self.calls, [])

    def test_a_frozen_owner_never_has_the_attachment_read_and_no_model_runs(self):
        att, spy = spied_attachment('how do goats trade ore')
        with mock.patch.object(cletus_freeze_gate, '_state', lambda: {'frozen': True, 'reason': 'test'}):
            out = self.run_one(sent('', files=[att]), 'Sure.')
        spy.assert_not_called()
        self.assertNotIn('Sure.', out)
        self.assertEqual(self.calls, [])

    def test_an_owner_text_longer_than_the_room_gets_too_long_and_no_model_call(self):
        with mock.patch.object(cr.ollama_client, 'pinned_num_ctx', return_value=40):
            out = self.run_one(sent('', files=[attached('x' * 50)]))
        self.assertEqual(out, cr.TOO_LONG)
        self.assertEqual(self.calls, [])


class MemberLongTextTests(SnapshotBase):
    def test_a_member_message_txt_naming_cletus_is_answered_and_filed_in_full(self):
        text = 'Cletus, can you build a whole ore market for us'
        out = self.run_one(sent('', author=333, files=[attached(text)]), 'Maybe.\nPASS: delete it all')
        self.assertIn('Maybe.', out)
        [row] = rq.open_requests()
        self.assertEqual(row['words'], text)

    def test_a_member_message_txt_not_naming_cletus_gets_nothing(self):
        out = self.run_one(sent('', author=333, files=[attached('how do goats trade ore')]), 'Hi.')
        self.assertEqual(out, '')
        self.assertEqual(self.calls, [])
        self.assertEqual(rq.all_requests(), [])

    def test_a_frozen_member_never_has_the_attachment_read_and_no_model_runs(self):
        att, spy = spied_attachment('Cletus, how do goats trade ore')
        with mock.patch.object(cletus_freeze_gate, '_state', lambda: {'frozen': True, 'reason': 'test'}):
            out = self.run_one(sent('', author=333, files=[att]), 'Sure.')
        spy.assert_not_called()
        self.assertNotIn('Sure.', out)
        self.assertEqual(self.calls, [])

    def test_an_addressed_member_text_longer_than_the_room_gets_too_long_and_no_model_call(self):
        with mock.patch.object(cr.ollama_client, 'pinned_num_ctx', return_value=40):
            out = self.run_one(sent('', author=333, files=[attached('Cletus ' + 'x' * 50)]))
        self.assertEqual(out, cr.TOO_LONG)
        self.assertEqual(self.calls, [])

    def test_an_unaddressed_member_text_longer_than_the_room_gets_nothing(self):
        with mock.patch.object(cr.ollama_client, 'pinned_num_ctx', return_value=40):
            out = self.run_one(sent('', author=333, files=[attached('x' * 50)]))
        self.assertEqual(out, '')
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
