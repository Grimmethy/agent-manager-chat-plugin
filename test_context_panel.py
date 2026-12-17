"""Tests for context_panel (pure; resolver and size function are injected, no command is run).

Run: python -m unittest test_context_panel -v
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import context_panel as cp  # noqa: E402

TITLES = {"alpha-page": "Alpha Page", "beta/page": "Beta Page", "gamma": "Gamma"}
SIZES = {"alpha-page": 120, "beta/page": 4096, "gamma": 0}


def resolver(slug):
    return TITLES.get(slug)


def size_fn(slug):
    return SIZES.get(slug)


class ExtractTest(unittest.TestCase):
    def test_links_are_found_in_order_without_repeats_and_an_alias_keeps_the_slug_only(self):
        out = cp.extract_links("see [[alpha-page]] and [[beta/page|the beta]] then [[alpha-page]] again")
        self.assertEqual(out, {"slugs": ["alpha-page", "beta/page"], "ignored": []})

    def test_invalid_link_text_is_ignored_and_reported(self):
        out = cp.extract_links("[[ok]] [[two words]] [[../x]] [[]] [[ok]]")
        self.assertEqual(out["slugs"], ["ok"])
        self.assertEqual(out["ignored"], ["two words", "../x", ""])

    def test_no_links_and_non_text_give_nothing(self):
        for msg in ("no links [x] [[unclosed", "", None, 5):
            self.assertEqual(cp.extract_links(msg), {"slugs": [], "ignored": []}, msg)


class RowsTest(unittest.TestCase):
    def test_each_row_has_slug_title_and_size(self):
        rows = cp.panel_rows(["alpha-page", "gamma"], resolver, size_fn)
        self.assertEqual([(r["slug"], r["title"], r["size"], r["unresolved"]) for r in rows], [("alpha-page", "Alpha Page", 120, False), ("gamma", "Gamma", 0, False)])
        self.assertEqual(rows[0]["source"], "context")

    def test_an_unresolved_slug_is_flagged_with_not_found_and_keeps_its_slug(self):
        row = cp.panel_rows(["missing"], resolver, size_fn)[0]
        self.assertEqual((row["slug"], row["title"], row["unresolved"], row["size"]), ("missing", "not found", True, None))
        self.assertEqual(row["reason"], "no page for this slug")

    def test_an_empty_or_blank_title_is_unresolved(self):
        for title in ("", "   ", 5, {}):
            self.assertTrue(cp.panel_rows(["gamma"], lambda s, t=title: t, size_fn)[0]["unresolved"], title)

    def test_a_resolver_that_raises_flags_only_that_row(self):
        def flaky(slug):
            if slug == "bad":
                raise RuntimeError("down")
            return resolver(slug)
        rows = cp.panel_rows(["bad", "gamma"], flaky, size_fn)
        self.assertEqual([r["unresolved"] for r in rows], [True, False])
        self.assertIn("resolver failed", rows[0]["reason"])

    def test_an_unknown_or_failing_size_is_none_and_the_row_still_resolves(self):
        def broken(slug):
            raise OSError("x")
        for fn in (lambda s: None, broken, lambda s: -1, lambda s: True, lambda s: "big"):
            row = cp.panel_rows(["gamma"], resolver, fn)[0]
            self.assertEqual((row["title"], row["size"], row["unresolved"]), ("Gamma", None, False))

    def test_invalid_and_repeated_slugs_are_dropped_and_a_bad_list_gives_no_rows(self):
        self.assertEqual([r["slug"] for r in cp.panel_rows(["gamma", "gamma", "a b", None], resolver, size_fn)], ["gamma"])
        self.assertEqual(cp.panel_rows(None, resolver, size_fn), [])

    def test_the_resolver_is_not_called_for_an_invalid_slug(self):
        calls = []
        cp.panel_rows(["../x"], lambda s: calls.append(s), size_fn)
        self.assertEqual(calls, [])


class MessageTest(unittest.TestCase):
    def test_a_posted_link_adds_a_row_marked_as_a_posted_link_and_existing_rows_stay(self):
        rows = cp.panel_rows(["gamma"], resolver, size_fn)
        out = cp.add_links_from_message(rows, "look at [[beta/page]] and [[gamma]]", resolver, size_fn)
        self.assertEqual(out["added"], ["beta/page"])
        self.assertEqual([r["slug"] for r in out["rows"]], ["gamma", "beta/page"])
        self.assertEqual(out["rows"][1]["source"], "posted link")
        self.assertEqual(out["rows"][0]["source"], "context")

    def test_an_unresolvable_posted_link_is_a_flagged_row_for_the_sender_notice(self):
        out = cp.add_links_from_message([], "see [[nope]]", resolver, size_fn)
        self.assertEqual([(r["slug"], r["title"], r["unresolved"]) for r in out["rows"]], [("nope", "not found", True)])

    def test_the_input_rows_are_not_changed_and_bad_input_is_safe(self):
        rows = cp.panel_rows(["gamma"], resolver, size_fn)
        before = copy.deepcopy(rows)
        cp.add_links_from_message(rows, "[[beta/page]]", resolver, size_fn)
        self.assertEqual(rows, before)
        self.assertEqual(cp.add_links_from_message(None, None, resolver, size_fn), {"rows": [], "added": [], "ignored": []})


class RemoveSearchTest(unittest.TestCase):
    def setUp(self):
        self.rows = cp.panel_rows(["alpha-page", "beta/page", "gamma"], resolver, size_fn)

    def test_remove_drops_only_that_slug_and_leaves_the_input(self):
        before = copy.deepcopy(self.rows)
        self.assertEqual([r["slug"] for r in cp.remove_row(self.rows, "beta/page")], ["alpha-page", "gamma"])
        self.assertEqual(self.rows, before)
        self.assertEqual(len(cp.remove_row(self.rows, "unknown")), 3)
        self.assertEqual(cp.remove_row(None, "x"), [])

    def test_search_matches_slug_or_title_ignoring_case_and_spaces(self):
        self.assertEqual([r["slug"] for r in cp.search_rows(self.rows, "  BETA ")], ["beta/page"])
        self.assertEqual([r["slug"] for r in cp.search_rows(self.rows, "alpha page")], ["alpha-page"])
        self.assertEqual([r["slug"] for r in cp.search_rows(self.rows, "page")], ["alpha-page", "beta/page"])
        self.assertEqual(cp.search_rows(self.rows, "zzz"), [])

    def test_an_empty_query_gives_every_row_as_a_new_list(self):
        for q in ("", "   ", None):
            out = cp.search_rows(self.rows, q)
            self.assertEqual(out, self.rows)
            self.assertIsNot(out, self.rows)


if __name__ == "__main__":
    unittest.main()
