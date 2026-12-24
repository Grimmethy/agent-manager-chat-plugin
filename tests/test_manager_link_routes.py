"""The manager-link routes: read/set the flag, and manager text arriving in a chat. Temporary storage only.

Run: .venv/bin/python -m unittest tests/test_manager_link_routes.py -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import test_no_live_service  # noqa: E402,F401


class ManagerLinkRoutesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        saved = app.CHAT_STORAGE_DIR
        app.CHAT_STORAGE_DIR = self.dir
        self.addCleanup(setattr, app, "CHAT_STORAGE_DIR", saved)
        self.client = app.app.test_client()
        self.sid = chat_sessions.start_new_conversation(self.dir, ["."])["id"]

    def _turns(self):
        return len(chat_sessions.get_session(self.dir, self.sid)["transcript"])

    def _url(self, tail):
        return f"/api/chat/{self.sid}/{tail}"

    def test_get_defaults_to_connected(self):
        r = self.client.get(self._url("manager-link"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("ok", r.get_json())
        self.assertIs(r.get_json()["connected"], True)

    def test_patch_false_then_get_false_then_true(self):
        r = self.client.patch(self._url("manager-link"), json={"connected": False})
        self.assertEqual(r.status_code, 200)
        self.assertIs(self.client.get(self._url("manager-link")).get_json()["connected"], False)
        self.client.patch(self._url("manager-link"), json={"connected": True})
        self.assertIs(self.client.get(self._url("manager-link")).get_json()["connected"], True)

    def test_patch_non_bool_or_missing_is_400(self):
        for body in ({"connected": "no"}, {"connected": 0}, {}, {"other": True}):
            self.assertEqual(self.client.patch(self._url("manager-link"), json=body).status_code, 400)
        self.assertEqual(self.client.patch(self._url("manager-link"), data="x").status_code, 400)

    def test_from_manager_connected_records_turn(self):
        before = self._turns()
        r = self.client.post(self._url("from-manager"), json={"text": "hello from boss"})
        self.assertEqual(r.status_code, 200)
        transcript = chat_sessions.get_session(self.dir, self.sid)["transcript"]
        self.assertEqual(len(transcript), before + 1)
        self.assertEqual(transcript[-1]["role"], "user")
        self.assertEqual(transcript[-1]["text"], "hello from boss")

    def test_from_manager_cut_off_is_409_and_adds_nothing(self):
        self.client.patch(self._url("manager-link"), json={"connected": False})
        before = self._turns()
        r = self.client.post(self._url("from-manager"), json={"text": "hi"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self._turns(), before)

    def test_from_manager_missing_or_closed_chat_is_404(self):
        r = self.client.post("/api/chat/chat-9-ffffffff/from-manager", json={"text": "hi"})
        self.assertEqual(r.status_code, 404)
        chat_sessions.end_session(self.dir, self.sid)
        self.assertEqual(self.client.post(self._url("from-manager"), json={"text": "hi"}).status_code, 404)

    def test_from_manager_bad_text_is_400(self):
        for body in ({}, {"text": ""}, {"text": "   "}, {"text": 5}):
            self.assertEqual(self.client.post(self._url("from-manager"), json=body).status_code, 400)

    def test_unsafe_id_is_400(self):
        bad = "..%2F..%2Fx"
        self.assertIn(self.client.get(f"/api/chat/{bad}/manager-link").status_code, (400, 404))
        self.assertIn(self.client.patch(f"/api/chat/{bad}/manager-link", json={"connected": True}).status_code, (400, 404))
        self.assertIn(self.client.post(f"/api/chat/{bad}/from-manager", json={"text": "x"}).status_code, (400, 404))

    def test_reconnect_sends_summary_once_with_fake_post(self):
        self.client.patch(self._url("manager-link"), json={"connected": False})
        chat_sessions.inject_user_message(self.dir, self.sid, "q?")
        with mock.patch("manager_summary.post", return_value=True) as fake_post:
            r = self.client.patch(self._url("manager-link"), json={"connected": True})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(fake_post.call_count, 1)
            payload = fake_post.call_args[0][0]
            self.assertEqual(payload["chatId"], self.sid)
            self.assertIn("Owner: q?", payload["lines"])
            self.client.patch(self._url("manager-link"), json={"connected": True})
            self.assertEqual(fake_post.call_count, 1)


if __name__ == "__main__":
    unittest.main()
