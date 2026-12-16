'''Freeze state for Cletus: one state file, written only by this module.

is_frozen() and get_state() re-read the state file on every call (no cache), so a freeze written by one process holds for
the next call in any other process, including after a restart. freeze() and release() replace the file atomically.
release() only accepts the configured owner. Settings come from a TOML file outside the repo (CLETUS_FREEZE_CONFIG,
default ~/.config/cletus-discord/freeze.toml) with the top-level keys state_path and owner_user_id.
'''
import datetime
import json
import logging
import os
import tempfile
import tomllib

log = logging.getLogger(__name__)

CONFIG_ENV = 'CLETUS_FREEZE_CONFIG'
CONFIG_PATH = '~/.config/cletus-discord/freeze.toml'
UNREADABLE = 'state unreadable'


class FreezeError(RuntimeError):
    '''A freeze or release was refused. The message says why and never carries the owner ID.'''


_alert_callback = None


def set_alert_callback(fn):
    '''fn(reason, timestamp, message_id) is called when the state file cannot be read. Default: log only.'''
    global _alert_callback
    _alert_callback = fn


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def _load_config():
    '''Read the settings on every call, so a changed config takes effect without a restart.'''
    path = os.path.expanduser(os.environ.get(CONFIG_ENV) or CONFIG_PATH)
    try:
        with open(path, 'rb') as f:
            section = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        log.error('freeze config cannot be read: %s', path)
        section = {}
    state = str(section.get('state_path') or '').strip()
    owner = str(section.get('owner_user_id') or '').strip()
    return {'state_path': os.path.expanduser(state) if state else None, 'owner_id': owner or None}


def _require_owner(cfg):
    if cfg['owner_id'] is None:
        log.error('owner_user_id is not configured; freeze and release are refused')
        raise FreezeError('owner_user_id is not configured')
    if cfg['state_path'] is None:
        log.error('state_path is not configured; freeze and release are refused')
        raise FreezeError('state_path is not configured')


def _report_unreadable():
    '''Fail closed: an unreadable state counts as frozen, and the alert is sent once per read.'''
    timestamp = _now()
    log.error('freeze state is unreadable; treating Cletus as frozen')
    if _alert_callback is not None:
        try:
            _alert_callback(UNREADABLE, timestamp, None)
        except Exception:
            log.exception('freeze alert callback failed; the freeze still holds')
    return {'frozen': True, 'reason': UNREADABLE, 'timestamp': timestamp, 'message_id': None}


def _read():
    cfg = _load_config()
    if cfg['state_path'] is None:
        return _report_unreadable()
    try:
        with open(cfg['state_path'], encoding='utf-8') as f:
            text = f.read()
    except FileNotFoundError:
        return {'frozen': False, 'reason': None, 'timestamp': None, 'message_id': None}
    except (OSError, UnicodeDecodeError):
        return _report_unreadable()
    try:
        state = json.loads(text)
        if not isinstance(state, dict) or not isinstance(state.get('frozen'), bool):
            raise ValueError('state file has no boolean frozen field')
    except ValueError:
        return _report_unreadable()
    return {'frozen': state['frozen'], 'reason': state.get('reason'),
            'timestamp': state.get('timestamp'), 'message_id': state.get('message_id')}


def is_frozen():
    return _read()['frozen']


def get_state():
    return _read()


def _write(path, state):
    '''Write a temp file in the same folder, flush it to disk, then replace the state file in one step.'''
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.freeze-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(state, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def freeze(reason, message_id=None):
    cfg = _load_config()
    _require_owner(cfg)
    _write(cfg['state_path'], {'frozen': True, 'reason': str(reason), 'timestamp': _now(),
                               'message_id': None if message_id is None else str(message_id)})


def release(actor_id):
    cfg = _load_config()
    _require_owner(cfg)
    if str(actor_id) != cfg['owner_id']:
        log.warning('release refused: the actor is not the owner')
        raise FreezeError('only the owner can release a freeze')
    _write(cfg['state_path'], {'frozen': False, 'reason': None, 'timestamp': _now(), 'message_id': None})
