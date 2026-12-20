"""question_ask.py: which lines of a reply are questions, and filing one on the dashboard's route.

Run: .venv/bin/python -m unittest test_question_ask -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import internal_api_client  # noqa: E402
import question_ask  # noqa: E402


class ParseTest(unittest.TestCase):
    def test_a_marked_line_is_a_question_also_with_list_and_bold_marks(self):
        reply = "I did the rest.\nQUESTION-UP: Which port?\n- **QUESTION-UP:** Which folder?\n"
        self.assertEqual(question_ask.parse(reply), ["Which port?", "Which folder?"])

    def test_a_mention_in_a_sentence_is_not_a_question(self):
        self.assertEqual(question_ask.parse("I would write QUESTION-UP: and then the question."), [])

    def test_a_line_inside_a_code_fence_is_a_quotation(self):
        reply = "Like this:\n```\nQUESTION-UP: example\n```\nQUESTION-UP: real one"
        self.assertEqual(question_ask.parse(reply), ["real one"])

    def test_an_empty_marker_and_a_repeat_are_left_out(self):
        self.assertEqual(question_ask.parse("QUESTION-UP:\nQUESTION-UP: a\nQUESTION-UP: a"), ["a"])


class AppliesTest(unittest.TestCase):
    def test_only_a_working_profession_that_is_not_read_only_is_told(self):
        self.assertTrue(question_ask.applies({"profession": "developer"}))
        self.assertFalse(question_ask.applies({"profession": "conversational"}))
        self.assertFalse(question_ask.applies({}))
        self.assertFalse(question_ask.applies({"profession": "developer", "readOnly": True}))


class SendTest(unittest.TestCase):
    def test_it_files_under_the_chats_profession_with_the_chat_id_and_a_time_limit(self):
        response = mock.Mock()
        response.json.return_value = {"id": "question-a", "holder": "dev-manager"}
        with mock.patch.object(internal_api_client, "_request", return_value=response) as request:
            sent = question_ask.send("chat-1", "developer", "Which port?", "Build the page")
        self.assertEqual(sent, {"id": "question-a", "holder": "dev-manager"})
        method, url = request.call_args.args
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/api/questions"))
        self.assertEqual(request.call_args.kwargs["timeout"], 10)
        body = request.call_args.kwargs["json"]
        self.assertEqual(body["fromRole"], "developer")
        self.assertEqual(body["chatId"], "chat-1")
        self.assertEqual(body["title"], "Which port?")
        self.assertEqual(body["body"], "Which port?\n\nThe last thing this chat was asked:\nBuild the page")

    def test_a_dashboard_that_does_not_answer_is_question_not_sent(self):
        error = internal_api_client.InternalApiError("connection refused")
        with mock.patch.object(internal_api_client, "_request", side_effect=error):
            with self.assertRaises(question_ask.QuestionNotSent):
                question_ask.send("chat-1", "developer", "Which port?")

    def test_a_reply_without_an_id_is_question_not_sent(self):
        response = mock.Mock()
        response.json.return_value = {"error": "no"}
        with mock.patch.object(internal_api_client, "_request", return_value=response):
            with self.assertRaises(question_ask.QuestionNotSent):
                question_ask.send("chat-1", "developer", "Which port?")


if __name__ == "__main__":
    unittest.main()
