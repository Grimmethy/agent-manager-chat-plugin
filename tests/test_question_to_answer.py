"""Selection of the answers a developer chat can take (question_link.select_for_holder) and the questions route that reports them.

Nothing here reaches the dashboard: open_questions is always stubbed.
"""
import unittest
from unittest import mock

from flask import Flask

import question_ask
import question_link
import routes.questions as route_module

SINCE = "2026-12-26T00:00:00Z"


def row(qid, holder, text="question"):
    return {"id": qid, "holder": holder, "sender": "ceo", "text": text, "since": SINCE}


def session(profession="developer", status="active", slug=None):
    s = {"profession": profession, "status": status, "transcript": []}
    if slug is not None:
        s["itemSlug"] = slug
    return s


ROWS = [row("q1", "developer"), row("q2", "developer:s1"), row("q3", "developer:s2"), row("q4", "ceo")]


class SelectForHolderTests(unittest.TestCase):
    def setUp(self):
        # select_for_holder is pure; the stub keeps any accidental dashboard call from ever running here.
        patcher = mock.patch.object(question_ask, "open_questions", side_effect=AssertionError("dashboard reached"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def ids(self, sess, holder, rows=ROWS):
        return [r["id"] for r in question_link.select_for_holder(rows, sess, holder)]

    def test_active_developer_without_slug_gets_plain_holder_only(self):
        self.assertEqual(self.ids(session(), "developer"), ["q1"])

    def test_active_developer_without_slug_gets_no_item_holder(self):
        self.assertEqual(self.ids(session(), "developer:s1"), [])

    def test_active_item_chat_gets_only_its_slug_holder(self):
        self.assertEqual(self.ids(session(slug="s1"), "developer:s1"), ["q2"])

    def test_active_item_chat_does_not_get_plain_holder(self):
        self.assertEqual(self.ids(session(slug="s1"), "developer"), [])

    def test_active_item_chat_does_not_get_other_slug(self):
        self.assertEqual(self.ids(session(slug="s1"), "developer:s2"), [])

    def test_inactive_developer_session_gets_nothing(self):
        self.assertEqual(self.ids(session(status="closed"), "developer"), [])
        self.assertEqual(self.ids(session(status="closed", slug="s1"), "developer:s1"), [])

    def test_inactive_item_chat_gets_nothing(self):
        self.assertEqual(self.ids(session(status="closed", slug="s1"), "developer:s1"), [])

    def test_non_developer_session_gets_nothing(self):
        self.assertEqual(self.ids(session(profession="ceo"), "developer"), [])

    def test_unknown_holder_format_gets_nothing(self):
        self.assertEqual(self.ids(session(), "ceo"), [])

    def test_empty_item_holder_gets_nothing(self):
        self.assertEqual(self.ids(session(slug="s1"), "developer:"), [])

    def test_item_holder_is_matched_exactly_not_by_prefix(self):
        rows = [row("q2", "developer:s1"), row("q5", "developer:s10")]
        self.assertEqual(self.ids(session(slug="s1"), "developer:s1", rows), ["q2"])

    def test_rows_held_by_another_holder_are_withheld(self):
        rows = [row("q2", "developer:s1"), row("q4", "ceo"), row("q1", "developer")]
        self.assertEqual(self.ids(session(), "developer", rows), ["q1"])

    def test_age_is_never_negative(self):
        out = question_link.select_for_holder([row("q1", "developer")], session(), "developer")
        self.assertGreaterEqual(out[0]["age"], 0)


class ToAnswerTests(unittest.TestCase):
    def test_open_questions_error_gives_unavailable(self):
        with mock.patch.object(question_ask, "open_questions", side_effect=question_ask.QuestionNotSent("down")):
            self.assertEqual(question_link.to_answer(session(), "developer"), ([], True))

    def test_open_questions_rows_are_selected(self):
        with mock.patch.object(question_ask, "open_questions", return_value=ROWS):
            rows, unavailable = question_link.to_answer(session(), "developer")
        self.assertFalse(unavailable)
        self.assertEqual([r["id"] for r in rows], ["q1"])


class QuestionsRouteTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(route_module.questions_bp)
        self.client = app.test_client()
        self.sess = session()
        patches = [
            mock.patch.object(route_module, "_active", return_value=self.sess),
            mock.patch.object(route_module, "_storage", return_value="unused"),
            mock.patch.object(question_link, "refresh_holders", return_value=""),
            mock.patch.object(question_link, "entries", return_value=[]),
            mock.patch.object(question_link, "replying", return_value=False),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def get(self):
        return self.client.get("/api/chat/s/questions").get_json()

    def test_response_keeps_existing_fields_and_adds_new_ones(self):
        with mock.patch.object(question_ask, "open_questions", return_value=[]):
            body = self.get()
        for key in ("ok", "questions", "note", "busy", "turns", "toAnswer", "toAnswerUnavailable"):
            self.assertIn(key, body)

    def test_unreachable_dashboard_reports_unavailable_and_caches_nothing(self):
        with mock.patch.object(question_ask, "open_questions", side_effect=question_ask.QuestionNotSent("down")):
            body = self.get()
        self.assertTrue(body["toAnswerUnavailable"])
        self.assertEqual(body["toAnswer"], [])

    def test_rows_returned_once_dashboard_answers(self):
        with mock.patch.object(question_ask, "open_questions", side_effect=question_ask.QuestionNotSent("down")):
            self.assertTrue(self.get()["toAnswerUnavailable"])
        with mock.patch.object(question_ask, "open_questions", return_value=ROWS):
            body = self.get()
        self.assertFalse(body["toAnswerUnavailable"])
        self.assertEqual([r["id"] for r in body["toAnswer"]], ["q1"])

    def test_route_reports_unavailable_as_flag_and_empty_list(self):
        with mock.patch.object(question_ask, "open_questions", side_effect=question_ask.QuestionNotSent("down")), \
                mock.patch.object(question_link, "to_answer", return_value=([], True)):
            body = self.get()
        self.assertTrue(body["toAnswerUnavailable"])
        self.assertEqual(body["toAnswer"], [])

    def test_route_returns_selected_rows_in_order(self):
        rows = [row("q5", "developer"), row("q1", "developer"), row("q6", "developer")]
        with mock.patch.object(question_ask, "open_questions", return_value=rows):
            body = self.get()
        self.assertEqual([r["id"] for r in body["toAnswer"]], ["q5", "q1", "q6"])


if __name__ == "__main__":
    unittest.main()
