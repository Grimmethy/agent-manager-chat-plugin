"""Pins the LocalToolClientError alias in local_tool_client.py to internal_api_client.InternalApiError.

No network: stream_local_turn is replaced wholesale. app.py is deliberately NOT imported here,
because importing it runs the state-dir mkdir/chmod at module level.

Run: python3 -m unittest tests/test_local_tool_client_alias.py -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import internal_api_client as iac  # noqa: E402
import local_tool_client as ltc  # noqa: E402


class LocalToolClientAliasTest(unittest.TestCase):
    def test_alias_is_the_same_class(self):
        self.assertIs(ltc.LocalToolClientError, iac.InternalApiError)

    def test_stream_plan_with_tools_propagates_and_is_caught(self):
        def failing_stream_local_turn(**kwargs):
            raise iac.InternalApiError("dashboard down")

        with mock.patch.object(ltc, "stream_local_turn", failing_stream_local_turn):
            with self.assertRaises(ltc.LocalToolClientError) as cm:
                list(ltc.stream_plan_with_tools(prompt="hi"))
        self.assertIn("dashboard down", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
