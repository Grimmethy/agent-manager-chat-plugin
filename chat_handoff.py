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

SWITCH = 'CHAT_HANDOFF_ENABLED'
DIR_VAR = 'CHAT_HANDOFF_DIR'
DEFAULT_DIR = os.path.join('~', '.local', 'state', 'agent-manager', 'chat-handoff')
FILE_NAME = 'handoffs.jsonl'
LOCK_NAME = 'handoffs.lock'
QUEUED, SENDING, SENT, FAILED, CANCELLED = 'queued', 'sending', 'sent', 'failed', 'cancelled'
WAITING = 'waiting'  # a usage limit cut the send off: sent again once resetAt (UTC, ISO text) has come

_loaded = set()  # folders load_once has already handled in this process


def handoff_enabled(env=None):
    '''True only when CHAT_HANDOFF_ENABLED is 1, true, on or yes. Read on every call.'''
    return str((os.environ if env is None else env).get(SWITCH, '')).strip().lower() in ('1', 'true', 'on', 'yes')


def _folder():
    folder = os.environ.get(DIR_VAR) or os.path.expanduser(DEFAULT_DIR)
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


def utc_now():
    '''The current time (aware, UTC). Tests replace this one function to run a fake clock.'''
    return datetime.datetime.now(datetime.timezone.utc)


class WaitForLimit(Exception):
    '''Raised by a send that a usage limit cut off with a known reset time: the piece waits and is sent again from reset_at (ISO text).'''

    def __init__(self, reset_at, reason):
        super().__init__(reason)
        self.reset_at = reset_at
        self.reason = reason


def _due_at(row):
    '''The time a waiting piece may be sent again (aware UTC datetime). An unreadable value counts as due at once.'''
    try:
        return datetime.datetime.fromisoformat(str(row.get('resetAt') or '1970-01-01T00:00:00+00:00'))
    except ValueError:
        return datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def _now():
    return utc_now().isoformat()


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
               if row.get('state') in (QUEUED, WAITING) and row.get('to_chat') == str(chat_id)]
    handled = []
    for rec in due:
        with _locked() as folder:
            current = _latest(_rows(folder)).get(rec['id'], {})
            if current.get('state') not in (QUEUED, WAITING):
                continue  # cancelled or handled since the list was made
            if current.get('state') == WAITING and utc_now() < _due_at(current):
                break  # the reset time has not come: this piece and the later ones of the chat wait
            if chat_quiet.held():
                break  # a restart waits: the piece stays queued
            sending = _append(folder, dict(current, state=SENDING))
        from chat_sessions import ChatBusyError  # imported here: chat_sessions is loaded beside this module, not before it
        extra = {}
        try:
            send_fn(sending)
            result = SENT
        except ChatBusyError:
            result = QUEUED  # the target was busy: its own turn end sends the piece later
        except WaitForLimit as wait:
            result = WAITING  # a usage limit cut it off: it waits for the reset time, then is sent once more
            extra = {'resetAt': wait.reset_at, 'reason': wait.reason, 'firstTry': True}
        except Exception:
            result = FAILED
        with _locked() as folder:
            if result in (QUEUED, WAITING) and _latest(_rows(folder)).get(rec['id'], {}).get('state') == CANCELLED:
                result, extra = CANCELLED, {}  # cancelled while it was sent or while it waited
            handled.append(_append(folder, dict(sending, state=result, **extra)))
            if result == WAITING:
                break  # it waits for its reset time: the later pieces of the chat keep their order behind it
    return handled


def cancel_all(chat_id=None):
    '''Mark every queued piece (or those for one chat) cancelled, so drain sends nothing more. Returns how many.'''
    return len(cancel_queued(chat_id))


def cancel_queued(chat_id=None):
    '''Like cancel_all, but returns the queued rows it cancelled, so their senders can be told.
    A piece being sent now is marked too: it stays cancelled when its target turns out to be busy.'''
    load_once()
    with _locked() as folder:
        open_rows = [row for row in _latest(_rows(folder)).values() if row.get('state') in (QUEUED, SENDING, WAITING)
                     and (chat_id is None or row.get('to_chat') == str(chat_id))]
        for row in open_rows:
            _append(folder, dict(row, state=CANCELLED, wasRunning=row['state'] == SENDING))
    return [row for row in open_rows if row['state'] in (QUEUED, WAITING)]


def waiting_count():
    '''How many pieces are queued now (newest state is queued). 0 when there is no file.'''
    load_once()
    with _locked() as folder:
        return sum(1 for row in _latest(_rows(folder)).values() if row.get('state') == QUEUED)
