"""Tests for the Outreach posting API (FF-3). Run with: python -m unittest test_outreach_posting

The Discord gateway is always stubbed in tests (a fake client with discord.py's Client interface),
no network.
"""
import json
import socket
import unittest
from unittest import mock

import outreach_posting as op


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class FakeDiscordClient(op.FakeDiscordClient):
    """In-process stand-in for the discord.py Client surface these tests use. No network."""
    pass


class DailySummaryTests(NoNetworkTestCase):
    def setUp(self):
        self.client = FakeDiscordClient()

    def test_daily_summary_posts_with_opt_in_role_mention(self):
        import asyncio
        result = asyncio.run(op.post_daily_summary(self.client, "111", "9", "Today's updates"))
        self.assertEqual(result["message_id"], "msg-1")
        self.assertEqual(len(self.client.sent_messages), 1)
        sent = self.client.sent_messages[0]
        self.assertEqual(sent["channel_id"], "111")
        self.assertIn("<@&9>", sent["content"])
        self.assertIn("Today's updates", sent["content"])
        self.assertEqual(sent["mention_roles"], ["9"])

    def test_second_ping_same_day_is_refused(self):
        import asyncio
        asyncio.run(op.post_daily_summary(self.client, "111", "9", "First"))
        with self.assertRaises(op.AlreadyPingedToday):
            asyncio.run(op.post_daily_summary(self.client, "111", "9", "Second"))
        self.assertEqual(len(self.client.sent_messages), 1)

    def test_different_days_allow_second_ping(self):
        import asyncio
        asyncio.run(op.post_daily_summary(self.client, "111", "9", "First"))
        # Manually advance the date
        with mock.patch("outreach_posting.date") as mock_date:
            from datetime import date as real_date
            mock_date.today.return_value = real_date(2026, 1, 2)
            result = asyncio.run(op.post_daily_summary(self.client, "111", "9", "Second"))
            self.assertEqual(result["message_id"], "msg-2")

    def test_forbidden_mentions_are_refused(self):
        import asyncio
        with self.assertRaises(op.PostingError):
            asyncio.run(op.post_daily_summary(self.client, "111", "9", "Hello @everyone"))
        with self.assertRaises(op.PostingError):
            asyncio.run(op.post_daily_summary(self.client, "111", "9", "Hello @here"))

    def test_build_daily_summary_formats_correctly(self):
        text = op.build_daily_summary("Hello", "9")
        self.assertEqual(text, "Hello\n\n<@&9>")


class ProjectThreadTests(NoNetworkTestCase):
    def setUp(self):
        self.client = FakeDiscordClient()
        op.clear_project_cache()

    def test_create_project_thread(self):
        import asyncio
        result = asyncio.run(op.get_or_create_project_thread(self.client, "111", "proj-1", "My Project"))
        self.assertEqual(result["thread_id"], "thread-1")
        self.assertEqual(result["channel_id"], "thread-channel-thread-1")
        self.assertEqual(len(self.client.created_threads), 1)

    def test_second_call_returns_cached_thread(self):
        import asyncio
        result1 = asyncio.run(op.get_or_create_project_thread(self.client, "111", "proj-1", "My Project"))
        result2 = asyncio.run(op.get_or_create_project_thread(self.client, "111", "proj-1", "My Project"))
        self.assertEqual(result1["thread_id"], result2["thread_id"])
        self.assertEqual(len(self.client.created_threads), 1)

    def test_different_projects_get_different_threads(self):
        import asyncio
        result1 = asyncio.run(op.get_or_create_project_thread(self.client, "111", "proj-1", "Project 1"))
        result2 = asyncio.run(op.get_or_create_project_thread(self.client, "111", "proj-2", "Project 2"))
        self.assertNotEqual(result1["thread_id"], result2["thread_id"])
        self.assertEqual(len(self.client.created_threads), 2)


class QuietUpdateTests(NoNetworkTestCase):
    def setUp(self):
        self.client = FakeDiscordClient()
        op.clear_project_cache()

    def test_quiet_update_posts_in_thread(self):
        import asyncio
        # First create a thread
        asyncio.run(op.get_or_create_project_thread(self.client, "111", "proj-1", "My Project"))
        # Then post a quiet update
        result = asyncio.run(op.post_quiet_update(self.client, "thread-channel-thread-1", "Update text"))
        self.assertEqual(result["message_id"], "msg-1")
        self.assertEqual(len(self.client.sent_messages), 1)

    def test_quiet_update_without_thread_is_refused(self):
        import asyncio
        # Try to post a quiet update without first creating a project thread
        with self.assertRaises(op.NoReleaseError):
            asyncio.run(op.post_released_outreach(self.client, "111", "9", {
                "type": "quiet_update",
                "content": "Update text",
                "project_id": "proj-1"
            }))

    def test_forbidden_mentions_are_refused(self):
        import asyncio
        with self.assertRaises(op.PostingError):
            asyncio.run(op.post_quiet_update(self.client, "111", "Hello @everyone"))


class PostedRouteTests(NoNetworkTestCase):
    def setUp(self):
        from flask import Flask
        import routes.outreach as route
        self.app = Flask(__name__)
        self.app.register_blueprint(route.outreach_bp)
        self.client = FakeDiscordClient()
        self.client.can_ping_today = lambda role_id: True  # Always allow pings in these tests
        route.set_client(self.client, "111", "9")
        op.clear_project_cache()
        self.flask_client = self.app.test_client()

    def test_post_daily_summary(self):
        resp = self.flask_client.post("/api/outreach/post", json={
            "release": {"type": "daily_summary", "content": "Today's updates"}
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("message_id", data)
        self.assertEqual(len(self.client.sent_messages), 1)

    def test_post_project_thread(self):
        resp = self.flask_client.post("/api/outreach/post", json={
            "release": {
                "type": "project_thread",
                "content": "Project intro",
                "project_id": "proj-1",
                "project_name": "My Project"
            }
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("thread_id", data)
        self.assertIn("message_id", data)
        self.assertEqual(len(self.client.created_threads), 1)

    def test_post_quiet_update(self):
        # First create a thread
        self.flask_client.post("/api/outreach/post", json={
            "release": {
                "type": "project_thread",
                "content": "Project intro",
                "project_id": "proj-1",
                "project_name": "My Project"
            }
        })
        # Then post a quiet update
        resp = self.flask_client.post("/api/outreach/post", json={
            "release": {
                "type": "quiet_update",
                "content": "Update text",
                "project_id": "proj-1"
            }
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("message_id", data)

    def test_missing_release_is_400(self):
        resp = self.flask_client.post("/api/outreach/post", json={"foo": "bar"})
        self.assertEqual(resp.status_code, 400)

    def test_unknown_release_type_is_400(self):
        resp = self.flask_client.post("/api/outreach/post", json={
            "release": {"type": "unknown", "content": "text"}
        })
        self.assertEqual(resp.status_code, 400)

    def test_missing_client_is_503(self):
        import routes.outreach as route
        route.set_client(None, None, None)
        resp = self.flask_client.post("/api/outreach/post", json={
            "release": {"type": "daily_summary", "content": "text"}
        })
        self.assertEqual(resp.status_code, 503)


if __name__ == "__main__":
    unittest.main()
