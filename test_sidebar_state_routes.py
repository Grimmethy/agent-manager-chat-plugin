"""Route tests for routes/sidebar_state.py. Temporary CHAT_STORAGE_DIR; chat_sessions.list_sessions is patched, no live call.

Run: python -m unittest test_sidebar_state_routes -v
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402

ROWS = [{"id": "a", "status": "active", "busy": True}, {"id": "b", "status": "active", "busy": False, "mini": True}]


class SidebarStateRouteTest(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)
        for p in (mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage), mock.patch("chat_sessions.list_sessions", return_value=ROWS)):
            p.start()
            self.addCleanup(p.stop)
        self.client = app.app.test_client()

    def test_get_gives_flags_shown_and_the_stop_all_list(self):
        body = self.client.get("/api/chat/sidebar-state").get_json()
        self.assertEqual(body["flags"], {"showAllChats": True, "showMinis": True})
        self.assertEqual((body["shown"], body["hidden"], body["toStop"], body["stopCount"]), (["a", "b"], [], ["a"], 1))

    def test_post_saves_a_flag_and_get_shows_it_after(self):
        r = self.client.post("/api/chat/sidebar-state", json={"showMinis": False})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["hidden"], ["b"])
        self.assertEqual(self.client.get("/api/chat/sidebar-state").get_json()["flags"]["showMinis"], False)

    def test_a_bad_post_is_400_with_the_reason_and_nothing_is_saved(self):
        for payload in ({"showMinis": "no"}, {"x": True}, {}):
            r = self.client.post("/api/chat/sidebar-state", json=payload)
            self.assertEqual(r.status_code, 400, payload)
            self.assertTrue(r.get_json()["reason"])
        self.assertEqual(self.client.post("/api/chat/sidebar-state", data="not json").status_code, 400)
        self.assertFalse((self.storage / "chat-layout.json").exists())

    def test_the_stop_all_list_never_changes_a_session(self):
        with mock.patch("chat_sessions.end_session") as end:
            self.client.get("/api/chat/sidebar-state")
        end.assert_not_called()


if __name__ == "__main__":
    unittest.main()
