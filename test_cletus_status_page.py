"""Tests for the Cletus Discord status payload and the plugin-page status block (FF-7 step 3).

Run: .venv/bin/python -m unittest test_cletus_status_page
"""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

from flask import Flask  # noqa: E402

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config  # noqa: E402
from routes import cletus as route  # noqa: E402

TEMPLATE = Path(__file__).parent / 'templates' / 'chat.html'
Since = '2026-01-01T00:00:00+00:00'


def _client():
    app = Flask(__name__)
    app.register_blueprint(route.cletus_bp)
    return app.test_client()


class DiscordStatusPayloadTest(unittest.TestCase):
    def _get(self, status):
        with mock.patch.object(cletus_discord_config, 'get_status', return_value=status):
            return _client().get('/api/cletus/discord/status')

    def test_connected_state_gives_connected_true_with_state_and_since(self):
        body = self._get({'state': 'connected', 'detail': '', 'since': Since}).get_json()
        self.assertEqual(body['state'], 'connected')
        self.assertEqual(body['since'], Since)
        self.assertIs(body['connected'], True)

    def test_other_states_give_connected_false(self):
        for state in ['off', 'connecting', 'disconnected', 'error']:
            body = self._get({'state': state, 'detail': 'x', 'since': Since}).get_json()
            self.assertEqual(body['state'], state)
            self.assertIs(body['connected'], False, state)


class PluginPageMarkupTest(unittest.TestCase):
    def setUp(self):
        self.html = TEMPLATE.read_text(encoding='utf-8')

    def test_markup_has_both_phrases_and_the_state_field(self):
        self.assertIn('Connected since', self.html)
        self.assertIn('Not connected', self.html)
        self.assertIn('status.connected', self.html)
        self.assertIn('status.since', self.html)
        self.assertIn('status.state', self.html)

    def test_status_block_has_no_fixed_width_over_375px(self):
        block = re.search(r'<div id="cletus-connection-status"[^>]*>', self.html)
        self.assertIsNotNone(block)
        widths = re.findall(r'(?<![-\w])width\s*:\s*(\d+(?:\.\d+)?)px', block.group(0))
        for w in widths:
            self.assertLessEqual(float(w), 375.0)
        self.assertIn('max-width:375px', block.group(0).replace(' ', ''))


if __name__ == '__main__':
    unittest.main()
