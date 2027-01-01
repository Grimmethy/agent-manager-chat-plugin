"""Tests for the Cletus community profile (FF-1). Run with: python -m unittest test_cletus_community"""
import socket
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_community_profile as ccp
import cletus_guard_test_support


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

    def test_extra_channels_and_their_threads_are_in_place(self):
        place = {"channel_id": "111", "channel_ids": ["444", "555"], "include_threads": True}
        self.assertTrue(ccp.in_place("444", None, place))
        self.assertTrue(ccp.in_place("999", "555", place))
        self.assertFalse(ccp.in_place("333", None, place))
        self.assertFalse(ccp.in_place("999", "333", place))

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


class DraftFilterQueueReleaseTests(unittest.TestCase):
    """FF-6: draft, filter, queue, release a reply to a member's thread question."""

    def setUp(self):
        cletus_guard_test_support.hermetic_guard(self)  # the release step reads the privacy settings

    def test_reply_to_member_drafts_community_reply(self):
        """A reply to a member in a thread is drafted, filtered, queued, and released."""
        import asyncio
        import cletus_community_profile as ccp
        import outreach_posting as op
        import outgoing_filter as ofilt

        # Mock outgoing_filter to avoid loading fingerprint files
        mock_verdict = ofilt.Verdict(blocked=False)
        with mock.patch.object(ofilt, 'check', return_value=mock_verdict):
            client = op.FakeDiscordClient()
            outreach = op.OutreachPoster(client, channel_id="111")
            model_client = mock.AsyncMock()
            model_client.generate = mock.AsyncMock(return_value={"text": "Hello from Cletus!"})

            profile = ccp.CletusCommunityProfile(owner_id="owner-1", outreach_poster=outreach, model_client=model_client)

            thread = {"id": "thread-1", "name": "Test Thread", "parent_id": "111", "channel_id": "111"}
            message = {"id": "msg-1", "content": "What is RMV?", "author_id": "user-1", "thread_id": "thread-1"}

            result = asyncio.run(profile.handle_message(thread, message))

            self.assertIsNotNone(result)
            self.assertEqual(result["message_id"], "msg-1")
            self.assertEqual(len(client.sent_messages), 1)
            self.assertEqual(client.sent_messages[0]["content"], "Hello from Cletus!")
            self.assertEqual(len(outreach.queue), 0)

    def test_failed_send_keeps_item_queued(self):
        import asyncio
        import outreach_posting as op

        class FailingClient:
            async def send_message(self, channel_id, content, mention_roles=None):
                raise RuntimeError("send failed")

        outreach = op.OutreachPoster(FailingClient(), channel_id="111")
        draft = outreach.queue_reply({"text": "hi", "thread_id": "t1"})
        with self.assertRaises(RuntimeError):
            asyncio.run(outreach.release_reply(draft))
        self.assertEqual(len(outreach.queue), 1)

    def test_release_removes_only_released_draft(self):
        import asyncio
        import outreach_posting as op

        client = op.FakeDiscordClient()
        outreach = op.OutreachPoster(client, channel_id="111")
        first = outreach.queue_reply({"text": "first reply", "thread_id": "t1"})
        outreach.queue_reply({"text": "second reply", "thread_id": "t1"})
        asyncio.run(outreach.release_reply(first))
        self.assertEqual(len(outreach.queue), 1)
        self.assertEqual(outreach.queue[0]["text"], "second reply")

    def test_release_removes_only_first_of_duplicate_texts(self):
        import asyncio
        import outreach_posting as op

        client = op.FakeDiscordClient()
        outreach = op.OutreachPoster(client, channel_id="111")
        first = outreach.queue_reply({"text": "same", "thread_id": "t1"})
        outreach.queue_reply({"text": "same", "thread_id": "t2"})
        asyncio.run(outreach.release_reply(first))
        self.assertEqual(len(outreach.queue), 1)
        self.assertEqual(outreach.queue[0]["thread_id"], "t2")

    def test_release_refuses_forbidden_mention_and_keeps_queue(self):
        import asyncio
        import outreach_posting as op

        client = op.FakeDiscordClient()
        outreach = op.OutreachPoster(client, channel_id="111")
        draft = outreach.queue_reply({"text": "ping @everyone now", "thread_id": "t1"})
        with self.assertRaises(op.PostingError):
            asyncio.run(outreach.release_reply(draft))
        self.assertEqual(client.sent_messages, [])
        self.assertEqual(len(outreach.queue), 1)

    def test_release_posts_to_the_outreach_channel(self):
        import asyncio
        import outreach_posting as op

        client = op.FakeDiscordClient()
        outreach = op.OutreachPoster(client, channel_id="777")
        draft = outreach.queue_reply({"text": "hello", "thread_id": "t1"})
        asyncio.run(outreach.release_reply(draft))
        self.assertEqual(len(client.sent_messages), 1)
        self.assertEqual(client.sent_messages[0]["channel_id"], "777")
        self.assertEqual(client.sent_messages[0]["content"], "hello")
        self.assertEqual(len(outreach.queue), 0)


if __name__ == "__main__":
    unittest.main()
