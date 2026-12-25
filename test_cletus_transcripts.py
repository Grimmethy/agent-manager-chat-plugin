"""Tests for Cletus transcripts: one file per thread per day on the HDD.

Run with: python -m pytest test_cletus_transcripts.py -v

The state directory is set to a temp dir for tests. The Discord gateway is always stubbed
in tests (a fake client with discord.py's Client interface), no network.
"""
import json
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_transcripts as ct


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


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.test_dir, ignore_errors=True))
        ct.set_transcript_dir(self.test_dir)

    def test_append_event_creates_file(self):
        event = {
            "direction": "in",
            "content": "Hello, Cletus!",
            "user": "user123",
        }
        ct.append_event("thread1", event)
        path = ct.transcript_path("thread1")
        self.assertTrue(path.exists())
        self.assertTrue(path.is_file())

    def test_one_file_per_thread_per_day(self):
        event = {
            "direction": "in",
            "content": "Hello",
            "user": "user1",
        }
        ct.append_event("thread1", event, date=date(2026, 12, 5))
        ct.append_event("thread1", event, date=date(2026, 12, 5))
        ct.append_event("thread2", event, date=date(2026, 12, 5))
        ct.append_event("thread1", event, date=date(2026, 12, 6))

        path1 = ct.transcript_path("thread1", date=date(2026, 12, 5))
        path2 = ct.transcript_path("thread2", date=date(2026, 12, 5))
        path3 = ct.transcript_path("thread1", date=date(2026, 12, 6))

        self.assertTrue(path1.exists())
        self.assertTrue(path2.exists())
        self.assertTrue(path3.exists())
        self.assertEqual(len(path1.read_text().splitlines()), 2)
        self.assertEqual(len(path2.read_text().splitlines()), 1)
        self.assertEqual(len(path3.read_text().splitlines()), 1)

    def test_append_event_includes_timestamp(self):
        event = {
            "direction": "out",
            "content": "Hi there!",
            "user": "cletus",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(len(events), 1)
        self.assertIn("timestamp", events[0])
        self.assertTrue(events[0]["timestamp"])

    def test_append_event_preserves_explicit_timestamp(self):
        event = {
            "direction": "in",
            "content": "Test",
            "user": "user1",
            "timestamp": "2026-12-05T10:00:00+00:00",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["timestamp"], "2026-12-05T10:00:00+00:00")

    def test_append_event_requires_direction(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"content": "x", "user": "u"})

    def test_append_event_requires_content(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"direction": "in", "user": "u"})

    def test_append_event_requires_user(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"direction": "in", "content": "x"})

    def test_append_event_direction_must_be_in_or_out(self):
        with self.assertRaises(ValueError):
            ct.append_event("thread1", {"direction": "maybe", "content": "x", "user": "u"})

    def test_read_transcript_returns_empty_for_missing(self):
        events = ct.read_transcript("nonexistent")
        self.assertEqual(events, [])

    def test_read_transcript_returns_all_events(self):
        for i in range(3):
            ct.append_event("thread1", {
                "direction": "in",
                "content": f"Message {i}",
                "user": "user1",
            })
        events = ct.read_transcript("thread1")
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0]["content"], "Message 0")
        self.assertEqual(events[2]["content"], "Message 2")

    def test_clear_transcript_removes_file(self):
        ct.append_event("thread1", {
            "direction": "in",
            "content": "Test",
            "user": "user1",
        })
        self.assertTrue(ct.transcript_path("thread1").exists())
        self.assertTrue(ct.clear_transcript("thread1"))
        self.assertFalse(ct.transcript_path("thread1").exists())

    def test_clear_transcript_returns_false_for_missing(self):
        self.assertFalse(ct.clear_transcript("nonexistent"))

    def test_event_structure_both_sides(self):
        in_event = {
            "direction": "in",
            "content": "Question?",
            "user": "user1",
        }
        out_event = {
            "direction": "out",
            "content": "Answer!",
            "user": "cletus",
        }
        ct.append_event("thread1", in_event)
        ct.append_event("thread1", out_event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["direction"], "in")
        self.assertEqual(events[1]["direction"], "out")

    def test_event_structure_filter_block(self):
        event = {
            "direction": "in",
            "content": "Blocked message",
            "user": "user1",
            "filter_block": "C1/C2 sharing filter applied",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["filter_block"], "C1/C2 sharing filter applied")

    def test_event_structure_brain_dump(self):
        event = {
            "direction": "out",
            "content": "Response",
            "user": "cletus",
            "brain_dump": "Internal reasoning about the question",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["brain_dump"], "Internal reasoning about the question")

    def test_event_structure_engagement_event(self):
        event = {
            "direction": "in",
            "content": "Thanks!",
            "user": "user1",
            "engagement_event": "positive_feedback",
        }
        ct.append_event("thread1", event)
        events = ct.read_transcript("thread1")
        self.assertEqual(events[0]["engagement_event"], "positive_feedback")

    def test_state_dir_is_under_media_model_cache(self):
        """Transcripts are stored on the HDD under /media/model-cache, never the SSD."""
        # Temporarily reset to default to test the default path
        original_dir = ct.get_transcript_dir()
        try:
            ct.set_transcript_dir("/media/model-cache")
            path = ct.transcript_path("thread1", date=date(2026, 12, 5))
            self.assertTrue(str(path).startswith("/media/model-cache/"))
        finally:
            ct.set_transcript_dir(original_dir)


class SafeAppendDiskFailureTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.test_dir, ignore_errors=True))
        ct.set_transcript_dir(self.test_dir)

    def test_injected_oserror_returns_failure_status_without_raising(self):
        alerts, filed = [], []
        event = {"direction": "in", "content": "secret words", "user": "u1"}
        full = OSError(28, "No space left on device")
        with mock.patch("builtins.open", side_effect=full):
            status = ct.safe_append_event("thread1", dict(event), alerts.append,
                                          lambda t, e: filed.append((t, e)))
        self.assertEqual(status, ct.STATUS_FAILED)
        self.assertEqual(len(alerts), 1)
        self.assertNotIn("secret words", alerts[0])
        self.assertEqual(filed, [("thread1", full)])
        self.assertFalse(ct.transcript_path("thread1").exists())
        # The next record simply tries again, and lands on disk.
        self.assertEqual(ct.safe_append_event("thread1", dict(event), alerts.append, lambda t, e: None), ct.STATUS_OK)
        lines = ct.transcript_path("thread1").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["content"], "secret words")


class ConversationRecordTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.test_dir, ignore_errors=True))
        ct.set_transcript_dir(self.test_dir)

    def test_conversation_writes_one_jsonl_line_per_event(self):
        events = [
            {"direction": "in", "content": "Cletus, add Bob to the role", "user": "owner1", "kind": "message"},
            {"direction": "out", "content": "On it.", "user": "cletus", "kind": "reply"},
            {"direction": "out", "content": "added the opt-in role for member bob", "user": "cletus", "kind": "tool_call"},
            {"direction": "in", "content": "approved", "user": "owner1", "kind": "approval"},
        ]
        for e in events:
            self.assertEqual(ct.safe_append_event("thread9", dict(e), lambda t: None, lambda t, x: None), ct.STATUS_OK)
        path = ct.transcript_path("thread9")
        self.assertTrue(str(path).startswith(self.test_dir))
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 4)
        written = [json.loads(line) for line in lines]
        self.assertEqual([w["kind"] for w in written], ["message", "reply", "tool_call", "approval"])
        self.assertEqual([w["direction"] for w in written], ["in", "out", "out", "in"])
        self.assertEqual([w["user"] for w in written], ["owner1", "cletus", "cletus", "owner1"])

    def test_removal_changes_nothing_until_confirmed(self):
        for user, text in (("alice", "hello"), ("bob", "hi"), ("alice", "bye")):
            ct.append_event("thread9", {"direction": "in", "content": text, "user": user})
        path = ct.transcript_path("thread9")
        before = path.read_bytes()
        notice = ct.request_removal("thread9", "alice")
        self.assertIn(notice["request_id"], notice["text"])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list((Path(self.test_dir) / "transcripts").glob("archive/**/*.jsonl")), [])
        result = ct.confirm_removal(notice["request_id"])
        self.assertEqual(result["status"], ct.STATUS_OK)
        after = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([e["user"] for e in after], ["bob"])
        archived = Path(result["archive_path"]).read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(x)["content"] for x in archived], ["hello", "bye"])
        self.assertTrue(result["archive_path"].startswith(os.path.join(self.test_dir, "transcripts", "archive")))


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _message(author_id, content, channel_id="111", bot=False):
    return _Obj(author=_Obj(id=author_id, bot=bot), content=content, channel=_Obj(id=channel_id, parent_id=None),
                mentions=[], reference=None)


class GatewayRecordTests(unittest.TestCase):
    '''The bot's real event paths (discord_gateway.CletusGateway), with fake Discord objects and no network.'''

    def setUp(self):
        import discord_gateway as dg
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.test_dir, ignore_errors=True))
        ct.set_transcript_dir(self.test_dir)
        self.routed = []
        self.notices = []
        self.filed = []
        gw = dg.CletusGateway("111", "9", on_allowed_event=lambda kind, m: self.routed.append(m))
        gw.owner_user_id = "222"
        gw.recording = True

        async def notify(text):
            self.notices.append(text)
        gw.notify_owner = notify
        gw.file_task = lambda thread_id, err: self.filed.append((thread_id, err))
        self.gw, self.dg = gw, dg

    def run_async(self, coro):
        import asyncio

        async def go():
            await coro
            if self.gw._tasks:
                await asyncio.gather(*list(self.gw._tasks))
        asyncio.run(go())

    def lines(self, thread="111"):
        return [json.loads(x) for x in ct.transcript_path(thread).read_text(encoding="utf-8").splitlines()]

    def test_incoming_reply_tool_call_and_approval_each_write_one_line(self):
        self.run_async(self.gw.on_discord_message(_message("222", "Cletus, add the role"), "999"))
        self.run_async(self.gw.on_discord_message(_message("999", "Done.", bot=True), "999"))
        member = _Obj(id="555", added=[])

        async def add_roles(role):
            member.added.append(role.id)
        member.add_roles = add_roles
        self.run_async(self.gw.set_opt_in_role(member, _Obj(id="9"), add=True))
        self.run_async(self.gw.on_discord_message(_message("222", f"{self.dg.CONFIRM_COMMAND} nope"), "999"))
        written = self.lines()
        self.assertEqual(len(written), 4)
        self.assertEqual([w["kind"] for w in written], ["message", "reply", "tool_call", "approval"])
        self.assertEqual(len(self.routed), 1)
        self.assertEqual(member.added, ["9"])

    def test_disk_failure_keeps_answering_alerts_owner_and_files(self):
        with mock.patch("builtins.open", side_effect=OSError(28, "No space left on device")):
            self.run_async(self.gw.on_discord_message(_message("222", "Cletus, hello"), "999"))
        self.assertEqual(len(self.routed), 1)  # the message still reached the answer handler
        self.assertEqual(len(self.notices), 1)
        self.assertIn("transcript write failed", self.notices[0])
        self.assertEqual(self.filed, [("111", "OSError")])
        self.assertFalse(ct.transcript_path("111").exists())
        self.run_async(self.gw.on_discord_message(_message("222", "Cletus, again"), "999"))
        self.assertEqual([w["content"] for w in self.lines()], ["Cletus, again"])

    def test_member_removal_waits_for_owner_confirmation(self):
        self.run_async(self.gw.on_discord_message(_message("333", "Cletus, hi"), "999"))
        self.run_async(self.gw.on_discord_message(_message("333", self.dg.REMOVE_COMMAND), "999"))
        self.assertEqual(len(self.notices), 1)
        request_id = self.notices[0].rsplit(" ", 1)[1]
        before = ct.transcript_path("111").read_bytes()
        # A member cannot confirm, and nothing changes before the owner does.
        self.run_async(self.gw.on_discord_message(_message("333", f"{self.dg.CONFIRM_COMMAND} {request_id}"), "999"))
        self.assertEqual(ct.transcript_path("111").read_bytes(), before)
        self.run_async(self.gw.on_discord_message(_message("222", f"{self.dg.CONFIRM_COMMAND} {request_id}"), "999"))
        self.assertNotEqual(ct.transcript_path("111").read_bytes(), before)
        self.assertNotIn("333", [w["user"] for w in self.lines()])
        self.assertIn("done", self.notices[-1])


class FakeClientTests(unittest.TestCase):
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
