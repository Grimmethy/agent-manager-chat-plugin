"""Tests for the handler chat at 375 px (FF-7). Run with: python3 -m unittest test_handler_chat_mobile.py

Reads the handler-page stylesheet and builder as text. No network.
"""
import pathlib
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


if __name__ == "__main__":
    unittest.main()
