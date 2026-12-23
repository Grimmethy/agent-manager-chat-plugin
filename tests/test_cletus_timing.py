'''Fake-clock timing tests for Cletus's acknowledgement window (awake FF-3). Nothing here reaches Discord, a model or a live service.

Run with: python3 tests/test_cletus_timing.py   (or python3 -m unittest discover -s tests -p 'test_cletus_timing.py')
'''
import asyncio
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_discord_config as cdc  # noqa: E402
import cletus_guard_test_support  # noqa: E402
import cletus_reply as cr  # noqa: E402
import cletus_requests  # noqa: E402
import cletus_status  # noqa: E402
import outgoing_filter  # noqa: E402

REAL_ANSWER = cr._answer  # kept before setUp replaces it with a fake

# /api/instances fixtures, as JSON text.
BUSY = json.dumps([{'instanceId': 'w1', 'currentTaskId': 'task-1', 'stale': False}])
FREE = json.dumps([{'instanceId': 'w1', 'currentTaskId': None, 'stale': False}])
STALE_FREE = json.dumps([{'instanceId': 'w1', 'currentTaskId': None, 'stale': True}])
MIXED = json.dumps([{'instanceId': 'w1', 'currentTaskId': 'task-1'},
                    {'instanceId': 'w2', 'currentTaskId': None, 'stale': True}])


def setUpModule():
    cletus_guard_test_support.hermetic_guard_module()


class FakeClockLoop(asyncio.SelectorEventLoop):
    '''An event loop whose clock moves only when it would otherwise sleep: waiting for a timer jumps the clock to it.'''

    def __init__(self):
        super().__init__()
        self._now = 0.0
        real_select = self._selector.select

        def select(timeout=None):
            if timeout is None:
                return real_select(None)
            if timeout > 0:
                self._now += timeout
            return real_select(0)
        self._selector.select = select

    def time(self):
        return self._now


class Channel:
    id = 111

    def __init__(self, fail_edit=False):
        self.sends = []
        self.edits = []
        self.fail_edit = fail_edit

    async def send(self, text, **kwargs):
        self.sends.append((text, kwargs))
        return types.SimpleNamespace(id=500 + len(self.sends))

    async def fetch_message(self, message_id):
        channel = self

        async def edit(content=None):
            if channel.fail_edit:
                raise ConnectionError('edit refused')
            channel.edits.append((message_id, content))
        return types.SimpleNamespace(id=message_id, edit=edit)


def message(channel, mid=1):
    return types.SimpleNamespace(id=mid, content='hello', channel=channel, to_reference=lambda **k: 'ref',
                                 author=types.SimpleNamespace(id=222, bot=False))


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.TemporaryDirectory()
        self.addCleanup(self.state.cleanup)
        env = mock.patch.dict(os.environ, {'CHAT_HANDLER_STATE': self.state.name})
        env.start()
        self.addCleanup(env.stop)
        self.instances = BUSY
        self.lane_reads = 0
        self.posted = []  # (fake clock, text)
        for patch in (mock.patch.object(cletus_status.urllib.request, 'urlopen', self.fake_urlopen),
                      mock.patch.object(cr.asyncio, 'to_thread', self.inline),
                      mock.patch.object(cr, '_answer', self.fake_answer),
                      mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False, categories=[]))):
            patch.start()
            self.addCleanup(patch.stop)
        cdc.set_status('connected')

    def fake_urlopen(self, url, timeout=None):
        self.lane_reads += 1
        return io.BytesIO(self.instances.encode())

    @staticmethod
    async def inline(func, *args):
        return func(*args)  # no worker thread: the fake clock would otherwise run on while it works

    async def fake_answer(self, msg, text, allowed='', notify=None):
        self.posted.append((round(asyncio.get_running_loop().time(), 6), text))
        return types.SimpleNamespace(id=99)

    def requests(self, *rows):
        with open(os.path.join(self.state.name, 'requests.jsonl'), 'w', encoding='utf-8') as f:
            for rid, asker in rows:
                f.write(json.dumps({'id': rid, 'asker': asker}) + '\n')

    def stored(self):
        return {r['id']: r for r in cletus_requests.all_requests()}

    def run_ack(self, delay, result='answer', msg=None, window=10):
        '''Run one owner answer that takes `delay` fake seconds. Returns (result, the fake clock at the end, the call_later handles).'''
        msg = msg or message(Channel())
        loop = FakeClockLoop()
        handles = []
        real_call_later = loop.call_later

        def spy(delay_, callback, *args):
            handle = real_call_later(delay_, callback, *args)
            handles.append(handle)
            return handle
        loop.call_later = spy

        async def answer(*args):
            await asyncio.sleep(delay)
            self.posted.append((round(loop.time(), 6), 'answer'))
            return result

        try:
            out = loop.run_until_complete(cr._reply_with_ack(msg, window, answer, 'x'))
        finally:
            end = loop.time()
            loop.close()
        return out, end, handles

    def test_a_direct_answer_at_5_seconds_gets_no_acknowledgement(self):
        self.requests(('1', 'owner'))
        out, end, _ = self.run_ack(5)
        self.assertEqual(out, 'answer')
        self.assertEqual(self.posted, [(5.0, 'answer')])
        self.assertEqual(end, 5.0)
        self.assertNotIn('ack_message_id', self.stored()['1'])

    def test_an_acknowledgement_at_10_seconds_and_the_answer_at_30(self):
        self.requests(('o0', 'owner'), ('1', 'owner'))
        out, end, _ = self.run_ack(30)
        self.assertEqual(out, 'answer')
        self.assertEqual(self.posted, [(10.0, cr.cletus_orders.ACK_AHEAD_TEXT.format(1)), (30.0, 'answer')])
        self.assertEqual(self.stored()['1']['ack_message_id'], '99')

    def test_owner_work_is_ordered_before_member_and_background_work(self):
        self.requests(('b', 'background'), ('m', 'member'), ('1', 'owner'))
        self.assertEqual([r['id'] for r in cletus_requests.open_requests()], ['1', 'm', 'b'])
        self.assertEqual(cletus_requests.ahead_count({'id': '1'}), 0)
        self.assertEqual(cletus_requests.ahead_count({'id': 'm'}), 1)
        self.assertEqual(cletus_requests.ahead_count({'id': 'b'}), 2)
        self.run_ack(30)  # the owner has nothing ahead, so he is only told he is on it
        self.assertEqual(self.posted[0], (10.0, '(I am on it.)'))

    def test_a_lane_that_frees_before_10_seconds_cancels_the_deadline(self):
        self.requests(('1', 'owner'))
        out, end, handles = self.run_ack(3)
        self.assertEqual(out, 'answer')
        self.assertEqual(end, 3.0)  # the clock never reached the 10 s deadline
        self.assertTrue(handles and all(h.cancelled() for h in handles))
        self.assertEqual(self.lane_reads, 0)
        self.assertEqual(self.posted, [(3.0, 'answer')])

    def test_a_free_lane_at_10_seconds_posts_nothing_but_the_answer(self):
        self.requests(('1', 'owner'))
        self.instances = FREE
        self.run_ack(30)
        self.assertEqual(self.posted, [(30.0, 'answer')])

    def test_no_answer_by_the_end_of_the_job_edits_the_acknowledgement_to_failed(self):
        self.requests(('1', 'owner'))
        channel = Channel()
        out, _, _ = self.run_ack(30, result=None, msg=message(channel))
        self.assertIsNone(out)
        self.assertEqual(channel.edits, [(99, cr.cletus_orders.ACK_FAILED_TEXT)])
        self.assertNotIn('failed', self.stored()['1'])

    def test_a_failed_edit_is_logged_and_the_record_marked_failed(self):
        self.requests(('1', 'owner'))
        channel = Channel(fail_edit=True)
        with self.assertLogs('cletus_reply', level='ERROR'):
            self.run_ack(30, result=None, msg=message(channel))
        self.assertEqual(channel.edits, [])
        self.assertIs(self.stored()['1']['failed'], True)

    def test_an_answer_that_arrives_is_never_edited_to_failed(self):
        self.requests(('1', 'owner'))
        channel = Channel()
        self.run_ack(30, msg=message(channel))
        self.assertEqual(channel.edits, [])

    def test_the_answer_is_posted_as_a_reply_that_mentions_the_asker(self):
        channel = Channel()
        asyncio.run(REAL_ANSWER(message(channel), 'the answer'))
        self.assertEqual(channel.sends, [('the answer', {'reference': 'ref', 'mention_author': True})])

    def test_stale_and_busy_workers_are_not_free(self):
        for fixture in (BUSY, STALE_FREE, MIXED, '[]'):
            self.instances = fixture
            self.assertIs(cletus_status.lane_free(), False, fixture)
        self.instances = FREE
        self.assertIs(cletus_status.lane_free(), True)
        self.instances = MIXED
        self.assertEqual(cletus_status.busy_lanes()[0], 'Busy lanes: 1')

    def test_busy_and_stale_lanes_get_the_acknowledgement(self):
        for fixture in (MIXED, STALE_FREE):
            self.posted.clear()
            self.instances = fixture
            self.requests(('1', 'owner'))
            self.run_ack(30)
            self.assertEqual([t for _, t in self.posted], ['(I am on it.)', 'answer'], fixture)


if __name__ == '__main__':
    unittest.main()
