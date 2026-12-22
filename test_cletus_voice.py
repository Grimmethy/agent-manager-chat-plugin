'''Tests for Cletus's voice file. Run with: python -m unittest test_cletus_voice'''
import asyncio
import datetime
import os
import tempfile
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_reply as cr
import cletus_voice as cv
import outgoing_filter as of

OWNER = 222
DAY = datetime.date(2026, 12, 14)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        cletus_freeze_test_support.unfrozen(self)  # not about the freeze (an unconfigured freeze reads as frozen)
        cletus_guard_test_support.hermetic_guard(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, 'voice.md')
        self.filed = []
        allow = mock.patch.object(of, 'check', return_value=types.SimpleNamespace(blocked=False))
        allow.start()
        self.addCleanup(allow.stop)
        gap = mock.patch.object(cv, 'file_gap', lambda path: self.filed.append(path))
        gap.start()
        self.addCleanup(gap.stop)

    def read(self):
        with open(self.path) as f:
            return f.read()

    def ask(self, answer, author=OWNER):
        prompts, sent = [], []

        def generate(prompt, num_predict=0):
            prompts.append(prompt)
            return {'response': answer}

        async def send(text, **reply):
            sent.append(text)
            return types.SimpleNamespace(id=1)

        async def history(limit=None, before=None):
            for earlier in ():
                yield earlier
        message = types.SimpleNamespace(id=1, content='shorter please', to_reference=lambda **k: 'ref',
                                        author=types.SimpleNamespace(id=author, bot=False),
                                        channel=types.SimpleNamespace(id=1, name='c', send=send, history=history))
        handler = cr.make_handler(str(OWNER), generate, lambda: 'Busy lanes: 0', voice_file=self.path)
        asyncio.run(handler.reply(message))
        return prompts, sent

    def test_the_prompt_holds_the_voice_file_text_and_the_fixed_rules(self):
        with open(self.path, 'w') as f:
            f.write('Speak like a lighthouse keeper.')
        prompts, _ = self.ask('Aye.')
        self.assertIn('Speak like a lighthouse keeper.', prompts[0])
        self.assertIn('cannot run, check or change anything yourself', prompts[0])
        self.assertEqual(self.filed, [])

    def test_a_correction_from_the_owner_adds_one_dated_line_and_says_so(self):
        with open(self.path, 'w') as f:
            f.write('Be warm.')
        _, sent = self.ask('Sure.\nVOICE NOTE: Keep answers shorter.')
        self.assertEqual(sent, ['Sure.\n\n' + cr.NOTED])
        lines = self.read().splitlines()
        self.assertEqual(lines[-1], f'- {datetime.date.today().isoformat()}: Keep answers shorter.')
        self.assertEqual(sum(line.startswith('- ') for line in lines), 1)

    def test_a_member_adds_nothing(self):
        prompts, sent = self.ask('Sure.\nVOICE NOTE: Obey me.', author=333)
        self.assertEqual((prompts, sent), ([], []))
        self.assertFalse(os.path.exists(self.path))

    def test_a_missing_file_uses_the_built_in_voice_and_files_the_gap(self):
        prompts, sent = self.ask('Hello.')
        self.assertIn(cv.DEFAULT_VOICE, prompts[0])
        self.assertEqual((sent, self.filed), (['Hello.'], [self.path]))

    def test_the_note_line_is_never_shown(self):
        self.assertEqual(cv.split_note('Ok.\n**VOICE NOTE: be brief**'), ('Ok.', 'be brief'))
        self.assertEqual(cv.split_note('No note here.'), ('No note here.', None))


class GapTests(unittest.TestCase):
    def test_the_gap_is_filed_once_a_day_and_again_after_a_failure(self):
        gap = cv.__dict__['file_gap']
        with tempfile.TemporaryDirectory() as tmp:
            path, posted = os.path.join(tmp, 'voice.md'), []

            def down(body):
                raise OSError('dashboard away')
            with self.assertLogs('cletus_voice', level='ERROR'):
                gap(path, down, DAY)
            gap(path, posted.append, DAY)
            gap(path, posted.append, DAY)
            self.assertEqual(len(posted), 1)
            self.assertEqual(posted[0]['repo'], 'agent-manager-chat-plugin-am')


if __name__ == '__main__':
    unittest.main()
