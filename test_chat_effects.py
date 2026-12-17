"""State effects files (static/chat-effects.js and .css, docs/chat-effects.md): present, served by the plugin as static files, and in step with
the colour list. The behaviour tests are in test/chat-effects.test.mjs. No network, no service.

Run: .venv/bin/python -m unittest test_chat_effects -v
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import professions  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)

ROOT = Path(__file__).parent


class ChatEffectsFilesTest(unittest.TestCase):
    def test_the_plugin_serves_the_effects_files(self):
        client = app.app.test_client()
        for name in ("chat-effects.js", "chat-effects.css"):
            self.assertEqual(client.get("/static/" + name).status_code, 200, name)

    def test_the_css_reserved_colours_are_the_palette_reserved_colours(self):
        css = (ROOT / "static" / "chat-effects.css").read_text()
        reserved = professions.reserved_colours()
        self.assertRegex(css, re.compile(r"--fx-critical:\s*" + reserved["critical"], re.I))
        self.assertRegex(css, re.compile(r"--fx-disconnected:\s*" + reserved["disconnected"], re.I))

    def test_the_spec_names_each_effect_and_the_reduced_motion_rule(self):
        doc = (ROOT / "docs" / "chat-effects.md").read_text()
        for word in ("Shake", "dim pulse", "disconnected", "reduced motion", "375 px", "cannot be read"):
            self.assertIn(word, doc)

    def test_nothing_in_the_effects_files_polls(self):
        for name in ("chat-effects.js", "chat-effects.css"):
            text = (ROOT / "static" / name).read_text()
            for banned in ("setInterval", "setTimeout"):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
