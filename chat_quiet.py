'''Restart at a quiet moment (POST /api/chat/restart-when-quiet, asked by the dashboard's plugin restart button).

While a restart waits, nothing starts by itself: hand-overs, rounds, kept messages and automatic replies to answers stay
where they are on disk. The owner's own typed message still runs. When the last running piece ends, this asks the
dashboard to restart the plugin. The hold lives in memory only, so it ends with the process; when the restart is refused
or fails, or is cancelled, the hold is lifted here and everything that waited is started.
'''
import logging
import threading
import time

_lock = threading.Lock()
_state = {'held': False, 'since': None, 'asking': False, 'storage': None, 'error': ''}
RESTART_PATH = '/api/plugins/agent-manager-chat-plugin/restart?now=true'
log = logging.getLogger(__name__)


def held():
    return _state['held']


def working():
    '''What still runs: the chats with a turn, and the pieces marked as being sent.'''
    import chat_handoff
    import chat_sessions
    import chat_waiting
    import question_link
    with chat_sessions._busy_lock:
        chats = set(chat_sessions._busy_sessions)
    with question_link._lock:
        chats |= set(question_link._delivering)
    with chat_handoff._locked() as folder:
        chats |= {str(r.get('to_chat')) for r in chat_handoff._latest(chat_handoff._rows(folder)).values()
                  if r.get('state') == chat_handoff.SENDING}
    if _state['storage'] is not None:
        chats |= chat_waiting.sending(_state['storage'])
    return sorted(chats)


def status():
    return {'waiting': _state['held'], 'since': _state['since'], 'working': working() if _state['held'] else [],
            'error': _state['error']}


def hold(storage_dir):
    with _lock:
        if not _state['held']:
            _state.update(held=True, since=time.time(), asking=False, error='')
        _state['storage'] = storage_dir
    check()
    return status()


def release():
    '''Lifts the hold and starts what waited. Safe to call when nothing is held.'''
    with _lock:
        was, _state['held'], _state['asking'] = _state['held'], False, False
    storage_dir = _state['storage']
    if not was or storage_dir is None:
        return
    import chat_rounds
    import chat_sessions
    import chat_waiting
    import handoff_turns
    import question_link
    for chat in list(chat_sessions._read_sessions(storage_dir)):
        chat_waiting.start_send(storage_dir, chat)
        question_link.start_thread(handoff_turns._drain_chat, storage_dir, chat)
        question_link.start_thread(question_link.deliver, storage_dir, chat)
    question_link.start_thread(chat_rounds.check_safely, storage_dir)


def check(*_):
    '''Called whenever something ends. Asks for the restart once, when a restart waits and nothing runs any more.'''
    with _lock:
        if not _state['held'] or _state['asking'] or working():
            return
        _state['asking'] = True
    threading.Thread(target=_restart, daemon=True, name='chat-quiet-restart').start()


def _ask_dashboard():
    import requests

    import internal_api_client
    requests.post(internal_api_client.CORE_DASHBOARD_URL + RESTART_PATH, headers=internal_api_client._headers(),
                  timeout=90).raise_for_status()


def _restart():
    try:
        _ask_dashboard()  # a restart that works ends this process while the call is open
        why = 'the dashboard answered but this process was not restarted'
    except Exception as exc:  # noqa: BLE001 -- whatever went wrong, the hold must not stay
        why = f'{type(exc).__name__}: {exc}'
    log.error('the restart at a quiet moment did not happen: %s', why)
    _state['error'] = why
    release()
