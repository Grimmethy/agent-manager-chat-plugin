'''The Reviewer chat feed: temporary queue and chat storage folders, made-up records, no service and no model.'''
import ast
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import chat_news
import chat_sessions
import config
import reviewer_feed


class FeedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.core, self.storage, self.notes = root / 'core', root / 'storage', root / 'news'
        self.pipe = root / 'pipe'
        self.review = self.pipe / 'queue' / 'review'
        for folder in (self.core, self.storage, self.notes, self.review):
            folder.mkdir(parents=True)
        (self.core / 'projects.json').write_text(json.dumps([{'label': 'proj', 'repoRoot': str(root / 'repo'), 'pipelineDir': str(self.pipe)}]))
        for patch in (mock.patch.object(config, 'CORE_REPO_ROOT', self.core),
                      mock.patch.object(chat_news, 'notes_folder', lambda: str(self.notes)),
                      mock.patch.object(chat_sessions, 'turn_listeners', [])):
            patch.start()
            self.addCleanup(patch.stop)
        self.feed = self.new_feed()

    def new_feed(self):
        return reviewer_feed.Feed(self.storage, [str(self.core)])

    def put(self, task_id, title='A title', raw=None):
        path = self.review / f'{task_id}.json'
        part = self.pipe / 'part'
        part.write_text(raw if raw is not None else json.dumps({'id': task_id, 'title': title, 'secretBody': 'never copied'}))
        os.replace(part, path)
        return path

    def chats(self):
        return [s for s in chat_sessions._read_sessions(self.storage).values() if s.get('title') == 'Reviewer']

    def rows(self):
        chats = self.chats()
        return [r['text'] for r in chats[0]['transcript']] if chats else []

    def arrive(self, path, feed=None):
        feed = feed or self.feed
        feed.arrived('proj', path)
        feed.flush()

    def test_one_record_one_row_one_chat_and_the_same_arrival_gives_no_second(self):
        path = self.put('t-1', 'Fix the thing')
        self.arrive(path)
        self.arrive(path)
        self.put('t-1', 'Fix the thing, rewritten while in review')
        self.arrive(path)
        self.assertEqual(self.rows(), [f'[proj] Fix the thing (t-1)\n{path}'])
        self.assertEqual(len(self.chats()), 1)
        self.assertNotIn('never copied', json.dumps(self.chats()))
        row = self.chats()[0]['transcript'][0]
        self.assertEqual((row['role'], row['marker']), ('assistant', True))
        self.assertEqual(chat_sessions.list_sessions(self.storage)[0]['title'], 'Reviewer')

    def test_after_a_restart_it_is_not_told_again_and_after_rework_it_is(self):
        path = self.put('t-1')
        self.arrive(path)
        again = self.new_feed()
        _, watched = self.watch(again)
        again.look(watched, at_start=True)
        again.flush()
        self.assertEqual(len(self.rows()), 1)
        path.unlink()
        again.left(path)
        time.sleep(0.01)
        self.arrive(self.put('t-1'), again)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(len(self.chats()), 1)

    def watch(self, feed):
        watch, watched = feed.open_watch()
        self.addCleanup(os.close, watch)
        return watch, watched

    def test_the_real_watch_tells_an_arrival_and_a_return_after_rework(self):
        watch, watched = self.watch(self.feed)
        path = self.put('t-2')
        self.assertFalse(self.feed.handle(watched, os.read(watch, 65536)))
        self.feed.flush()
        self.assertEqual(len(self.rows()), 1)
        os.replace(path, self.pipe / 'elsewhere.json')
        os.replace(self.pipe / 'elsewhere.json', path)
        self.feed.handle(watched, os.read(watch, 65536))
        self.feed.flush()
        self.assertEqual(len(self.rows()), 2)

    def test_a_review_folder_made_later_is_picked_up(self):
        self.review.rmdir()
        watch, watched = self.watch(self.feed)
        self.review.mkdir()
        self.assertTrue(self.feed.handle(watched, os.read(watch, 65536)))

    def test_an_unreadable_record_gives_a_not_loaded_row_and_one_news_note(self):
        path = self.put('t-3', raw='{not json')
        self.arrive(path)
        self.arrive(path)
        self.assertEqual(len(self.rows()), 1)
        self.assertRegex(self.rows()[0], r'^\[proj\] t-3 not loaded: it cannot be read \(JSONDecodeError\) since \d{4}-\d\d-\d\dT')
        self.assertEqual(len(list(self.notes.iterdir())), 1)
        self.assertRegex(next(self.notes.iterdir()).name, chat_news._NOTE_FILE)
        time.sleep(0.01)
        self.arrive(self.put('t-3', 'Now whole'))
        self.assertIn('Now whole (t-3)', self.rows()[1])

    def test_a_record_gone_before_it_is_read_is_said_so(self):
        self.arrive(self.review / 't-4.json')
        self.assertIn('t-4 not loaded: gone before it was read since ', self.rows()[0])

    def test_a_busy_chat_gets_the_row_once_after_it_is_let_go(self):
        self.arrive(self.put('t-1'))
        chat = self.chats()[0]['id']
        chat_sessions.turn_listeners.append(self.feed.turn_ended)
        with chat_sessions.hold_session(self.storage, chat):
            self.arrive(self.put('t-2'))
            self.assertEqual(len(self.rows()), 1)
        self.assertEqual(len(self.rows()), 2)
        self.feed.flush()
        self.assertEqual(len(self.rows()), 2)

    def test_the_owners_empty_chat_is_left_as_it_was_and_stays_the_sidebar_chat(self):
        mine = chat_sessions.start_new_conversation(self.storage, [str(self.core)])
        before = chat_sessions._session_path(self.storage, mine['id']).read_bytes()
        time.sleep(1.1)
        self.arrive(self.put('t-1'))
        self.assertEqual(chat_sessions._session_path(self.storage, mine['id']).read_bytes(), before)
        self.assertNotEqual(self.chats()[0]['id'], mine['id'])
        self.assertEqual(chat_sessions.get_active_session(self.storage, [str(self.core)])['id'], mine['id'])
        self.assertEqual(chat_sessions.start_new_conversation(self.storage, [str(self.core)])['id'], mine['id'])

    def test_an_ended_reviewer_chat_is_followed_by_a_new_one(self):
        self.arrive(self.put('t-1'))
        first = self.chats()[0]['id']
        chat_sessions.end_session(self.storage, first)
        self.arrive(self.put('t-2'))
        self.assertEqual([s['id'] != first for s in self.chats() if s['status'] == 'active'], [True])

    def test_a_folder_that_cannot_be_watched_is_said_once(self):
        with mock.patch.object(reviewer_feed.ctypes, 'CDLL') as libc:
            libc.return_value.inotify_init.return_value = os.open(os.devnull, os.O_RDONLY)
            libc.return_value.inotify_add_watch.return_value = -1
            for _ in range(2):
                os.close(self.feed.open_watch()[0])
                libc.return_value.inotify_init.return_value = os.open(os.devnull, os.O_RDONLY)
            os.close(libc.return_value.inotify_init.return_value)
        self.feed.flush()
        self.assertEqual(sum('[proj] not loaded: the folder cannot be watched' in r for r in self.rows()), 1)

    def test_start_looks_once_and_the_service_starts_it_beside_the_news_watch(self):
        self.put('t-1')
        with mock.patch.object(reviewer_feed.question_link, 'start_thread') as thread:
            feed = reviewer_feed.start(self.storage, [str(self.core)])
        self.addCleanup(os.close, thread.call_args.args[1])
        self.assertIsNotNone(feed)
        self.assertEqual(len(self.rows()), 0)  # written by the thread's first flush
        feed.flush()
        self.assertEqual(len(self.rows()), 1)
        tree = ast.parse((Path(__file__).parent / 'app.py').read_text(encoding='utf-8'))
        main = next(n for n in tree.body if isinstance(n, ast.If) and '__main__' in ast.dump(n.test))
        calls = [ast.unparse(n.func) for n in ast.walk(main) if isinstance(n, ast.Call)]
        self.assertIn('reviewer_feed.start', calls)


if __name__ == '__main__':
    unittest.main()
