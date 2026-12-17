"""Tests for spend_report.build_report (pure: no file, clock or network).

Run: python -m unittest test_spend_report -v
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import spend_report  # noqa: E402

ACCOUNTS = [
    {"label": "acct-a", "host": "host-a.example", "live": True},
    {"label": "acct-b", "host": "host-b.example", "live": False},
]
WINDOW = {"percent": 40.0, "resetsAt": 5000.0, "reset": False}
USAGE_A = {"fiveHour": WINDOW, "weekly": {"percent": 10.0, "resetsAt": 9000.0, "reset": False}, "stale": False}


class AccountRowsTest(unittest.TestCase):
    def test_each_account_shows_five_hour_and_weekly_from_its_usage(self):
        report = spend_report.build_report(ACCOUNTS, {"acct-a": USAGE_A, "acct-b": USAGE_A}, 0)
        a = report["accounts"][0]
        self.assertEqual((a["label"], a["host"], a["live"], a["status"], a["reason"]), ("acct-a", "host-a.example", True, "ok", None))
        self.assertEqual(a["fiveHour"], WINDOW)
        self.assertEqual(a["weekly"]["percent"], 10.0)
        self.assertFalse(a["stale"])
        self.assertEqual([r["label"] for r in report["accounts"]], ["acct-a", "acct-b"])

    def test_an_account_whose_usage_is_unreadable_is_unknown_with_the_reason(self):
        report = spend_report.build_report(ACCOUNTS, {"acct-a": USAGE_A, "acct-b": None}, 0)
        b = report["accounts"][1]
        self.assertEqual(b["status"], "unknown")
        self.assertIn("no usage snapshot", b["reason"])
        self.assertIsNone(b["fiveHour"])
        self.assertIsNone(b["weekly"])
        self.assertEqual(report["accounts"][0]["status"], "ok")

    def test_an_account_missing_from_the_usages_is_unknown(self):
        report = spend_report.build_report(ACCOUNTS, {}, 0)
        self.assertEqual([r["status"] for r in report["accounts"]], ["unknown", "unknown"])

    def test_a_stale_snapshot_is_flagged_and_still_shown(self):
        report = spend_report.build_report(ACCOUNTS[:1], {"acct-a": dict(USAGE_A, stale=True)}, 0)
        self.assertTrue(report["accounts"][0]["stale"])
        self.assertEqual(report["accounts"][0]["status"], "ok")

    def test_no_accounts_gives_an_empty_list(self):
        self.assertEqual(spend_report.build_report([], {}, 0)["accounts"], [])
        self.assertEqual(spend_report.build_report(None, None, 0)["accounts"], [])


class LanesAndWarningTest(unittest.TestCase):
    def test_the_warning_shows_only_above_three_lanes(self):
        flags = {n: spend_report.build_report([], {}, n)["costWarning"]["active"] for n in (0, 1, 3, 4, 10)}
        self.assertEqual(flags, {0: False, 1: False, 3: False, 4: True, 10: True})
        warn = spend_report.build_report([], {}, 4)["costWarning"]
        self.assertEqual(warn["aboveLanes"], 3)
        self.assertIn("heavy cost", warn["text"])
        self.assertIsNone(spend_report.build_report([], {}, 3)["costWarning"]["text"])

    def test_the_lane_count_is_passed_through_and_a_bad_one_is_data(self):
        self.assertEqual(spend_report.build_report([], {}, 7)["lanes"], {"count": 7, "reason": None})
        for bad in (None, -1, 2.5, "3", True):
            lanes = spend_report.build_report([], {}, bad)["lanes"]
            self.assertIsNone(lanes["count"], bad)
            self.assertTrue(lanes["reason"], bad)
            self.assertFalse(spend_report.build_report([], {}, bad)["costWarning"]["active"], bad)

    def test_a_missing_count_says_it_was_not_given_and_a_bad_one_says_it_is_not_a_number(self):
        self.assertIn("did not give", spend_report.build_report([], {}, None)["lanes"]["reason"])
        self.assertIn("whole number", spend_report.build_report([], {}, "x")["lanes"]["reason"])

    def test_the_constant_is_three(self):
        self.assertEqual(spend_report.COST_WARNING_ABOVE_LANES, 3)


class ProfessionsTest(unittest.TestCase):
    def test_per_profession_spend_is_not_recorded_yet(self):
        self.assertEqual(spend_report.build_report(ACCOUNTS, {}, 0)["professions"], {"status": "not recorded yet", "items": []})

    def test_the_report_carries_no_token_or_path(self):
        accounts = [{"label": "acct-a", "host": "h.example", "live": True, "tokenFile": "/x/tok", "token": "FAKE-SECRET"}]
        body = json.dumps(spend_report.build_report(accounts, {"acct-a": USAGE_A}, 1))
        self.assertNotIn("FAKE-SECRET", body)
        self.assertNotIn("tokenFile", body)
        self.assertNotIn("/x/tok", body)


if __name__ == "__main__":
    unittest.main()
