"""Tests for restore_plan.build_plan and GET /api/chat/restore-plan. Temporary storage folders only; nothing is started.

Run: python -m unittest test_restore_plan -v
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import restore_plan  # noqa: E402
import session_index  # noqa: E402
import sidebar_state  # noqa: E402
from chat_sessions import SESSIONS_DIRNAME  # noqa: E402


def make(storage, sid, status="active", last="2026-12-01T10:00:00+00:00", **extra):
    d = storage / SESSIONS_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    body = {"id": sid, "status": status, "startedAt": "2026-12-01T09:00:00+00:00", "lastActivityAt": last,
            "transcript": [{"role": "user", "text": "title " + sid}]}
    body.update(extra)
    (d / (sid + ".json")).write_text(json.dumps(body), encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)


class PlanTest(Base):
    def test_open_chats_come_back_with_slot_profession_and_toggles(self):
        make(self.storage, "a", slot=1, profession="developer", edits=True, premium=True)
        make(self.storage, "b", slot=2, last="2026-12-02T00:00:00+00:00")
        make(self.storage, "c", last="2026-12-03T00:00:00+00:00")
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual([c["id"] for c in plan["chats"]], ["a", "b", "c"], "by slot, a chat with no slot last")
        a = plan["chats"][0]
        self.assertEqual((a["slot"], a["profession"]), (1, "developer"))
        self.assertEqual(a["toggles"], {"edits": True, "premium": True, "critical": None, "browser": None, "cloud": None})
        self.assertEqual(plan["chats"][1]["toggles"]["edits"], False)

    def test_only_open_live_chats_are_restored(self):
        make(self.storage, "open")
        make(self.storage, "done", status="ended")
        make(self.storage, "old")
        session_index.rebuild_index(self.storage)
        session_index.archive_session(self.storage, "old", "t")
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual([c["id"] for c in plan["chats"]], ["open"])
        self.assertEqual(plan["couldNotRestore"], [])

    def test_the_most_recent_chat_is_active_and_the_others_are_minis(self):
        make(self.storage, "a", slot=1, last="2026-12-01T00:00:00+00:00")
        make(self.storage, "b", slot=2, last="2026-12-03T00:00:00+00:00")
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual(plan["chats"][0]["id"], "a")
        self.assertEqual(plan["layout"]["active"], "b")
        self.assertEqual({c["id"]: c["mini"] for c in plan["chats"]}, {"a": True, "b": False})
        self.assertIn("most recently", plan["layout"]["activeRule"])

    def test_a_chat_whose_file_is_gone_is_listed_with_the_reason_and_the_others_restore(self):
        make(self.storage, "good")
        make(self.storage, "gone")
        session_index.rebuild_index(self.storage)
        (self.storage / SESSIONS_DIRNAME / "gone.json").unlink()
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual([c["id"] for c in plan["chats"]], ["good"])
        self.assertEqual(plan["couldNotRestore"], [{"id": "gone", "title": "title gone", "reason": "the session file is missing", "inArchive": False}])

    def test_a_corrupt_or_foreign_file_is_listed_and_an_archived_copy_is_flagged(self):
        make(self.storage, "bad")
        make(self.storage, "other")
        session_index.rebuild_index(self.storage)
        (self.storage / SESSIONS_DIRNAME / "bad.json").write_text("{ broken", encoding="utf-8")
        make(self.storage, "other", **{})
        d = json.loads((self.storage / SESSIONS_DIRNAME / "other.json").read_text())
        d["id"] = "someone-else"
        (self.storage / SESSIONS_DIRNAME / "other.json").write_text(json.dumps(d), encoding="utf-8")
        arch = self.storage / session_index.ARCHIVE_DIRNAME
        arch.mkdir()
        (arch / "bad.json").write_text("{}", encoding="utf-8")
        plan = restore_plan.build_plan(self.storage)
        by = {m["id"]: m for m in plan["couldNotRestore"]}
        self.assertIn("cannot be read", by["bad"]["reason"])
        self.assertTrue(by["bad"]["inArchive"])
        self.assertIn("does not hold this session", by["other"]["reason"])
        self.assertFalse(by["other"]["inArchive"])
        self.assertEqual(plan["chats"], [])

    def test_the_layout_flags_decide_what_is_shown_and_an_unreadable_layout_gives_defaults(self):
        make(self.storage, "a")
        sidebar_state.save_flags(self.storage, {"showAllChats": False})
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual((plan["layout"]["shown"], plan["layout"]["hidden"]), ([], ["a"]))
        (self.storage / sidebar_state.FILE_NAME).write_text("{ broken", encoding="utf-8")
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual(plan["layout"]["flags"], {"showAllChats": True, "showMinis": True})
        self.assertIn("not valid", plan["layout"]["warning"])
        self.assertEqual(plan["layout"]["shown"], ["a"])

    def test_no_chats_gives_an_empty_plan(self):
        plan = restore_plan.build_plan(self.storage)
        self.assertEqual((plan["chats"], plan["couldNotRestore"], plan["layout"]["active"]), ([], [], None))

    def test_the_plan_starts_nothing_and_changes_no_session_file(self):
        make(self.storage, "a")
        before = (self.storage / SESSIONS_DIRNAME / "a.json").read_bytes()
        with mock.patch("subprocess.Popen", side_effect=AssertionError("started")), mock.patch("chat_sessions.end_session", side_effect=AssertionError("ended")):
            plan = restore_plan.build_plan(self.storage)
        self.assertIs(plan["startsNothing"], True)
        self.assertEqual((self.storage / SESSIONS_DIRNAME / "a.json").read_bytes(), before)
        self.assertFalse((self.storage / sidebar_state.FILE_NAME).exists())


class RouteTest(Base):
    def test_get_returns_the_plan_and_post_is_refused(self):
        make(self.storage, "a", profession="ops")
        with mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage):
            client = app.app.test_client()
            r = client.get("/api/chat/restore-plan")
            self.assertEqual(r.status_code, 200)
            self.assertEqual([c["id"] for c in r.get_json()["chats"]], ["a"])
            self.assertEqual(client.post("/api/chat/restore-plan").status_code, 405)


if __name__ == "__main__":
    unittest.main()
