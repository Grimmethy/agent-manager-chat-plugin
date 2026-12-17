"""Mini card files (static/mini-card.js, .css, preview page, docs/mini-card.md): present, served by the plugin, and in step with the palette
and the effects. Behaviour tests are in test/mini-card.test.mjs. No network, no service.

Run: .venv/bin/python -m unittest test_mini_card -v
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
FILES = ("mini-card.js", "mini-card.css", "mini-card-preview.html", "mini-card-preview.js")


class MiniCardFilesTest(unittest.TestCase):
    def test_the_plugin_serves_the_files(self):
        client = app.app.test_client()
        for name in FILES:
            self.assertEqual(client.get("/static/" + name).status_code, 200, name)

    def test_the_card_uses_the_palette_and_the_effects_modules_by_relative_import(self):
        js = (ROOT / "static" / "mini-card.js").read_text()
        self.assertIn("from './chat-effects.js'", js)
        self.assertIn("from './profession-palette.js'", js)
        self.assertTrue((ROOT / "static" / "chat-effects.js").is_file() and (ROOT / "static" / "profession-palette.js").is_file())

    def test_the_preview_reads_the_palette_file_and_the_palette_has_every_profession_the_preview_lists(self):
        page = (ROOT / "static" / "mini-card-preview.js").read_text()
        self.assertIn("fetch('professions.json')", page)
        self.assertEqual(len(professions.colours_by_id()), 11)

    def test_the_card_tile_height_is_at_least_the_touch_target_and_the_numbers_match_the_doc(self):
        css = (ROOT / "static" / "mini-card.css").read_text()
        height = int(re.search(r"--mini-tile-height:\s*(\d+)px", css).group(1))
        self.assertGreaterEqual(height, 44)
        js = (ROOT / "static" / "mini-card.js").read_text()
        doc = (ROOT / "docs" / "mini-card.md").read_text()
        for name, value in (("SWIPE_MIN_DISTANCE", "48"), ("SWIPE_MAX_VERTICAL_RATIO", "0.6"), ("MIN_TOUCH_TARGET", "44")):
            self.assertRegex(js, re.compile(r"export const " + name + r" = " + re.escape(value) + ";"))
        self.assertIn("48 px", doc)
        self.assertIn("0.6", doc)
        self.assertIn("44 px", doc)

    def test_nothing_polls_and_the_page_has_a_viewport(self):
        for name in FILES:
            text = (ROOT / "static" / name).read_text()
            for banned in ("setInterval", "setTimeout"):
                self.assertNotIn(banned, text)
        self.assertIn('name="viewport"', (ROOT / "static" / "mini-card-preview.html").read_text())


if __name__ == "__main__":
    unittest.main()
