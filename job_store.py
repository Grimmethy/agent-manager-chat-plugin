'''Job store: which pipeline task belongs to which Discord request, and its thread.

JobStore(path) keeps every job in one JSON file. job_id is the task id.
The methods job_threads.handle_task_event calls are:
  get_thread_id(job_id), set_thread_id(job_id, thread_id), record_thread_error(job_id, reason)
Every write goes to a temp file in the same directory, is fsynced, then os.replace()d
onto the store file, under one lock. A damaged store file raises ValueError on open
and is never overwritten, because no JobStore object exists to write it.
'''
import cletus_requests
import copy
import datetime
import json
import os
import tempfile
import threading

COMMENT_KINDS = ('owner', 'member')

_default_store = None
_default_store_lock = threading.Lock()


class JobStore(object):
    def __init__(self, path):
        self._path = path
        self._lock = threading.Lock()
        self._jobs = self._load()

    def _load(self):
        if not os.path.exists(self._path):
            return {}
        with open(self._path, 'r', encoding='utf-8') as fh:
            raw = fh.read()
        data = json.loads(raw)  # ValueError on a damaged file
        if not isinstance(data, dict) or not isinstance(data.get('jobs'), dict):
            raise ValueError('job store file has an unexpected layout: %s' % self._path)
        return data['jobs']

    def _write(self, jobs):
        directory = os.path.dirname(os.path.abspath(self._path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.job_store-', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump({'jobs': jobs}, fh, indent=2, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self._path)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
        self._jobs = jobs

    @staticmethod
    def _require(jobs, job_id):
        if job_id not in jobs:
            raise KeyError('no job with id %r' % (job_id,))
        return jobs[job_id]

    def link(self, task_id, project, source_channel_id, private):
        with self._lock:
            if task_id in self._jobs:
                return
            jobs = copy.deepcopy(self._jobs)
            jobs[task_id] = {
                'job_id': task_id,
                'project': project,
                'source_channel_id': source_channel_id,
                'private': bool(private),
                'thread_id': None,
                'thread_error': None,
                'comments': [],
            }
            self._write(jobs)

    def by_task(self, task_id):
        with self._lock:
            job = self._jobs.get(task_id)
            return copy.deepcopy(job) if job is not None else None

    def by_thread(self, thread_id):
        '''A copy of the job whose thread is thread_id, or None.'''
        with self._lock:
            for job in self._jobs.values():
                if job.get('thread_id') is not None and job.get('thread_id') == thread_id:
                    return copy.deepcopy(job)
            return None

    def get_thread_id(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            return job['thread_id'] if job is not None else None

    def set_thread_id(self, job_id, thread_id):
        with self._lock:
            jobs = copy.deepcopy(self._jobs)
            self._require(jobs, job_id)['thread_id'] = thread_id
            self._write(jobs)

    def record_thread_error(self, job_id, reason):
        with self._lock:
            jobs = copy.deepcopy(self._jobs)
            self._require(jobs, job_id)['thread_error'] = reason
            self._write(jobs)

    def projects(self):
        '''The set of project labels that have at least one linked job.'''
        with self._lock:
            return {job['project'] for job in self._jobs.values() if job.get('project')}

    def job_ids(self):
        '''The set of all linked job ids.'''
        with self._lock:
            return set(self._jobs)

    def add_comment(self, job_id, author_id, text, kind):
        if kind not in COMMENT_KINDS:
            raise ValueError('comment kind must be one of %s, got %r' % (COMMENT_KINDS, kind))
        with self._lock:
            jobs = copy.deepcopy(self._jobs)
            job = self._require(jobs, job_id)
            job['comments'].append({
                'author_id': author_id,
                'text': text,
                'kind': kind,
                'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            })
            self._write(jobs)


def default_store():
    '''Return the one process-wide JobStore, building it on first call.

    If building it fails (state dir cannot be created, or jobs.json is damaged),
    the exception reaches the caller and nothing is cached, so the next call tries again.
    '''
    global _default_store
    with _default_store_lock:
        if _default_store is None:
            path = os.path.join(cletus_requests.state_dir(), 'jobs.json')
            _default_store = JobStore(path)
        return _default_store
