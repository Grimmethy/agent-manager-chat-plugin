'''Tests for the failed grill round ledger (cletus_grill_failures) and its wiring in cletus_grill_flow._next_round. Fakes only: no Discord, no model.'''
import asyncio
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_grill_failures as failures  # noqa: E402
import cletus_grill_flow as flow  # noqa: E402
import cletus_grill_store as store  # noqa: E402
import cletus_guard_test_support  # noqa: E402

KEY = '42'
OWNER = '7' * 18
MEMBER = '5' * 18
REPEAT_REPLY = '1. Who is it for?\nRecommended: everyone'
UNREADABLE = 'just chatting'


class _Send:
    def __init__(self):
        self.sent = []

    async def __call__(self, message, text):
        self.sent.append(text)
        return None


class _Generate:
    def __init__(self, replies=(), raises=None):
        self.replies = list(replies)
        self.raises = raises
        self.calls = 0

    def __call__(self, prompt):
        self.calls += 1
        if self.raises is not None:
            raise self.raises
        return {'response': self.replies.pop(0)}


class _Author:
    def __init__(self, id_):
        self.id = id_
        self.bot = False


class _Channel:
    id = 42
    parent_id = None


class _Message:
    def __init__(self, author_id):
        self.id = 9
        self.author = _Author(author_id)
        self.content = 'a remark'
        self.channel = _Channel()
        self.webhook_id = None


class FailureBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name
        cletus_guard_test_support.hermetic_guard(self)
        self.send = _Send()

    def fresh_rec(self):
        return store.start_grill(self.state, KEY, 'a new idea', OWNER)

    def repeat_rec(self):
        store.start_grill(self.state, KEY, 'a new idea', OWNER)
        store.add_round(self.state, KEY, [{'id': 'q1', 'text': 'Who is it for?', 'recommended_answer': 'everyone'}])
        return store.read_open_grill(self.state, KEY)

    def run_round(self, rec, generate):
        return asyncio.run(flow._next_round(None, self.state, KEY, rec, self.send, generate))

    def ledger(self):
        with open(failures.ledger_path(self.state), encoding='utf-8') as f:
            return [json.loads(line) for line in f.read().splitlines() if line.strip()]


class UnreadableTwice(FailureBase):
    def test_second_unreadable_reply_passes_on_once(self):
        gen = _Generate([UNREADABLE, UNREADABLE])
        self.assertTrue(self.run_round(self.fresh_rec(), gen))
        self.assertEqual(self.send.sent, [failures.PASSING_ON_LINE])
        self.assertEqual(gen.calls, 2)
        [rec] = self.ledger()
        self.assertEqual(rec['reason'], 'grill round failed')
        self.assertEqual(rec['kind'], 'unreadable_twice')
        self.assertEqual(rec['what_failed'], [])
        self.assertEqual(set(rec), {'reason', 'kind', 'round_id', 'what_failed'})


class AllRepeats(FailureBase):
    def test_every_question_a_repeat_passes_on_once(self):
        gen = _Generate([REPEAT_REPLY, REPEAT_REPLY])
        self.run_round(self.repeat_rec(), gen)
        self.assertEqual(self.send.sent, [failures.PASSING_ON_LINE])
        self.assertEqual(gen.calls, 2)
        [rec] = self.ledger()
        self.assertEqual(rec['kind'], 'all_repeats')
        self.assertEqual(rec['what_failed'], ['q1'])


class CountAndGuards(FailureBase):
    def test_count_matches_the_ledger_lines(self):
        rec = self.repeat_rec()
        self.run_round(rec, _Generate([UNREADABLE, UNREADABLE]))
        self.run_round(rec, _Generate([REPEAT_REPLY, REPEAT_REPLY]))
        self.run_round(rec, _Generate([REPEAT_REPLY, REPEAT_REPLY]))
        counts = failures.count_by_kind(self.state)
        self.assertEqual(counts, {'unreadable_twice': 1, 'all_repeats': 2})
        kinds = [r['kind'] for r in self.ledger()]
        for kind, n in counts.items():
            self.assertEqual(n, kinds.count(kind))
        self.assertEqual(self.send.sent, [failures.PASSING_ON_LINE] * 3)

    def test_count_is_zero_without_a_ledger(self):
        self.assertEqual(failures.count_by_kind(self.state), {'unreadable_twice': 0, 'all_repeats': 0})

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            failures.record_failure(self.state, 'r1', 'generate_raised', [])

    def test_passing_on_line_is_one_line(self):
        self.assertNotIn('\n', failures.PASSING_ON_LINE)
        self.assertTrue(failures.PASSING_ON_LINE.strip())

    def test_generate_raised_is_not_recorded(self):
        gen = _Generate(raises=RuntimeError('boom'))
        self.run_round(self.fresh_rec(), gen)
        self.assertEqual(gen.calls, 1)
        self.assertEqual(self.send.sent, [flow.ROUND_FAILED_TEXT])
        self.assertFalse(os.path.exists(failures.ledger_path(self.state)))

    def test_member_remark_in_an_open_grill_calls_no_model(self):
        self.fresh_rec()
        gen = _Generate()
        handled = asyncio.run(flow.handle(_Message(MEMBER), OWNER, self.send, gen, None, self.state))
        self.assertFalse(handled)
        self.assertEqual(gen.calls, 0)
        self.assertFalse(os.path.exists(failures.ledger_path(self.state)))


class RoundIdAndLedgerErrors(FailureBase):
    def test_round_id_is_key_and_next_round_number(self):
        self.run_round(self.repeat_rec(), _Generate([UNREADABLE, UNREADABLE]))
        [rec] = self.ledger()
        self.assertEqual(rec['round_id'], '%s:2' % KEY)

    def test_ledger_write_error_still_passes_on_once(self):
        from unittest import mock
        gen = _Generate([UNREADABLE, UNREADABLE])
        with mock.patch.object(failures, 'record_failure', side_effect=OSError('disk full')):
            self.assertTrue(self.run_round(self.fresh_rec(), gen))
        self.assertEqual(self.send.sent, [failures.PASSING_ON_LINE])
        self.assertEqual(gen.calls, 2)


if __name__ == '__main__':
    unittest.main()
