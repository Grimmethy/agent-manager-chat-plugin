"""Owner-approved write commands on the transcript: command_runs.py, the confirm/deny route, the stream wiring and the model-context note (2026-10-25).

Nothing here runs a command: core's runner is replaced by a fake that returns canned replies.

Run: .venv/bin/python -m unittest test_command_runs -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import command_runs  # noqa: E402
import internal_api_client  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)
import tool_log  # noqa: E402
from test_chat_sessions import _fake_stream, _session  # noqa: E402

SID = "chat-command-test"
ARGV = ["python3", "-m", "inventory", "sales", "email"]
REPO = "/media/model-cache/github/inventory-plugin"


def proposal(pid="cmd-1"):
    return {"proposalId": pid, "repo": REPO, "argv": ARGV, "why": "ingest the newest eBay sale emails"}


def session_with(entry_extra=None):
    entry = {"role": "assistant", "text": "I can ingest them if you confirm."}
    command_runs.record_proposals(entry, [proposal()])
    entry.update(entry_extra or {})
    return {"id": SID, "status": "active", "transcript": [{"role": "user", "text": "ingest"}, entry]}


class RecordProposalsTest(unittest.TestCase):
    def test_accepted_proposals_are_stored_pending_and_junk_is_skipped(self):
        entry = {"role": "assistant", "text": "x"}
        command_runs.record_proposals(entry, [proposal("a"), {"proposalId": ""}, {"proposalId": "b", "argv": "x", "repo": REPO}, None, 5])
        self.assertEqual([p["proposalId"] for p in entry["commandProposals"]], ["a"])
        self.assertEqual((entry["commandProposals"][0]["status"], entry["commandProposals"][0]["decidedAt"]), ("pending", None))
        self.assertEqual(entry["commandProposals"][0]["argv"], ARGV)

    def test_nothing_accepted_leaves_the_entry_alone(self):
        entry = {"role": "assistant", "text": "x"}
        command_runs.record_proposals(entry, [])
        command_runs.record_proposals(entry, None)
        self.assertNotIn("commandProposals", entry)


class DecideTest(unittest.TestCase):
    def test_confirm_and_deny_persist_the_status_and_time(self):
        s = session_with()
        p = command_runs.decide(s, "cmd-1", "confirm", now="2026-10-25T10:00:00+00:00")
        self.assertEqual((p["status"], p["decidedAt"]), ("confirmed", "2026-10-25T10:00:00+00:00"))
        s2 = session_with()
        self.assertEqual(command_runs.decide(s2, "cmd-1", "deny")["status"], "denied")
        self.assertTrue(s2["transcript"][1]["commandProposals"][0]["decidedAt"])

    def test_a_decided_proposal_cannot_be_decided_again_and_unknown_ones_and_actions_are_refused(self):
        s = session_with()
        command_runs.decide(s, "cmd-1", "confirm")
        with self.assertRaisesRegex(ValueError, "already confirmed"):
            command_runs.decide(s, "cmd-1", "confirm")
        with self.assertRaisesRegex(ValueError, "already confirmed"):
            command_runs.decide(s, "cmd-1", "deny")
        with self.assertRaises(LookupError):
            command_runs.decide(s, "nope", "confirm")
        with self.assertRaisesRegex(ValueError, "confirm or deny"):
            command_runs.decide(session_with(), "cmd-1", "run")


class RecordExecutionTest(unittest.TestCase):
    def confirmed(self):
        s = session_with()
        command_runs.decide(s, "cmd-1", "confirm", now="2026-10-25T10:00:00+00:00")
        return s

    def test_a_run_is_stored_scrubbed_and_clipped_and_marks_the_proposal_ran(self):
        s = self.confirmed()
        row = command_runs.record_execution(s, "cmd-1", {
            "ok": True, "exitCode": 0, "durationMs": 1234,
            "stdout": "ingested 2 sales\napi_key=deadbeef Authorization: Bearer abc123\n" + "x" * 9000, "stderr": "password=hunter2",
        })
        entry = s["transcript"][1]
        self.assertEqual(entry["commandExecutions"], [row])
        self.assertEqual((row["exitCode"], row["ok"], row["durationMs"], row["confirmedAt"]), (0, True, 1234, "2026-10-25T10:00:00+00:00"))
        self.assertEqual(entry["commandProposals"][0]["status"], "ran")
        blob = row["stdout"] + row["stderr"]
        for secret in ("deadbeef", "abc123", "hunter2"):
            self.assertNotIn(secret, blob)
        self.assertIn("[hidden]", blob)
        self.assertLessEqual(len(row["stdout"]), tool_log.OUTPUT_MAX)
        self.assertTrue(row["stdout"].endswith("…"))

    def test_a_failing_run_keeps_its_exit_code_and_stderr(self):
        s = self.confirmed()
        row = command_runs.record_execution(s, "cmd-1", {"ok": False, "exitCode": 3, "stdout": "", "stderr": "boom", "durationMs": 5})
        self.assertEqual((row["ok"], row["exitCode"], row["stderr"]), (False, 3, "boom"))
        self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], "ran")

    def test_a_refusal_or_a_bad_reply_is_stored_as_not_run_and_the_proposal_stays_confirmed(self):
        s = self.confirmed()
        row = command_runs.record_execution(s, "cmd-1", {"ok": False, "refused": "this exact command is not on the allowlist for that repo"})
        self.assertEqual((row["ok"], row["exitCode"]), (False, None))
        self.assertIn("not on the allowlist", row["stderr"])
        self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], "confirmed")
        row2 = command_runs.record_execution(s, "cmd-1", None)
        self.assertIn("no usable reply", row2["stderr"])
        with self.assertRaises(LookupError):
            command_runs.record_execution(s, "nope", {})


class ContextNoteTest(unittest.TestCase):
    def test_each_state_reads_plainly_for_the_model(self):
        s = session_with()
        entry = s["transcript"][1]
        self.assertIn("awaiting the owner's confirmation (not run)", command_runs.context_note(entry))
        command_runs.decide(s, "cmd-1", "deny")
        self.assertIn("owner denied the proposed command (not run)", command_runs.context_note(entry))
        s = session_with()
        entry = s["transcript"][1]
        command_runs.decide(s, "cmd-1", "confirm")
        self.assertIn("has not reported back yet", command_runs.context_note(entry))
        command_runs.record_execution(s, "cmd-1", {"ok": True, "exitCode": 0, "stdout": "ingested 2 sales", "stderr": ""})
        note = command_runs.context_note(entry)
        self.assertIn("Command run with the owner's approval: python3 -m inventory sales email -> exit 0; output: ingested 2 sales", note)

    def test_an_entry_without_proposals_adds_nothing(self):
        self.assertEqual(command_runs.context_note({"role": "assistant", "text": "x"}), "")

    def test_the_replayed_transcript_carries_the_note_after_the_assistant_text(self):
        s = session_with()
        s.update({"provider": "local", "repoRoot": "/x", "roots": ["/x"]})
        command_runs.decide(s, "cmd-1", "confirm")
        command_runs.record_execution(s, "cmd-1", {"ok": True, "exitCode": 0, "stdout": "ingested 2 sales", "stderr": ""})
        messages = chat_sessions._build_local_messages(s, "how did it go?")
        assistant = [m for m in messages if m["role"] == "assistant"][0]["content"]
        self.assertTrue(assistant.startswith("I can ingest them if you confirm."))
        self.assertIn("exit 0; output: ingested 2 sales", assistant)


class StreamStoresProposalsTest(unittest.TestCase):
    def test_a_final_event_with_commandProposals_lands_pending_on_the_assistant_entry(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(chat_sessions.model_stats_client, "record_call"):
            storage = Path(tmp)
            session = _session()
            session["provider"], session["status"] = "local", "active"
            chat_sessions._write_sessions(storage, {session["id"]: session})
            events = [{"type": "chunk", "text": "Waiting for you."}, {"type": "final", "response": "Waiting for you.", "turnsUsed": 2, "commandProposals": [proposal()]}]
            with mock.patch.object(chat_sessions.local_tool_client, "stream_plan_with_tools", _fake_stream(events)):
                list(chat_sessions.stream_message(storage, session["id"], "ingest the sales"))
            entry = chat_sessions.get_session(storage, session["id"])["transcript"][-1]
            self.assertEqual([(p["proposalId"], p["status"]) for p in entry["commandProposals"]], [("cmd-1", "pending")])
            events[1].pop("commandProposals")
            with mock.patch.object(chat_sessions.local_tool_client, "stream_plan_with_tools", _fake_stream(events)):
                list(chat_sessions.stream_message(storage, session["id"], "again"))
            self.assertNotIn("commandProposals", chat_sessions.get_session(storage, session["id"])["transcript"][-1])


class CommandRouteTest(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.app.test_client()
        base = _session()
        base.update({"id": SID, "provider": "local", "status": "active"})
        base["transcript"] = session_with()["transcript"]
        chat_sessions._write_sessions(self.storage, {SID: base})

    def post(self, pid, action, sid=SID, digest=None):
        if digest is None:
            found = command_runs.find_proposal(chat_sessions.get_session(self.storage, sid) or {"transcript": []}, pid)[1]
            digest = found["digest"] if found else ""
        return self.client.post(f"/api/chat/{sid}/command/{pid}/{action}", json={"digest": digest})

    def stored_entry(self):
        return chat_sessions.get_session(self.storage, SID)["transcript"][1]

    def test_a_confirm_with_the_current_digest_runs_once_and_a_second_confirm_answers_409(self):
        with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0, "stdout": "", "stderr": "", "durationMs": 1}) as run:
            self.assertEqual(self.post("cmd-1", "confirm").status_code, 200)
            self.assertEqual(self.post("cmd-1", "confirm").status_code, 409)
        self.assertEqual(run.call_count, 1)

    def test_a_press_without_the_current_digest_is_refused_and_nothing_decides_or_runs(self):
        with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0}) as run:
            for action in ("confirm", "deny"):
                missing = self.client.post(f"/api/chat/{SID}/command/cmd-1/{action}")
                old = self.post("cmd-1", action, digest="0" * 64)
                self.assertEqual((missing.status_code, old.status_code), (409, 409))
        self.assertEqual(run.call_count, 0)
        self.assertEqual(self.stored_entry()["commandProposals"][0]["status"], "pending")

    def test_a_reload_keeps_a_pending_proposal_pending_and_ends_it_when_the_session_ended(self):
        self.assertEqual(chat_sessions.get_session(self.storage, SID)["transcript"][1]["commandProposals"][0]["status"], "pending")
        session = chat_sessions.get_session(self.storage, SID)
        session["status"] = "ended"
        chat_sessions._write_sessions(self.storage, {SID: session})
        self.assertEqual(chat_sessions.get_session(self.storage, SID)["transcript"][1]["commandProposals"][0]["status"], "ended")

    def change(self, **fields):
        session = chat_sessions._read_session(self.storage, SID)
        proposal = session["transcript"][1]["commandProposals"][0]
        for key, value in fields.items():
            proposal.pop(key) if value is None else proposal.update({key: value})
        chat_sessions._write_sessions(self.storage, {SID: session})
        return proposal

    def test_a_command_changed_after_it_was_shown_is_refused_although_its_stored_digest_is_the_old_one(self):
        seen = self.change(argv=["rm", "other"])["digest"]
        with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0}) as run:
            answer = self.post("cmd-1", "confirm", digest=seen)
        self.assertEqual((answer.status_code, run.call_count), (409, 0))
        self.assertIn("reload and read it again", answer.get_json()["description"])  # JSON, or the pane can only say "HTTP 409"

    def test_a_body_that_is_not_an_object_is_refused(self):
        self.assertEqual(self.client.post(f"/api/chat/{SID}/command/cmd-1/confirm", json="x").status_code, 409)

    def test_a_proposal_from_before_digests_gets_one_when_the_chat_is_loaded_and_can_be_confirmed(self):
        self.change(digest=None)
        with mock.patch.object(chat_sessions, "_write_session") as write:
            digest = self.stored_entry()["commandProposals"][0]["digest"]
        write.assert_not_called()  # an open chat is only read
        with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0}):
            self.assertEqual(self.post("cmd-1", "confirm", digest=digest).status_code, 200)

    def test_an_ended_chat_is_settled_on_disk_but_not_while_it_is_held_and_a_full_disk_still_shows_it(self):
        session = chat_sessions._read_session(self.storage, SID)
        session["status"] = "ended"
        chat_sessions._write_sessions(self.storage, {SID: session})
        status = lambda s: s["transcript"][1]["commandProposals"][0]["status"]
        with chat_sessions.hold_session(self.storage, SID):
            chat_sessions.get_session(self.storage, SID)
            self.assertEqual(status(chat_sessions._read_session(self.storage, SID)), "pending")
        with mock.patch.object(chat_sessions, "_write_session", side_effect=PermissionError("no")):
            self.assertEqual(status(chat_sessions.get_session(self.storage, SID)), "ended")
        chat_sessions.get_session(self.storage, SID)
        self.assertEqual(status(chat_sessions._read_session(self.storage, SID)), "ended")

    def test_a_press_while_a_reply_is_running_changes_nothing_and_works_afterwards(self):
        codes = []

        def fake_stream(session, message, result_box=None, context=""):
            yield "a"
            codes.append(self.post("cmd-1", "confirm").status_code)
            yield "b"

        with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0}) as run:
            with mock.patch.object(chat_sessions, "_stream_local", side_effect=fake_stream):
                list(chat_sessions.stream_message(self.storage, SID, "hi"))
            self.assertEqual((codes, run.call_count, self.stored_entry()["commandProposals"][0]["status"]), ([409], 0, "pending"))
            self.assertEqual(self.post("cmd-1", "confirm").status_code, 200)
        self.assertEqual(self.stored_entry()["commandProposals"][0]["status"], "ran")

    def test_no_reply_can_start_while_the_command_runs_and_the_chat_is_free_afterwards(self):
        seen = []

        def fake_run(*args, **kwargs):
            with self.assertRaises(chat_sessions.ChatBusyError):
                list(chat_sessions.stream_message(self.storage, SID, "hi"))
            seen.append(1)
            return {"ok": True, "exitCode": 0}

        with mock.patch.object(internal_api_client, "run_command", side_effect=fake_run):
            self.assertEqual(self.post("cmd-1", "confirm").status_code, 200)
        self.assertEqual(seen, [1])
        self.assertFalse(chat_sessions.is_busy(SID))
        self.assertEqual(self.post("cmd-9", "confirm").status_code, 404)
        self.assertFalse(chat_sessions.is_busy(SID))

    def test_letting_go_of_the_chat_tells_the_turn_listeners_and_a_busy_refusal_does_not(self):
        told = []
        with mock.patch.object(chat_sessions, "turn_listeners", [lambda storage, sid: told.append((sid, chat_sessions.is_busy(sid)))]):
            with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0}):
                self.assertEqual(self.post("cmd-1", "confirm").status_code, 200)
            self.assertEqual(told, [(SID, False)])
            with mock.patch.object(chat_sessions, "_busy_sessions", {SID}):
                refused = self.post("cmd-1", "confirm")
        self.assertEqual((refused.status_code, len(told)), (409, 1))
        self.assertIn("busy", refused.get_json()["description"])

    def test_a_summary_that_was_being_written_does_not_undo_a_decision(self):
        session = chat_sessions.get_session(self.storage, SID)
        session["transcript"] += [{"role": "user", "text": "x"} for _ in range(60)]
        chat_sessions._write_session(self.storage, session)

        def summarizer(text):
            self.assertEqual(self.post("cmd-1", "deny").status_code, 200)
            return "short"

        with mock.patch.object(chat_sessions.handoff, "needs_summary", return_value=True):
            chat_sessions.summarize_older(self.storage, SID, summarizer)
        self.assertEqual(self.stored_entry()["commandProposals"][0]["status"], "denied")
        self.assertEqual(chat_sessions.get_session(self.storage, SID)["summary"]["text"], "short")

    def test_two_presses_at_the_same_moment_run_the_command_once(self):
        import threading
        import time
        real, codes, runs = chat_sessions.get_session, [], []

        def slow_get(*args, **kwargs):
            found = real(*args, **kwargs)
            time.sleep(0.2)
            return found

        def fake_run(*args, **kwargs):
            runs.append(1)
            return {"ok": True, "exitCode": 0, "stdout": "", "stderr": "", "durationMs": 1}

        digest = self.stored_entry()["commandProposals"][0]["digest"]

        def press():
            codes.append(app.app.test_client().post(f"/api/chat/{SID}/command/cmd-1/confirm", json={"digest": digest}).status_code)

        with mock.patch.object(chat_sessions, "get_session", side_effect=slow_get), \
                mock.patch.object(internal_api_client, "run_command", side_effect=fake_run):
            presses = [threading.Thread(target=press) for _ in range(2)]
            for p in presses:
                p.start()
            for p in presses:
                p.join(20)
        self.assertEqual((sorted(codes), len(runs)), ([200, 409], 1))

    def test_confirm_persists_the_decision_before_running_then_stores_the_result(self):
        seen = {}

        def fake_run(argv, repo, proposal_id, confirmed_at, session_id=None):
            on_disk = chat_sessions.get_session(self.storage, SID)["transcript"][1]["commandProposals"][0]
            seen.update(args=(argv, repo, proposal_id, confirmed_at, session_id), status_on_disk=on_disk["status"])
            return {"ok": True, "exitCode": 0, "stdout": "ingested 2 sales", "stderr": "", "durationMs": 40}

        with mock.patch.object(internal_api_client, "run_command", side_effect=fake_run):
            reply = self.post("cmd-1", "confirm")
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(seen["status_on_disk"], "confirmed", "the confirmation was already stored when the runner was called")
        argv, repo, pid, confirmed_at, sid = seen["args"]
        self.assertEqual((argv, repo, pid, sid), (ARGV, REPO, "cmd-1", SID))
        self.assertTrue(confirmed_at)
        entry = self.stored_entry()
        self.assertEqual(entry["commandProposals"][0]["status"], "ran")
        self.assertEqual(entry["commandExecutions"][0]["stdout"], "ingested 2 sales")
        self.assertEqual(reply.get_json()["session"]["transcript"][1]["commandExecutions"][0]["exitCode"], 0)

    def test_deny_never_calls_the_runner(self):
        with mock.patch.object(internal_api_client, "run_command") as run:
            reply = self.post("cmd-1", "deny")
        self.assertEqual(reply.status_code, 200)
        run.assert_not_called()
        self.assertEqual(self.stored_entry()["commandProposals"][0]["status"], "denied")
        self.assertNotIn("commandExecutions", self.stored_entry())

    def test_a_second_click_is_409_and_runs_nothing_twice(self):
        with mock.patch.object(internal_api_client, "run_command", return_value={"ok": True, "exitCode": 0, "stdout": "", "stderr": ""}) as run:
            self.assertEqual(self.post("cmd-1", "confirm").status_code, 200)
            self.assertEqual(self.post("cmd-1", "confirm").status_code, 409)
            self.assertEqual(self.post("cmd-1", "deny").status_code, 409)
        self.assertEqual(run.call_count, 1)

    def test_unknown_proposal_session_and_action_are_refused(self):
        with mock.patch.object(internal_api_client, "run_command") as run:
            self.assertEqual(self.post("nope", "confirm").status_code, 404)
            self.assertEqual(self.post("cmd-1", "confirm", sid="no-such-session").status_code, 404)
            self.assertEqual(self.post("cmd-1", "run").status_code, 400)
        run.assert_not_called()
        self.assertEqual(self.stored_entry()["commandProposals"][0]["status"], "pending")

    def test_a_core_refusal_or_an_unreachable_core_is_stored_and_the_proposal_stays_confirmed(self):
        with mock.patch.object(internal_api_client, "run_command", side_effect=internal_api_client.InternalApiError("core is down")):
            reply = self.post("cmd-1", "confirm")
        self.assertEqual(reply.status_code, 200)
        entry = self.stored_entry()
        self.assertEqual(entry["commandProposals"][0]["status"], "confirmed")
        self.assertIn("core is down", entry["commandExecutions"][0]["stderr"])
        self.assertIsNone(entry["commandExecutions"][0]["exitCode"])


class RunCommandClientTest(unittest.TestCase):
    def test_it_posts_the_contract_body_with_the_internal_token_and_returns_the_reply(self):
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {"ok": True, "exitCode": 0}
        with mock.patch.dict("os.environ", {"AGENT_MANAGER_INTERNAL_TOKEN": "tok"}), mock.patch.object(internal_api_client.requests, "request", return_value=reply) as post:
            out = internal_api_client.run_command(ARGV, REPO, "cmd-1", "2026-10-25T10:00:00+00:00", "s-1")
        self.assertEqual(out, {"ok": True, "exitCode": 0})
        args, kwargs = post.call_args
        self.assertEqual(args[0], "POST")
        self.assertTrue(args[1].endswith("/api/internal/chat/run-command"))
        self.assertEqual(kwargs["json"], {"argv": ARGV, "repo": REPO, "proposalId": "cmd-1", "confirmedAt": "2026-10-25T10:00:00+00:00", "sessionId": "s-1"})
        self.assertEqual(kwargs["headers"]["X-Internal-Token"], "tok")

    def test_a_transport_error_raises_internal_api_error(self):
        with mock.patch.dict("os.environ", {"AGENT_MANAGER_INTERNAL_TOKEN": "tok"}), mock.patch.object(internal_api_client.requests, "request", side_effect=internal_api_client.requests.ConnectionError("down")):
            with self.assertRaises(internal_api_client.InternalApiError):
                internal_api_client.run_command(ARGV, REPO, "cmd-1", "t")


OWNER = "111"
NOW = "2026-12-29T10:00:00+00:00"


class KindAndDigestTest(unittest.TestCase):
    def test_an_unknown_or_missing_kind_is_stored_as_money_with_its_digest(self):
        entry = {"role": "assistant", "text": "x"}
        command_runs.record_proposals(entry, [dict(proposal("a"), kind="weird"), proposal("b")])
        for p in entry["commandProposals"]:
            self.assertEqual(p["kind"], "money")
            self.assertEqual(p["digest"], command_runs.compute_digest("money", REPO, ARGV, p["why"]))

    def test_a_known_kind_is_kept(self):
        entry = {"role": "assistant", "text": "x"}
        command_runs.record_proposals(entry, [dict(proposal("a"), kind="delete")])
        self.assertEqual(entry["commandProposals"][0]["kind"], "delete")

    def test_the_digest_changes_with_kind_argv_or_why(self):
        base = command_runs.compute_digest("money", REPO, ARGV, "w")
        self.assertNotEqual(base, command_runs.compute_digest("public", REPO, ARGV, "w"))
        self.assertNotEqual(base, command_runs.compute_digest("money", REPO, ARGV + ["x"], "w"))
        self.assertNotEqual(base, command_runs.compute_digest("money", REPO, ARGV, "v"))
        self.assertEqual(base, command_runs.compute_digest("money", REPO, list(ARGV), "w"))


class OwnerDecideTest(unittest.TestCase):
    def digest(self, s):
        return s["transcript"][1]["commandProposals"][0]["digest"]

    def attempts(self, s):
        return s["transcript"][1].get("commandAttempts", [])

    def status(self, s):
        return s["transcript"][1]["commandProposals"][0]["status"]

    def test_another_account_changes_nothing_and_is_recorded(self):
        s = session_with()
        with self.assertRaises(PermissionError):
            command_runs.owner_decide(s, "cmd-1", "confirm", "222", OWNER, self.digest(s), now=NOW)
        self.assertEqual(self.status(s), "pending")
        self.assertEqual(self.attempts(s), [{"time": NOW, "proposalId": "cmd-1", "accountId": "222", "action": "confirm", "reason": "this account is not the owner"}])

    def test_no_account_and_no_owner_is_refused(self):
        s = session_with()
        with self.assertRaises(PermissionError):
            command_runs.owner_decide(s, "cmd-1", "confirm", None, None, self.digest(s))
        self.assertEqual(self.status(s), "pending")

    def test_a_proposal_without_a_digest_cannot_be_confirmed_with_no_digest(self):
        s = session_with()
        s["transcript"][1]["commandProposals"][0].pop("digest")
        with self.assertRaises(PermissionError):
            command_runs.owner_decide(s, "cmd-1", "confirm", OWNER, OWNER, None)
        self.assertEqual(self.status(s), "pending")

    def test_a_command_changed_after_it_was_shown_is_refused(self):
        s = session_with()
        shown = self.digest(s)
        s["transcript"][1]["commandProposals"][0]["argv"].append("--other")
        with self.assertRaises(PermissionError):
            command_runs.owner_decide(s, "cmd-1", "confirm", OWNER, OWNER, shown)
        self.assertEqual(self.status(s), "pending")

    def test_the_digest_tells_repos_and_argument_borders_apart(self):
        d = command_runs.compute_digest
        self.assertNotEqual(d("money", "/a", ["x"], "w"), d("money", "/b", ["x"], "w"))
        self.assertNotEqual(d("money", "/a", ["x y"], "w"), d("money", "/a", ["x", "y"], "w"))

    def test_only_a_pending_proposal_can_be_replaced_and_the_kind_is_kept(self):
        for status in ("confirmed", "denied", "ran", "ended"):
            s = session_with()
            s["transcript"][1]["commandProposals"][0]["status"] = status
            with self.assertRaises(ValueError):
                command_runs.replace_proposal(s, "cmd-1", "cmd-9", ["x"], "why")
            self.assertEqual(self.status(s), status)
        s = session_with()
        s["transcript"][1]["commandProposals"][0]["kind"] = "delete"
        self.assertEqual(command_runs.replace_proposal(s, "cmd-1", "cmd-9", ["x"], "why")["kind"], "delete")

    def test_no_owner_configured_refuses_every_press(self):
        s = session_with()
        with self.assertRaises(PermissionError):
            command_runs.owner_decide(s, "cmd-1", "confirm", "111", "", self.digest(s), now=NOW)
        self.assertEqual(self.status(s), "pending")
        self.assertEqual(len(self.attempts(s)), 1)

    def test_an_old_digest_changes_nothing(self):
        s = session_with()
        with self.assertRaises(PermissionError):
            command_runs.owner_decide(s, "cmd-1", "deny", OWNER, OWNER, "0" * 64, now=NOW)
        self.assertEqual(self.status(s), "pending")
        self.assertEqual(self.attempts(s)[0]["reason"], "the proposal changed since it was shown")

    def test_the_owner_with_the_current_digest_decides_once_and_a_second_press_is_refused(self):
        s = session_with()
        p = command_runs.owner_decide(s, "cmd-1", "confirm", OWNER, OWNER, self.digest(s), now=NOW)
        self.assertEqual((p["status"], p["decidedAt"]), ("confirmed", NOW))
        with self.assertRaisesRegex(ValueError, "already confirmed"):
            command_runs.owner_decide(s, "cmd-1", "deny", OWNER, OWNER, self.digest(s), now=NOW)
        self.assertEqual(self.status(s), "confirmed")
        self.assertEqual(self.attempts(s), [])

    def test_a_bad_action_or_an_unknown_proposal_is_refused(self):
        s = session_with()
        with self.assertRaisesRegex(ValueError, "confirm or deny"):
            command_runs.owner_decide(s, "cmd-1", "run", OWNER, OWNER, self.digest(s))
        with self.assertRaises(LookupError):
            command_runs.owner_decide(s, "nope", "confirm", OWNER, OWNER, self.digest(s))


class RecordExecutionGateTest(unittest.TestCase):
    REPLY = {"ok": True, "exitCode": 0, "stdout": "done", "stderr": ""}

    def test_a_pending_denied_or_ended_proposal_is_refused_and_not_marked_ran(self):
        pending = session_with()
        denied = session_with()
        command_runs.decide(denied, "cmd-1", "deny")
        ended = session_with()
        command_runs.reconcile_on_load(ended, session_ended=True)
        for s, status in ((pending, "pending"), (denied, "denied"), (ended, "ended")):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, status):
                command_runs.record_execution(s, "cmd-1", self.REPLY)
            self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], status)
            self.assertNotIn("commandExecutions", s["transcript"][1])

    def test_a_confirmed_proposal_still_runs(self):
        s = session_with()
        command_runs.decide(s, "cmd-1", "confirm")
        command_runs.record_execution(s, "cmd-1", self.REPLY)
        self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], "ran")


class ReconcileAndReplaceTest(unittest.TestCase):
    def test_reconcile_ends_pending_only_when_the_session_ended(self):
        s = session_with()
        command_runs.reconcile_on_load(s)
        self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], "pending")
        command_runs.reconcile_on_load(s, session_ended=True)
        self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], "ended")

    def test_reconcile_leaves_a_decided_proposal_alone(self):
        s = session_with()
        command_runs.decide(s, "cmd-1", "confirm")
        command_runs.reconcile_on_load(s, session_ended=True)
        self.assertEqual(s["transcript"][1]["commandProposals"][0]["status"], "confirmed")

    def test_replace_ends_the_old_one_and_the_new_one_is_pending_with_another_digest(self):
        s = session_with()
        old_digest = s["transcript"][1]["commandProposals"][0]["digest"]
        new = command_runs.replace_proposal(s, "cmd-1", "cmd-2", ARGV + ["--since", "1d"], "a changed why")
        old, stored_new = s["transcript"][1]["commandProposals"]
        self.assertEqual(old["status"], "ended")
        self.assertEqual((new["status"], new["proposalId"]), ("pending", "cmd-2"))
        self.assertIs(stored_new, new)
        self.assertNotEqual(new["digest"], old_digest)
        self.assertEqual(new["digest"], command_runs.compute_digest(new["kind"], REPO, new["argv"], new["why"]))
        self.assertEqual(new["kind"], old["kind"])

    def test_replace_refuses_an_unknown_old_id_and_a_reused_new_id(self):
        s = session_with()
        with self.assertRaises(LookupError):
            command_runs.replace_proposal(s, "nope", "cmd-2", ARGV, "w")
        with self.assertRaises(ValueError):
            command_runs.replace_proposal(s, "cmd-1", "cmd-1", ARGV, "w")

    def test_an_ended_proposal_reads_plainly_for_the_model(self):
        s = session_with()
        command_runs.reconcile_on_load(s, session_ended=True)
        self.assertIn("ended without a decision and was not run", command_runs.context_note(s["transcript"][1]))


if __name__ == "__main__":
    unittest.main()
