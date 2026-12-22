'''Tests for Cletus's read-only status report. Run with: python -m unittest test_cletus_status'''
import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_voice
import asyncio
import datetime
import json
import os
import tempfile
import types
import unittest
from unittest import mock

import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_reply as cr
import cletus_community_profile as ccp
import cletus_status as cs
import outgoing_filter as of

ANSWERS = {
    '/api/instances': [{'instanceId': 'w1', 'currentTaskId': 'fix-the-thing', 'currentPass': 'review', 'projectLabel': 'alpha'},
                       {'instanceId': 'w2', 'currentTaskId': None},
                       {'instanceId': 'w3', 'currentTaskId': 'old', 'stale': True}],
    '/api/owner-holds': {'rows': [{'mode': 'on', 'project': 'alpha', 'question': 'Older question?', 'ageS': 900},
                                  {'mode': 'on', 'project': 'beta', 'question': 'Newer question?', 'ageS': 5},
                                  {'mode': 'off', 'project': 'beta', 'question': 'Not held?', 'ageS': 1}]},
}


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # these tests are not about the freeze (an unconfigured freeze reads as frozen)
    cletus_guard_test_support.hermetic_guard_module()
    # These tests must not read this machine's voice file or file a task about it.
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class StatusTests(unittest.TestCase):
    def test_busy_lanes_and_waiting_items_are_named(self):
        head, lines = cs.busy_lanes(ANSWERS.get)
        self.assertEqual((head, lines), ('Busy lanes: 1', ['w1 (review, alpha): fix-the-thing']))
        head, lines = cs.waiting_on_owner(ANSWERS.get)
        self.assertEqual(lines, ['beta: Newer question?', 'alpha: Older question?'])

    def test_lane_free_is_true_when_a_worker_has_no_task(self):
        self.assertIs(cs.lane_free(ANSWERS.get), True)

    def test_lane_free_ignores_stale_free_workers(self):
        self.assertIs(cs.lane_free(lambda path: [{'instanceId': 's', 'currentTaskId': None, 'stale': True}]), False)

    def test_lane_free_is_false_when_all_are_busy(self):
        self.assertIs(cs.lane_free(lambda path: [{'instanceId': 'b', 'currentTaskId': 'x'}]), False)

    def test_lane_free_is_false_when_there_are_no_workers(self):
        self.assertIs(cs.lane_free(lambda path: []), False)

    def test_lane_free_raises_when_the_read_fails(self):
        def down(path):
            raise OSError('connection refused')
        with self.assertRaises(OSError):
            cs.lane_free(down)

    def test_a_long_list_says_how_many_more(self):
        rows = [{'mode': 'on', 'project': 'p', 'question': str(n), 'ageS': n} for n in range(cs.LIST_LINES + 3)]
        head, lines = cs.waiting_on_owner(lambda path: {'rows': rows})
        self.assertIn(str(len(rows)), head)
        self.assertEqual(lines[-1], 'and 3 more')

    def test_only_todays_merges_are_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = os.path.join(tmp, 'queue', 'done')
            os.makedirs(done)
            now = datetime.datetime.now().astimezone()
            for name, when in (('today', now), ('earlier', now - datetime.timedelta(days=2))):
                with open(os.path.join(done, name + '.json'), 'w') as f:
                    json.dump({'title': name + ' work', 'mergedAt': when.isoformat()}, f)
            projects = os.path.join(tmp, 'projects.json')
            with open(projects, 'w') as f:
                json.dump([{'label': 'alpha', 'pipelineDir': tmp}], f)
            self.assertEqual(cs.merged_today(projects), (f'{cs.BUILT}: 1 (newest first)', ['By project: alpha 1', 'alpha: today work']))

    def test_an_unreachable_part_says_so_and_the_others_still_report(self):
        def down():
            raise OSError('connection refused')
        with self.assertLogs('cletus_status', level='ERROR'):
            text = cs.report((('Busy lanes', down), ('Waiting on the owner', lambda: cs.waiting_on_owner(ANSWERS.get))))
        self.assertIn('Busy lanes: ' + cs.UNSEEN, text)
        self.assertIn('Newer question?', text)

    def test_the_tool_only_reads(self):
        with open(cs.__file__) as f:
            source = f.read()
        for word in ("method=", "data=", "'w'", "'a'", 'os.remove', 'os.replace', 'subprocess'):
            self.assertNotIn(word, source)

    def test_the_report_reaches_the_model_and_the_reply_may_quote_it(self):
        prompts, sent = [], []

        def generate(prompt, num_predict=0):
            prompts.append(prompt)
            return {'response': 'One lane is busy.'}

        async def history(limit=None, before=None):
            for earlier in ():
                yield earlier

        async def send(text, **reply):
            sent.append(text)
            return types.SimpleNamespace(id=1)

        message = types.SimpleNamespace(id=1, to_reference=lambda **k: 'ref', content='what is running?', author=types.SimpleNamespace(id=222, bot=False),
                                        channel=types.SimpleNamespace(id=1, name='c', send=send, history=history))
        verdict = types.SimpleNamespace(blocked=False)
        with mock.patch.object(of, 'check', return_value=verdict) as check:
            asyncio.run(cr.make_handler('222', generate, lambda: 'Busy lanes: 1').reply(message))
        self.assertIn('Busy lanes: 1', prompts[0])
        self.assertEqual(sent, ['One lane is busy.'])
        self.assertEqual(check.call_args.kwargs, {'allowed': 'Busy lanes: 1\n'})


class QuotingTests(unittest.TestCase):
    TITLE = 'Make the hidden margin table load before any offer is shown to sellers'

    def check(self, text, allowed):
        everything_private = lambda t: [of.Span(0, len(t), 'private_code')]
        with mock.patch.object(of, '_private_spans', everything_private), mock.patch.object(of, '_client_spans', lambda t: []), \
                mock.patch.object(of, '_log_block'):
            return of.check(text, allowed=allowed)

    def test_private_text_quoted_from_the_report_passes(self):
        self.assertFalse(self.check(self.TITLE, 'Merged today: 1\n- alpha: ' + self.TITLE).blocked)

    def test_private_text_from_anywhere_else_is_still_blocked(self):
        self.assertTrue(self.check(self.TITLE, 'Busy lanes: 0').blocked)

    def test_a_secret_or_email_in_the_report_is_still_blocked(self):
        for text in ('write to someone@example.com', 'use sk-ant-' + 'A' * 30):
            self.assertTrue(self.check(text, text).blocked)


class PartOfTheSystemTests(unittest.TestCase):
    def test_the_rules_say_he_is_part_of_it_and_what_we_means(self):
        for words in ('You are part of the system', "'We' means the owner, you and the system", 'what we built today'):
            self.assertIn(words, ccp.RULES)

    def test_the_counts_cover_what_is_past_the_listed_titles(self):
        with tempfile.TemporaryDirectory() as root:
            done = os.path.join(root, 'queue', 'done')
            os.makedirs(done)
            now = datetime.datetime.now().astimezone()
            for i in range(cs.LIST_LINES + 3):
                with open(os.path.join(done, f'{i}.json'), 'w') as f:
                    json.dump({'title': f't{i}', 'mergedAt': now.isoformat()}, f)
            projects = os.path.join(root, 'projects.json')
            with open(projects, 'w') as f:
                json.dump([{'label': 'alpha', 'pipelineDir': root}], f)
            head, lines = cs.merged_today(projects, now)
        self.assertIn(f': {cs.LIST_LINES + 3} ', head)
        self.assertEqual(lines[0], f'By project: alpha {cs.LIST_LINES + 3}')


if __name__ == '__main__':
    unittest.main()
