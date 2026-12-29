'''This machine's Discord settings for Cletus, and the connection status the plugin page shows.

The settings live outside the repo (default ~/.config/cletus-discord/config.toml, or CLETUS_DISCORD_CONFIG); see
cletus-discord.example.toml. The bot token is read from a KEY=value file named by token_file, so a token another tool
already saved can be reused. No error message or status ever contains the token.
'''
import datetime
import os
import threading
import tomllib

CONFIG_PATH = '~/.config/cletus-discord/config.toml'
DEFAULT_TOKEN_KEY = 'DISCORD_BOT_TOKEN'
DEFAULT_STATE_DIR = '~/.local/state/cletus-discord'
REQUIRED = ('channel_id', 'owner_user_id', 'token_file')
ACK_WINDOW_DEFAULT = 10
RESTART_MIN_DEFAULT = 5
RESTART_MAX_DEFAULT = 300

_lock = threading.Lock()
_status = {'state': 'off', 'detail': 'not started', 'since': None}


class ConfigError(RuntimeError):
    '''A setting is missing or unusable. The message names it.'''


def set_status(state, detail=''):
    '''state is one of off, connecting, connected, disconnected, error.'''
    with _lock:
        _status.update(state=state, detail=detail, since=datetime.datetime.now(datetime.timezone.utc).isoformat())


def get_status():
    with _lock:
        return dict(_status)


def _read_token(path, key):
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raise ConfigError(f'token_file cannot be read: {path}') from None
    for line in lines:
        name, sep, value = line.strip().partition('=')
        if sep and name.strip() == key:
            value = value.strip().strip('"\'')
            if value:
                return value
    raise ConfigError(f'token_file has no {key} value: {path}')


def ack_window_seconds(path=None):
    '''Seconds an owner answer may take before a busy-lane acknowledgement is posted: ack_window_seconds in [discord], default 10.
    Falls back to the default when the settings cannot be read.'''
    try:
        return load(path)['ack_window_seconds']
    except ConfigError:
        return ACK_WINDOW_DEFAULT


def owner_best_model_on(path=None):
    '''Whether the owner's answers use the best model that can answer now: owner_best_model in [discord], default true.
    Falls back to true when the settings cannot be read.'''
    try:
        return load(path)['owner_best_model']
    except ConfigError:
        return True


def restart_backoff(path=None):
    '''(min, max) seconds to wait between restart attempts after a failed start: restart_min_seconds and restart_max_seconds in [discord], defaults 5 and 300. Falls back to the defaults when the settings cannot be read.'''
    try:
        config = load(path)
    except ConfigError:
        return RESTART_MIN_DEFAULT, RESTART_MAX_DEFAULT
    return config['restart_min_seconds'], config['restart_max_seconds']


def get_transcript_dir(path=None):
    '''Directory where Cletus keeps its transcripts: transcript_dir in [discord], default <state_dir>/transcripts.'''
    return load(path)['transcript_dir']


def load(path=None):
    '''Return channel_id, owner_user_id, token, opt_in_role_id, voice_file, history_chars, extra_channel_ids, pools_dir, channel_pools, book, transcript_dir, and the greeting settings (welcome_channel_id, start_channel_id, greeting_text; all empty when unset), and owner_best_model (default true: whether the owner's answers use the best model). transcript_dir is the transcript_dir key in [discord], or <state_dir>/transcripts, where state_dir defaults to ~/.local/state/cletus-discord. Raises ConfigError naming what is wrong.'''
    p = os.path.expanduser(path or os.environ.get('CLETUS_DISCORD_CONFIG') or CONFIG_PATH)
    if not os.path.isfile(p):
        raise ConfigError(f'config file is missing: {p}')
    try:
        with open(p, 'rb') as f:
            data = tomllib.load(f)
            section, pools = data.get('discord', {}), data.get('pools', {})
            book = data.get('characters', {})
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise ConfigError(f'config file is not valid TOML: {p}') from None
    if not isinstance(section, dict):
        raise ConfigError(f'config file has no [discord] table: {p}')
    missing = [name for name in REQUIRED if not str(section.get(name) or '').strip()]
    if missing:
        raise ConfigError(f"missing from [discord] in {p}: {', '.join(missing)}")
    ids = {}
    for name in ('channel_id', 'owner_user_id', 'opt_in_role_id', 'welcome_channel_id', 'start_channel_id'):
        value = str(section.get(name) or '').strip()
        if value and not value.isdigit():
            raise ConfigError(f'{name} in {p} must be the numeric Discord id')
        ids[name] = value
    extra = section.get('extra_channel_ids') or []
    if not isinstance(extra, list) or not all(str(c).strip().isdigit() for c in extra):
        raise ConfigError(f'extra_channel_ids in {p} must be a list of numeric Discord channel ids')
    history = str(section.get('history_chars') or '').strip()
    if history and not history.isdigit():
        raise ConfigError(f'history_chars in {p} must be a whole number of characters')
    if not isinstance(pools, dict) or not all(isinstance(v, str) for v in pools.values()):
        raise ConfigError(f'[pools] in {p} must map a channel id to a pool folder name')
    if book and not (isinstance(book, dict) and isinstance(book.get('url'), str) and book['url'].startswith(('http://', 'https://'))
                     and all(isinstance(book.get(k, []), list) and all(isinstance(v, str) for v in book.get(k, []))
                             for k in ('projects', 'slugs'))):
        raise ConfigError(f'[characters] in {p} needs a url, and projects and slugs as lists of names')
    greeting = str(section.get('greeting_text') or '')
    if greeting and not ('{member}' in greeting and '{start}' in greeting):
        raise ConfigError(f'greeting_text in {p} must contain {{member}} and {{start}}')
    owner_best = section.get('owner_best_model', True)
    if not isinstance(owner_best, bool):
        raise ConfigError(f'owner_best_model in {p} must be true or false')
    ack = section.get('ack_window_seconds')
    if ack is None:
        ack_window = ACK_WINDOW_DEFAULT
    elif isinstance(ack, bool) or not isinstance(ack, (int, float)) or ack < 0:
        raise ConfigError(f'ack_window_seconds in {p} must be a number of seconds, 0 or more')
    else:
        ack_window = ack
    restart_min = section.get('restart_min_seconds', RESTART_MIN_DEFAULT)
    restart_max = section.get('restart_max_seconds', RESTART_MAX_DEFAULT)
    for key, value in (('restart_min_seconds', restart_min), ('restart_max_seconds', restart_max)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ConfigError(f'{key} in {p} must be a number of seconds, 0 or more')
    if restart_min > restart_max:
        raise ConfigError(f'restart_min_seconds in {p} must not be more than restart_max_seconds')
    token = _read_token(os.path.expanduser(str(section['token_file'])), str(section.get('token_key') or DEFAULT_TOKEN_KEY))
    state_dir = os.path.expanduser(str(section.get('state_dir') or DEFAULT_STATE_DIR))
    transcript_dir = os.path.expanduser(str(section.get('transcript_dir') or os.path.join(state_dir, 'transcripts')))
    return {**ids, 'token': token, 'voice_file': os.path.expanduser(str(section.get('voice_file') or '')),
            'transcript_dir': transcript_dir,
            'outcome_ledger_path': os.path.expanduser(str(section.get('outcome_ledger_path') or os.path.join(state_dir, 'outcome-ledger.jsonl'))),
            'history_chars': int(history) if history else None,
            'extra_channel_ids': [str(c).strip() for c in extra],
            'pools_dir': os.path.expanduser(str(section.get('pools_dir') or '')), 'channel_pools': dict(pools),
            'book': dict(book) or None, 'greeting_text': greeting, 'ack_window_seconds': ack_window, 'restart_min_seconds': restart_min, 'restart_max_seconds': restart_max, 'owner_best_model': owner_best}
