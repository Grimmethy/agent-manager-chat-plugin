import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask

import chat_sessions
import role_activation_ledger
from routes import chat as route_module


class RoleActivationRouteTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.ledger = self.dir / "role-activations" / "ledger.jsonl"
        app = Flask(__name__)
        app.register_blueprint(route_module.chat_bp)
        self.client = app.test_client()
        fake_app = types.SimpleNamespace(CHAT_STORAGE_DIR=self.dir)
        patches = [
            mock.patch.dict(sys.modules, {"app": fake_app}),
            mock.patch.object(chat_sessions, "_ledger_path", side_effect=lambda _storage: self.ledger),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _row(self, role, timestamp):
        return {
            "role": role,
            "task_class": "chat",
            "model_id": "m",
            "duration": 1,
            "timestamp": timestamp,
        }

    def test_two_roles_with_counts_and_first_time(self):
        role_activation_ledger.append_activation(self.ledger, self._row("analyst", "2026-01-02T00:00:00+00:00"))
        role_activation_ledger.append_activation(self.ledger, self._row("analyst", "2026-01-03T00:00:00+00:00"))
        role_activation_ledger.append_activation(self.ledger, self._row("writer", "2026-01-05T00:00:00+00:00"))
        role_activation_ledger._sidecar(self.ledger).write_text(json.dumps({"next_sweep_count": 0, "missed_count": 2}))

        res = self.client.get("/api/chat/role-activations")

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["roles"], {
            "analyst": {"count": 2, "first_activation_timestamp": "2026-01-02T00:00:00+00:00"},
            "writer": {"count": 1, "first_activation_timestamp": "2026-01-05T00:00:00+00:00"},
        })
        self.assertEqual(body["missed"], 2)

    def test_no_ledger_answers_empty(self):
        self.assertFalse(self.ledger.exists())

        res = self.client.get("/api/chat/role-activations")

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"ok": True, "roles": {}, "missed": 0})

    def test_unreadable_ledger_answers_503_with_plain_sentence(self):
        # A directory where the ledger file should be: it exists, but reading it raises.
        self.ledger.mkdir(parents=True)

        res = self.client.get("/api/chat/role-activations")

        self.assertEqual(res.status_code, 503)
        body = res.get_json()
        self.assertEqual(body, {"ok": False, "error": "The role counts could not be read."})
        self.assertNotIn("Errno", res.get_data(as_text=True))
        self.assertNotIn(str(self.ledger), res.get_data(as_text=True))


    def test_first_timestamp_is_the_earliest_when_rows_are_out_of_order(self):
        role_activation_ledger.append_activation(self.ledger, self._row("analyst", "2026-01-09T00:00:00+00:00"))
        role_activation_ledger.append_activation(self.ledger, self._row("analyst", "2026-01-02T00:00:00+00:00"))
        role_activation_ledger.append_activation(self.ledger, self._row("analyst", "2026-01-05T00:00:00+00:00"))

        res = self.client.get("/api/chat/role-activations")

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["roles"]["analyst"]["first_activation_timestamp"], "2026-01-02T00:00:00+00:00")

    def test_blank_and_malformed_lines_do_not_hide_the_counts(self):
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(
            json.dumps(self._row("analyst", "2026-01-02T00:00:00+00:00")) + "\n"
            "\n"
            "   \n"
            "{not json\n"
            + json.dumps(self._row("writer", "2026-01-05T00:00:00+00:00")) + "\n",
            encoding="utf-8",
        )

        res = self.client.get("/api/chat/role-activations")

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual({r: v["count"] for r, v in body["roles"].items()}, {"analyst": 1, "writer": 1})

    def test_missing_sidecar_reports_zero_missed(self):
        role_activation_ledger.append_activation(self.ledger, self._row("analyst", "2026-01-02T00:00:00+00:00"))
        self.assertFalse(role_activation_ledger._sidecar(self.ledger).exists())

        res = self.client.get("/api/chat/role-activations")

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body["missed"], 0)
        self.assertEqual(body["roles"]["analyst"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
