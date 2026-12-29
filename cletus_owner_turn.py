'''What the owner asks for in Discord runs at once as a turn of a lasting chat that has tools: one for direct messages and one for
server channels, so that nothing said in private is in the memory of the chat that answers in public.

cletus_reply's handler calls this after all its gates, and only when acts_on(). Each is an ordinary chat of this plugin: its
Edits switch, profession and limits are its own and nothing here changes them. A new one starts with Edits off, so it can look things up.
'''
import fcntl
import json
import os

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
       'keys, client names or other private details. Say plainly what you did, and what you could not do.)')


def acts_on(env=None):
    '''True only when the owner switched it on (CLETUS_OWNER_ACTS is 1, true, on or yes).'''
    return str((os.environ if env is None else env).get(SWITCH, '')).strip().lower() in ('1', 'true', 'on', 'yes')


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
