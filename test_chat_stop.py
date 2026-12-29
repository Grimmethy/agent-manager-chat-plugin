"""POST /api/chat/<id>/stop and the stop check in the message stream (chat plugin; Stop all on the dashboard calls the route once per running chat).

Everything is faked (chat_sessions.stream_message, internal_api_client.preempt): no network, no model, no real turn. A stop is simulated by the fake
stream itself calling chat_sessions.stop_session between two frames.

Run: .venv/bin/python -m unittest test_chat_stop -v
"""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import chat_sessions  # noqa: E402
import internal_api_client  # noqa: E402

SID = "chat-stop-test"


def _session(provider="claude"):
    root = str(app.CORE_REPO_ROOT)
    return {
        "id": SID, "provider": provider, "model": "fake-model", "effort": None,
        "roots": [root], "repoRoot": root, "instancesDir": None, "claudeSessionId": None,
        "transcript": [{"role": "user", "text": "hello"}],
        "status": "active", "startedAt": "2026-10-26T00:00:00Z", "endedAt": None, "reserved": False,
    }


def _frames(body):
    return [json.loads(c[len("data: "):]) for c in body.split("\n\n") if c.startswith("data: ")]


class RegistryTest(unittest.TestCase):
    def tearDown(self):
        chat_sessions._clear_stop_event(SID)

    def test_no_live_turn_cannot_be_stopped(self):
        self.assertFalse(chat_sessions.stop_session(SID))

    def test_live_turn_is_stopped_and_a_second_stop_is_harmless(self):
        event = chat_sessions._register_stop_event(SID)
        self.assertFalse(event.is_set())
        self.assertTrue(chat_sessions.stop_session(SID))
        self.assertTrue(chat_sessions.stop_session(SID))
        self.assertTrue(event.is_set())

    def test_register_twice_gives_the_same_event_and_clear_forgets_it(self):
        self.assertIs(chat_sessions._register_stop_event(SID), chat_sessions._register_stop_event(SID))
        chat_sessions._clear_stop_event(SID)
        self.assertFalse(chat_sessions.stop_session(SID))
        chat_sessions._clear_stop_event(SID)  # clearing nothing is fine

    def test_stopping_one_chat_does_not_stop_another(self):
        other = chat_sessions._register_stop_event("chat-other")
        self.addCleanup(chat_sessions._clear_stop_event, "chat-other")
        chat_sessions._register_stop_event(SID)
        chat_sessions.stop_session(SID)
        self.assertFalse(other.is_set())


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.storage = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(chat_sessions._clear_stop_event, SID)
        self.client = app.app.test_client()

    def test_stop_route_is_404_when_no_turn_is_running(self):
        self.assertEqual(self.client.post("/api/chat/%s/stop" % SID).status_code, 404)

    def test_stop_route_answers_stopping_and_sets_that_chats_event_only(self):
        event = chat_sessions._register_stop_event(SID)
        r = self.client.post("/api/chat/%s/stop" % SID)
        self.assertEqual((r.status_code, r.get_json()), (200, {"status": "stopping"}))
        self.assertTrue(event.is_set())

    def _post(self, fake_stream, provider="claude", preempt=None):
        chat_sessions._write_sessions(self.storage, {SID: _session(provider)})
        patches = [mock.patch.object(chat_sessions, "stream_message", fake_stream),
                   mock.patch.object(internal_api_client, "preempt", preempt or (lambda: []))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        r = self.client.post("/api/chat/%s/message" % SID, json={"message": "hi"})
        return r.status_code, _frames(r.get_data(as_text=True))

    def test_a_turn_without_a_stop_is_unchanged_and_its_event_is_cleared(self):
        def fake(storage, sid, message):
            yield {"type": "chunk", "text": "a"}
            yield {"type": "final", "session": chat_sessions.get_session(storage, sid)}
        status, frames = self._post(fake)
        self.assertEqual([f["type"] for f in frames], ["chunk", "final"])
        self.assertFalse(chat_sessions.stop_session(SID))

    def test_stop_between_frames_closes_the_stream_and_ends_with_stopped_then_the_session(self):
        closed = []
        held = []  # keeps every stream alive, so only an explicit close() can run its cleanup (not garbage collection)

        def fake_gen(storage, sid, message):
            try:
                yield {"type": "chunk", "text": "a"}
                chat_sessions.stop_session(sid)  # the stop arrives while the model is working
                yield {"type": "chunk", "text": "b"}
                yield {"type": "final", "session": chat_sessions.get_session(storage, sid)}
            finally:
                closed.append(True)

        def fake(storage, sid, message):
            g = fake_gen(storage, sid, message)
            held.append(g)
            return g
        status, frames = self._post(fake)
        self.assertEqual(status, 200)
        self.assertEqual([f["type"] for f in frames], ["chunk", "stopped", "final"])
        self.assertEqual(frames[0]["text"], "a")
        self.assertEqual(frames[2]["session"]["id"], SID)
        self.assertEqual(closed, [True])  # the stream was closed, so its cleanup ran
        self.assertFalse(chat_sessions.stop_session(SID))  # the event is gone

    def test_a_stop_that_arrives_with_the_finished_turn_does_not_discard_it(self):
        def fake(storage, sid, message):
            yield {"type": "chunk", "text": "a"}
            chat_sessions.stop_session(sid)
            yield {"type": "final", "session": chat_sessions.get_session(storage, sid)}
        status, frames = self._post(fake)
        self.assertEqual([f["type"] for f in frames], ["chunk", "final"])

    def _closed_page(self, fake):
        """Post a message, read one frame, close the response as a browser that goes away does. Returns the event that is set when the turn ends."""
        ended = threading.Event()
        real_clear = chat_sessions._clear_stop_event

        def clear(sid):
            real_clear(sid)
            ended.set()
        for p in (mock.patch.object(chat_sessions, "get_session", return_value=_session()),
                  mock.patch.object(chat_sessions, "stream_message", side_effect=fake),
                  mock.patch.object(chat_sessions, "_clear_stop_event", side_effect=clear)):
            p.start()
            self.addCleanup(p.stop)
        resp = self.client.post(f"/api/chat/{SID}/message", json={"message": "hi"}, buffered=False)
        self.assertIn(b"chunk", next(iter(resp.response)))
        resp.close()
        return ended

    def test_a_page_that_closes_does_not_end_the_turn(self):
        go = threading.Event()
        seen = []

        def fake(storage, sid, message):
            try:
                yield {"type": "chunk", "text": "a"}
                go.wait(10)
                seen.append("answered")
                yield {"type": "final", "session": None}
                seen.append("finished")
            except GeneratorExit:
                seen.append("cut off")
                raise
        ended = self._closed_page(fake)
        go.set()
        self.assertTrue(ended.wait(10), "the turn ends by itself after the page is gone")
        self.assertEqual(seen, ["answered", "finished"])

    def test_stop_still_ends_a_turn_whose_page_is_gone(self):
        go = threading.Event()
        seen = []

        def fake(storage, sid, message):
            try:
                yield {"type": "chunk", "text": "a"}
                go.wait(10)
                yield {"type": "chunk", "text": "b"}
                seen.append("went on")
            except GeneratorExit:
                seen.append("cut off")
                raise
        ended = self._closed_page(fake)
        self.assertEqual(self.client.post(f"/api/chat/{SID}/stop").status_code, 200)
        go.set()
        self.assertTrue(ended.wait(10))
        self.assertEqual(seen, ["cut off"])

    def test_stop_while_waiting_for_the_gpu_never_starts_the_model(self):
        started = []

        def fake(storage, sid, message):
            started.append(True)
            yield {"type": "final", "session": None}

        def preempt():
            chat_sessions.stop_session(SID)
            return []
        status, frames = self._post(fake, provider="local", preempt=preempt)
        self.assertEqual([f["type"] for f in frames], ["stopped", "final"])
        self.assertEqual(started, [])
        self.assertFalse(chat_sessions.stop_session(SID))

    def test_a_stop_for_a_chat_that_is_gone_ends_with_stopped_alone(self):
        def preempt():
            chat_sessions.stop_session(SID)
            chat_sessions._session_path(self.storage, SID).unlink()  # the chat vanished while it waited (this test's own temp file)
            return []
        status, frames = self._post(lambda storage, sid, message: iter(()), provider="local", preempt=preempt)
        self.assertEqual([f["type"] for f in frames], ["stopped"])

    def test_an_error_in_the_turn_still_clears_the_event(self):
        def fake(storage, sid, message):
            yield {"type": "chunk", "text": "a"}
            raise RuntimeError("boom")
        status, frames = self._post(fake)
        self.assertEqual(frames[-1]["type"], "error")
        self.assertFalse(chat_sessions.stop_session(SID))


if __name__ == "__main__":
    unittest.main()
