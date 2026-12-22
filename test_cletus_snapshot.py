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
        self.assertEqual((row['asker'], row['title'], row['words'], row['pass_sentence']), ('owner', 'ore market', '!handoff ore market', ''))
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

    def test_a_member_can_never_trigger_it(self):
        for msg in (sent('!handoff Cletus', author=333), sent('', author=333, files=[attached('!handoff')])):
            self.assertEqual(self.run_one(msg), '')
        self.assertEqual(rq.all_requests(), [])
        self.assertFalse(os.path.exists(os.path.join(self.state, 'context')))

    def test_quoted_forwarded_and_ordinary_attachments_are_not_the_command(self):
        forwarded = sent('', files=[attached('!handoff')], flags=types.SimpleNamespace(forwarded=True))
        for msg in (forwarded, sent('', files=[attached('!handoff', 'notes.txt')]), sent('', files=[attached('hello')])):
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


if __name__ == '__main__':
    unittest.main()
