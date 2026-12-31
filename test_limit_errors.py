"""Tests for limit_errors.py (HUB0008 8/11): the ASSUMED-phrase classifier and the
0600 JSONL sample recorder. No tokens or credentials anywhere -- only error text."""
import json
import os
import tempfile
import unittest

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
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-02T18:00:00+00:00")

    def test_last_sentence_alone_gives_usage_limit_with_reset(self):
        """When only the result clause is passed in, the 'resets ...' clause
        alone is enough to classify as usage_limit and extract the reset time."""
        result = limit_errors.classify(LAST_SENTENCE)
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNotNone(result["reset_time"])
        self.assertEqual(result["reset_time"].isoformat(), "2027-01-02T18:00:00+00:00")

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
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNone(result["reset_time"])

    def test_usage_limit_without_reset_clause_gives_none_reset(self):
        """A usage-limit message with no 'resets ...' clause gives None reset."""
        result = limit_errors.classify("You have hit your usage limit, please try again later")
        self.assertEqual(result["kind"], "usage_limit")
        self.assertIsNone(result["reset_time"])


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


if __name__ == "__main__":
    unittest.main()
