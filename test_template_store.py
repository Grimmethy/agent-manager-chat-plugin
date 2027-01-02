import threading
import time
import unittest
from unittest import mock

import template_store as ts

REPLY = """Here is the classroom.

SAVE-TEMPLATE: scene | high school classroom
empty high school classroom, wide establishing view,
rows of student desks, chalkboard, wall clock, fluorescent ceiling lights
END-TEMPLATE

CONTEXT-LOG: drafted a classroom scene."""


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status
    def json(self):
        return self._d
    def raise_for_status(self):
        if self.status_code >= 400:
            raise ts.requests.HTTPError(str(self.status_code))


class TemplateStoreTests(unittest.TestCase):
    def test_extract_strips_block_and_proposes_without_saving(self):
        with mock.patch.object(ts.requests, "post") as post:
            text, props = ts.extract_proposals(REPLY)
        post.assert_not_called()
        self.assertNotIn("SAVE-TEMPLATE", text)
        self.assertIn("CONTEXT-LOG", text)
        self.assertEqual(len(props), 1)
        self.assertEqual(props[0]["key"], "high school classroom")
        self.assertEqual(props[0]["status"], "proposed")
        self.assertIn("rows of student desks", props[0]["text"])
        self.assertNotIn("\n", props[0]["text"])

    def test_no_block_returns_text_unchanged(self):
        text, props = ts.extract_proposals("just chatting")
        self.assertEqual((text, props), ("just chatting", []))

    def test_fenced_and_folded_header_body_is_cleaned(self):
        r = "SAVE-TEMPLATE: scene | gym\n```yaml\ngym: >\n  basketball court, bleachers, hoops, wooden floor\n```\nEND-TEMPLATE"
        _, props = ts.extract_proposals(r)
        self.assertEqual(props[0]["text"], "basketball court, bleachers, hoops, wooden floor")

    def _session(self):
        _, props = ts.extract_proposals(REPLY)
        return {"transcript": [{"role": "user", "text": "x"}, {"role": "assistant", "text": "y", "templates": props}]}

    def test_save_success_marks_saved_and_edits_win(self):
        s = self._session()
        saved_text = "a classroom with many desks and a chalkboard"
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),          # initial get: empty
            FakeResp({"saved": True}),         # add
            FakeResp({"value": saved_text}),   # verification get: our text
        ]) as post:
            p = ts.save_proposal(s, 1, 0, key="classroom", text=saved_text)
        self.assertEqual(p["status"], "saved")
        add = post.call_args_list[1].kwargs["json"]
        self.assertEqual((add["action"], add["target"], add["key"]), ("add", "backgrounds", "classroom"))
        self.assertTrue(add["value"].startswith("a classroom"))
        with mock.patch.object(ts.requests, "post") as post:
            ts.save_proposal(s, 1, 0)           # already saved: no second write
        post.assert_not_called()

    def test_existing_key_not_overwritten(self):
        s = self._session()
        with mock.patch.object(ts.requests, "post", return_value=FakeResp({"value": "something"})) as post:
            p = ts.save_proposal(s, 1, 0)
        self.assertEqual(p["status"], "failed")
        self.assertIn("already exists", p["message"])
        self.assertEqual(post.call_count, 1)

    def test_concurrent_writer_detected_by_verification(self):
        """If a cross-process writer overwrites our value between add and verify-get,
        save_template must return ok=False with a 'concurrent writer' message."""
        s = self._session()
        our_text = "a classroom with many desks and a chalkboard"
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),                    # initial get: empty
            FakeResp({"saved": True}),                   # add succeeds
            FakeResp({"value": "someone else's text"}),  # verify: different!
        ]) as post:
            p = ts.save_proposal(s, 1, 0, key="classroom", text=our_text)
        self.assertEqual(p["status"], "failed")
        self.assertIn("concurrent writer", p["message"])
        self.assertEqual(post.call_count, 3)

    def test_save_template_runs_under_the_per_key_lock(self):
        lock = mock.MagicMock()
        with mock.patch.object(ts, "_key_lock", return_value=lock) as kl, \
             mock.patch.object(ts.requests, "post", side_effect=[
                 FakeResp({"value": ""}),
                 FakeResp({"saved": True}),
                 FakeResp({"value": "a classroom with many desks and a chalkboard"})]):
            out = ts.save_template({"kind": "scene", "key": "classroom",
                                   "text": "a classroom with many desks and a chalkboard"})
        self.assertTrue(out["ok"])
        kl.assert_called_once()
        self.assertEqual(lock.__enter__.call_count, 1,
                         "the get+add must execute inside the per-(target,key) lock")

    def test_same_key_race_lets_exactly_one_win(self):
        """Best-effort race test: with a widened add window, a lockless build will
        very likely let several writers double-succeed; the locked build must not.
        (test_save_template_runs_under_the_per_key_lock is the deterministic guard.)"""
        for _ in range(10):
            store = {}
            def fake_post(url, json=None, timeout=None):
                if json["action"] == "get":
                    return FakeResp({"value": store.get(json["key"], "")})
                if json["action"] == "add":
                    store[json["key"]] = json["value"]
                    time.sleep(0.005)  # widen the race window
                    return FakeResp({"saved": True})
                raise AssertionError(json["action"])
            results = []
            def worker(i):
                results.append(ts.save_template(
                    {"kind": "scene", "key": "race", "text": f"variant {i} " + "x"*20})["ok"])
            with mock.patch.object(ts.requests, "post", side_effect=fake_post):
                threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
                [t.start() for t in threads]; [t.join() for t in threads]
            self.assertEqual(results.count(True), 1, "exactly one writer must win a same-key race")

    def test_unreachable_app_reports_failure(self):
        s = self._session()
        with mock.patch.object(ts.requests, "post", side_effect=ts.requests.ConnectionError("down")):
            p = ts.save_proposal(s, 1, 0)
        self.assertEqual(p["status"], "failed")
        self.assertIn("could not reach", p["message"])

    def test_refused_add_with_non_json_body_reports_status_not_unreachable(self):
        class NonJson:
            status_code = 400
            text = "Bad Request"
            def json(self):
                raise ValueError("not json")
            def raise_for_status(self):
                raise ts.requests.HTTPError("400")
        block = {"kind": "scene", "key": "classroom", "text": "a classroom with many desks and a chalkboard"}
        with mock.patch.object(ts.requests, "post", side_effect=[FakeResp({"value": ""}), NonJson()]):
            out = ts.save_template(block)
        self.assertFalse(out["ok"])
        self.assertEqual(out["status"], "refused")
        self.assertIn("400", out["message"])
        self.assertNotIn("could not reach", out["message"])

    def test_add_then_failed_verify_reports_added_unverified(self):
        block = {"kind": "scene", "key": "classroom", "text": "a classroom with many desks and a chalkboard"}
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),
            FakeResp({"saved": True}),
            FakeResp({}, status=500),
        ]):
            out = ts.save_template(block)
        self.assertFalse(out["ok"])
        self.assertEqual(out["status"], "added_unverified")
        self.assertNotIn("could not reach", out["message"])

    def test_connection_error_on_add_reports_unreachable(self):
        block = {"kind": "scene", "key": "classroom", "text": "a classroom with many desks and a chalkboard"}
        with mock.patch.object(ts.requests, "post", side_effect=[FakeResp({"value": ""}), ts.requests.ConnectionError("down")]):
            out = ts.save_template(block)
        self.assertEqual(out["status"], "unreachable")
        self.assertIn("could not reach PromptForge", out["message"])

    def test_save_proposal_does_not_mark_added_unverified_as_failed(self):
        s = self._session()
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),
            FakeResp({"saved": True}),
            FakeResp({}, status=500),
        ]):
            p = ts.save_proposal(s, 1, 0, key="classroom", text="a classroom with many desks and a chalkboard")
        self.assertEqual(p["status"], "added_unverified")
        self.assertNotEqual(p["status"], "failed")

    def test_validation_rejects_bad_name_and_unknown_kind(self):
        self.assertIn("YAML-special", ts.save_template({"kind": "scene", "key": "a: b", "text": "x" * 40})["message"])
        self.assertIn("unknown template kind", ts.save_template({"kind": "nope", "key": "a", "text": "x" * 40})["message"])

    def test_missing_proposal_returns_failed_result(self):
        for session in (self._session(), {"transcript": []}, "not a dict"):
            with mock.patch.object(ts.requests, "post") as post:
                p = ts.save_proposal(session, 0, 0)
            post.assert_not_called()
            self.assertEqual(p["status"], "failed")
            self.assertIn("missing", p["message"])

    def _many_blocks(self, n):
        names = ["alpha", "bravo", "charlie", "delta"]
        return "\n\n".join(
            f"SAVE-TEMPLATE: scene | room {names[i]}\nempty room {names[i]}, wide establishing view, rows of desks, chalkboard\nEND-TEMPLATE"
            for i in range(n))

    def test_per_turn_cap_keeps_first_blocks_and_notes_the_rest(self):
        text, props = ts.extract_proposals(self._many_blocks(4))
        self.assertEqual(len(props), ts.MAX_BLOCKS_PER_TURN)
        self.assertEqual([p["key"] for p in props], ["room alpha", "room bravo", "room charlie"])
        self.assertIn("1 more were dropped", text)

    def test_exactly_cap_blocks_has_no_dropped_note(self):
        text, props = ts.extract_proposals(self._many_blocks(ts.MAX_BLOCKS_PER_TURN))
        self.assertEqual(len(props), ts.MAX_BLOCKS_PER_TURN)
        self.assertNotIn("dropped", text)

    def test_app_refusal_is_reported_not_success(self):
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),                      # initial get: empty
            FakeResp({"error": "entry too long"}, status=400),  # add refused
        ]) as post:
            out = ts.save_template({"kind": "scene", "key": "classroom",
                                   "text": "a classroom with many desks and a chalkboard"})
        self.assertFalse(out["ok"])
        self.assertTrue(out["message"].startswith("PromptForge refused it:"), out["message"])
        self.assertIn("entry too long", out["message"])
        self.assertEqual(post.call_count, 2)

    def test_success_message_names_kind_key_app_and_location(self):
        text = "a classroom with many desks and a chalkboard"
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),
            FakeResp({"saved": True}),
            FakeResp({"value": text}),
        ]):
            out = ts.save_template({"kind": "scene", "key": "classroom", "text": text})
        self.assertTrue(out["ok"])
        self.assertEqual(out["message"],
                         "Saved scene template 'classroom' to PromptForge -- it now appears in the Setting dropdown.")


    def test_save_proposal_strips_edited_key_and_cleans_text(self):
        s = self._session()
        raw = "a classroom,\nwith desks and a chalkboard"
        expected = ts._clean_text(raw)
        with mock.patch.object(ts.requests, "post", side_effect=[
            FakeResp({"value": ""}),
            FakeResp({"saved": True}),
            FakeResp({"value": expected}),
        ]) as post:
            p = ts.save_proposal(s, 1, 0, key="  classroom  ", text=raw)
        self.assertEqual(p["status"], "saved")
        add = post.call_args_list[1].kwargs["json"]
        self.assertEqual(add["key"], "classroom")
        self.assertEqual(add["value"], expected)
        self.assertNotIn("\n", add["value"])


if __name__ == "__main__":

    unittest.main()
