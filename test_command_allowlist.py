"""Tests for command_allowlist and routes/command_allowlist.py. Temporary storage folders only; nothing is run.
Command names here are placeholders; the module has none built in.

Run: python -m unittest test_command_allowlist -v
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
import command_allowlist as al  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)

    def file(self):
        return self.storage / al.FILE_NAME

    def ready(self, name="cmd-one"):
        al.update(self.storage, name, {"register": True})
        al.update(self.storage, name, {"enabled": True})
        al.update(self.storage, name, {"confirm": True})


class DecisionTest(Base):
    def test_an_unlisted_command_is_always_refused(self):
        for name in ("cmd-one", "../x", "", None, 5, "a b"):
            d = al.decide(self.storage, name)
            self.assertEqual(d["decision"], "refuse", name)
        self.assertEqual(al.decide(self.storage, "cmd-one")["reason"], "not on the allowlist")

    def test_registered_but_disabled_is_refused(self):
        al.update(self.storage, "cmd-one", {"register": True})
        d = al.decide(self.storage, "cmd-one")
        self.assertEqual((d["decision"], d["reason"]), ("refuse", "the owner has not enabled this command"))

    def test_enabled_without_a_persisted_confirm_asks(self):
        al.update(self.storage, "cmd-one", {"register": True})
        al.update(self.storage, "cmd-one", {"enabled": True})
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "ask")

    def test_enabled_and_confirmed_is_allowed_and_the_confirm_is_persisted(self):
        self.ready()
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "allow")
        self.assertEqual(json.loads(self.file().read_text())["commands"]["cmd-one"], {"enabled": True, "confirm": True})

    def test_turning_a_command_off_clears_its_confirm_so_it_asks_again(self):
        self.ready()
        al.update(self.storage, "cmd-one", {"enabled": False})
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "refuse")
        al.update(self.storage, "cmd-one", {"enabled": True})
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "ask")

    def test_each_command_has_its_own_state(self):
        self.ready("cmd-one")
        al.update(self.storage, "cmd-two", {"register": True})
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "allow")
        self.assertEqual(al.decide(self.storage, "cmd-two")["decision"], "refuse")

    def test_an_unreadable_file_refuses_everything_with_the_reason(self):
        self.ready()
        self.file().write_text("{ broken", encoding="utf-8")
        d = al.decide(self.storage, "cmd-one")
        self.assertEqual(d["decision"], "refuse")
        self.assertIn("not valid", d["reason"])
        self.assertIn("not valid", al.listing(self.storage)["warning"])
        self.file().write_text(json.dumps({"version": 1, "commands": {"cmd-one": {"enabled": "yes", "confirm": True}}}))
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "refuse")

    def test_the_module_has_no_command_names_and_runs_nothing(self):
        source = Path(al.__file__).read_text()
        self.assertNotIn("subprocess", source)
        self.assertNotIn("os.system", source)
        with mock.patch("subprocess.Popen", side_effect=AssertionError("ran")), mock.patch("subprocess.run", side_effect=AssertionError("ran")):
            self.ready()
            al.decide(self.storage, "cmd-one")


class UpdateTest(Base):
    def test_an_unlisted_command_cannot_be_enabled_or_confirmed(self):
        for change in ({"enabled": True}, {"confirm": True}):
            r = al.update(self.storage, "cmd-one", change)
            self.assertEqual((r["ok"], r["reason"]), (False, "not on the allowlist: register it first"))
        self.assertFalse(self.file().exists())

    def test_a_confirm_needs_the_command_enabled_first(self):
        al.update(self.storage, "cmd-one", {"register": True})
        r = al.update(self.storage, "cmd-one", {"confirm": True})
        self.assertFalse(r["ok"])
        self.assertIn("enable", r["reason"])
        self.assertFalse(al.load(self.storage)["commands"]["cmd-one"]["confirm"])

    def test_registering_twice_is_refused_and_keeps_the_state(self):
        self.ready()
        self.assertFalse(al.update(self.storage, "cmd-one", {"register": True})["ok"])
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "allow")

    def test_bad_names_and_bad_changes_are_refused_and_write_nothing(self):
        for name, ch in (("../x", {"register": True}), ("", {"register": True}), ("ok", {}), ("ok", None), ("ok", {"enabled": "yes"}),
                         ("ok", {"other": True}), ("ok", {"register": True, "other": True})):
            self.assertFalse(al.update(self.storage, name, ch)["ok"], (name, ch))
        self.assertFalse(self.file().exists())

    def test_a_non_boolean_value_on_a_listed_command_is_refused(self):
        al.update(self.storage, "cmd-one", {"register": True})
        before = self.file().read_text()
        for bad in ("yes", 1, None):
            self.assertEqual(al.update(self.storage, "cmd-one", {"enabled": bad})["reason"], "each setting must be true or false")
        self.assertEqual(self.file().read_text(), before)

    def test_a_failed_write_keeps_the_last_state_and_says_so(self):
        self.ready()
        with mock.patch.object(al.os, "replace", side_effect=PermissionError("no")):
            r = al.update(self.storage, "cmd-one", {"enabled": False})
        self.assertFalse(r["ok"])
        self.assertIn("last state is kept", r["reason"])
        self.assertEqual(al.decide(self.storage, "cmd-one")["decision"], "allow")
        self.assertEqual([p.name for p in self.storage.iterdir()], [al.FILE_NAME])

    def test_a_bad_file_is_not_overwritten_by_an_update(self):
        self.file().write_text("{ broken", encoding="utf-8")
        r = al.update(self.storage, "cmd-one", {"register": True})
        self.assertFalse(r["ok"])
        self.assertEqual(self.file().read_text(), "{ broken")


class RouteTest(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.app.test_client()

    def test_register_enable_confirm_then_decision_over_the_routes(self):
        url = "/api/chat/command-allowlist/cmd-one"
        self.assertEqual(self.client.get(url + "/decision").get_json()["decision"], "refuse")
        self.assertEqual(self.client.patch(url, json={"register": True}).status_code, 200)
        self.assertEqual(self.client.patch(url, json={"enabled": True}).get_json()["command"], {"name": "cmd-one", "enabled": True, "confirm": False})
        self.assertEqual(self.client.get(url + "/decision").get_json()["decision"], "ask")
        self.client.patch(url, json={"confirm": True})
        self.assertEqual(self.client.get(url + "/decision").get_json()["decision"], "allow")
        listed = self.client.get("/api/chat/command-allowlist").get_json()
        self.assertEqual(listed["commands"], [{"name": "cmd-one", "enabled": True, "confirm": True}])

    def test_a_refused_patch_is_400_with_the_reason(self):
        r = self.client.patch("/api/chat/command-allowlist/cmd-one", json={"enabled": True})
        self.assertEqual(r.status_code, 400)
        self.assertIn("register it first", r.get_json()["reason"])
        self.assertEqual(self.client.patch("/api/chat/command-allowlist/cmd-one", data="x").status_code, 400)

    def test_the_methods_are_get_and_patch_only(self):
        self.assertEqual(self.client.post("/api/chat/command-allowlist/cmd-one").status_code, 405)
        self.assertEqual(self.client.put("/api/chat/command-allowlist/cmd-one", json={}).status_code, 405)
        self.assertEqual(self.client.patch("/api/chat/command-allowlist/cmd-one/decision", json={}).status_code, 405)


if __name__ == "__main__":
    unittest.main()
