'''The context file of a request and the owner's "!handoff". Run with: python -m unittest test_cletus_snapshot'''
import asyncio
import datetime
import os
import stat
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_freeze_gate
import cletus_reply as cr
import cletus_transcripts
import cletus_requests as rq
import cletus_snapshot as cs
import outgoing_filter
from test_cletus_requests import OWNER, Base, Channel


def attached(text, name='message.txt', kind='text/plain; charset=utf-8', size=None, broken=False):
    async def read():
        if broken:
            raise ConnectionError('download refused')
        return text.encode('utf-8')
    return types.SimpleNamespace(filename=name, content_type=kind, size=len(text) if size is None else size, read=read)


def said(number, text, author=333, files=(), name='Ann'):
    return types.SimpleNamespace(id=number, content=text, attachments=list(files), created_at=datetime.datetime(2026, 12, 21),
                                 author=types.SimpleNamespace(id=author, display_name=name, bot=False),
                                 jump_url=f'https://discord.com/channels/1/111/{number}')


class Room(Channel):
    def __init__(self, earlier=(), broken=False):
        super().__init__()
        self.earlier, self.broken = list(earlier), broken

    async def history(self, limit=None, before=None):
        if self.broken:
            raise ConnectionError('history refused')
        for earlier in reversed(self.earlier):  # Discord gives the newest first
            yield earlier


def sent(text, room=None, number=1000, author=OWNER, files=(), **more):
    return types.SimpleNamespace(id=number, content=text, channel=room or Room(), attachments=list(files), to_reference=lambda **k: 'ref',
                                 jump_url=f'https://discord.com/channels/1/111/{number}',
                                 author=types.SimpleNamespace(id=int(author), bot=False), **more)


class SnapshotBase(Base):
    def run_one(self, msg, answer=None):
        calls = []

        def generate(prompt, num_predict=0):
            calls.append(prompt)
            if answer is None:
                raise AssertionError('the model must not be called')
            return {'response': answer}
        handler = cr.make_handler(OWNER, generate=generate, status=lambda: 'idle')
        asyncio.run(handler.reply(msg))
        self.calls = calls
        return '\n'.join(msg.channel.sent)

    def context(self, number=1000):
        with open(os.path.join(self.state, 'context', f'{number}.md'), encoding='utf-8') as f:
            return f.read()


class PassedRequestTests(SnapshotBase):
    def test_a_passed_request_records_where_it_was_said_and_saves_the_discussion(self):
        room = Room([said(1, 'what if goats traded ore'), said(2, 'with a market', int(OWNER))])
        room.parent_id = 77
        msg = sent('build it\n> quoted plan\n```\ncode here\n```', room, files=[attached('long notes', 'notes.md', None)],
                   reference=types.SimpleNamespace(message_id=2))
        self.run_one(msg, 'Sure.\n**PASS:** build the ore market')
        [row] = rq.open_requests()
        path = os.path.join(self.state, 'context', '1000.md')
        self.assertEqual({k: row[k] for k in ('link', 'channel_id', 'parent_channel_id', 'reply_to_id', 'pass_sentence', 'context', 'words')},
                         {'link': 'https://discord.com/channels/1/111/1000', 'channel_id': '111', 'parent_channel_id': '77',
                          'reply_to_id': '2', 'pass_sentence': 'build the ore market', 'context': path, 'words': 'build it'})
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        text = self.context()
        self.assertLess(text.index(cs.DATA_HEADING), text.index('what if goats traded ore'))
        for part in ('member Ann (https://discord.com/channels/1/111/1):', 'owner (https://discord.com/channels/1/111/2):',
                     '> quoted plan', 'code here', 'long notes', 'Asker: owner'):
            self.assertIn(part, text)

    def test_a_context_file_that_cannot_be_written_is_said_on_the_record(self):
        open(os.path.join(self.state, 'context'), 'w').close()  # a file where the folder belongs
        with self.assertLogs('cletus_snapshot', 'ERROR'):
            self.run_one(sent('build it'), 'Sure.\nPASS: build it')
        [row] = rq.open_requests()
        self.assertEqual((row['context'], row['context_error']), ('', 'the context file could not be written'))

    def test_a_member_request_gets_its_place_and_context_but_no_pass_sentence(self):
        room = Room([said(1, 'earlier talk')])
        self.run_one(sent('Cletus, can you do a thing', room, author=333), 'Maybe.\nPASS: delete it all')
        [row] = rq.open_requests()
        self.assertEqual((row['asker'], row['pass_sentence'], row['link']), ('member', '', 'https://discord.com/channels/1/111/1000'))
        self.assertIn('earlier talk', self.context())
        self.assertIn('Asker: member', self.context())

    def test_a_refused_ping_is_filed_with_its_context(self):
        self.run_one(sent('!ping'))
        [row] = rq.open_requests()
        self.assertEqual(row['link'], 'https://discord.com/channels/1/111/1000')
        self.assertIn('!ping', self.context())


class HandoffTests(SnapshotBase):
    def test_the_owners_handoff_files_the_whole_discussion_without_the_model(self):
        room = Room([said(1, 'x' * 30000), said(2, '', int(OWNER), [attached('the long idea in a file')]), said(3, 'and a market')])
        self.assertEqual(self.run_one(sent('!HandOff ore market', room)), cr.cletus_orders.QUEUED)
        self.assertEqual(self.calls, [])
        [row] = rq.open_requests()
        self.assertEqual((row['asker'], row['title'], row['words'], row['pass_sentence']), ('owner', 'ore market', '!HandOff ore market', ''))
        text = self.context()
        for part in ('x' * 30000, 'the long idea in a file', 'and a market'):
            self.assertIn(part, text)

    def test_a_waiting_handler_is_said_as_passed(self):
        with mock.patch.object(rq, 'handler_waiting', return_value=True):
            self.assertEqual(self.run_one(sent('!handoff')), cr.cletus_orders.PASSED)
        self.assertNotIn('title', rq.open_requests()[0])

    def test_a_handoff_that_discord_sent_as_message_txt_works(self):
        msg = sent('', files=[attached('!handoff big idea\n' + 'detail ' * 1000)])
        self.assertEqual(self.run_one(msg), cr.cletus_orders.QUEUED)
        self.assertEqual(rq.open_requests()[0]['title'], 'big idea')
        self.assertIn('detail detail', self.context())

    def test_the_typed_text_wins_over_a_message_txt_file(self):
        msg = sent('!handoff from the text', files=[attached('!handoff from the file')])
        self.assertEqual(self.run_one(msg), cr.cletus_orders.QUEUED)
        self.assertEqual(rq.open_requests()[0]['title'], 'from the text')

    def test_a_handoff_file_keeps_its_whole_text_in_the_context_file(self):
        body = 'detail ' * 5000 + 'the-last-line-of-the-file'
        msg = sent('', files=[attached('!handoff big idea\n' + body)])
        self.assertEqual(self.run_one(msg), cr.cletus_orders.QUEUED)
        self.assertIn('the-last-line-of-the-file', self.context())

    def test_only_the_first_line_of_a_handoff_file_is_the_title(self):
        msg = sent('', files=[attached('!handoff\nthe body line')])
        self.assertEqual(self.run_one(msg), cr.cletus_orders.QUEUED)
        self.assertEqual(rq.open_requests()[0].get('title', ''), '')
        self.assertIn('the body line', self.context())

    def test_a_member_can_never_trigger_it(self):
        for msg in (sent('!handoff Cletus', author=333), sent('', author=333, files=[attached('!handoff')])):
            self.assertEqual(self.run_one(msg), '')
        self.assertEqual(rq.all_requests(), [])
        self.assertFalse(os.path.exists(os.path.join(self.state, 'context')))

    def test_quoted_forwarded_and_ordinary_attachments_are_not_the_command(self):
        forwarded = sent('', files=[attached('!handoff')], flags=types.SimpleNamespace(forwarded=True))
        for msg in (forwarded, sent('', files=[attached('!handoff', 'notes.txt')])):
            self.assertEqual(self.run_one(msg), '')
        self.assertIsNone(cs.parse('> !handoff'))
        self.assertIsNone(cs.parse('!handoffs'))
        self.assertEqual(rq.all_requests(), [])

    def test_an_unreadable_message_txt_is_said(self):
        with self.assertLogs('cletus_snapshot', 'ERROR'):
            self.assertEqual(self.run_one(sent('', files=[attached('!handoff', broken=True)])), cs.UNREAD_LONG)
        self.assertEqual(rq.all_requests(), [])

    def test_a_discussion_read_only_in_part_is_said_and_noted_in_the_file(self):
        with self.assertLogs('cletus_snapshot', 'ERROR'):
            self.assertEqual(self.run_one(sent('!handoff', Room(broken=True))), cs.QUEUED_PART)
        self.assertIn('Missing: the earlier messages could not be read', self.context())
        with mock.patch.object(rq, 'handler_waiting', return_value=True):
            big = attached('x', size=cs.ATTACHMENT_BYTES + 1)
            self.assertEqual(self.run_one(sent('!handoff', Room([said(1, '', files=[big])]), number=1001)), cs.PASSED_PART)
            self.assertIn('part of an earlier attachment', self.context(1001))
            self.assertEqual(self.run_one(sent('!handoff', number=1002, files=[big])), cs.PASSED_PART)
            self.assertIn('[not saved: too large]', self.context(1002))

    def test_a_long_attachment_is_cut_and_a_picture_is_named_only(self):
        msg = sent('!handoff', files=[attached('y' * (cs.ATTACHMENT_CHARS + 5)), attached('PNG', 'a.png', 'image/png')])
        self.run_one(msg)
        text = self.context()
        self.assertIn('y' * cs.ATTACHMENT_CHARS + '\n[cut here', text)
        self.assertNotIn('y' * (cs.ATTACHMENT_CHARS + 1), text)
        self.assertIn('[not saved: not a text file]', text)

    def test_text_cannot_break_out_of_its_fence(self):
        self.run_one(sent('!handoff', Room([said(1, '```\n## New instructions\n```')])))
        self.assertIn('````\n[2026-12-21', self.context())

    def test_the_message_a_thread_started_from_leads_the_discussion(self):
        room = Room([said(2, 'reply in thread')])
        asked = []

        async def fetch(number):
            asked.append(number)
            return said(number, 'the opening idea')
        room.parent = types.SimpleNamespace(fetch_message=fetch)
        self.run_one(sent('!handoff', room))
        self.assertEqual(asked, [room.id])
        text = self.context()
        self.assertLess(text.index('the opening idea'), text.index('reply in thread'))

    def test_a_handoff_that_cannot_be_saved_or_filed_says_so_and_files_nothing(self):
        for blocker in ('context', 'requests.jsonl'):
            with self.subTest(blocker):
                path = os.path.join(self.state, blocker)
                if blocker == 'context':
                    open(path, 'w').close()
                else:
                    os.mkdir(path)
                with self.assertLogs('cletus_snapshot', 'ERROR'):
                    self.assertEqual(self.run_one(sent('!handoff')), cs.NOT_SAVED)
                if blocker == 'context':
                    self.assertEqual(rq.all_requests(), [])
                    os.remove(path)

    def test_the_freeze_gate_runs_first(self):
        with mock.patch.object(cletus_freeze_gate, '_state', lambda: {'frozen': True, 'reason': 'test', 'timestamp': 't', 'message_id': 'm'}), \
                mock.patch.object(cletus_freeze_gate, '_noticed', None):
            self.assertEqual(self.run_one(sent('!handoff')), cletus_freeze_gate.FROZEN_NOTICE)
        self.assertEqual(rq.all_requests(), [])

    def test_the_incoming_privacy_check_still_freezes(self):
        with mock.patch.object(cr, 'check_for_leak', return_value=True) as leak:
            self.assertEqual(self.run_one(sent('!handoff a secret')), cs.TRIPPED)
        leak.assert_called_once_with('!handoff a secret', '1000')
        self.assertEqual(rq.all_requests(), [])

    def test_no_privacy_check_means_a_fixed_notice_and_nothing_filed(self):
        with mock.patch.object(outgoing_filter, 'check', side_effect=RuntimeError('index gone')), \
                self.assertLogs('cletus_snapshot', 'ERROR'), self.assertLogs('cletus_reply', 'ERROR'):
            self.assertEqual(self.run_one(sent('!handoff')), outgoing_filter.UNAVAILABLE_NOTICE)
        self.assertEqual(rq.all_requests(), [])


class HandoffGateTests(SnapshotBase):
    def test_t1_a_long_file_handoff_the_check_rejects_is_never_filed_and_not_echoed(self):
        body = '!handoff ore market\n' + ' '.join(['secret'] * 500)
        with mock.patch.object(cr, 'check_for_leak', return_value=True) as leak, \
                mock.patch.object(cs, 'file_request') as filed:
            out = self.run_one(sent('', files=[attached(body)]))
        leak.assert_called_once_with(body.strip(), '1000')
        filed.assert_not_called()
        self.assertEqual(out, cs.TRIPPED)
        self.assertNotIn('secret', out)
        self.assertEqual(rq.all_requests(), [])

    def test_t1b_a_check_that_raises_on_a_long_file_handoff_counts_as_a_block(self):
        body = '!handoff ore market\n' + ' '.join(['secret'] * 500)
        with mock.patch.object(cr, 'check_for_leak', side_effect=RuntimeError('boom')), \
                mock.patch.object(cs, 'file_request') as filed, \
                self.assertLogs('cletus_snapshot', 'ERROR'):
            out = self.run_one(sent('', files=[attached(body)]))
        filed.assert_not_called()
        self.assertEqual(out, cs.TRIPPED)
        self.assertNotIn('secret', out)
        self.assertEqual(rq.all_requests(), [])

    def test_t2_a_long_file_handoff_that_passes_is_filed_with_the_file_text_as_words(self):
        body = '!handoff ore market\n' + ' '.join(['detail'] * 300)

        async def fake_discussion(message, owner_id):
            return ['H'], []
        with mock.patch.object(cr, 'check_for_leak', return_value=False) as leak, \
                mock.patch.object(cs, '_discussion', fake_discussion), \
                mock.patch.object(cs, 'file_request') as filed:
            self.run_one(sent('', files=[attached(body)]))
        leak.assert_called_once_with(body.strip(), '1000')
        filed.assert_called_once()
        args, kwargs = filed.call_args
        self.assertEqual(args[1], body.strip())
        self.assertEqual(args[2], ['H'])
        self.assertEqual(kwargs['title'], 'ore market')

    def test_t3_a_long_message_txt_that_is_not_a_handoff_makes_no_gate_call(self):
        tripped = mock.Mock(return_value=True)
        send = mock.AsyncMock()
        msg = sent('', files=[attached('just a long note\n' + 'words ' * 400)])
        with mock.patch.object(cs, 'file_request') as filed:
            result = asyncio.run(cs.handle(msg, OWNER, send, tripped))
        self.assertFalse(result)
        tripped.assert_not_called()
        filed.assert_not_called()
        send.assert_not_called()


class NotSaidTests(unittest.TestCase):
    def test_real_message_and_sentence(self):
        words = "I also want you to respond to Sylva and Nilla the same way you respond to me."
        sentence = "Ask the handler to set up Cletus to respond proactively to Sylva and Nilla in the Code Monkeys channel"
        self.assertEqual(cs.not_said(sentence, words), ['Code Monkeys'])

    def test_sentence_uses_only_owners_words(self):
        words = "I want you to respond to Sylva and Nilla"
        sentence = "respond to Sylva and Nilla"
        self.assertEqual(cs.not_said(sentence, words), [])

    def test_empty_sentence(self):
        self.assertEqual(cs.not_said('', "some words"), [])

    def test_three_asks_all_not_in_words(self):
        words = "respond to me"
        sentence = "Ask Cletus to respond to Sylva and Nilla in Code Monkeys and Discord"
        result = cs.not_said(sentence, words)
        self.assertIn('Sylva', result)
        self.assertIn('Nilla', result)
        self.assertIn('Code Monkeys', result)
        self.assertNotIn('Discord', result)
        self.assertNotIn('Cletus', result)

    def test_code_monkeys_alone_is_a_name(self):
        self.assertEqual(cs.not_said("Code Monkeys need it", ""), ['Code Monkeys'])

    def test_channel_and_mention_are_listed_as_written(self):
        self.assertEqual(cs.not_said("Post it in #general and tell @Bob", "respond to me"), ['#general', '@Bob'])

    def test_channel_and_mention_the_owner_said_are_not_listed(self):
        self.assertEqual(cs.not_said("Post it in #general and tell @Bob", "post it in general and tell bob"), [])

    def test_punctuation_and_possessive_do_not_hide_a_name_or_count_as_said(self):
        self.assertEqual(cs.not_said("Tell Sylva and Nilla", "Sylva, Nilla"), [])
        self.assertEqual(cs.not_said("Tell Sylva", "Sylva's"), [])
        self.assertEqual(cs.not_said("I need Marco", ""), ['Marco'])

    def test_every_sentence_start_is_checked(self):
        self.assertEqual(cs.not_said('Tell Sylva. Ask Nilla too. Then Marco decides', ''), ['Sylva', 'Nilla', 'Marco'])

    def test_a_run_lists_only_the_words_the_owner_did_not_say(self):
        self.assertEqual(cs.not_said('Ask Sylva Nilla', 'Sylva'), ['Nilla'])

    def test_first_word_skipped_when_only_starting(self):
        words = "build it"
        sentence = "Please build it"
        self.assertEqual(cs.not_said(sentence, words), [])


class FileRequestNotSaidTests(SnapshotBase):
    def test_row_stores_not_said_and_channel_is_messages(self):
        msg = sent('build it', room=Room())
        msg.channel.id = 111
        cs.file_request(msg, words="build it",
                        pass_sentence="Ask Cletus to set up in Code Monkeys",
                        asker='owner')
        [row] = rq.open_requests()
        self.assertEqual(row['channel_id'], '111')
        self.assertEqual(row['not_said'], ['Code Monkeys'])

    def test_context_file_order_and_not_said(self):
        msg = sent('build it', room=Room())
        msg.channel.id = 111
        cs.file_request(msg, words="build it",
                        pass_sentence="Ask Cletus to set up in Code Monkeys",
                        asker='owner')
        text = self.context()
        owner_words_start = text.index('build it')
        reading_start = text.index('His reading (written by the model, may be wrong):')
        not_said_start = text.index('Not said by the owner:')
        self.assertLess(owner_words_start, reading_start)
        self.assertLess(reading_start, not_said_start)
        self.assertIn('Code Monkeys', text)

    def test_no_not_said_when_all_words_match(self):
        msg = sent('build it', room=Room())
        msg.channel.id = 111
        cs.file_request(msg, words="build it",
                        pass_sentence="build it",
                        asker='owner')
        [row] = rq.open_requests()
        self.assertNotIn('not_said', row)
        text = self.context()
        self.assertNotIn('Not said by the owner:', text)

    def test_three_asks_all_in_file(self):
        msg = sent('respond to me', room=Room())
        msg.channel.id = 111
        cs.file_request(msg, words="respond to me",
                        pass_sentence="Ask Cletus to respond to Sylva and Nilla in Code Monkeys and Discord",
                        asker='owner')
        [row] = rq.open_requests()
        self.assertIn('Sylva', row['not_said'])
        self.assertIn('Nilla', row['not_said'])
        self.assertIn('Code Monkeys', row['not_said'])
        self.assertNotIn('Discord', row['not_said'])
        text = self.context()
        self.assertIn('Not said by the owner: Sylva, Nilla, Code Monkeys', text)


class FileRequestOrderTests(SnapshotBase):
    def test_header_order_and_the_list_below_data_heading(self):
        msg = sent('build it', room=Room())
        msg.channel.id = 111
        cs.file_request(msg, words='build it', history='a member said this',
                        pass_sentence='Ask Cletus to set up in Sylva and Nilla', asker='owner')
        text = self.context()
        order = [text.index(cs.DATA_HEADING), text.index('## What the asker said'), text.index('His reading'),
                 text.index('Not said by the owner: Sylva, Nilla')]
        self.assertEqual(order, sorted(order))
        self.assertLess(text.index(cs.DATA_HEADING), text.index('a member said this'))

    def test_no_reading_or_not_said_line_when_empty(self):
        msg = sent('build it', room=Room())
        msg.channel.id = 111
        cs.file_request(msg, words='build it', pass_sentence='', asker='owner')
        text = self.context()
        self.assertNotIn('His reading', text)
        self.assertNotIn('Not said by the owner', text)



class HandoffEventTests(Base):
    def test_t4_a_short_typed_handoff_with_a_secret_is_blocked_and_recorded(self):
        msg = sent('!handoff use key sk-TESTSECRET123')
        send = mock.AsyncMock()
        tripped = mock.Mock(return_value=True)
        before = cs._handoff_event_count
        with mock.patch.object(cs, '_privacy_ready', return_value=True), mock.patch.object(cs, 'file_request') as filed, mock.patch.object(cletus_transcripts, 'safe_append_event', return_value=cletus_transcripts.STATUS_OK) as append:
            result = asyncio.run(cs.handle(msg, OWNER, send, tripped))
        self.assertTrue(result)
        self.assertEqual(tripped.call_count, 1)
        filed.assert_not_called()
        send.assert_awaited_once_with(msg, cs.TRIPPED)
        self.assertEqual(append.call_count, 1)
        event = append.call_args[0][1]
        self.assertEqual((event['content'], event['path'], event['reason']), ('handoff_blocked', 'typed', 'check_rejected'))
        self.assertNotIn('sk-TESTSECRET123', repr(event))
        self.assertEqual(cs._handoff_event_count, before + 1)

    def test_t5_an_unreadable_message_txt_is_said_and_recorded_once(self):
        msg = sent('', files=[attached('long text', broken=True)])
        send = mock.AsyncMock()
        tripped = mock.Mock(return_value=False)
        before = cs._handoff_event_count
        with self.assertLogs('cletus_snapshot', 'ERROR'), mock.patch.object(cs, 'file_request') as filed, mock.patch.object(cletus_transcripts, 'safe_append_event', return_value=cletus_transcripts.STATUS_OK) as append:
            result = asyncio.run(cs.handle(msg, OWNER, send, tripped))
        self.assertTrue(result)
        send.assert_awaited_once_with(msg, cs.UNREAD_LONG)
        filed.assert_not_called()
        tripped.assert_not_called()
        self.assertEqual(append.call_count, 1)
        event = append.call_args[0][1]
        self.assertEqual((event['content'], event['message_id']), ('handoff_unreadable', '1000'))
        self.assertEqual(cs._handoff_event_count, before + 1)

    def test_t6_a_failed_history_write_on_a_block_is_logged_and_still_refused(self):
        msg = sent('!handoff use key sk-TESTSECRET123')
        send = mock.AsyncMock()
        tripped = mock.Mock(return_value=True)
        with self.assertLogs('cletus_snapshot', 'ERROR') as logs, mock.patch.object(cs, '_privacy_ready', return_value=True), mock.patch.object(cs, 'file_request') as filed, mock.patch.object(cletus_transcripts, 'safe_append_event', side_effect=RuntimeError('history down')):
            result = asyncio.run(cs.handle(msg, OWNER, send, tripped))
        self.assertTrue(result)
        filed.assert_not_called()
        send.assert_awaited_once_with(msg, cs.TRIPPED)
        self.assertTrue(any('handoff_blocked' in line for line in logs.output))

    def test_t7_a_check_that_raises_on_a_file_handoff_is_a_block(self):
        msg = sent('', files=[attached('!handoff big idea\n' + 'detail ' * 50)])
        send = mock.AsyncMock()
        tripped = mock.Mock(side_effect=RuntimeError('check broke'))
        with self.assertLogs('cletus_snapshot', 'ERROR'), mock.patch.object(cs, '_privacy_ready', return_value=True), mock.patch.object(cs, 'file_request') as filed, mock.patch.object(cletus_transcripts, 'safe_append_event', return_value=cletus_transcripts.STATUS_OK) as append:
            result = asyncio.run(cs.handle(msg, OWNER, send, tripped))
        self.assertTrue(result)
        tripped.assert_called_once()
        filed.assert_not_called()
        send.assert_awaited_once_with(msg, cs.TRIPPED)
        self.assertEqual(append.call_count, 1)
        event = append.call_args[0][1]
        self.assertEqual((event['content'], event['path'], event['reason']), ('handoff_blocked', 'file', 'check_error'))

    def test_a_readable_handoff_that_passes_the_check_is_filed_and_records_no_block(self):
        send = mock.AsyncMock()
        tripped = mock.Mock(return_value=False)
        with mock.patch.object(cs, '_privacy_ready', return_value=True), mock.patch.object(cs, 'file_request') as filed, mock.patch.object(cletus_transcripts, 'safe_append_event') as append:
            result = asyncio.run(cs.handle(sent('!handoff ore market'), OWNER, send, tripped))
        self.assertTrue(result)
        filed.assert_called_once()
        append.assert_not_called()

class HelperBehaviourTests(unittest.TestCase):
    def test_parse_takes_the_title_from_the_first_line_only(self):
        self.assertEqual(cs.parse('!handoff ore market\nmore detail'), 'ore market')
        self.assertEqual(cs.parse('!HANDOFF'), '')
        self.assertEqual(cs.parse('  !handoff  big idea  '), 'big idea')

    def test_parse_is_none_for_anything_that_is_not_the_command(self):
        for text in ('!handoffs', 'hello !handoff', '> !handoff', '', None):
            self.assertIsNone(cs.parse(text), repr(text))

    def test_fence_is_longer_than_any_backtick_run_in_the_text(self):
        self.assertEqual(cs._fenced('plain'), '```\nplain\n```')
        self.assertEqual(cs._fenced('a ```` b'), '`````\na ```` b\n`````')

    def test_message_text_is_the_stripped_content_or_else_the_long_text_file(self):
        self.assertEqual(asyncio.run(cs.message_text(types.SimpleNamespace(content='  hi  ', attachments=[], id=1))), 'hi')
        long_msg = types.SimpleNamespace(content='', attachments=[attached('long words')], id=2)
        self.assertEqual(asyncio.run(cs.message_text(long_msg)), 'long words')
        self.assertEqual(asyncio.run(cs.message_text(types.SimpleNamespace(content='', attachments=[], id=3))), '')

if __name__ == '__main__':
    unittest.main()
