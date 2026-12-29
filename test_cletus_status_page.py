"""Tests for the Cletus Discord status payload (FF-7 step 3).

Source: cletus_discord_config.get_status() returns {'state', 'detail', 'since'}; routes/cletus.py discord_status() adds 'connected'
(true only when state == 'connected').

Run: .venv/bin/python -m unittest test_cletus_status_page -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

from flask import Flask  # noqa: E402

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config  # noqa: E402
from routes import cletus as route  # noqa: E402


def _client():
    app = Flask(__name__)
    app.register_blueprint(route.cletus_bp)
    return app.test_client()


class DiscordStatusPayloadTest(unittest.TestCase):
    def _get(self, status):
        with mock.patch.object(cletus_discord_config, 'get_status', return_value=status):
            return _client().get('/api/cletus/discord/status')

    def test_payload_has_state_since_and_connected(self):
        res = self._get({'state': 'connected', 'detail': '', 'since': '2026-01-01T00:00:00+00:00'})
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertIn('state', body)
        self.assertIn('since', body)
        self.assertIn('connected', body)
        self.assertIs(type(body['connected']), bool)

    def test_connected_is_true_when_state_is_connected(self):
        body = self._get({'state': 'connected', 'detail': '', 'since': '2026-01-01T00:00:00+00:00'}).get_json()
        self.assertIs(body['connected'], True)
        self.assertEqual(body['state'], 'connected')
        self.assertEqual(body['since'], '2026-01-01T00:00:00+00:00')

    def test_connected_is_false_when_not_connected(self):
        for state in ('off', 'connecting', 'disconnected', 'error', 'degraded'):
            with self.subTest(state=state):
                body = self._get({'state': state, 'detail': 'x', 'since': None}).get_json()
                self.assertIs(body['connected'], False)
                self.assertEqual(body['state'], state)
                self.assertIsNone(body['since'])


class PluginPageMarkupTest(unittest.TestCase):
    ROOT = Path(__file__).parent

    def setUp(self):
        self.html = (self.ROOT / 'templates' / 'chat.html').read_text(encoding='utf-8')
        self.js = (self.ROOT / 'static' / 'cletus-status.js').read_text(encoding='utf-8')

    def test_block_and_script_carry_connected_and_since_text(self):
        self.assertIn('id="cletus-connection-status"', self.html)
        self.assertIn("'Connected since '", self.js)
        self.assertIn("'Not connected since '", self.js)
        self.assertIn('status.since', self.js)

    def test_block_has_no_fixed_width_over_375px(self):
        import re
        start = self.html.index('id="cletus-connection-status"')
        block = self.html[start:self.html.index('>', start)]
        for value in re.findall(r'(?:max-|min-)?width\s*:\s*([0-9.]+)px', block):
            self.assertLessEqual(float(value), 375)
        self.assertIn('max-width:375px', block)
        self.assertNotIn('white-space:nowrap', block.replace(' ', ''))


if __name__ == '__main__':
    unittest.main()
