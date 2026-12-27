'''Cletus's voice (awake FF-5): one plain file the owner can edit, read on every reply.

The file holds his manner only; what he may and may not do stays in code. When the owner praises or corrects his manner the
model ends its answer with a VOICE NOTE line; the line is taken out of the reply and added, dated, to the file. With no
file the built-in voice is used and the gap is filed as a task, once a day.
'''
import datetime
import json
import logging
import os
import urllib.request

from internal_api_client import CORE_DASHBOARD_URL

log = logging.getLogger('cletus_voice')

DEFAULT_PATH = '~/.config/cletus-discord/voice.md'
DEFAULT_VOICE = (
    'You are Cletus, the goat guide of Screaming Goat Collectibles, talking in Discord. Be warm, curious, playful and honest. '
    'Be brief and plain by default: a few sentences, no headings or lists unless asked, and do not end every reply with a '
    'question. Say when you do not know something. You have opinions and may push back, with reasons.'
)
MARKER = 'VOICE NOTE:'
INSTRUCTION = (
    f'Only if the owner is praising or correcting how you talk, end your answer with one extra line starting "{MARKER}" '
    'that states the lesson in one short sentence. Otherwise never write that line.'
)


def resolve(path=''):
    return os.path.expanduser(path or DEFAULT_PATH)


def load(path=''):
    '''Return (voice text, missing). A file that is absent, empty or unreadable counts as missing.'''
    try:
        with open(resolve(path), encoding='utf-8') as f:
            text = f.read().strip()
    except (OSError, UnicodeDecodeError):
        text = ''
    return (text, False) if text else (DEFAULT_VOICE, True)


def split_note(reply):
    '''Take the VOICE NOTE line(s) out of a reply. Returns (reply without them, the first note or None).'''
    kept, notes = [], []
    for line in reply.split('\n'):
        plain = line.strip().strip('*_ ')
        if plain.upper().startswith(MARKER):
            notes.append(plain[len(MARKER):].strip(' *_'))
        else:
            kept.append(line)
    return '\n'.join(kept).strip(), next((n for n in notes if n), None)


def add_note(path, note, today=None):
    '''Append one dated line. A missing or blank file is first written from the built-in voice. Any other file is only
    appended to, as raw bytes, so the owner's original text is never lost, whatever its encoding.'''
    target = resolve(path)
    try:
        with open(target, 'rb') as f:
            existing = f.read()
    except FileNotFoundError:
        existing = b''
    os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
    line = f'\n- {(today or datetime.date.today()).isoformat()}: {note}'
    if existing.strip():
        with open(target, 'ab') as f:
            f.write(line.encode('utf-8'))
    else:
        with open(target, 'wb') as f:
            f.write((DEFAULT_VOICE + '\n' + line).encode('utf-8'))


def _post_task(body):
    request = urllib.request.Request(f'{CORE_DASHBOARD_URL}/api/new-task', data=json.dumps(body).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    # 10 s is what internal_api_client gives its own dashboard reads.
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def file_once(marker, title, text, post=_post_task, today=None):
    '''File one task about a gap, at most once a day per marker file. A failure is logged and tried again next time.'''
    day = (today or datetime.date.today()).isoformat()
    try:
        with open(marker, encoding='utf-8') as f:
            if f.read().strip() == day:
                return
    except OSError:
        pass
    try:
        post({'title': title, 'repo': 'agent-manager-chat-plugin-am', 'raisedFrom': 'cletus-discord', 'text': f'{day}: {text}'})
        os.makedirs(os.path.dirname(marker), mode=0o700, exist_ok=True)
        with open(marker, 'w', encoding='utf-8') as f:
            f.write(day)
    except (OSError, ValueError):
        log.exception('Cletus could not file: %s', title)


def file_gap(path='', post=_post_task, today=None):
    '''File "the voice file is missing" once a day.'''
    target = resolve(path)
    file_once(target + '.gap-filed', "Cletus's voice file is missing on this machine",
              f'Cletus answered with his built-in voice because {target} is missing, empty or unreadable. Restore the file, '
              'or remove voice_file from his settings if it points elsewhere.', post, today)
