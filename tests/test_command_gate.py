"""FF-4: money, outward and permanent-delete proposals need the dashboard Confirm; merges need only the Discord button."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import action_kinds  # noqa: E402
import command_runs  # noqa: E402

ARGV = ["git", "status"]
REPO = "agent-manager-chat-plugin-am"


def session_with(kind, proposal_id="p-1"):
    entry = {"role": "assistant", "text": "ok"}
    command_runs.record_proposals(entry, [{"proposalId": proposal_id, "repo": REPO, "argv": ARGV, "why": "test", "kind": kind}])
    return {"transcript": [entry]}


def confirm_as_route_does(session, proposal_id, source, run_command):
    """Mirrors routes/chat.py: decide, then run only when command_runs.may_run says so."""
    proposal = command_runs.decide(session, proposal_id, "confirm", source=source)
    if command_runs.may_run(proposal):
        run_command(proposal["argv"], proposal["repo"], proposal_id, proposal["decidedAt"])
    return proposal


class ClassifyTests(unittest.TestCase):
    def test_unlisted_kind_is_dangerous(self):
        self.assertEqual(action_kinds.classify("unknown_kind_xyz"), "dashboard")
        self.assertTrue(action_kinds.is_dangerous("unknown_kind_xyz"))

    def test_missing_kind_is_dangerous(self):
        self.assertTrue(action_kinds.is_dangerous(None))

    def test_money_outward_permanent_delete_are_dangerous(self):
        for kind in ("money", "outward", "permanent_delete"):
            self.assertTrue(action_kinds.is_dangerous(kind), kind)

    def test_merge_is_discord_only(self):
        self.assertEqual(action_kinds.classify("merge"), "discord")
        self.assertFalse(action_kinds.is_dangerous("merge"))


class DashboardGateTests(unittest.TestCase):
    def test_dangerous_kinds_confirmed_only_from_discord_do_not_run(self):
        for kind in ("money", "outward", "permanent_delete", "unknown_kind_xyz"):
            with self.subTest(kind=kind):
                session = session_with(kind)
                run_command = mock.Mock()
                proposal = confirm_as_route_does(session, "p-1", "discord", run_command)
                run_command.assert_not_called()
                self.assertEqual(proposal["status"], "pending_dashboard")
                self.assertIsNone(proposal["decidedAt"])

    def test_dashboard_confirm_after_discord_order_runs(self):
        session = session_with("money")
        command_runs.decide(session, "p-1", "confirm", source="discord")
        run_command = mock.Mock()
        proposal = confirm_as_route_does(session, "p-1", "dashboard", run_command)
        run_command.assert_called_once()
        self.assertEqual(proposal["status"], "confirmed")
        self.assertTrue(proposal["dashboardConfirmedAt"])

    def test_merge_confirmed_from_discord_runs_without_dashboard(self):
        session = session_with("merge")
        run_command = mock.Mock()
        proposal = confirm_as_route_does(session, "p-1", "discord", run_command)
        run_command.assert_called_once()
        self.assertEqual(proposal["status"], "confirmed")

    def test_pending_dashboard_cannot_be_confirmed_twice_from_discord(self):
        session = session_with("money")
        command_runs.decide(session, "p-1", "confirm", source="discord")
        with self.assertRaises(ValueError):
            command_runs.decide(session, "p-1", "confirm", source="discord")

    def test_unknown_source_is_refused(self):
        session = session_with("money")
        with self.assertRaises(ValueError):
            command_runs.decide(session, "p-1", "confirm", source="email")

    def test_context_note_says_waiting_for_dashboard(self):
        session = session_with("money")
        command_runs.decide(session, "p-1", "confirm", source="discord")
        note = command_runs.context_note(session["transcript"][0])
        self.assertIn("waiting for the owner's dashboard confirm", note)
        self.assertNotIn("confirmed the proposed command", note)


if __name__ == "__main__":
    unittest.main()
