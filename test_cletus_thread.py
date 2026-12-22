'''Tests that Cletus keeps the thread: no earlier reply posted again, the newest message read last.
Run with: python -m unittest test_cletus_thread'''
import asyncio
import datetime
import os
import tempfile
import types
import unittest
from unittest import mock

try:
    import test_000_sandbox_home  # noqa: F401 -- first where it exists: a temporary HOME
except ImportError:
    pass
import cletus_discord_config as cdc
import cletus_echo as echo
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_history as ch
import cletus_library
import cletus_reply as cr
import cletus_voice
import outgoing_filter

OWNER = '222'
ASKED = ('Slow mode for the small bot sounds right. Before I file it: do you want a hard cap, GPU time slices, or a priority '
         'queue for it?')
ANSWER = 'No hard cap. Slow mode: it waits its turn when the GPU is busy and answers when it can.'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()
    cletus_guard_test_support.hermetic_guard_module()
    patch = mock.patch.object(cletus_voice, 'load', lambda path='': ('voice', False))
    patch.start()
    unittest.addModuleCleanup(patch.stop)


def block(speaker, words, minute=0):
    return f'[2026-12-21 04:{minute:02} UTC] {speaker} (https://discord.com/channels/1/1/{minute}):\n{words}'


HISTORY = '\n\n'.join([block('owner', 'What about a small model in the room?'), block('you (Cletus)', ASKED, 1)])


def model(*replies):
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': replies[min(len(calls), len(replies)) - 1]}
    generate.calls = calls
    return generate


class RepeatTests(unittest.TestCase):
    def test_an_earlier_post_with_a_little_added_is_the_same_post(self):
        for draft in (ASKED, f'Always yes.\n{ASKED}', f'{ASKED}\n(Passed to my handler.)', ASKED.replace('sounds right', 'sounds good')):
            self.assertTrue(echo.repeats(draft, HISTORY, ANSWER), draft)

    def test_new_words_short_lines_asked_repeats_and_other_speakers_pass(self):
        new = 'Got it: no hard cap, and it waits its turn while the GPU is busy. I will write it up that way for the handler.'
        self.assertFalse(echo.repeats(new, HISTORY, ANSWER))
        self.assertFalse(echo.repeats(ASKED, HISTORY, 'can you repeat that?'))
        self.assertFalse(echo.repeats('Yes, will do.', block('you (Cletus)', 'Yes, will do.'), ANSWER))
        self.assertFalse(echo.repeats(ASKED, block('member you (Cletus)', ASKED), ANSWER))

    def test_a_long_reply_sent_in_parts_is_known_as_one(self):
        first, second = ASKED[:60], ASKED[60:]
        parts = '\n\n'.join([block('you (Cletus)', first, 1), block('you (Cletus), checked result from your handler', second, 2)])
        self.assertTrue(echo.repeats(f'{first}\n{second}', parts, ANSWER))

    def test_a_repeated_post_is_drafted_again_then_withheld_keeping_the_pass_line(self):
        generate = model(ASKED, 'Understood, no hard cap.')
        with self.assertLogs('cletus_echo', 'WARNING'):
            answer = echo.guard(generate, ANSWER, HISTORY)('X\n\nCletus:', num_predict=5)
        self.assertEqual(answer['response'], 'Understood, no hard cap.')
        self.assertIn(echo.POSTED_AGAIN, generate.calls[1])
        with self.assertLogs('cletus_echo', 'WARNING'):
            answer = echo.guard(model(f'{ASKED}\nPASS: file slow mode'), ANSWER, HISTORY)('X\n\nCletus:', num_predict=5)
        self.assertEqual(answer['response'], f'{echo.REPEAT_NOTICE}\nPASS: file slow mode')


class Channel:
    id = 111
    name = 'clanker-ai-tech'

    def __init__(self):
        self.sent = []

    async def history(self, limit=None, before=None):
        when = datetime.datetime(2026, 12, 21, 4, 7)
        yield types.SimpleNamespace(id=9, content=ASKED, author=types.SimpleNamespace(id=900, display_name='Cletus'),
                                    jump_url='https://discord.com/channels/1/1/9', created_at=when)

    @property
    def guild(self):
        return types.SimpleNamespace(me=types.SimpleNamespace(id=900))

    async def send(self, text, **reply):
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


class RecordedThreadTests(unittest.TestCase):
    '''The thread of 2026-12-21: Cletus asked, the owner answered, the model drafted the question again.'''

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': folder.name}),
                      mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False, categories=[])),
                      mock.patch.object(cletus_library, '_config', lambda path: {'packages': ''}),
                      mock.patch.object(cletus_library, '_index', lambda config, package: {'ff/plan': 'THE PLAN PAGE'}),
                      mock.patch.object(cletus_library, '_open', lambda config, package, slug: 'PAGE TEXT')):
            patch.start()
            self.addCleanup(patch.stop)
        cdc.set_status('connected')

    def run_thread(self, author, content, *replies):
        channel, generate = Channel(), model(*replies)
        msg = types.SimpleNamespace(id=1, content=content, channel=channel, to_reference=lambda **k: 'ref',
                                    author=types.SimpleNamespace(id=int(author), bot=False, display_name='N'))
        with mock.patch.object(cr.cletus_requests, 'add'):
            asyncio.run(cr.make_handler(OWNER, generate, lambda: 'Busy lanes: 0', library='lib').reply(msg))
        return channel.sent, generate.calls

    def test_the_owner_is_not_asked_again_what_he_just_answered(self):
        with self.assertLogs('cletus_echo', 'WARNING'):
            sent, calls = self.run_thread(OWNER, ANSWER, ASKED, 'Understood: no hard cap, slow mode.')
        self.assertEqual(sent, ['Understood: no hard cap, slow mode.'])
        self.assertIn('never ask again what a later message answered', calls[0])

    def test_the_newest_message_comes_after_the_pages_for_the_owner_and_a_member(self):
        for author, content, start in ((OWNER, ANSWER, f'The owner now says: {ANSWER}'), ('5', f'cletus, {ANSWER}', f'Member: cletus, {ANSWER}')):
            sent, calls = self.run_thread(author, content, 'READ: ff/plan', 'Fine.')
            for prompt, pages in zip(calls, ('THE PLAN PAGE', 'PAGE TEXT')):
                self.assertTrue(prompt.endswith(f'{start}\n\nCletus:'), prompt[-300:])
                self.assertLess(prompt.index(pages), prompt.index(start))
            self.assertEqual(sent, ['Fine.'])

    def test_a_member_is_not_given_an_earlier_post_again(self):
        with self.assertLogs('cletus_echo', 'WARNING'):
            sent, _calls = self.run_thread('5', f'cletus, {ANSWER}', ASKED)
        self.assertEqual(sent, [echo.REPEAT_NOTICE])


if __name__ == '__main__':
    unittest.main()
