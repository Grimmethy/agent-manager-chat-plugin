"""Route tests for routes/spend_report.py: GET /api/chat/spend-report.

Flask test client against a tmp CHAT_STORAGE_DIR and a tmp AM_STATUSLINE_DIR (same patterns as test_accounts_routes.py).
Only fake token strings are used; no live call is made.

Run: python -m unittest test_spend_report_routes -v
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import accounts  # noqa: E402

FAKE_TOKEN = "FAKE-TOKEN-DO-NOT-LEAK-5678"


class SpendReportRouteTest(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.statusline_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.statusline_dir, ignore_errors=True)
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {"AM_STATUSLINE_DIR": str(self.statusline_dir)})
        env.start()
        self.addCleanup(env.stop)
        self.client = app.app.test_client()
        accounts.add(self.storage, "acct-a", "host-a.example", str(self.storage / "tok-a"))
        accounts.add(self.storage, "acct-b", "host-b.example", str(self.storage / "tok-b"))

    def _snapshot(self, label, five, weekly):
        now = time.time()
        payload = {"fiveHour": {"usedPercentage": five, "resetsAt": now + 3600},
                   "weekly": {"usedPercentage": weekly, "resetsAt": now + 86400}, "observedAt": now}
        (self.statusline_dir / ("limits.%s.json" % label)).write_text(json.dumps(payload), encoding="utf-8")

    def test_report_has_usage_for_an_account_with_a_snapshot_and_unknown_for_one_without(self):
        self._snapshot("acct-a", 42.5, 7.0)
        r = self.client.get("/api/chat/spend-report?lanes=2")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        a, b = body["accounts"]
        self.assertEqual((a["label"], a["status"], a["fiveHour"]["percent"], a["weekly"]["percent"]), ("acct-a", "ok", 42.5, 7.0))
        self.assertEqual((b["label"], b["status"]), ("acct-b", "unknown"))
        self.assertTrue(b["reason"])
        self.assertEqual(body["lanes"], {"count": 2, "reason": None})
        self.assertFalse(body["costWarning"]["active"])
        self.assertEqual(body["professions"]["status"], "not recorded yet")

    def test_the_cost_warning_shows_above_three_lanes(self):
        self.assertFalse(self.client.get("/api/chat/spend-report?lanes=3").get_json()["costWarning"]["active"])
        self.assertTrue(self.client.get("/api/chat/spend-report?lanes=4").get_json()["costWarning"]["active"])

    def test_a_missing_or_bad_lane_count_is_data_not_an_error(self):
        for query in ("", "?lanes=abc", "?lanes=-2", "?lanes=2.5"):
            r = self.client.get("/api/chat/spend-report" + query)
            self.assertEqual(r.status_code, 200, query)
            lanes = r.get_json()["lanes"]
            self.assertIsNone(lanes["count"], query)
            self.assertTrue(lanes["reason"], query)
            self.assertIn("did not give" if query == "" else "whole number", lanes["reason"], query)

    def test_a_missing_statusline_folder_still_answers_with_every_account_unknown(self):
        shutil.rmtree(self.statusline_dir)
        r = self.client.get("/api/chat/spend-report?lanes=0")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(all(a["status"] == "unknown" for a in r.get_json()["accounts"]))

    def test_the_body_never_holds_a_token_or_a_token_path(self):
        accounts.add(self.storage, "acct-c", "host-c.example", str(self.storage / FAKE_TOKEN))
        raw = self.client.get("/api/chat/spend-report?lanes=1").get_data(as_text=True)
        self.assertNotIn("tokenFile", raw)
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertIn(FAKE_TOKEN, (self.storage / "accounts.json").read_text(encoding="utf-8"))

    def test_the_route_is_read_only(self):
        self.assertEqual(self.client.post("/api/chat/spend-report").status_code, 405)
        before = (self.storage / "accounts.json").read_text(encoding="utf-8")
        self.client.get("/api/chat/spend-report?lanes=1")
        self.assertEqual((self.storage / "accounts.json").read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
