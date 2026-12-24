"""Tests for safe_append_event, request_removal and confirm_removal."""
import json
import shutil
import tempfile
import threading
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_transcripts as ct


def ev(user, content="hi"):
    return {"direction": "in", "content": content, "user": user}


class SafeAppendTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        ct.set_transcript_dir(self.dir)

    def test_failure_status_callbacks_and_next_call_retries(self):
        alerts, failures = [], []
        threads = threading.active_count()
        with mock.patch.object(ct, "append_event", side_effect=OSError("disk")):
            status = ct.safe_append_event("t1", ev("a"), alerts.append,
                                          lambda t, e: failures.append((t, e)))
        self.assertEqual(status, ct.STATUS_FAILED)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(len(failures), 1)
        self.assertNotIn("hi", alerts[0])
        self.assertEqual(ct.safe_append_event("t1", ev("a"), alerts.append,
                                              lambda t, e: None), ct.STATUS_OK)
        self.assertEqual(len(ct.read_transcript("t1")), 1)
        self.assertEqual(threading.active_count(), threads)

    def test_callback_exception_contained(self):
        calls = []

        def bad(*a):
            raise RuntimeError("boom")

        with mock.patch.object(ct, "append_event", side_effect=OSError("disk")):
            status = ct.safe_append_event("t1", ev("a"), bad,
                                          lambda t, e: calls.append(1))
        self.assertEqual(status, ct.STATUS_FAILED)
        self.assertEqual(calls, [1])

    def test_value_error_propagates(self):
        with self.assertRaises(ValueError):
            ct.safe_append_event("t1", {"content": "x"}, lambda t: None,
                                 lambda t, e: None)


class RemovalTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        ct.set_transcript_dir(self.dir)
        for u in ("alice", "alice2", "bob", "alice"):
            ct.append_event("t1", ev(u, "from " + u))
        self.path = ct.transcript_path("t1")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("not json\n")

    def test_protected_case(self):
        notice = ct.request_removal("t1", "alice")
        before = self.path.read_bytes()
        self.assertEqual(self.path.read_bytes(), before)
        with mock.patch.object(ct, "clear_transcript", side_effect=AssertionError):
            res = ct.confirm_removal(notice["request_id"])
        self.assertEqual(res["status"], ct.STATUS_OK)
        self.assertEqual(res["archived_count"], 2)
        lines = self.path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("alice2", lines[0])
        self.assertIn("bob", lines[1])
        self.assertEqual(lines[2], "not json")
        arch = open(res["archive_path"], encoding="utf-8").read().splitlines()
        self.assertEqual([json.loads(x)["user"] for x in arch], ["alice", "alice"])
        self.assertIn("/transcripts/archive/", res["archive_path"])

    def test_archive_failure_keeps_file_and_request(self):
        notice = ct.request_removal("t1", "alice")
        before = self.path.read_bytes()
        with mock.patch.object(ct.os, "fsync", side_effect=OSError("disk")):
            res = ct.confirm_removal(notice["request_id"])
        self.assertEqual(res["status"], ct.STATUS_FAILED)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIn(notice["request_id"], ct._pending_removals)

    def test_unknown_id(self):
        self.assertEqual(ct.confirm_removal("nope")["status"], ct.STATUS_NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
