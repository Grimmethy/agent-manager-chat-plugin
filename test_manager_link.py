"""manager_link.py: which chats are cut off from their manager. Every test uses its own temporary folder; nothing touches a real chat
store, the network or a model.

Run: .venv/bin/python -m pytest test_manager_link.py -q   (or: .venv/bin/python -m unittest test_manager_link -v)
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import manager_link  # noqa: E402


class ManagerLinkTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="manager-link-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def flag(self, chat_id):
        return self.dir / manager_link.LINKS_DIRNAME / f"{chat_id}.json"

    def write_raw(self, chat_id, text):
        self.flag(chat_id).parent.mkdir(parents=True, exist_ok=True)
        self.flag(chat_id).write_text(text, encoding="utf-8")

    def quiet_connected(self, chat_id):
        err = io.StringIO()
        with redirect_stderr(err):
            value = manager_link.connected(chat_id, self.dir)
        return value, err.getvalue()

    def test_unknown_chat_is_connected(self):
        self.assertIs(manager_link.connected("never-set", self.dir), True)
        self.assertFalse(self.flag("never-set").exists())

    def test_default_storage_dir_one_argument_call(self):
        with mock.patch.dict(os.environ, {"AGENT_MANAGER_CHAT_STORAGE_DIR": str(self.dir)}):
            self.assertIs(manager_link.connected("never-set"), True)
            manager_link.set_connected("c1", False)
            self.assertIs(manager_link.connected("c1"), False)
        self.assertTrue(self.flag("c1").exists())

    def test_off_then_on_round_trip_and_persists(self):
        manager_link.set_connected("chat-1", False, self.dir)
        self.assertIs(manager_link.connected("chat-1", self.dir), False)
        self.assertIs(manager_link.connected("chat-1", self.dir), False)
        saved = json.loads(self.flag("chat-1").read_text())
        self.assertIs(saved["connected"], False)
        self.assertIn("changedAt", saved)
        manager_link.set_connected("chat-1", True, self.dir)
        self.assertIs(manager_link.connected("chat-1", self.dir), True)
        self.assertIs(json.loads(self.flag("chat-1").read_text())["connected"], True)
        self.assertEqual([p.name for p in self.flag("chat-1").parent.iterdir()], ["chat-1.json"])  # no temp file left

    def test_chats_are_independent(self):
        manager_link.set_connected("a", False, self.dir)
        self.assertIs(manager_link.connected("b", self.dir), True)
        self.assertIs(manager_link.connected("a", self.dir), False)

    def test_corrupt_json_counts_as_connected(self):
        self.write_raw("bad", "{not json")
        value, err = self.quiet_connected("bad")
        self.assertIs(value, True)
        self.assertIn("bad", err)

    def test_non_bool_or_non_dict_counts_as_connected(self):
        for text in ('{"connected": "no"}', '{"connected": 0}', '{}', '[false]', 'false', 'null'):
            with self.subTest(text=text):
                self.write_raw("odd", text)
                self.assertIs(self.quiet_connected("odd")[0], True)

    def test_flag_path_is_a_directory_counts_as_connected(self):
        self.flag("dir").mkdir(parents=True)
        value, err = self.quiet_connected("dir")
        self.assertIs(value, True)
        self.assertIn("dir", err)

    def test_unreadable_flag_counts_as_connected(self):
        manager_link.set_connected("locked", False, self.dir)
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            value, err = self.quiet_connected("locked")
        self.assertIs(value, True)
        self.assertIn("PermissionError", err)
        self.assertEqual(manager_link.check("locked", "ask", self.dir), manager_link.ASK_OWNER)  # readable again: still cut off
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")), redirect_stderr(io.StringIO()):
            self.assertIsNone(manager_link.check("locked", "ask", self.dir))
            self.assertIsNone(manager_link.check("locked", "incoming", self.dir))

    def test_check_ask(self):
        self.assertIsNone(manager_link.check("c", "ask", self.dir))
        manager_link.set_connected("c", False, self.dir)
        self.assertEqual(manager_link.check("c", "ask", self.dir), "ask the owner")
        manager_link.set_connected("c", True, self.dir)
        self.assertIsNone(manager_link.check("c", "ask", self.dir))

    def test_check_incoming_refused_while_off(self):
        self.assertIsNone(manager_link.check("c", "incoming", self.dir))
        manager_link.set_connected("c", False, self.dir)
        self.assertEqual(manager_link.check("c", "incoming", self.dir), manager_link.REFUSED)
        self.assertTrue(manager_link.REFUSED.startswith("refused"))

    def test_bad_direction(self):
        with self.assertRaises(ValueError):
            manager_link.check("c", "sideways", self.dir)

    def test_unsafe_chat_ids_refused(self):
        for bad in ("../x", "a/b", "", "a\\b", "..", "a\x00b", None):
            with self.subTest(chat_id=bad):
                with self.assertRaises(ValueError):
                    manager_link.connected(bad, self.dir)
                with self.assertRaises(ValueError):
                    manager_link.set_connected(bad, False, self.dir)
                with self.assertRaises(ValueError):
                    manager_link.check(bad, "ask", self.dir)
        self.assertFalse((self.dir / manager_link.LINKS_DIRNAME).exists())

    def test_set_connected_needs_a_bool(self):
        for bad in ("no", 0, 1, None):
            with self.subTest(on=bad):
                with self.assertRaises(TypeError):
                    manager_link.set_connected("c", bad, self.dir)

    def test_failed_write_raises(self):
        with mock.patch("manager_link.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                manager_link.set_connected("c", False, self.dir)
        self.assertIs(manager_link.connected("c", self.dir), True)
        self.assertEqual(list(self.flag("c").parent.iterdir()), [])  # the temp file was removed

    def test_nothing_polls(self):
        source = Path(manager_link.__file__).read_text(encoding="utf-8")
        for word in ("sleep", "while True", "Timer", "setInterval", "schedule"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
