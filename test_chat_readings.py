import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from flask import Flask
from werkzeug.serving import make_server

import chat_handoff
import chat_readings

HEAD = "a" * 40


class ChatReadingsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        patch = mock.patch.dict(os.environ, {chat_handoff.DIR_VAR: self.folder})
        patch.start()
        self.addCleanup(patch.stop)
        app = Flask(__name__)
        app.register_blueprint(chat_readings.blueprint())
        self.app = app
        self.client = app.test_client()
        self.addCleanup(chat_readings.revoke, "chat-a")

    def post(self, token, **body):
        body = {"kind": "fit", "branch": "agent/x", "head": HEAD, **body}
        return self.client.post("/api/chat/readings", json=body, headers={chat_readings.TOKEN_HEADER: token})

    def rows(self):
        path = os.path.join(self.folder, chat_readings.FILE_NAME)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle]

    def test_the_reader_is_the_chat_of_the_token_not_what_it_types(self):
        token = chat_readings.turn_env("chat-a")[chat_readings.TOKEN_VAR]
        self.assertEqual(self.post(token, chat="someone-else").status_code, 200)
        self.assertEqual([(r["chat"], r["kind"], r["head"]) for r in self.rows()], [("chat-a", "fit", HEAD)])

    def test_no_token_a_wrong_token_and_an_ended_turn_store_nothing(self):
        token = chat_readings.turn_env("chat-a")[chat_readings.TOKEN_VAR]
        self.assertEqual(self.post("").status_code, 403)
        self.assertEqual(self.post("guess").status_code, 403)
        chat_readings.revoke("chat-a")
        self.assertEqual(self.post(token).status_code, 403)
        self.assertEqual(self.rows(), [])

    def test_a_bad_value_is_refused(self):
        token = chat_readings.turn_env("chat-a")[chat_readings.TOKEN_VAR]
        for bad in ({"kind": "ok"}, {"branch": "master"}, {"head": HEAD[:9]}):
            self.assertEqual(self.post(token, **bad).status_code, 400, bad)
        self.assertEqual(self.rows(), [])

    def test_the_command_works_with_a_python_that_has_no_flask(self):
        server = make_server("127.0.0.1", 0, self.app)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        env = {**os.environ, **chat_readings.turn_env("chat-a"), "no_proxy": "127.0.0.1"}
        env[chat_readings.URL_VAR] = f"http://127.0.0.1:{server.server_port}/api/chat/readings"
        done = subprocess.run([sys.executable, "-S", chat_readings.__file__, "wrote", "agent/x", HEAD],
                              env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([(r["chat"], r["kind"]) for r in self.rows()], [("chat-a", "wrote")])


if __name__ == "__main__":
    unittest.main()
