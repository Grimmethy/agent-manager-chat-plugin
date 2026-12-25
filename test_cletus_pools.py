'''Tests for Cletus's context pools. Run with: python -m unittest test_cletus_pools'''
import asyncio
import datetime
import os
import tempfile
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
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

    def ask(self, channel, author=OWNER, content='hi', library=''):
        prompts = []

        def generate(prompt, num_predict=0):
            prompts.append(prompt)
            return {'response': 'Baa.'}
        handler = cr.make_handler(OWNER, generate=generate, status=lambda: 'idle', pools_dir=self.root,
                                  channel_pools=self.map, use_pools=True, library=library)
        msg = types.SimpleNamespace(id=1, content=content, channel=channel, to_reference=lambda **k: 'ref', mentions=[], reference=None,
                                    webhook_id=None, author=types.SimpleNamespace(id=int(author), bot=False))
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

    def test_a_dot_or_spaced_folder_name_is_refused(self):
        self.write('.hid', 'HIDDEN')
        self.write('my pool', 'SPACED')
        self.assertIsNone(cp.read_pool('.hid', self.root))
        self.assertIsNone(cp.read_pool('my pool', self.root))

    def test_files_join_in_name_order_with_a_blank_line_between(self):
        self.write('ordered', 'B TEXT', 'b.md')
        self.write('ordered', 'A TEXT', 'a.md')
        real_listdir = os.listdir

        def unsorted(path):
            names = real_listdir(path)
            return sorted(names, reverse=True) if path.endswith('ordered') else names
        with mock.patch.object(os, 'listdir', unsorted):
            self.assertEqual(cp.read_pool('ordered', self.root), 'A TEXT\n\nB TEXT')

    def test_an_empty_pool_reads_as_none_not_an_empty_string(self):
        os.makedirs(os.path.join(self.root, 'empty'))
        self.write('blank', '   \n')
        self.assertIsNone(cp.read_pool('empty', self.root))
        self.assertIsNone(cp.read_pool('blank', self.root))


class AudienceTests(Base):
    def test_a_member_reads_the_built_in_core_and_the_open_pages_only(self):
        self.write('open', 'OPEN PAGE')
        prompt = self.ask(Channel(1), author='5', content='cletus, hi')[0]
        self.assertIn('OPEN PAGE', prompt)
        self.assertIn(cp.read_pool('core', cp.BUILT_IN_DIR), prompt)
        for private in ('CORE FACTS', 'SHOP FACTS'):
            self.assertNotIn(private, prompt)

    def test_the_owner_reads_the_shipped_core_the_local_pools_and_the_open_pages(self):
        self.write('open', 'OPEN PAGE')
        prompt, said = self.ask(Channel(1))
        for text in (cp.read_pool('core', cp.BUILT_IN_DIR), 'CORE FACTS', 'SHOP FACTS', 'OPEN PAGE'):
            self.assertIn(text, prompt)
        self.assertEqual(said, 'Baa.')

    def test_with_no_folder_set_the_owners_pools_come_from_this_machines_config(self):
        with mock.patch.object(cp, 'DEFAULT_DIR', self.root):
            self.assertIn('CORE FACTS', cp.load('1', '', self.map)[0])


class Talk(Channel):
    """A channel with one earlier message."""

    def __init__(self, fail=False):
        super().__init__(1)
        self.fail = fail

    async def history(self, limit=None, before=None):
        if self.fail:
            raise RuntimeError('no history')
        yield types.SimpleNamespace(id=7, content='I grow tomatoes', clean_content='I grow tomatoes', attachments=[], embeds=[], stickers=[],
                                    author=types.SimpleNamespace(id=5, display_name='Nilla', bot=False), jump_url='https://discord.com/channels/1/1/7',
                                    created_at=datetime.datetime(2026, 12, 20), reference=None)


class MemberHistoryTests(Base):
    def test_a_members_answer_is_given_the_earlier_messages(self):
        prompt, said = self.ask(Talk(), author='5', content='cletus, what did I say?')
        self.assertIn('I grow tomatoes', prompt)
        self.assertIn(cr.MEMBER_HISTORY_END, prompt)
        self.assertLess(prompt.index('I grow tomatoes'), prompt.index(cr.MEMBER_INSTRUCTION))
        self.assertEqual(said, 'Baa.')

    def test_a_member_is_still_answered_when_the_history_cannot_be_read(self):
        prompt, said = self.ask(Talk(fail=True), author='5', content='cletus, hi')
        self.assertNotIn('CHAT HISTORY', prompt)
        self.assertEqual(said, 'Baa.\n\n' + cr.NO_HISTORY_NOTE)
        self.assertEqual([a[1] for a in self.filed], ['Cletus cannot read the earlier messages of a channel'])


class LibraryWiringTests(Base):
    def test_the_owner_gets_his_list_and_a_member_the_approved_one(self):
        seen = []
        with mock.patch.object(cr.cletus_library, '_config', lambda path: {'packages': ''} if path == 'lib' else None), \
                mock.patch.object(cr.cletus_library, '_index', lambda config, package: {package: 'A PAGE'}):
            for author in (OWNER, '5'):
                seen.append(self.ask(Channel(1), author=author, content='cletus, hi', library='lib')[0])
        self.assertIn('cletus : A PAGE', seen[0])
        self.assertIn('cletus-open : A PAGE', seen[1])


class ProfessionTests(Base):
    def test_owner_and_member_are_answered_as_conversational(self):
        for author in (OWNER, '5'):
            self.assertIn('You are Conversational', self.ask(Channel(1), author=author, content='cletus, hi')[0])

    def test_an_unreadable_profile_means_no_answer_and_a_dashboard_note(self):
        self.addCleanup(cdc.set_status, cdc.get_status()['state'])
        self.assertIsNone(cr.cletus_persona.load(os.path.join(self.tmp, 'conversational.json')))
        with mock.patch.object(cr.cletus_persona, 'load', lambda: None):
            for author in (OWNER, '5'):
                channel = Channel(1)
                handler = cr.make_handler(OWNER, generate=lambda *a, **k: self.fail('answered'), status=lambda: 'idle')
                msg = types.SimpleNamespace(id=1, content='cletus, hi', channel=channel, to_reference=lambda **k: 'ref', mentions=[],
                                            reference=None, webhook_id=None, author=types.SimpleNamespace(id=int(author), bot=False))
                asyncio.run(handler.reply(msg))
                self.assertEqual(channel.sent, [])
        self.assertEqual(cdc.get_status()['state'], 'error')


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
