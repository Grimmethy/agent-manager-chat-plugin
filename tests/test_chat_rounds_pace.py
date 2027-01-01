'''The wiring of weekly_pace into chat_rounds, on the real chat store and hand-over queue of test_chat_rounds, with a faked clock.'''
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import chat_rounds
import weekly_pace
from tests import test_chat_rounds

RESET = datetime(2030, 1, 12, 10, 0, tzinfo=timezone.utc)
NOW = RESET - timedelta(days=3.5)
UNTIL = RESET - timedelta(days=1.75)  # 75% used: the week has caught up after 5.25 days


class ChatRoundsPaceTest(test_chat_rounds.ChatRoundsTest):
    def setUp(self):
        super().setUp()
        self.now, self.timers = NOW, []
        (self.root / 'core').mkdir(exist_ok=True)
        for patch in (mock.patch.dict(os.environ, {weekly_pace.PATTERN_VAR: str(self.root / 'usage' / '*.json')}),
                      mock.patch.object(chat_rounds, '_now', lambda: self.now),
                      mock.patch.object(chat_rounds, '_start_timer', lambda delay, fn, *args: self.timers.append((delay, fn, args))),
                      mock.patch.dict(chat_rounds._timers, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def pace(self, used, at=None):
        (self.root / 'core' / 'dashboard-settings.json').write_text(json.dumps({weekly_pace.AHEAD_KEY: 0}))
        (self.root / 'usage').mkdir(exist_ok=True)
        (self.root / 'usage' / 'gw.json').write_text(json.dumps(
            {'at': (at or self.now).isoformat(), 'sevenDay': {'utilization': used, 'resetsAt': int(RESET.timestamp())}}))

    def handed_over(self):
        '''One answer has come back to the manager while its switch was off; now the switch is on.'''
        self.script = {self.manager: [f'handoff {self.one}: look']}
        self.say()
        self.wait(lambda: any(r['state'] == 'sent' for r in self.rows()))
        self.settle()
        self.on()

    def label(self):
        return chat_rounds.status(self.storage)[self.manager]['label']

    def check(self):
        sent = chat_rounds.check(self.storage)
        if sent:
            self.wait(lambda: self.rounds())
        return sent

    def test_ahead_of_the_week_holds_says_until_when_and_wakes_once(self):
        self.pace(0.75)
        self.handed_over()
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.label(), 'The rounds hold back until 2030-01-10 16:00 UTC: 75% of the weekly allowance is used and 50% '
                                       'of the week has passed. The next round then starts by itself')
        self.assertEqual([delay for delay, _, _ in self.timers], [(UNTIL - NOW).total_seconds()])
        self.now = UNTIL
        self.pace(0.75)
        _, wake, args = self.timers[0]
        wake(*args)
        self.wait(lambda: self.rounds())

    def test_behind_the_week_starts(self):
        self.pace(0.2)
        self.handed_over()
        self.assertEqual(self.check(), 1)
        self.assertEqual(self.timers, [])

    def test_an_old_reading_starts_and_the_status_says_so(self):
        self.pace(0.99, at=NOW - timedelta(days=1))
        self.handed_over()
        self.assertIn(weekly_pace.OLD_READING, self.label())
        self.assertEqual(self.check(), 1)

    def test_the_owners_switch_starts_a_round_that_is_held(self):
        self.pace(0.99)
        self.handed_over()
        self.assertEqual(chat_rounds.check(self.storage, self.manager, forced=True), 1)
        self.wait(lambda: self.rounds())  # ready() asks again just before it is sent, and lets it through

    def test_a_round_is_asked_again_just_before_it_is_sent(self):
        self.pace(0.99)
        self.handed_over()
        with self.assertRaisesRegex(RuntimeError, 'hold back'):
            chat_rounds.ready(self.storage, {'to_chat': self.manager, 'id': f'round-{self.manager}-after-x-1'})

    def test_the_round_after_a_usage_limit_is_paced_too(self):
        self.pace(0.99)
        self.script = {self.manager: [self.limit_error('Jan 5 2027 11am')]}
        self.on()
        self.say()
        self.settle()
        self.assertEqual(self.check(), 0)
        self.assertIn('The rounds hold back until', self.label())

    def test_a_message_of_the_owner_is_not_held(self):
        self.pace(0.99)
        self.on()
        self.say()
        self.assertEqual(self.log, [self.manager])


for name in dir(test_chat_rounds.ChatRoundsTest):  # the tests of the base class run in their own file
    if name.startswith('test_') and name not in ChatRoundsPaceTest.__dict__:
        setattr(ChatRoundsPaceTest, name, None)


if __name__ == '__main__':
    unittest.main()
