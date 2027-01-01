import os
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401
import cletus_prompt

FLAG = "CLETUS_PRACTICE_CALLS_LIVE"


def _prompt_with(value=None):
    env = {k: v for k, v in os.environ.items() if k != FLAG}
    if value is not None:
        env[FLAG] = value
    with mock.patch.dict(os.environ, env, clear=True):
        return cletus_prompt.system_message()["content"]


class PracticeCallsFlagOff(unittest.TestCase):
    def setUp(self):
        self.prompt = _prompt_with(None)

    def test_says_coming_soon(self):
        self.assertIn("coming soon", self.prompt)

    def test_states_unlock_rule(self):
        self.assertIn("Dana's first call and follow-up, then Ray's first call", self.prompt)

    def test_suggests_call_sheet(self):
        self.assertIn("call sheet", self.prompt)

    def test_never_says_start_now(self):
        self.assertNotIn("start a practice call now", self.prompt.lower())
        self.assertNotIn("a separate practice-call tool does that", self.prompt)


class PracticeCallsFlagOn(unittest.TestCase):
    def test_keeps_prior_sentence_when_live(self):
        for value in ("1", "true", "YES", "on"):
            prompt = _prompt_with(value)
            self.assertIn("You do not run practice calls (a separate practice-call tool does that).", prompt)
            self.assertNotIn("coming soon", prompt)

    def test_false_value_keeps_stopgap(self):
        prompt = _prompt_with("0")
        self.assertIn("coming soon", prompt)


if __name__ == "__main__":
    unittest.main()
