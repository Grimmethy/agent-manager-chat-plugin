"""The first reply of a new Claude session has a session id chosen before the call, so its session file can be watched and read.

Run: python3 -m unittest test_chat_first_turn_id
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import test_000_sandbox_home  # noqa: F401,E402 -- empty HOME, no live service
import chat_sessions  # noqa: E402
import claude_client  # noqa: E402

STEP_LIMIT = "claude -p reported an error: Reached maximum number of turns (30)"


class FirstTurnIdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        patches = [mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp / "cfg")}),
                   mock.patch.object(chat_sessions.claude_client, "generate", side_effect=self._generate)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.calls = []
        self.watched = []
        self.failures = []
        session = chat_sessions._new_session([str(self.tmp)], None, chat_sessions.PROVIDER_CLAUDE, None, None)
        self.id = session["id"]
        chat_sessions._write_session(self.tmp, session)

    def _generate(self, message, **kw):
        """Stands for the CLI: writes the session file of the id it was given, then answers or fails."""
        self.calls.append(kw)
        session_id = kw["resume"] or kw["new_session_id"]
        folder = self.tmp / "cfg" / "projects" / "p"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{session_id}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "FOUND THE FIRST PART"}]}}) + "\n")
        self.watched.append(kw["watch_session_file"]())
        if self.failures:
            raise claude_client.ClaudeClientError(self.failures.pop(0))
        return {"response": "done", "model": "claude:x", "sessionId": session_id}

    def _turn(self, message="do it"):
        list(chat_sessions.stream_message(self.tmp, self.id, message))
        return chat_sessions._read_session(self.tmp, self.id)

    def test_the_first_reply_watches_the_file_of_the_id_it_chose_and_later_replies_resume_it(self):
        session = self._turn()
        chosen = self.calls[0]["new_session_id"]
        self.assertEqual(str(uuid.UUID(chosen)), chosen)
        self.assertIsNone(self.calls[0]["resume"])
        self.assertEqual(Path(self.watched[0]).name, f"{chosen}.jsonl")
        self.assertEqual(session["claudeSessionId"], chosen)
        self._turn("and on")
        self.assertEqual(self.calls[1]["resume"], chosen)
        self.assertIsNone(self.calls[1]["new_session_id"])
        self.assertEqual(Path(self.watched[1]).name, f"{chosen}.jsonl")

    def test_a_step_limit_on_the_first_reply_keeps_the_text_but_not_the_session(self):
        self.failures = [STEP_LIMIT]
        session = self._turn()
        reply = session["transcript"][-1]["text"]
        self.assertIn("FOUND THE FIRST PART", reply)
        self.assertIn(chat_sessions.STEP_LIMIT_NOTE, reply)
        self.assertIsNone(session["claudeSessionId"])

    def test_a_step_limit_on_a_resumed_reply_still_reads_its_own_session(self):
        self._turn()
        kept = self.calls[0]["new_session_id"]
        self.failures = [STEP_LIMIT]
        session = self._turn("more")
        self.assertIn("FOUND THE FIRST PART", session["transcript"][-1]["text"])
        self.assertEqual(session["claudeSessionId"], kept)

    def test_a_failed_first_reply_leaves_the_chat_without_a_session(self):
        self.failures = ["account token file is not readable"]
        try:
            self._turn()
        except claude_client.ClaudeClientError:
            pass
        self.assertIsNone(chat_sessions._read_session(self.tmp, self.id)["claudeSessionId"])
        self._turn("again")
        self.assertIsNone(self.calls[1]["resume"])
        self.assertNotEqual(self.calls[1]["new_session_id"], self.calls[0]["new_session_id"])


class RequestTest(unittest.TestCase):
    def test_the_chosen_id_goes_into_the_request_for_the_node_client_only_when_given(self):
        seen = []

        def run(argv, **kwargs):
            seen.append(json.loads(Path(argv[2]).read_text(encoding="utf-8")))
            return subprocess.CompletedProcess(argv, 0, json.dumps({"response": "ok"}), "")

        with mock.patch.object(claude_client.subprocess, "run", side_effect=run):
            claude_client.generate("hello", new_session_id="an-id")
            claude_client.generate("hello")
        self.assertEqual(seen[0]["newSessionId"], "an-id")
        self.assertNotIn("newSessionId", seen[1])


if __name__ == "__main__":
    unittest.main()
