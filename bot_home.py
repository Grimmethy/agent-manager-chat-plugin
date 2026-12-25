'''Each bot's settings record: its folders, token file, owner and channels.

Cletus's record is built from the paths he uses today: the [discord] table of ~/.config/cletus-discord/config.toml (or CLETUS_DISCORD_CONFIG), plus the fixed folders in cletus_voice, cletus_pools, cletus_freeze and cletus_requests. Every other bot has one file, <bots root>/<name>/bot.toml. A path setting that is left out defaults to a folder under <bots root>/<name>/.

Rules: settings live outside the repo. The token is read from a KEY=value file and never appears in an error, a status or a return value. A bot name must match NAME_RE before any path is built. No bot folder may equal or sit inside another bot's folder: load() checks every pair of bots, not only against Cletus. A bot with a bad setting stays off, and its status says why.
'''
import os
import re
import threading
import tomllib
from dataclasses import dataclass

import cletus_discord_config as cdc

NAME_RE = re.compile(r'[a-z0-9][a-z0-9-]*')
CLETUS = 'cletus'
BOTS_ROOT = '~/.config/agent-manager-bots'
TOKEN_KEY = 'DISCORD_BOT_TOKEN'
REQUIRED = ('token_file', 'owner_user_id', 'channel_id')

# Cletus's fixed paths, copied from the modules that use them.
CLETUS_CONFIG_ENV = 'CLETUS_DISCORD_CONFIG'
CLETUS_CONFIG_PATH = '~/.config/cletus-discord/config.toml'
CLETUS_CONFIG_DIR = '~/.config/cletus-discord'
CLETUS_STATE_DIR = '~/.local/state/cletus-discord'
CLETUS_VOICE_FILE = '~/.config/cletus-discord/voice.md'
CLETUS_POOLS_DIR = '~/.config/cletus-discord/pools'
CLETUS_FREEZE_ENV = 'CLETUS_FREEZE_CONFIG'
CLETUS_FREEZE_CONFIG = '~/.config/cletus-discord/freeze.toml'
CLETUS_REQUEST_DIR = '~/.local/state/chat-handler'

_lock = threading.Lock()
_status = {}


class BotHomeError(cdc.ConfigError):
    '''A setting is missing or a folder overlaps. The message names it and never carries a token value.'''

    def __init__(self, message, other=None):
        super().__init__(message)
        self.other = other


@dataclass(frozen=True)
class BotHome:
    name: str
    config_folder: str
    state_folder: str
    token_file: str
    owner_id: str
    channel_ids: tuple
    voice_file: str
    notes_folder: str
    pages: tuple
    freeze_file: str
    request_folder: str

    def folders(self):
        '''Every folder or file this bot writes to, for the overlap check. The token file is read, not written, so it is left out.'''
        paths = (self.config_folder, self.state_folder, self.notes_folder, self.request_folder,
                 self.voice_file, self.freeze_file, *self.pages)
        return [p for p in paths if p]


def _real(path):
    return os.path.realpath(os.path.expanduser(path))


def _text(section, key):
    return str(section.get(key) or '').strip()


def _abs_setting(value, key, where):
    expanded = os.path.expanduser(value)
    if not os.path.isabs(expanded):
        raise BotHomeError(f'{key} in {where} must be an absolute path')
    return os.path.realpath(expanded)


def _read_toml(path, label):
    if not os.path.isfile(path):
        raise BotHomeError(f'{label} is missing: {path}')
    try:
        with open(path, 'rb') as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise BotHomeError(f'{label} is not valid TOML: {path}') from None


def _check_token(path, key):
    '''Confirm the token file can be read and has the key. The value itself is never returned or quoted.'''
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raise BotHomeError(f'token_file cannot be read: {path}') from None
    for line in lines:
        name, sep, value = line.strip().partition('=')
        if sep and name.strip() == key and value.strip().strip('"\''):
            return
    raise BotHomeError(f'token_file has no {key} value: {path}')


def _cletus_freeze_file():
    path = _real(os.environ.get(CLETUS_FREEZE_ENV) or CLETUS_FREEZE_CONFIG)
    try:
        with open(path, 'rb') as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return ''
    state = _text(data, 'state_path')
    return _real(state) if state else ''


def _cletus_folders(section, config_dir):
    state = _real(_text(section, 'state_dir') or CLETUS_STATE_DIR)
    transcripts = _real(_text(section, 'transcript_dir') or os.path.join(state, 'transcripts'))
    return {
        'config_folder': _real(config_dir),
        'state_folder': state,
        'notes_folder': transcripts,
        'request_folder': _real(os.environ.get('CHAT_HANDLER_STATE') or CLETUS_REQUEST_DIR),
        'voice_file': _real(CLETUS_VOICE_FILE),
        'freeze_file': _cletus_freeze_file(),
        'pages': (_real(CLETUS_POOLS_DIR),),
    }


def _bot_folders(section, where, config_dir):
    def pick(key, default):
        value = _text(section, key)
        return _abs_setting(value, key, where) if value else default

    config = pick('config_folder', _real(config_dir))
    pages = section.get('pages') or []
    if not isinstance(pages, list) or not all(isinstance(p, str) and p.strip() for p in pages):
        raise BotHomeError(f'pages in {where} must be a list of folder paths')
    return {
        'config_folder': config,
        'state_folder': pick('state_folder', os.path.join(config, 'state')),
        'notes_folder': pick('notes_folder', os.path.join(config, 'notes')),
        'request_folder': pick('request_folder', os.path.join(config, 'requests')),
        'voice_file': pick('voice_file', ''),
        'freeze_file': pick('freeze_file', ''),
        'pages': tuple(_abs_setting(p.strip(), 'pages', where) for p in pages),
    }


def _build(name, section, where, folders):
    missing = [k for k in REQUIRED if not _text(section, k)]
    if missing:
        raise BotHomeError(f"missing from {where}: {', '.join(missing)}")
    owner = _text(section, 'owner_user_id')
    channel = _text(section, 'channel_id')
    extra = section.get('extra_channel_ids') or []
    if not owner.isdigit():
        raise BotHomeError(f'owner_user_id in {where} must be the numeric Discord id')
    if not channel.isdigit() or not isinstance(extra, list) or not all(str(c).strip().isdigit() for c in extra):
        raise BotHomeError(f'channel_id and extra_channel_ids in {where} must be numeric Discord channel ids')
    token_file = _abs_setting(_text(section, 'token_file'), 'token_file', where)
    _check_token(token_file, _text(section, 'token_key') or TOKEN_KEY)
    return BotHome(name=name, owner_id=owner, token_file=token_file,
                   channel_ids=(channel, *(str(c).strip() for c in extra)), **folders)


def _read_record(name, root, cletus_config):
    if name == CLETUS:
        path = _real(cletus_config or os.environ.get(CLETUS_CONFIG_ENV) or CLETUS_CONFIG_PATH)
        data = _read_toml(path, 'config file')
        section = data.get('discord')
        if not isinstance(section, dict):
            raise BotHomeError(f'config file has no [discord] table: {path}')
        return _build(name, section, path, _cletus_folders(section, os.path.dirname(path)))
    bot_file = os.path.join(root, name, 'bot.toml')
    data = _read_toml(bot_file, 'bot settings file')
    return _build(name, data, bot_file, _bot_folders(data, bot_file, os.path.join(root, name)))


def _other_names(name, root):
    names = [] if name == CLETUS else [CLETUS]
    if os.path.isdir(root):
        for entry in sorted(os.listdir(root)):
            if entry not in (name, CLETUS) and NAME_RE.fullmatch(entry) and os.path.isfile(os.path.join(root, entry, 'bot.toml')):
                names.append(entry)
    return names


def _within(path, base):
    return os.path.commonpath([path, base]) == base


def _overlap(mine, theirs):
    for a in mine:
        for b in theirs:
            if _within(a, b) or _within(b, a):
                return a, b
    return None


def load(name, root=None, cletus_config=None):
    '''Return one bot's BotHome. Raises BotHomeError (a ConfigError) for a bad name, a missing setting or a folder overlap.'''
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise BotHomeError(f'bot name is not allowed: {name!r}')
    root = _real(root or BOTS_ROOT)
    home = _read_record(name, root, cletus_config)
    for other in _other_names(name, root):
        try:
            theirs = _read_record(other, root, cletus_config)
        except BotHomeError:
            continue
        pair = _overlap(home.folders(), theirs.folders())
        if pair:
            raise BotHomeError(f'{name} and {other} share a folder: {pair[0]} overlaps {pair[1]}', other=other)
    return home


def set_bot_status(name, state, reason=''):
    with _lock:
        _status[name] = {'name': name, 'state': state, 'reason': reason}


def bot_statuses():
    with _lock:
        return [dict(_status[n]) for n in sorted(_status)]


def start(name, root=None, cletus_config=None):
    '''Load one bot. On failure it stays off and its status carries the reason. An overlap also turns the other bot off.'''
    try:
        home = load(name, root, cletus_config)
    except BotHomeError as exc:
        set_bot_status(name, 'off', str(exc))
        if exc.other:
            set_bot_status(exc.other, 'off', f'shares a folder with {name}')
        return None
    set_bot_status(name, 'ready')
    return home
