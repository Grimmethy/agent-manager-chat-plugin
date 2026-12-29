"""The profession colour list (static/professions.json) and its Python reader professions.py: no profession uses a reserved colour, every colour is
distinct. No network, no service: the file is read from the checkout.

Run: .venv/bin/python -m unittest test_professions -v
"""
import itertools
import math
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import professions  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)

MIN_DISTANCE = 30  # CIE76 distance in Lab; the same threshold as static/profession-palette.js
IDS = ["ceo", "developer", "security", "operator", "community-manager", "creative", "marketing", "customer-service", "shopkeeper", "accountant", "conversational", "cletus-handler", "dev-manager"]


def _lab(hex_colour):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(hex_colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    x, y, z = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, 0.2126 * r + 0.7152 * g + 0.0722 * b, (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def _distance(a, b):
    return math.dist(_lab(a), _lab(b))


class ProfessionListTest(unittest.TestCase):
    def setUp(self):
        self.data = professions.load_professions()

    def test_the_thirteen_professions_are_listed_in_order_with_labels_and_hex_colours(self):
        self.assertEqual([p["id"] for p in self.data["professions"]], IDS)
        for p in self.data["professions"]:
            self.assertTrue(p["label"].strip(), p["id"])
            self.assertRegex(p["colour"], re.compile(r"^#[0-9A-Fa-f]{6}$"), p["id"])

    def test_the_cletus_handler_profession_is_listed_with_its_marker(self):
        entry = next(p for p in self.data["professions"] if p["id"] == "cletus-handler")
        self.assertEqual(entry["label"], "Cletus handler")
        self.assertEqual(entry["colour"], "#4B1E4A")
        self.assertEqual(entry["marker"], "Cletus-Handler-")
        others = [p["id"] for p in self.data["professions"] if p["id"] != "cletus-handler" and "marker" in p]
        self.assertEqual(others, [])

    def test_the_cletus_handler_colour_is_not_shared_with_another_profession(self):
        colours = professions.colours_by_id(self.data)
        sharing = [p["id"] for p in self.data["professions"] if p["colour"].upper() == colours["cletus-handler"].upper()]
        self.assertEqual(sharing, ["cletus-handler"])

    def test_orange_red_and_grey_are_reserved(self):
        self.assertEqual(professions.reserved_colours(self.data), {"critical": "#F28C28", "edits-on": "#E5383B", "disconnected": "#808080"})

    def test_no_profession_uses_or_comes_near_a_reserved_colour(self):
        for pid, colour in professions.colours_by_id(self.data).items():
            for rid, reserved in professions.reserved_colours(self.data).items():
                self.assertNotEqual(colour.upper(), reserved.upper(), f"{pid} uses {rid}")
                self.assertGreaterEqual(_distance(colour, reserved), MIN_DISTANCE, f"{pid} is near {rid}")

    def test_every_profession_colour_is_distinct(self):
        colours = professions.colours_by_id(self.data)
        self.assertEqual(len({c.upper() for c in colours.values()}), len(colours))
        for (a, ca), (b, cb) in itertools.combinations(colours.items(), 2):
            self.assertGreaterEqual(_distance(ca, cb), MIN_DISTANCE, f"{a} / {b}")

    def test_gold_stays_apart_from_the_critical_orange(self):
        self.assertGreaterEqual(_distance(professions.colours_by_id(self.data)["ceo"], professions.reserved_colours(self.data)["critical"]), MIN_DISTANCE)

    def test_the_default_path_is_the_static_file_the_browser_reads(self):
        self.assertEqual(professions.PALETTE_PATH, Path(__file__).resolve().parent / "static" / "professions.json")
        self.assertTrue(professions.PALETTE_PATH.is_file())

    def test_the_preview_page_reads_the_same_file_by_a_relative_url(self):
        script = (Path(__file__).parent / "static" / "professions-preview.js").read_text()
        self.assertIn("fetch('professions.json')", script)
        for banned in ("setInterval", "setTimeout"):
            self.assertNotIn(banned, script)
        page = (Path(__file__).parent / "static" / "professions-preview.html").read_text()
        self.assertIn('name="viewport"', page)
        self.assertIn('src="professions-preview.js"', page)

    def test_the_plugin_serves_the_list_and_the_preview_page_as_static_files(self):
        client = app.app.test_client()
        listing = client.get("/static/professions.json")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.get_json(), self.data)
        for name in ("professions-preview.html", "professions-preview.js", "profession-palette.js"):
            self.assertEqual(client.get("/static/" + name).status_code, 200, name)
        self.assertEqual(client.get("/static/professions-missing.json").status_code, 404)


if __name__ == "__main__":
    unittest.main()
