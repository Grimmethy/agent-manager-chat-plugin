"""Tests that relay_service transcript appends go through safe_append_event.

Run with: python3 -m unittest test_relay_service_safe_append.py -v
"""
import asyncio
import shutil
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import approval_flow
import browser_client
import cletus_transcripts
import relay_service
import stop_mechanism

THREAD_ID = "cletus-araya-test-safe-1"


class FakeBrowser(browser_client.BrowserClient):
    """Stub browser: records typed messages, returns a fixed reply."""

    def __init__(self):
        super().__init__()
        self.type_calls = []

    async def type_into_chat(self, text):
        self.type_calls.append(text)
        return {"success": True, "text": text}

    async def take_screenshot(self):
        return None

    async def wait_for_reply(self, timeout_ms=30000):
        return {"reply": "Araya reply", "completed": True}


class SafeAppendRelayTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.test_dir, True)
        cletus_transcripts.set_transcript_dir(self.test_dir)
        self.browser = FakeBrowser()
        self.stop_signal = stop_mechanism.StopMechanism()
        self.approval = approval_flow.ApprovalFlow()

    def _relay(self):
        return relay_service.RelayService(
            browser=self.browser,
            profile={"id": "test"},
            conversation_id="test-safe-1",
            stop_signal=self.stop_signal,
            approval_flow=self.approval,
        )

    def _recording_append(self, fail_on=()):
        """Fake append_event: records every event; raises OSError on the call indexes in fail_on."""
        calls = []

        def fake(thread_id, event, date=None):
            calls.append(event)
            if len(calls) - 1 in fail_on:
                raise OSError("disk gone")

        return calls, fake

    def _auto_approve(self):
        async def approve(brief, owner_approved=True):
            return brief
        self.approval.approve_brief = approve

    def test_failed_cletus_write_still_relays_and_araya_write_is_attempted(self):
        calls, fake = self._recording_append(fail_on={0})
        relay = self._relay()
        with mock.patch.object(cletus_transcripts, "append_event", side_effect=fake), \
                self.assertLogs("relay_service", level="ERROR") as logs:
            result = asyncio.run(relay.relay_message("hello"))
        self.assertEqual(self.browser.type_calls, ["hello"])
        self.assertEqual([c["user"] for c in calls], ["cletus", "araya"])
        self.assertEqual(result["araya_reply"], "Araya reply")
        file_failures = [r for r in logs.records
                         if r.levelname == "ERROR" and THREAD_ID in r.getMessage()]
        self.assertEqual(len(file_failures), 1)

    def test_stop_still_writes_stopped_event_when_every_write_fails(self):
        calls, fake = self._recording_append(fail_on={0, 1, 2})
        self.stop_signal.stop("owner said stop")
        relay = self._relay()
        with mock.patch.object(cletus_transcripts, "append_event", side_effect=fake), \
                self.assertLogs("relay_service", level="ERROR"):
            asyncio.run(relay.relay_message("hi"))
        self.assertEqual(len(calls), 3)
        stopped = [c for c in calls if c["content"].startswith("Conversation stopped")]
        self.assertEqual(len(stopped), 1)

    def test_failed_start_write_does_not_stop_start_conversation(self):
        self._auto_approve()
        calls, fake = self._recording_append(fail_on={0})
        relay = self._relay()
        brief = {"topic": "t", "scope": "s"}
        with mock.patch.object(cletus_transcripts, "append_event", side_effect=fake), \
                self.assertLogs("relay_service", level="ERROR"):
            result = asyncio.run(relay.start_conversation(brief))
        self.assertEqual(result, brief)
        self.assertEqual(len(calls), 1)

    def test_value_error_still_propagates(self):
        relay = self._relay()
        with mock.patch.object(cletus_transcripts, "append_event",
                               side_effect=ValueError("bad event")):
            with self.assertRaises(ValueError):
                asyncio.run(relay.relay_message("hi"))

    def test_relay_message_writes_exact_outbound_and_inbound_events(self):
        relay = self._relay()
        asyncio.run(relay.relay_message("hello there"))
        events = cletus_transcripts.read_transcript(relay.transcript_thread_id)
        self.assertEqual(len(events), 2)
        out_event, in_event = events
        self.assertEqual((out_event["direction"], out_event["user"], out_event["content"]),
                         ("out", "cletus", "hello there"))
        self.assertEqual((in_event["direction"], in_event["user"], in_event["content"]),
                         ("in", "araya", "Araya reply"))
        self.assertIs(in_event.get("untrusted"), True)
        for event in events:
            self.assertIn("timestamp", event)
            datetime.fromisoformat(event["timestamp"])

    def test_happy_path_writes_four_events_with_same_fields(self):
        self._auto_approve()
        relay = self._relay()
        asyncio.run(relay.start_conversation({"topic": "t", "scope": "s"}))
        self.stop_signal.stop("done")
        asyncio.run(relay.relay_message("hello"))
        events = cletus_transcripts.read_transcript(THREAD_ID)
        self.assertEqual(len(events), 4)
        self.assertEqual([(e["direction"], e["user"]) for e in events],
                         [("out", "owner"), ("out", "cletus"), ("in", "araya"), ("out", "owner")])
        self.assertEqual(events[1]["content"], "hello")
        self.assertEqual(events[2]["content"], "Araya reply")
        self.assertTrue(events[3]["content"].startswith("Conversation stopped"))


if __name__ == "__main__":
    unittest.main()
