'''Tests that a reply never repeats the message back. Run with: python -m unittest test_cletus_echo'''
import asyncio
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
import cletus_reply as cr
import cletus_voice
import outgoing_filter

SAID = 'can you check what the queue is doing?'
OWNER = '222'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()
    cletus_guard_test_support.hermetic_guard_module()
    patch = mock.patch.object(cletus_voice, 'load', lambda path='': ('voice', False))
    patch.start()
    unittest.addModuleCleanup(patch.stop)


def model(*replies):
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': replies[min(len(calls), len(replies)) - 1]}
    generate.calls = calls
    return generate


class StripTests(unittest.TestCase):
    def test_a_copy_of_the_message_at_the_start_is_cut(self):
        for copy in (SAID, SAID.upper(), '"can you check what the queue is doing?"', '> can you check what the queue is doing?',
                     '**Can you check what the queue is doing?**', 'can you  check what the\nqueue is doing.'):
            self.assertEqual(echo.strip_echo(f'{copy}\n\nAll quiet.', SAID), 'All quiet.', copy)
            self.assertEqual(echo.strip_echo(f'{copy} All quiet.' if copy[-1] in '?."*' else copy, SAID),
                             'All quiet.' if copy[-1] in '?."*' else '', copy)

    def test_a_mention_in_the_message_does_not_hide_the_copy(self):
        self.assertEqual(echo.strip_echo(f'{SAID}\nQuiet.', f'<@123> {SAID}'), 'Quiet.')

    def test_ordinary_replies_stay_as_they_are(self):
        for reply, said in (('All quiet.', SAID), ('The queue is doing fine.', 'the queue is doing'), ('Hi there. Baa.', 'hi there'),
                            (f'You asked: {SAID}', SAID)):
            self.assertEqual(echo.strip_echo(reply, said), reply)


class GuardTests(unittest.TestCase):
    def ask(self, generate, said=SAID):
        return echo.guard(generate, said)('X\n\nCletus:', num_predict=5)['response']

    def test_a_reply_that_is_only_the_message_is_asked_again(self):
        generate = model(SAID, 'All quiet.')
        with self.assertLogs('cletus_echo', 'WARNING'):
            self.assertEqual(self.ask(generate), 'All quiet.')
        self.assertIn(echo.AGAIN, generate.calls[1])
        self.assertTrue(generate.calls[1].endswith('\n\nCletus:'))

    def test_two_copies_give_a_fixed_line_and_two_calls_only(self):
        generate = model(SAID)
        with self.assertLogs('cletus_echo', 'WARNING'):
            self.assertEqual(self.ask(generate), echo.NOTICE)
        self.assertEqual(len(generate.calls), 2)

    def test_the_pass_line_is_kept_when_the_model_only_repeats(self):
        with self.assertLogs('cletus_echo', 'WARNING'):
            self.assertEqual(self.ask(model(f'{SAID}\nPASS: check the queue')), f'{echo.NOTICE}\nPASS: check the queue')

    def test_a_good_reply_is_one_call(self):
        generate = model('All quiet.')
        self.assertEqual(self.ask(generate), 'All quiet.')
        self.assertEqual(len(generate.calls), 1)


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


class WiringTests(unittest.TestCase):
    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False, categories=[]))
        allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def sent_to(self, author, content):
        channel = Channel()
        msg = types.SimpleNamespace(id=1, content=content, channel=channel, to_reference=lambda **k: 'ref',
                                    author=types.SimpleNamespace(id=int(author), bot=False, display_name='N'))
        with mock.patch.object(cr.cletus_requests, 'add'), self.assertLogs('cletus_echo', 'WARNING'):
            asyncio.run(cr.make_handler(OWNER, model(f'{content}\n\nAll quiet.'), lambda: 'Busy lanes: 0').reply(msg))
        return channel.sent

    def test_the_owner_never_gets_his_message_back(self):
        self.assertEqual(self.sent_to(OWNER, SAID), ['All quiet.'])

    def test_a_member_never_gets_their_message_back(self):
        self.assertEqual(self.sent_to('5', f'cletus, {SAID}'), ['All quiet.'])


BODY = [
    'The member has not agreed to the role split yet, and that is the open question for now.',
    'I can see two roles in the notes, the reviewer and the planner, and they overlap in one place.',
    'Before we move on, do you want the planner to keep the queue or hand it to the reviewer?',
    'Until that is decided I will not change the lanes, because the lanes depend on the answer.',
    'Why has the member not agreed yet, given that the split was posted two days ago at all?',
]
OTHER_BODY = [
    'The reviewer lane has a backlog of three drafts that nobody has opened since Monday at all.',
    'Each draft waits on a single person, so the lane stalls whenever that person is away from it.',
    'I would split the backlog by topic and give each topic a named owner before the next release.',
    'That keeps the lanes busy without changing who answers the owner, which is the part to protect.',
    'Tell me which topic you want first and I will write the handoff note for that one lane.',
]
EARLIER = 'Here is where things stand, with the split in view.\n' + '\n'.join(BODY)
PAIR = 'You are right, this breaks down into a whole lot of different roles.\n' + '\n'.join(BODY)
ASKED = 'why has the member not agreed yet?'
HEADING_EARLIER = '## Queue plan\n' + '\n'.join(BODY)
HEADING_NEW = '## Queue plan\n' + '\n'.join(OTHER_BODY)


def own(*words):
    return '\n\n'.join(f'[2026-12-23 22:51 UTC] you (Cletus) (https://discord.test/c/1/{n}):\n{text}' for n, text in enumerate(words, 1))


class BlockTests(unittest.TestCase):
    def guarded(self, reply, said, history):
        return echo.guard(model(reply), said, history)('X\n\nCletus:', num_predict=5)['response']

    def test_a_pair_shaped_like_the_real_one_is_caught(self):
        self.assertTrue(echo.block_repeats(PAIR, own(EARLIER), ASKED))
        self.assertEqual(self.guarded(PAIR, ASKED, own(EARLIER)), echo.REPEAT_NOTICE)

    def test_two_posts_on_one_topic_sharing_only_a_heading_are_not_caught(self):
        self.assertFalse(echo.block_repeats(HEADING_NEW, own(HEADING_EARLIER), ASKED))
        self.assertEqual(self.guarded(HEADING_NEW, ASKED, own(HEADING_EARLIER)), HEADING_NEW)

    def test_a_quoted_block_is_not_caught(self):
        quoted = '\n'.join('> ' + line for line in BODY)
        self.assertFalse(echo.block_repeats(quoted, own(EARLIER), ASKED))
        self.assertEqual(self.guarded(quoted, ASKED, own(EARLIER)), quoted)

    def test_a_repeat_that_draft_is_not_caught(self):
        for said in ('repeat that', 'say that again'):
            self.assertFalse(echo.block_repeats(PAIR, own(EARLIER), said), said)
            self.assertEqual(self.guarded(PAIR, said, own(EARLIER)), PAIR, said)


if __name__ == '__main__':
    unittest.main()
