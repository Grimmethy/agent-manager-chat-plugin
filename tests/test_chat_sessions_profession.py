"""The session list carries each chat's profession (the mini row on the chat screen colours its tile by it)."""
import tempfile
import unittest
from pathlib import Path

import chat_sessions


class ListSessionsProfession(unittest.TestCase):
    def test_row_carries_the_profession_and_none_when_unset(self):
        with tempfile.TemporaryDirectory() as d:
            storage = Path(d)
            base = {"status": "active", "startedAt": "2026-12-18T10:00:00Z", "lastActivityAt": "2026-12-18T10:00:00Z", "transcript": []}
            chat_sessions._write_sessions(storage, {
                "chat-a": {**base, "id": "chat-a", "profession": "developer"},
                "chat-b": {**base, "id": "chat-b"},
            })
            rows = {r["id"]: r for r in chat_sessions.list_sessions(storage)}
            self.assertEqual(rows["chat-a"]["profession"], "developer")
            self.assertIsNone(rows["chat-b"]["profession"])
            self.assertIn("profession", rows["chat-b"])


if __name__ == "__main__":
    unittest.main()
