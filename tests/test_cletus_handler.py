'''Tests for cletus_handler: the reword pass, the double block, the frozen state, held replies, escalation and the ledger.'''
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config as cdc  # noqa: E402
import cletus_handler  # noqa: E402


class HandlerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = os.path.join(tmp.name, 'outcome-ledger.jsonl')
        patch = mock.patch.object(cdc, 'load', return_value={'outcome_ledger_path': self.ledger})
        patch.start()
        self.addCleanup(patch.stop)
        self.status = mock.patch.object(cdc, 'set_status')
        self.set_status = self.status.start()
        self.addCleanup(self.status.stop)

    def run_handler(self, **fakes):
        kwargs = dict(is_frozen=lambda: False, generate=lambda text: 'draft reply',
                      reword=lambda draft: 'reworded reply', privacy_ok=lambda text: True,
                      send=mock.Mock(), file_task=mock.Mock(), requests_add=mock.Mock(return_value=True),
                      held_notice=lambda draft, message_id: None)
        kwargs.update(fakes)
        return cletus_handler.handle_member_request('m-1', 'hello there', **kwargs), kwargs

    def ledger_lines(self):
        with open(self.ledger, encoding='utf-8') as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_reword_pass_answers_after_one_reword(self):
        privacy = mock.Mock(side_effect=lambda text: text == 'reworded reply')
        result, kw = self.run_handler(privacy_ok=privacy)
        self.assertEqual(result, {'outcome': 'answered', 'reason': 'reworded_after_privacy_block', 'message_id': 'm-1'})
        self.assertEqual(privacy.call_count, 2)
        kw['send'].assert_called_once_with('reworded reply')
        self.assertEqual(self.ledger_lines()[0]['outcome'], 'answered')

    def test_both_drafts_blocked_declines_and_sends_nothing(self):
        send = mock.Mock()
        requests_add = mock.Mock(return_value=True)
        result, _ = self.run_handler(privacy_ok=lambda text: False, send=send, requests_add=requests_add)
        self.assertEqual(result, {'outcome': 'declined', 'reason': 'privacy_blocked_after_reword', 'message_id': 'm-1'})
        send.assert_not_called()
        requests_add.assert_not_called()

    def test_frozen_makes_no_draft_and_no_send(self):
        generate = mock.Mock(return_value='draft reply')
        send = mock.Mock()
        result, _ = self.run_handler(is_frozen=lambda: True, generate=generate, send=send)
        self.assertEqual(result, {'outcome': 'no-action', 'reason': 'frozen', 'message_id': 'm-1'})
        generate.assert_not_called()
        send.assert_not_called()
        self.assertEqual(self.ledger_lines()[0]['reason'], 'frozen')

    def test_ledger_holds_no_message_text(self):
        self.run_handler()
        with open(self.ledger, encoding='utf-8') as f:
            text = f.read()
        self.assertNotIn('hello there', text)
        self.assertNotIn('draft reply', text)

    def test_generation_failure_escalates(self):
        def boom(text):
            raise RuntimeError('model down')
        requests_add = mock.Mock(return_value=True)
        send = mock.Mock()
        result, _ = self.run_handler(generate=boom, requests_add=requests_add, send=send)
        self.assertEqual(result['outcome'], 'asked')
        self.assertEqual(result['reason'], 'escalated_to_ceo')
        requests_add.assert_called_once()
        send.assert_not_called()

    def test_escalation_failure_declines_and_sets_error_status(self):
        def boom(text):
            raise RuntimeError('model down')
        requests_add = mock.Mock(side_effect=OSError('disk full'))
        result, _ = self.run_handler(generate=boom, requests_add=requests_add)
        self.assertEqual(result, {'outcome': 'declined', 'reason': 'escalation_failed', 'message_id': 'm-1'})
        self.assertEqual(self.set_status.call_args[0][0], 'error')

    def test_held_reply_sends_the_fixed_line_only(self):
        send = mock.Mock()
        result, _ = self.run_handler(held_notice=lambda draft, message_id: 'HELD LINE', send=send)
        self.assertEqual(result['outcome'], 'declined')
        self.assertEqual(result['reason'], 'held_by_safety_check')
        send.assert_called_once_with('HELD LINE')


if __name__ == '__main__':
    unittest.main()
