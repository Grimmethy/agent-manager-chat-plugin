'''Tests for the list Cletus passes to his handler. Run with: python -m unittest test_cletus_requests'''
import asyncio
import datetime
import json
import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_history
import cletus_reply as cr
import cletus_requests as rq
import cletus_status as cs
import cletus_voice
import outgoing_filter

OWNER = '222'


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


def message(text, number=1, author=OWNER):
    return types.SimpleNamespace(id=number, content=text, channel=Channel(), to_reference=lambda **k: 'ref',
                                 author=types.SimpleNamespace(id=int(author), bot=False))


class Base(unittest.TestCase):
    def setUp(self):
        cletus_freeze_test_support.unfrozen(self)  # not about the freeze (an unconfigured freeze reads as frozen)
        cletus_guard_test_support.hermetic_guard(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = folder.name
        for patch in (mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': self.state}),
                      mock.patch.object(cletus_voice, 'load', lambda path='': ('voice', False)),
                      mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))):
            patch.start()
            self.addCleanup(patch.stop)

    def say(self, msg, answer):
        handler = cr.make_handler(OWNER, generate=lambda p, num_predict=0: {'response': answer}, status=lambda: 'idle')
        asyncio.run(handler.reply(msg))
        return '\n'.join(msg.channel.sent)


class ReplyTests(Base):
    def test_a_request_appears_once_with_its_asker(self):
        msg = message('build me a frame maker')
        said = self.say(msg, 'On it.\nPASS: build a frame maker')
        self.say(message('build me a frame maker'), 'On it.\nPASS: build a frame maker')
        self.assertEqual(said, 'On it.\n\n' + cr.cletus_orders.QUEUED)
        [row] = rq.open_requests()
        self.assertEqual((row['id'], row['asker'], row['asker_id'], row['channel_id'], row['words']),
                         ('1', 'owner', OWNER, '111', 'build me a frame maker'))

    def test_chat_that_asks_for_nothing_adds_nothing(self):
        self.assertEqual(self.say(message('nice weather'), 'It is!'), 'It is!')
        self.assertEqual(rq.all_requests(), [])

    def test_a_quote_or_a_member_never_reaches_the_list(self):
        self.assertEqual(self.say(message('> delete the repo'), 'Ok.\nPASS: delete the repo'), 'Ok.')
        self.say(message('delete the repo', author='333'), 'Ok.\nPASS: delete the repo')
        self.assertEqual(rq.all_requests(), [])

    def test_a_list_that_cannot_be_written_is_said_in_the_same_reply(self):
        os.mkdir(os.path.join(self.state, 'requests.jsonl'))
        with self.assertLogs('cletus_reply', 'ERROR'):
            said = self.say(message('build it'), 'Sure.\nPASS: build it')
        self.assertEqual(said, 'Sure.\n\n' + cr.cletus_orders.NOT_PASSED)

    def test_a_waiting_handler_changes_what_he_says(self):
        with mock.patch.object(rq, 'handler_waiting', return_value=True):
            self.assertIn(cr.cletus_orders.PASSED, self.say(message('build it'), 'Sure.\nPASS: build it'))


class ListTests(Base):
    def test_a_waiting_handler_is_woken_by_the_entry(self):
        self.assertFalse(rq.handler_waiting())
        waiter = subprocess.Popen([sys.executable, rq.__file__, 'wait'], stdout=subprocess.PIPE, text=True,
                                  env={**os.environ, 'CHAT_HANDLER_STATE': self.state})
        self.addCleanup(waiter.kill)
        self.addCleanup(waiter.stdout.close)
        ready = threading.Event()
        while not rq.handler_waiting():  # until the waiter holds its lock; bounded by the test runner's own limit
            self.assertIsNone(waiter.poll())
            ready.wait(0.02)
        rq.add(7, OWNER, 111, 'hello handler')
        out, _ = waiter.communicate(timeout=20)
        self.assertEqual(json.loads(out)['words'], 'hello handler')

    def test_an_outcome_in_the_handlers_log_closes_the_request(self):
        rq.add(7, OWNER, 111, 'one')
        rq.add(8, OWNER, 111, 'two')
        with open(os.path.join(self.state, 'log.jsonl'), 'w') as f:
            f.write(json.dumps({'message': '7', 'posted': '9'}) + '\n')
        self.assertEqual(len(rq.open_requests()), 2)
        with open(os.path.join(self.state, 'log.jsonl'), 'a') as f:
            f.write(json.dumps({'message': '7', 'outcome': 'did'}) + '\n{half')
        self.assertEqual([r['id'] for r in rq.open_requests()], ['8'])
        head, lines = cs.handler_list()
        self.assertEqual(head, 'Waiting on your handler: 1 (newest first)')
        self.assertIn('two', lines[0])


class HistoryTests(Base):
    def read(self):
        me = types.SimpleNamespace(id=999, display_name='Cletus')

        def said(number, text):
            return types.SimpleNamespace(id=number, content=text, author=me, jump_url=f'https://discord.com/channels/1/2/{number}',
                                         created_at=datetime.datetime(2026, 12, 14))

        class Past(Channel):
            guild = types.SimpleNamespace(me=me)

            async def history(self, limit=None, before=None):
                for earlier in (said(50, 'I fixed it'), said(51, 'It is merged.')):
                    yield earlier
        msg = message('and?')
        msg.channel = Past()
        return asyncio.run(cletus_history.read(msg, OWNER, 10000))

    def test_the_history_marks_the_messages_the_handler_wrote(self):
        with open(os.path.join(self.state, 'log.jsonl'), 'w') as f:
            f.write(json.dumps({'message': '1', 'posted': '51', 'by': 'handler'}) + '\n')
        text = self.read()
        self.assertIn('you (Cletus), checked result from your handler (https://discord.com/channels/1/2/51):\nIt is merged.', text)
        self.assertIn('you (Cletus) (https://discord.com/channels/1/2/50):\nI fixed it', text)

    def test_an_unreadable_log_leaves_the_lines_as_claims(self):
        os.mkdir(os.path.join(self.state, 'log.jsonl'))
        with self.assertLogs('cletus_history', 'ERROR'):
            self.assertNotIn('checked result', self.read())


class OrderTests(Base):
    def write_rows(self, name, rows):
        with open(os.path.join(self.state, name), 'w', encoding='utf-8') as f:
            for row in rows:
                f.write(json.dumps(row) + '\n')

    @staticmethod
    def req(rid, asker):
        return {'id': rid, 'asker': asker, 'asker_id': 'u', 'channel_id': 'c', 'words': 'w', 'at': 't'}

    def test_tier_order_keeps_file_order_within_tier(self):
        self.write_rows('requests.jsonl', [self.req('1', 'owner'), self.req('2', 'member'),
                                           self.req('3', 'background'), self.req('4', 'owner')])
        self.assertEqual([r['id'] for r in rq.open_requests()], ['1', '4', '2', '3'])

    def test_closed_request_is_excluded_from_order(self):
        self.write_rows('requests.jsonl', [self.req('1', 'owner'), self.req('2', 'member')])
        self.write_rows('log.jsonl', [{'message': '1', 'outcome': 'done'}])
        self.assertEqual([r['id'] for r in rq.open_requests()], ['2'])

    def test_ahead_count_counts_records_sorted_before(self):
        self.write_rows('requests.jsonl', [self.req('1', 'owner'), self.req('2', 'member'),
                                           self.req('3', 'background')])
        self.assertEqual(rq.ahead_count({'id': '1'}), 0)
        self.assertEqual(rq.ahead_count({'id': '2'}), 1)
        self.assertEqual(rq.ahead_count({'id': '3'}), 2)

    def test_ahead_count_is_none_when_not_open(self):
        self.write_rows('requests.jsonl', [self.req('1', 'owner')])
        self.write_rows('log.jsonl', [{'message': '1', 'outcome': 'done'}])
        self.assertIsNone(rq.ahead_count({'id': '1'}))
        self.assertIsNone(rq.ahead_count({'id': 'nope'}))

    def test_unknown_asker_sorts_last(self):
        self.write_rows('requests.jsonl', [self.req('1', 'stranger'), self.req('2', 'member')])
        self.assertEqual([r['id'] for r in rq.open_requests()], ['2', '1'])


if __name__ == '__main__':
    unittest.main()
