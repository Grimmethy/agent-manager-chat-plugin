"""Tests for sidebar_state (flags file, shown list, Stop all list). Temporary folders only.

Run: python -m unittest test_sidebar_state -v
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import sidebar_state  # noqa: E402

ROWS = [
    {"id": "a", "status": "active", "busy": True},
    {"id": "b", "status": "active", "busy": False, "mini": True},
    {"id": "c", "status": "active", "busy": True, "mini": True},
    {"id": "d", "status": "ended", "busy": True},
]


class Base(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)

    def file(self):
        return self.storage / sidebar_state.FILE_NAME


class FlagsTest(Base):
    def test_defaults_show_everything_and_no_file_is_written_by_reading(self):
        got = sidebar_state.load_flags(self.storage)
        self.assertEqual(got, {"flags": {"showAllChats": True, "showMinis": True}, "source": "default", "warning": None})
        self.assertFalse(self.file().exists())

    def test_a_saved_change_is_kept_across_loads_and_one_flag_leaves_the_other(self):
        self.assertTrue(sidebar_state.save_flags(self.storage, {"showMinis": False})["ok"])
        got = sidebar_state.load_flags(self.storage)
        self.assertEqual((got["flags"], got["source"]), ({"showAllChats": True, "showMinis": False}, "saved"))
        sidebar_state.save_flags(self.storage, {"showAllChats": False})
        self.assertEqual(sidebar_state.load_flags(self.storage)["flags"], {"showAllChats": False, "showMinis": False})

    def test_an_unreadable_file_gives_the_defaults_and_a_warning(self):
        self.file().write_text("{ broken", encoding="utf-8")
        got = sidebar_state.load_flags(self.storage)
        self.assertEqual(got["flags"], {"showAllChats": True, "showMinis": True})
        self.assertIn("not valid", got["warning"])
        self.file().write_text(json.dumps({"showAllChats": "yes", "showMinis": True}), encoding="utf-8")
        self.assertIn("not valid", sidebar_state.load_flags(self.storage)["warning"])

    def test_bad_updates_are_refused_and_write_nothing(self):
        for bad in (None, {}, [], {"showMinis": "no"}, {"showMinis": 1}, {"other": True}, {"showMinis": False, "other": True}):
            self.assertFalse(sidebar_state.save_flags(self.storage, bad)["ok"], bad)
        self.assertFalse(self.file().exists())

    def test_a_failed_write_keeps_the_last_state_and_says_so(self):
        sidebar_state.save_flags(self.storage, {"showMinis": False})
        with mock.patch.object(sidebar_state.os, "replace", side_effect=PermissionError("no")):
            result = sidebar_state.save_flags(self.storage, {"showMinis": True})
        self.assertFalse(result["ok"])
        self.assertIn("last state is kept", result["reason"])
        self.assertFalse(sidebar_state.load_flags(self.storage)["flags"]["showMinis"])
        self.assertEqual([p.name for p in self.storage.iterdir()], [sidebar_state.FILE_NAME])


class ShownTest(unittest.TestCase):
    def test_everything_is_shown_by_default(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {"showAllChats": True, "showMinis": True}), {"shown": ["a", "b", "c", "d"], "hidden": []})

    def test_hide_minis_hides_only_the_mini_rows(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {"showAllChats": True, "showMinis": False}), {"shown": ["a", "d"], "hidden": ["b", "c"]})

    def test_hide_all_hides_every_chat(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {"showAllChats": False, "showMinis": True}), {"shown": [], "hidden": ["a", "b", "c", "d"]})

    def test_malformed_rows_are_skipped(self):
        self.assertEqual(sidebar_state.chats_shown([None, {"x": 1}, {"id": "a"}], {}), {"shown": ["a"], "hidden": []})
        self.assertEqual(sidebar_state.chats_shown(None, {}), {"shown": [], "hidden": []})


class StopAllTest(unittest.TestCase):
    def test_the_list_names_the_running_chats_only_and_says_it_stops_nothing(self):
        self.assertEqual(sidebar_state.stop_all_list(ROWS), {"toStop": ["a", "c"], "count": 2, "stopsNothing": True})

    def test_the_list_does_not_change_the_rows(self):
        before = json.dumps(ROWS)
        sidebar_state.stop_all_list(ROWS)
        self.assertEqual(json.dumps(ROWS), before)

    def test_still_running_names_what_is_left_after_a_stop(self):
        after = [{"id": "a", "status": "active", "busy": False}, {"id": "c", "status": "active", "busy": True}]
        self.assertEqual(sidebar_state.still_running(["a", "c"], after), ["c"])
        self.assertEqual(sidebar_state.still_running(None, after), [])

    def test_nothing_running_gives_an_empty_list(self):
        self.assertEqual(sidebar_state.stop_all_list([]), {"toStop": [], "count": 0, "stopsNothing": True})


if __name__ == "__main__":
    unittest.main()
