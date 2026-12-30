'''Tests for chat_news with the real rounds, chat store, queue and file watch. Only the call to the model is faked.'''
import json
import os
import re
import threading
import time
import unittest
from unittest import mock

import chat_handoff
import chat_news
import chat_rounds
from tests import test_chat_rounds


class ChatNewsTest(unittest.TestCase):
    wait, chat, rows, open_pieces, say, on, held, label = (getattr(test_chat_rounds.ChatRoundsTest, name) for name in (
        'wait', 'chat', 'rows', 'open_pieces', 'say', 'on', 'held', 'label'))
    settle = test_chat_rounds.ChatRoundsTest.settle

    def setUp(self):
        self.asked = []
        test_chat_rounds.ChatRoundsTest.setUp(self)
        os.makedirs(self.root / 'core' / 'instances')
        for slug in ('boat', 'car'):
            os.makedirs(self.root / 'features' / slug)
            self.items(slug, ' ', ' ')
        self.critical('boat')
        self.on()
        self.say()  # an own turn that ended well; the first look notes the state as told
        self.settle()
        for gate in self.gates:  # settle opened them; a test that holds a piece needs them shut
            gate.clear()
        self.assertEqual(self.asked, [])

    def model(self, session, message, *args, **kwargs):
        if chat_rounds.TEXT[:40] in message:
            self.asked.append((session['id'], '; '.join(re.findall(r'- (?:done|now|no longer|built)[^\\"\n]*', message.partition('New since your last round:')[2]))))
        return test_chat_rounds.ChatRoundsTest.model(self, session, message, *args, **kwargs)

    def critical(self, *ids):
        self.put(self.root / 'core' / 'instances' / 'critical-state.json', json.dumps({'items': [{'type': 'feature', 'id': i} for i in ids]}))

    def items(self, slug, *marks):
        self.put(self.root / 'features' / slug / 'checklist.md',
                 '# Checklist\n\n' + ''.join(f'- [{m}] FF-{n} Item <!-- premium: true deps: -->\n  - [{m}] FF-9{n} a line inside the item\n' for n, m in enumerate(marks, 1)))

    def put(self, path, text):
        part = path.with_suffix('.part')
        part.write_text(text)
        os.replace(part, path)

    def check(self):
        chat_rounds.check(self.storage)
        self.settle()

    def test_a_done_item_starts_one_round_that_names_it(self):
        self.check()
        self.assertEqual(self.asked, [])  # nothing is new
        self.items('boat', 'x', ' ')
        self.check()
        self.assertEqual(self.asked, [(self.manager, '- done: FF-1 of boat')])
        self.check()
        self.assertEqual(len(self.asked), 1)  # told once
        self.assertIn('resting', self.label()['label'])

    def note(self, name, text):
        self.put(__import__('pathlib').Path(chat_news.notes_folder()) / name, text)

    def test_a_note_starts_one_round_with_its_first_line(self):
        self.note('built-1.md', 'built:  boat step 2 waits\tfor a reader\nsecond line is for the reader\n')
        self.note('empty.md', '')
        self.note('.hidden.md', 'built: hidden')
        self.note('half.part', 'built: half written')
        self.check()
        self.assertEqual(self.asked, [(self.manager, '- built: boat step 2 waits for a reader')])
        self.check()
        self.assertEqual(len(self.asked), 1)
        self.note('built-2.md', 'built: ' + 'x' * 900)
        self.check()
        self.assertEqual(self.asked[1:], [(self.manager, ('- built: ' + 'x' * 900)[:302])])

    def test_notes_that_cannot_be_read_do_not_hide_other_news(self):
        self.items('boat', 'x', ' ')
        with mock.patch.object(chat_news, 'notes_folder', side_effect=OSError('disk')):
            self.check()
        self.assertEqual([text for _, text in self.asked], ['- done: FF-1 of boat'])

    def test_a_critical_item_is_told_without_its_old_ticks_and_also_when_it_leaves_and_comes_back(self):
        self.items('car', 'x', ' ')
        self.check()
        self.assertEqual(self.asked, [])  # not a critical feature
        self.critical('boat', 'car')
        self.check()
        self.critical('car')
        self.check()
        self.critical('boat', 'car')
        self.check()
        self.assertEqual([text for _, text in self.asked], [
            '- now on the critical list: car', '- no longer on the critical list: boat', '- now on the critical list: boat'])

    def test_no_round_while_a_piece_is_open_and_the_news_come_with_the_next_round(self):
        self.script = {self.manager: [f'handoff {self.one}: a'], self.one: [self.held(0)]}
        self.say()
        self.items('boat', 'x', ' ')
        chat_rounds.check(self.storage)
        self.assertEqual(self.asked, [])
        self.settle()
        self.assertEqual(self.asked, [(self.manager, '- done: FF-1 of boat')])

    def test_news_do_not_start_a_round_after_a_failed_reply_or_with_the_switch_off(self):
        chat_rounds.set_on(self.manager, False)
        self.items('boat', 'x', ' ')
        self.check()
        chat_rounds.set_on(self.manager, True)
        self.script = {self.manager: [RuntimeError('no answer')]}
        self.say()
        self.check()
        self.assertEqual(self.asked, [])
        chat_rounds.check(self.storage, self.manager, forced=True)
        self.settle()
        self.assertEqual(self.asked, [(self.manager, '- done: FF-1 of boat')])  # nothing was lost

    def test_a_round_that_was_taken_back_does_not_use_up_its_news(self):
        self.items('boat', 'x', ' ')
        with mock.patch.object(chat_rounds.question_link, 'start_thread'):
            chat_rounds.check(self.storage)
        rec = next(r for r in self.rows() if r['from_chat'] == chat_rounds.SENDER)
        with mock.patch.object(chat_rounds, 'why_not', return_value='it is replying'), self.assertRaises(RuntimeError):
            chat_rounds.ready(self.storage, rec)
        with chat_handoff._locked() as folder:
            self.assertEqual(chat_news.fresh(folder, self.manager), ['boat FF-1'])

    def test_what_happens_after_the_message_was_worded_is_told_in_the_next_round(self):
        self.items('boat', 'x', ' ')
        self.script = {self.manager: [lambda: (self.items('boat', 'x', 'x'), 'done')[1]]}
        self.check()
        self.assertEqual([text for _, text in self.asked], ['- done: FF-1 of boat', '- done: FF-2 of boat'])

    def test_an_owner_who_writes_just_before_the_round_costs_no_news(self):
        self.items('boat', 'x', ' ')
        real, calls = chat_rounds.chat_sessions.stream_message, []

        def busy_once(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise chat_rounds.chat_sessions.ChatBusyError('the owner writes')
            return real(*args, **kwargs)
        with mock.patch.object(chat_rounds.chat_sessions, 'stream_message', busy_once):
            self.check()
        self.assertEqual(self.asked, [(self.manager, '- done: FF-1 of boat')])

    def test_a_round_that_failed_or_was_cut_off_uses_up_no_news(self):
        self.items('boat', 'x', ' ')
        self.script = {self.manager: [RuntimeError('no answer')]}
        self.check()
        self.check()
        self.assertEqual(len(self.asked), 1)  # it is not tried again by itself
        chat_rounds.check(self.storage, self.manager, forced=True)
        self.settle()
        self.assertEqual(self.asked, [(self.manager, '- done: FF-1 of boat')] * 2)
        self.check()
        self.assertEqual(len(self.asked), 2)

    def test_only_what_the_message_says_is_noted_as_told(self):
        self.items('boat', 'x', ' ')
        with mock.patch.object(chat_rounds.question_link, 'start_thread'):
            chat_rounds.check(self.storage)
        self.items('boat', 'x', 'x')
        chat_rounds._returned(next(r for r in self.rows() if r['from_chat'] == chat_rounds.SENDER)['id'], '', True)
        with chat_handoff._locked() as folder:
            self.assertEqual(chat_news.fresh(folder, self.manager), ['boat FF-2'])

    def test_a_list_that_cannot_be_read_is_no_news_and_forgets_nothing(self):
        self.put(self.root / 'core' / 'instances' / 'critical-state.json', '{"items": [')
        self.check()
        self.critical('boat')
        self.check()
        self.assertEqual(self.asked, [])

    def test_the_watch_starts_the_round_also_for_a_feature_that_became_critical_later(self):
        opened = []
        with mock.patch.object(chat_news.question_link, 'start_thread', side_effect=lambda *a: opened.append(a)):
            self.assertTrue(chat_news.start(lambda: chat_rounds.check(self.storage)))
        follow, args = opened[0][0], opened[0][1:]
        stop = []

        def tell():
            if stop:
                raise OSError('end of the test')
            args[2]()
        thread = threading.Thread(target=follow, args=(args[0], args[1], tell), daemon=True)
        thread.start()
        try:
            for step, want in ((lambda: self.critical('boat', 'car'), 1), (lambda: self.note('b.md', 'built: b'), 2), (lambda: self.items('car', 'x', ' '), 3), (lambda: self.items('boat', ' ', 'x'), 4)):
                time.sleep(0.2)
                step()
                self.wait(lambda: len(self.asked) == want)
                self.wait(lambda: not chat_rounds.chat_sessions.is_busy(self.manager) and self.open_pieces() == 0)
        finally:
            stop.append(1)
            time.sleep(0.2)
            self.critical('boat')
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual([text for _, text in self.asked], ['- now on the critical list: car', '- built: b', '- done: FF-1 of car', '- done: FF-2 of boat'])

    def test_no_folder_to_watch_starts_the_service_all_the_same(self):
        with mock.patch.object(chat_news.config, 'CORE_REPO_ROOT', self.root / 'nowhere'), self.assertLogs(chat_news.log, 'ERROR'):
            self.assertFalse(chat_news.start(lambda: None))


if __name__ == '__main__':
    unittest.main()
