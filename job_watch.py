'''Job watcher (FF-6): drives job_threads from each project's queue-events journal.

start(gateway, config, store) starts one background thread. It waits with inotify (no timer) on the state folder, where
the job store file lives, and on each linked project's queue folder and queue-events folder. Each pass reads the new
journal rows past a saved byte position (job-watch-positions.json in the state folder), so a restart does not lose a
row. An event that could not be posted is kept in that file and posted at the next wake, before later events of its job; one
that Discord refuses for good (403, 404) is given up and the owner is told. A damaged file is set aside and the watch starts
from the end of each journal. A job linked after the start gets its earlier journal rows read at once.

The switch is threads_on(): the environment variable CLETUS_JOB_THREADS must be exactly '1'.
config needs owner_id, clankers_channel_id and private_channel_id (None when the owner has no private channel: the progress of
private jobs then goes to the owner as a private message). Call start when the Discord client is ready.
'''
import asyncio
import ctypes
import json
import logging
import os
import tempfile
import threading
import time

import cletus_owner_turn
import cletus_requests
import job_discord
import job_events
import job_threads

log = logging.getLogger('job_watch')

_IN_MODIFY, _IN_CLOSE_WRITE, _IN_MOVED_TO, _IN_CREATE = 0x2, 0x8, 0x80, 0x100
_WATCH_MASK = _IN_MODIFY | _IN_CLOSE_WRITE | _IN_MOVED_TO | _IN_CREATE
POSITIONS_NAME = 'job-watch-positions.json'
REFUSED_TEXT = 'Discord refused a job update for good (no access, or the place is gone). The log names the job.'
ALERT_TEXT = 'My job watch stopped, so job progress is not reaching Discord. Look at the logs.'


def threads_on():
    '''True only when CLETUS_JOB_THREADS is exactly '1'. Absent or any other value means off.'''
    return os.environ.get('CLETUS_JOB_THREADS') == '1'


def _queue_roots_of(project):
    entries = cletus_owner_turn._project_entries(cletus_owner_turn.agent_manager_root())
    if entries is None:
        return []
    return cletus_owner_turn._queue_roots(entries, project)


def _journals(projects):
    '''{journal path: project label} for every queue of every project.'''
    found = {}
    for project in projects:
        for root in _queue_roots_of(project):
            found[os.path.join(root, 'queue-events', 'journal.jsonl')] = project
    return found


def _folders_to_watch(journals):
    folders = {cletus_requests.state_dir()}
    for path in journals:
        folders.add(os.path.dirname(path))
        folders.add(os.path.dirname(os.path.dirname(path)))  # the queue root, so a new queue-events folder wakes us
    return folders


def _title_reader(project):
    '''title_of(task_id): the title in the task record under the project's queue folders, or None.'''
    roots = _queue_roots_of(project)

    def title_of(task_id):
        for root in roots:
            queue = os.path.join(root, 'queue')
            try:
                folders = [os.path.join(queue, name) for name in sorted(os.listdir(queue))]
            except OSError:
                continue
            for folder in folders:  # one look per state folder; a queue holds thousands of files, so it is never walked
                try:
                    with open(os.path.join(folder, task_id + '.json'), encoding='utf-8') as fh:
                        record = json.load(fh)
                except (OSError, ValueError):
                    continue
                title = record.get('title') if isinstance(record, dict) else None
                if isinstance(title, str) and title.strip():
                    return title
        return None

    return title_of


def _load_positions(path):
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get('journals'), dict) or not isinstance(data.get('known'), list) \
            or not isinstance(data.get('unsent', []), list):
        raise ValueError('job watch positions file has an unexpected layout: %s' % path)
    return data


def _load_or_set_aside(path):
    '''The saved positions, or None when there are none or the file is damaged; a damaged file is kept beside it.'''
    try:
        data = _load_positions(path)
        if data is not None:
            {str(k): int(v) for k, v in data['journals'].items()}
        return data
    except (ValueError, TypeError) as exc:
        aside = '%s.damaged-%d' % (path, time.time_ns())
        os.replace(path, aside)
        log.error('job watch: the positions file was damaged (%s) and is set aside; the watch starts from the end of each journal', type(exc).__name__)
        return None


def _save_positions(path, journals, known, unsent):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.job-watch-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump({'journals': journals, 'known': sorted(known), 'unsent': unsent}, fh, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


class _Watcher(object):
    def __init__(self, gateway, config, store, positions_path):
        self.gateway = gateway
        self.config = config
        self.store = store
        self.positions_path = positions_path
        self.discord = job_discord.JobDiscord(gateway, config['owner_id'])
        self.journal_pos = {}
        self.known = None  # None until the first pass; then the job ids already handled
        self.unsent = []  # events that could not be posted yet, oldest first
        self._saved = None
        data = _load_or_set_aside(positions_path)
        if data is not None:
            self.journal_pos = {str(k): int(v) for k, v in data['journals'].items()}
            self.known = {str(j) for j in data['known']}
            self.unsent = [e for e in data.get('unsent', []) if isinstance(e, dict) and e.get('job_id')]
            self._saved = (dict(self.journal_pos), set(self.known), list(self.unsent))

    def _project_of(self, job_id):
        job = self.store.by_task(job_id)
        return job.get('project') if job is not None else None

    def _deliver(self, rows, project):
        title_of = _title_reader(project)
        for row in rows:
            event = job_events.to_event(row, self.store, title_of)
            if event is None:
                continue
            self._post(event)

    def _post(self, event):
        '''Posts one event, or keeps it: also when an earlier event of the same job still waits, so the order stays.'''
        if any(e['job_id'] == event['job_id'] for e in self.unsent):
            self.unsent.append(event)
            return
        try:
            job_threads.handle_task_event(event, self.config, self.discord, self.store)
        except Exception as exc:
            if getattr(exc, 'status', None) in (403, 404):
                log.error('job watch: Discord refused an update of %s for good (%s)', event['job_id'], type(exc).__name__)
                self._alert_owner(REFUSED_TEXT)
                return
            log.warning('job watch: an update of %s could not be posted (%s); it is kept', event['job_id'], type(exc).__name__)
            self.unsent.append(event)

    def run_pass(self):
        '''One pass over every journal of every linked project. Reads only what is new, then saves the positions if changed.'''
        waiting, self.unsent = self.unsent, []
        for event in waiting:
            self._post(event)
        current = self.store.job_ids()
        new = set() if self.known is None else current - self.known
        for path, project in sorted(_journals(self.store.projects()).items()):
            if not os.path.exists(path):
                continue
            if path not in self.journal_pos:
                self.journal_pos[path] = os.path.getsize(path)  # first sight: start at the end of the file
            rows, self.journal_pos[path] = job_events.read_new(path, self.journal_pos[path])
            self._deliver(rows, project)
            wanted = {j for j in new if self._project_of(j) == project}
            if wanted:  # a newly linked job: its earlier rows give the state at once; to_event drops any already sent
                history, _ = job_events.read_new(path, 0)
                self._deliver([r for r in history if job_events._task_id_of(r) in wanted], project)
        self.known = current
        state = (dict(self.journal_pos), set(current), list(self.unsent))
        if state != self._saved:
            _save_positions(self.positions_path, self.journal_pos, current, self.unsent)
            self._saved = state

    def _watch_forever(self):
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init()
        if fd < 0:
            raise OSError(ctypes.get_errno(), 'inotify_init failed')
        try:
            while True:
                journals = _journals(self.store.projects())
                for folder in sorted(_folders_to_watch(journals)):
                    if os.path.isdir(folder) and libc.inotify_add_watch(fd, folder.encode(), _WATCH_MASK) < 0:
                        log.warning('job watch: a folder could not be watched; its changes are seen at the next wake')
                # Watch before reading, so a write in between still wakes us.
                self.run_pass()
                os.read(fd, 4096)  # blocks until a watched folder changes; no timer
        finally:
            os.close(fd)

    def _alert_owner(self, text):
        loop = self.gateway.client_loop
        if self.gateway.notify_owner is None or loop is None or not loop.is_running():
            log.error('job watch: no owner channel to alert')
            return
        try:
            asyncio.run_coroutine_threadsafe(self.gateway.notify_owner(text), loop).result(timeout=30)
        except Exception:
            log.exception('job watch: could not alert the owner')

    def run(self):
        try:
            self._watch_forever()
        except Exception as exc:
            # Logged by name only: no titles or message text in logs.
            log.error('job watch stopped: %s', type(exc).__name__)
            self._alert_owner(ALERT_TEXT)


def start(gateway, config, store):
    '''Start the one job watch thread, once the client is ready. The store is the process's shared store (job_store.default_store()).'''
    watcher = _Watcher(gateway, config, store, os.path.join(cletus_requests.state_dir(), POSITIONS_NAME))
    thread = threading.Thread(target=watcher.run, name='job-watch', daemon=True)
    thread.start()
    return thread
