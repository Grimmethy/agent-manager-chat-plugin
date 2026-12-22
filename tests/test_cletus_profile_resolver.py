"""Tests for the profile resolver, the save check and the folder guard in routes/cletus.py.

Run: .venv/bin/python -m unittest tests/test_cletus_profile_resolver.py

Every folder, profile and config file is made in a temporary directory. No model, network or service is involved.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import profession_select  # noqa: E402
from routes import cletus  # noqa: E402

SKILLS = {"good-skill"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.profiles = self.tmp / "profiles"
        self.rw = self.tmp / "work"
        self.ro = self.tmp / "reference"
        for folder in (self.profiles, self.rw / "sub", self.ro, self.tmp / "outside"):
            folder.mkdir(parents=True)
        (self.profiles / "p.txt").write_text("persona", encoding="utf-8")
        self.config = self.tmp / "guard.json"
        self.write_config()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(cletus.GUARD_CONFIG_ENV, None)

    def write_config(self, folders=None, pages=("Wiki",)):
        folders = {"work": str(self.rw), "reference": str(self.ro)} if folders is None else folders
        self.config.write_text(json.dumps({"folders": folders, "pages": list(pages)}), encoding="utf-8")

    def profile(self, name="alpha", **fields):
        data = {"name": name, "persona": "p.txt", "tools": [], "sources": [], "sharing": "closed", "allowedUrls": [],
                "approval": {"start": "owner-starts", "send": "brief-approved-until-95"}, "skill": "good-skill",
                "folders": [{"name": "work", "access": "read-write"}, {"name": "reference", "access": "read-only"}],
                "provider": "local", "edits": "on", "startingPages": ["Wiki"]}
        data.update(fields)
        data = {k: v for k, v in data.items() if v is not None}
        (self.profiles / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")
        return data

    def resolve(self, pid="alpha"):
        return cletus.resolve_profile(pid, profiles_dir=self.profiles, skills=SKILLS)

    def write(self, path, folder="work", pid="alpha"):
        return cletus.check_write(pid, folder, path, profiles_dir=self.profiles, config_path=str(self.config))

    def save(self, data, config=True):
        return cletus.validate_profile_save(data, profiles_dir=self.profiles, config_path=str(self.config) if config else None)


class ResolveTests(Base):
    def assertConversational(self, got):
        self.assertEqual((got["mode"], got["tier"], got["folders"], got["startingPages"], got["skill"]),
                         ("Conversational", "local", [], [], None))
        self.assertTrue(got["note"])

    def test_known_profile(self):
        data = self.profile()
        self.assertEqual(self.resolve(), {"mode": "alpha", "tier": "local", "note": None, "skill": "good-skill",
                                          "folders": data["folders"], "startingPages": ["Wiki"]})

    def test_conversational_profile_keeps_the_contract_mode_name(self):
        self.profile("conversational", skill=None)
        got = self.resolve("conversational")
        self.assertEqual((got["mode"], got["note"]), ("Conversational", None))

    def test_unknown_skill(self):
        self.profile(skill="no-such-skill")
        got = self.resolve()
        self.assertConversational(got)
        self.assertIn("no-such-skill", got["note"])

    def test_default_skill_list_is_the_selectors(self):
        self.profile()
        with mock.patch.object(profession_select, "available_skills", return_value=set()):
            self.assertConversational(cletus.resolve_profile("alpha", profiles_dir=self.profiles))

    def test_unknown_missing_and_broken_profiles(self):
        (self.profiles / "broken.json").write_text("{", encoding="utf-8")
        self.profile("listed", provider=["local"])
        for pid in ("nobody", "broken", "listed", None):
            with self.subTest(pid=pid):
                self.assertConversational(self.resolve(pid))

    def test_id_with_a_path_in_it_reads_nothing(self):
        self.profile()
        inner = self.profiles / "inner"
        inner.mkdir()
        got = cletus.load_profile("../alpha", profiles_dir=inner)
        self.assertEqual(got, (None, "that is not a profession id"))

    def test_unknown_provider_is_local_with_a_note(self):
        self.profile(provider="mega")
        self.assertConversational(self.resolve())

    def test_cloud_only_with_the_owner_account(self):
        for cloud, tier in (("owner-account", "cloud"), ("owner-switch", "local"), (None, "local")):
            with self.subTest(cloud=cloud):
                self.profile(provider="claude", cloud=cloud)
                got = self.resolve()
                self.assertEqual((got["mode"], got["tier"], got["note"] is None), ("alpha", tier, tier == "cloud"))

    def test_local_provider_never_goes_to_cloud(self):
        self.profile(cloud="owner-account")
        self.assertEqual(self.resolve()["tier"], "local")

    def test_every_repo_profile_resolves(self):
        everything = mock.MagicMock()
        everything.__contains__.return_value = True
        names = [p.stem for p in (ROOT / "profiles").glob("*.json")]
        self.assertIn("security", names)
        for name in names:
            with self.subTest(name=name):
                got = cletus.resolve_profile(name, skills=everything)
                self.assertEqual(got["mode"], "Conversational" if name == "conversational" else name)


class SaveTests(Base):
    def test_known_folders_and_pages(self):
        self.assertIsNone(self.save(self.profile()))

    def test_unknown_folder(self):
        data = self.profile(folders=[{"name": "elsewhere", "access": "read-only"}])
        self.assertIn("unknown folder 'elsewhere'", self.save(data))

    def test_unknown_page(self):
        self.assertIn("unknown page 'Nope'", self.save(self.profile(startingPages=["Nope"])))

    def test_missing_config_refuses_folders_and_pages(self):
        for fields in ({"startingPages": []}, {"folders": []}):
            with self.subTest(fields=fields):
                self.assertIn("cannot be checked", self.save(self.profile(**fields), config=False))
        self.assertIsNone(self.save(self.profile(folders=[], startingPages=[]), config=False))

    def test_config_from_the_environment(self):
        os.environ[cletus.GUARD_CONFIG_ENV] = str(self.config)
        self.assertIsNone(self.save(self.profile(), config=False))

    def test_a_refused_profile_is_not_saved(self):
        self.assertIn("never a path", self.save(self.profile(folders=[{"name": "../work", "access": "read-only"}])))
        self.assertIn("wrong type", self.save(self.profile(provider=["local"])))
        for data in (None, [], {"name": 3}):
            with self.subTest(data=data):
                self.assertTrue(self.save(data).startswith("Not saved:"))


class GuardTests(Base):
    def assertRefused(self, got, why):
        self.assertFalse(got[0], got)
        self.assertIn(why, got[1])

    def test_allowed_write(self):
        self.profile()
        self.assertEqual(self.write("sub/note.txt"), (True, None))

    def test_edits_off_or_absent(self):
        for edits in ("off", None):
            with self.subTest(edits=edits):
                self.profile(edits=edits)
                self.assertRefused(self.write("note.txt"), "edits are off")

    def test_read_only_folder(self):
        self.profile()
        self.assertRefused(self.write("note.txt", folder="reference"), "read-only")

    def test_same_folder_listed_twice_is_read_only(self):
        self.profile(folders=[{"name": "work", "access": "read-write"}, {"name": "work", "access": "read-only"}])
        self.assertRefused(self.write("note.txt"), "that folder is read-only")

    def test_folder_not_in_the_profile(self):
        self.profile()
        self.assertRefused(self.write("note.txt", folder="outside"), "not in this profile")

    def test_unusable_profile(self):
        self.assertRefused(self.write("note.txt", pid="nobody"), "profile cannot be used")

    def test_path_escape(self):
        self.profile()
        for path in ("../outside/x", "sub/../../outside/x", str(self.tmp / "outside" / "x"), "", ".", "sub/", "a//b", "a\0b", None):
            with self.subTest(path=path):
                self.assertFalse(self.write(path)[0])

    def test_symlinks(self):
        self.profile()
        (self.rw / "out").symlink_to(self.tmp / "outside")
        (self.rw / "ref").symlink_to(self.ro)
        (self.rw / "within").symlink_to(self.rw / "sub")
        (self.rw / "dangling").symlink_to(self.tmp / "outside" / "new")
        for path in ("out/x", "ref/x", "within/x", "dangling"):
            with self.subTest(path=path):
                self.assertRefused(self.write(path), "symlink")

    def test_read_only_folder_inside_the_writable_one(self):
        (self.rw / "sub" / "locked").mkdir()
        self.write_config({"work": str(self.rw), "reference": str(self.rw / "sub" / "locked")})
        self.profile()
        for path in ("sub/locked/x", "sub/locked", "sub"):
            with self.subTest(path=path):
                self.assertRefused(self.write(path), "touches a read-only folder")
        self.assertTrue(self.write("sub/open.txt")[0])

    def test_read_only_folder_without_a_path(self):
        self.write_config({"work": str(self.rw)})
        self.profile()
        self.assertRefused(self.write("note.txt"), "cannot be ruled out")

    def test_writable_folder_without_a_path_or_not_there(self):
        self.profile()
        self.write_config({"reference": str(self.ro)})
        self.assertRefused(self.write("note.txt"), "no configured path")
        self.write_config({"work": str(self.tmp / "gone"), "reference": str(self.ro)})
        self.assertRefused(self.write("note.txt"), "does not exist")

    def test_missing_or_broken_config(self):
        self.profile()
        self.assertRefused(cletus.check_write("alpha", "work", "x", profiles_dir=self.profiles), "no folder config is set")
        self.config.unlink()
        self.assertRefused(self.write("x"), "cannot be read")
        for text, why in (("{", "cannot be read"), ("[]", "not a JSON object"),
                          (json.dumps({"folders": {"work": "work"}}), "absolute path"),
                          (json.dumps({"folders": []}), "absolute path"),
                          (json.dumps({"pages": "Wiki"}), "list of titles")):
            with self.subTest(text=text):
                self.config.write_text(text, encoding="utf-8")
                self.assertRefused(self.write("x"), why)


if __name__ == "__main__":
    unittest.main()
