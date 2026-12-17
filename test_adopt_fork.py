"""Tests for adopt_fork.plan_fork (pure; no process, file or network).

Run: python -m unittest test_adopt_fork -v
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import adopt_fork  # noqa: E402

LISTED = [{"id": "src-1", "host": "host-a", "status": "busy"}, {"id": "src-2", "host": "host-b", "status": "idle"}]


class PlanTest(unittest.TestCase):
    def test_a_listed_session_forks_into_a_new_id_and_the_source_is_never_touched(self):
        plan = adopt_fork.plan_fork("src-1", "host-a", LISTED, "chat-new", "developer")
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["new_session_id"], "chat-new")
        self.assertEqual(plan["resume_from"], "src-1")
        self.assertEqual(plan["args"], ["--resume", "src-1", "--fork-session"])
        self.assertEqual(plan["source"], {"id": "src-1", "host": "host-a"})
        self.assertEqual(plan["profession"], "developer")
        self.assertIs(plan["copy_of_source"], False)
        self.assertIs(plan["touches_source"], False)

    def test_the_plan_names_no_signal_and_no_input_to_the_source(self):
        text = json.dumps(adopt_fork.plan_fork("src-1", "host-a", LISTED, "chat-new")).lower()
        for word in ("kill", "signal", "terminate", "keystroke", "stdin", "send-keys"):
            self.assertNotIn(word, text)

    def test_the_same_id_on_another_host_is_not_the_listed_session(self):
        r = adopt_fork.plan_fork("src-1", "host-b", LISTED, "chat-new")
        self.assertEqual((r["ok"], r["refusal"]), (False, "not-listed"))

    def test_a_session_that_is_not_listed_is_refused_with_text_for_the_row(self):
        r = adopt_fork.plan_fork("ghost", "host-a", LISTED, "chat-new")
        self.assertEqual((r["ok"], r["refusal"]), (False, "not-listed"))
        self.assertIn("not in the list", r["text"])
        self.assertIn("unchanged", r["text"])

    def test_an_empty_or_malformed_list_refuses_everything(self):
        for listed in ([], None, "x", [None, 5, {"id": "src-1"}]):
            self.assertEqual(adopt_fork.plan_fork("src-1", "host-a", listed, "chat-new")["refusal"], "not-listed", listed)

    def test_bad_ids_hosts_and_professions_are_refused_before_the_list_is_read(self):
        cases = [(("../x", "host-a", "n"), "bad-source-id"), (("", "host-a", "n"), "bad-source-id"), ((None, "host-a", "n"), "bad-source-id"),
                 (("src-1", "", "n"), "bad-host"), (("src-1", None, "n"), "bad-host"),
                 (("src-1", "host-a", "a/b"), "bad-new-id"), (("src-1", "host-a", None), "bad-new-id"),
                 (("src-1", "host-a", "src-1"), "same-id")]
        for args, code in cases:
            self.assertEqual(adopt_fork.plan_fork(args[0], args[1], LISTED, args[2])["refusal"], code, args)
        self.assertEqual(adopt_fork.plan_fork("src-1", "host-a", LISTED, "n", "a b")["refusal"], "bad-profession")

    def test_the_listed_rows_are_not_changed(self):
        before = json.dumps(LISTED)
        adopt_fork.plan_fork("src-1", "host-a", LISTED, "chat-new")
        adopt_fork.plan_fork("ghost", "host-a", LISTED, "chat-new")
        self.assertEqual(json.dumps(LISTED), before)


if __name__ == "__main__":
    unittest.main()
