'''Tests for cletus_discord_config.py: the ack window default, required and numeric settings,
token reading, and the rule that no error message or status carries the token.

Every test writes its own temp config and points CLETUS_DISCORD_CONFIG at it, so no test reads
~/.config, touches Discord, or calls a model.

Mutants these tests kill (each fails under the named change):
  - ack_window_seconds default changed from 10 (test_missing_file_gives_default_ack_window)
  - ack_window_seconds ignoring the configured [discord] value (test_configured_ack_window_is_used)
  - required-key check dropped or the key name changed (test_missing_required_key_is_named)
  - isdigit check on channel_id removed (test_non_numeric_channel_id_is_rejected)
  - token quote stripping removed (test_token_quotes_are_removed)
  - get_status returning the internal dict (test_get_status_returns_a_copy)
  - token echoed into an error message (test_errors_never_contain_the_token)
'''
import os
import tempfile
import unittest
from unittest import mock

import cletus_discord_config as cdc

TOKEN = 'DUMMY-TOKEN-0123456789'


class DiscordConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.token_file = os.path.join(self.root, 'token.env')
        with open(self.token_file, 'w', encoding='utf-8') as f:
            f.write(f'DISCORD_BOT_TOKEN="{TOKEN}"\n')
        self.config = os.path.join(self.root, 'config.toml')
        env = mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': self.config})
        env.start()
        self.addCleanup(env.stop)

    def _write_config(self, channel_id='111', owner_user_id='222', extra_lines='', drop=()):
        lines = []
        if 'channel_id' not in drop:
            lines.append(f'channel_id = "{channel_id}"\n')
        if 'owner_user_id' not in drop:
            lines.append(f'owner_user_id = "{owner_user_id}"\n')
        if 'token_file' not in drop:
            lines.append(f'token_file = "{self.token_file}"\n')
        with open(self.config, 'w', encoding='utf-8') as f:
            f.write('[discord]\n' + ''.join(lines) + extra_lines)

    def test_missing_file_gives_default_ack_window(self):
        self.assertFalse(os.path.exists(self.config))
        self.assertEqual(cdc.ack_window_seconds(), 10)
        self.assertEqual(cdc.ack_window_seconds(), cdc.ACK_WINDOW_DEFAULT)

    def test_configured_ack_window_is_used(self):
        self._write_config(extra_lines='ack_window_seconds = 25\n')
        self.assertEqual(cdc.ack_window_seconds(), 25)

    def test_missing_required_key_is_named(self):
        for key in ('channel_id', 'owner_user_id', 'token_file'):
            with self.subTest(key=key):
                self._write_config(drop=(key,))
                with self.assertRaises(cdc.ConfigError) as ctx:
                    cdc.load()
                self.assertIn(key, str(ctx.exception))

    def test_non_numeric_channel_id_is_rejected(self):
        self._write_config(channel_id='abc')
        with self.assertRaises(cdc.ConfigError) as ctx:
            cdc.load()
        self.assertIn('channel_id', str(ctx.exception))

    def test_token_quotes_are_removed(self):
        self._write_config()
        self.assertEqual(cdc.load()['token'], TOKEN)
        self.assertEqual(cdc._read_token(self.token_file, 'DISCORD_BOT_TOKEN'), TOKEN)

    def test_get_status_returns_a_copy(self):
        cdc.set_status('connecting', 'testing')
        snapshot = cdc.get_status()
        snapshot['state'] = 'tampered'
        self.assertNotEqual(cdc.get_status()['state'], 'tampered')
        self.assertEqual(cdc.get_status()['state'], 'connecting')

    def test_errors_never_contain_the_token(self):
        self._write_config(channel_id='abc')
        with self.assertRaises(cdc.ConfigError) as ctx:
            cdc.load()
        self.assertNotIn(TOKEN, str(ctx.exception))
        self._write_config()
        with open(self.token_file, 'w', encoding='utf-8') as f:
            f.write(f'OTHER_KEY="{TOKEN}"\n')
        with self.assertRaises(cdc.ConfigError) as ctx:
            cdc.load()
        self.assertNotIn(TOKEN, str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
