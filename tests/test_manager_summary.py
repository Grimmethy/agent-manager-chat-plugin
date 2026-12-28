"""manager_summary: the note sent to the manager when a cut-off chat is connected again. The HTTP call is stubbed; nothing reaches a live dashboard.

Run: .venv/bin/python -m unittest tests/test_manager_summary.py -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import internal_api_client  # noqa: E402
import manager_link  # noqa: E402
import manager_summary  # noqa: E402
import question_ask  # noqa: E402
import test_no_live_service  # noqa: E402,F401

CUT = "2026-12-24T10:00:05Z"


class ManagerSummaryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.sid = chat_sessions.start_new_conversation(self.dir, ["."])["id"]
        self.dashboard_down = False
        self.posts = []
        patcher = mock.patch.object(internal_api_client, "_request", side_effect=self._fake_request)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _fake_request(self, method, url, **kwargs):
        self.posts.append({"method": method, "url": url, **kwargs})
        if self.dashboard_down:
            raise internal_api_client.InternalApiError("dashboard down")
        return mock.Mock()

    def _session(self, *rows):
        return {"profession": "dev", "transcript": list(rows)}

    def _row(self, role, text, stamp="2026-12-24T10:00:09Z", **extra):
        return {"role": role, "text": text, "timestamp": stamp, **extra}

    def _pending(self):
        return manager_link.pending_path(self.sid, self.dir)

    def _archived(self):
        folder = manager_link.links_dir(self.dir) / manager_summary.ARCHIVE_DIRNAME
        return sorted(folder.glob("*.json")) if folder.exists() else []

    def _ledger(self):
        path = manager_link.links_dir(self.dir) / manager_summary.LEDGER_NAME
        if not path.exists():
            return []
        return [json.loads(line)["reason"] for line in path.read_text(encoding="utf-8").splitlines()]

    def test_since_boundary_includes_equal_timestamp(self):
        session = self._session(
            self._row("user", "earlier", "2026-12-24T10:00:04Z"),
            self._row("user", "same second", CUT),
            self._row("assistant", "later", "2026-12-24T10:00:09Z"),
        )
        out = manager_summary.summary(session, CUT)
        self.assertEqual(out["lines"], ["Owner: same second", "Reply: later"])

    def test_skips_marker_pending_error_and_no_timestamp(self):
        session = self._session(
            self._row("assistant", "note", marker=True),
            self._row("assistant", "", pending=True),
            self._row("assistant", "failed", error=True),
            {"role": "user", "text": "no time"},
            self._row("user", "kept"),
        )
        out = manager_summary.summary(session, "2026-12-24T00:00:00Z")
        self.assertEqual(out["lines"], ["Owner: kept"])
        self.assertEqual(out["noTimestamp"], 1)

    def test_keep_on_failure(self):
        self.dashboard_down = True
        told = manager_summary.on_reconnect(self.sid, CUT, self._session(self._row("user", "q?")), self.dir)
        self.assertIs(told, False)
        self.assertEqual(json.loads(self._pending().read_text(encoding="utf-8"))["lines"], ["Owner: q?"])
        self.assertIn("post_failed", self._ledger())
        self.assertFalse(manager_summary.told_for(self.sid, self.dir))

    def test_pending_sent_with_no_new_turns(self):
        self.dashboard_down = True
        manager_summary.on_reconnect(self.sid, CUT, self._session(self._row("assistant", "answer")), self.dir)
        self.dashboard_down = False
        told = manager_summary.on_reconnect(self.sid, CUT, self._session(), self.dir)
        self.assertIs(told, True)
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(self.posts[1]["json"]["body"], "\n".join([manager_summary.HEADER, "Reply: answer"]))
        self.assertFalse(self._pending().exists())

    def test_archive_on_success(self):
        self.dashboard_down = True
        manager_summary.on_reconnect(self.sid, CUT, self._session(self._row("assistant", "answer")), self.dir)
        self.dashboard_down = False
        manager_summary.on_reconnect(self.sid, CUT, self._session(), self.dir)
        archived = self._archived()
        self.assertEqual(len(archived), 1)
        self.assertEqual(json.loads(archived[0].read_text(encoding="utf-8"))["lines"], ["Reply: answer"])
        self.assertFalse(self._pending().exists())
        self.assertEqual(self.posts[-1]["timeout"], question_ask.TIMEOUT_S)

    def test_nothing_to_send_posts_nothing(self):
        self.assertIs(manager_summary.on_reconnect(self.sid, CUT, self._session(), self.dir), True)
        self.assertEqual(self.posts, [])
        self.assertIn("nothing_to_send", self._ledger())

    def test_unreadable_changed_at_sends_nothing(self):
        manager_summary.on_reconnect(self.sid, None, self._session(self._row("user", "x")), self.dir)
        self.assertEqual(self.posts, [])
        self.assertIn("unreadable_changed_at", self._ledger())

    def test_repeat_cutoff_keeps_changed_at(self):
        saved = app.CHAT_STORAGE_DIR
        app.CHAT_STORAGE_DIR = self.dir
        self.addCleanup(setattr, app, "CHAT_STORAGE_DIR", saved)
        client = app.app.test_client()
        url = f"/api/chat/{self.sid}/manager-link"
        self.assertEqual(client.patch(url, json={"connected": False}).status_code, 200)
        manager_link._path(self.sid, self.dir).write_text(
            json.dumps({"connected": False, "changedAt": CUT}), encoding="utf-8")
        self.assertEqual(client.patch(url, json={"connected": False}).status_code, 200)
        self.assertEqual(manager_link.changed_at(self.sid, self.dir), CUT)

    def test_reconnect_through_route_posts(self):
        saved = app.CHAT_STORAGE_DIR
        app.CHAT_STORAGE_DIR = self.dir
        self.addCleanup(setattr, app, "CHAT_STORAGE_DIR", saved)
        client = app.app.test_client()
        url = f"/api/chat/{self.sid}/manager-link"
        client.patch(url, json={"connected": False})
        chat_sessions.inject_user_message(self.dir, self.sid, "is anyone there?")
        r = client.patch(url, json={"connected": True})
        self.assertIs(r.get_json()["told"], True)
        self.assertEqual(len(self.posts), 1)
        self.assertIn("Owner: is anyone there?", self.posts[0]["json"]["body"])


if __name__ == "__main__":
    unittest.main()
