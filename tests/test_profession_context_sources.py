"""Sources loaded into a turn through profession_context.SOURCE_LOADERS: fake loaders patched in, temporary profiles, no live service.

Run: .venv/bin/python -m unittest test_profession_context_sources -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

import profession_context  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)


class SourcesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.skills = self.dir / "skills"
        self.skills.mkdir()
        (self.dir / "persona.txt").write_text("persona")
        patcher = mock.patch.dict(os.environ, {"CHAT_WIKILINK_CONFIG": str(self.dir / "none.toml")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def profile(self, name, sources):
        data = {"name": name, "persona": "persona.txt", "tools": [], "sources": list(sources), "sharing": "closed",
                "allowedUrls": [], "approval": {"start": "owner-starts", "send": "brief-approved-until-95"}, "startingPages": []}
        (self.dir / (name + ".json")).write_text(json.dumps(data))

    def load(self, profession, sources, loaders):
        self.profile(profession, sources)
        session = {"persona": "x", "profession": profession}
        with mock.patch.dict(profession_context.SOURCE_LOADERS, loaders, clear=True):
            return profession_context.load(session, profiles_dir=self.dir, skills_dir=self.skills)

    def test_a_loaded_source_text_is_in_the_returned_text(self):
        seen = []

        def loader(access):
            seen.append(access)
            return "SOURCE-BODY", None

        text, note = self.load("developer", ["brain-dump"], {"brain-dump": loader})
        self.assertIn("### source brain-dump\n\nSOURCE-BODY", text)
        self.assertIsNone(note)
        self.assertEqual(seen, ["owner"])

    def test_a_reason_from_the_loader_is_in_the_note(self):
        text, note = self.load("developer", ["brain-dump"], {"brain-dump": lambda access: (None, "not in the wiki")})
        self.assertEqual(note, "Not loaded for the developer profession: source brain-dump (not in the wiki).")
        self.assertEqual(text, note)

    def test_a_raising_loader_is_named_and_the_other_source_still_loads(self):
        def broken(access):
            raise RuntimeError("boom")

        loaders = {"brain-dump": broken, "real-estate": lambda access: ("GOOD-BODY", None)}
        text, note = self.load("developer", ["brain-dump", "real-estate"], loaders)
        self.assertIn("source brain-dump (RuntimeError)", note)
        self.assertIn("### source real-estate\n\nGOOD-BODY", text)

    def test_a_source_with_no_loader_keeps_the_existing_wording(self):
        text, note = self.load("developer", ["brain-dump"], {})
        self.assertEqual(note, "Not loaded for the developer profession: source brain-dump (the chat has no loader for it).")

    def test_a_profile_with_no_sources_returns_no_text_and_no_note(self):
        self.assertEqual(self.load("developer", [], {}), ("", None))


if __name__ == "__main__":
    unittest.main()
