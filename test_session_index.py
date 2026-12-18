"""Tests for session_index (index rows, archive move, refusals). Temporary storage folders only; no live call.

Run: python -m unittest test_session_index -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import session_index  # noqa: E402
from chat_sessions import SESSIONS_DIRNAME  # noqa: E402


def make_session(storage, sid, text="hello", status="active", last="2026-12-01T10:00:00+00:00"):
    d = storage / SESSIONS_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    (d / (sid + ".json")).write_text(json.dumps({
        "id": sid, "status": status, "startedAt": "2026-12-01T09:00:00+00:00", "lastActivityAt": last,
        "transcript": [{"role": "user", "text": text}],
    }), encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)

    def live(self, sid):
        return self.storage / SESSIONS_DIRNAME / (sid + ".json")

    def archived(self, sid):
        return self.storage / session_index.ARCHIVE_DIRNAME / (sid + ".json")


class IndexTest(Base):
    def test_rebuild_writes_one_row_per_session_with_the_fields(self):
        make_session(self.storage, "s1", "first question", "active", "2026-12-02T00:00:00+00:00")
        make_session(self.storage, "s2", "second", "ended", "2026-12-01T00:00:00+00:00")
        index = session_index.rebuild_index(self.storage)
        row = index["rows"]["s1"]
        self.assertEqual((row["id"], row["title"], row["state"], row["time"], row["archived"]), ("s1", "first question", "active", "2026-12-02T00:00:00+00:00", False))
        self.assertIsNone(row["profession"])
        self.assertIsNone(row["slot"])
        self.assertTrue((self.storage / session_index.INDEX_NAME).is_file())

    def test_the_list_reads_the_index_and_not_the_files(self):
        make_session(self.storage, "s1")
        session_index.rebuild_index(self.storage)
        make_session(self.storage, "s9", "added after the index")
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage)], ["s1"])

    def test_a_missing_or_broken_index_is_rebuilt_on_first_read(self):
        make_session(self.storage, "s1")
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage)], ["s1"])
        (self.storage / session_index.INDEX_NAME).write_text("{ broken", encoding="utf-8")
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage)], ["s1"])

    def test_rows_are_newest_first_and_search_matches_the_title(self):
        make_session(self.storage, "old", "alpha topic", last="2026-12-01T00:00:00+00:00")
        make_session(self.storage, "new", "beta topic", last="2026-12-03T00:00:00+00:00")
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage)], ["new", "old"])
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage, query="ALPHA")], ["old"])

    def test_an_unreadable_file_becomes_a_stub_naming_the_file(self):
        make_session(self.storage, "s1")
        (self.storage / SESSIONS_DIRNAME / "bad.json").write_text("{ not json", encoding="utf-8")
        index = session_index.rebuild_index(self.storage)
        self.assertEqual([r for r in index["rows"]], ["s1"])
        self.assertEqual(index["stubs"][0]["file"], "bad.json")
        self.assertIn("cannot be read", session_index.stubs(self.storage)[0]["reason"])

    def test_finished_ids_lists_sessions_that_are_not_active(self):
        make_session(self.storage, "a", status="active")
        make_session(self.storage, "b", status="ended")
        self.assertEqual(session_index.finished_ids(self.storage), ["b"])


class ArchiveTest(Base):
    def test_archive_moves_the_file_marks_the_row_and_keeps_it_listed_and_searchable(self):
        make_session(self.storage, "s1", "keep me findable", "ended")
        session_index.rebuild_index(self.storage)
        result = session_index.archive_session(self.storage, "s1", "2026-12-17T00:00:00+00:00")
        self.assertEqual(result, {"ok": True, "id": "s1", "reason": None})
        self.assertFalse(self.live("s1").exists())
        self.assertTrue(self.archived("s1").is_file())
        self.assertEqual(session_index.list_rows(self.storage), [])
        found = session_index.list_rows(self.storage, archived=True, query="findable")
        self.assertEqual([(r["id"], r["archivedAt"]) for r in found], [("s1", "2026-12-17T00:00:00+00:00")])
        self.assertEqual(session_index.archived_path(self.storage, "s1"), self.archived("s1"))

    def test_the_archived_file_keeps_its_content_byte_for_byte(self):
        make_session(self.storage, "s1")
        before = self.live("s1").read_bytes()
        session_index.archive_session(self.storage, "s1", "t")
        self.assertEqual(self.archived("s1").read_bytes(), before)

    def test_an_archived_session_survives_an_index_rebuild_as_archived(self):
        make_session(self.storage, "s1")
        session_index.archive_session(self.storage, "s1", "t")
        index = session_index.rebuild_index(self.storage)
        self.assertTrue(index["rows"]["s1"]["archived"])

    def test_unsafe_ids_are_refused_and_nothing_moves(self):
        make_session(self.storage, "s1")
        outside = self.storage.parent / "outside-secret.json"
        outside.write_text("{}", encoding="utf-8")
        self.addCleanup(lambda: outside.exists() and outside.unlink())
        for bad in ("../outside-secret", "a/b", "", ".hidden", "x" * 129, None, 5):
            self.assertFalse(session_index.archive_session(self.storage, bad, "t")["ok"], bad)
        self.assertTrue(self.live("s1").is_file())
        self.assertTrue(outside.is_file())

    def test_a_missing_session_is_refused(self):
        self.assertEqual(session_index.archive_session(self.storage, "nope", "t"), {"ok": False, "id": "nope", "reason": "no such live session"})

    def test_a_symlinked_session_file_is_refused_and_its_target_untouched(self):
        target = Path(tempfile.mkdtemp()) / "t.json"
        target.write_text("{}", encoding="utf-8")
        self.addCleanup(shutil.rmtree, target.parent, ignore_errors=True)
        (self.storage / SESSIONS_DIRNAME).mkdir(parents=True)
        os.symlink(target, self.live("link"))
        result = session_index.archive_session(self.storage, "link", "t")
        self.assertFalse(result["ok"])
        self.assertIn("symlink", result["reason"])
        self.assertTrue(target.is_file())
        self.assertTrue(self.live("link").is_symlink())

    def test_a_sessions_folder_that_points_outside_the_data_folder_is_refused(self):
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, elsewhere, ignore_errors=True)
        (elsewhere / "s1.json").write_text("{}", encoding="utf-8")
        os.symlink(elsewhere, self.storage / SESSIONS_DIRNAME)
        result = session_index.archive_session(self.storage, "s1", "t")
        self.assertFalse(result["ok"])
        self.assertIn("outside", result["reason"])
        self.assertTrue((elsewhere / "s1.json").is_file())

    def test_an_archive_folder_that_points_outside_the_data_folder_is_refused(self):
        make_session(self.storage, "s1")
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, elsewhere, ignore_errors=True)
        os.symlink(elsewhere, self.storage / session_index.ARCHIVE_DIRNAME)
        result = session_index.archive_session(self.storage, "s1", "t")
        self.assertFalse(result["ok"])
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertTrue(self.live("s1").is_file())

    def test_an_existing_archive_file_is_never_overwritten(self):
        make_session(self.storage, "s1", "live one")
        self.archived("s1").parent.mkdir(parents=True)
        self.archived("s1").write_text("OLD ARCHIVE", encoding="utf-8")
        result = session_index.archive_session(self.storage, "s1", "t")
        self.assertFalse(result["ok"])
        self.assertEqual(self.archived("s1").read_text(encoding="utf-8"), "OLD ARCHIVE")
        self.assertTrue(self.live("s1").is_file())

    def test_a_failed_move_leaves_the_session_live_with_the_reason(self):
        make_session(self.storage, "s1")
        session_index.rebuild_index(self.storage)
        with mock.patch.object(session_index.os, "rename", side_effect=PermissionError("no")):
            result = session_index.archive_session(self.storage, "s1", "t")
        self.assertFalse(result["ok"])
        self.assertIn("stays in the live list", result["reason"])
        self.assertTrue(self.live("s1").is_file())
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage)], ["s1"])

    def test_nothing_is_deleted_by_any_function(self):
        make_session(self.storage, "s1")
        with mock.patch.object(session_index.os, "unlink", side_effect=AssertionError("delete")), \
                mock.patch.object(session_index.os, "remove", side_effect=AssertionError("delete"), create=True):
            session_index.rebuild_index(self.storage)
            self.assertTrue(session_index.archive_session(self.storage, "s1", "t")["ok"])
            session_index.list_rows(self.storage, archived=True)


class RestoreTest(Base):
    def archive_one(self, sid="s1", text="bring me back"):
        make_session(self.storage, sid, text, "ended")
        session_index.rebuild_index(self.storage)
        self.assertTrue(session_index.archive_session(self.storage, sid, "2026-12-17T00:00:00+00:00")["ok"])

    def test_restore_moves_the_file_back_byte_for_byte_and_marks_the_row_live(self):
        self.archive_one()
        before = self.archived("s1").read_bytes()
        result = session_index.restore_session(self.storage, "s1")
        self.assertEqual(result, {"ok": True, "id": "s1", "reason": None})
        self.assertFalse(self.archived("s1").exists())
        self.assertEqual(self.live("s1").read_bytes(), before)
        self.assertEqual([(r["id"], r["archived"], r["archivedAt"]) for r in session_index.list_rows(self.storage)], [("s1", False, None)])
        self.assertEqual(session_index.list_rows(self.storage, archived=True), [])

    def test_a_restored_session_survives_an_index_rebuild_as_live(self):
        self.archive_one()
        session_index.restore_session(self.storage, "s1")
        index = session_index.rebuild_index(self.storage)
        self.assertFalse(index["rows"]["s1"]["archived"])
        self.assertEqual(index["rows"]["s1"]["title"], "bring me back")

    def test_restore_works_when_the_index_row_is_missing(self):
        self.archive_one()
        (self.storage / session_index.INDEX_NAME).unlink()
        self.assertTrue(session_index.restore_session(self.storage, "s1")["ok"])
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage)], ["s1"])

    def test_restore_works_when_the_index_exists_but_has_no_row_for_the_chat(self):
        self.archive_one("s1", "only in the file")
        (self.storage / session_index.INDEX_NAME).write_text(json.dumps({"version": 1, "rows": {}, "stubs": []}), encoding="utf-8")
        self.assertTrue(session_index.restore_session(self.storage, "s1")["ok"])
        stored = json.loads((self.storage / session_index.INDEX_NAME).read_text(encoding="utf-8"))
        self.assertEqual((stored["rows"]["s1"]["archived"], stored["rows"]["s1"]["title"]), (False, "only in the file"))

    def test_an_unknown_or_invalid_id_is_refused_with_the_reason(self):
        self.assertEqual(session_index.restore_session(self.storage, "nope")["reason"], "no such archived session")
        for bad in ("../x", "", None, "a/b"):
            result = session_index.restore_session(self.storage, bad)
            self.assertFalse(result["ok"])
            self.assertEqual(result["reason"], "not a valid session id")

    def test_a_live_session_with_the_same_id_is_never_overwritten(self):
        self.archive_one()
        make_session(self.storage, "s1", "the live one")
        live_before = self.live("s1").read_bytes()
        archived_before = self.archived("s1").read_bytes()
        result = session_index.restore_session(self.storage, "s1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "a live session with this id already exists")
        self.assertEqual(self.live("s1").read_bytes(), live_before)
        self.assertEqual(self.archived("s1").read_bytes(), archived_before)

    def test_a_symlinked_archive_file_is_refused(self):
        target = self.storage / "real.json"
        target.write_text("{}", encoding="utf-8")
        self.archived("link").parent.mkdir(parents=True)
        os.symlink(target, self.archived("link"))
        result = session_index.restore_session(self.storage, "link")
        self.assertFalse(result["ok"])
        self.assertIn("symlink", result["reason"])
        self.assertTrue(target.is_file())

    def test_a_sessions_folder_that_points_outside_the_data_folder_is_refused(self):
        self.archive_one()
        shutil.rmtree(self.storage / SESSIONS_DIRNAME)
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, elsewhere, ignore_errors=True)
        os.symlink(elsewhere, self.storage / SESSIONS_DIRNAME)
        result = session_index.restore_session(self.storage, "s1")
        self.assertFalse(result["ok"])
        self.assertIn("outside", result["reason"])
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertTrue(self.archived("s1").is_file())

    def test_a_failed_move_leaves_the_session_archived_with_the_reason(self):
        self.archive_one()
        with mock.patch.object(session_index.os, "rename", side_effect=PermissionError("no")):
            result = session_index.restore_session(self.storage, "s1")
        self.assertFalse(result["ok"])
        self.assertIn("stays archived", result["reason"])
        self.assertTrue(self.archived("s1").is_file())
        self.assertFalse(self.live("s1").exists())
        self.assertEqual([r["id"] for r in session_index.list_rows(self.storage, archived=True)], ["s1"])

    def test_restore_deletes_nothing(self):
        self.archive_one()
        with mock.patch.object(session_index.os, "unlink", side_effect=AssertionError("delete")), \
                mock.patch.object(session_index.os, "remove", side_effect=AssertionError("delete")):
            self.assertTrue(session_index.restore_session(self.storage, "s1")["ok"])


if __name__ == "__main__":
    unittest.main()
