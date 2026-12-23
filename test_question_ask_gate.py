"""question_ask.send() refuses while a chat is cut off from its manager. Every test uses fakes and a temporary folder.

Run: python3 -m unittest test_question_ask_gate -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import internal_api_client  # noqa: E402
import question_ask  # noqa: E402
import question_link  # noqa: E402


class FakeResponse:
    def json(self):
        return {"id": 7, "holder": "dev-manager"}


class GateTests(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def fake_request(method, url, **kwargs):
            self.calls.append((method, url))
            return FakeResponse()

        patcher = mock.patch.object(internal_api_client, "_request", side_effect=fake_request)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_cut_off_chat_raises_and_posts_nothing(self):
        with mock.patch("manager_link.connected", return_value=False):
            with self.assertRaises(question_ask.QuestionNotSent):
                question_ask.send("chat-1", "dev", "Which database?")
        self.assertEqual(self.calls, [])

    def test_connected_chat_files_the_question(self):
        with mock.patch("manager_link.connected", return_value=True):
            result = question_ask.send("chat-1", "dev", "Which database?")
        self.assertEqual(result, {"id": "7", "holder": "dev-manager"})
        self.assertEqual(len(self.calls), 1)

    def test_cut_off_question_ends_not_sent_with_text_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            row, send_it = question_link.record(storage, "chat-1", "Which database?")
            self.assertTrue(send_it)
            session = {"id": "chat-1", "profession": "dev", "transcript": []}
            with mock.patch("manager_link.connected", return_value=False):
                entry = question_link.file(storage, session, row)
        self.assertEqual(entry["state"], "not_sent")
        self.assertEqual(entry["text"], "Which database?")
        self.assertIn("cut off", entry["error"])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
