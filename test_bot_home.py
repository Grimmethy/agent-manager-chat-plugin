import os
import tempfile
import unittest

import cletus_discord_config as cdc
from bot_home import (BotHomeError, CLETUS_CONFIG_DIR, CLETUS_POOLS_DIR, CLETUS_STATE_DIR,
                      CLETUS_VOICE_FILE, _cletus_folders, bot_statuses, load, start)


def real(path):
    return os.path.realpath(os.path.expanduser(path))


class BotHomeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self._tmp.name)
        self.root = os.path.join(self.tmp, 'bots')
        os.makedirs(self.root)
        self.cletus_config = self._write_cletus()

    def tearDown(self):
        self._tmp.cleanup()

    def _token(self, name, text):
        path = os.path.join(self.tmp, name + '.env')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return path

    def _write_cletus(self):
        tok = self._token('cletus', 'DISCORD_BOT_TOKEN=cletus-secret-token\n')
        cfg_dir = os.path.join(self.tmp, 'cletus')
        os.makedirs(cfg_dir)
        path = os.path.join(cfg_dir, 'config.toml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('[discord]\ntoken_file = %r\nowner_user_id = "111"\nchannel_id = "222"\n' % tok)
        return path

    def _bot(self, name, extra='', token='DISCORD_BOT_TOKEN=secret-token-value\n'):
        os.makedirs(os.path.join(self.root, name), exist_ok=True)
        tok = self._token(name, token)
        with open(os.path.join(self.root, name, 'bot.toml'), 'w', encoding='utf-8') as f:
            f.write('token_file = %r\nowner_user_id = "111"\nchannel_id = "222"\n%s' % (tok, extra))
        return tok

    def test_cletus_resolves_to_today_paths(self):
        folders = _cletus_folders({}, CLETUS_CONFIG_DIR)
        self.assertEqual(folders['config_folder'], real(CLETUS_CONFIG_DIR))
        self.assertEqual(real(CLETUS_CONFIG_DIR), real(os.path.dirname(cdc.CONFIG_PATH)))
        self.assertEqual(folders['state_folder'], real(cdc.DEFAULT_STATE_DIR))
        self.assertEqual(folders['notes_folder'], real(os.path.join(cdc.DEFAULT_STATE_DIR, 'transcripts')))
        self.assertEqual(folders['voice_file'], real(CLETUS_VOICE_FILE))
        self.assertEqual(folders['pages'], (real(CLETUS_POOLS_DIR),))
        home = load('cletus', self.root, self.cletus_config)
        self.assertEqual(home.owner_id, '111')
        self.assertEqual(home.channel_ids, ('222',))
        self.assertEqual(home.state_folder, real(CLETUS_STATE_DIR))

    def test_two_bots_share_no_folder(self):
        self._bot('alpha')
        self._bot('beta')
        a = load('alpha', self.root, self.cletus_config)
        b = load('beta', self.root, self.cletus_config)
        self.assertEqual(set(a.folders()) & set(b.folders()), set())

    def test_two_non_cletus_bots_sharing_a_notes_folder_is_an_overlap(self):
        shared = os.path.join(self.tmp, 'shared-notes')
        self._bot('alpha', 'notes_folder = %r\n' % shared)
        self._bot('beta', 'notes_folder = %r\n' % shared)
        with self.assertRaises(BotHomeError) as cm:
            load('alpha', self.root, self.cletus_config)
        self.assertIn('alpha', str(cm.exception))
        self.assertIn('beta', str(cm.exception))

    def test_two_non_cletus_bots_sharing_a_state_folder_is_an_overlap(self):
        shared = os.path.join(self.tmp, 'shared-state')
        self._bot('alpha', 'state_folder = %r\n' % shared)
        self._bot('beta', 'state_folder = %r\n' % shared)
        with self.assertRaises(BotHomeError) as cm:
            load('alpha', self.root, self.cletus_config)
        self.assertIn('alpha', str(cm.exception))
        self.assertIn('beta', str(cm.exception))

    def test_state_folder_inside_another_bot_folder_is_an_overlap(self):
        self._bot('alpha')
        inner = os.path.join(self.root, 'alpha', 'inner')
        self._bot('beta', 'state_folder = %r\n' % inner)
        with self.assertRaises(BotHomeError) as cm:
            load('beta', self.root, self.cletus_config)
        self.assertIn('alpha', str(cm.exception))

    def test_bad_bot_name_is_refused_before_any_path(self):
        for bad in ('../x', 'a/b', '.', '..', 'Alpha', ''):
            with self.subTest(name=bad):
                with self.assertRaises(BotHomeError):
                    load(bad, self.root, self.cletus_config)

    def test_missing_token_file_is_named_and_value_free(self):
        self._bot('alpha', token='OTHER=SECRETTOKEN-XYZ\n')
        with self.assertRaises(BotHomeError) as cm:
            load('alpha', self.root, self.cletus_config)
        self.assertIn('DISCORD_BOT_TOKEN', str(cm.exception))
        self.assertNotIn('SECRETTOKEN', str(cm.exception))

    def test_unreadable_token_file_is_named_by_path(self):
        tok = self._bot('alpha')
        os.remove(tok)
        with self.assertRaises(BotHomeError) as cm:
            load('alpha', self.root, self.cletus_config)
        self.assertIn('token_file cannot be read', str(cm.exception))
        self.assertIn(tok, str(cm.exception))

    def test_missing_owner_is_named_and_token_value_free(self):
        tok = self._token('alpha', 'DISCORD_BOT_TOKEN=SECRETTOKEN-ABC\n')
        os.makedirs(os.path.join(self.root, 'alpha'))
        with open(os.path.join(self.root, 'alpha', 'bot.toml'), 'w', encoding='utf-8') as f:
            f.write('token_file = %r\nchannel_id = "222"\n' % tok)
        with self.assertRaises(BotHomeError) as cm:
            load('alpha', self.root, self.cletus_config)
        self.assertIn('owner_user_id', str(cm.exception))
        self.assertNotIn('SECRETTOKEN', str(cm.exception))

    def test_start_marks_failed_bot_off_with_reason(self):
        tok = self._bot('alpha')
        os.remove(tok)
        self.assertIsNone(start('alpha', self.root, self.cletus_config))
        status = {s['name']: s for s in bot_statuses()}
        self.assertEqual(status['alpha']['state'], 'off')
        self.assertIn('token_file cannot be read', status['alpha']['reason'])

    def test_overlap_turns_both_bots_off(self):
        shared = os.path.join(self.tmp, 'shared-notes')
        self._bot('alpha', 'notes_folder = %r\n' % shared)
        self._bot('beta', 'notes_folder = %r\n' % shared)
        self.assertIsNone(start('alpha', self.root, self.cletus_config))
        status = {s['name']: s for s in bot_statuses()}
        self.assertEqual(status['alpha']['state'], 'off')
        self.assertEqual(status['beta']['state'], 'off')
        self.assertIn('alpha', status['beta']['reason'])


if __name__ == '__main__':
    unittest.main()
