"""Tests for the Cletus community profile (FF-1). Run with: python -m unittest test_cletus_community"""
import socket
import unittest
from unittest import mock

import cletus_community_profile as ccp


class FakeDiscordClient:
    """In-process stand-in for the discord.py Client surface these tests use. No network."""

    def __init__(self):
        self.handlers = {}
        self.sent = []

    def event(self, fn):
        self.handlers[fn.__name__] = fn
        return fn

    def send_message(self, channel_id, text):
        self.sent.append((channel_id, text))


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class ProfileShapeTests(NoNetworkTestCase):
    def test_tools_have_no_github_write_and_no_browser(self):
        for tool in ccp.TOOLS:
            self.assertNotIn("write", tool)
            self.assertNotIn("browser", tool)

    def test_sharing_filter_is_c1_c2(self):
        self.assertEqual(ccp.SHARING_FILTER, "C1/C2")

    def test_sources_are_the_four_public_kinds(self):
        self.assertEqual(
            set(ccp.SOURCES),
            {"public_repos", "feature_forge_public_parts", "monocle_research_files", "daily_summaries"},
        )

    def test_persona_is_non_empty_text(self):
        self.assertIsInstance(ccp.SHOP_VOICE, str)
        self.assertTrue(ccp.SHOP_VOICE.strip())


class PlaceTests(NoNetworkTestCase):
    def setUp(self):
        super().setUp()
        self.place = {"channel_id": "111", "include_threads": True}

    def test_message_in_the_clankers_channel_is_in_place(self):
        self.assertTrue(ccp.in_place("111", None, self.place))

    def test_message_in_a_thread_of_the_clankers_channel_is_in_place(self):
        self.assertTrue(ccp.in_place("222", "111", self.place))

    def test_message_in_another_channel_is_not_in_place(self):
        self.assertFalse(ccp.in_place("333", None, self.place))

    def test_thread_of_another_channel_is_not_in_place(self):
        self.assertFalse(ccp.in_place("222", "333", self.place))

    def test_threads_excluded_when_flag_is_off(self):
        place = {"channel_id": "111", "include_threads": False}
        self.assertFalse(ccp.in_place("222", "111", place))


class ReplyRouteTests(NoNetworkTestCase):
    def test_reply_goes_to_outreach_queue_tagged_with_c1_c2(self):
        queue = []
        item = ccp.route_reply("hello", queue)
        self.assertEqual(queue, [item])
        self.assertEqual(item["text"], "hello")
        self.assertEqual(item["sharing_filter"], "C1/C2")

    def test_reply_route_name(self):
        self.assertEqual(ccp.REPLY_ROUTE, "outreach_queue")

    def test_queue_must_be_a_list(self):
        with self.assertRaises(TypeError):
            ccp.route_reply("hello", None)


class FakeClientTests(NoNetworkTestCase):
    def test_fake_client_records_sends_without_network(self):
        client = FakeDiscordClient()

        @client.event
        def on_message(message):
            return message

        self.assertIn("on_message", client.handlers)
        client.send_message("111", "hi")
        self.assertEqual(client.sent, [("111", "hi")])


if __name__ == "__main__":
    unittest.main()
