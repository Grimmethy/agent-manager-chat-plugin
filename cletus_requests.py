'''The list of requests Cletus passes to his handler (runs-the-work FF-1).

One file, requests.jsonl, one JSON line per request, in the handler's state folder (CHAT_HANDLER_STATE, default
~/.local/state/chat-handler). Cletus adds to it; the handler (a terminal today, a worker lane later) waits on it with
`python cletus_requests.py wait`, which is woken by the file changing, never by a timer. A request is open until the
handler's log.jsonl records an outcome for its message id.
A request also says where it was said and points at its context file, context/<message id>.md (see cletus_snapshot, which also
holds the owner's "!handoff" command).

  python cletus_requests.py open    the requests not yet dealt with, one JSON line each
  python cletus_requests.py wait    the same, blocking until there is at least one
'''
import ctypes
import datetime
import fcntl
import json
import os
import sys

from live_state_guard import refuse_live

_IN_MODIFY, _IN_CLOSE_WRITE, _IN_MOVED_TO, _IN_CREATE = 0x2, 0x8, 0x80, 0x100


def state_dir():
    path = os.path.expanduser(os.environ.get('CHAT_HANDLER_STATE', '~/.local/state/chat-handler'))
    refuse_live(path)
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def _lines(name):
    try:
        with open(os.path.join(state_dir(), name), encoding='utf-8') as f:
            text = f.read()
    except FileNotFoundError:
        return []
    out = []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a half-written line; the write that finishes it wakes the handler again
        if isinstance(entry, dict):
            out.append(entry)
    return out


def all_requests():
    return _lines('requests.jsonl')


# Lower tier is served first: the owner, then members, then background asks.
TIER = {'owner': 0, 'member': 1, 'background': 2}


def open_requests():
    '''The open requests, by tier (owner, member, background, unknown last); first-in within a tier.'''
    closed = {str(e.get('message')) for e in _lines('log.jsonl') if e.get('outcome')}
    found = [r for r in all_requests() if str(r.get('id')) not in closed]
    # sorted() is stable, so records in the same tier keep their file (append) order.
    return sorted(found, key=lambda r: TIER.get(r.get('asker'), 2))


def ahead_count(record):
    '''How many open requests sort before this one, or None when it is not open.'''
    for index, r in enumerate(open_requests()):
        if str(r.get('id')) == str(record.get('id')):
            return index
    return None


def handler_posts():
    '''The ids of the Discord messages the handler wrote as Cletus.'''
    return {str(e['posted']) for e in _lines('log.jsonl') if e.get('posted')}


def is_direct(message):
    '''True for a direct message: the one test the bot has for it. A request keeps the answer as `private`.'''
    return getattr(message, 'guild', None) is None


def add(message_id, asker_id, channel_id, words, asker='owner', now=None, extra=None):
    '''Put one request on the list; a message already there is not added again. Returns True when it was added.
    `extra` adds fields (where it was said, the context file; see cletus_snapshot) and never replaces a basic one.
    Raises OSError when the list cannot be read or written.'''
    path = os.path.join(state_dir(), 'requests.jsonl')
    with open(path, 'a', encoding='utf-8') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if any(str(r.get('id')) == str(message_id) for r in all_requests()):
            return False
        at = (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec='seconds')
        row = {'id': str(message_id), 'asker': asker, 'asker_id': str(asker_id), 'channel_id': str(channel_id), 'words': words, 'at': at}
        f.write(json.dumps({**(extra or {}), **row}, ensure_ascii=False) + '\n')
    try:
        import cletus_handler_wake  # imported here: the command line and the tests of this list need no chat store
        cletus_handler_wake.wake(row)
    except Exception as exc:  # noqa: BLE001 -- the request is on the list, and that is what the caller asked for
        print(f'[cletus-requests] the handler could not be woken: {type(exc).__name__}', file=sys.stderr, flush=True)
    return True


def set_ack(message_id, ack_message_id):
    '''Record the Discord id of the acknowledgement posted for a request, on its line in requests.jsonl. A line that is not
    JSON is kept as it is. Returns True when the request was found. Raises OSError when the list cannot be read or written.'''
    path = os.path.join(state_dir(), 'requests.jsonl')
    try:
        f = open(path, 'r+', encoding='utf-8')
    except FileNotFoundError:
        return False
    with f:
        fcntl.flock(f, fcntl.LOCK_EX)
        out, found = [], False
        for line in f.read().splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                out.append(line)
                continue
            if isinstance(entry, dict) and str(entry.get('id')) == str(message_id):
                entry['ack_message_id'] = str(ack_message_id)
                line = json.dumps(entry, ensure_ascii=False)
                found = True
            out.append(line)
        if found:
            f.seek(0)
            f.truncate()
            f.write(''.join(line + '\n' for line in out))
    return found


def mark_failed(message_id):
    '''Mark a request failed (its answer never arrived) on its line in requests.jsonl. A line that is not JSON is kept as it is.
    Returns True when the request was found. Raises OSError when the list cannot be read or written.'''
    path = os.path.join(state_dir(), 'requests.jsonl')
    try:
        f = open(path, 'r+', encoding='utf-8')
    except FileNotFoundError:
        return False
    with f:
        fcntl.flock(f, fcntl.LOCK_EX)
        out, found = [], False
        for line in f.read().splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                out.append(line)
                continue
            if isinstance(entry, dict) and str(entry.get('id')) == str(message_id):
                entry['failed'] = True
                line = json.dumps(entry, ensure_ascii=False)
                found = True
            out.append(line)
        if found:
            f.seek(0)
            f.truncate()
            f.write(''.join(line + '\n' for line in out))
    return found


def _lock_file():
    return open(os.path.join(state_dir(), 'handler.lock'), 'a')


def handler_waiting():
    '''True while some handler is inside wait() or its chat can be woken, so a new request is picked up at once.'''
    import cletus_handler_wake
    if cletus_handler_wake.handler_chat():
        return True
    with _lock_file() as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def wait():
    '''Return the open requests, blocking until there is one.'''
    libc = ctypes.CDLL(None, use_errno=True)
    watch = libc.inotify_init()
    if watch < 0:
        raise OSError(ctypes.get_errno(), 'inotify_init failed')
    try:
        # Watch before reading, so an entry written in between still wakes us.
        mask = _IN_MODIFY | _IN_CLOSE_WRITE | _IN_MOVED_TO | _IN_CREATE
        if libc.inotify_add_watch(watch, state_dir().encode(), mask) < 0:
            raise OSError(ctypes.get_errno(), 'inotify_add_watch failed')
        with _lock_file() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            while True:
                found = open_requests()
                if found:
                    return found
                os.read(watch, 4096)
    finally:
        os.close(watch)


def main(argv):
    if argv not in (['open'], ['wait']):
        print(__doc__, file=sys.stderr)
        return 2
    for request in wait() if argv == ['wait'] else open_requests():
        print(json.dumps(request, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
