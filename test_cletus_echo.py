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


class DropRepeatedCloserTests(unittest.TestCase):
    def test_three_replies_in_order_keep_the_question_only_once(self):
        r1 = "Good lunch. What's next on your mind?"
        r2 = "Long walk. What's next on your mind?"
        r3 = "Tea time. What's next on your mind?"
        self.assertEqual(echo.drop_repeated_closer(r1, []), r1)
        self.assertEqual(echo.drop_repeated_closer(r2, [r1]), 'Long walk.')
        self.assertEqual(echo.drop_repeated_closer(r3, [r1, r2]), 'Tea time.')

    def test_a_new_question_is_kept(self):
        r1 = "Good lunch. What's next on your mind?"
        text = 'Good lunch. Where next?'
        self.assertEqual(echo.drop_repeated_closer(text, [r1]), text)

    def test_a_match_only_in_an_entry_older_than_the_last_five_is_ignored(self):
        recent = ["what's next on your mind"] + [f'Post {n}. Fine.' for n in range(5)]
        text = "Baa. What's next on your mind?"
        self.assertEqual(echo.drop_repeated_closer(text, recent), text)

    def test_a_reply_that_is_only_the_repeated_question_is_unchanged(self):
        q = "What's next on your mind?"
        self.assertEqual(echo.drop_repeated_closer(q, [q]), q)

    def test_matching_ignores_case_punctuation_and_emoji(self):
        self.assertEqual(echo.drop_repeated_closer("Baa. What's next on your mind? 🙂", ["what's next on your mind"]), 'Baa.')

    def test_no_recent_replies_or_a_statement_is_unchanged(self):
        text = "Baa. What's next on your mind?"
        self.assertEqual(echo.drop_repeated_closer(text, []), text)
        statement = "Baa. What's next on your mind."
        self.assertEqual(echo.drop_repeated_closer(statement, ["what's next on your mind"]), statement)

    def test_single_trailing_closer_that_repeats_is_dropped(self):
        self.assertEqual(echo.drop_repeated_closer("Baa. What's next on your mind?", ["Moo. What's next on your mind?"]), 'Baa.')

    def test_mid_text_closer_is_kept(self):
        text = "Baa. What's next on your mind? Fine."
        self.assertEqual(echo.drop_repeated_closer(text, ["what's next on your mind"]), text)

    def test_single_trailing_closer_that_does_not_repeat_is_kept(self):
        text = "Baa. What's next on your mind?"
        self.assertEqual(echo.drop_repeated_closer(text, ["Where next?"]), text)

    def test_single_trailing_closer_is_kept(self):
        text = "Baa. What's next on your mind?"
        self.assertEqual(echo.drop_repeated_closer(text, ["Tea time. Where next?"]), text)

    def test_empty_input_returns_empty(self):
        self.assertEqual(echo.drop_repeated_closer("", ["what's next on your mind"]), "")


class GuardClosingQuestionTests(unittest.TestCase):
    def test_three_replies_in_order_through_guard_keep_the_question_once(self):
        r1 = "Good lunch. What's next on your mind?"
        r2 = "Long walk. What's next on your mind?"
        r3 = "Tea time. What's next on your mind?"
        recent = []
        guarded = echo.guard(model(r1, r2, r3), 'what next?', '', recent)
        with self.assertLogs('cletus_echo', level='INFO') as logs:
            for _ in range(3):
                recent.append(guarded('p', num_predict=1)['response'])
        self.assertEqual(recent, [r1, 'Long walk.', 'Tea time.'])
        info = [record for record in logs.records if record.levelname == 'INFO']
        self.assertEqual(len(info), 2)
        self.assertIn("What's next on your mind?", logs.output[0])

    def test_guard_without_recent_replies_keeps_the_question(self):
        text = "Long walk. What's next on your mind?"
        guarded = echo.guard(model(text), SAID)
        self.assertEqual(guarded('p', num_predict=1)['response'], text)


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


REPLAY_SENTENCE = 'We keep three things in a file outside the chat: the goal, what got decided and why, and the exact next step.'
REPLAY_SECOND = 'Tool output gets dropped once its answer is written down.'
REPLAY_OTHER = 'on a long job we keep three things in a file outside the chat: the goal, what got decided and why, and the exact next step.'
CLEAN = 'Our pages say the chat history is kept in the channel, and I do not know more than that.'


def block(speaker, words):
    return f'[2026-12-26 21:54 UTC] {speaker} (https://discord.com/channels/1/2/3):\n{words}\n'


OTHER_BOT = block('member botty', REPLAY_OTHER)


class SpeechTests(unittest.TestCase):
    def ask(self, generate, history=OTHER_BOT, said='how do we handle context outside of your frame?'):
        return echo.guard(generate, said, history)('X\n\nCletus:', num_predict=5)['response']

    def test_a_sentence_of_another_bot_is_asked_again_and_not_posted(self):
        generate = model(f'{REPLAY_SENTENCE} {REPLAY_SECOND}', CLEAN)
        with self.assertLogs('cletus_echo', 'WARNING'):
            result = self.ask(generate)
        self.assertNotIn(REPLAY_SENTENCE, result)
        self.assertEqual(result, CLEAN)
        self.assertEqual(len(generate.calls), 2)
        self.assertIn('not facts about ours', generate.calls[1])

    def test_a_copy_that_comes_back_is_cut_and_logged_once(self):
        generate = model(f'{REPLAY_SENTENCE} Baa, all quiet.', f'{REPLAY_SENTENCE} Baa, all quiet.')
        with self.assertLogs('cletus_echo', 'WARNING') as logs:
            result = self.ask(generate)
        self.assertEqual(result, 'Baa, all quiet.')
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(len(generate.calls), 2)

    def test_nothing_left_after_the_second_copy_gives_the_fixed_notice(self):
        generate = model(REPLAY_SENTENCE, REPLAY_SENTENCE)
        with self.assertLogs('cletus_echo', 'WARNING') as logs:
            self.assertEqual(self.ask(generate), echo.NOTICE)
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(len(generate.calls), 2)

    def test_the_rule_catches_the_replay_and_leaves_the_exclusions_alone(self):
        self.assertTrue(echo.restated_speech(REPLAY_SENTENCE, OTHER_BOT, SAID))
        self.assertEqual(echo.restated_speech(f'> {REPLAY_SENTENCE}', OTHER_BOT, SAID), [])
        self.assertEqual(echo.restated_speech(REPLAY_SENTENCE, block('owner', REPLAY_OTHER), SAID), [])
        self.assertEqual(echo.restated_speech(REPLAY_SENTENCE, block('you (Cletus)', REPLAY_OTHER), SAID), [])
        self.assertEqual(echo.restated_speech('Short sentence here, yes.', block('member botty', 'Short sentence here, yes.'), SAID), [])
        self.assertEqual(echo.restated_speech(REPLAY_SENTENCE, OTHER_BOT, 'please repeat that'), [])
        self.assertEqual(echo.restated_speech(REPLAY_SENTENCE, OTHER_BOT, 'quote the exact words you wrote'), [])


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


def status(*n):
    return '\n'.join([
        f'- AuthorForge: {n[0]} tasks waiting, {n[1]} building and {n[2]} merged since this morning',
        f'- Cletus replies: {n[3]} posts went out today and none were dropped on the channel',
        f'- Owner questions: {n[4]} are still open and waiting for a plain yes or no answer',
        f'- Reviewer lane: {n[5]} drafts are waiting and the lane is moving again since noon',
        f'- Planner: the next plan waits on {n[6]} choice from the owner before anything starts',
    ])


ITEMS = [
    'The reviewer lane is waiting on the owner to pick one of the two plans for the week.',
    'The planner has the draft ready and only needs the owner to confirm the order of the work.',
    'Nothing is blocked on the reviewer, so the lane can start the next task as soon as it is chosen.',
    'The owner can answer with a plain yes or no and the work moves on without another round.',
    'Once the order is fixed the handoff note goes to each lane so that nobody waits for it.',
]


def listed(first):
    return '\n'.join(f'{n}. {item}' for n, item in enumerate(ITEMS, first))


class NumberTests(unittest.TestCase):
    def guarded(self, reply, said, history):
        return echo.guard(model(reply), said, history)('X\n\nCletus:', num_predict=5)['response']

    def test_a_status_with_new_numbers_is_not_a_repeat(self):
        draft = status(1, 3, 5, 7, 9, 11, 13)
        self.assertEqual(self.guarded(draft, 'how many now?', own(status(0, 1, 2, 3, 4, 5, 6))), draft)

    def test_the_same_status_with_the_same_numbers_is_still_refused(self):
        self.assertEqual(self.guarded(status(0, 1, 2, 3, 4, 5, 6), 'how many now?', own(status(0, 1, 2, 3, 4, 5, 6))), echo.REPEAT_NOTICE)

    def test_a_renumbered_list_with_the_same_words_is_still_refused(self):
        self.assertEqual(self.guarded(listed(2), 'what is on the list?', own(listed(1))), echo.REPEAT_NOTICE)

    def test_numbers_are_read_as_whole_tokens(self):
        self.assertEqual(echo.numbers('2026-12-24 00:40'), ['2026-12-24', '00:40'])
        self.assertEqual(echo.numbers('1,200 tasks, 3.5 hours'), ['1,200', '3.5'])
        self.assertEqual(echo.numbers('1. first\n2) second'), [])
        self.assertEqual(echo.numbers('Done on 1.'), ['1'])


class ModeBranchTests(unittest.TestCase):
    '''Pins each branch of asks_again and guard with exact outputs. Stub generators only; no model client is imported.'''

    def test_asks_again_is_true_for_a_repeat_request_and_false_otherwise(self):
        self.assertTrue(echo.asks_again('can you repeat that?'))
        self.assertTrue(echo.asks_again('please resend it'))
        self.assertTrue(echo.asks_again('say that again'))
        self.assertFalse(echo.asks_again(SAID))
        self.assertFalse(echo.asks_again(''))
        self.assertFalse(echo.asks_again(None))

    def test_a_reply_that_does_not_echo_the_prompt_passes_through_unchanged(self):
        generate = model('All quiet.')
        guarded = echo.guard(generate, SAID, '', [])
        result = guarded('X\n\nCletus:', num_predict=5)
        self.assertEqual(result['response'], 'All quiet.')
        self.assertEqual(len(generate.calls), 1)

    def test_an_echoed_prompt_gives_the_exact_notice_wording(self):
        generate = model(SAID, SAID)
        with self.assertLogs('cletus_echo', 'WARNING'):
            result = echo.guard(generate, SAID)('X\n\nCletus:', num_predict=5)['response']
        self.assertEqual(result, '(I only repeated your message back instead of answering it, so I did not post that. Please try again.)')
        self.assertEqual(len(generate.calls), 2)

    def test_a_repeated_earlier_post_gives_the_exact_repeat_notice_wording(self):
        generate = model(EARLIER, EARLIER)
        with self.assertLogs('cletus_echo', 'WARNING'):
            result = echo.guard(generate, SAID, own(EARLIER))('X\n\nCletus:', num_predict=5)['response']
        self.assertEqual(result, '(I only had one of my earlier replies again, not an answer to this message, so I did not post it. Please try again.)')
        self.assertEqual(len(generate.calls), 2)

    def test_an_earlier_post_is_allowed_when_the_message_asks_for_it_again(self):
        generate = model(EARLIER)
        result = echo.guard(generate, 'please repeat that', own(EARLIER))('X\n\nCletus:', num_predict=5)['response']
        self.assertEqual(result, EARLIER)
        self.assertEqual(len(generate.calls), 1)


class BoundaryTests(unittest.TestCase):
    def test_a_three_word_message_is_not_echoed_back_and_a_four_word_one_is(self):
        self.assertEqual(echo.strip_echo('check the queue\n\nAll quiet.', 'check the queue'), 'check the queue\n\nAll quiet.')
        self.assertEqual(echo.strip_echo('check the queue now\n\nAll quiet.', 'check the queue now'), 'All quiet.')

    def test_a_short_reply_said_before_is_allowed_again(self):
        generate = model('Yes, will do.')
        result = echo.guard(generate, 'will you do it?', own('Yes, will do.'))('X\n\nCletus:', num_predict=5)['response']
        self.assertEqual(result, 'Yes, will do.')
        self.assertEqual(len(generate.calls), 1)


if __name__ == '__main__':
    unittest.main()
