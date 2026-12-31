'''A task that enters review appears as one row in one standing chat titled Reviewer.

The event is the record itself arriving in <pipeline>/queue/review/ of a project in the core's projects.json: inotify watches those folders, and they
are looked at once at start. There is no timer and no poll, no model is called and no turn is started. A row is a marker row (never re-sent to a model)
that points at the record; the record is not copied. What was told, and the rows still waiting because the chat was busy, are kept in a small file in
the chat storage folder.
'''
import ctypes
import json
import logging
import os
import struct
import threading
import time
from pathlib import Path

import chat_news
import chat_sessions
import config
import question_link

STATE = '.reviewer-chat.json'
TITLE = 'Reviewer'
_ARRIVED = 0x8 | 0x80  # closed after a write, moved here
_LEFT = 0x40 | 0x200  # moved away, deleted
_MADE = 0x100 | 0x80  # a folder was made or moved here
_LOST = 0x400 | 0x800 | 0x4000 | 0x8000  # the watched folder went away, or too many changes to list
_QUEUE_MASK = _MADE | 0x400 | 0x800
_REVIEW_MASK = _ARRIVED | _LEFT | 0x400 | 0x800
log = logging.getLogger(__name__)


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _line(value, limit=300):
    return ' '.join(str(value).split())[:limit]


def _news(task_id, text):
    '''One note for the dev manager, in the folder chat_news reads.'''
    safe = ''.join(c if c.isascii() and (c.isalnum() or c in '-_') else '-' for c in task_id)[:120]
    try:
        with open(os.path.join(chat_news.notes_folder(), f'reviewer-{safe or "feed"}-{time.time_ns()}.md'), 'w', encoding='utf-8') as f:
            f.write(text + '\n')
    except OSError as exc:
        log.error('the news note on a review record could not be written: %s', exc)


def projects(root=None):
    '''[(label, pipeline folder)] of every project in the core's projects.json, [] when it cannot be read.'''
    try:
        with open(os.path.join(root or config.CORE_REPO_ROOT, 'projects.json'), encoding='utf-8') as f:
            entries = json.load(f)
        entries = entries.get('projects', []) if isinstance(entries, dict) else entries
        found = {}
        for entry in entries:
            folder = entry.get('pipelineDir') or entry.get('repoRoot') if isinstance(entry, dict) else None
            if folder:
                found.setdefault(os.path.abspath(folder), _line(entry.get('label') or os.path.basename(folder), 80))
        return [(label, folder) for folder, label in found.items()]
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        log.error('projects.json cannot be read, no review folder is watched from it: %s', exc)
        return []


class Feed:
    def __init__(self, storage_dir, roots, instances_dir=None):
        self.storage_dir, self.roots, self.instances_dir = Path(storage_dir), roots, instances_dir
        self._lock = threading.RLock()
        self._unwatched = set()

    # -- the small file: {chat: id, told: {record path: {mtime, ok}}, pending: [row text]}

    def _load(self):
        try:
            with open(self.storage_dir / STATE, encoding='utf-8') as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {}
        state = state if isinstance(state, dict) else {}
        return {'chat': state.get('chat'), 'told': state.get('told') if isinstance(state.get('told'), dict) else {},
                'pending': state.get('pending') if isinstance(state.get('pending'), list) else []}

    def _save(self, state):
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        part = self.storage_dir / (STATE + '.tmp')
        part.write_text(json.dumps(state), encoding='utf-8')
        os.replace(part, self.storage_dir / STATE)

    # -- what happened

    def arrived(self, label, path, at_start=False):
        '''A record is in a review folder. Told once for as long as it stays there; after a restart, again only if it was written since.'''
        path = str(path)
        task_id = _line(os.path.basename(path)[:-len('.json')], 250)
        with self._lock:
            state = self._load()
            told = state['told'].get(path)
            try:
                mtime = os.stat(path).st_mtime_ns
            except OSError:
                mtime = None
            if told and told.get('mtime') == mtime:
                return
            if told and told.get('ok') and not at_start:
                return  # rewritten while it sits in review: the same arrival
            try:
                with open(path, encoding='utf-8') as f:
                    record = json.load(f)
                if not isinstance(record, dict):
                    raise ValueError('not a record')
                title = _line(record.get('title') or task_id)
                row, ok = f'[{label}] {title} ({_line(record.get("id") or task_id, 250)})\n{path}', True
            except (OSError, ValueError, RecursionError) as exc:
                reason = 'gone before it was read' if isinstance(exc, FileNotFoundError) else f'it cannot be read ({type(exc).__name__})'
                since = _now()
                row, ok = f'[{label}] {task_id} not loaded: {reason} since {since}\n{path}', False
                _news(task_id, f'Review record {task_id} of {label} was not loaded into the Reviewer chat: {reason} since {since}.')
            state['told'][path] = {'mtime': mtime, 'ok': ok}
            state['pending'].append(row)
            self._save(state)  # before the write: a turn that ends right now finds the row

    def left(self, path):
        with self._lock:
            state = self._load()
            if state['told'].pop(str(path), None) is not None:
                self._save(state)

    def _cannot_watch(self, label, folder, exc):
        if folder in self._unwatched:
            return
        self._unwatched.add(folder)
        since = _now()
        reason = f'the folder cannot be watched ({exc.strerror})'
        log.error('review records of %s will not appear: %s: %s', label, folder, reason)
        _news(label, f'Review records of {label} are not loaded into the Reviewer chat: {reason} since {since}.')
        with self._lock:
            state = self._load()
            state['pending'].append(f'[{label}] not loaded: {reason} since {since}\n{folder}')
            self._save(state)

    # -- the chat

    def _chat(self):
        '''The id of the standing chat; a new one only when there is none or it has ended.'''
        with self._lock:
            state = self._load()
            session = chat_sessions.get_session(self.storage_dir, state['chat']) if state['chat'] else None
            if session and session.get('status') == 'active':
                return state['chat']
            # Its own new session: start_new_conversation would hand back an empty chat of the owner.
            session = chat_sessions._new_session(self.roots, self.instances_dir, chat_sessions.PROVIDER_LOCAL, None, None, read_only=True)
            session['title'], session['standing'] = TITLE, 'reviewer'
            chat_sessions._touch(session)
            chat_sessions._write_session(self.storage_dir, session)
            state['chat'] = session['id']
            self._save(state)
            return session['id']

    def flush(self):
        '''Writes the waiting rows. A busy chat keeps them: the end of its turn calls this again (turn_listeners).'''
        if not self._load()['pending']:
            return
        chat = self._chat()
        try:
            with chat_sessions.hold_session(self.storage_dir, chat):
                with self._lock:
                    state = self._load()
                    session = chat_sessions.get_session(self.storage_dir, chat)
                    if not state['pending'] or not session or session.get('status') != 'active':
                        return
                    iso = _now()
                    session['transcript'] += [{'role': 'assistant', 'text': row, 'marker': True, 'timestamp': iso} for row in state['pending']]
                    chat_sessions._touch(session)
                    chat_sessions._write_session(self.storage_dir, session)
                    state['pending'] = []
                    self._save(state)
        except chat_sessions.ChatBusyError:
            return

    def turn_ended(self, _storage_dir, session_id):
        if session_id == self._load()['chat']:
            self.flush()

    # -- the watch

    def open_watch(self):
        '''(inotify descriptor, {watch: (label, folder, kind)}). Raises OSError when nothing can be watched at all.'''
        libc = ctypes.CDLL(None, use_errno=True)
        watch = libc.inotify_init()
        if watch < 0:
            raise OSError(ctypes.get_errno(), 'inotify_init failed')
        watched = {}

        def add(folder, mask, label, kind):
            number = libc.inotify_add_watch(watch, os.fsencode(folder), mask)
            if number < 0:
                self._cannot_watch(label, folder, OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno())))
            else:
                watched[number] = (label, folder, kind)

        add(str(config.CORE_REPO_ROOT), _ARRIVED, 'projects.json', 'projects')
        for label, pipeline in projects():
            queue = os.path.join(pipeline, 'queue')
            review = os.path.join(queue, 'review')
            if os.path.isdir(review):
                add(review, _REVIEW_MASK, label, 'review')
            elif os.path.isdir(queue):
                add(queue, _QUEUE_MASK, label, 'queue')
        return watch, watched

    def look(self, watched, at_start=False):
        '''Every record that is in a watched review folder now, and nothing is remembered for one that is not.'''
        folders = {folder: label for label, folder, kind in watched.values() if kind == 'review'}
        with self._lock:
            gone = [path for path in self._load()['told'] if not os.path.exists(path)]
        for path in gone:
            self.left(path)
        for folder, label in folders.items():
            try:
                names = sorted(os.listdir(folder))
            except OSError as exc:
                self._cannot_watch(label, folder, exc)
                continue
            for name in names:
                if name.endswith('.json') and not name.startswith('.'):
                    self.arrived(label, os.path.join(folder, name), at_start)

    def handle(self, watched, events):
        '''Takes one read of events in order. Returns whether the watch must be opened anew.'''
        at, anew = 0, False
        while at < len(events):
            number, mask, _, length = struct.unpack_from('iIII', events, at)
            name = os.fsdecode(events[at + 16:at + 16 + length].rstrip(b'\0'))
            at += 16 + length
            label, folder, kind = watched.get(number, (None, None, None))
            if mask & _LOST:
                anew = True
            elif kind == 'projects':
                anew = anew or name == 'projects.json'
            elif kind == 'queue':
                anew = anew or name == 'review'
            elif kind == 'review' and name.endswith('.json') and not name.startswith('.'):
                if mask & _LEFT:
                    self.left(os.path.join(folder, name))
                elif mask & _ARRIVED:
                    self.arrived(label, os.path.join(folder, name))
        return anew

    def follow(self, watch, watched):
        try:
            while True:
                self.flush()
                if self.handle(watched, os.read(watch, 65536)):
                    newer, watched = self.open_watch()
                    os.close(watch)
                    watch = newer
                    self.look(watched)
        except Exception as exc:  # noqa: BLE001 -- the end of the watch must be seen, whatever ended it
            log.error('the watch on review records ended: %s', exc)
            _news('watch', f'The Reviewer chat gets no more review records: its watch ended ({type(exc).__name__}) at {_now()}.')
        finally:
            os.close(watch)


def start(storage_dir, roots, instances_dir=None):
    '''Called once when the service starts. Returns the Feed whose watch runs, or None; never raises.'''
    feed = Feed(storage_dir, roots, instances_dir)
    try:
        watch, watched = feed.open_watch()  # before the look, so nothing falls between the two
        chat_sessions.turn_listeners.append(feed.turn_ended)
        feed.look(watched, at_start=True)
        question_link.start_thread(feed.follow, watch, watched)
    except Exception as exc:  # noqa: BLE001 -- a fault here must not stop the chat service
        log.error('review records will not appear in the Reviewer chat: %s', exc)
        _news('watch', f'The Reviewer chat gets no review records: the watch did not start ({type(exc).__name__}) at {_now()}.')
        return None
    return feed
