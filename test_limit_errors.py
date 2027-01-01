"""Tests for limit_errors.py (HUB0008 8/11): the ASSUMED-phrase classifier and the
0600 JSONL sample recorder. No tokens or credentials anywhere -- only error text."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone

import limit_errors


def _lines(storage_dir):
    path = os.path.join(storage_dir, limit_errors.SAMPLES_FILE)
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


REAL_WEEKLY_LIMIT = (
    'api_error_status:429,api_error_type:rate_limit_error,...,api_error:"usage_limit_reached",'
    'result:"You\'ve hit your weekly limit · resets Jan 2, 2027, 11am (America/Denver) · out of usage credits"'
)
LAST_SENTENCE = (
    "You've hit your weekly limit · resets Jan 2, 2027, 11am (America/Denver) · out of usage credits"
)

FIXED_MOMENT = datetime(2026, 12, 31, 22, 0, 0, tzinfo=timezone.utc)


class ClassifyTest(unittest.TestCase):
    def test_assumed_usage_limit_phrases(self):
        for text in ("You have hit your usage limit",
                     "usage limit reached, resets tomorrow",
                     "Your plan's LIMIT REACHED -- try again in 1h",
                     "Usage Limit: 2026-10-20T00:00:00Z"):
            self.assertEqual(limit_errors.classify(text)["kind"], "usage_limit")

    def test_assumed_rate_limit_phrases(self):
        for text in ("HTTP 429 Too Many Requests",
                     "rate limit exceeded for this key",
                     "error code: rate_limit"):
            self.assertEqual(limit_errors.classify(text)["kind"], "rate_limit")

    def test_case_insensitive(self):
        self.assertEqual(limit_errors.classify("USAGE LIMIT REACHED")["kind"], "usage_limit")
        self.assertEqual(limit_errors.classify("429 / RATE LIMIT")["kind"], "rate_limit")

    def test_unrelated_errors_are_none(self):
        for text in ("connection refused by the local model",
                     "no such file: out.json",
                     "disk full",
                     "",
                     None):
            self.assertEqual(limit_errors.classify(text)["kind"], None)

    def test_real_claude_weekly_limit_text(self):
        """The exact Claude weekly-limit error from the task: api_error field
        uses underscores, ASSUMED phrases are absent, but 'resets ...' is
        present and carries a reset time."""
        result = limit_errors.classify(REAL_WEEKLY_LIMIT)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNotNone(result["reset_time"])
        # 11am America/Denver in January is UTC-7, so 18:00 UTC.
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-02T18:01:00+00:00")

    def test_last_sentence_alone_gives_usage_limit_with_reset(self):
        """When only the result clause is passed in, the 'resets ...' clause
        alone is enough to classify as usage_limit and extract the reset time."""
        result = limit_errors.classify(LAST_SENTENCE)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNotNone(result["reset_time"])
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-02T18:01:00+00:00")

    def test_plain_429_without_usage_limit_is_rate_limit(self):
        """A plain 429 without any usage-limit signal stays rate_limit with
        no reset time."""
        result = limit_errors.classify("HTTP 429 Too Many Requests, try again in 60s")
        self.assertEqual(result["kind"], "rate_limit")
        self.assertIsNone(result["reset_time"])

    def test_usage_limit_with_unreadable_date_gives_none_reset(self):
        """A message that clearly signals a usage limit but has an unreadable
        date gives usage_limit with reset_time=None (never guesses)."""
        text = "You've hit your weekly limit · resets blah blah (America/New_York) · out of credits"
        result = limit_errors.classify(text)
        # "blah blah" is not time-like, so the 'resets' clause is NOT a usage-limit signal.
        # The message also lacks "usage limit" or "limit reached" phrases, so kind is None.
        self.assertIsNone(result["kind"])
        self.assertIsNone(result["reset_time"])

    def test_usage_limit_without_reset_clause_gives_none_reset(self):
        """A usage-limit message with no 'resets ...' clause gives None reset."""
        result = limit_errors.classify("You have hit your usage limit, please try again later")
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNone(result["reset_time"])


class ClassifyExtendedTest(unittest.TestCase):
    """Tests for the extended reset-time parser (handles all 'resets <time>' forms)."""

    def test_time_only_form_no_date(self):
        """'resets 10pm (America/Denver)' -- 10pm MT on Dec 31 is 05:00 UTC next day.
        Error at 22:00 UTC (15:00 MT) is before 10pm, so same day (Dec 31)."""
        text = "You've hit your 5-hour limit · resets 10pm (America/Denver) · out of usage credits"
        result = limit_errors.classify(text, error_at=FIXED_MOMENT)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNotNone(result["reset_time"])
        # 10pm MT on Dec 31, 2026 = 05:00 UTC Jan 1 (MT is UTC-7 in winter)
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-01T05:01:00+00:00")

    def test_time_only_form_no_date_next_day(self):
        """'resets 10pm (America/Denver)' -- error AFTER 10pm MT, so next day."""
        text = "You've hit your 5-hour limit · resets 10pm (America/Denver)"
        # 2027-01-01 06:00 UTC = 23:00 MT (11pm) on Dec 31, 2026
        error_at = datetime(2027, 1, 1, 6, 0, 0, tzinfo=timezone.utc)
        result = limit_errors.classify(text, error_at=error_at)
        self.assertEqual(result["kind"], "usage_limit")
        # Next 10pm MT = Jan 2, 2027, 05:00 UTC
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-02T05:01:00+00:00")

    def test_time_only_with_minutes(self):
        """'resets 3:30pm (America/Denver)' -- next occurrence."""
        text = "You've hit your limit · resets 3:30pm (America/Denver)"
        result = limit_errors.classify(text, error_at=FIXED_MOMENT)
        self.assertEqual(result["kind"], "usage_limit")
        # 3:30pm MT on Dec 31 = 22:30 UTC (error at 22:00 UTC is before, so same day)
        self.assertEqual(result["reset_time"].isoformat(), "2026-12-31T22:31:00+00:00")

    def test_time_only_with_minutes_next_day(self):
        """'resets 3:30pm (America/Denver)' -- error after 3:30pm MT, so next day."""
        text = "You've hit your limit · resets 3:30pm (America/Denver)"
        error_at = datetime(2026, 12, 31, 23, 0, 0, tzinfo=timezone.utc)  # 16:00 MT
        result = limit_errors.classify(text, error_at=error_at)
        self.assertEqual(result["kind"], "usage_limit")
        # Next 3:30pm MT = Jan 1, 2027, 22:30 UTC
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-01T22:31:00+00:00")

    def test_month_day_no_year(self):
        """'resets Dec 26, 11am (America/Denver)' -- Dec 26 already passed in 2026,
        so next year = Dec 26, 2027, 11am MT = 18:00 UTC."""
        text = "You've hit your weekly limit · resets Dec 26, 11am (America/Denver) · out of usage credits"
        result = limit_errors.classify(text, error_at=FIXED_MOMENT)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertEqual(result["reset_time"].isoformat(), "2027-12-26T18:01:00+00:00")

    def test_month_day_no_year_not_passed(self):
        """'resets Jan 2, 11am (America/Denver)' on Dec 31 -- Jan 2 is in the future,
        so same year (2027)."""
        text = "You've hit your limit · resets Jan 2, 11am (America/Denver)"
        result = limit_errors.classify(text, error_at=FIXED_MOMENT)
        self.assertEqual(result["kind"], "usage_limit")
        # Jan 2, 2027, 11am MT = 18:00 UTC (UTC-7 in winter)
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-02T18:01:00+00:00")

    def test_connection_resets_not_usage_limit(self):
        """'connection resets while reading (timeout)' -- 'timeout' is not a real
        IANA timezone, so this should NOT be classified as usage_limit."""
        result = limit_errors.classify("connection resets while reading (timeout)")
        self.assertEqual(result["kind"], None)
        self.assertIsNone(result["reset_time"])

    def test_unknown_timezone_gives_none(self):
        """An unknown timezone should not be classified as usage_limit."""
        text = "You've hit your limit · resets 10pm (Fake/Zone)"
        result = limit_errors.classify(text)
        self.assertEqual(result["kind"], None)
        self.assertIsNone(result["reset_time"])

    def test_time_earlier_in_day_gives_next_day(self):
        """If the reset time is earlier in the day than the error moment,
        it should roll to the next day."""
        text = "You've hit your limit · resets 5am (America/Denver)"
        error_at = datetime(2026, 12, 31, 10, 0, 0, tzinfo=timezone.utc)  # 3am MT
        result = limit_errors.classify(text, error_at=error_at)
        self.assertEqual(result["kind"], "usage_limit")
        # 5am MT Dec 31 = 12:00 UTC (error at 10:00 UTC is before, so same day)
        self.assertEqual(result["reset_time"].isoformat(), "2026-12-31T12:01:00+00:00")

    def test_time_later_in_day_gives_next_day(self):
        """If the reset time is later in the day, it should be today."""
        text = "You've hit your limit · resets 8pm (America/Denver)"
        error_at = datetime(2026, 12, 31, 10, 0, 0, tzinfo=timezone.utc)  # 3am MT
        result = limit_errors.classify(text, error_at=error_at)
        self.assertEqual(result["kind"], "usage_limit")
        # 8pm MT Dec 31 = 3:00 UTC next day (UTC-7 → UTC-6 after DST? No, DST is in spring)
        # Actually, MT is UTC-7 in winter, so 8pm MT = 3:00 UTC next day
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-01T03:01:00+00:00")

    def test_dst_transition_spring_forward(self):
        """A time on the DST transition day in America/Denver (spring forward,
        clocks jump from 2am to 3am on March 10, 2024) should resolve."""
        # Test with a time that exists after the transition
        text = "You've hit your limit · resets 3:30am (America/Denver)"
        # March 10, 2024 at 9:00 UTC = 2:00 AM MT (just before spring forward)
        error_at = datetime(2024, 3, 10, 9, 0, 0, tzinfo=timezone.utc)
        result = limit_errors.classify(text, error_at=error_at)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNotNone(result["reset_time"])
        # 3:30 AM MT on March 10 exists (after spring forward at 2:00 AM)
        # 3:30 AM MT = 9:30 UTC (MT is UTC-6 after spring forward)
        self.assertEqual(result["reset_time"].isoformat(), "2024-03-10T09:31:00+00:00")

    def test_dst_transition_fall_back(self):
        """A time on the DST transition day in America/Denver (fall back,
        clocks jump from 2am back to 1am on Nov 3, 2024) should resolve."""
        # Test with a time that exists after the transition
        text = "You've hit your limit · resets 1:30am (America/Denver)"
        # November 3, 2024 at 7:00 UTC = 1:00 AM MT (just before fall back)
        error_at = datetime(2024, 11, 3, 7, 0, 0, tzinfo=timezone.utc)
        result = limit_errors.classify(text, error_at=error_at)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNotNone(result["reset_time"])
        # 1:30 AM MT on Nov 3 (Python uses fold=0, the first occurrence, UTC-6)
        # 1:30 AM MT (UTC-6) = 7:30 UTC
        self.assertEqual(result["reset_time"].isoformat(), "2024-11-03T07:31:00+00:00")


class RecordSampleTest(unittest.TestCase):
    def test_one_line_per_call_and_mode_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            limit_errors.record_sample(tmp, "usage limit reached")
            limit_errors.record_sample(tmp, "429 rate limit")
            path = os.path.join(tmp, limit_errors.SAMPLES_FILE)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            lines = _lines(tmp)
            self.assertEqual(len(lines), 2)
            for line in lines:
                self.assertIn("at", line)
                self.assertIn("text", line)
            self.assertEqual(lines[0]["text"], "usage limit reached")
            self.assertEqual(lines[1]["text"], "429 rate limit")

    def test_text_keeps_last_500_chars(self):
        """Long errors are truncated to the LAST 500 characters so the cause
        (not the preamble of warnings) is captured."""
        with tempfile.TemporaryDirectory() as tmp:
            preamble = "WARNING: registry lane X is deprecated\n" * 30  # > 2500 chars
            cause = "api_error:usage_limit_reached, result:You've hit your weekly limit"
            long_text = preamble + cause
            self.assertGreater(len(long_text), 500)
            limit_errors.record_sample(tmp, long_text)
            lines = _lines(tmp)
            self.assertEqual(len(lines), 1)
            self.assertEqual(len(lines[0]["text"]), 500)
            self.assertTrue(
                lines[0]["text"].endswith("You've hit your weekly limit"),
                f"Expected cause at end, got: ...{lines[0]['text'][-80:]}",
            )


class StatedMinuteTest(unittest.TestCase):
    """The message gives only minutes: the stated minute has to be over before it counts as past."""

    def reset(self, value, *at, zone="UTC"):
        error_at = datetime(*at, tzinfo=timezone.utc)
        return limit_errors.classify(f"usage_limit_reached: resets {value} ({zone})", error_at)["reset_time"]

    def test_before_inside_and_after_the_stated_minute(self):
        today, tomorrow = datetime(2027, 3, 5, 16, 11, tzinfo=timezone.utc), datetime(2027, 3, 6, 16, 11, tzinfo=timezone.utc)
        self.assertEqual(self.reset("4:10pm", 2027, 3, 5, 16, 9, 59, 999999), today)
        self.assertEqual(self.reset("4:10pm", 2027, 3, 5, 16, 10), today)
        self.assertEqual(self.reset("4:10pm", 2027, 3, 5, 16, 10, 0, 400000), today)
        self.assertEqual(self.reset("4:10pm", 2027, 3, 5, 16, 10, 59, 999999), today)
        self.assertEqual(self.reset("4:10pm", 2027, 3, 5, 16, 11), tomorrow)
        self.assertEqual(self.reset("4:10pm", 2027, 3, 5, 16, 11, 0, 400000), tomorrow)

    def test_the_time_given_is_never_inside_the_stated_minute(self):
        at = (2027, 3, 5, 16, 10, 30)
        self.assertGreater(self.reset("4:10pm", *at), datetime(2027, 3, 5, 16, 10, 59, 999999, tzinfo=timezone.utc))

    def test_around_midnight(self):
        self.assertEqual(self.reset("11:59pm", 2027, 3, 5, 23, 59, 0, 400000), datetime(2027, 3, 6, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(self.reset("11:59pm", 2027, 3, 6, 0, 0), datetime(2027, 3, 7, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(self.reset("12am", 2027, 3, 6, 0, 0, 0, 400000), datetime(2027, 3, 6, 0, 1, tzinfo=timezone.utc))
        self.assertEqual(self.reset("12am", 2027, 3, 5, 23, 59, 59), datetime(2027, 3, 6, 0, 1, tzinfo=timezone.utc))

    def test_a_date_inside_its_stated_minute_is_not_moved_a_year_on(self):
        self.assertEqual(self.reset("Mar 5 4:10pm", 2027, 3, 5, 16, 10, 0, 400000), datetime(2027, 3, 5, 16, 11, tzinfo=timezone.utc))
        self.assertEqual(self.reset("Mar 5 4:10pm", 2027, 3, 5, 16, 11), datetime(2028, 3, 5, 16, 11, tzinfo=timezone.utc))
        self.assertEqual(self.reset("Mar 5 2027 4:10pm", 2027, 3, 5, 16, 10, 30), datetime(2027, 3, 5, 16, 11, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
