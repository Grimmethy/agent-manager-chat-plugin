import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME

import unittest

from cletus_bold_filter import EmptyBoldFilter


def run_chunks(chunks):
    f = EmptyBoldFilter()
    out = [f.feed(c) for c in chunks]
    out.append(f.finish())
    return "".join(out)


def run_single(text):
    return run_chunks([text])


def run_chars(text):
    return run_chunks(list(text))


CASES = [
    "****",
    "** **",
    "a****b",
    "a** **b",
    "**Title**",
    "Some **Title** here and ** **more",
    "a* *b",
    "a** *b",
    "x**",
    "plain text with no bold",
]


class EmptyBoldFilterTests(unittest.TestCase):
    def test_four_stars_removed(self):
        self.assertEqual(run_single("****"), "")

    def test_stars_with_space_removed(self):
        self.assertEqual(run_single("** **"), "")

    def test_surrounding_text_kept(self):
        self.assertEqual(run_single("a****b"), "ab")

    def test_pair_split_across_two_feeds_removed(self):
        self.assertEqual(run_chunks(["a**", " **b"]), "ab")

    def test_pair_split_as_stars_then_space_then_stars_removed(self):
        self.assertEqual(run_chunks(["a**", " ", "**b"]), "ab")

    def test_real_bold_passes_through_single_feed(self):
        self.assertEqual(run_single("**Title**"), "**Title**")

    def test_real_bold_passes_through_character_by_character(self):
        self.assertEqual(run_chars("**Title**"), "**Title**")

    def test_lone_trailing_star_held_then_returned_by_finish(self):
        f = EmptyBoldFilter()
        self.assertEqual(f.feed("a*"), "a")
        self.assertEqual(f.finish(), "*")

    def test_feed_and_finish_return_str(self):
        f = EmptyBoldFilter()
        self.assertIsInstance(f.feed("x"), str)
        self.assertIsInstance(f.finish(), str)

    def test_character_by_character_matches_single_feed(self):
        for text in CASES:
            with self.subTest(text=text):
                self.assertEqual(run_chars(text), run_single(text))

    def test_expected_output_for_each_case(self):
        expected = {
            "****": "",
            "** **": "",
            "a****b": "ab",
            "a** **b": "ab",
            "**Title**": "**Title**",
            "Some **Title** here and ** **more": "Some **Title** here and more",
            "a* *b": "a* *b",
            "a** *b": "a** *b",
            "x**": "x**",
            "plain text with no bold": "plain text with no bold",
        }
        for text, want in expected.items():
            with self.subTest(text=text):
                self.assertEqual(run_single(text), want)


if __name__ == "__main__":
    unittest.main()
