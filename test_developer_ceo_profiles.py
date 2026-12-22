"""The Developer and CEO profiles, and the profile "cloud" rule in the profession selector. Real profile files and temporary ones; a
temporary session store and skills folder; no model, no network, no live service.

Run: .venv/bin/python -m unittest test_developer_ceo_profiles -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import app  # noqa: E402
import chat_sessions  # noqa: E402
import cletus_profiles  # noqa: E402
import handoff  # noqa: E402
import professions  # noqa: E402
import profession_select  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)

PROFILES = Path(__file__).resolve().parent / "profiles"


def load(name):
    profile, why = cletus_profiles.load_profile(str(PROFILES / (name + ".json")))
    assert why is None, why
    return profile


class ProfileTest(unittest.TestCase):
    def test_every_profession_in_the_list_has_a_profile_that_loads(self):
        for row in professions.load_professions()["professions"]:
            with self.subTest(row["id"]):
                self.assertEqual(load(row["id"])["name"], row["id"])

    def test_the_two_profiles_give_no_tools_sources_urls_or_edits(self):
        for name in ("developer", "ceo"):
            with self.subTest(name):
                p = load(name)
                self.assertEqual((p["tools"], p["sources"], p["allowedUrls"], p["sharing"], p["edits"]), ([], [], [], "closed", "off"))
                self.assertEqual((p["provider"], p["model"], p["cloud"]), ("local", None, "owner-switch"))

    def test_their_skill_and_starting_pages(self):
        self.assertEqual((load("developer")["skill"], load("developer")["startingPages"]), (None, ["skill/developer", "skill/principles"]))
        self.assertEqual((load("ceo")["skill"], load("ceo")["startingPages"]), ("ceo", ["skill/ceo"]))

    def test_the_personas_name_their_reply_prefix(self):
        for name, prefix in (("developer", "`Developer-`"), ("ceo", "`CEO-`")):
            with self.subTest(name):
                self.assertIn("Start every reply with " + prefix, cletus_profiles.resolve_persona(load(name), str(PROFILES)))
        self.assertIn("never the owner's own answer or approval", cletus_profiles.resolve_persona(load("ceo"), str(PROFILES)))

    def test_choosing_them_gives_their_persona(self):
        for name in ("developer", "ceo"):
            with self.subTest(name):
                got = profession_select.choose(name, skills={"ceo"})
                self.assertEqual((got["profession"], got["provider"], got["note"]), (name, "local", None))
                self.assertEqual(got["persona"], (PROFILES / (name + ".persona.txt")).read_text(encoding="utf-8"))


class CloudRuleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, **fields):
        (self.dir / (name + ".persona.txt")).write_text("persona of " + name, encoding="utf-8")
        data = {"name": name, "persona": name + ".persona.txt", "tools": [], "sources": [], "sharing": "closed", "allowedUrls": [],
                "approval": {"start": "owner-starts", "send": "brief-approved-until-95"}, **fields}
        (self.dir / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")

    def choose(self, name):
        return profession_select.choose(name, profiles_dir=self.dir, skills=set())

    def test_owner_switch_never_selects_the_cloud_provider(self):
        self.write("developer", provider="claude", model="opus", cloud="owner-switch")
        got = self.choose("developer")
        self.assertEqual((got["profession"], got["provider"], got["model"], got["persona"]),
                         ("developer", None, None, "persona of developer"))
        self.assertIn("only when you switch to it", got["note"])

    def test_owner_account_and_a_local_default_are_applied_as_written(self):
        self.write("developer", provider="claude", model="opus", cloud="owner-account")
        self.write("ceo", provider="local", cloud="owner-switch")
        self.assertEqual((self.choose("developer")["provider"], self.choose("developer")["model"]), ("claude", "opus"))
        self.assertEqual((self.choose("ceo")["provider"], self.choose("ceo")["note"]), ("local", None))

    def test_the_fallback_profile_honours_it_too_and_keeps_both_reasons(self):
        self.write("conversational", provider="claude", cloud="owner-switch")
        self.write("developer", skill="missing-skill")
        got = self.choose("developer")
        self.assertEqual((got["profession"], got["provider"]), ("conversational", None))
        self.assertIn("does not exist", got["note"])
        self.assertIn("only when you switch to it", got["note"])

    def test_the_route_leaves_a_local_chat_local(self):
        self.write("developer", provider="claude", cloud="owner-switch")
        storage = self.dir / "store"
        sid = chat_sessions.start_new_conversation(storage, [str(self.dir)], provider="local", model=None)["id"]
        with mock.patch.object(app, "CHAT_STORAGE_DIR", storage), mock.patch.object(profession_select, "PROFILES_DIR", self.dir), \
                mock.patch.object(handoff, "needs_summary", return_value=False):
            resp = app.app.test_client().patch("/api/chat/%s/profession" % sid, json={"profession": "developer"})
        self.assertEqual(resp.status_code, 200)
        got = resp.get_json()["session"]
        self.assertEqual((got["profession"], got["provider"]), ("developer", "local"))
        self.assertIn("only when you switch to it", got["transcript"][-1]["text"])


if __name__ == "__main__":
    unittest.main()
