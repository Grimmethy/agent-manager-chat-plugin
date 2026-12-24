"""Tests for cletus_calendar. Run: .venv/bin/python -m unittest test_cletus_calendar -v"""
import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME; also loads the live-service guard
import unittest
from datetime import date, datetime, timedelta, timezone

import cletus_calendar


class AddBusinessDaysTest(unittest.TestCase):
    def test_thursday_plus_three_crosses_a_weekend(self):
        self.assertEqual(cletus_calendar.add_business_days(date(2026, 12, 17), 3), date(2026, 12, 22))

    def test_saturday_start_moves_to_monday(self):
        self.assertEqual(cletus_calendar.add_business_days(date(2026, 12, 19), 1), date(2026, 12, 21))

    def test_span_crossing_a_weekend_with_smaller_count(self):
        self.assertEqual(cletus_calendar.add_business_days(date(2026, 12, 17), 2), date(2026, 12, 21))

    def test_zero_returns_the_start_date(self):
        self.assertEqual(cletus_calendar.add_business_days(date(2026, 12, 19), 0), date(2026, 12, 19))

    def test_negative_n_raises(self):
        with self.assertRaises(ValueError):
            cletus_calendar.add_business_days(date(2026, 12, 17), -1)


class NowContextTest(unittest.TestCase):
    def test_frozen_aware_datetime_gives_weekday_zone_and_business_days(self):
        zone = timezone(timedelta(hours=3), "TEST")
        text = cletus_calendar.now_context(datetime(2026, 12, 17, 14, 5, tzinfo=zone))
        self.assertIn("Thursday, 2026-12-17", text)
        self.assertIn("TEST", text)
        self.assertIn("+3 Tuesday 2026-12-22", text)

    def test_block_is_three_lines(self):
        zone = timezone(timedelta(hours=3), "TEST")
        lines = cletus_calendar.now_context(datetime(2026, 12, 17, 14, 5, tzinfo=zone)).splitlines()
        self.assertEqual(len(lines), 3)

    def test_none_falls_back_to_the_host_clock(self):
        text = cletus_calendar.now_context()
        self.assertEqual(len(text.splitlines()), 3)
        self.assertTrue(text.startswith("Today is "))


if __name__ == "__main__":
    unittest.main()
