'''What is new for a chat whose rounds rest: an item was put on the critical list or left it, or an item of a critical feature was ticked as done, or
somebody left a note.

chat_rounds asks here before it lets the rounds rest, and puts what is new into the round message, so finished work starts the next round
without a person in between. A change of a job list (folder `ready-jobs`, which chat_rounds hands out) asks for a round in the same way,
but is not news. These facts are read from files that others keep: the critical list of agent-manager, the checklists of
Feature Forge, and the notes: one `<name>.md` file per event in the folder `news` beside the hand-over queue (a build that waits for its reader,
a reading that is finished), of which the first line is told. A note is information for the chat, never an approval. A watch on their folders asks for a round when one of them changes; there is no timer.

What a chat was told is kept per chat beside the hand-over queue, and only once its round ended well: a round that was taken back, stopped or
failed uses up nothing. The first look at a chat notes the state as told, so switching this on does not report the past.
'''
import ctypes
import json
import logging
import os
import re
import struct

import chat_handoff
import config
import question_link

CRITICAL, CHECKLIST, TOLD = 'critical-state.json', 'checklist.md', 'news.json'
_TICKED = re.compile(r'^- \[[xX]\] (FF-\d+)\b', re.M)
LEFT = ' left'
NOTE = 'note '
_NOTE_FILE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.md')
_JOB_FILE = re.compile(r'chat-[A-Za-z0-9-]{1,200}\.json')
_CHANGED = 0x8 | 0x80  # closed after a write, moved here
_GONE = 0x400 | 0x800 | 0x4000 | 0x8000  # deleted, moved away, too many changes to list, no longer watched
log = logging.getLogger(__name__)


def _critical_dir():
    return os.environ.get('AGENT_MANAGER_CRITICAL_STATE_DIR', '').strip() or os.path.join(config.CORE_REPO_ROOT, 'instances')  # as critical-state.js


def _critical():
    '''The ids on the critical list, or None when it cannot be read.'''
    try:
        with open(os.path.join(_critical_dir(), CRITICAL), encoding='utf-8') as f:
            stored = json.load(f)
        return [str(item['id']) for item in stored.get('items', []) if re.fullmatch(r'[a-z0-9-]{1,250}', str(item['id']))]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def notes_folder():
    folder = os.path.join(chat_handoff._folder(), 'news')
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def jobs_folder():
    folder = os.path.join(chat_handoff._folder(), 'ready-jobs')
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def _note_line(name):
    '''The first line of a note as one short line, '' when it cannot be read.'''
    try:
        with open(os.path.join(notes_folder(), name), encoding='utf-8', errors='replace') as f:
            return ' '.join(f.readline(2000).split())[:300]
    except OSError:
        return ''


def current():
    '''Every fact that can be news, as `<id>` for a critical item, `<id> FF-n` for a ticked one and `note <file>` for a note; None when the list cannot be read.'''
    ids = _critical()
    if ids is None:
        return None
    facts = set(ids)
    try:
        facts.update(NOTE + name for name in os.listdir(notes_folder()) if _NOTE_FILE.fullmatch(name) and _note_line(name))
    except OSError as exc:
        log.error('the notes cannot be read: %s', exc)
    for one in ids:
        try:
            with open(os.path.join(config.FEATURES_DIR, one, CHECKLIST), encoding='utf-8') as f:
                facts.update(f'{one} {item}' for item in _TICKED.findall(f.read()))
        except (OSError, ValueError):
            continue  # a task has no checklist, and a file that is being written is seen at its next change
    return facts


def _stored(folder):
    '''{told: {chat: facts}, carried: {id of a round on its way: the facts in its message}}'''
    try:
        with open(os.path.join(folder, TOLD), encoding='utf-8') as f:
            stored = json.load(f)
    except (OSError, ValueError):
        stored = {}
    return {part: (stored.get(part) if isinstance(stored, dict) and isinstance(stored.get(part), dict) else {}) for part in ('told', 'carried')}


def _store(folder, stored):
    part = os.path.join(folder, TOLD + '.tmp')
    with open(part, 'w', encoding='utf-8') as f:
        json.dump(stored, f)
    os.replace(part, os.path.join(folder, TOLD))


def fresh(folder, chat):
    '''What this chat was not told yet, sorted. The caller holds the lock of the hand-over queue.'''
    now = current()
    if now is None:
        return []
    stored = _stored(folder)
    told = stored['told'].get(chat)
    if not isinstance(told, list):
        stored['told'][chat] = sorted(now)
        _store(folder, stored)
        return []
    gone = {fact for fact in told if ' ' not in fact} - now
    return sorted(now - set(told)) + sorted(one + LEFT for one in gone)


def carry(folder, round_id, facts):
    '''Notes which facts the message of this round holds. The caller holds the lock of the hand-over queue.'''
    stored = _stored(folder)
    stored['carried'][round_id] = facts
    _store(folder, stored)


def settle(folder, chat, round_id, done):
    '''The round ended: what it carried is told now, or still new when it did not end well. The caller holds the lock.'''
    stored = _stored(folder)
    facts = stored['carried'].pop(round_id, [])
    if done:
        gone = {fact.removesuffix(LEFT) for fact in facts if fact.endswith(LEFT)}
        kept = {fact for fact in stored['told'].get(chat) or [] if fact.split()[0] not in gone}
        stored['told'][chat] = sorted(kept | {fact for fact in facts if not fact.endswith(LEFT)})
    _store(folder, stored)


def text_for(facts):
    '''The lines for the round message. The items of a feature that is itself new are not listed one by one.'''
    new = {fact for fact in facts if ' ' not in fact}
    lines = [f'- now on the critical list: {one}' for one in sorted(new)]
    lines += [f'- no longer on the critical list: {fact.removesuffix(LEFT)}' for fact in facts if fact.endswith(LEFT)]
    lines += [f'- done: {fact.split()[1]} of {fact.split()[0]}' for fact in facts if ' FF-' in fact and fact.split()[0] not in new]
    lines += [f'- {_note_line(fact.removeprefix(NOTE))}' for fact in facts if fact.startswith(NOTE)]
    return '\n\nNew since your last round:\n' + '\n'.join(lines) if lines else ''


def _folders():
    try:
        notes = [notes_folder()]
    except OSError as exc:
        log.error('the notes cannot be watched: %s', exc)
        notes = []
    try:
        notes.append(jobs_folder())
    except OSError as exc:
        log.error('the job lists cannot be watched: %s', exc)
    return [_critical_dir()] + notes + [os.path.join(config.FEATURES_DIR, one) for one in _critical() or []]


def _open_watch(folders):
    libc = ctypes.CDLL(None, use_errno=True)
    watch = libc.inotify_init()
    if watch < 0:
        raise OSError(ctypes.get_errno(), 'inotify_init failed')
    for at, folder in enumerate(folders):
        if libc.inotify_add_watch(watch, folder.encode(), _CHANGED | 0x400 | 0x800) < 0 and at == 0:
            number = ctypes.get_errno()
            os.close(watch)
            raise OSError(number, 'the folder of the critical list cannot be watched')
    return watch


def _read(events):
    '''(whether a file that matters changed, whether the watch must be opened anew)'''
    at, changed, gone = 0, False, False
    while at < len(events):
        _, mask, _, length = struct.unpack_from('iIII', events, at)
        name = events[at + 16:at + 16 + length].rstrip(b'\0').decode('utf-8', 'replace')
        changed, gone = changed or name in (CRITICAL, CHECKLIST) or bool(_NOTE_FILE.fullmatch(name) or _JOB_FILE.fullmatch(name)), gone or bool(mask & _GONE)
        at += 16 + length
    return changed, gone


def _follow(watch, folders, tell_rounds):
    try:
        while True:
            tell_rounds()
            changed = gone = False
            while not (changed or gone):
                changed, gone = _read(os.read(watch, 65536))
            now = _folders()
            if gone or now != folders:
                newer = _open_watch(now)
                os.close(watch)
                watch, folders = newer, now
    except OSError as exc:
        log.error('the watch on finished work ended: %s', exc)
    finally:
        os.close(watch)


def start(tell_rounds):
    '''Called once when the service starts. Calls tell_rounds now and after each change. Returns whether the watch runs; never raises.'''
    try:
        folders = _folders()
        watch = _open_watch(folders)
    except OSError as exc:
        log.error('finished work will start no round: %s', exc)
        return False
    try:
        question_link.start_thread(_follow, watch, folders, tell_rounds)
    except RuntimeError as exc:  # no thread can be started
        os.close(watch)
        log.error('finished work will start no round: %s', exc)
        return False
    return True
