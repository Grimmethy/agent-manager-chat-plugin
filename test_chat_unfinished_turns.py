"""A chat turn that never got its answer shows as a failed turn with its reason, and keeps what was typed.

Real session files in a temporary folder and the real stream_message; only the model stream (local_tool_client) and the stats call are faked.

Run: .venv/bin/python -m unittest test_chat_unfinished_turns -v
"""
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import flask  # noqa: E402

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import chat_sessions  # noqa: E402
import discord_gateway  # noqa: E402

SID = "chat-unfinished-test"
QUESTION = "Quote the heading of principle P-1."


def _session(rows, provider="local"):
    root = str(Path(__file__).parent)
    return {
        "id": SID,
        "provider": provider,
        "model": "fake-model",
        "effort": None,
        "roots": [root],
        "repoRoot": root,
        "instancesDir": None,
        "claudeSessionId": None,
        "transcript": rows,
        "status": "active",
        "startedAt": "2026-12-20T00:00:00Z",
        "lastActivityAt": "2026-12-20T00:00:00Z",
        "endedAt": None,
        "reserved": False,
    }


def _user():
    return {"role": "user", "text": QUESTION}


def _placeholder(text="", **extra):
    row = {"role": "assistant", "text": text, "paragraph_times": []}
    row.update(extra)
    return row


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name)
        stats = mock.patch.object(chat_sessions.model_stats_client, "record_call")
        stats.start()
        self.addCleanup(stats.stop)

    def seed(self, rows, provider="local"):
        chat_sessions._write_session(self.storage, _session(rows, provider))

    def rows(self):
        return chat_sessions.get_session(self.storage, SID)["transcript"]

    def run_turn(self, events):
        def fake_stream(**kwargs):
            yield from events

        with mock.patch.object(chat_sessions.local_tool_client, "stream_plan_with_tools", fake_stream):
            return list(chat_sessions.stream_message(self.storage, SID, QUESTION))


class EmptyReplyTest(Base):
    def test_provider_returns_empty_text_and_the_turn_is_a_visible_failure(self):
        self.seed([])
        self.run_turn([{"type": "final", "response": "", "turnsUsed": 1}])
        user, reply = self.rows()
        self.assertEqual(user["text"], QUESTION)
        self.assertTrue(reply["error"])
        self.assertIn(chat_sessions.EMPTY_REPLY_NOTICE, reply["text"])
        self.assertIn("done_reason", reply["text"])
        self.assertNotIn("pending", reply)

    def test_claude_returning_empty_text_is_a_visible_failure(self):
        self.seed([], provider="claude")
        with mock.patch.object(chat_sessions, "_send_claude", lambda *a: ""):
            list(chat_sessions.stream_message(self.storage, SID, QUESTION))
        reply = self.rows()[-1]
        self.assertTrue(reply["error"])
        self.assertEqual(reply["text"], "Error: " + chat_sessions.EMPTY_REPLY_NOTICE)

    def test_a_real_answer_is_not_a_failure_and_is_no_longer_pending(self):
        self.seed([])
        answer = "P-1 is about events instead of timers."
        self.run_turn([{"type": "final", "response": answer, "turnsUsed": 1}])
        reply = self.rows()[-1]
        self.assertEqual(reply["text"], answer)
        self.assertNotIn("error", reply)
        self.assertNotIn("pending", reply)

    def test_a_stream_with_no_final_event_raises_with_the_reason(self):
        self.seed([])
        with self.assertRaises(chat_sessions.local_tool_client.LocalToolClientError) as caught:
            self.run_turn([{"type": "chunk", "text": "half an answ"}])
        self.assertIn("ended before the model finished", str(caught.exception))
        chat_sessions.record_turn_error(self.storage, SID, str(caught.exception))
        reply = self.rows()[-1]
        self.assertTrue(reply["error"])
        self.assertTrue(reply["text"].startswith("half an answ"))
        self.assertNotIn("pending", reply)


class CutOffTest(Base):
    def test_closing_the_stream_mid_turn_records_why(self):
        self.seed([])

        def fake_stream(**kwargs):
            yield {"type": "tool_start", "name": "read_file", "args": ""}
            yield {"type": "final", "response": "never reached"}

        with mock.patch.object(chat_sessions.local_tool_client, "stream_plan_with_tools", fake_stream):
            stream = chat_sessions.stream_message(self.storage, SID, QUESTION)
            next(stream)
            self.assertTrue(self.rows()[-1]["streaming"])
            stream.close()
        user, reply = self.rows()
        self.assertEqual(user["text"], QUESTION)
        self.assertEqual(reply["text"], "Error: " + chat_sessions.CUT_OFF_REASON)
        self.assertTrue(reply["error"])
        self.assertNotIn("pending", reply)

    def test_a_failure_to_record_a_cut_off_turn_does_not_break_the_close(self):
        self.seed([_user(), _placeholder(pending=True)])
        with mock.patch.object(chat_sessions, "_write_session", side_effect=OSError("disk full")):
            chat_sessions._close_cut_off_turn(self.storage, SID)


class StartupTest(Base):
    def test_a_turn_killed_by_a_restart_is_marked_and_the_message_kept(self):
        self.seed([_user(), _placeholder(pending=True)])
        self.assertEqual(chat_sessions.close_unfinished_turns(self.storage), 1)
        user, reply = self.rows()
        self.assertEqual(user["text"], QUESTION)
        self.assertEqual(reply["text"], "Error: " + chat_sessions.RESTARTED_REASON)
        self.assertTrue(reply["error"])
        self.assertNotIn("pending", reply)

    def test_partial_text_is_kept_above_the_reason(self):
        self.seed([_user(), _placeholder("Half an answer", pending=True)])
        chat_sessions.close_unfinished_turns(self.storage)
        expected = "Half an answer\n\nError: " + chat_sessions.RESTARTED_REASON
        self.assertEqual(self.rows()[-1]["text"], expected)

    def test_a_blank_placeholder_stored_before_the_flag_is_marked_even_when_rows_follow(self):
        marker = {"role": "assistant", "text": "Profession changed.", "marker": True}
        self.seed([_user(), _placeholder(), marker])
        self.assertEqual(chat_sessions.close_unfinished_turns(self.storage), 1)
        self.assertTrue(self.rows()[1]["error"])
        self.assertEqual(self.rows()[2], marker)

    def test_finished_and_other_rows_are_left_alone(self):
        rows = [
            _user(),
            _placeholder("An answer", display_text="An answer"),
            _placeholder("", display_text=""),
            _placeholder("An older answer"),
            {"role": "assistant", "text": "", "marker": True, "paragraph_times": []},
            {"role": "assistant", "text": "Error: boom", "error": True, "paragraph_times": []},
            {"role": "system", "text": ""},
            {"role": "assistant", "text": ""},
        ]
        self.seed(rows)
        before = self.rows()
        self.assertEqual(chat_sessions.close_unfinished_turns(self.storage), 0)
        self.assertEqual(self.rows(), before)

    def test_marking_does_not_move_the_chat_in_the_list(self):
        self.seed([_user(), _placeholder(pending=True)])
        chat_sessions.close_unfinished_turns(self.storage)
        stored = chat_sessions.get_session(self.storage, SID)
        self.assertEqual(stored["lastActivityAt"], "2026-12-20T00:00:00Z")

    def test_starting_the_service_marks_the_killed_turn_before_it_serves(self):
        self.seed([_user(), _placeholder(pending=True)])
        seen_at_serve = []

        real_sweep = chat_sessions.close_unfinished_turns

        def guarded_sweep(storage_dir):
            self.assertEqual(Path(storage_dir), self.storage.resolve())
            return real_sweep(storage_dir)

        def fake_run(app_self, **kwargs):
            seen_at_serve.append(self.rows()[-1].get("error"))

        env = {"AGENT_MANAGER_CHAT_STORAGE_DIR": str(self.storage)}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(flask.Flask, "run", fake_run), \
                mock.patch.object(discord_gateway, "start_discord_gateway"), \
                mock.patch.object(chat_sessions, "close_unfinished_turns", guarded_sweep):
            runpy.run_path(str(Path(__file__).parent / "app.py"), run_name="__main__")
        self.assertEqual(seen_at_serve, [True])


class InterruptCheckpointTest(Base):
    def test_pop_interrupt_reason_removes_the_key_and_falls_back_to_the_default(self):
        chat_sessions._set_interrupt_reason("reason-test-id", "stopped")
        self.assertEqual(chat_sessions._pop_interrupt_reason("reason-test-id", "error"), "stopped")
        self.assertEqual(chat_sessions._pop_interrupt_reason("reason-test-id", "error"), "error")

    def test_mark_partial_checkpoint_skips_empty_or_whitespace_text(self):
        session = _session([_user(), _placeholder("   ")])
        self.assertFalse(chat_sessions._mark_partial_checkpoint(self.storage, session, "stopped"))
        self.assertNotIn("partial", session["transcript"][-1])

    def test_mark_partial_checkpoint_marks_only_the_last_assistant_entry(self):
        session = _session([_user(), _placeholder("First"), _user(), _placeholder("Second")])
        self.assertTrue(chat_sessions._mark_partial_checkpoint(self.storage, session, "disconnect"))
        self.assertNotIn("partial", session["transcript"][1])
        self.assertTrue(session["transcript"][3]["partial"])
        self.assertEqual(session["transcript"][3]["reason"], "disconnect")
        self.assertEqual(chat_sessions.get_session(self.storage, SID)["transcript"][3]["reason"], "disconnect")

    def test_a_streaming_placeholder_from_a_restart_is_recovered_as_partial(self):
        self.seed([_user(), _placeholder("Half an answer", streaming=True)])
        reply = self.rows()[-1]
        self.assertTrue(reply["partial"])
        self.assertEqual(reply["reason"], "restart")
        self.assertNotIn("streaming", reply)
        self.assertEqual(reply["text"], "Half an answer")

    def test_a_streaming_placeholder_of_a_live_turn_is_left_alone(self):
        self.seed([_user(), _placeholder("Still going", streaming=True)])
        with chat_sessions._busy_lock:
            chat_sessions._busy_sessions.add(SID)
        try:
            self.assertFalse(chat_sessions._recover_interrupted(self.storage, _session(self.rows())))
            self.assertTrue(self.rows()[-1]["streaming"])
        finally:
            with chat_sessions._busy_lock:
                chat_sessions._busy_sessions.discard(SID)

    def test_the_interruption_note_is_added_only_to_partial_replies(self):
        session = _session([
            _user(),
            _placeholder("Half", partial=True, reason="stopped"),
            _user(),
            _placeholder("Full answer", display_text="Full answer"),
        ])
        messages = chat_sessions._build_local_messages(session, "next question")
        replayed = [m["content"] for m in messages if m["role"] == "assistant"]
        self.assertEqual(len(replayed), 2)
        self.assertTrue(replayed[0].startswith("Half"))
        self.assertTrue(replayed[0].endswith(" [this reply was interrupted: stopped]"))
        self.assertEqual(replayed[1], "Full answer")


if __name__ == "__main__":
    unittest.main()
