"""Tests for item_chats.py (FF-1): one Developer chat per Feature Forge entry.

No test reaches a model or a service: the chat is created with the local provider and
no turn is ever started (a running turn is simulated by marking the chat busy).
"""
import json
import tempfile
import time
import unittest
from pathlib import Path

import chat_sessions
import item_chats


class ItemChatsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = Path(self._tmp.name)
        self.busy = []

    def tearDown(self):
        for sid in self.busy:
            chat_sessions._busy_sessions.discard(sid)
        self._tmp.cleanup()

    def _sessions_on_disk(self):
        d = chat_sessions.sessions_dir(self.storage)
        out = []
        for p in sorted(d.glob("*.json")):
            out.append(json.loads(p.read_text(encoding="utf-8")))
        return out

    def _find(self, slug, title="Title", text="Request"):
        return item_chats.find_or_create(slug, title, text, storage_dir=self.storage)

    def _archive(self, slug):
        return item_chats.archive(slug, storage_dir=self.storage)

    def _mark_busy(self, sid):
        chat_sessions._busy_sessions.add(sid)
        self.busy.append(sid)

    def _unmark_busy(self, sid):
        chat_sessions._busy_sessions.discard(sid)
        self.busy.remove(sid)

    def test_two_calls_one_chat(self):
        first = self._find("ff-1")
        second = self._find("ff-1")
        self.assertEqual(first["id"], second["id"])
        linked = [s for s in self._sessions_on_disk() if s.get(item_chats.SLUG_FIELD) == "ff-1"]
        self.assertEqual(len(linked), 1)

    def test_same_title_different_slug_two_chats(self):
        a = self._find("entry-a", title="Same title")
        b = self._find("entry-b", title="Same title")
        self.assertNotEqual(a["id"], b["id"])

    def test_created_chat_is_developer_local_edits_off_with_context(self):
        s = self._find("ff-ctx", title="Build the thing", text="Do X then Y")
        self.assertEqual(s["profession"], item_chats.PROFESSION)
        self.assertEqual(s["provider"], chat_sessions.PROVIDER_LOCAL)
        self.assertFalse(chat_sessions.writes_enabled(s))
        first = s["transcript"][0]
        self.assertIn("Build the thing", first["text"])
        self.assertIn("Do X then Y", first["text"])

    def test_archive_during_turn_is_deferred_not_dropped(self):
        s = self._find("ff-turn")
        self._mark_busy(s["id"])
        result = self._archive("ff-turn")
        self.assertEqual(result["status"], "deferred")
        mid = chat_sessions._read_session(self.storage, s["id"])
        self.assertEqual(mid["status"], "active")
        self.assertTrue(mid[item_chats.PENDING_FIELD])
        self._unmark_busy(s["id"])
        self._find("ff-turn")  # the next call applies the pending archive
        done = chat_sessions._read_session(self.storage, s["id"])
        self.assertEqual(done["status"], "ended")
        self.assertNotIn(item_chats.PENDING_FIELD, done)

    def test_pending_archive_is_per_slug(self):
        a = self._find("slug-a")
        b = self._find("slug-b")
        self._mark_busy(a["id"])
        self._archive("slug-a")
        self._unmark_busy(a["id"])
        b_again = self._find("slug-b")
        self.assertEqual(b_again["id"], b["id"])
        self.assertEqual(b_again["status"], "active")
        self.assertEqual(self._archive("slug-b")["status"], "archived")

    def test_archive_no_link_records_dismissal(self):
        result = self._archive("no-such-entry")
        self.assertEqual(result, {"status": "dismissed", "reason": "no_link"})
        history = chat_sessions.sessions_dir(self.storage) / item_chats.HISTORY_NAME
        lines = history.read_text(encoding="utf-8").splitlines()
        event = json.loads(lines[-1])
        self.assertEqual(event["event"], "archive_dismissed")
        self.assertEqual(event["slug"], "no-such-entry")

    def test_archive_never_deletes(self):
        s = self._find("ff-keep", title="Keep me")
        self.assertEqual(self._archive("ff-keep")["status"], "archived")
        path = chat_sessions._session_path(self.storage, s["id"])
        self.assertTrue(path.exists())
        kept = chat_sessions._read_session(self.storage, s["id"])
        self.assertEqual(kept["status"], "ended")
        self.assertEqual(kept[item_chats.SLUG_FIELD], "ff-keep")
        self.assertIn("Keep me", kept["transcript"][0]["text"])
        self.assertEqual(self._archive("ff-keep")["status"], "already_archived")

    def test_corrupt_session_file_raises_and_writes_nothing(self):
        self._find("ff-good")
        broken = chat_sessions.sessions_dir(self.storage) / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        before = sorted(p.name for p in chat_sessions.sessions_dir(self.storage).glob("*.json"))
        with self.assertRaises(item_chats.ItemChatError):
            self._find("ff-other")
        after = sorted(p.name for p in chat_sessions.sessions_dir(self.storage).glob("*.json"))
        self.assertEqual(before, after)

    def test_each_call_is_fast(self):
        for call in (lambda: self._find("ff-speed"), lambda: self._archive("ff-speed")):
            started = time.monotonic()
            call()
            self.assertLess(time.monotonic() - started, 3.0)


if __name__ == "__main__":
    unittest.main()
