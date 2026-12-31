'''What the owner asks for in Discord runs at once as a turn of a lasting chat that has tools: one for direct messages and one for
server channels, so that nothing said in private is in the memory of the chat that answers in public.

cletus_reply's handler calls this after all its gates, and only when acts_on(). Each is an ordinary chat of this plugin: its
Edits switch, profession and limits are its own and nothing here changes them. A new one starts with Edits off, so it can look things up.
'''
import datetime
import fcntl
import json
import logging
import os
import re

import cletus_requests

SWITCH = 'CLETUS_OWNER_ACTS'
MAY_BE_DONE = 'the turn was cut off and may already have done this: read the lasting chat before doing it'
ON_IT = '(I am on it.)'
NEXT = '(I am still working on your earlier request. This one is next.)'
WHY = {'busy': 'That chat is busy with another reply right now.',
       'limit': 'My models have reached their usage limit.',
       'failed': 'Something went wrong while I worked on this.'}
WHERE = {True: 'a direct message only the owner reads', False: 'a server channel that other people read'}
HOW = ('\n\n(This came from the owner in Discord. Your answer is posted there, in {}: keep it short, with no file paths, mail addresses, '
       'keys, client names or other private details. Say plainly what you did, and what you could not do. If the owner asked for work that a pipeline task now covers, write one line per task as `JOB: <task_id> <project>`, with the task id and project exactly as given to you, and nothing else on that line.)')


def acts_on(env=None):
    '''True only when the owner switched it on (CLETUS_OWNER_ACTS is 1, true, on or yes).'''
    return str((os.environ if env is None else env).get(SWITCH, '')).strip().lower() in ('1', 'true', 'on', 'yes')


JOB_LINE = re.compile(r'JOB:[ \t]+(\S+)[ \t]+(\S+)')
ASK_LINE = re.compile(r'ask the owner \(', re.I)
FENCE_LINE = re.compile(r'\s*(```|~~~)')
TASK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,199}')
LOG = logging.getLogger(__name__)


def take_jobs(text, said=''):
    '''Strip the JOB: lines from a reply. Returns (clean_text, [(task_id, project), ...]). A malformed JOB: line is dropped and logged.
    said is the chat text the model read. A JOB: line links only when it stands before the first `ask the owner` line and outside a code
    block, and names a task whose id is nowhere in said, in any case or wrapping, so what someone wrote in the chat never names the job.'''
    said = str(said or '').lower()
    jobs = []
    kept = []
    fence = asked = took = False
    for line in str(text or '').split('\n'):
        if not line.startswith('JOB:'):
            if FENCE_LINE.match(line):
                fence = not fence
            elif not fence and ASK_LINE.match(line):
                asked = True
            kept.append(line)
            continue
        took = True
        m = JOB_LINE.fullmatch(line.rstrip())
        if not m:
            LOG.warning('dropped malformed JOB line: %r', line[:200])
        elif asked or fence or m.group(1).lower() in said:
            LOG.warning('JOB line not linked (after the question, in a code block or copied from the chat): %r', line[:200])
        else:
            jobs.append((m.group(1), m.group(2)))
    clean = '\n'.join(kept)
    return (clean.strip() if took else clean), jobs


def agent_manager_root(env=None):
    '''The agent-manager repo root: AGENT_MANAGER_REPO_ROOT when set, else the sibling folder named agent-manager.'''
    env = os.environ if env is None else env
    root = str(env.get('AGENT_MANAGER_REPO_ROOT', '') or '').strip()
    if root:
        return root
    plugin_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(plugin_parent, 'agent-manager')


def _project_entries(root):
    '''The entries of root/projects.json, or None when the file is missing or unreadable.'''
    try:
        with open(os.path.join(root, 'projects.json'), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    return [e for e in data if isinstance(e, dict) and isinstance(e.get('label'), str)]


def _queue_roots(entries, project):
    '''The root of each queue of the project: pipelineDir when the entry has one, else repoRoot. A label may occur in more than one entry.'''
    roots = []
    for e in entries:
        if e['label'] != project:
            continue
        root = e.get('pipelineDir') or e.get('repoRoot')
        if isinstance(root, str) and root.strip():
            roots.append(root.strip())
    return roots


def _named(folder, task_id):
    '''The files of the folder that are named after the task.'''
    return [os.path.join(folder, n) for n in os.listdir(folder) if n == task_id or n.startswith(task_id + '.')]


def _queue_records(task_id, roots):
    '''The files a queue of one of the roots holds for the task, in a state folder or in a lane folder under drafting. Reads no deeper. A folder that cannot be read is logged and counts as not found.'''
    found = []
    for root in roots:
        queue = os.path.join(root, 'queue')
        try:
            states = os.listdir(queue)
        except OSError as e:
            LOG.warning('could not read queue folder %s: %s', queue, e)
            continue
        for state in states:
            folder = os.path.join(queue, state)
            if not os.path.isdir(folder):
                continue
            try:
                found += _named(folder, task_id)
                if state == 'drafting':
                    for lane in os.listdir(folder):
                        lane_folder = os.path.join(folder, lane)
                        if os.path.isdir(lane_folder):
                            found += _named(lane_folder, task_id)
            except OSError as e:
                LOG.warning('could not read queue folder %s: %s', folder, e)
    return found


def _moment(text):
    '''An ISO time as an aware datetime, else None.'''
    try:
        when = datetime.datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    except ValueError:
        return None
    return when if when.tzinfo else None


def _filed_after(paths, since):
    '''True only when the task's record says it was created at or after since. Anything unreadable answers False.'''
    start = _moment(since)
    times = []
    for path in paths:
        try:
            with open(path, encoding='utf-8') as f:
                times.append(_moment(json.load(f).get('createdAt')))
        except (OSError, ValueError, AttributeError):
            continue
    times = [t for t in times if t]
    return bool(start and times) and min(times) >= start


def link_jobs(jobs, channel_id, private, store, manager_root=None, since=None):
    '''Link each (task_id, project) to the request in channel_id through store.link. Returns (linked, skipped): linked is a list of task ids, skipped a list of (task_id, project, reason). With since (the time of the request) only a task created after it is linked. Does not raise for a bad job or a failed write.'''
    root = manager_root or agent_manager_root()
    entries = _project_entries(root)
    labels = None if entries is None else {e['label'] for e in entries}
    linked, skipped = [], []
    for task_id, project in jobs:
        if not TASK_ID.fullmatch(str(task_id)):
            skipped.append((task_id, project, 'invalid task id'))
            continue
        if labels is None:
            skipped.append((task_id, project, 'projects.json unreadable'))
            continue
        if project not in labels:
            skipped.append((task_id, project, 'unknown project'))
            continue
        records = _queue_records(task_id, _queue_roots(entries, project))
        if not records:
            skipped.append((task_id, project, 'no queue record'))
            continue
        if since is not None and not _filed_after(records, since):
            LOG.warning('job %s was not filed after the request: not linked', task_id)
            skipped.append((task_id, project, 'not filed after the request'))
            continue
        try:
            store.link(task_id, project, channel_id, private)
        except OSError as e:
            LOG.warning('could not link job %s: %s', task_id, e)
            skipped.append((task_id, project, 'store write failed'))
            continue
        linked.append(task_id)
    return linked, skipped


def _rows(f):
    f.seek(0)
    rows = []
    for line in f.read().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # a line cut off by a crash
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _locked():
    f = open(os.path.join(cletus_requests.state_dir(), 'owner-turns.jsonl'), 'a+', encoding='utf-8', errors='replace')
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


def _write(f, row):
    f.write(json.dumps(row, ensure_ascii=False) + '\n')


def claim(message, words):
    '''Record that this Discord message starts a turn. False when it already did, also before a restart. Raises OSError.'''
    with _locked() as f:
        if any(row.get('id') == str(message.id) for row in _rows(f)):
            return False
        _write(f, {'id': str(message.id), 'asker_id': str(message.author.id), 'channel_id': str(message.channel.id), 'words': words})
    return True


def finish(message_id, state):
    '''Record how the turn of this message ended. Raises OSError.'''
    with _locked() as f:
        _write(f, {'id': str(message_id), 'ended': state})


def recover():
    '''At start: a request whose turn was cut off by a restart goes on the handler's list, once. Returns how many. Raises OSError.'''
    if not os.path.exists(os.path.join(cletus_requests.state_dir(), 'owner-turns.jsonl')):
        return 0
    with _locked() as f:
        rows = _rows(f)
        ended = {row.get('id') for row in rows if row.get('ended')}
        cut_off = [row for row in rows if 'words' in row and row['id'] not in ended]
        for row in cut_off:
            cletus_requests.add(row['id'], row['asker_id'], row['channel_id'], row['words'], extra={'cut_off': MAY_BE_DONE})
            _write(f, {'id': row['id'], 'ended': 'cut off'})
    return len(cut_off)


def _kept(path):
    try:
        with open(path, encoding='utf-8') as f:
            return str(json.load(f)['id'])
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return ''


def _chat(storage_dir, private):
    '''The id of the lasting chat for direct messages, or of the one for server channels; a new one when there is none yet or the old one was ended.'''
    import chat_sessions
    from app import _chat_roots, instances_dir
    path, other = (os.path.join(cletus_requests.state_dir(), f'owner-chat-{name}.json') for name in (('private', 'public') if private else ('public', 'private')))
    session_id = _kept(path)
    session = chat_sessions.get_session(storage_dir, session_id) if session_id else None
    if session and session.get('status') == 'active':
        return session_id
    session = chat_sessions.start_new_conversation(storage_dir, _chat_roots(), instances_dir(), provider=chat_sessions.PROVIDER_CLAUDE, owner_page=True)
    if session['id'] == _kept(other):
        # An empty chat is handed out again: a turn that died before its first line left the other one empty.
        raise RuntimeError('the new chat is the one of the other kind of channel')
    with open(path + '.new', 'w', encoding='utf-8') as f:
        json.dump({'id': session['id']}, f)
    os.replace(path + '.new', path)
    return session['id']


def run(words, info_blocks, private):
    '''Run one turn with the owner's own words as the request and `info_blocks` as information. Blocks until it ended, so call it in a thread. Returns {'state': ok, busy or limit, 'text'}.'''
    import chat_sessions
    import manager_link
    storage_dir = manager_link.default_storage_dir()
    return chat_sessions.send(storage_dir, _chat(storage_dir, bool(private)), words + HOW.format(WHERE[bool(private)]), info_blocks=info_blocks)
