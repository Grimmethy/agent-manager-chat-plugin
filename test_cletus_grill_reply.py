'''Tests for the grill flow (cletus_grill_flow) and the archive in cletus_grill_store. Fakes only: no Discord, no model, no live settings.'''
import asyncio
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_grill_flow as flow  # noqa: E402
import cletus_grill_store as store  # noqa: E402

OWNER = '7' * 18
MEMBER = '5' * 18
CHANNEL = 11


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Channel:
    id = CHANNEL
    parent_id = None


class _Fake:
    '''One fake channel and owner-side message recorder: send returns an object with an id; file_request records calls.'''
    def __init__(self):
        self.sent = []
        self.requests = []
        self.fail_next_send = False
        self.next_id = 1000
        self.generate_replies = []

    async def send(self, message, text):
        if self.fail_next_send:
            self.fail_next_send = False
            raise RuntimeError('send failed')
        self.next_id += 1
        self.sent.append(text)
        return _Obj(id=self.next_id)

    def file_request(self, message, words, history='', **kw):
        self.requests.append((words, history))

    def generate(self, prompt):
        return {'response': self.generate_replies.pop(0)}


class _Msg:
    _ids = iter(range(5000, 10000))

    def __init__(self, author_id, text, reply_to=None):
        self.id = next(_Msg._ids)
        self.author = _Obj(id=author_id, bot=False)
        self.content = text
        self.channel = _Channel()
        self.reference = _Obj(message_id=reply_to) if reply_to else None
        self.webhook_id = None


ROUND_1 = '1. Who is it for?\nRecommended: the club\n2. When does it start?\nRecommended: next month'
NOTHING = 'NOTHING LEFT TO ASK'


class GrillFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name
        self.fake = _Fake()

    async def step(self, author, text, reply_to=None):
        msg = _Msg(author, text, reply_to)
        return await flow.handle(msg, OWNER, self.fake.send, self.fake.generate, self.fake.file_request, self.state), msg

    def record(self):
        return store.read_open_grill(self.state, str(CHANNEL))

    async def start(self):
        self.fake.generate_replies = [ROUND_1]
        ok, _ = await self.step(OWNER, 'grill this')
        self.assertTrue(ok)

    async def test_plain_chat_is_not_grilled(self):
        ok, _ = await self.step(OWNER, 'hello there')
        self.assertFalse(ok)
        self.assertIsNone(self.record())
        self.assertEqual(self.fake.sent, [])

    async def test_can_you_grill_gets_the_fixed_answer(self):
        ok, _ = await self.step(OWNER, 'Are you able to grill things here?')
        self.assertTrue(ok)
        self.assertIn('round', flow.CAN_GRILL_TEXT)
        self.assertIn('summary', flow.CAN_GRILL_TEXT)
        self.assertIn('yes', flow.CAN_GRILL_TEXT)
        self.assertEqual(self.fake.sent, [flow.CAN_GRILL_TEXT])

    async def test_full_path_start_answers_summary_yes_handover(self):
        await self.start()
        self.assertEqual(self.record()['state'], 'waiting_for_yes')
        self.assertEqual(len(self.record()['rounds']), 1)
        self.fake.generate_replies = ['1. Anything else?\nRecommended: no']
        ok, _ = await self.step(OWNER, '2: no, because it is small')
        self.assertTrue(ok)
        self.assertEqual(len(self.record()['rounds']), 2)
        self.fake.generate_replies = [NOTHING]
        ok, _ = await self.step(OWNER, 'yes to all')
        self.assertTrue(ok)
        rec = self.record()
        self.assertIsNotNone(rec.get('summary_message_id'))
        self.assertIn('Summary of the grill', self.fake.sent[-1])
        self.assertEqual(self.fake.requests, [])
        ok, _ = await self.step(OWNER, 'yes', reply_to=rec['summary_message_id'])
        self.assertTrue(ok)
        self.assertEqual(len(self.fake.requests), 1)
        self.assertEqual(store.read_open_grill(self.state, str(CHANNEL)), None)  # handed over: not open
        self.assertIn('club', self.fake.requests[0][1])  # the whole record is in the context

    async def test_stop_keeps_the_record_and_files_nothing(self):
        await self.start()
        ok, _ = await self.step(OWNER, 'stop')
        self.assertTrue(ok)
        self.assertEqual(self.fake.requests, [])
        self.assertEqual(self.record(), None)
        self.assertIn(flow.STOPPED_TEXT, self.fake.sent)

    async def test_send_it_as_it_is_posts_summary_then_waits_for_yes(self):
        await self.start()
        ok, _ = await self.step(OWNER, 'send it as it is')
        self.assertTrue(ok)
        self.assertIsNotNone(self.record()['summary_message_id'])
        self.assertEqual(self.fake.requests, [])
        ok, _ = await self.step(OWNER, 'yes', reply_to=self.record()['summary_message_id'])
        self.assertEqual(len(self.fake.requests), 1)

    async def test_member_remark_is_recorded_as_theirs_and_not_decided(self):
        await self.start()
        ok, _ = await self.step(MEMBER, 'maybe weekly instead')
        self.assertFalse(ok)  # plain chat for the member; the grill only keeps the remark
        notes = self.record().get('notes', [])
        self.assertEqual(notes[0]['author_id'], MEMBER)
        self.assertEqual(self.record()['state'], 'waiting_for_yes')
        self.assertEqual(self.record()['answers'], [])
        self.fake.generate_replies = [NOTHING]
        await self.step(OWNER, 'send it as it is')
        self.assertIn('Member remark (not decided by the owner): maybe weekly instead', self.fake.sent[-1])

    async def test_nothing_reaches_requests_before_yes(self):
        await self.start()
        self.fake.generate_replies = [NOTHING]
        await self.step(OWNER, 'yes to all')
        self.assertEqual(self.fake.requests, [])
        ok, _ = await self.step(OWNER, 'yes')  # bare yes, not a reply to the summary
        self.assertFalse(ok)
        self.assertEqual(self.fake.requests, [])

    async def test_summary_send_failure_then_yes_hands_nothing_over(self):
        await self.start()
        self.fake.generate_replies = [NOTHING]
        self.fake.fail_next_send = True
        ok, _ = await self.step(OWNER, 'yes to all')
        self.assertTrue(ok)
        self.assertIsNone(self.record().get('summary_message_id'))
        self.assertEqual(self.record()['state'], 'waiting_for_yes')
        await self.step(OWNER, 'yes')  # answers round 1; it is not a yes to a summary
        self.assertEqual(self.fake.requests, [])

    async def test_second_grill_archives_the_finished_one(self):
        await self.start()
        await self.step(OWNER, 'stop')
        await self.start()
        names = sorted(os.listdir(os.path.join(self.state, 'grills')))
        self.assertEqual(len(names), 2, names)
        self.assertIn(f'{CHANNEL}.json', names)
        self.assertTrue(any(n.startswith(f'{CHANNEL}.') and n != f'{CHANNEL}.json' for n in names), names)

    # Mutant: no archive in start_grill -> the finished grill is overwritten and lost.
    async def test_second_grill_keeps_the_finished_one_in_an_archive_file(self):
        await self.start()
        await self.step(OWNER, 'stop')
        await self.start()
        names = [n for n in os.listdir(os.path.join(self.state, 'grills')) if n != f'{CHANNEL}.json']
        self.assertEqual(len(names), 1, names)
        with open(os.path.join(self.state, 'grills', names[0]), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['state'], 'stopped')
        self.assertEqual(self.record()['state'], 'waiting_for_yes')

    # Mutant: drop the owner check on the start path -> a member starts a grill.
    async def test_member_start_phrase_without_a_grill_is_not_grilled(self):
        ok, _ = await self.step(MEMBER, 'grill this')
        self.assertFalse(ok)
        self.assertIsNone(self.record())
        self.assertEqual(self.fake.sent, [])

    # Mutant: return False instead of telling the owner -> the owner is never told the record is damaged.
    async def test_damaged_record_is_reported_to_the_owner_and_left_unchanged(self):
        await self.start()
        path = os.path.join(self.state, 'grills', f'{CHANNEL}.json')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('{not json')
        with open(path, 'rb') as f:
            before = f.read()
        ok, _ = await self.step(OWNER, 'yes')
        self.assertTrue(ok)
        self.assertEqual(self.fake.sent[-1], flow.DAMAGED_TEXT)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), before)

    # Mutant: skip or change the recommended answers on yes -> the recorded answers do not match.
    async def test_yes_records_each_recommended_answer_as_the_owners(self):
        await self.start()
        self.fake.generate_replies = ['1. Anything else?\nRecommended: no']
        ok, _ = await self.step(OWNER, 'yes')
        self.assertTrue(ok)
        rec = self.record()
        first, second = rec['rounds'][0]
        self.assertEqual({a['question_id']: a['text'] for a in rec['answers']},
                         {first['id']: 'the club', second['id']: 'next month'})
        self.assertEqual(len(rec['rounds']), 2)

    # Mutant: map the number to the wrong question, or to every question -> only question 2 is answered.
    async def test_numbered_reply_answers_only_the_named_question(self):
        await self.start()
        self.fake.generate_replies = [NOTHING]
        ok, _ = await self.step(OWNER, '2: no, because it is small')
        self.assertTrue(ok)
        first, second = self.record()['rounds'][0]
        self.assertEqual([(a['question_id'], a['text']) for a in self.record()['answers']],
                         [(second['id'], 'no, because it is small')])

    # Mutant: hand over on a yes that replies to another message -> the wrong message files the request.
    async def test_a_yes_replying_to_another_message_does_not_hand_over(self):
        await self.start()
        self.fake.generate_replies = [NOTHING]
        await self.step(OWNER, 'yes to all')
        summary_id = self.record()['summary_message_id']
        ok, _ = await self.step(OWNER, 'yes', reply_to=str(int(summary_id) + 1))
        self.assertFalse(ok)
        self.assertEqual(self.fake.requests, [])
        self.assertEqual(self.record()['state'], 'waiting_for_yes')

    # Mutant: mark the grill handed over before filing -> a failed filing would lose the grill.
    async def test_failed_filing_keeps_the_grill_open_and_says_so(self):
        await self.start()
        self.fake.generate_replies = [NOTHING]
        await self.step(OWNER, 'yes to all')
        reply_to = self.record()['summary_message_id']

        def broken_file_request(message, words, history='', **kw):
            raise RuntimeError('request list unavailable')
        msg = _Msg(OWNER, 'yes', reply_to=reply_to)
        ok = await flow.handle(msg, OWNER, self.fake.send, self.fake.generate, broken_file_request, self.state)
        self.assertTrue(ok)
        self.assertEqual(self.fake.sent[-1], flow.HANDOVER_FAILED_TEXT)
        self.assertEqual(self.record()['state'], 'waiting_for_yes')

    # Mutant: send the owner nothing when the round cannot be generated -> the owner gets no reply.
    async def test_round_that_cannot_be_generated_says_so(self):
        await self.start()
        self.fake.generate_replies = []
        ok, _ = await self.step(OWNER, 'yes')
        self.assertTrue(ok)
        self.assertEqual(self.fake.sent[-1], flow.ROUND_FAILED_TEXT)
        self.assertEqual(self.record()['state'], 'waiting_for_yes')


class GrillStoreBranches(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name

    def questions(self, *ids):
        return [{'id': i, 'text': 'Q ' + i, 'recommended_answer': 'R ' + i} for i in ids]

    # Mutant: drop the open-grill check in start_grill -> a second start overwrites the first.
    def test_second_start_is_refused_while_a_grill_is_open(self):
        store.start_grill(self.state, '5', 'first idea', '7')
        with self.assertRaises(store.GrillStoreError):
            store.start_grill(self.state, '5', 'second idea', '7')
        self.assertEqual(store.read_open_grill(self.state, '5')['idea'], 'first idea')

    # Mutant: accept any key -> a path outside the grills folder could be written.
    def test_key_must_be_digits_and_nothing_is_written(self):
        with self.assertRaises(store.GrillStoreError):
            store.start_grill(self.state, '../escape', 'idea', '7')
        self.assertFalse(os.path.exists(os.path.join(self.state, 'grills')))

    # Mutant: skip the id check in add_round -> two rounds reuse one question id.
    def test_question_id_cannot_repeat_across_rounds(self):
        store.start_grill(self.state, '5', 'idea', '7')
        store.add_round(self.state, '5', self.questions('q1'))
        with self.assertRaises(store.GrillStoreError):
            store.add_round(self.state, '5', self.questions('q1'))
        self.assertEqual(len(store.read_open_grill(self.state, '5')['rounds']), 1)

    # Mutant: skip the question check in record_answer -> an answer to nothing is kept.
    def test_answer_must_name_a_question_in_the_grill(self):
        store.start_grill(self.state, '5', 'idea', '7')
        store.add_round(self.state, '5', self.questions('q1'))
        with self.assertRaises(store.GrillStoreError):
            store.record_answer(self.state, '5', 'nope', 'yes', 900)
        self.assertEqual(store.read_open_grill(self.state, '5')['answers'], [])

    # Mutant: let set_state stop a grill -> a stop would skip the reason.
    def test_set_state_cannot_stop_a_grill(self):
        store.start_grill(self.state, '5', 'idea', '7')
        store.add_round(self.state, '5', self.questions('q1'))
        with self.assertRaises(store.GrillStoreError):
            store.set_state(self.state, '5', 'stopped')
        self.assertEqual(store.read_open_grill(self.state, '5')['state'], 'waiting_for_yes')

    # Mutant: allow a summary with no round -> a summary could be posted with nothing decided.
    def test_summary_needs_at_least_one_round(self):
        store.start_grill(self.state, '5', 'idea', '7')
        with self.assertRaises(store.GrillStoreError):
            store.set_summary(self.state, '5', 900)

    # Mutant: keep a stopped grill as open -> the flow would resume it.
    def test_stopped_grill_keeps_its_reason_and_is_not_open(self):
        store.start_grill(self.state, '5', 'idea', '7')
        store.stop_grill(self.state, '5', 'the owner said stop')
        self.assertIsNone(store.read_open_grill(self.state, '5'))
        self.assertTrue(os.path.exists(os.path.join(self.state, 'grills', '5.json')))
        with self.assertRaises(store.GrillStoreError):
            store.stop_grill(self.state, '5', 'again')


for _name in [n for n in dir(GrillFlow) if n.startswith('test_')]:
    _fn = getattr(GrillFlow, _name)
    if asyncio.iscoroutinefunction(_fn):
        setattr(GrillFlow, _name, (lambda f: lambda self: asyncio.run(f(self)))(_fn))


if __name__ == '__main__':
    unittest.main()
