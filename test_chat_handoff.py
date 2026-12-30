import os
import shutil
import stat
import tempfile
import unittest

import chat_handoff as ch


class ChatHandoffTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.saved = {k: os.environ.get(k) for k in (ch.SWITCH, ch.DIR_VAR)}
        os.environ[ch.DIR_VAR] = self.folder
        os.environ[ch.SWITCH] = '1'
        ch._loaded.clear()
        self.sent = []

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.folder, ignore_errors=True)

    def send(self, record):
        self.sent.append(record['id'])

    def state(self, handoff_id):
        return ch._latest(ch._rows(self.folder))[handoff_id]['state']

    def test_waiting_count_is_zero_with_no_file(self):
        self.assertEqual(ch.waiting_count(), 0)

    def test_waiting_count_counts_queued_pieces_only(self):
        ch.enqueue('A', 'B', 'queued one', 'h1')
        ch.enqueue('A', 'C', 'sent one', 'h2')
        self.assertEqual(len(ch.drain('C', self.send)), 1)
        self.assertEqual(ch.waiting_count(), 1)

    def test_waiting_count_is_zero_after_cancel_all(self):
        ch.enqueue('A', 'B', 'one', 'h1')
        ch.enqueue('A', 'B', 'two', 'h2')
        self.assertEqual(ch.waiting_count(), 2)
        ch.cancel_all()
        self.assertEqual(ch.waiting_count(), 0)

    def test_piece_is_sent_once_and_only_to_its_chat(self):
        ch.enqueue('A', 'B', 'hello', 'h1')
        self.assertEqual(ch.drain('A', self.send), [])
        self.assertEqual(self.sent, [])
        self.assertEqual(len(ch.drain('B', self.send)), 1)
        self.assertEqual(ch.drain('B', self.send), [])
        self.assertEqual(self.sent, ['h1'])
        self.assertEqual(self.state('h1'), ch.SENT)
        mode = stat.S_IMODE(os.stat(os.path.join(self.folder, ch.FILE_NAME)).st_mode)
        self.assertEqual(mode, 0o600)

    def test_a_piece_with_unusual_line_separators_is_kept_whole(self):
        text = 'one\u2028two\u0085three\r\nfour\nfive'
        ch.enqueue('A', 'B', text, 'h1')
        got = []
        ch.drain('B', lambda record: got.append(record['text']))
        self.assertEqual(got, [text])

    def test_a_line_cut_off_by_a_crash_does_not_take_the_next_piece_with_it(self):
        ch.enqueue('A', 'B', 'first', 'h1')
        with open(os.path.join(self.folder, ch.FILE_NAME), 'ab') as f:
            f.write('{"id": "h2", "text": "\u00e9'.encode('utf-8')[:-1])  # cut inside a character
        ch.enqueue('A', 'B', 'third', 'h3')
        ch.drain('B', self.send)
        self.assertEqual(self.sent, ['h1', 'h3'])

    def test_same_id_is_sent_once(self):
        ch.enqueue('A', 'B', 'hello', 'h1')
        second = ch.enqueue('A', 'B', 'other text', 'h1')
        self.assertEqual(second['text'], 'hello')
        ch.drain('B', self.send)
        ch.drain('B', self.send)
        self.assertEqual(self.sent, ['h1'])

    def test_reload_does_not_resend(self):
        ch.enqueue('A', 'B', 'one', 'h1')
        ch.drain('B', self.send)
        ch.enqueue('A', 'B', 'two', 'h2')
        ch._append(self.folder, {'id': 'h2', 'from_chat': 'A', 'to_chat': 'B', 'text': 'two', 'state': ch.SENDING})
        ch._loaded.clear()  # simulate a restart
        ch.drain('B', self.send)
        self.assertEqual(self.sent, ['h1'])
        self.assertEqual(self.state('h2'), ch.FAILED)

    def test_switch_off_records_and_sends_nothing(self):
        del os.environ[ch.SWITCH]
        self.assertIsNone(ch.enqueue('A', 'B', 'hello', 'h1'))
        self.assertFalse(os.path.exists(os.path.join(self.folder, ch.FILE_NAME)))
        self.assertEqual(ch.drain('B', self.send), [])
        self.assertEqual(self.sent, [])

    def test_switch_values(self):
        self.assertTrue(ch.handoff_enabled({ch.SWITCH: ' YES '}))
        self.assertTrue(ch.handoff_enabled({ch.SWITCH: 'on'}))
        self.assertFalse(ch.handoff_enabled({ch.SWITCH: 'maybe'}))
        self.assertFalse(ch.handoff_enabled({}))

    def test_cancel_all_stops_queued_pieces(self):
        ch.enqueue('A', 'B', 'one', 'h1')
        ch.enqueue('A', 'B', 'two', 'h2')
        self.assertEqual(ch.cancel_all(), 2)
        self.assertEqual(ch.drain('B', self.send), [])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.state('h1'), ch.CANCELLED)

    def test_failed_send_does_not_stop_the_next_piece(self):
        ch.enqueue('A', 'B', 'one', 'h1')
        ch.enqueue('A', 'B', 'two', 'h2')

        def flaky(record):
            if record['id'] == 'h1':
                raise RuntimeError('down')
            self.sent.append(record['id'])

        handled = ch.drain('B', flaky)
        self.assertEqual(len(handled), 2)
        self.assertEqual(self.state('h1'), ch.FAILED)
        self.assertEqual(self.state('h2'), ch.SENT)
        self.assertEqual(self.sent, ['h2'])


if __name__ == '__main__':
    unittest.main()
