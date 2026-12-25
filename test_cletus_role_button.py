"""Tests for the opt-in role button (FF-4). Run with: python -m pytest test_cletus_role_button.py

The Discord gateway is always stubbed in tests (a fake client with discord.py's Client interface),
no network.
"""
import socket
import unittest
from datetime import datetime, timezone
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_role_button as rb


def run_now(coro):
    """Drive a coroutine to completion without an event loop.

    asyncio.run() opens a socket pair internally, which the no-network guard
    below rejects. The fake client never suspends, so one send(None) finishes it.
    """
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise RuntimeError("coroutine suspended; the fake client must not await real I/O")


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class FakeDiscordClient:
    """In-process stand-in for the discord.py Client surface these tests use. No network."""

    def __init__(self):
        self.sent_messages = []
        self.role_changes = []  # list of (member_id, role_id, "add"|"remove")
        self.updated_messages = []  # list of (message_id, components)

    async def send_message(self, channel_id, content, components=None):
        self.sent_messages.append({"channel_id": channel_id, "content": content, "components": components})
        msg = type("Message", (), {"id": f"msg-{len(self.sent_messages)}"})()
        return msg

    async def add_role(self, member_id, role_id):
        self.role_changes.append((member_id, role_id, "add"))

    async def remove_role(self, member_id, role_id):
        self.role_changes.append((member_id, role_id, "remove"))

    async def update_message_components(self, message_id, components):
        self.updated_messages.append((message_id, components))


class EngagementTrackerTests(NoNetworkTestCase):
    def test_record_appends_to_events_and_queue(self):
        queue = []
        tracker = rb.EngagementTracker(outreach_queue=queue)
        event = tracker.record("1", "9", "role_sign_up")
        self.assertEqual(len(tracker.events), 1)
        self.assertEqual(len(queue), 1)
        self.assertEqual(event["member_id"], "1")
        self.assertEqual(event["role_id"], "9")
        self.assertEqual(event["event_type"], "role_sign_up")
        self.assertIn("timestamp", event)

    def test_record_leave_event(self):
        tracker = rb.EngagementTracker()
        event = tracker.record("2", "9", "role_leave")
        self.assertEqual(event["event_type"], "role_leave")
        self.assertEqual(tracker.events[-1]["event_type"], "role_leave")

    def test_invalid_event_type_is_refused(self):
        tracker = rb.EngagementTracker()
        with self.assertRaises(ValueError):
            tracker.record("1", "9", "bogus")

    def test_valid_event_types_are_exactly_sign_up_and_leave(self):
        self.assertEqual(rb.EngagementTracker.VALID_EVENT_TYPES, ("role_sign_up", "role_leave"))

    def test_default_queue_is_empty_list(self):
        tracker = rb.EngagementTracker()
        tracker.record("1", "9", "role_sign_up")
        self.assertEqual(len(tracker.events), 1)

    def test_member_id_is_stringified(self):
        tracker = rb.EngagementTracker()
        event = tracker.record(123, 456, "role_sign_up")
        self.assertEqual(event["member_id"], "123")
        self.assertEqual(event["role_id"], "456")

    def test_timestamp_is_utc_iso_format(self):
        tracker = rb.EngagementTracker()
        event = tracker.record("1", "9", "role_sign_up")
        parsed = datetime.fromisoformat(event["timestamp"])
        self.assertIsNotNone(parsed.tzinfo)
        self.assertEqual(parsed.utcoffset().total_seconds(), 0)
        self.assertAlmostEqual(
            (datetime.now(timezone.utc) - parsed).total_seconds(), 0, delta=60
        )


class RoleButtonTests(NoNetworkTestCase):
    def setUp(self):
        self.client = FakeDiscordClient()
        self.tracker = rb.EngagementTracker()
        self.button = rb.RoleButton(self.client, "111", "9", engagement_tracker=self.tracker)

    def test_message_id_starts_none(self):
        self.assertIsNone(self.button.message_id)

    def test_post_message_sends_to_channel(self):
        msg_id = run_now(self.button.post_message())
        self.assertEqual(msg_id, "msg-1")
        self.assertEqual(len(self.client.sent_messages), 1)
        sent = self.client.sent_messages[0]
        self.assertEqual(sent["channel_id"], "111")
        self.assertIn("Opt-in ping role", sent["content"])
        self.assertIn("subscribe", sent["content"].lower())

    def test_channel_id_is_stringified(self):
        button = rb.RoleButton(self.client, 111, "9")
        run_now(button.post_message())
        self.assertEqual(button.channel_id, "111")
        self.assertEqual(self.client.sent_messages[-1]["channel_id"], "111")

    def test_role_id_is_stringified(self):
        button = rb.RoleButton(self.client, "111", 9, engagement_tracker=self.tracker)
        run_now(button.handle_click("1", has_role=False))
        self.assertEqual(button.role_id, "9")
        self.assertEqual(self.client.role_changes, [("1", "9", "add")])
        self.assertEqual(self.tracker.events[0]["role_id"], "9")

    def test_posted_message_has_button_with_custom_id(self):
        run_now(self.button.post_message())
        components = self.client.sent_messages[0]["components"]
        self.assertEqual(len(components), 1)
        button = components[0]["components"][0]
        self.assertEqual(button["custom_id"], rb.RoleButton.BUTTON_CUSTOM_ID)
        self.assertEqual(button["label"], rb.RoleButton.BUTTON_LABEL_ADD)

    def test_post_message_uses_add_state_button_and_content(self):
        run_now(self.button.post_message())
        sent = self.client.sent_messages[0]
        self.assertEqual(sent["components"], [self.button._make_button(False)])
        self.assertEqual(sent["content"], self.button._make_content(False))

    def test_make_button_add_state_shape(self):
        spec = self.button._make_button(False)
        self.assertEqual(spec["type"], 1)
        inner = spec["components"][0]
        self.assertEqual(inner["type"], 2)
        self.assertEqual(inner["custom_id"], rb.RoleButton.BUTTON_CUSTOM_ID)
        self.assertEqual(inner["label"], "Add Ping Role")
        self.assertEqual(inner["style"], rb.RoleButton.BUTTON_STYLE_PRIMARY)
        self.assertEqual(inner["style"], 1)

    def test_make_button_remove_state_shape(self):
        spec = self.button._make_button(True)
        self.assertEqual(spec["type"], 1)
        inner = spec["components"][0]
        self.assertEqual(inner["type"], 2)
        self.assertEqual(inner["custom_id"], rb.RoleButton.BUTTON_CUSTOM_ID)
        self.assertEqual(inner["label"], "Remove Ping Role")
        self.assertEqual(inner["style"], rb.RoleButton.BUTTON_STYLE_SECONDARY)
        self.assertEqual(inner["style"], 2)

    def test_make_content_subscribed_and_not_subscribed_text(self):
        subscribed = self.button._make_content(True)
        self.assertIn("You are currently subscribed", subscribed)
        self.assertNotIn("not currently", subscribed)
        unsubscribed = self.button._make_content(False)
        self.assertIn("You are not currently subscribed", unsubscribed)

    def test_handle_click_adds_role_when_missing(self):
        result = run_now(self.button.handle_click("1", has_role=False))
        self.assertEqual(result["event_type"], "role_sign_up")
        self.assertEqual(self.client.role_changes, [("1", "9", "add")])
        self.assertEqual(len(self.tracker.events), 1)
        self.assertEqual(self.tracker.events[0]["event_type"], "role_sign_up")

    def test_handle_click_removes_role_when_present(self):
        result = run_now(self.button.handle_click("1", has_role=True))
        self.assertEqual(result["event_type"], "role_leave")
        self.assertEqual(self.client.role_changes, [("1", "9", "remove")])
        self.assertEqual(self.tracker.events[0]["event_type"], "role_leave")

    def test_click_result_reports_toggled(self):
        result = run_now(self.button.handle_click("1", has_role=False))
        self.assertTrue(result["toggled"])
        self.assertFalse(result["had_role"])

    def test_handle_click_updates_member_state(self):
        result = run_now(self.button.handle_click("1", has_role=False))
        self.assertFalse(result["had_role"])
        self.assertTrue(self.button.get_member_state("1"))
        result = run_now(self.button.handle_click("1", has_role=True))
        self.assertTrue(result["had_role"])
        self.assertFalse(self.button.get_member_state("1"))

    def test_member_id_is_stringified_on_click(self):
        run_now(self.button.handle_click(42, has_role=False))
        self.assertEqual(self.client.role_changes, [("42", "9", "add")])
        self.assertEqual(self.tracker.events[0]["member_id"], "42")
        self.assertTrue(self.button.get_member_state("42"))

    def test_handle_click_no_other_roles_modified(self):
        """The button only touches the opt-in role."""
        run_now(self.button.handle_click("1", has_role=False))
        run_now(self.button.handle_click("1", has_role=True))
        for _, role_id, _ in self.client.role_changes:
            self.assertEqual(role_id, "9")

    def test_button_label_reflects_state(self):
        self.assertEqual(self.button.button_label_for(False), rb.RoleButton.BUTTON_LABEL_ADD)
        self.assertEqual(self.button.button_label_for(True), rb.RoleButton.BUTTON_LABEL_REMOVE)

    def test_message_id_is_stored(self):
        msg_id = run_now(self.button.post_message())
        self.assertEqual(self.button.message_id, msg_id)
        self.assertEqual(self.button.message_id, "msg-1")

    def test_engagement_event_on_sign_up(self):
        run_now(self.button.handle_click("1", has_role=False))
        event = self.tracker.events[0]
        self.assertEqual(event["event_type"], "role_sign_up")
        self.assertEqual(event["member_id"], "1")
        self.assertEqual(event["role_id"], "9")
        self.assertIn("timestamp", event)

    def test_engagement_event_on_leave(self):
        run_now(self.button.handle_click("1", has_role=True))
        event = self.tracker.events[0]
        self.assertEqual(event["event_type"], "role_leave")
        self.assertEqual(event["member_id"], "1")
        self.assertEqual(event["role_id"], "9")


class RoleButtonIntegrationTests(NoNetworkTestCase):
    """Test the full flow: post, click, verify state and events."""

    def setUp(self):
        self.client = FakeDiscordClient()
        self.outreach_queue = []
        self.tracker = rb.EngagementTracker(outreach_queue=self.outreach_queue)
        self.button = rb.RoleButton(self.client, "111", "9", engagement_tracker=self.tracker)

    def test_full_flow_subscribe_then_unsubscribe(self):
        # Post the button
        msg_id = run_now(self.button.post_message())
        self.assertEqual(msg_id, "msg-1")
        self.assertEqual(self.client.sent_messages[0]["channel_id"], "111")

        # Member subscribes
        result = run_now(self.button.handle_click("user-1", has_role=False))
        self.assertEqual(result["event_type"], "role_sign_up")
        self.assertEqual(self.client.role_changes, [("user-1", "9", "add")])
        self.assertEqual(self.tracker.events[0]["event_type"], "role_sign_up")
        self.assertEqual(len(self.outreach_queue), 1)

        # Member unsubscribes
        result = run_now(self.button.handle_click("user-1", has_role=True))
        self.assertEqual(result["event_type"], "role_leave")
        self.assertEqual(self.client.role_changes[-1], ("user-1", "9", "remove"))
        self.assertEqual(self.tracker.events[1]["event_type"], "role_leave")
        self.assertEqual(len(self.outreach_queue), 2)

    def test_multiple_members_independent_state(self):
        # Post once
        run_now(self.button.post_message())

        # Two members interact
        run_now(self.button.handle_click("user-1", has_role=False))
        run_now(self.button.handle_click("user-2", has_role=False))

        self.assertTrue(self.button.get_member_state("user-1"))
        self.assertTrue(self.button.get_member_state("user-2"))
        self.assertEqual(len(self.tracker.events), 2)
        self.assertEqual(self.tracker.events[0]["member_id"], "user-1")
        self.assertEqual(self.tracker.events[1]["member_id"], "user-2")


if __name__ == "__main__":
    unittest.main()
