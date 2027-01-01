"""A piece another chat hands over starts a new model session when the chat's freshPerPiece switch is on.

Run: python3 -m unittest test_chat_fresh_piece
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import test_000_sandbox_home  # noqa: F401,E402 -- empty HOME, no live service
import chat_sessions  # noqa: E402

PIECE = {"handoff": {"from": "chat-1-aaaaaaaa", "id": "h1"}}
USAGE = {"cache_read_input_tokens": 1234, "input_tokens": 5}


class FreshPieceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.calls = []
        self.answers = []
        self.generate = mock.patch.object(chat_sessions.claude_client, "generate", side_effect=self._generate)
        self.generate.start()
        self.addCleanup(self.generate.stop)
        for target, name, value in ((chat_sessions.profession_context, "load", lambda session, *a: ("ROLE PAGE", None)),
                                    (chat_sessions.profession_context, "load_duty_skill", lambda duty, *a: ("DUTY SKILL", None))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.session = chat_sessions._new_session([str(self.tmp)], None, chat_sessions.PROVIDER_CLAUDE, None, None)
        self.session.update(claudeSessionId="old", profession="dev-manager", duty="Unblocker", dutySkillHandled="Unblocker", persona="p", edits=True,
                            transcript=[{"role": "user", "text": "EARLIER QUESTION"}, {"role": "assistant", "text": "EARLIER ANSWER"}])
        self.id = self.session["id"]
        chat_sessions._write_session(self.tmp, self.session)

    def _generate(self, message, **kw):
        self.calls.append((message, kw))
        answer = self.answers.pop(0) if self.answers else {"sessionId": f"new{len(self.calls)}", "usage": USAGE}
        if isinstance(answer, Exception):
            raise answer
        return {"response": "done", "model": "claude:x", **answer}

    def _turn(self, message, extra=None):
        return list(chat_sessions.stream_message(self.tmp, self.id, message, user_extra=extra))[-1]["session"]

    def _switch_on(self):
        self.assertEqual(chat_sessions.set_fresh_per_piece(self.tmp, self.id, True)["session"]["freshPerPiece"], True)

    def test_off_by_default_a_piece_continues_the_session(self):
        self._turn("THE JOB", PIECE)
        message, kw = self.calls[0]
        self.assertEqual(kw["resume"], "old")
        self.assertNotIn("ROLE PAGE", message)
        self.assertEqual(kw["add_dirs"], [])

    def test_on_a_piece_starts_a_new_session_with_role_skill_job_and_notes_only(self):
        self._switch_on()
        session = self._turn("THE JOB", PIECE)
        message, kw = self.calls[0]
        notes = self.tmp / "chat-notes" / self.id
        self.assertIsNone(kw["resume"])
        for wanted in ("ROLE PAGE", "DUTY SKILL", "THE JOB", str(notes / "notes.md")):
            self.assertIn(wanted, message)
        self.assertNotIn("EARLIER", message)
        self.assertTrue(notes.is_dir())
        self.assertEqual(kw["add_dirs"], [str(notes)])
        self.assertEqual(session["claudeSessionId"], "new1")
        self.assertNotIn(chat_sessions.FRESH_PIECE_KEY, chat_sessions._read_session(self.tmp, self.id))
        self.assertEqual([r["text"] for r in session["transcript"] if r["role"] == "user"], ["EARLIER QUESTION", "THE JOB"])

    def test_a_person_a_round_and_a_wake_up_go_on_in_the_running_conversation(self):
        self._switch_on()
        for extra in (None, {"handoff": {"from": "rounds", "id": "r"}}, {"handoff": {"from": "pipeline", "id": "w"}}):
            self._turn("hello", extra)
        self.assertEqual([kw["resume"] for _, kw in self.calls], ["old", "new1", "new2"])

    def test_each_piece_starts_again_and_the_next_message_goes_on_from_it(self):
        self._switch_on()
        self._turn("JOB ONE", PIECE)
        self._turn("and?")
        self._turn("JOB TWO", PIECE)
        self.assertEqual([kw["resume"] for _, kw in self.calls], [None, "new1", None])
        self.assertIn("DUTY SKILL", self.calls[2][0])

    def test_an_answer_not_yet_told_reaches_the_new_session(self):
        self._switch_on()
        stored = chat_sessions._read_session(self.tmp, self.id)
        stored["transcript"].append({"role": "system", "text": "RETURNED ANSWER", "handoffId": "x"})
        chat_sessions._write_session(self.tmp, stored)
        self._turn("THE JOB", PIECE)
        self.assertIn("RETURNED ANSWER", self.calls[0][0])

    def test_a_piece_that_fails_leaves_the_earlier_session_in_place(self):
        self._switch_on()
        self.answers = [chat_sessions.claude_client.ClaudeClientError("You have hit your usage limit")]
        with self.assertRaises(chat_sessions.claude_client.ClaudeClientError):
            self._turn("THE JOB", PIECE)
        stored = chat_sessions._read_session(self.tmp, self.id)
        self.assertEqual((stored["claudeSessionId"], stored["dutySkillHandled"]), ("old", "Unblocker"))

    def test_the_reply_keeps_the_tokens_read_again_only_when_the_client_says(self):
        session = self._turn("hello")
        self.assertEqual(session["transcript"][-1]["rereadTokens"], 1234)
        self.answers = [{"sessionId": "s2"}]
        self.assertNotIn("rereadTokens", self._turn("again")["transcript"][-1])

    def test_edits_off_says_the_notes_are_read_only(self):
        self._switch_on()
        stored = chat_sessions._read_session(self.tmp, self.id)
        stored["edits"] = False
        chat_sessions._write_session(self.tmp, stored)
        self._turn("THE JOB", PIECE)
        self.assertIn("you can read it but not add to it", self.calls[0][0])


class SwitchRouteTest(unittest.TestCase):
    def test_the_route_sets_it_and_refuses_what_is_not_a_boolean_or_unknown(self):
        from flask import Flask
        from routes.chat import chat_bp
        import app as app_module
        tmp = Path(tempfile.mkdtemp())
        session = chat_sessions._new_session([str(tmp)], None, chat_sessions.PROVIDER_CLAUDE, None, None)
        chat_sessions._write_session(tmp, session)
        flask_app = Flask(__name__)
        flask_app.register_blueprint(chat_bp)
        url = f"/api/chat/{session['id']}/fresh-per-piece"
        with mock.patch.object(app_module, "CHAT_STORAGE_DIR", tmp):
            client = flask_app.test_client()
            self.assertEqual(client.patch(url, json={"on": "yes"}).status_code, 400)
            self.assertEqual(client.patch("/api/chat/chat-1-00000000/fresh-per-piece", json={"on": True}).status_code, 404)
            with mock.patch.object(chat_sessions, "_busy_sessions", {session["id"]}):
                self.assertEqual(client.patch(url, json={"on": True}).status_code, 409)
            self.assertEqual(client.patch(url, json={"on": True}).get_json(), {"ok": True, "freshPerPiece": True})
        self.assertIs(chat_sessions._read_session(tmp, session["id"])["freshPerPiece"], True)


if __name__ == "__main__":
    unittest.main()
