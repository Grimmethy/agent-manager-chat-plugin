"""End and Stop on the server side: closing a chat stops its running turn, and a turn that is still writing cannot bring an ended
chat back. Temporary storage only; no model, no dashboard.

Run: .venv/bin/python -m unittest tests/test_chat_stop_end.py -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)


class StopEndTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        saved = app.CHAT_STORAGE_DIR
        app.CHAT_STORAGE_DIR = self.dir
        self.addCleanup(setattr, app, "CHAT_STORAGE_DIR", saved)
        self.client = app.app.test_client()

    def _chat(self):
        return chat_sessions.start_new_conversation(self.dir, ["."])

    def test_closing_a_chat_stops_its_running_turn(self):
        sid = self._chat()["id"]
        stop = chat_sessions._register_stop_event(sid)
        self.addCleanup(chat_sessions._clear_stop_event, sid)
        self.assertEqual(self.client.post(f"/api/chat/{sid}/close").status_code, 200)
        self.assertTrue(stop.is_set())

    def test_closing_a_chat_that_does_not_exist_stops_nothing(self):
        stop = chat_sessions._register_stop_event("chat-9-ffffffff")
        self.addCleanup(chat_sessions._clear_stop_event, "chat-9-ffffffff")
        self.assertEqual(self.client.post("/api/chat/chat-9-ffffffff/close").status_code, 404)
        self.assertFalse(stop.is_set())

    def test_a_turns_later_write_keeps_the_reply_and_leaves_the_chat_ended(self):
        held = self._chat()  # the copy a running turn holds, loaded while the chat was active
        ended = chat_sessions.end_session(self.dir, held["id"])
        held["transcript"].append({"role": "assistant", "text": "late words"})
        chat_sessions._write_session(self.dir, held)
        stored = chat_sessions.get_session(self.dir, held["id"])
        self.assertEqual(stored["status"], "ended")
        self.assertEqual(stored["endedAt"], ended["endedAt"])
        self.assertEqual(stored["transcript"][-1]["text"], "late words")

    def test_a_chat_that_was_not_ended_stays_active_when_written(self):
        first, held = self._chat(), None
        chat_sessions.end_session(self.dir, first["id"])
        held = self._chat()
        chat_sessions._write_session(self.dir, held)
        self.assertEqual(chat_sessions.get_session(self.dir, held["id"])["status"], "active")

    def test_stop_answers_stopping_only_while_a_turn_runs(self):
        sid = self._chat()["id"]
        self.assertEqual(self.client.post(f"/api/chat/{sid}/stop").status_code, 404)
        chat_sessions._register_stop_event(sid)
        self.addCleanup(chat_sessions._clear_stop_event, sid)
        resp = self.client.post(f"/api/chat/{sid}/stop")
        self.assertEqual((resp.status_code, resp.get_json()), (200, {"status": "stopping"}))


if __name__ == "__main__":
    unittest.main()
