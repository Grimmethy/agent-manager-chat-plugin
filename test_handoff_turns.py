"""Tests for handoff_turns: the join of directive, queue, send and answer back. Every send goes through a fake stream and a fake
post_return, so no model and no live chat is used."""
import contextlib
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

import chat_handoff
import chat_sessions
import handoff_turns
import question_link

REPLY = "handoff Reviewer: check the diff"


class HandoffTurnsTests(unittest.TestCase):
    def setUp(self):
        self._stack = contextlib.ExitStack()
        self.addCleanup(self._stack.close)
        self.storage = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.storage, True)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self._stack.enter_context(mock.patch.dict(os.environ, {chat_handoff.SWITCH: "1", chat_handoff.DIR_VAR: self.folder}))
        self.sessions = {
            "c1": {"id": "c1", "duty": "", "status": "active", "transcript": []},
            "c2": {"id": "c2", "duty": "Reviewer", "status": "active", "transcript": []},
        }
        self.calls = []
        self.posts = []
        self.busy = set()
        self.block = False
        self.real_threads = False
        self.entered = threading.Event()
        self.release = threading.Event()
        self.posted = threading.Event()
        self._stack.enter_context(mock.patch.object(chat_sessions, "_read_sessions", lambda storage: dict(self.sessions)))
        self._stack.enter_context(mock.patch.object(chat_sessions, "stream_message", self._fake_stream))
        self._stack.enter_context(mock.patch.object(chat_sessions, "is_busy", lambda sid: sid in self.busy))
        self._stack.enter_context(mock.patch.object(question_link, "post_return", self._post))
        self._stack.enter_context(mock.patch.object(question_link, "start_thread", self._start))

    def _start(self, target, *args):
        if self.real_threads:
            threading.Thread(target=target, args=args, daemon=True).start()
        else:
            target(*args)

    def _fake_stream(self, storage_dir, session_id, message, user_extra=None, **kwargs):
        self.calls.append((session_id, message, user_extra))
        if self.block:
            self.entered.set()
            self.release.wait(5)
        reply = f"answer from {session_id}"
        yield {"type": "chunk", "text": reply}
        transcript = [{"role": "user", "text": message}, {"role": "assistant", "text": reply}]
        yield {"type": "final", "session": {"id": session_id, "transcript": transcript}}

    def _post(self, storage_dir, asking, sender, text, handoff_id):
        self.posts.append((asking, sender, text, handoff_id))
        self.posted.set()

    def _asking_session(self, reply=REPLY, handoff=False):
        user = {"role": "user", "text": "ask"}
        if handoff:
            user["handoff"] = {"from": "c9", "id": "x"}
        transcript = [user, {"role": "assistant", "text": reply}]
        return {"id": "c1", "status": "active", "transcript": transcript}, reply

    def _reply(self, reply=REPLY, handoff=False):
        session, text = self._asking_session(reply, handoff)
        handoff_turns._on_reply(self.storage, session, text)

    def _stored(self):
        return os.path.exists(os.path.join(self.folder, chat_handoff.FILE_NAME))

    def test_a_directive_reaches_the_target_once_and_the_answer_comes_back(self):
        self._reply()
        self.assertEqual(len(self.calls), 1)
        chat_id, message, extra = self.calls[0]
        self.assertEqual(chat_id, "c2")
        self.assertIn("check the diff", message)
        self.assertEqual(extra, {"handoff": {"from": "c1", "id": "c1-2-0"}})
        self.assertEqual(self.posts, [("c1", "Reviewer", "answer from c2", "c1-2-0")])

    def test_the_asking_reply_ends_before_the_target_reply_does(self):
        self.real_threads = True
        self.block = True
        self._reply()  # returns while the target's stream is still blocked
        self.assertTrue(self.entered.wait(5), "target stream never started")
        self.assertFalse(self.posted.is_set(), "the target reply arrived before the listener had returned")
        self.release.set()
        self.assertTrue(self.posted.wait(5))
        self.assertEqual(self.posts[0][2], "answer from c2")

    def test_a_busy_target_gets_the_piece_after_its_own_turn_once(self):
        self.busy.add("c2")
        self._reply()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.posts, [])
        self.busy.clear()
        handoff_turns._on_turn_ended(self.storage, "c2")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.posts), 1)
        handoff_turns._on_turn_ended(self.storage, "c2")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.posts), 1)

    def test_an_unknown_name_and_two_chats_with_one_name_send_nothing_and_say_so(self):
        self.sessions["c3"] = {"id": "c3", "duty": "reviewer", "status": "active", "transcript": []}
        self._reply("handoff Reviewer: x")
        self._reply("handoff Nobody: y")
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.posts), 2)
        for post in self.posts:
            self.assertIn("could not be reached", post[2])
        self.assertFalse(self._stored())

    def test_a_turn_started_by_a_handoff_sends_no_handoff(self):
        self._reply(handoff=True)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.posts, [])
        self.assertFalse(self._stored())

    def test_with_the_switch_off_nothing_is_stored_or_sent(self):
        with mock.patch.dict(os.environ, {chat_handoff.SWITCH: "0"}):
            self._reply()
            handoff_turns._on_turn_ended(self.storage, "c2")
            handoff_turns.resume(self.storage)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.posts, [])
        self.assertFalse(self._stored())

    def test_after_a_restart_queued_pieces_are_sent_and_a_piece_being_sent_is_not(self):
        path = os.path.join(self.folder, chat_handoff.FILE_NAME)
        rows = [
            {"id": "a", "from_chat": "c1", "to_chat": "c2", "text": "do a", "state": "queued"},
            {"id": "b", "from_chat": "c1", "to_chat": "c2", "text": "do b", "state": "sending"},
        ]
        with open(path, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        handoff_turns.resume(self.storage)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("do a", self.calls[0][1])
        self.assertNotIn("do b", " ".join(c[1] for c in self.calls))
        with chat_handoff._locked() as folder:
            latest = chat_handoff._latest(chat_handoff._rows(folder))
        self.assertEqual(latest["b"]["state"], chat_handoff.FAILED)
        self.assertEqual(latest["a"]["state"], chat_handoff.SENT)


if __name__ == "__main__":
    unittest.main()
