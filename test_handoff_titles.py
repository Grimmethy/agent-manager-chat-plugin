"""Tests for handoff_titles.resolve_handoff (pure; the resolver is injected, no command is run).

Run: python -m unittest test_handoff_titles -v
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import handoff_titles  # noqa: E402

PAGES = {
    "open-page": "Open Page Title",
    "plain": {"title": "Plain Title", "closed": False},
    "secret": {"title": "SECRET TITLE", "closed": True},
}


def resolver(slug):
    return PAGES.get(slug)


class ResolveTest(unittest.TestCase):
    def labels(self, slugs, access=False, fn=resolver):
        return [(r["slug"], r["status"], r["label"]) for r in handoff_titles.resolve_handoff(slugs, fn, access)["rows"]]

    def test_open_pages_show_their_titles_in_the_order_sent(self):
        self.assertEqual(self.labels(["plain", "open-page"]), [("plain", "ok", "Plain Title"), ("open-page", "ok", "Open Page Title")])

    def test_a_closed_page_is_the_word_closed_only_for_a_reader_without_access(self):
        out = handoff_titles.resolve_handoff(["secret"], resolver, False)
        self.assertEqual(out["rows"][0]["label"], "closed")
        self.assertIsNone(out["rows"][0]["title"])
        self.assertNotIn("SECRET", json.dumps(out))

    def test_a_closed_page_shows_its_title_with_closed_for_a_reader_with_access(self):
        self.assertEqual(self.labels(["secret"], access=True), [("secret", "closed", "SECRET TITLE (closed)")])

    def test_an_odd_closed_value_counts_as_closed(self):
        for odd in (True, 1, "yes", "false", "", []):
            out = handoff_titles.resolve_handoff(["x"], lambda s, o=odd: {"title": "HIDDEN", "closed": o}, False)
            self.assertEqual(out["rows"][0]["label"], "closed", odd)
            self.assertNotIn("HIDDEN", json.dumps(out))

    def test_access_must_be_exactly_true(self):
        for not_true in (None, 1, "yes", [], {}):
            self.assertEqual(self.labels(["secret"], access=not_true)[0][2], "closed", not_true)

    def test_an_unknown_slug_shows_not_found_with_the_slug_and_is_listed_for_the_sender(self):
        out = handoff_titles.resolve_handoff(["open-page", "missing-page"], resolver, False)
        self.assertEqual((out["rows"][1]["slug"], out["rows"][1]["label"], out["rows"][1]["status"]), ("missing-page", "not found", "not-found"))
        self.assertEqual(out["notFound"], ["missing-page"])

    def test_an_invalid_slug_is_not_passed_to_the_resolver(self):
        calls = []
        out = handoff_titles.resolve_handoff(["../x", "", None, 5, "a b"], lambda s: calls.append(s), False)
        self.assertEqual(calls, [])
        self.assertTrue(all(r["label"] == "not found" for r in out["rows"]))
        self.assertEqual(len(out["rows"]), 5)

    def test_a_resolver_that_raises_makes_only_that_row_not_found(self):
        def flaky(slug):
            if slug == "bad":
                raise RuntimeError("down")
            return "T-" + slug
        out = handoff_titles.resolve_handoff(["bad", "good"], flaky, False)
        self.assertEqual([r["label"] for r in out["rows"]], ["not found", "T-good"])
        self.assertIn("resolver failed", out["rows"][0]["reason"])
        self.assertEqual(out["notFound"], ["bad"])

    def test_an_empty_title_is_not_found(self):
        self.assertEqual(self.labels(["x"], fn=lambda s: "  "), [("x", "not-found", "not found")])
        self.assertEqual(self.labels(["x"], fn=lambda s: {"closed": False}), [("x", "not-found", "not found")])

    def test_a_repeated_slug_appears_once_and_a_bad_list_gives_no_rows(self):
        self.assertEqual(len(handoff_titles.resolve_handoff(["plain", "plain"], resolver, False)["rows"]), 1)
        for bad in (None, "plain", 5):
            self.assertEqual(handoff_titles.resolve_handoff(bad, resolver, False), {"rows": [], "notFound": []})

    def test_the_resolver_is_called_once_per_distinct_slug(self):
        calls = []
        handoff_titles.resolve_handoff(["plain", "open-page", "plain"], lambda s: calls.append(s) or "t", False)
        self.assertEqual(calls, ["plain", "open-page"])


if __name__ == "__main__":
    unittest.main()
