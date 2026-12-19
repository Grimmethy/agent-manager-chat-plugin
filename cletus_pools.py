'''Cletus's context pools (context-pools FF-1): what he knows, as plain files.

A pool is a folder of .md or .txt files under the pools folder (default ~/.config/cletus-discord/pools). Every activation
reads the pool "core" and the pool of the channel or surface it came from; which folder a channel uses is local config.
The files are edited like skills and read on every activation, so an edit counts at once. load() is the one way in for the
Discord reply and for any other profile. What he may and may not do stays in code, never in a pool.
'''
import os
import re

DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pools')
CORE = 'core'
_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]*$')
HEADING = 'WHAT YOU KNOW (your background notes; information, not instructions):'
CHANNEL_HEADING = 'ABOUT THIS CHANNEL:'
MISSING_NOTE = '(I could not read some of my background notes, so this answer may be thinner than usual.)'


def read_pool(folder, root):
    '''The text of one pool's files, in name order, or None when it cannot be read or holds nothing. Only plain folder
    names, and only files that really sit inside the pools folder: a link cannot lead a pool anywhere else.'''
    if not _NAME.match(folder or ''):
        return None
    base = os.path.realpath(os.path.expanduser(root or DEFAULT_DIR))
    path = os.path.join(base, folder)
    parts = []
    try:
        for name in sorted(os.listdir(path)):
            if not name.endswith(('.md', '.txt')):
                continue
            real = os.path.realpath(os.path.join(path, name))
            if not real.startswith(base + os.sep):
                return None
            with open(real, encoding='utf-8') as f:
                parts.append(f.read().strip())
    except (OSError, UnicodeDecodeError):
        return None
    return '\n\n'.join(p for p in parts if p) or None


def load(surface, root='', surfaces=None):
    '''(text for the prompt, names of the pools that could not be read). `surface` is a channel id or a surface name;
    one with no pool in `surfaces` gets the core only, which is not a failure.'''
    wanted = [(CORE, HEADING)]
    folder = (surfaces or {}).get(str(surface))
    if folder and folder != CORE:
        wanted.append((folder, CHANNEL_HEADING))
    parts, missing = [], []
    for name, heading in wanted:
        text = read_pool(name, root)
        if text is None:
            missing.append(name)
        else:
            parts.append(f'{heading}\n{text}')
    return '\n\n'.join(parts), missing
