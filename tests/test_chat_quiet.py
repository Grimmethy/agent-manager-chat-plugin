'''A restart that waits for a quiet moment: nothing starts by itself meanwhile, a typed message is kept, the dashboard gets a yes
only while nothing runs and the wait still stands, and what waited starts when it is given up.'''
from unittest import mock

import app
import chat_handoff
import chat_quiet
import chat_rounds
import chat_sessions
import chat_waiting
import handoff_turns
import question_link
from tests.test_chat_rounds import ChatRoundsTest as Base

URL = '/api/chat/restart-when-quiet'


def time_out(*_):
    raise TimeoutError('no answer')


class QuietTest(Base):
    def setUp(self):
        super().setUp()
        self.asked, self.answer = [], time_out
        for patch in (mock.patch.object(app, 'CHAT_STORAGE_DIR', self.storage),
                      mock.patch.object(chat_quiet, '_ask_dashboard',
                                        lambda token: self.asked.append((token, chat_quiet.working())) or self.answer(token)),
                      mock.patch.object(chat_quiet, 'HOLD_AFTER_SECONDS', 0),
                      mock.patch.object(chat_sessions, 'turn_listeners', chat_sessions.turn_listeners + [chat_quiet.check]),
                      mock.patch.object(handoff_turns, 'drained', handoff_turns.drained + [chat_quiet.check])):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(chat_quiet._state.update, held=False, asking=False, storage=None, error='', token=None, committed=False)
        self.client = app.app.test_client()

    def piece(self, key):
        chat_handoff.enqueue(self.manager, self.one, 'x', key)
        handoff_turns._drain_chat(self.storage, self.one)

    def state(self, key):
        return [r['state'] for r in self.rows() if r['id'] == key][0]

    def kept(self, chat=None):
        return [r['state'] for r in chat_waiting._read(self.storage, chat or self.one)]

    def waiting_on_something(self):
        patch = mock.patch.object(chat_quiet, 'working', lambda: ['someone'])
        patch.start()
        chat_quiet.hold(self.storage)
        patch.stop()
        return chat_quiet._state['token']

    def test_nothing_running_asks_for_the_restart_at_once_and_a_failed_one_lifts_the_hold(self):
        chat_quiet.hold(self.storage)
        self.wait(lambda: self.asked and not chat_quiet.held())
        self.assertTrue(self.asked[0][0])
        self.assertIn('TimeoutError', chat_quiet.status()['error'])

    def test_a_queued_piece_and_a_round_do_not_start_while_it_waits_and_start_after(self):
        self.waiting_on_something()
        self.on()
        self.piece('p1')
        self.assertEqual((self.state('p1'), chat_rounds.check(self.storage, self.manager, True), self.asked), ('queued', 0, []))
        self.assertEqual(self.client.delete(URL).status_code, 200)
        self.wait(lambda: self.state('p1') == 'sent')

    def test_a_new_wait_holds_nothing_and_an_old_one_holds(self):
        with mock.patch.object(chat_quiet, 'HOLD_AFTER_SECONDS', 1800), mock.patch.object(chat_quiet, 'working', lambda: ['someone']):
            chat_quiet.hold(self.storage)
            self.assertFalse(chat_quiet.held())
            chat_quiet._state['since'] -= 1801
            self.assertTrue(chat_quiet.held())

    def test_the_restart_is_asked_when_the_running_piece_ends_and_once(self):
        self.script = {self.one: [self.held(0)]}
        chat_handoff.enqueue(self.manager, self.one, 'x', 'p1')
        question_link.start_thread(handoff_turns._drain_chat, self.storage, self.one)
        self.wait(lambda: chat_sessions.is_busy(self.one))
        with mock.patch.object(chat_quiet, 'release', lambda **_: True):
            self.assertEqual(chat_quiet.hold(self.storage)['working'], [self.one])
            self.assertEqual(self.asked, [])
            self.gates[0].set()
            self.wait(lambda: self.asked)
            chat_quiet.check()
        self.assertEqual([working for _, working in self.asked], [[]])

    def test_a_typed_message_is_kept_while_it_waits_and_sent_after(self):
        self.waiting_on_something()
        running = mock.patch.object(chat_quiet, 'working', lambda: ['someone'])  # or the note's own end asks for the restart
        running.start()
        self.addCleanup(running.stop)
        reply = self.client.post(f'/api/chat/{self.one}/message', json={'message': 'typed words'})
        self.assertEqual(reply.status_code, 200)
        self.assertIn('"final"', reply.get_data(as_text=True))
        self.assertIn('typed words', chat_sessions.get_session(self.storage, self.one)['transcript'][-1]['text'])
        with_wait = self.client.post(f'/api/chat/{self.two}/message', json={'message': 'more', 'wait': True, 'clientId': 'c2'})
        self.assertEqual((with_wait.status_code, self.kept(), self.kept(self.two), self.seen), (202, ['waiting'], ['waiting'], []))
        chat_quiet.release()
        self.wait(lambda: self.kept() == ['sent'] and self.kept(self.two) == ['sent'])

    def test_the_last_look_says_yes_only_when_nothing_runs_and_then_no_turn_starts(self):
        token = self.waiting_on_something()
        self.script = {self.one: [self.held(0)]}
        question_link.start_thread(lambda: list(chat_sessions.stream_message(self.storage, self.one, 'x')))
        self.wait(lambda: chat_sessions.is_busy(self.one))
        busy = self.client.post(URL + '/confirm', json={'token': token})
        self.assertEqual((busy.status_code, busy.get_json()), (409, {'go': False, 'busy': True}))
        with mock.patch.object(chat_quiet, '_restart', lambda token: None):  # the turn's end asks; only the look is tested
            self.gates[0].set()
            self.wait(lambda: not chat_sessions.is_busy(self.one))
            yes = self.client.post(URL + '/confirm', json={'token': token})
        self.assertEqual((yes.status_code, yes.get_json()['go']), (200, True))
        with self.assertRaises(chat_sessions.ChatBusyError):
            list(chat_sessions.stream_message(self.storage, self.two, 'late'))
        self.assertEqual(self.client.delete(URL).status_code, 409)
        self.assertTrue(chat_quiet.held())

    def test_a_given_up_wait_gets_no_yes(self):
        token = self.waiting_on_something()
        self.assertEqual(self.client.delete(URL).status_code, 200)
        refused = self.client.post(URL + '/confirm', json={'token': token})
        self.assertEqual((refused.status_code, refused.get_json()), (409, {'go': False, 'busy': False}))

    def test_busy_at_the_dashboard_keeps_the_wait_and_asks_again(self):
        answers = ['busy', None]
        self.answer = lambda _: answers.pop(0)
        chat_quiet.hold(self.storage)
        self.wait(lambda: len(self.asked) == 2)
        self.assertEqual(self.asked[0][0], self.asked[1][0])

    def test_a_kept_message_that_finds_the_chat_busy_looks_again(self):
        chat_waiting.keep(self.storage, self.one, 'c1', 'x')
        looked = []
        with mock.patch.object(chat_sessions, 'stream_message', side_effect=chat_sessions.ChatBusyError('busy')), \
                mock.patch.object(chat_quiet, 'check', lambda *_: looked.append(self.kept())):
            chat_waiting._send(self.storage, self.one)
        self.assertEqual(looked, [['waiting']])


del Base
