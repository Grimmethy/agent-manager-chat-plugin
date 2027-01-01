'''Tests for weekly_pace: made-up settings and readings in a scratch folder, and a given clock.'''
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import config
import usage
import weekly_pace

RESET = datetime(2030, 1, 12, 10, 0, tzinfo=timezone.utc)
START = RESET - timedelta(days=7)
NOW = START + timedelta(days=3.5)  # half of the week has passed


class WeeklyPaceTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        for patch in (mock.patch.object(config, 'CORE_REPO_ROOT', self.root),
                      mock.patch.dict(os.environ, {weekly_pace.PATTERN_VAR: str(self.root / '*' / 'plan-usage.json')})):
            patch.start()
            self.addCleanup(patch.stop)

    def settings(self, ahead=None, free=None):
        stored = {weekly_pace.AHEAD_KEY: ahead, weekly_pace.FREE_KEY: free}
        (self.root / 'dashboard-settings.json').write_text(json.dumps({k: v for k, v in stored.items() if v is not None}))

    def reading(self, used, at=NOW, reset=RESET, gateway='gw1'):
        (self.root / gateway).mkdir(exist_ok=True)
        (self.root / gateway / 'plan-usage.json').write_text(json.dumps(
            {'at': at.isoformat().replace('+00:00', 'Z'), 'sevenDay': {'utilization': used, 'resetsAt': int(reset.timestamp())}}))

    def test_without_a_setting_nothing_holds_and_no_reading_is_asked_for(self):
        self.reading(1.0)
        with mock.patch.object(weekly_pace, '_newest', side_effect=AssertionError('read')):
            self.assertEqual(weekly_pace.check(NOW), (None, ''))
            (self.root / 'dashboard-settings.json').write_text('{"claudeDefaultModel": "x"}')
            self.assertEqual(weekly_pace.check(NOW), (None, ''))

    def test_ahead_of_the_week_holds_until_the_week_has_caught_up(self):
        self.settings(ahead=0)
        self.reading(0.75)
        until, why = weekly_pace.check(NOW)
        self.assertEqual(until, START + timedelta(days=5.25))
        self.assertEqual(why, '75% of the weekly allowance is used and 50% of the week has passed')
        self.reading(0.75, at=until)
        self.assertIsNone(weekly_pace.check(until)[0])

    def test_behind_the_week_starts(self):
        self.settings(ahead=0)
        self.reading(0.4)
        self.assertEqual(weekly_pace.check(NOW), (None, ''))

    def test_the_setting_allows_running_ahead(self):
        self.reading(0.75)
        self.settings(ahead=42)  # a quarter of the week
        self.assertIsNone(weekly_pace.check(NOW)[0])
        self.settings(ahead=41)
        self.assertEqual(weekly_pace.check(NOW)[0], NOW + timedelta(hours=1))

    def test_the_share_kept_free_holds_until_the_reset(self):
        self.settings(free=10)
        self.reading(0.89)
        self.assertIsNone(weekly_pace.check(NOW)[0])
        self.reading(0.9)
        self.assertEqual(weekly_pace.check(NOW), (RESET, '90% of the weekly allowance is used and 10% is to stay free for urgent work'))

    def test_with_both_the_later_time_counts(self):
        self.settings(ahead=0, free=10)
        self.reading(0.95)
        self.assertEqual(weekly_pace.check(NOW)[0], RESET)

    def test_a_missing_reading_starts_and_says_so(self):
        self.settings(ahead=0)
        self.assertEqual(weekly_pace.check(NOW), (None, weekly_pace.NO_READING))
        (self.root / 'gw1').mkdir()
        (self.root / 'gw1' / 'plan-usage.json').write_text('{"sevenDay": null}')
        self.assertEqual(weekly_pace.check(NOW), (None, weekly_pace.NO_READING))

    def test_an_old_reading_starts_and_says_so(self):
        self.settings(ahead=0, free=10)
        self.reading(0.99, at=NOW - timedelta(seconds=usage.STALE_AFTER_SECONDS + 1))
        self.assertEqual(weekly_pace.check(NOW), (None, weekly_pace.OLD_READING))
        self.reading(0.99, reset=NOW - timedelta(seconds=1))  # written for a week that is over
        self.assertEqual(weekly_pace.check(NOW), (None, weekly_pace.OLD_READING))

    def test_the_newest_reading_of_all_gateways_counts(self):
        self.settings(ahead=0)
        self.reading(0.9, at=NOW - timedelta(hours=2), gateway='gw1')
        self.reading(0.2, at=NOW - timedelta(hours=1), gateway='gw2')
        self.assertIsNone(weekly_pace.check(NOW)[0])

    def test_a_value_that_is_no_number_in_range_is_not_used_and_is_said(self):
        self.reading(0.99)
        for bad in ('soon', -1, True, 101):
            self.settings(free=bad)
            until, note = weekly_pace.check(NOW)
            self.assertIsNone(until, bad)
            self.assertIn(weekly_pace.FREE_KEY, note)


if __name__ == '__main__':
    unittest.main()
