import os
import tempfile
import unittest

import test_000_sandbox_home  # noqa: F401  (must run before any Cletus import)
import cletus_discord_config as cdc


class TranscriptDirTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.token_file = os.path.join(self.root, 'token.env')
        with open(self.token_file, 'w', encoding='utf-8') as f:
            f.write('DISCORD_BOT_TOKEN=abc123\n')

    def tearDown(self):
        self._tmp.cleanup()

    def _write_config(self, extra_lines=''):
        path = os.path.join(self.root, 'config.toml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(
                '[discord]\n'
                'channel_id = "111"\n'
                'owner_user_id = "222"\n'
                f'token_file = "{self.token_file}"\n'
                + extra_lines
            )
        return path

    def test_default_transcript_dir_is_under_configured_state_dir(self):
        state = os.path.join(self.root, 'state')
        path = self._write_config(f'state_dir = "{state}"\n')
        cfg = cdc.load(path)
        self.assertEqual(cfg['transcript_dir'], os.path.join(state, 'transcripts'))
        self.assertEqual(cdc.get_transcript_dir(path), os.path.join(state, 'transcripts'))

    def test_missing_key_still_loads(self):
        path = self._write_config()
        self.assertEqual(cdc.load(path)['channel_id'], '111')
        self.assertTrue(cdc.get_transcript_dir(path).endswith(os.path.join('cletus-discord', 'transcripts')))

    def test_explicit_transcript_dir_is_used(self):
        explicit = os.path.join(self.root, 'my-transcripts')
        path = self._write_config(f'transcript_dir = "{explicit}"\n')
        self.assertEqual(cdc.get_transcript_dir(path), explicit)


if __name__ == '__main__':
    unittest.main()
