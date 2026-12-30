'''A restart that waits for a quiet moment: nothing starts by itself meanwhile, and what waited starts when it is given up.'''
from unittest import mock

import chat_handoff
import chat_quiet
import chat_rounds
import chat_sessions
import handoff_turns
from tests.test_chat_rounds import ChatRoundsTest as Base


class QuietTest(Base):
    def setUp(self):
        super().setUp()
        self.asked = []
        for patch in (mock.patch.object(chat_quiet, '_ask_dashboard', lambda: self.asked.append(chat_quiet.working()) or time_out()),
                      mock.patch.object(chat_sessions, 'turn_listeners', chat_sessions.turn_listeners + [chat_quiet.check]),
                      mock.patch.object(handoff_turns, 'drained', handoff_turns.drained + [chat_quiet.check])):
            patch.start()
            self.addCleanup(patch.stop)
        self.stay = True
        self.addCleanup(chat_quiet._state.update, held=False, asking=False, storage=None, error='')

    def piece(self, key):
        chat_handoff.enqueue(self.manager, self.one, 'x', key)
        handoff_turns._drain_chat(self.storage, self.one)

    def state(self, key):
        return [r['state'] for r in self.rows() if r['id'] == key][0]

    def test_nothing_running_asks_for_the_restart_at_once_and_a_failed_one_lifts_the_hold(self):
        chat_quiet.hold(self.storage)
        self.wait(lambda: self.asked and not chat_quiet.held())
        self.assertIn('TimeoutError', chat_quiet.status()['error'])

    def test_a_queued_piece_and_a_round_do_not_start_while_it_waits_and_start_after(self):
        with mock.patch.object(chat_quiet, 'working', lambda: ['someone']):
            chat_quiet.hold(self.storage)
            self.on()
            self.piece('p1')
            self.assertEqual((self.state('p1'), chat_rounds.check(self.storage, self.manager, True), self.asked), ('queued', 0, []))
        chat_quiet.release()
        self.wait(lambda: self.state('p1') == 'sent')

    def test_the_restart_is_asked_when_the_running_piece_ends_and_once(self):
        self.script = {self.one: [self.held(0)]}
        chat_handoff.enqueue(self.manager, self.one, 'x', 'p1')
        import question_link
        question_link.start_thread(handoff_turns._drain_chat, self.storage, self.one)
        self.wait(lambda: chat_sessions.is_busy(self.one))
        with mock.patch.object(chat_quiet, 'release', lambda: None):
            self.assertEqual(chat_quiet.hold(self.storage)['working'], [self.one])
            self.assertEqual(self.asked, [])
            self.gates[0].set()
            self.wait(lambda: self.asked)
            chat_quiet.check()
        self.assertEqual(self.asked, [[]])


def time_out():
    raise TimeoutError('no answer')


del Base
