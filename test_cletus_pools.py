'''Tests for Cletus's context pools. Run with: python -m unittest test_cletus_pools'''
import asyncio
import os
import tempfile
import types
import unittest
from unittest import mock

import cletus_discord_config as cdc
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_pools as cp
import cletus_reply as cr
import cletus_voice
import outgoing_filter

OWNER = '222'


class Channel:
    name = 'x'

    def __init__(self, number, parent=None):
        self.id = number
        self.parent_id = parent
        self.sent = []

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


class Base(unittest.TestCase):
    def setUp(self):
        cletus_freeze_test_support.unfrozen(self)  # not about the freeze (an unconfigured freeze reads as frozen)
        cletus_guard_test_support.hermetic_guard(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = folder.name
        self.root = os.path.join(folder.name, 'pools')
        for pool, text in (('core', 'CORE FACTS'), ('shop', 'SHOP FACTS'), ('tech', 'TECH FACTS')):
            self.write(pool, text)
        self.map = {'1': 'shop', '2': 'tech'}
        self.filed = []
        for patch in (mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': folder.name}),
                      mock.patch.object(cletus_voice, 'load', lambda path='': ('voice', False)),
                      mock.patch.object(cletus_voice, 'file_once', lambda *a, **k: self.filed.append(a)),
                      mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, pool, text, name='about.md'):
        os.makedirs(os.path.join(self.root, pool), exist_ok=True)
        with open(os.path.join(self.root, pool, name), 'w') as f:
            f.write(text)

    def ask(self, channel):
        prompts = []

        def generate(prompt, num_predict=0):
            prompts.append(prompt)
            return {'response': 'Baa.'}
        handler = cr.make_handler(OWNER, generate=generate, status=lambda: 'idle', pools_dir=self.root,
                                  channel_pools=self.map, use_pools=True)
        msg = types.SimpleNamespace(id=1, content='hi', channel=channel, to_reference=lambda **k: 'ref',
                                    author=types.SimpleNamespace(id=int(OWNER), bot=False))
        asyncio.run(handler.reply(msg))
        return prompts[0], '\n'.join(channel.sent)


class PoolTests(Base):
    def test_two_channels_get_their_own_pool_and_the_same_core(self):
        shop, said = self.ask(Channel(1))
        tech, _ = self.ask(Channel(2))
        self.assertTrue('CORE FACTS' in shop and 'CORE FACTS' in tech)
        self.assertTrue('SHOP FACTS' in shop and 'SHOP FACTS' not in tech)
        self.assertTrue('TECH FACTS' in tech and 'TECH FACTS' not in shop)
        self.assertEqual(said, 'Baa.')

    def test_a_thread_reads_its_channels_pool_and_an_unmapped_channel_only_the_core(self):
        self.assertIn('SHOP FACTS', self.ask(Channel(9, parent=1))[0])
        prompt, said = self.ask(Channel(7))
        self.assertIn('CORE FACTS', prompt)
        self.assertNotIn('SHOP FACTS', prompt)
        self.assertEqual((said, self.filed), ('Baa.', []))

    def test_an_edit_counts_at_once(self):
        self.write('core', 'NEW FACT', 'more.md')
        self.assertIn('NEW FACT', self.ask(Channel(1))[0])

    def test_a_missing_pool_gives_the_core_only_says_so_and_files_it(self):
        self.map['1'] = 'gone'
        prompt, said = self.ask(Channel(1))
        self.assertIn('CORE FACTS', prompt)
        self.assertEqual(said, 'Baa.\n\n' + cp.MISSING_NOTE)
        self.assertEqual(len(self.filed), 1)
        self.assertIn('gone', self.filed[0][2])

    def test_a_link_or_a_path_cannot_leave_the_pools_folder(self):
        with open(os.path.join(self.tmp, 'secret.md'), 'w') as f:
            f.write('SECRET')
        os.symlink(os.path.join(self.tmp, 'secret.md'), os.path.join(self.root, 'shop', 'z.md'))
        self.assertIsNone(cp.read_pool('shop', self.root))
        for name in ('..', '../x', 'core/../..', ''):
            self.assertIsNone(cp.read_pool(name, self.root))


class SettingsTests(Base):
    def test_the_settings_name_the_pools_folder_and_each_channels_pool(self):
        token = os.path.join(self.tmp, 't.env')
        with open(token, 'w') as f:
            f.write('DISCORD_BOT_TOKEN=x\n')
        conf = os.path.join(self.tmp, 'c.toml')
        with open(conf, 'w') as f:
            f.write(f'[discord]\nchannel_id="1"\nowner_user_id="2"\ntoken_file="{token}"\npools_dir="{self.root}"\n'
                    '[pools]\n"1"="shop"\n')
        config = cdc.load(conf)
        self.assertEqual((config['pools_dir'], config['channel_pools']), (self.root, {'1': 'shop'}))
        with open(conf, 'a') as f:
            f.write('"3"=4\n')
        with self.assertRaises(cdc.ConfigError):
            cdc.load(conf)


if __name__ == '__main__':
    unittest.main()
