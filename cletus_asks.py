'''Posts of the handler chat that the owner approves with a button in a private Discord message.

Owner decision 2026-12-30: a press of Approve in a private message, from the owner's account, counts as the owner's yes for exactly the text shown,
once. Never for money, permanent deletes, permissions or settings: those are decided in the dashboard. Typed Discord text is never a yes.

A list of forbidden words can never be complete, so a button exists for ONE kind of step only, one that cannot do any of those: posting a text. The
handler asks with a line of its own, outside code blocks, as the last thing in its answer:

    ask the owner (post in #channel): <the exact words to post>
    ask the owner (post in the channel of the request): <the exact words to post>

A line break in the post is written as \\n. Any other kind, and a text that cannot be shown whole, is decided in the dashboard.
After the press this service posts the text itself, in the channel it showed. The handler only hears how it went: no approval is ever handed on.
One file, asks.jsonl, in the handler's state folder. The newest line of an id is what holds.
'''
import contextlib
import datetime
import fcntl
import hashlib
import json
import logging
import os
import re
import secrets

import cletus_requests

WAITING, UNSENT, APPROVED, REFUSED = 'waiting', 'unsent', 'approved', 'refused'
POSTED, NOT_POSTED = 'posted', 'approved, but perhaps not posted'  # what became of an approved text
MAX_TEXT = 1700  # Discord's limit for a message is 2000, and the owner must see all of it
HERE = 'the channel of the request'
_CHANNEL = re.compile(r'#[^\s`]{1,100}')  # the real channel is looked up, and that one is shown
_POST = 'post in '
_BLANK = re.compile('[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0e\uffa0\U000e0100-\U000e01ef]')  # printable for Python, nothing to see
log = logging.getLogger(__name__)
_LINE = re.compile(r'^ask the owner \((.*?)\):[ \t]*(.*)$', re.I)
_FENCE = re.compile(r'^\s*(`{3,}|~{3,})([^`]*)$')
_ID = re.compile(r'ask1:([ad]):([0-9a-f]{16}):([0-9a-f]{16})')


def notice(request_id, why):
    return f'(My handler needs your yes for request {request_id}, but {why}. Look at its chat in the dashboard.)'


def parse(reply):
    '''[(place or None, text)] of the questions in a finished reply, in order. None: not a post, or more follows it than the one line that would be shown.'''
    found, fence, after = [], '', False
    for line in (reply or '').split('\n'):
        line = line.removesuffix('\r')
        marks = _FENCE.match(line)
        match = None if fence else _LINE.match(line)
        if after and line.strip() and not match:
            found[-1] = (None, found[-1][1])
        if marks and not fence:
            fence = marks.group(1)
        elif marks and marks.group(1).startswith(fence) and not marks.group(2).strip():
            fence = ''
        if match:
            kind = match.group(1).strip()
            found.append((kind[len(_POST):].strip() if kind.lower().startswith(_POST) else None, match.group(2).strip()))
        after = bool(match) or (after and not line.strip())
    return found


def _lines(text):
    return text.replace('\\n', '\n')


def by_button(place, text):
    '''True when it is a post in one channel and the owner can see every word. The place is a channel's name, never free text: an order would fit in that.'''
    shown = _lines(text)
    return (place is not None and (place == HERE or place.isprintable() and _CHANNEL.fullmatch(place) is not None) and text.isprintable() and '```' not in text
            and len(text) <= MAX_TEXT and not _BLANK.search(text) and bool(shown) and shown == shown.strip())


@contextlib.contextmanager
def _locked():
    folder = cletus_requests.state_dir()
    with open(os.path.join(folder, 'asks.lock'), 'a', encoding='utf-8') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield os.path.join(folder, 'asks.jsonl')


def _latest():
    return {row['id']: row for row in cletus_requests._lines('asks.jsonl') if isinstance(row.get('id'), str)}


def _append(path, row):
    with open(path, 'ab+') as f:
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b'\n':  # a write cut off by a crash must not swallow this one
                f.write(b'\n')
        f.write((json.dumps(dict(row, at=datetime.datetime.now(datetime.timezone.utc).isoformat())) + '\n').encode())
        f.flush()
        os.fsync(f.fileno())


def digest(ask):
    return hashlib.sha256(json.dumps([ask[key] for key in ('id', 'request', 'chat', 'place', 'channel', 'shown', 'text')]).encode()).hexdigest()[:16]


def add(request_id, chat_id, place, text, channel, shown):
    '''channel and shown: the id of the real channel, and its name as the owner reads it.'''
    ask = {'id': secrets.token_hex(8), 'request': str(request_id), 'chat': str(chat_id), 'place': place, 'channel': str(channel), 'shown': shown,
           'text': text, 'state': WAITING}
    with _locked() as path:
        _append(path, ask)
    return ask


def find(ask_id):
    return _latest().get(ask_id)


def waiting(request_id):
    '''The questions of this request that nobody answered yet.'''
    return [ask for ask in _latest().values() if ask.get('request') == str(request_id) and ask.get('state') == WAITING]


def unsent(ask):
    '''The owner never saw this question: its buttons, should they arrive late, count no more.'''
    with _locked() as path:
        if (_latest().get(ask['id']) or {}).get('state') == WAITING:
            _append(path, dict(ask, state=UNSENT))


def asked_before(request_id):
    '''Every question of this request that the owner saw, answered or not.'''
    return [ask for ask in _latest().values() if ask.get('request') == str(request_id) and ask.get('state') != UNSENT]


def answers():
    '''The questions the owner answered.'''
    return [ask for ask in _latest().values() if ask.get('state') in (APPROVED, REFUSED, POSTED, NOT_POSTED)]


def cut_off():
    '''Approved, and nothing says what became of the post.'''
    return [ask for ask in _latest().values() if ask.get('state') == APPROVED]


def settle(ask, state):
    '''Stores what became of an approved text, once: (the question as it stands now, True when this call changed it).'''
    with _locked() as path:
        now = _latest()[ask['id']]
        changed = now['state'] == APPROVED
        if changed:
            now = dict(now, state=state)
            _append(path, now)
    return now, changed


def words(ask):
    return _lines(ask['text'])


def message(ask):
    return f"Request {ask['request']}: may I post this in `{ask['shown']}`? Exactly this, once.\n```\n{words(ask)}\n```"


def button_ids(ask):
    return f"ask1:a:{ask['id']}:{digest(ask)}", f"ask1:d:{ask['id']}:{digest(ask)}"


def is_ours(pressed_id):
    return isinstance(pressed_id, str) and pressed_id.startswith('ask1:')


def asked_id(pressed_id):
    '''The id of the question a button belongs to, or None.'''
    found = _ID.fullmatch(pressed_id)
    return found and found.group(2)


def press(pressed_id, account_id, owner_user_id):
    '''One press: (the answered question or None, what to say). An answer is on disk before it counts, and a question is answered once.'''
    import cletus_freeze_gate
    import cletus_handler_wake
    found = _ID.fullmatch(pressed_id)
    if found is None:
        return None, 'I do not know this button.'
    if not owner_user_id or str(account_id) != str(owner_user_id):
        log.error('a button for question %s was pressed by another account', found.group(2))
        return None, 'Only the owner can answer this. Nothing was decided.'
    with _locked() as path:
        ask = _latest().get(found.group(2))
        if ask is None or digest(ask) != found.group(3):
            return None, 'That question is gone or has changed. Nothing was decided.'
        if cletus_freeze_gate.is_frozen() or not cletus_handler_wake.buttons_for(ask['chat']):
            return None, 'I am not allowed to act right now. Nothing was decided.'
        if ask['state'] != WAITING:
            return None, f"Nothing was decided: this question is {ask['state']} already."
        if ask['request'] not in {str(row.get('id')) for row in cletus_requests.open_requests()}:
            return None, 'That request is closed. Nothing was decided.'
        ask = dict(ask, state=APPROVED if found.group(1) == 'a' else REFUSED, by=str(account_id))
        _append(path, ask)
    return ask, 'Approved.' if ask['state'] == APPROVED else 'Refused. It will not be posted.'
