"""Tests for the handler chat at 375 px (FF-7). Run with: python3 -m unittest test_handler_chat_mobile.py

Reads the handler-page stylesheet and builder as text. No network.
"""
import pathlib
import re
import socket
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent
CSS = (ROOT / "static" / "handler-page.css").read_text(encoding="utf-8")
JS = (ROOT / "static" / "handler-page.js").read_text(encoding="utf-8")
MEDIA = "@media (max-width: 375px)"


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class HandlerChatMobileTests(NoNetworkTestCase):
    def media_block(self):
        self.assertIn(MEDIA, CSS)
        return CSS[CSS.index(MEDIA):]

    def test_375_rule_makes_waiting_list_one_column(self):
        block = self.media_block()
        self.assertIn(".handler-page-requests", block)
        self.assertIn("flex-direction: column", block)

    def test_no_control_is_revealed_only_on_hover(self):
        self.assertNotIn(":hover", CSS)

    def test_waiting_list_has_no_wide_table(self):
        self.assertNotIn("<table", JS)
        self.assertNotIn("display: table", CSS)

    def test_socket_guard_is_active(self):
        self.assertIsInstance(socket.socket, mock.MagicMock)


class Handler375RuleTests(NoNetworkTestCase):
    def media_body(self):
        start = CSS.index(MEDIA)
        open_at = CSS.index("{", start)
        depth = 0
        for i in range(open_at, len(CSS)):
            if CSS[i] == "{":
                depth += 1
            elif CSS[i] == "}":
                depth -= 1
                if depth == 0:
                    return CSS[open_at + 1:i]
        self.fail("unbalanced @media block")

    def media_rule(self, selector):
        m = re.search(r"(?<![\w-])" + re.escape(selector) + r"\s*\{([^}]*)\}", self.media_body())
        self.assertIsNotNone(m, selector + " has no rule inside the 375 px block")
        return m.group(1)

    def test_375_summary_is_tap_sized(self):
        self.assertIn("min-height: 44px", self.media_rule(".handler-page summary"))

    def test_375_page_padding_is_tight(self):
        self.assertIn("padding: 4px 8px", self.media_rule(".handler-page"))

    def test_375_request_row_has_vertical_padding(self):
        self.assertIn("padding: 6px 0", self.media_rule(".handler-page-request"))


if __name__ == "__main__":
    unittest.main()
