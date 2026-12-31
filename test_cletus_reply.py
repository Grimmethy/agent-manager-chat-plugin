'''Tests for Cletus's Discord replies. Run with: python -m unittest test_cletus_reply'''
import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_voice
import asyncio
import os
import tempfile
import random
import types
import unittest
from unittest import mock

import cletus_discord_config as cdc
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_reply as cr
import outgoing_filter

OWNER = '222'


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # these tests are not about the freeze (an unconfigured freeze reads as frozen)
    cletus_guard_test_support.hermetic_guard_module()
    # These tests must not read this machine's voice file or file a task about it.
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class Channel:
    id = 111
    name = 'clanker-ai-tech'

    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        if self.fail:
            raise ConnectionError('send refused')
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


class SplitForChannelTests(unittest.TestCase):

    def test_short_text_is_one_unchanged_part(self):
        text = 'a' * 2000
        self.assertEqual(cr.split_for_channel(text), [text])

    def test_cuts_at_last_line_end_first(self):
        self.assertEqual(cr.split_for_channel('one line here\n' + 'x' * 1990), ['one line here', 'x' * 1990])

    def test_cuts_at_sentence_end_when_no_line_end(self):
        parts = cr.split_for_channel('b c ' * 300 + 'end. ' + 'd e ' * 400)
        self.assertTrue(parts[0].endswith(' end.'))
        self.assertTrue(all(len(p) <= 2000 for p in parts))

    def test_an_early_line_end_does_not_leave_a_tiny_first_part(self):
        text = 'Title\n' + 'word ' * 600
        parts = cr.split_for_channel(text)
        self.assertGreater(len(parts[0]), 1900)
        self.assertEqual(' '.join(parts).split(), text.split())

    def test_a_cut_in_code_keeps_the_indent_of_the_next_line(self):
        parts = cr.split_for_channel('```python\n' + '    print(1)\n' * 300 + '```')
        self.assertTrue(parts[1].startswith('```python\n    print(1)'))

    def test_odd_fences_never_lose_the_reply(self):
        for text in ('```' + 'a' * 5000, '```one``` ' + 'b c ' * 900, 'x' * 1998 + '```' + 'y' * 50, '```' * 900, '```\n' + 'q' * 4500 + '\n```'):
            parts = cr.split_for_channel(text)
            self.assertTrue(parts and all(p.strip() and len(p) <= 2000 for p in parts), text[:12])

    def test_random_texts_keep_their_words(self):
        rng = random.Random(7)
        for _ in range(150):
            text = ''.join(rng.choice(['word', 'x' * rng.randint(1, 900), ' ', '. ', '\n', '\n\n', '  - item', '! ']) for _ in range(rng.randint(1, 90))).strip()
            parts = cr.split_for_channel(text)
            self.assertTrue(all(p.strip() and len(p) <= 2000 for p in parts))
            self.assertEqual(''.join(''.join(parts).split()), ''.join(text.split()))

    def test_cuts_at_space_when_no_line_or_sentence_end(self):
        text = 'word ' * 500
        parts = cr.split_for_channel(text)
        self.assertTrue(parts[0].endswith('word'))
        self.assertTrue(all(len(p) <= 2000 for p in parts))
        self.assertEqual(' '.join(parts).split(), text.split())

    def test_unbroken_string_is_cut_at_limit(self):
        self.assertEqual([len(p) for p in cr.split_for_channel('z' * 2005)], [2000, 5])

    def test_joined_parts_keep_every_word_in_order(self):
        text = ' '.join('w%d' % i for i in range(1000))
        parts = cr.split_for_channel(text)
        self.assertTrue(all(len(p) <= 2000 for p in parts))
        self.assertEqual(' '.join(parts).split(), text.split())

    def test_code_block_cut_is_closed_and_reopened(self):
        text = 'intro\n```python\n' + 'print(1)\n' * 300 + '```\nafter'
        parts = cr.split_for_channel(text)
        self.assertTrue(parts[0].endswith('\n```'))
        self.assertTrue(parts[1].startswith('```python\n'))
        self.assertTrue(all(len(p) <= 2000 for p in parts))

    def test_release_reply_posts_parts_in_order(self):
        channel = Channel()
        asyncio.run(cr._ChannelPoster(message(channel)).release_reply({'text': 'z' * 2005}))
        self.assertEqual([len(p) for p in channel.sent], [2000, 5])


def message(channel, author=OWNER, text='hello there', bot=False):
    return types.SimpleNamespace(id=1, content=text, channel=channel, to_reference=lambda **k: 'ref', author=types.SimpleNamespace(id=int(author), bot=bot))


def model(text='Baa. Hello!'):
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': text}
    generate.calls = calls
    return generate


class ReplyTests(unittest.TestCase):
    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        self.check = allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def run_reply(self, msg, generate):
        asyncio.run(cr.make_handler(OWNER, generate, lambda: 'Busy lanes: 0').reply(msg))

    def test_owner_message_gets_one_reply_in_that_channel(self):
        channel, generate = Channel(), model()
        self.run_reply(message(channel, text='what are you?'), generate)
        self.assertEqual(channel.sent, ['Baa. Hello!'])
        self.assertIn('what are you?', generate.calls[0])
        self.assertIn('Cletus', generate.calls[0])

    def test_the_answer_is_a_discord_reply_that_notifies_the_asker_once(self):
        channel = Channel()
        sends = []

        async def send(text, **reply):
            sends.append(reply)
            return types.SimpleNamespace(id=len(sends))
        channel.send = send
        self.run_reply(message(channel), model('a' * 2500))
        self.assertEqual(sends, [{'reference': 'ref', 'mention_author': True}, {}])

    def test_member_bot_and_empty_messages_get_nothing(self):
        for msg_args in ({'author': '333'}, {'bot': True}, {'text': '   '}):
            channel, generate = Channel(), model()
            self.run_reply(message(channel, **msg_args), generate)
            self.assertEqual((channel.sent, generate.calls), ([], []))

    def test_a_reply_the_filter_blocks_is_not_sent(self):
        channel = Channel()
        # Only the model's words are blocked; the fixed notice that says so passes the guard like any other text.
        self.check.side_effect = lambda text, allowed='': types.SimpleNamespace(blocked='secret plan' in text)
        with mock.patch.object(outgoing_filter, 'rewrite', side_effect=lambda text, verdict, allowed='': None if verdict.blocked else text):
            self.run_reply(message(channel), model('the secret plan'))
        self.assertEqual(channel.sent, [cr.BLOCKED_NOTICE])

    def test_no_privacy_check_means_no_model_answer_and_a_fixed_notice(self):
        channel, generate = Channel(), model()
        self.check.side_effect = RuntimeError('fingerprint index unavailable')
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_reply(message(channel), generate)
        self.assertEqual((channel.sent, generate.calls), ([cr.UNAVAILABLE_NOTICE], []))
        self.assertEqual(cdc.get_status()['state'], 'error')

    def test_model_failure_is_said_in_the_channel_and_no_cloud_model_is_tried(self):
        calls = []

        def broken(prompt, num_predict=0):
            calls.append(prompt)
            raise OSError('model away')
        channel = Channel()
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_reply(message(channel), broken)
        self.assertEqual(len(calls), 1)
        self.assertIn("couldn't generate a reply", channel.sent[0])

    def test_send_failure_is_logged_and_shown_then_cleared_by_the_next_good_reply(self):
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_reply(message(Channel(fail=True)), model())
        self.assertEqual(cdc.get_status()['state'], 'error')
        self.assertIn('ConnectionError', cdc.get_status()['detail'])
        self.run_reply(message(Channel()), model())
        self.assertEqual(cdc.get_status()['state'], 'connected')

    def test_long_reply_is_split_to_discord_limit(self):
        channel = Channel()
        self.run_reply(message(channel), model('a' * 4500))
        self.assertEqual([len(part) for part in channel.sent], [2000, 2000, 500])

    def test_a_gateway_event_is_answered(self):
        channel = Channel()

        async def run():
            handler = cr.make_handler(OWNER, model(), lambda: 'Busy lanes: 0')
            handler('message', message(channel))
            handler('reaction', None)
            await asyncio.gather(*[t for t in asyncio.all_tasks() if t is not asyncio.current_task()])
        asyncio.run(run())
        self.assertEqual(channel.sent, ['Baa. Hello!'])


class LengthLimitTests(unittest.TestCase):
    '''A reply the model stopped at the token limit is cut back to its last whole sentence or list line, owner and member alike.'''

    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def limited(self, text, done_reason='length'):
        calls = []

        def generate(prompt, num_predict=0):
            calls.append(num_predict)
            return {'response': text, 'done_reason': done_reason}
        generate.calls = calls
        return generate

    def owner_reply(self, text, done_reason='length'):
        channel, generate = Channel(), self.limited(text, done_reason)
        asyncio.run(cr.make_handler(OWNER, generate, lambda: 'Busy lanes: 0').reply(message(channel)))
        return channel, generate

    def test_owner_reply_cut_at_the_limit_ends_at_its_last_whole_sentence(self):
        channel, generate = self.owner_reply('First sentence here. Second one is here. And the third one gets cu')
        self.assertEqual(channel.sent, ['First sentence here. Second one is here.'])
        self.assertEqual(generate.calls, [900])

    def test_owner_reply_ending_in_a_broken_list_line_loses_only_that_line(self):
        channel, _ = self.owner_reply('Here is the list:\n- first item is done.\n- second item is do')
        self.assertEqual(channel.sent, ['Here is the list:\n- first item is done.'])

    def test_a_broken_numbered_line_goes_with_its_number(self):
        channel, _ = self.owner_reply('Here is the list:\n1. first item is done.\n2. second item is do')
        self.assertEqual(channel.sent, ['Here is the list:\n1. first item is done.'])
        channel, _ = self.owner_reply('Pick one\n1. a farm\n**2.** a mi')
        self.assertEqual(channel.sent, ['Pick one\n1. a farm'])
        channel, _ = self.owner_reply('We have 12. And then so')
        self.assertEqual(channel.sent, ['We have 12.'])

    def test_a_stop_reply_is_unchanged(self):
        text = 'Baa. Hello, and this ends without a stop'
        channel, _ = self.owner_reply(text, done_reason='stop')
        self.assertEqual(channel.sent, [text])

    def test_a_dot_in_a_file_name_or_a_number_is_not_a_sentence_end(self):
        channel, _ = self.owner_reply('Open cletus_reply.py and check the 2.0 build')
        self.assertEqual(channel.sent, ['Open cletus_reply.py and check the 2.0 build'])
        channel, _ = self.owner_reply('Edit cletus_reply.py now. Then 2.0 is')
        self.assertEqual(channel.sent, ['Edit cletus_reply.py now.'])

    def test_the_log_gives_the_count_and_never_the_reply_text(self):
        with self.assertLogs('cletus_reply', level='WARNING') as logs:
            self.owner_reply('Kept sentence. Secret tail words')
        text = '\n'.join(logs.output)
        self.assertIn('length limit', text)
        self.assertIn('dropped 18 characters', text)
        self.assertNotIn('Secret', text)

    def test_member_reply_is_cut_the_same_way_and_asks_for_900(self):
        sent = []
        gen = self.limited('Member answer here. Next part is cu')

        async def fake_answer(message, part, allowed='', notify=None):
            sent.append(part)
            return types.SimpleNamespace(id=1)

        def fake_member_answer(text, member_generate, privacy_ok, file_task):
            return member_generate(text)
        with mock.patch.object(cr, '_answer', fake_answer), mock.patch.object(cr.cletus_member, 'answer_member', fake_member_answer):
            asyncio.run(cr.answer_member_message(message(Channel(), author='333', text='cletus hello'), OWNER, '999', gen))
        self.assertEqual(sent, ['Member answer here.'])
        self.assertEqual(gen.calls, [900])

class CharacterBookTests(unittest.TestCase):
    '''The member path: a missing character book is noted and filed; a loaded page is neither.'''

    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def limited(self, text, done_reason='length'):
        calls = []

        def generate(prompt, num_predict=0):
            calls.append(num_predict)
            return {'response': text, 'done_reason': done_reason}
        generate.calls = calls
        return generate

    def _member_book_reply(self, load_result):
        sent = []
        gen = self.limited('Member answer here.')

        async def fake_answer(message, part, allowed='', notify=None):
            sent.append(part)
            return types.SimpleNamespace(id=1)

        def fake_member_answer(text, member_generate, privacy_ok, file_task):
            return member_generate(text)
        with mock.patch.object(cr, '_answer', fake_answer), mock.patch.object(cr.cletus_member, 'answer_member', fake_member_answer), \
                mock.patch.object(cr.cletus_characters, 'load', return_value=load_result), \
                mock.patch.object(cr.cletus_voice, 'file_once') as file_once, \
                mock.patch.object(cr.cletus_requests, 'state_dir', return_value='STATE'):
            asyncio.run(cr.answer_member_message(message(Channel(), author='333', text='cletus hello'), OWNER, '999', gen, book=object()))
        return sent, file_once

    def test_member_path_notes_and_files_a_gap_when_the_character_book_is_missing(self):
        sent, file_once = self._member_book_reply(('', True))
        self.assertEqual(file_once.call_count, 1)
        self.assertEqual(file_once.call_args[0][0], os.path.join('STATE', 'book-gap-filed'))
        self.assertTrue(any(cr.cletus_characters.MISSING_NOTE in part for part in sent))

    def test_member_path_files_no_gap_when_the_character_book_loads(self):
        sent, file_once = self._member_book_reply(('Character page.', False))
        file_once.assert_not_called()
        self.assertFalse(any(cr.cletus_characters.MISSING_NOTE in part for part in sent))

    def test_member_path_still_sends_the_normal_reply_when_the_character_book_loads(self):
        sent, _file_once = self._member_book_reply(('Character page.', False))
        self.assertEqual(sent, ['Member answer here.'])


def addressed_message(text='hello there', mentions=(), reference=None, author='333', bot=False):
    return types.SimpleNamespace(id=1, content=text, mentions=list(mentions), reference=reference, webhook_id=None, channel=Channel(), author=types.SimpleNamespace(id=int(author), bot=bot))


def reply_to_author(author_id):
    return types.SimpleNamespace(resolved=types.SimpleNamespace(author=types.SimpleNamespace(id=author_id)), cached_message=None)


class AddressingTests(unittest.TestCase):
    '''Who Cletus answers: a mention of him, a reply to his own message, or his name as a whole word.'''
    BOT = 99

    def test_a_mention_of_the_bot_addresses_him(self):
        self.assertTrue(cr.is_addressed_to_cletus(addressed_message(mentions=[types.SimpleNamespace(id=self.BOT)]), self.BOT))

    def test_a_mention_of_someone_else_does_not(self):
        self.assertFalse(cr.is_addressed_to_cletus(addressed_message(mentions=[types.SimpleNamespace(id=5)]), self.BOT))

    def test_a_reply_to_his_own_message_addresses_him(self):
        self.assertTrue(cr.is_addressed_to_cletus(addressed_message(reference=reply_to_author(self.BOT)), self.BOT))

    def test_a_reply_to_another_member_does_not(self):
        self.assertFalse(cr.is_addressed_to_cletus(addressed_message(reference=reply_to_author(5)), self.BOT))

    def test_a_reply_to_a_deleted_message_does_not(self):
        ref = types.SimpleNamespace(resolved=types.SimpleNamespace(), cached_message=None)
        self.assertFalse(cr.is_addressed_to_cletus(addressed_message(reference=ref), self.BOT))

    def test_his_name_as_a_whole_word_addresses_him_without_a_mention(self):
        self.assertTrue(cr.is_addressed_to_cletus(addressed_message('hey cletus, you there'), self.BOT))
        self.assertFalse(cr.is_addressed_to_cletus(addressed_message('Cletusville is nice'), self.BOT))

    def test_no_bot_id_means_a_mention_or_a_reply_does_not_count(self):
        self.assertFalse(cr.is_addressed_to_cletus(addressed_message(mentions=[types.SimpleNamespace(id='')], reference=reply_to_author('')), None))

    def test_a_listed_bot_is_listed_only_when_the_turn_rule_lists_it(self):
        bot_msg = addressed_message(author='444', bot=True)
        self.assertTrue(cr._is_listed_bot(bot_msg, FakeTurns('answer', listed=True), self.BOT, None))
        self.assertFalse(cr._is_listed_bot(bot_msg, FakeTurns('answer', listed=False), self.BOT, None))
        self.assertFalse(cr._is_listed_bot(bot_msg, None, self.BOT, None))

    def test_cletus_own_message_is_never_listed(self):
        own = addressed_message(author=str(self.BOT), bot=True)
        self.assertFalse(cr._is_listed_bot(own, FakeTurns('answer', listed=True), self.BOT, None))


class FakeTurns:
    def __init__(self, decision, listed=True):
        self.decision = decision
        self._listed = listed
        self.asked = []

    def listed(self, channel_id, parent_id, author_id):
        return self._listed

    def decide(self, channel_id):
        self.asked.append(channel_id)
        return self.decision


def bot_message(text='cletus hi', author='444', **extra):
    msg = message(Channel(), author=author, text=text, bot=True)
    for key, value in extra.items():
        setattr(msg, key, value)
    return msg


class BotTurnMemberTests(unittest.TestCase):
    '''A listed bot that names, mentions or replies to Cletus follows the bot turn rule; its words are information, and it never reaches the request list.'''

    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        self.check = allow.start()
        self.addCleanup(allow.stop)
        filed = mock.patch.object(cr.cletus_snapshot, 'file_request')
        self.file_request = filed.start()
        self.addCleanup(filed.stop)
        cdc.set_status('connected')

    def tearDown(self):
        self.file_request.assert_not_called()

    def run_member(self, msg, decision, generate=None, listed=True):
        turns = FakeTurns(decision, listed)
        generate = generate or model('Member reply.')

        def fake_member_answer(text, member_generate, privacy_ok, file_task):
            file_task()  # a bot's request must not reach the list
            return member_generate(text)
        with mock.patch.object(cr.cletus_member, 'answer_member', fake_member_answer):
            asyncio.run(cr.answer_member_message(msg, OWNER, '999', generate, bot_turns=turns))
        return turns, generate

    def test_named_listed_bot_gets_a_member_reply_through_the_filter(self):
        msg = bot_message('cletus hi')
        turns, _ = self.run_member(msg, 'answer')
        self.assertEqual(msg.channel.sent, ['Member reply.'])
        self.assertIn('Member reply.', [c.args[0] for c in self.check.call_args_list])
        self.assertEqual(turns.asked, [111])

    def test_mention_and_reply_count_as_addressed(self):
        mention = bot_message('hello', mentions=[types.SimpleNamespace(id=999)])
        reply = bot_message('hello', reference=types.SimpleNamespace(resolved=types.SimpleNamespace(author=types.SimpleNamespace(id=999))))
        for msg in (mention, reply):
            self.run_member(msg, 'answer')
            self.assertEqual(msg.channel.sent, ['Member reply.'])

    def test_close_posts_the_fixed_line_through_the_filter_and_calls_no_model(self):
        msg = bot_message()
        generate = model('should not be used')
        self.run_member(msg, 'close', generate)
        self.assertEqual(msg.channel.sent, [cr.BOT_CLOSE_LINE])
        self.assertEqual(generate.calls, [])
        self.assertIn(cr.BOT_CLOSE_LINE, [c.args[0] for c in self.check.call_args_list])

    def test_silent_posts_nothing(self):
        msg = bot_message()
        generate = model()
        self.run_member(msg, 'silent', generate)
        self.assertEqual((msg.channel.sent, generate.calls), ([], []))

    def test_bot_turns_none_unlisted_webhook_and_own_message_stay_silent(self):
        for msg, turns in (
            (bot_message(), None),
            (bot_message(), FakeTurns('answer', listed=False)),
            (bot_message(webhook_id='5'), FakeTurns('answer')),
            (bot_message(author='999'), FakeTurns('answer')),
        ):
            generate = model()
            asyncio.run(cr.answer_member_message(msg, OWNER, '999', generate, bot_turns=turns))
            self.assertEqual((msg.channel.sent, generate.calls), ([], []))

    def test_make_handler_exposes_bot_turns(self):
        turns = FakeTurns('silent')
        handler = cr.make_handler(OWNER, model(), lambda: 'Busy lanes: 0', bot_turns=turns)
        self.assertIs(handler.bot_turns, turns)


class AckTests(unittest.TestCase):
    '''An owner answer waits up to the ack window; a slow answer on a busy lane gets one acknowledgement, then the answer.'''

    def setUp(self):
        self.posted = []
        self.stored = []
        for patch in (
            mock.patch.object(cr, '_answer', self.fake_answer),
            mock.patch.object(cr.cletus_status, 'lane_free', return_value=False),
            mock.patch.object(cr.cletus_requests, 'ahead_count', return_value=2),
            mock.patch.object(cr.cletus_requests, 'set_ack', side_effect=lambda mid, aid: self.stored.append((mid, aid))),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    async def fake_answer(self, message, text, allowed='', notify=None):
        self.posted.append(text)
        return types.SimpleNamespace(id=99)

    def answer_after(self, delay):
        async def answer(*args):
            await asyncio.sleep(delay)
            self.posted.append('answer')
            return 'answer'
        return answer

    def run_ack(self, delay, window=0.05):
        return asyncio.run(cr._reply_with_ack(message(Channel()), window, self.answer_after(delay), 'x'))

    def test_a_quick_answer_posts_no_acknowledgement(self):
        self.assertEqual(self.run_ack(0), 'answer')
        self.assertEqual(self.posted, ['answer'])
        self.assertEqual(self.stored, [])

    def test_a_slow_answer_on_a_busy_lane_gets_one_acknowledgement_then_the_answer(self):
        self.assertEqual(self.run_ack(0.2), 'answer')
        self.assertEqual(self.posted, [cr.cletus_orders.ACK_AHEAD_TEXT.format(2), 'answer'])
        self.assertEqual(self.stored, [('1', '99')])

    def test_the_acknowledgement_says_the_count_and_zero_or_none_says_only_on_it(self):
        with mock.patch.object(cr.cletus_requests, 'ahead_count', return_value=0):
            self.run_ack(0.2)
        self.assertEqual(self.posted[0], '(I am on it.)')
        self.posted.clear()
        with mock.patch.object(cr.cletus_requests, 'ahead_count', return_value=None):
            self.run_ack(0.2)
        self.assertEqual(self.posted[0], '(I am on it.)')

    def test_a_free_lane_posts_nothing(self):
        with mock.patch.object(cr.cletus_status, 'lane_free', return_value=True):
            self.run_ack(0.2)
        self.assertEqual(self.posted, ['answer'])
        self.assertEqual(self.stored, [])

    def test_a_failed_lane_check_counts_as_busy_and_is_logged(self):
        with mock.patch.object(cr.cletus_status, 'lane_free', side_effect=RuntimeError('lanes down')):
            with self.assertLogs('cletus_reply', level='ERROR'):
                self.run_ack(0.2)
        self.assertEqual(self.posted[0], cr.cletus_orders.ACK_AHEAD_TEXT.format(2))

    def test_default_ack_window_is_ten_seconds(self):
        with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': '/nonexistent/cletus-config.toml'}):
            self.assertEqual(cdc.ack_window_seconds(), 10)
        self.assertEqual(cdc.ACK_WINDOW_DEFAULT, 10)

    def test_ack_window_is_read_from_the_settings_file_and_a_bad_value_falls_back(self):
        with tempfile.TemporaryDirectory() as folder:
            token = os.path.join(folder, 'token.env')
            with open(token, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN=abc\n')
            config = os.path.join(folder, 'config.toml')
            for value, expected in (('3', 3), ('-1', 10)):
                with open(config, 'w', encoding='utf-8') as f:
                    f.write(f'[discord]\nchannel_id = "111"\nowner_user_id = "222"\ntoken_file = "{token}"\nack_window_seconds = {value}\n')
                with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': config}):
                    self.assertEqual(cdc.ack_window_seconds(), expected)


class AckWindowConfigTests(unittest.TestCase):
    def test_the_default_constant_is_ten_seconds(self):
        self.assertEqual(cdc.ACK_WINDOW_DEFAULT, 10)

    def test_missing_settings_fall_back_to_the_default(self):
        with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': '/nonexistent/cletus-config.toml'}):
            self.assertEqual(cdc.ack_window_seconds(), cdc.ACK_WINDOW_DEFAULT)

    def test_a_negative_window_is_rejected_and_falls_back(self):
        self.assert_window_reads_as('-1', cdc.ACK_WINDOW_DEFAULT)

    def test_zero_is_a_valid_window_meaning_at_once(self):
        self.assert_window_reads_as('0', 0)

    def test_a_boolean_window_is_rejected_and_falls_back(self):
        self.assert_window_reads_as('true', cdc.ACK_WINDOW_DEFAULT)

    def assert_window_reads_as(self, value, expected):
        with tempfile.TemporaryDirectory() as folder:
            token = os.path.join(folder, 'token.env')
            with open(token, 'w', encoding='utf-8') as f:
                f.write('DISCORD_BOT_TOKEN=abc\n')
            config = os.path.join(folder, 'config.toml')
            with open(config, 'w', encoding='utf-8') as f:
                f.write(f'[discord]\nchannel_id = "111"\nowner_user_id = "222"\ntoken_file = "{token}"\nack_window_seconds = {value}\n')
            with mock.patch.dict(os.environ, {'CLETUS_DISCORD_CONFIG': config}):
                self.assertEqual(cdc.ack_window_seconds(), expected)


class AckStoreTests(unittest.TestCase):
    def test_set_ack_records_the_id_and_keeps_other_lines(self):
        import cletus_requests as rq
        import json
        import os as _os
        import tempfile
        with tempfile.TemporaryDirectory() as state, mock.patch.dict(_os.environ, {'CHAT_HANDLER_STATE': state}):
            path = _os.path.join(state, 'requests.jsonl')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('not json\n{"id": "5", "asker": "owner"}\n{"id": "6"}\n')
            self.assertTrue(rq.set_ack('5', '99'))
            self.assertFalse(rq.set_ack('7', '1'))
            with open(path, encoding='utf-8') as f:
                lines = f.read().splitlines()
        self.assertEqual(lines[0], 'not json')
        self.assertEqual(json.loads(lines[1]), {'id': '5', 'asker': 'owner', 'ack_message_id': '99'})
        self.assertEqual(json.loads(lines[2]), {'id': '6'})


def sequence_model(*texts):
    '''A fake model that answers with the given texts in turn (the last one again after them).'''
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': texts[min(len(calls), len(texts)) - 1]}
    generate.calls = calls
    return generate


class LabelTests(unittest.TestCase):
    '''The copied "topic:" label is dropped from a reply on the owner and member paths; one more model call when nothing is left.'''

    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def owner_reply(self, generate):
        model = cr._LocalModel(generate, lambda: 'Busy lanes: 0')
        return asyncio.run(model.generate({'user': 'what is it?'}))

    def member_reply(self, generate):
        sent = []

        async def fake_answer(message, part, allowed='', notify=None):
            sent.append(part)
            return types.SimpleNamespace(id=1)

        def fake_member_answer(text, member_generate, privacy_ok, file_task):
            return member_generate(text)
        with mock.patch.object(cr, '_answer', fake_answer), mock.patch.object(cr.cletus_member, 'answer_member', fake_member_answer):
            asyncio.run(cr.answer_member_message(message(Channel(), author='333', text='cletus hello'), OWNER, '999', generate))
        return sent

    def test_owner_label_is_dropped_and_the_reply_is_posted(self):
        gen = sequence_model('topic: A phone game. Let us start small.')
        self.assertEqual(self.owner_reply(gen), {'text': 'A phone game. Let us start small.'})
        self.assertEqual(len(gen.calls), 1)

    def test_member_label_is_dropped_and_the_reply_is_posted(self):
        gen = sequence_model('topic: A phone game. Let us start small.')
        self.assertEqual(self.member_reply(gen), ['A phone game. Let us start small.'])
        self.assertEqual(len(gen.calls), 1)

    def test_an_unlabelled_owner_reply_is_unchanged_with_one_call(self):
        gen = sequence_model('A phone game. Let us start small.')
        self.assertEqual(self.owner_reply(gen), {'text': 'A phone game. Let us start small.'})
        self.assertEqual(len(gen.calls), 1)

    def test_an_unlabelled_member_reply_is_unchanged_with_one_call(self):
        gen = sequence_model('A phone game. Let us start small.')
        self.assertEqual(self.member_reply(gen), ['A phone game. Let us start small.'])
        self.assertEqual(len(gen.calls), 1)

    def test_a_label_only_owner_reply_gets_one_more_call(self):
        gen = sequence_model('topic:', 'A phone game.')
        self.assertEqual(self.owner_reply(gen), {'text': 'A phone game.'})
        self.assertEqual(len(gen.calls), 2)
        self.assertIn(cr.NO_LABEL_SENTENCE, gen.calls[1])

    def test_a_label_only_member_reply_gets_one_more_call(self):
        gen = sequence_model('topic:', 'A phone game.')
        self.assertEqual(self.member_reply(gen), ['A phone game.'])
        self.assertEqual(len(gen.calls), 2)
        self.assertIn(cr.NO_LABEL_SENTENCE, gen.calls[1])

    def test_two_empty_owner_replies_raise_the_empty_reply_error(self):
        gen = sequence_model('topic:', 'topic:')
        with self.assertRaisesRegex(RuntimeError, 'empty reply'):
            self.owner_reply(gen)
        self.assertEqual(len(gen.calls), 2)

    def test_two_empty_member_replies_raise_the_empty_reply_error(self):
        gen = sequence_model('topic:', 'topic:')
        with self.assertRaisesRegex(RuntimeError, 'empty reply'):
            self.member_reply(gen)
        self.assertEqual(len(gen.calls), 2)

    def test_a_pass_line_after_a_labelled_first_line_still_works(self):
        gen = sequence_model('topic: A phone game.\nPASS: ask the owner about the budget')
        self.assertEqual(self.member_reply(gen), ['A phone game.'])
        self.assertEqual(len(gen.calls), 1)


class MemberOutcomeLedgerTests(unittest.TestCase):

    def run_member(self, text='cletus hello', answer=None, record=None):
        sent = []

        async def fake_answer(msg, part, allowed='', notify=None):
            sent.append(part)
            return types.SimpleNamespace(id=len(sent))

        def fake_member_answer(member_text, member_generate, privacy_ok, file_task):
            return answer

        record = record or mock.Mock()
        with mock.patch.object(cr, '_answer', fake_answer), \
                mock.patch.object(cr.cletus_member, 'answer_member', fake_member_answer), \
                mock.patch.object(cr.cletus_outcome_ledger, 'record_outcome', record), \
                mock.patch.object(cdc, 'set_status'):
            asyncio.run(cr.answer_member_message(message(Channel(), author='333', text=text), OWNER, '999', lambda prompt, **kw: ''))
        return sent, record

    def test_answered_member_message_records_answered(self):
        sent, record = self.run_member(answer='Member answer here.')
        self.assertEqual(sent, ['Member answer here.'])
        record.assert_called_once()
        self.assertEqual(record.call_args[0][1:], ('answered', 'answered'))

    def test_failed_generation_records_generation_failed(self):
        sent, record = self.run_member(answer=None)
        self.assertEqual(sent, [])
        record.assert_called_once()
        self.assertEqual(record.call_args[0][1:], ('declined', 'generation_failed'))

    def test_a_failing_ledger_write_still_posts_once_and_logs(self):
        record = mock.Mock(side_effect=OSError('disk full'))
        with self.assertLogs('cletus_reply', level='ERROR'):
            sent, _ = self.run_member(answer='Member answer here.', record=record)
        self.assertEqual(sent, ['Member answer here.'])
        record.assert_called_once()

    def test_ledger_records_hold_no_message_text(self):
        sent, record = self.run_member(text='cletus hello', answer='Member answer here.')
        self.assertNotIn('cletus hello', repr(record.call_args_list))
        self.assertNotIn('Member answer here.', repr(record.call_args_list))

    def test_unaddressed_message_records_nothing(self):
        sent, record = self.run_member(text='just chatting', answer='Member answer here.')
        self.assertEqual(sent, [])
        record.assert_not_called()


if __name__ == '__main__':
    unittest.main()


def _alternating_history(cletus_replies):
    '''Cletus's replies, each followed by an owner message, so no two Cletus posts join into one run.'''
    lines = []
    for i, words in enumerate(cletus_replies):
        lines.append('[2026-12-29 10:%02d UTC] you (Cletus) (https://discord.com/channels/1/2/%d):' % (i, i))
        lines.append(words)
        lines.append('[2026-12-29 10:%02d UTC] Owner (https://discord.com/channels/1/2/%d):' % (i, 100 + i))
        lines.append('ok')
    return '\n'.join(lines)


def _fixed_reply_model(text):
    def generate(prompt, num_predict=0):
        return {'response': text}
    return generate


class RecentRepliesTests(unittest.TestCase):
    '''The closer check in guard gets Cletus's last five replies from the history, or an empty list when there are none.'''

    def setUp(self):
        allow = mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))
        allow.start()
        self.addCleanup(allow.stop)
        cdc.set_status('connected')

    def recent_passed(self, history):
        gen = _fixed_reply_model('Baa. Hello!')
        real_guard = cr.cletus_echo.guard
        with mock.patch.object(cr.cletus_echo, 'guard', wraps=real_guard) as spy:
            model = cr._LocalModel(gen, lambda: 'Busy lanes: 0')
            model._history = history
            asyncio.run(model.generate({'user': 'what is it?'}))
        return spy.call_args.kwargs['recent_replies']

    def test_the_last_five_cletus_replies_are_passed(self):
        import cletus_history
        history = _alternating_history(['reply %d' % i for i in range(7)])
        recent = self.recent_passed(history)
        self.assertEqual(len(recent), 5)
        self.assertEqual(recent, cletus_history.own_posts(history)[-5:])
        self.assertIn('reply 6', recent[-1])
        self.assertNotIn('reply 1', ' '.join(recent))

    def test_empty_history_passes_an_empty_list(self):
        self.assertEqual(self.recent_passed(''), [])


class HeldDraftTests(unittest.TestCase):
    '''A drafted reply is checked before it is posted: a secret or a rule breach freezes Cletus and a fixed line is posted instead.'''

    def setUp(self):
        cdc.set_status('connected')

    def verdict(self, *categories):
        return types.SimpleNamespace(blocked=bool(categories), categories=list(categories))

    def test_a_secret_in_the_draft_freezes_him_and_posts_the_held_line(self):
        with mock.patch.object(outgoing_filter, 'check', return_value=self.verdict('secret')), mock.patch.object(cr.cletus_freeze, 'freeze') as freeze:
            result = cr.held_notice('my key is here', 7)
        self.assertEqual(result, cr.HELD_NOTICE)
        freeze.assert_called_once_with(cr.LEAK_FREEZE_REASON, 7)

    def test_a_rule_breach_in_the_draft_freezes_him_with_the_rule_reason(self):
        with mock.patch.object(outgoing_filter, 'check', return_value=self.verdict('email')), mock.patch.object(cr.cletus_freeze, 'freeze') as freeze:
            result = cr.held_notice('write to alice@example.com', 8)
        self.assertEqual(result, cr.HELD_NOTICE)
        freeze.assert_called_once_with(cr.RULE_FREEZE_REASON, 8)

    def test_a_clean_draft_is_posted_and_freezes_nothing(self):
        with mock.patch.object(outgoing_filter, 'check', return_value=self.verdict()), mock.patch.object(cr.cletus_freeze, 'freeze') as freeze:
            result = cr.held_notice('Baa. Hello!', 9)
        self.assertIsNone(result)
        freeze.assert_not_called()

    def test_when_the_freeze_cannot_be_written_the_other_line_is_posted(self):
        with mock.patch.object(outgoing_filter, 'check', return_value=self.verdict('secret')), mock.patch.object(cr.cletus_freeze, 'freeze', side_effect=OSError('disk full')), self.assertLogs('cletus_reply', level='ERROR'):
            result = cr.held_notice('my key is here', 10)
        self.assertEqual(result, cr.HELD_NOT_FROZEN_NOTICE)
        self.assertEqual(cdc.get_status()['state'], 'error')
