"""What a chat with Edits off can do, on both turn paths: the Claude turn gets Read, Grep and Glob only and is run through the
read-only CLI wrapper, the local turn gets allow_write False, and only a toggle that is exactly True restores the writing set.

No tokens or network: claude_client.generate and the local tool stream are fakes. The one end-to-end test runs the real
claude-client.js with a stand-in `claude` script that records its argument list.

Run: python -m unittest test_chat_edits_enforcement -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import accounts  # noqa: E402
import app  # noqa: E402
import chat_sessions  # noqa: E402
import claude_client  # noqa: E402
import model_stats_client  # noqa: E402

FULL = "Read,Grep,Glob,Edit,Write,Bash"
READ = "Read,Grep,Glob"

# (what is stored on the chat, may a turn write)
CASES = (
    ({}, False),
    ({"edits": False}, False),
    ({"edits": True}, True),
    ({"edits": "true"}, False),
    ({"edits": 1}, False),
    ({"edits_enabled": True}, False),
    ({"edits": True, "readOnly": True}, False),
    ({"edits": True, "profession": "property-forager"}, False),
    ({"edits": True, "profession": "developer"}, True),
)


class _Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name)
        for target, name, kw in ((model_stats_client, "record_call", {}), (accounts, "load", {"return_value": []}),
                                 (accounts, "live_label", {"return_value": None})):
            patcher = mock.patch.object(target, name, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)

    def session(self, provider="claude", **extra):
        session = chat_sessions._new_session([str(self.storage)], None, provider, "opus", None)
        session.update(extra)
        chat_sessions._write_session(self.storage, session)
        return session

    def claude_call(self, session, message="hello"):
        calls = []

        def fake_generate(m, **kwargs):
            calls.append((m, kwargs))
            return {"sessionId": "sess-1", "model": "opus", "response": "ok"}

        with mock.patch.object(claude_client, "generate", side_effect=fake_generate):
            chat_sessions._send_claude(session, message, self.storage)
        self.assertEqual(len(calls), 1)
        return calls[0]

    def local_call(self, session):
        captured = {}

        def fake_stream(**kwargs):
            captured.update(kwargs)
            yield {"type": "final", "response": "ok", "turnsUsed": 1, "forcedSummary": False}

        with mock.patch.object(chat_sessions.local_tool_client, "stream_plan_with_tools", fake_stream):
            "".join(chat_sessions._stream_local(session, "hi"))
        return captured


class TurnToolsTest(_Base):
    def test_the_claude_turn_gets_the_writing_tools_only_when_edits_is_exactly_true(self):
        for stored, writes in CASES:
            with self.subTest(stored=stored):
                _, kwargs = self.claude_call(self.session(**stored))
                self.assertEqual(kwargs["allowed_tools"], FULL if writes else READ)
                self.assertIs(kwargs["read_only"], not writes)

    def test_the_local_turn_gets_allow_write_only_when_edits_is_exactly_true(self):
        for stored, writes in CASES:
            with self.subTest(stored=stored):
                captured = self.local_call(self.session("local", **stored))
                self.assertIs(captured["allow_write"], writes)
                system = captured["messages"][0]["content"]
                self.assertEqual("Edits are off for this chat" in system, not writes)

    def test_the_first_claude_turn_says_read_only_until_edits_is_on(self):
        text, _ = self.claude_call(self.session(roots=["/a", "/b"]))
        self.assertIn("READ-ONLY", text)
        self.assertNotIn("full read/write access", text)
        text, _ = self.claude_call(self.session(roots=["/a", "/b"], edits=True))
        self.assertIn("full read/write access", text)
        self.assertNotIn("READ-ONLY", text)

    def test_a_resumed_claude_session_is_told_once_when_edits_changes(self):
        session = self.session(edits=True)
        self.claude_call(session)
        text, _ = self.claude_call(session, "again")
        self.assertEqual(text, "again")
        session["edits"] = False
        text, kwargs = self.claude_call(session, "third")
        self.assertTrue(text.startswith("Edits are off for this chat"))
        self.assertTrue(text.endswith("third"))
        self.assertEqual(kwargs["resume"], "sess-1")
        self.assertEqual(kwargs["allowed_tools"], READ)
        text, _ = self.claude_call(session, "fourth")
        self.assertEqual(text, "fourth")
        session["edits"] = True
        text, kwargs = self.claude_call(session, "fifth")
        self.assertTrue(text.startswith("Edits were turned on"))
        self.assertEqual(kwargs["allowed_tools"], FULL)

    def test_a_chat_resumed_from_before_this_rule_is_told_that_edits_is_off(self):
        text, _ = self.claude_call(self.session(claudeSessionId="old-1"), "hi")
        self.assertTrue(text.startswith("Edits are off for this chat"))
        text, _ = self.claude_call(self.session(claudeSessionId="old-2", readOnly=True), "hi")
        self.assertEqual(text, "hi")


class ToggleTest(_Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.app.test_client()

    def url(self, session):
        return "/api/chat/" + session["id"] + "/edits"

    def test_a_running_turn_refuses_the_toggle_and_keeps_the_stored_value(self):
        session = self.session(edits=True)
        seen = {}

        def fake_generate(m, **kwargs):
            seen["response"] = self.client.patch(self.url(session), json={"on": False})
            return {"sessionId": "sess-1", "model": "opus", "response": "ok"}

        with mock.patch.object(claude_client, "generate", side_effect=fake_generate):
            list(chat_sessions.stream_message(self.storage, session["id"], "hi"))
        self.assertEqual(seen["response"].status_code, 409)
        self.assertIn("turn is running", seen["response"].get_json()["error"])
        self.assertIs(chat_sessions.get_session(self.storage, session["id"])["edits"], True)
        self.assertEqual(self.client.patch(self.url(session), json={"on": False}).status_code, 200)
        self.assertIs(chat_sessions.get_session(self.storage, session["id"])["edits"], False)

    def test_the_turn_reads_the_chat_and_marks_it_busy_under_the_lock_the_toggle_takes(self):
        session = self.session(edits=True)
        real = chat_sessions._read_session
        busy = []

        def reading(storage, sid):
            busy.append(chat_sessions._busy_lock.locked())
            return real(storage, sid)

        with mock.patch.object(chat_sessions, "_read_session", side_effect=reading), \
             mock.patch.object(claude_client, "generate", return_value={"sessionId": "s", "model": "opus", "response": "ok"}):
            list(chat_sessions.stream_message(self.storage, session["id"], "hi"))
        self.assertIs(busy[0], True)
        self.assertNotIn(session["id"], chat_sessions._busy_sessions)

    def test_a_turn_for_an_ended_or_unknown_chat_leaves_nothing_busy(self):
        session = self.session(status="ended")
        for sid in (session["id"], "chat-unknown"):
            list(chat_sessions.stream_message(self.storage, sid, "hi"))
            self.assertNotIn(sid, chat_sessions._busy_sessions)

    def test_a_read_only_chat_cannot_turn_edits_on_and_shows_off(self):
        session = self.session(readOnly=True)
        got = self.client.patch(self.url(session), json={"on": True})
        self.assertEqual(got.status_code, 403)
        self.assertIn("read-only", got.get_json()["error"])
        self.assertNotIn("edits", chat_sessions.get_session(self.storage, session["id"]))
        self.assertIs(chat_sessions.set_edits(self.storage, session["id"], True)["session"]["edits"], False)
        stale = self.session(readOnly=True, edits=True)
        body = self.client.get(self.url(stale)).get_json()
        self.assertEqual((body["edits"], body["policy"]["mark"]), (False, None))


def _ok_result():
    return mock.Mock(returncode=0, stdout=json.dumps({"response": "ok"}), stderr="")


class EditsMarkMatchesWriteDecision(unittest.TestCase):
    """A new chat's editsMark equals the write decision the server applies to its first reply, for every stored case in CASES."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name)

    def test_edits_mark_matches_write_decision_for_every_stored_case(self):
        for stored, writes in CASES:
            with self.subTest(stored=stored):
                session = chat_sessions._new_session([str(self.storage)], None, "claude", "opus", None)
                session.update(stored)
                self.assertEqual(chat_sessions.edits_mark(session), writes)

    def test_edits_mark_ignores_turn_read_only_flag(self):
        session = chat_sessions._new_session([str(self.storage)], None, "claude", "opus", None)
        session["edits"] = True
        session[chat_sessions.TURN_READ_ONLY_KEY] = True
        self.assertTrue(chat_sessions.edits_mark(session))

    def test_edits_mark_matches_server_gate_for_every_stored_case(self):
        for stored, writes in CASES:
            with self.subTest(stored=stored):
                session = chat_sessions._new_session([str(self.storage)], None, "claude", "opus", None)
                session.update(stored)
                self.assertEqual(chat_sessions.writes_enabled(session), writes)


class ClaudeClientReadOnlyTest(unittest.TestCase):
    def run_env(self, env_extra=None, **kwargs):
        with mock.patch.dict(os.environ, env_extra or {}), \
             mock.patch("claude_client.subprocess.run", return_value=_ok_result()) as run:
            if not (env_extra or {}).get("CLAUDE_CLI_BIN"):
                os.environ.pop("CLAUDE_CLI_BIN", None)
            claude_client.generate("hello", **kwargs)
        return run.call_args.kwargs.get("env")

    def test_a_read_only_call_points_the_child_at_the_wrapper(self):
        env = self.run_env(read_only=True)
        self.assertEqual(env["CLAUDE_CLI_BIN"], str(claude_client.READ_ONLY_CLAUDE_BIN))
        self.assertEqual(env["CHAT_REAL_CLAUDE_BIN"], "claude")
        self.assertTrue(os.access(claude_client.READ_ONLY_CLAUDE_BIN, os.X_OK))

    def test_an_operator_claude_binary_is_kept_behind_the_wrapper(self):
        env = self.run_env({"CLAUDE_CLI_BIN": "/opt/claude"}, read_only=True)
        self.assertEqual(env["CHAT_REAL_CLAUDE_BIN"], "/opt/claude")

    def test_the_account_token_still_reaches_a_read_only_child(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        token = Path(tmp.name) / "token"
        token.write_text("fake-token\n", encoding="utf-8")
        env = self.run_env(read_only=True, token_file=str(token))
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "fake-token")
        self.assertEqual(env["CLAUDE_CLI_BIN"], str(claude_client.READ_ONLY_CLAUDE_BIN))

    def test_a_writing_call_changes_nothing_in_the_environment(self):
        self.assertIsNone(self.run_env())

    def test_the_turn_is_not_run_when_the_core_client_cannot_be_restricted(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        other = Path(tmp.name) / "claude-client.js"
        other.write_text("const CLAUDE_BIN = 'claude';\n", encoding="utf-8")
        for path in (other, Path(tmp.name) / "missing.js"):
            with mock.patch.object(claude_client, "CLAUDE_CLIENT_JS", path), \
                 mock.patch("claude_client.subprocess.run") as run, \
                 self.assertRaises(claude_client.ClaudeClientError):
                claude_client.generate("hello", read_only=True)
            run.assert_not_called()

    @unittest.skipUnless(shutil.which("node") and claude_client.CLAUDE_CLIENT_JS.is_file(), "needs node and the core repo")
    def test_the_real_core_client_starts_claude_with_only_the_read_tools(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        record = Path(tmp.name) / "argv"
        stand_in = Path(tmp.name) / "claude"
        stand_in.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$RECORD\"\ncat > /dev/null\n"
            "echo '{\"type\":\"result\",\"subtype\":\"success\",\"is_error\":false,\"result\":\"ok\",\"session_id\":\"s1\"}'\n",
            encoding="utf-8")
        stand_in.chmod(0o755)
        env = {"CLAUDE_CLI_BIN": str(stand_in), "RECORD": str(record), "CLAUDE_CODE_OAUTH_TOKEN": "fake-token",
               "AGENT_MANAGER_PIPELINE_DIR": tmp.name, "AGENT_MANAGER_REPO_ROOT": tmp.name}
        with mock.patch.dict(os.environ, env):
            result = claude_client.generate("hello", cwd=tmp.name, allowed_tools=READ, max_turns=2,
                                            add_dirs=[tmp.name], resume="s0", read_only=True)
        self.assertEqual(result["response"], "ok")
        argv = record.read_text(encoding="utf-8").split("\n")[:-1]
        self.assertEqual(argv[-3:], ["--tools", READ, "--strict-mcp-config"])
        self.assertIn("--resume", argv)


if __name__ == "__main__":
    unittest.main()
