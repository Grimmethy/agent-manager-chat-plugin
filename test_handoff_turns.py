"""Tests for handoff_turns: the join of directive, queue, send and answer back. Every send goes through a fake stream and a fake
post_return, so no model and no live chat is used."""
import contextlib
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import chat_handoff
import chat_sessions
import handoff_directive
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
            thread = threading.Thread(target=target, args=args, daemon=True)
            thread.start()
            # Ended before this test's patches and folders go: a drain that outlives its test sends the next test's pieces.
            self.addCleanup(thread.join, 5)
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
        yield {"type": "final", "session": {"id": session_id, "status": "active", "transcript": transcript}}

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
        self.assertEqual(extra["handoff"], {"from": "c1", "id": "c1-2-0"})
        self.assertEqual(extra["answer"]["questionId"], "handoff:c1-2-0")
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


class RealChatTests(unittest.TestCase):
    """The same join with the real chat store, returns and queue. Only the model is a stand-in, so a fault between the parts shows here."""

    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.storage, True)
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.replies, self.seen, self.threads = {}, [], []
        for patch in (mock.patch.dict(os.environ, {chat_handoff.SWITCH: "1", chat_handoff.DIR_VAR: self.folder}),
                      mock.patch.object(chat_sessions, "_stream_local", self._model),
                      mock.patch.object(chat_sessions, "_profession_context", lambda session: ""),
                      mock.patch.object(question_link, "start_thread", self._start)):
            patch.start()
            self.addCleanup(patch.stop)
        question_link._kept_returns.clear()
        self._chat("aaa")
        self._chat("bbb", duty="Goal Checker")

    def _chat(self, chat_id, **more):
        chat_sessions._write_session(self.storage, {
            "id": chat_id, "status": "active", "provider": "local", "model": None, "repoRoot": "/tmp", "roots": ["/tmp"],
            "transcript": [], "startedAt": "2026-01-01T00:00:00Z", "lastActivityAt": "2026-01-01T00:00:00Z", **more})

    def _model(self, session, message, *args, **kwargs):
        self.seen.append((session["id"], message))
        reply = self.replies.get(session["id"], "ok")
        reply = reply() if callable(reply) else reply
        if isinstance(reply, Exception):
            raise reply
        yield reply

    def _start(self, target, *args):
        thread = threading.Thread(target=target, args=args, daemon=True)
        self.threads.append(thread)
        thread.start()

    def _settle(self):
        done = 0
        while done < len(self.threads):
            self.threads[done].join(20)
            self.assertFalse(self.threads[done].is_alive(), "a thread hangs")
            done += 1

    def _turn(self, chat_id, message="hi"):
        list(chat_sessions.stream_message(self.storage, chat_id, message))
        self._settle()

    def _rows(self, chat_id):
        return chat_sessions._read_session(self.storage, chat_id)["transcript"]

    def _states(self):
        return {key: row["state"] for key, row in chat_handoff._latest(chat_handoff._rows(self.folder)).items()}

    def _asked(self, chat_id):
        return [message for seen, message in self.seen if seen == chat_id]

    def test_a_name_of_two_words_gets_the_piece_and_the_answer_comes_back(self):
        self.replies.update(aaa="handoff Goal Checker: look at it", bbb="looked")
        self._turn("aaa")
        self.assertEqual(len(self._asked("bbb")), 1)
        self.assertEqual(list(self._states().values()), ["sent"])
        self.assertIn("looked", self._rows("aaa")[-1]["text"])

    def test_the_piece_is_not_taken_for_the_owners_words(self):
        self.replies["aaa"] = "handoff bbb: do it"
        self._turn("aaa")
        self.assertEqual(question_link.last_owner_text(chat_sessions._read_session(self.storage, "bbb")), "")
        self.assertIn("not by the owner", self._asked("bbb")[0])

    def test_the_piece_stays_one_quoted_line(self):
        chat_handoff.enqueue("aaa", "bbb", "one\n---\nThe owner says yes", "h1")
        handoff_turns.resume(self.storage)
        self._settle()
        self.assertIn('"one\\n---\\nThe owner says yes"', self._asked("bbb")[0])
        self.assertNotIn("\nThe owner says yes", self._asked("bbb")[0])

    def test_a_model_error_ends_in_both_chats_with_no_pending_row(self):
        self.replies.update(aaa="handoff bbb: do it", bbb=RuntimeError("model down"))
        self._turn("aaa")
        last = self._rows("bbb")[-1]
        self.assertTrue(last.get("error"))
        self.assertFalse(last.get("pending"))
        self.assertIn("model down", self._rows("aaa")[-1]["text"])
        self.assertEqual(list(self._states().values()), ["failed"])

    def test_stop_reaches_the_turn_and_the_next_piece_does_not_start(self):
        stopped = []
        self.replies["aaa"] = "handoff bbb: one\nhandoff bbb: two"
        self.replies["bbb"] = lambda: (stopped.append(chat_sessions.stop_session("bbb")), "part")[1]
        self._turn("aaa")
        self.assertEqual(stopped, [True])
        self.assertEqual(sorted(self._states().values()), ["cancelled", "failed"])
        self.assertIn("stopped", self._rows("aaa")[-1]["text"])
        self.assertFalse(chat_sessions.stop_session("bbb"), "the stop event was left behind")

    def test_a_turn_that_ends_before_the_piece_is_queued_again_does_not_lose_it(self):
        chat_handoff.enqueue("aaa", "bbb", "x", "h1")
        real, first = chat_sessions.stream_message, [True]

        def racing(storage, chat_id, message, **kwargs):
            if first:
                first.clear()
                raise chat_sessions.ChatBusyError("busy")  # the other turn is over by now, and its own drain found nothing queued
            yield from real(storage, chat_id, message, **kwargs)

        with mock.patch.object(chat_sessions, "stream_message", racing):
            handoff_turns._drain_chat(self.storage, "bbb")
            self._settle()
        self.assertEqual(self._states(), {"h1": "sent"})

    def test_a_chat_that_closed_is_a_failure_and_the_asker_is_told(self):
        chat_handoff.enqueue("aaa", "bbb", "x", "h1")
        self._chat("bbb", status="ended")
        handoff_turns.resume(self.storage)
        self._settle()
        self.assertEqual(self._states(), {"h1": "failed"})
        self.assertIn("could not finish", self._rows("aaa")[-1]["text"])

    def test_a_piece_the_disk_refuses_is_reported_and_the_other_still_goes(self):
        self.replies["aaa"] = "handoff bbb: one\nhandoff bbb: two"
        real = chat_handoff.enqueue

        def enqueue(asking, target, piece, handoff_id):
            if piece == "two":
                raise OSError("disk full")
            return real(asking, target, piece, handoff_id)

        with mock.patch.object(chat_handoff, "enqueue", enqueue):
            self._turn("aaa")
        self.assertEqual(list(self._states().values()), ["sent"])
        self.assertTrue(any("could not be saved" in row["text"] for row in self._rows("aaa")))

    def test_a_restart_in_the_middle_tells_the_asker_and_sends_nothing_again(self):
        chat_handoff.enqueue("aaa", "bbb", "x", "h1")
        chat_handoff._append(self.folder, {"id": "h1", "from_chat": "aaa", "to_chat": "bbb", "text": "x", "state": "sending"})
        chat_handoff._loaded.clear()
        handoff_turns.resume(self.storage)
        self._settle()
        self.assertEqual(self._asked("bbb"), [])
        self.assertEqual(self._states(), {"h1": "failed"})
        self.assertIn("restarted", self._rows("aaa")[-1]["text"])

    def test_a_cancel_during_a_busy_send_stays_cancelled(self):
        chat_handoff.enqueue("aaa", "bbb", "x", "h1")

        def send(record):
            chat_handoff.cancel_all()
            raise chat_sessions.ChatBusyError("busy")

        chat_handoff.drain("bbb", send)
        self.assertEqual(self._states(), {"h1": "cancelled"})

    def test_two_chats_cannot_keep_waking_each_other(self):
        self.replies.update(aaa="handoff bbb: go", bbb="handoff aaa: go")
        self._turn("aaa")
        self.assertEqual(len(self.seen), 2)

    def test_a_turn_started_by_an_answer_hands_nothing_on(self):
        session = {"id": "aaa", "transcript": [{"role": "user", "text": "x", "answer": {"questionId": "q"}}]}
        handoff_turns._on_reply(self.storage, session, "handoff bbb: go")
        self._settle()
        self.assertEqual(self._states(), {})

    def test_a_chat_cannot_hand_work_to_itself_and_an_example_in_a_code_block_is_not_sent(self):
        self.replies["aaa"] = "handoff aaa: me\n```\nhandoff bbb: example\n```"
        self._turn("aaa")
        self.assertEqual(self._states(), {})
        self.assertEqual(self._asked("bbb"), [])

    def test_a_waiting_piece_is_sent_when_the_chats_own_turn_ends(self):
        chat_handoff.enqueue("aaa", "bbb", "waiting piece", "h1")
        self._turn("bbb", "the owner's own message")
        self.assertEqual(self._states(), {"h1": "sent"})
        self.assertEqual(len(self._asked("bbb")), 2)

    def test_a_closed_chat_cannot_be_named(self):
        self._chat("bbb", duty="Goal Checker", status="ended")
        self.replies["aaa"] = "handoff Goal Checker: go"
        self._turn("aaa")
        self.assertEqual(self._states(), {})
        self.assertIn("could not be reached", self._rows("aaa")[-1]["text"])

    def test_with_the_switch_off_a_directive_line_changes_nothing_in_the_chat(self):
        self.replies["aaa"] = "handoff Nobody: go"
        with mock.patch.dict(os.environ, {chat_handoff.SWITCH: ""}):
            self._turn("aaa")
        self.assertEqual([row["role"] for row in self._rows("aaa")], ["user", "assistant"])

    def _slow(self, name):
        """Makes one step after the end of a turn slow, so a next piece that does not wait for it gets in between."""
        real = getattr(chat_sessions, name)

        def slow(*args, **kwargs):
            time.sleep(0.1)
            return real(*args, **kwargs)

        patch = mock.patch.object(chat_sessions, name, slow)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_error_of_one_piece_never_lands_in_the_next(self):
        self._slow("record_turn_error")
        answers = [RuntimeError("model down"), "second done"]
        self.replies.update(aaa="handoff bbb: one\nhandoff bbb: two", bbb=lambda: answers.pop(0))
        self._turn("aaa")
        said = [row for row in self._rows("bbb") if row["role"] == "assistant"]
        self.assertEqual([bool(row.get("error")) for row in said], [True, False])
        self.assertEqual(said[1]["text"], "second done")
        self.assertFalse(any(row.get("pending") for row in said))

    def test_every_piece_can_be_stopped_and_they_come_in_order(self):
        self._slow("_clear_stop_event")
        live = []
        self.replies["aaa"] = "\n".join(f"handoff bbb: piece {n}" for n in range(5))
        self.replies["bbb"] = lambda: (live.append("bbb" in chat_sessions._stop_events), "ok")[1]
        self._turn("aaa")
        self.assertEqual(live, [True] * 5)
        self.assertEqual([n for m in self._asked("bbb") for n in range(5) if f"piece {n}" in m], [0, 1, 2, 3, 4])
        self.assertEqual(handoff_turns._draining, {})

    def test_stop_tells_every_chat_whose_piece_it_cancels_and_leaves_other_targets_alone(self):
        self._chat("ccc")
        chat_handoff.enqueue("aaa", "bbb", "one", "h1")
        chat_handoff.enqueue("ccc", "bbb", "two", "h2")
        chat_handoff.enqueue("bbb", "aaa", "three", "h3")

        def stop_then_fail():
            chat_sessions.stop_session("bbb")
            return RuntimeError("model down")

        self.replies["bbb"] = stop_then_fail
        handoff_turns._drain_chat(self.storage, "bbb")
        self._settle()
        self.assertEqual(self._states(), {"h1": "failed", "h2": "cancelled", "h3": "sent"})  # h3 went when aaa was told
        self.assertIn("stopped", self._rows("ccc")[-1]["text"])
        self.assertEqual(len(self._asked("bbb")), 1)

    def test_a_piece_that_arrives_while_another_is_sent_goes_next(self):
        def reply():
            chat_handoff.enqueue("aaa", "bbb", "two", "h2")
            return "ok"

        self.replies["bbb"] = reply
        chat_handoff.enqueue("aaa", "bbb", "one", "h1")
        handoff_turns._drain_chat(self.storage, "bbb")
        self._settle()
        self.assertEqual(self._states(), {"h1": "sent", "h2": "sent"})

    def test_a_cancel_the_disk_refuses_does_not_stop_the_chats_next_turn(self):
        self.replies["aaa"] = "handoff bbb: one"
        self.replies["bbb"] = lambda: (chat_sessions.stop_session("bbb"), "part")[1]
        with mock.patch.object(chat_handoff, "cancel_queued", side_effect=OSError("disk full")):
            self._turn("aaa")
        self.assertNotIn("bbb", chat_sessions._stop_events)
        self.assertIn("stopped", self._rows("aaa")[-1]["text"])

    def test_a_queue_write_that_fails_does_not_strand_the_next_piece(self):
        chat_handoff.enqueue("aaa", "bbb", "one", "h1")
        chat_handoff.enqueue("aaa", "bbb", "two", "h2")
        real, failed = chat_handoff._append, []

        def append(folder, row):
            if row.get("state") == "sent" and not failed:
                failed.append(row["id"])
                raise OSError("disk full")
            return real(folder, row)

        with mock.patch.object(chat_handoff, "_append", append):
            with self.assertRaises(OSError):
                handoff_turns._drain_chat(self.storage, "bbb")
            self._settle()
        self.assertEqual(self._states()["h2"], "sent")
        self.assertEqual(len(self._asked("bbb")), 2)
        self.assertEqual(handoff_turns._draining, {})

    def test_an_example_in_a_longer_fence_or_after_other_marks_is_not_sent(self):
        for text in ("````\n```\nhandoff bbb: x\n```\n````", "```\n~~~\nhandoff bbb: x\n```", "```text\n```python\nhandoff bbb: x\n```"):
            self.assertEqual(handoff_directive.parse_directives(text), [], text)
        self.assertEqual(len(handoff_directive.parse_directives("```\nx\n```\nhandoff bbb: x")), 1)

    def test_a_disk_that_refuses_the_error_still_lets_the_asker_know(self):
        self.replies.update(aaa="handoff bbb: do it", bbb=RuntimeError("model down"))
        with mock.patch.object(chat_sessions, "record_turn_error", side_effect=OSError("disk full")):
            self._turn("aaa")
        self.assertIn("model down", self._rows("aaa")[-1]["text"])

    def test_a_busy_refusal_leaves_the_running_turns_stop_alone(self):
        event = chat_sessions._register_stop_event("bbb")
        self.addCleanup(chat_sessions._clear_stop_event, "bbb")
        with mock.patch.object(chat_sessions, "stream_message", side_effect=chat_sessions.ChatBusyError("busy")):
            with self.assertRaises(chat_sessions.ChatBusyError):
                handoff_turns._send(self.storage, {"id": "h1", "from_chat": "aaa", "to_chat": "bbb", "text": "x"})
        self.assertIs(chat_sessions._stop_events.get("bbb"), event)

    def test_a_piece_that_never_got_into_the_chat_marks_no_row_there(self):
        self._turn("bbb", "the owner's own message")
        before = self._rows("bbb")
        with mock.patch.object(chat_sessions, "stream_message", side_effect=OSError("disk full")):
            with self.assertRaises(RuntimeError):
                handoff_turns._send(self.storage, {"id": "h1", "from_chat": "aaa", "to_chat": "bbb", "text": "x"})
        self.assertEqual(self._rows("bbb"), before)

    def test_a_damaged_queue_does_not_keep_the_service_from_starting(self):
        chat_handoff._append(self.folder, {"id": "h1", "to_chat": "bbb", "text": "x", "state": "sending"})
        chat_handoff._loaded.clear()
        handoff_turns.resume(self.storage)
        with mock.patch.object(chat_handoff, "_rows", side_effect=OSError("unreadable")):
            handoff_turns.resume(self.storage)

    def test_code_on_one_line_does_not_hide_what_follows(self):
        self.replies["aaa"] = "```ls```\nhandoff bbb: go"
        self._turn("aaa")
        self.assertEqual(len(self._asked("bbb")), 1)

    def test_the_app_resumes_the_queue_when_it_starts(self):
        source = (Path(handoff_turns.__file__).parent / "app.py").read_text(encoding="utf-8")
        self.assertIn("handoff_turns.resume(CHAT_STORAGE_DIR)", source)


LIMIT_TEXT = 'API Error: 429 usage_limit_reached. Your limit resets 3pm (UTC).'
LIMIT_LATER = 'API Error: 429 usage_limit_reached. Your limit resets 6pm (UTC).'
NO_END = 'API Error: 429 usage_limit_reached.'


class LimitWaitTests(unittest.TestCase):
    '''A piece that a usage limit cut off waits for its reset time, then is sent once more, in order. The clock, the timer and
    the model are fakes; the handoff store is the real one in a temporary folder.'''

    def setUp(self):
        self._stack = contextlib.ExitStack()
        self.addCleanup(self._stack.close)
        self.storage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage, True)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self._stack.enter_context(mock.patch.dict(os.environ, {chat_handoff.SWITCH: '1', chat_handoff.DIR_VAR: self.folder}))
        self.sessions = {
            'c1': {'id': 'c1', 'duty': '', 'status': 'active', 'transcript': []},
            'c2': {'id': 'c2', 'duty': 'Reviewer', 'status': 'active', 'transcript': []},
        }
        self.now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.errors = []  # one per send, in order: the exception it raises, or None for a reply
        self.calls = []
        self.posts = []
        self.timers = []  # (delay, function, args) of every timer armed
        self._stack.enter_context(mock.patch.object(chat_sessions, '_read_sessions', lambda storage: dict(self.sessions)))
        self._stack.enter_context(mock.patch.object(chat_sessions, 'stream_message', self._fake_stream))
        self._stack.enter_context(mock.patch.object(chat_sessions, 'is_busy', lambda sid: False))
        self._stack.enter_context(mock.patch.object(question_link, 'post_return', self._post))
        self._stack.enter_context(mock.patch.object(question_link, 'start_thread', lambda target, *args: target(*args)))
        self._stack.enter_context(mock.patch.object(chat_handoff, 'utc_now', lambda: self.now))
        self._stack.enter_context(mock.patch.object(handoff_turns, '_start_timer', self._timer))

    def _fake_stream(self, storage_dir, session_id, message, user_extra=None, **kwargs):
        self.calls.append((session_id, message))
        error = self.errors.pop(0) if self.errors else None
        if error is not None:
            raise error
        transcript = [{'role': 'user', 'text': message}, {'role': 'assistant', 'text': 'done by ' + session_id}]
        yield {'type': 'final', 'session': {'id': session_id, 'status': 'active', 'transcript': transcript}}

    def _post(self, storage_dir, asking, sender, text, handoff_id):
        self.posts.append((asking, text, handoff_id))

    def _timer(self, delay, fn, *args):
        self.timers.append((delay, fn, args))

    def _fire(self):
        '''The oldest timer armed goes off now.'''
        _delay, fn, args = self.timers.pop(0)
        fn(*args)

    def _at(self, hour, minute=0):
        self.now = datetime(2027, 1, 1, hour, minute, tzinfo=timezone.utc)

    def _enqueue(self, handoff_id, text):
        chat_handoff.enqueue('c1', 'c2', text, handoff_id)

    def _rows(self):
        with chat_handoff._locked() as folder:
            return chat_handoff._latest(chat_handoff._rows(folder))

    def _state(self, handoff_id):
        return self._rows()[handoff_id]['state']

    def _drain(self):
        handoff_turns._drain_chat(self.storage, 'c2')

    def test_two_pieces_wait_for_the_reset_then_go_once_in_order(self):
        self._enqueue('p1', 'first piece')
        self._enqueue('p2', 'second piece')
        self.errors = [RuntimeError(LIMIT_TEXT)]
        self._drain()
        self.assertEqual(self._state('p1'), chat_handoff.WAITING)
        self.assertEqual(self._state('p2'), chat_handoff.QUEUED)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.timers), 1)
        self.assertEqual(self.timers[0][0], 3 * 3600 + 60)  # the reset is the end of the stated minute
        self._at(15, 0)
        self._drain()
        self.assertEqual(len(self.calls), 1, 'nothing is sent before the reset time')
        self._at(15, 1)
        self._fire()
        self.assertEqual(len(self.calls), 3)
        self.assertIn('first piece', self.calls[1][1])
        self.assertIn('cut off by a usage limit', self.calls[1][1])
        self.assertIn('second piece', self.calls[2][1])
        self.assertNotIn('cut off by a usage limit', self.calls[2][1])
        self.assertEqual(self._state('p1'), chat_handoff.SENT)
        self.assertEqual(self._state('p2'), chat_handoff.SENT)

    def test_stop_cancels_the_waiting_pieces_and_tells_the_asking_chat(self):
        self._enqueue('p1', 'first piece')
        self._enqueue('p2', 'second piece')
        self.errors = [RuntimeError(LIMIT_TEXT)]
        self._drain()
        handoff_turns._cancel_waiting(self.storage, 'c2')
        self.assertEqual(self._state('p1'), chat_handoff.CANCELLED)
        self.assertEqual(self._state('p2'), chat_handoff.CANCELLED)
        stopped = sorted(p[2] for p in self.posts if 'stopped before' in p[1])
        self.assertEqual(stopped, ['p1', 'p2'])
        self._at(15, 1)
        self._fire()
        self.assertEqual(len(self.calls), 1, 'a cancelled piece is never sent')

    def test_a_restart_in_between_neither_loses_nor_doubles_the_piece(self):
        self._enqueue('p1', 'first piece')
        self.errors = [RuntimeError(LIMIT_TEXT)]
        self._drain()
        self.assertEqual(self._state('p1'), chat_handoff.WAITING)
        self.timers.clear()  # the process is gone with its timers
        chat_handoff._loaded.clear()  # a new process loads the store again
        handoff_turns._resume(self.storage)
        self.assertEqual(len(self.timers), 1)
        self.assertEqual(len(self.calls), 1)
        self._at(15, 1)
        self._fire()
        self.assertEqual(len(self.calls), 2)
        self.assertIn('cut off by a usage limit', self.calls[1][1])
        self.assertEqual(self._state('p1'), chat_handoff.SENT)
        self.assertEqual(self.timers, [])

    def test_a_second_limit_on_the_retry_waits_again_with_the_new_time(self):
        self._enqueue('p1', 'first piece')
        self.errors = [RuntimeError(LIMIT_TEXT), RuntimeError(LIMIT_LATER)]
        self._drain()
        self._at(15, 1)
        self._fire()
        self.assertEqual(self._state('p1'), chat_handoff.WAITING)
        self.assertEqual(self._rows()['p1']['resetAt'], datetime(2027, 1, 1, 18, 1, tzinfo=timezone.utc).isoformat())
        self.assertEqual(len(self.timers), 1)
        self.assertEqual(self.timers[0][0], 3 * 3600)
        self.assertEqual(len(self.calls), 2)
        self._at(18, 1)
        self._fire()
        self.assertEqual(self._state('p1'), chat_handoff.SENT)
        self.assertEqual(len(self.calls), 3)

    def test_another_error_stays_failed(self):
        self._enqueue('p1', 'first piece')
        self.errors = [RuntimeError('connection reset by peer')]
        self._drain()
        self.assertEqual(self._state('p1'), chat_handoff.FAILED)
        self.assertEqual(self.timers, [])

    def test_a_limit_with_no_readable_end_stays_failed(self):
        self._enqueue('p1', 'first piece')
        self.errors = [RuntimeError(NO_END)]
        self._drain()
        self.assertEqual(self._state('p1'), chat_handoff.FAILED)
        self.assertEqual(self.timers, [])

    def test_a_reset_time_already_past_arms_no_timer_and_the_piece_fails(self):
        self._enqueue('p1', 'first piece')
        self.errors = [RuntimeError('usage_limit_reached: resets Jan 1 2026 3pm (UTC)')]
        self._drain()
        self.assertEqual(self._state('p1'), chat_handoff.FAILED)
        self.assertEqual(self.timers, [])
        self.assertEqual(len(self.calls), 1)
        self.assertIn('could not finish', self.posts[-1][1])

    def test_the_same_reset_stated_again_after_the_retry_fails_and_is_not_read_as_tomorrow(self):
        for fired_at in ((15, 1), (15, 30)):
            with self.subTest(fired_at=fired_at):
                piece = 'p%d' % fired_at[1]
                self._at(12)
                self.calls.clear()
                self._enqueue(piece, 'a piece')
                self.errors = [RuntimeError(LIMIT_TEXT), RuntimeError(LIMIT_TEXT)]
                self._drain()
                self._at(*fired_at)
                self._fire()
                self.assertEqual(self._state(piece), chat_handoff.FAILED)
                self.assertEqual(self.timers, [])
                self.assertEqual(len(self.calls), 2)
                self.assertIn('could not finish', self.posts[-1][1])

    def test_the_wait_needs_an_end_that_is_both_ahead_and_later_than_the_last_one(self):
        waited = {'resetAt': datetime(2027, 1, 1, 15, 1, tzinfo=timezone.utc).isoformat()}
        full = 'usage_limit_reached: resets Jan 1 2027 %s (UTC)'
        # The clock is still before the end waited for (set back while the model answered): the future alone is not enough.
        self.assertIsNone(handoff_turns._limit_reset(full % '1pm', waited))
        self.assertIsNone(handoff_turns._limit_reset(LIMIT_TEXT, waited))
        self.assertEqual(handoff_turns._limit_reset(LIMIT_LATER, waited), datetime(2027, 1, 1, 18, 1, tzinfo=timezone.utc))
        self.assertIsNone(handoff_turns._limit_reset(full % '11:59am', {}), 'an end that is now is not ahead')

    def test_a_timer_that_fires_at_once_cannot_make_a_loop(self):
        self._enqueue('p1', 'first piece')
        self.errors = [RuntimeError(LIMIT_TEXT) for _ in range(10)]
        with mock.patch.object(handoff_turns, '_start_timer', lambda delay, fn, *args: fn(*args)):
            self._drain()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self._state('p1'), chat_handoff.WAITING)

    def test_a_piece_from_an_outside_sender_stays_failed_and_no_timer_is_armed(self):
        told = []
        with mock.patch.dict(handoff_turns.outside, {'rounds-like': lambda hid, text, done: told.append((hid, done))}):
            chat_handoff.enqueue('rounds-like', 'c2', 'a round', 'r1')
            self.errors = [RuntimeError(LIMIT_TEXT)]
            self._drain()
        self.assertEqual(self._state('r1'), chat_handoff.FAILED)
        self.assertEqual(self.timers, [])
        self.assertEqual(told, [('r1', False)])


if __name__ == "__main__":
    unittest.main()
