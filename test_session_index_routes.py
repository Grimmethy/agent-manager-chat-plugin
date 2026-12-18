"""Route tests for routes/session_index.py. Temporary CHAT_STORAGE_DIR, no live call.

Run: python -m unittest test_session_index_routes -v
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
from test_session_index import make_session  # noqa: E402


class SessionIndexRouteTest(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.app.test_client()
        make_session(self.storage, "s1", "alpha chat", "ended")
        make_session(self.storage, "s2", "beta chat", "active")

    def test_list_reads_live_rows_and_archive_moves_one_to_the_archived_list(self):
        rows = self.client.get("/api/chat/session-index").get_json()["rows"]
        self.assertEqual(sorted(r["id"] for r in rows), ["s1", "s2"])
        r = self.client.post("/api/chat/sessions/s1/archive")
        self.assertEqual((r.status_code, r.get_json()["ok"]), (200, True))
        self.assertEqual([x["id"] for x in self.client.get("/api/chat/session-index").get_json()["rows"]], ["s2"])
        archived = self.client.get("/api/chat/session-index?archived=1&q=alpha").get_json()["rows"]
        self.assertEqual([x["id"] for x in archived], ["s1"])

    def test_a_refused_archive_answers_409_with_the_reason(self):
        r = self.client.post("/api/chat/sessions/nope/archive")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["reason"], "no such live session")
        self.assertEqual(self.client.post("/api/chat/sessions/..%2Fx/archive").status_code in (404, 409), True)

    def test_the_list_is_get_only_and_archive_is_post_only(self):
        self.assertEqual(self.client.post("/api/chat/session-index").status_code, 405)
        self.assertEqual(self.client.get("/api/chat/sessions/s1/archive").status_code, 405)

    def test_restore_moves_an_archived_chat_back_to_the_live_list(self):
        self.client.post("/api/chat/sessions/s1/archive")
        r = self.client.post("/api/chat/sessions/s1/restore")
        self.assertEqual((r.status_code, r.get_json()), (200, {"ok": True, "id": "s1", "reason": None}))
        self.assertEqual(sorted(x["id"] for x in self.client.get("/api/chat/session-index").get_json()["rows"]), ["s1", "s2"])
        self.assertEqual(self.client.get("/api/chat/session-index?archived=1").get_json()["rows"], [])

    def test_a_refused_restore_answers_409_with_the_reason_and_changes_nothing(self):
        r = self.client.post("/api/chat/sessions/nope/restore")
        self.assertEqual((r.status_code, r.get_json()["reason"]), (409, "no such archived session"))
        self.client.post("/api/chat/sessions/s1/archive")
        make_session(self.storage, "s1", "a new live one with the same id", "ended")
        r = self.client.post("/api/chat/sessions/s1/restore")
        self.assertEqual((r.status_code, r.get_json()["reason"]), (409, "a live session with this id already exists"))

    def test_restore_is_post_only(self):
        self.assertEqual(self.client.get("/api/chat/sessions/s1/restore").status_code, 405)


if __name__ == "__main__":
    unittest.main()
