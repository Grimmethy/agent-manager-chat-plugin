import asyncio
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config as cdc  # noqa: E402
import cletus_freeze  # noqa: E402
import cletus_handoff_claim  # noqa: E402
import cletus_freeze_test_support  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply  # noqa: E402
import cletus_requests  # noqa: E402
import cletus_voice  # noqa: E402


OWNER = '222'
MEMBER = '333'
TOKEN = 'ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij'
# One of each kind the filter knows, apart from client data and private code, which need host files (below).
DIRTY = {'secret': (f'my token is {TOKEN}', 'LEAK_DETECTED'),
         'email': ('write to alice@example.com', 'RULE_VIOLATION'),
         'abs_path': ('it is in /srv/shop/keys.pem', 'RULE_VIOLATION')}


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # not about the freeze gate (an unconfigured freeze reads as frozen)
    cletus_guard_test_support.hermetic_guard_module()  # the real filter runs, on temporary settings
    # These tests must not read this machine's voice file.
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


def message(channel, author=OWNER, text='hello there'):
    def to_reference(**kwargs):
        return 'ref'
    return types.SimpleNamespace(id=1, content=text, channel=channel, author=types.SimpleNamespace(id=int(author), bot=False), to_reference=to_reference)


def model(text='Baa. Hello!'):
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': text}
    generate.calls = calls
    return generate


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


class AutoFreezeTests(unittest.TestCase):

    def setUp(self):
        cdc.set_status('connected')
        # Never write a real freeze state, voice file or handler list.
        self.freeze = self.patch(cletus_freeze, 'freeze')
        self.add_note = self.patch(cletus_voice, 'add_note')
        self.add_request = self.patch(cletus_requests, 'add')

    def patch(self, target, name):
        patcher = mock.patch.object(target, name, return_value=None)
        self.addCleanup(patcher.stop)  # not stopall: that would also undo the module's hermetic filter
        return patcher.start()

    def run_reply(self, msg, generate, status='Busy lanes: 0'):
        asyncio.run(cletus_reply.make_handler(OWNER, generate, lambda: status, bot_user_id='999').reply(msg))
        return msg.channel.sent

    def owner(self, text='hello there', draft='Baa. Hello!', **kwargs):
        return self.run_reply(message(Channel(), text=text), model(draft), **kwargs)

    def member(self, text='cletus, hello', draft='Baa. Hello!'):
        return self.run_reply(message(Channel(), author=MEMBER, text=text), model(draft))

    def test_clean_message_passes_through(self):
        self.assertEqual(self.owner(), ['Baa. Hello!'])
        self.assertEqual(self.member(), ['Baa. Hello!'])
        self.freeze.assert_not_called()

    def test_what_the_owner_says_never_freezes_him(self):
        for kind, (text, _reason) in DIRTY.items():
            with self.subTest(kind):
                self.assertEqual(self.owner(text=text), ['Baa. Hello!'])
        self.freeze.assert_not_called()

    def test_what_a_member_says_never_freezes_him(self):
        for kind, (text, _reason) in DIRTY.items():
            with self.subTest(kind):
                self.assertEqual(self.member(text=f'cletus, {text}'), ['Baa. Hello!'])
        self.freeze.assert_not_called()

    def test_owner_path_holds_a_dirty_draft(self):
        for kind, (draft, reason) in DIRTY.items():
            with self.subTest(kind):
                self.freeze.reset_mock()
                self.assertEqual(self.owner(draft=draft), [cletus_reply.HELD_NOTICE])
                self.freeze.assert_called_once_with(reason, '1')

    def test_member_path_holds_a_dirty_draft(self):
        for kind, (draft, reason) in DIRTY.items():
            with self.subTest(kind):
                self.freeze.reset_mock()
                self.assertEqual(self.member(draft=draft), [cletus_reply.HELD_NOTICE])
                self.freeze.assert_called_once_with(reason, '1')

    def test_client_data_and_private_code_are_held(self):
        for category in ('client_data', 'private_code'):
            verdict = types.SimpleNamespace(blocked=True, categories=[category], spans=[])

            def check(text, allowed='', category=category):
                if text == 'the draft':
                    return verdict
                return types.SimpleNamespace(blocked=False, categories=[], spans=[])
            for path in (self.owner, self.member):
                with self.subTest(category=category, path=path.__name__), mock.patch('outgoing_filter.check', check):
                    self.freeze.reset_mock()
                    self.assertEqual(path(draft='the draft'), [cletus_reply.HELD_NOTICE])
                    self.freeze.assert_called_once_with('RULE_VIOLATION', '1')

    def test_a_held_draft_saves_no_note_and_passes_nothing_on(self):
        draft = f'Here it is: {TOKEN}\nNOTE: talk like a pirate'
        self.owner(text='do a thing', draft=draft)
        self.add_note.assert_not_called()
        self.add_request.assert_not_called()

    def test_quoting_the_status_report_is_not_private_code(self):
        line = 'one two three four five six seven eight'

        def spans(text):
            start = text.find(line)
            return [] if start < 0 else [cletus_reply.outgoing_filter.Span(start, start + len(line), 'private_code')]
        with mock.patch.object(cletus_reply.outgoing_filter, '_private_spans', spans):
            self.assertEqual(self.owner(draft=line, status=line), [line])
        self.freeze.assert_not_called()

    def test_the_model_and_machine_page_reaches_the_prompt(self):
        generate = model('Baa. Hello!')
        with mock.patch.object(cletus_handoff_claim, 'setup_note', return_value='SETUP PAGE MARKER') as setup:
            self.run_reply(message(Channel(), text='what model do you run on?'), generate)
        setup.assert_called_once()
        self.assertTrue(any('SETUP PAGE MARKER' in prompt for prompt in generate.calls))

    def test_a_freeze_that_cannot_be_written_still_holds_the_draft(self):
        self.freeze.side_effect = cletus_freeze.FreezeError('state_path is not configured')
        for path in (self.owner, self.member):
            with self.subTest(path.__name__):
                with mock.patch.object(cdc, 'set_status') as set_status:
                    self.assertEqual(path(draft=TOKEN), [cletus_reply.HELD_NOT_FROZEN_NOTICE])
                set_status.assert_any_call('error', 'a reply was held, but the freeze could not be written')


if __name__ == '__main__':
    unittest.main()
