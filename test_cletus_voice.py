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

    def test_a_voice_file_replaces_the_built_in_voice_in_the_prompt(self):
        with open(self.path, 'w') as f:
            f.write('Speak like a lighthouse keeper.')
        prompts, _ = self.ask('Aye.')
        self.assertNotIn(cv.DEFAULT_VOICE, prompts[0])

    def test_an_empty_note_writes_nothing_and_leaves_the_file_alone(self):
        with open(self.path, 'w') as f:
            f.write('Be warm.')
        self.ask('Sure.\nVOICE NOTE:')
        self.assertEqual(self.read(), 'Be warm.')

    def test_text_after_a_note_in_the_middle_of_a_reply_is_kept(self):
        self.assertEqual(cv.split_note('Before.\nVOICE NOTE: be brief\nAfter.'), ('Before.\nAfter.', 'be brief'))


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


# Mutant -> killing test. The mutant list was not in the task record, so this list is reconstructed from the plan.
# load: empty file kept as text          -> test_an_empty_file_counts_as_missing
# load: undecodable file kept as text    -> test_an_undecodable_file_counts_as_missing
# load: text not stripped / not returned -> test_a_file_with_text_is_loaded_and_stripped
# split_note: first note not chosen     -> test_the_first_of_several_notes_is_returned_and_all_are_removed
# split_note: marker line kept in reply -> test_the_first_of_several_notes_is_returned_and_all_are_removed
# split_note: blank note returned       -> test_a_blank_note_is_not_returned
# split_note: marker case-sensitive     -> test_the_marker_is_matched_in_any_case
# add_note: note before default voice   -> test_a_missing_file_gets_the_built_in_voice_before_the_note
# add_note: existing text overwritten   -> test_an_existing_file_keeps_its_text_and_gets_one_line_added
# file_once: same day filed twice       -> test_a_second_call_the_same_day_files_nothing
# file_once: next day not filed         -> test_the_next_day_files_again
# file_gap: marker not beside the file  -> test_the_gap_marker_sits_beside_the_voice_file


class VoiceFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.path = os.path.join(self.dir, 'voice.md')

    def test_an_empty_file_counts_as_missing(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('   \n')
        self.assertEqual(cv.load(self.path), (cv.DEFAULT_VOICE, True))

    def test_an_undecodable_file_counts_as_missing(self):
        with open(self.path, 'wb') as f:
            f.write(b'\xff\xfe\xfa bad')
        self.assertEqual(cv.load(self.path), (cv.DEFAULT_VOICE, True))

    def test_a_file_with_text_is_loaded_and_stripped(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('  Be warm.\n')
        self.assertEqual(cv.load(self.path), ('Be warm.', False))

    def test_the_first_of_several_notes_is_returned_and_all_are_removed(self):
        reply, note = cv.split_note('Ok.\nVOICE NOTE: first\nMore.\nVOICE NOTE: second')
        self.assertEqual(note, 'first')
        self.assertEqual(reply, 'Ok.\nMore.')
        self.assertNotIn('VOICE NOTE', reply)

    def test_a_blank_note_is_not_returned(self):
        reply, note = cv.split_note('Ok.\nVOICE NOTE:   \nVOICE NOTE: real one')
        self.assertEqual((reply, note), ('Ok.', 'real one'))

    def test_the_marker_is_matched_in_any_case(self):
        self.assertEqual(cv.split_note('voice note: be kind'), ('', 'be kind'))

    def test_a_missing_file_gets_the_built_in_voice_before_the_note(self):
        cv.add_note(self.path, 'Keep it short.', today=DAY)
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual(f.read(), cv.DEFAULT_VOICE + '\n\n- 2026-12-14: Keep it short.')

    def test_an_existing_file_keeps_its_text_and_gets_one_line_added(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('Be warm.')
        cv.add_note(self.path, 'Keep it short.', today=DAY)
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual(f.read(), 'Be warm.\n- 2026-12-14: Keep it short.')

    def test_a_non_utf8_file_keeps_its_original_bytes_and_gets_one_line_added(self):
        original = b'Be warm \x93quoted\x94.\n'
        with open(self.path, 'wb') as f:
            f.write(original)
        cv.add_note(self.path, 'Keep it short.', today=DAY)
        with open(self.path, 'rb') as f:
            data = f.read()
        self.assertTrue(data.startswith(original))
        self.assertEqual(data, original + b'\n- 2026-12-14: Keep it short.')
        self.assertNotIn(cv.DEFAULT_VOICE.encode('utf-8'), data)


    def test_a_correction_after_several_dated_lines_keeps_them_all_in_order(self):
        earlier = 'Be warm.\n- 2026-12-01: Keep it short.\n- 2026-12-05: Say so when unsure.'
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(earlier)
        cv.add_note(self.path, 'Use fewer lists.', today=DAY)
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual(f.read(), earlier + '\n- 2026-12-14: Use fewer lists.')

    def test_the_note_is_dated_from_the_clock_not_a_fixed_day(self):
        with mock.patch.object(cv, 'datetime') as dt:
            dt.date.today.return_value = DAY
            cv.add_note(self.path, 'Be kind.')
        with open(self.path, encoding='utf-8') as f:
            self.assertTrue(f.read().endswith('\n- 2026-12-14: Be kind.'))


class GapFilingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.marker = os.path.join(self.dir, 'voice.md.gap-filed')

    def test_a_second_call_the_same_day_files_nothing(self):
        posted = []
        cv.file_once(self.marker, 'Title', 'text', posted.append, DAY)
        cv.file_once(self.marker, 'Title', 'text', posted.append, DAY)
        self.assertEqual(len(posted), 1)
        self.assertEqual((posted[0]['title'], posted[0]['text']), ('Title', '2026-12-14: text'))
        with open(self.marker, encoding='utf-8') as f:
            self.assertEqual(f.read(), '2026-12-14')

    def test_the_next_day_files_again(self):
        posted = []
        cv.file_once(self.marker, 'Title', 'text', posted.append, DAY)
        cv.file_once(self.marker, 'Title', 'text', posted.append, DAY + datetime.timedelta(days=1))
        self.assertEqual(len(posted), 2)
        self.assertEqual(posted[1]['text'], '2026-12-15: text')

    def test_the_gap_marker_sits_beside_the_voice_file(self):
        posted = []
        path = os.path.join(self.dir, 'voice.md')
        cv.file_gap(path, posted.append, DAY)
        with open(path + '.gap-filed', encoding='utf-8') as f:
            self.assertEqual(f.read(), '2026-12-14')
        self.assertIn(path, posted[0]['text'])


if __name__ == '__main__':
    unittest.main()
