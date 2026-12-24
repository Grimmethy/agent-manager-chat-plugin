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

    def test_a_read_error_gives_the_defaults_and_names_the_error(self):
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("no")):
            got = sidebar_state.load_flags(self.storage)
        self.assertEqual(got, {"flags": {"showAllChats": True, "showMinis": True}, "source": "default", "warning": "the saved layout could not be read (PermissionError); showing the defaults"})

    def test_json_that_is_not_an_object_gives_the_defaults(self):
        self.file().write_text("[true, true]", encoding="utf-8")
        got = sidebar_state.load_flags(self.storage)
        self.assertEqual((got["flags"], got["source"]), ({"showAllChats": True, "showMinis": True}, "default"))
        self.assertIn("not valid", got["warning"])

    def test_a_saved_file_is_versioned_and_holds_only_the_two_flags(self):
        sidebar_state.save_flags(self.storage, {"showAllChats": False})
        data = json.loads(self.file().read_text(encoding="utf-8"))
        self.assertEqual(data, {"version": 1, "showAllChats": False, "showMinis": True})

    def test_the_folder_is_created_when_missing(self):
        folder = self.storage / "nested" / "dir"
        self.assertTrue(sidebar_state.save_flags(folder, {"showMinis": False})["ok"])
        self.assertFalse(sidebar_state.load_flags(folder)["flags"]["showMinis"])

    def test_save_returns_the_merged_flags_it_wrote(self):
        sidebar_state.save_flags(self.storage, {"showMinis": False})
        got = sidebar_state.save_flags(self.storage, {"showAllChats": False})
        self.assertEqual(got, {"ok": True, "flags": {"showAllChats": False, "showMinis": False}})

    def test_a_saved_file_with_extra_keys_gives_only_the_two_flags(self):
        self.file().write_text(json.dumps({"version": 1, "showAllChats": False, "showMinis": True, "extra": 5}), encoding="utf-8")
        got = sidebar_state.load_flags(self.storage)
        self.assertEqual(got, {"flags": {"showAllChats": False, "showMinis": True}, "source": "saved", "warning": None})

    def test_refusals_say_why(self):
        self.assertEqual(sidebar_state.save_flags(self.storage, {"other": True})["reason"], "unknown setting: other")
        self.assertEqual(sidebar_state.save_flags(self.storage, {"showMinis": 1})["reason"], "each setting must be true or false")
        self.assertEqual(sidebar_state.save_flags(self.storage, {})["reason"], "give showAllChats and/or showMinis")

    def test_a_successful_save_leaves_no_temp_file(self):
        sidebar_state.save_flags(self.storage, {"showMinis": False})
        self.assertEqual([p.name for p in self.storage.iterdir()], [sidebar_state.FILE_NAME])


class ShownTest(unittest.TestCase):
    def test_everything_is_shown_by_default(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {"showAllChats": True, "showMinis": True}), {"shown": ["a", "b", "c", "d"], "hidden": []})

    def test_hide_minis_hides_only_the_mini_rows(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {"showAllChats": True, "showMinis": False}), {"shown": ["a", "d"], "hidden": ["b", "c"]})

    def test_hide_all_hides_every_chat(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {"showAllChats": False, "showMinis": True}), {"shown": [], "hidden": ["a", "b", "c", "d"]})

    def test_a_missing_flag_counts_as_shown(self):
        self.assertEqual(sidebar_state.chats_shown(ROWS, {}), {"shown": ["a", "b", "c", "d"], "hidden": []})

    def test_only_a_true_mini_mark_is_hidden_by_hide_minis(self):
        rows = [{"id": "x", "mini": "yes"}, {"id": "y", "mini": 1}, {"id": "z", "mini": True}]
        self.assertEqual(sidebar_state.chats_shown(rows, {"showAllChats": True, "showMinis": False}), {"shown": ["x", "y"], "hidden": ["z"]})

    def test_rows_without_a_string_id_are_skipped(self):
        self.assertEqual(sidebar_state.chats_shown([{"id": 5}, {"id": None}, {"id": "a"}], {}), {"shown": ["a"], "hidden": []})

    def test_hide_minis_defaults_to_shown_when_the_flag_is_missing(self):
        rows = [{"id": "m", "mini": True}]
        self.assertEqual(sidebar_state.chats_shown(rows, {}), {"shown": ["m"], "hidden": []})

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

    def test_busy_must_be_true_not_just_truthy(self):
        rows = [{"id": "x", "status": "active", "busy": "yes"}, {"id": "y", "status": "active", "busy": True}]
        self.assertEqual(sidebar_state.stop_all_list(rows)["toStop"], ["y"])

    def test_still_running_only_counts_the_ids_it_was_asked_about(self):
        after = [{"id": "a", "status": "active", "busy": True}, {"id": "c", "status": "active", "busy": True}]
        self.assertEqual(sidebar_state.still_running(["a"], after), ["a"])
        self.assertEqual(sidebar_state.still_running([], after), [])

    def test_still_running_ignores_ended_or_idle_rows(self):
        after = [{"id": "a", "status": "ended", "busy": True}, {"id": "b", "status": "active", "busy": False}, None, {"id": 3, "status": "active", "busy": True}]
        self.assertEqual(sidebar_state.still_running(["a", "b", 3], after), [])

    def test_stop_all_skips_rows_without_a_string_id(self):
        self.assertEqual(sidebar_state.stop_all_list([{"id": 5, "status": "active", "busy": True}])["toStop"], [])

    def test_nothing_running_gives_an_empty_list(self):
        self.assertEqual(sidebar_state.stop_all_list([]), {"toStop": [], "count": 0, "stopsNothing": True})


if __name__ == "__main__":
    unittest.main()
