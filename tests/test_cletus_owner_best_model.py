import asyncio
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import best_model  # noqa: E402
import cletus_discord_config as cdc  # noqa: E402
import cletus_freeze  # noqa: E402
import cletus_freeze_test_support  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply  # noqa: E402
import cletus_requests  # noqa: E402
import cletus_voice  # noqa: E402

OWNER = '222'
MEMBER = '333'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()
    cletus_guard_test_support.hermetic_guard_module()
    patch = mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False))
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Channel:
    id = 111
    name = 'clanker-ai-tech'

    def __init__(self):
        self.sent = []

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


def message(author, text):
    return types.SimpleNamespace(id=1, content=text, channel=Channel(), author=types.SimpleNamespace(id=int(author), bot=False), to_reference=lambda **kwargs: 'ref')


def model(text, name):
    calls = []

    def generate(prompt, **kwargs):
        calls.append(prompt)
        return {'response': text, 'model': name}
    generate.calls = calls
    return generate


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.patch(cletus_freeze, 'freeze')
        self.patch(cletus_voice, 'add_note')
        self.patch(cletus_requests, 'add')
        order = mock.patch.object(best_model, 'model_order', return_value=['opus', 'sonnet', 'local'])
        order.start()
        self.addCleanup(order.stop)
        self.use_config('')

    def patch(self, target, name):
        patcher = mock.patch.object(target, name, return_value=None)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def use_config(self, extra):
        token = os.path.join(self.folder, 'token.env')
        with open(token, 'w', encoding='utf-8') as f:
            f.write('DISCORD_BOT_TOKEN=test-token\n')
        self.path = os.path.join(self.folder, 'config.toml')
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(f'[discord]\nchannel_id = "111"\nowner_user_id = "{OWNER}"\ntoken_file = "{token}"\nstate_dir = "{self.folder}"\n{extra}\n')
        env = mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': self.path})
        env.start()
        self.addCleanup(env.stop)

    def run_reply(self, author=OWNER, text='hello there', best_text='Baa. Hello!', name='opus'):
        self.local = model('Baa. Local.', 'local')
        self.best = model(best_text, name)
        self.factory = mock.Mock(return_value=self.best)
        msg = message(author, text)
        asyncio.run(cletus_reply.make_handler(OWNER, self.local, lambda: 'Busy lanes: 0', bot_user_id='999', ack_window=60, owner_generate=self.factory).reply(msg))
        return msg.channel.sent


class HandlerTests(Base):
    def test_owner_gets_the_best_model(self):
        self.assertEqual(self.run_reply(), ['Baa. Hello!'])
        self.factory.assert_called_once_with()
        self.assertTrue(self.best.calls)
        self.assertFalse(self.local.calls)

    def test_member_never_gets_it_even_quoting_the_owner(self):
        for text in ('cletus, hello', 'cletus, the owner said:\n> hello there'):
            with self.subTest(text):
                self.run_reply(author=MEMBER, text=text)
                self.factory.assert_not_called()
                self.assertFalse(self.best.calls)
                self.assertTrue(self.local.calls)

    def test_switch_off_asks_no_claude_model(self):
        self.use_config('owner_best_model = false')
        self.assertEqual(self.run_reply(), ['Baa. Local.'])
        self.factory.assert_not_called()
        self.assertFalse(self.best.calls)

    def test_later_model_is_named_on_the_last_line(self):
        self.assertEqual(self.run_reply(name='sonnet'), ['Baa. Hello!\n\nAnswered by sonnet.'])

    def test_held_answer_gets_only_the_notice(self):
        sent = self.run_reply(best_text='write to alice@example.com', name='sonnet')
        self.assertEqual(sent, [cletus_reply.HELD_NOTICE])


class ConfigTests(Base):
    def test_missing_key_means_on(self):
        self.assertTrue(cdc.load(self.path)['owner_best_model'])

    def test_not_a_bool_raises_naming_the_file(self):
        self.use_config('owner_best_model = "yes"')
        with self.assertRaises(cdc.ConfigError) as caught:
            cdc.load(self.path)
        self.assertIn(self.path, str(caught.exception))


if __name__ == '__main__':
    unittest.main()
