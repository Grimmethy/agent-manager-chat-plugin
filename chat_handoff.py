'''The only place a chat-to-chat send is made. A piece for another chat is kept in handoffs.jsonl as queued; drain() sends
the queued pieces of a chat when that chat's turn has ended, and load_once() turns a send cut off by a restart into failed,
never resent. Switched by CHAT_HANDOFF_ENABLED (off unless 1, true, on or yes). The folder is CHAT_HANDOFF_DIR, else
~/.local/state/agent-manager/chat-handoff. Each state change appends a new line; the newest line for an id counts.
'''
import contextlib
import datetime
import fcntl
import json
import os

from live_state_guard import refuse_live

SWITCH = 'CHAT_HANDOFF_ENABLED'
DIR_VAR = 'CHAT_HANDOFF_DIR'
DEFAULT_DIR = os.path.join('~', '.local', 'state', 'agent-manager', 'chat-handoff')
FILE_NAME = 'handoffs.jsonl'
LOCK_NAME = 'handoffs.lock'
QUEUED, SENDING, SENT, FAILED, CANCELLED = 'queued', 'sending', 'sent', 'failed', 'cancelled'

_loaded = set()  # folders load_once has already handled in this process


def handoff_enabled(env=None):
    '''True only when CHAT_HANDOFF_ENABLED is 1, true, on or yes. Read on every call.'''
    return str((os.environ if env is None else env).get(SWITCH, '')).strip().lower() in ('1', 'true', 'on', 'yes')


def _folder():
    folder = os.environ.get(DIR_VAR) or os.path.expanduser(DEFAULT_DIR)
    refuse_live(folder)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


@contextlib.contextmanager
def _locked():
    '''One exclusive lock around a read, change and write. Do not nest it: flock would wait on itself.'''
    folder = _folder()
    fd = os.open(os.path.join(folder, LOCK_NAME), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield folder
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _rows(folder):
    try:
        with open(os.path.join(folder, FILE_NAME), encoding='utf-8', errors='replace', newline='\n') as f:
            lines = f.read().split('\n')  # not splitlines(): a piece may hold other line separators
    except FileNotFoundError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue  # a line cut off by a crash
        if isinstance(row, dict) and 'id' in row:
            rows.append(row)
    return rows


def _latest(rows):
    '''The newest line for each id, in the order the ids were first written (oldest first).'''
    latest = {}
    for row in rows:
        latest[str(row['id'])] = row
    return latest


def _append(folder, row):
    row = dict(row, at=_now())
    fd = os.open(os.path.join(folder, FILE_NAME), os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'ab+') as f:
        size = f.seek(0, os.SEEK_END)
        cut_off = False
        if size:
            f.seek(size - 1)
            cut_off = f.read(1) != b'\n'  # a crash cut the last line: start on a new one, or both are lost
        f.write((('\n' if cut_off else '') + json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8', 'replace'))
    return row


def load_once():
    '''Once per process and folder: a record left in sending becomes failed. Nothing is resent. Returns how many changed.'''
    key = os.path.abspath(_folder())
    if key in _loaded:
        return 0
    with _locked() as folder:
        latest = _latest(_rows(folder)).values()
        stuck = [row for row in latest if row.get('state') == SENDING]
        for row in stuck:
            _append(folder, dict(row, state=FAILED))
        for row in [row for row in latest if row.get('state') == CANCELLED and row.get('wasRunning')]:
            _append(folder, dict(row, wasRunning=False))  # it does not run any more: the process that ran it is gone
    _loaded.add(key)
    return len(stuck)


def enqueue(asking_chat, target_chat, piece_text, handoff_id):
    '''Hold a piece for target_chat as queued. Returns the record, or the existing one when the id is known. None while off.'''
    if not handoff_enabled():
        return None
    load_once()
    with _locked() as folder:
        handoff_id = str(handoff_id)
        known = _latest(_rows(folder)).get(handoff_id)
        if known is not None:
            return known
        return _append(folder, {'id': handoff_id, 'from_chat': str(asking_chat), 'to_chat': str(target_chat),
                                'text': str(piece_text), 'state': QUEUED})


def drain(chat_id, send_fn):
    '''Send the queued pieces for chat_id, oldest first. Each is marked sending, then sent or failed. Returns the records handled.
    The caller decides when the chat is not busy; the lock is not held while send_fn runs.'''
    if not handoff_enabled():
        return []
    import chat_quiet
    load_once()
    with _locked() as folder:
        due = [row for row in _latest(_rows(folder)).values()
               if row.get('state') == QUEUED and row.get('to_chat') == str(chat_id)]
    handled = []
    for rec in due:
        with _locked() as folder:
            if _latest(_rows(folder)).get(rec['id'], {}).get('state') != QUEUED:
                continue  # cancelled or handled since the list was made
            if chat_quiet.held():
                break  # a restart waits: the piece stays queued
            sending = _append(folder, dict(rec, state=SENDING))
        from chat_sessions import ChatBusyError  # imported here: chat_sessions is loaded beside this module, not before it
        try:
            send_fn(sending)
            result = SENT
        except ChatBusyError:
            result = QUEUED  # the target was busy: its own turn end sends the piece later
        except Exception:
            result = FAILED
        with _locked() as folder:
            if result == QUEUED and _latest(_rows(folder)).get(rec['id'], {}).get('state') == CANCELLED:
                result = CANCELLED  # cancelled while it found the target busy
            handled.append(_append(folder, dict(rec, state=result)))
    return handled


def cancel_all(chat_id=None):
    '''Mark every queued piece (or those for one chat) cancelled, so drain sends nothing more. Returns how many.'''
    return len(cancel_queued(chat_id))


def cancel_queued(chat_id=None):
    '''Like cancel_all, but returns the queued rows it cancelled, so their senders can be told.
    A piece being sent now is marked too: it stays cancelled when its target turns out to be busy.'''
    load_once()
    with _locked() as folder:
        open_rows = [row for row in _latest(_rows(folder)).values() if row.get('state') in (QUEUED, SENDING)
                     and (chat_id is None or row.get('to_chat') == str(chat_id))]
        for row in open_rows:
            _append(folder, dict(row, state=CANCELLED, wasRunning=row['state'] == SENDING))
    return [row for row in open_rows if row['state'] == QUEUED]


def waiting_count():
    '''How many pieces are queued now (newest state is queued). 0 when there is no file.'''
    load_once()
    with _locked() as folder:
        return sum(1 for row in _latest(_rows(folder)).values() if row.get('state') == QUEUED)
