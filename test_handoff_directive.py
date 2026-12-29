"""Tests for handoff_directive.parse_directives.

Pure data in, pure data out: nothing here writes a file or touches the network.

Run: python -m unittest test_handoff_directive -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import handoff_directive as hd  # noqa: E402


class BasicParsingTests(unittest.TestCase):
    """The happy path: a directive line is recognised and split correctly."""

    def test_single_directive(self):
        result = hd.parse_directives("handoff other-chat: some piece")
        self.assertEqual(result, [("other-chat", "some piece")])

    def test_multiple_directives_in_one_turn(self):
        result = hd.parse_directives(
            "handoff chat-a: first piece\nhandoff chat-b: second piece"
        )
        self.assertEqual(
            result,
            [("chat-a", "first piece"), ("chat-b", "second piece")],
        )

    def test_piece_may_contain_colons(self):
        result = hd.parse_directives("handoff other-chat: a: b: c")
        self.assertEqual(result, [("other-chat", "a: b: c")])

    def test_piece_may_contain_multiple_words(self):
        result = hd.parse_directives("handoff other-chat: hello world from me")
        self.assertEqual(result, [("other-chat", "hello world from me")])

    def test_whitespace_around_colon_is_stripped(self):
        result = hd.parse_directives("handoff  other-chat  :  some piece  ")
        self.assertEqual(result, [("other-chat", "some piece")])


class CutShortTests(unittest.TestCase):
    """A cut-short turn produces no directives, regardless of content."""

    def test_cut_short_returns_empty(self):
        self.assertEqual(
            hd.parse_directives("handoff other-chat: piece", cut_short=True), []
        )

    def test_cut_short_with_multiple_directives(self):
        self.assertEqual(
            hd.parse_directives(
                "handoff a: x\nhandoff b: y", cut_short=True
            ),
            [],
        )


class StartedByHandoffTests(unittest.TestCase):
    """A turn started by a handoff produces no directives."""

    def test_started_by_handoff_returns_empty(self):
        self.assertEqual(
            hd.parse_directives(
                "handoff other-chat: piece", started_by_handoff=True
            ),
            [],
        )

    def test_started_by_handoff_with_multiple_directives(self):
        self.assertEqual(
            hd.parse_directives(
                "handoff a: x\nhandoff b: y", started_by_handoff=True
            ),
            [],
        )


class NoDirectiveTests(unittest.TestCase):
    """A turn without a directive line produces nothing."""

    def test_no_directive_line(self):
        self.assertEqual(hd.parse_directives("just some text"), [])

    def test_mid_sentence_handoff_is_ignored(self):
        self.assertEqual(
            hd.parse_directives("please handoff this to the other chat"), []
        )

    def test_handoff_without_colon_is_ignored(self):
        self.assertEqual(
            hd.parse_directives("handoff other-chat some piece"), []
        )

    def test_handoff_with_empty_piece_is_ignored(self):
        self.assertEqual(
            hd.parse_directives("handoff other-chat:"), []
        )

    def test_empty_string(self):
        self.assertEqual(hd.parse_directives(""), [])

    def test_whitespace_only(self):
        self.assertEqual(hd.parse_directives("   \n  \t  "), [])

    def test_malformed_lines(self):
        self.assertEqual(
            hd.parse_directives("handoff\nhandoff ::\nhandoff  :  "), []
        )


class OrderPreservationTests(unittest.TestCase):
    """Directives appear in the order they were written."""

    def test_order_matches_appearance(self):
        text = (
            "first line\n"
            "handoff zeta: z\n"
            "middle\n"
            "handoff alpha: a\n"
            "end\n"
        )
        result = hd.parse_directives(text)
        self.assertEqual(
            result,
            [("zeta", "z"), ("alpha", "a")],
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
