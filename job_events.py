'''Convert pipeline queue-events/journal.jsonl rows into job_threads.handle_task_event events.

Two entry points:
  to_event(row, store, title_of=None) -> event dict or None
      One journal row in, one event out. Returns None when the row has no task id,
      when store.by_task(task_id) is None (unknown task), or when the row is not one
      of the kinds handled here:
        branch_merged                                -> state='merged'
        verdict_recorded (first per job)            -> state='in_review'
        task_stalled, stage blocked or needs-clarification -> state='stopped', stop_reason=reason
      A real verdict_recorded row has taskId null; its task id is the branch with the
      leading 'agent/' removed. private and source_channel_id come from the job; a job
      without a 'private' key is treated as private.
  read_new(path, position) -> (rows, new_position)
      Reads only complete lines (up to and including the last newline byte). A last line
      without a newline waits for the next call. A file shorter than position is read
      from its end: returns ([], file size).
'''
import json
import logging
import os

_LOG = logging.getLogger('job_events')
_NEWLINE = b'\n'
_BRANCH_PREFIX = 'agent/'
_STOP_STAGES = ('blocked', 'needs-clarification')

# (task_id, state) pairs already turned into events in this process, so a repeated
# row (or a second verdict for the same job) gives no second event.
_delivered = set()


def _task_id_of(row):
    task_id = row.get('taskId')
    if task_id:
        return task_id
    branch = row.get('branch')
    if isinstance(branch, str) and branch.startswith(_BRANCH_PREFIX):
        rest = branch[len(_BRANCH_PREFIX):]
        return rest or None
    return None


def to_event(row, store, title_of=None):
    '''Convert one journal row to a handle_task_event event, or None.

    `store` must expose by_task(task_id) -> dict|None.
    `title_of(task_id)` supplies the task title for merged_summary when given.
    '''
    if not isinstance(row, dict):
        return None
    kind = row.get('type')
    stop_reason = None
    if kind == 'branch_merged':
        state = 'merged'
    elif kind == 'verdict_recorded':
        state = 'in_review'
    elif kind == 'task_stalled':
        if row.get('stage') not in _STOP_STAGES:
            return None
        state = 'stopped'
        stop_reason = row.get('reason') or row.get('stage')
    else:
        return None

    task_id = _task_id_of(row)
    if not task_id:
        return None
    job = store.by_task(task_id)
    if job is None:
        return None

    # A stop is keyed with the row's time too: a job stopped, put back and stopped again gives a second event.
    key = (task_id, state, row.get('at')) if state == 'stopped' else (task_id, state)
    if key in _delivered:
        return None
    _delivered.add(key)

    private = job.get('private')
    private = True if private is None else bool(private)

    merged_summary = None
    if state == 'merged' and title_of is not None:
        merged_summary = title_of(task_id)

    return {
        'job_id': task_id,
        'task_id': task_id,
        'state': state,
        'private': private,
        'source_channel_id': job.get('source_channel_id'),
        'stop_reason': stop_reason,
        'merged_summary': merged_summary,
    }


def read_new(path, position):
    '''Return (new_rows, new_position) for complete journal lines past `position` bytes.'''
    try:
        size = os.path.getsize(path)
    except FileNotFoundError:
        return [], position
    except OSError as exc:
        _LOG.warning('job_events: read_new stat failed on %s: %s', path, exc)
        return [], position

    if size < position:
        _LOG.warning(
            'job_events: %s shrank below position %d (now %d); reading from its end',
            path, position, size)
        return [], size
    if size == position:
        return [], position

    try:
        with open(path, 'rb') as fh:
            fh.seek(position)
            data = fh.read()
    except OSError as exc:
        _LOG.warning('job_events: read_new failed on %s: %s', path, exc)
        return [], position

    cut = data.rfind(_NEWLINE)
    if cut < 0:
        return [], position
    part = data[:cut + 1]

    rows = []
    for raw in part.split(_NEWLINE)[:-1]:
        line = raw.strip()
        if not line:
            continue
        try:
            entry = json.loads(line.decode('utf-8'))
        except ValueError as exc:  # JSONDecodeError and UnicodeDecodeError are ValueErrors
            _LOG.warning('job_events: skipping row that is not JSON in %s: %s', path, exc)
            continue
        if not isinstance(entry, dict):
            _LOG.warning('job_events: skipping row that is not an object in %s', path)
            continue
        rows.append(entry)

    return rows, position + len(part)
