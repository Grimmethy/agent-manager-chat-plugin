"""Held questions: a developer chat answers or passes up a question it holds (the held routes in routes/questions.py and
question_ask.answer_held / pass_up_held).

The dashboard is a fake installed under requests.request, so the real internal_api_client._request runs (its RequestException
handling and the response hook included) and no network is reached. Session state lives in a temp folder.
"""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import requests
from flask import Flask

import internal_api_client
import question_link
import routes.questions as route_module

FAKE_TOKEN = "fake-internal-token-for-tests"
NOT_HELD = "This chat does not hold that question."
SINCE = "2026-12-26T00:00:00Z"
ROWS = [
    {"id": "q1", "holder": "developer:s1", "sender": "ceo", "text": "one", "since": SINCE},
    {"id": "q2", "holder": "developer", "sender": "ceo", "text": "two", "since": SINCE},
    {"id": "q3", "holder": "developer:s2", "sender": "ceo", "text": "three", "since": SINCE},
]


class FakeDashboard:
    """Answers the question list and the two role routes. Runs the response hooks it is given, as requests does."""

    def __init__(self):
        self.rows = ROWS
        self.role_status = 200
        self.role_body = {"ok": True, "state": "answered"}
        self.role_down = False
        self.list_down = False
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, "json": kwargs.get("json"), "headers": kwargs.get("headers")})
        if method == "GET":
            if self.list_down:
                raise requests.ConnectionError("refused")
            return self._respond(200, {"questions": self.rows}, url, kwargs)
        if self.role_down:
            raise requests.ConnectionError("refused")
        return self._respond(self.role_status, self.role_body, url, kwargs)

    def _respond(self, status, body, url, kwargs):
        r = requests.Response()
        r.status_code = status
        r.reason = "OK" if status < 400 else "Refused"
        r._content = json.dumps(body).encode("utf-8")
        r.url = url
        for hook in (kwargs.get("hooks") or {}).get("response", []):
            hook(r)
        return r

    def posts(self):
        return [c for c in self.calls if c["method"] == "POST"]


class HeldRouteTestCase(unittest.TestCase):
    def setUp(self):
        self.dash = FakeDashboard()
        self.session = {"id": "s", "profession": "developer", "status": "active", "itemSlug": "s1", "transcript": []}
        self.storage = tempfile.mkdtemp(prefix="held-test-")
        self.addCleanup(shutil.rmtree, self.storage, True)
        for p in [
            mock.patch.dict(os.environ, {"AGENT_MANAGER_INTERNAL_TOKEN": FAKE_TOKEN}),
            mock.patch.object(internal_api_client.requests, "request", side_effect=lambda *a, **k: self.dash.request(*a, **k)),
            mock.patch.object(route_module, "_active", side_effect=lambda sid: self.session),
            mock.patch.object(route_module, "_storage", return_value=self.storage),
        ]:
            p.start()
            self.addCleanup(p.stop)
        app = Flask(__name__)
        app.register_blueprint(route_module.questions_bp)
        self.client = app.test_client()

    def post(self, rest, body=None):
        return self.client.post(f"/api/chat/s/held/{rest}", json=body)


class AnswerTests(HeldRouteTestCase):
    def test_item_chat_answer_sends_only_the_session_identity(self):
        resp = self.post("q1/answer", {"text": "use the staging key", "profession": "ceo", "itemSlug": "other",
                                       "chatId": "x", "holder": "developer", "by": "owner"})
        self.assertEqual(resp.status_code, 200)
        posts = self.dash.posts()
        self.assertEqual(len(posts), 1)
        self.assertTrue(posts[0]["url"].endswith("/api/questions/q1/role-answer"))
        self.assertEqual(posts[0]["json"], {"profession": "developer", "itemSlug": "s1", "chatId": "s", "text": "use the staging key"})
        self.assertEqual(posts[0]["headers"], {"X-Internal-Token": FAKE_TOKEN})

    def test_pass_up_sends_only_the_session_identity(self):
        resp = self.post("q1/pass-up", {"profession": "ceo", "itemSlug": "other", "chatId": "x", "holder": "developer"})
        self.assertEqual(resp.status_code, 200)
        posts = self.dash.posts()
        self.assertEqual(len(posts), 1)
        self.assertTrue(posts[0]["url"].endswith("/api/questions/q1/role-pass-up"))
        self.assertEqual(posts[0]["json"], {"profession": "developer", "itemSlug": "s1", "chatId": "s"})

    def test_success_is_ok_with_state_and_wakes_question_events(self):
        before, _ = question_link.wait_for_change(0, 0)
        resp = self.post("q1/answer", {"text": "yes"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"ok": True, "state": "answered"})
        self.assertNotIn(FAKE_TOKEN, resp.get_data(as_text=True))
        _, changed = question_link.wait_for_change(before, 0)
        self.assertIn("s", changed)


class ProfessionTests(HeldRouteTestCase):
    def setUp(self):
        super().setUp()
        self.session["profession"] = "ceo"

    def test_other_profession_answer_is_403_with_no_dashboard_call(self):
        self.assertEqual(self.post("q1/answer", {"text": "yes"}).status_code, 403)
        self.assertEqual(self.dash.calls, [])

    def test_other_profession_pass_up_is_403_with_no_dashboard_call(self):
        self.assertEqual(self.post("q1/pass-up").status_code, 403)
        self.assertEqual(self.dash.calls, [])


class SessionTests(HeldRouteTestCase):
    def test_missing_session_is_404_with_no_dashboard_call(self):
        self.session = None
        self.assertEqual(self.post("q1/answer", {"text": "yes"}).status_code, 404)
        self.assertEqual(self.dash.calls, [])


class NotHeldTests(HeldRouteTestCase):
    def test_answer_to_a_question_another_chat_holds_is_409_and_only_the_list_is_read(self):
        resp = self.post("q3/answer", {"text": "yes"})
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], NOT_HELD)
        self.assertEqual(self.dash.posts(), [])
        self.assertEqual([c["method"] for c in self.dash.calls], ["GET"])
        self.assertTrue(self.dash.calls[0]["url"].endswith("/api/questions"))

    def test_pass_up_of_an_unknown_question_is_409_and_only_the_list_is_read(self):
        resp = self.post("q9/pass-up")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], NOT_HELD)
        self.assertEqual(self.dash.posts(), [])
        self.assertEqual([c["method"] for c in self.dash.calls], ["GET"])


class RefusalTests(HeldRouteTestCase):
    def test_dashboard_409_comes_back_as_409_with_its_reason(self):
        self.dash.role_status = 409
        self.dash.role_body = {"reason": "held by someone else"}
        resp = self.post("q1/answer", {"text": "yes"})
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], "held by someone else")
        self.assertNotIn(FAKE_TOKEN, resp.get_data(as_text=True))

    def test_dashboard_409_without_a_reason_uses_the_status_alone(self):
        self.dash.role_status = 409
        self.dash.role_body = {"detail": "raw body text"}
        resp = self.post("q1/pass-up")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], "Dashboard refused (HTTP 409)")
        self.assertNotIn("raw body text", resp.get_data(as_text=True))

    def test_dead_dashboard_on_answer_is_502(self):
        self.dash.role_down = True
        resp = self.post("q1/answer", {"text": "yes"})
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.get_json()["error"], "The dashboard could not be reached.")

    def test_dead_dashboard_on_pass_up_is_502(self):
        self.dash.role_down = True
        self.assertEqual(self.post("q1/pass-up").status_code, 502)

    def test_dashboard_server_error_is_502(self):
        self.dash.role_status = 500
        self.dash.role_body = {"reason": "boom"}
        self.assertEqual(self.post("q1/answer", {"text": "yes"}).status_code, 502)

    def test_unreachable_question_list_is_502_with_no_role_call(self):
        self.dash.list_down = True
        resp = self.post("q1/answer", {"text": "yes"})
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(self.dash.posts(), [])


class EmptyTextTests(HeldRouteTestCase):
    def test_blank_answer_is_400_with_no_dashboard_call(self):
        self.assertEqual(self.post("q1/answer", {"text": "   "}).status_code, 400)
        self.assertEqual(self.dash.calls, [])

    def test_missing_answer_is_400_with_no_dashboard_call(self):
        self.assertEqual(self.post("q1/answer", {}).status_code, 400)
        self.assertEqual(self.dash.calls, [])


if __name__ == "__main__":
    unittest.main()
