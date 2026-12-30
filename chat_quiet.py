'''Restart at a quiet moment (POST /api/chat/restart-when-quiet, asked by the dashboard's plugin restart button).

A waiting restart takes the first moment nothing runs. Only after HOLD_AFTER_SECONDS without one does it hold what would
start: hand-overs, rounds, kept messages and automatic replies to answers then stay where they are on disk, and a message
the owner types is kept and sent after. When the last running piece ends, this asks
the dashboard to restart the plugin, with a token. Right before it stops the process the dashboard gives the token back
(confirm): only when the wait was not given up and still nothing runs does it get a yes, and from then on no turn starts.
The hold lives in memory only, so it ends with the process; when the restart is refused or fails, or is given up, the hold
is lifted here and everything that waited is started.
'''
import logging
import threading
import time
import uuid

# 2026-12-30: holding from the first second kept a hand-over waiting 23 minutes behind one long reply. A reply's end cannot be foreseen, so the
# restart first waits without holding; of the busy moments of two days, 81% reached a quiet one within 30 minutes.
HOLD_AFTER_SECONDS = 30 * 60
_lock = threading.Lock()
_state = {'held': False, 'since': None, 'asking': False, 'storage': None, 'error': '', 'token': None, 'committed': False}
RESTART_PATH = '/api/plugins/agent-manager-chat-plugin/restart?quiet_token='
log = logging.getLogger(__name__)


def held():
    '''True when a restart has waited so long that nothing new may start.'''
    since = _state['since']
    return _state['held'] and since is not None and time.time() - since >= HOLD_AFTER_SECONDS


def committed():
    '''The dashboard was told yes and is stopping this process: no turn may start.'''
    return _state['committed']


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
            _state.update(held=True, since=time.time(), asking=False, error='', token=uuid.uuid4().hex, committed=False)
        _state['storage'] = storage_dir
    check()
    return status()


def confirm(token):
    '''The dashboard is about to stop this process. 'go', 'busy' (something runs, keep waiting) or 'unknown' (given up, or not ours).'''
    import chat_sessions
    with _lock:
        if not _state['held'] or not token or token != _state['token']:
            return 'unknown'
        if working():
            return 'busy'
        with chat_sessions._busy_lock:  # the lock a turn takes to start: none can start between the look and the yes
            if chat_sessions._busy_sessions:
                return 'busy'
            _state['committed'] = True
        return 'go'


def release(failed=False):
    '''Lifts the hold and starts what waited. Safe to call when nothing is held. False when the dashboard already has its yes
    (only a restart that failed, failed=True, lifts that).'''
    with _lock:
        if _state['committed'] and not failed:
            return False
        was, _state['held'], _state['asking'] = _state['held'], False, False
        _state['token'], _state['committed'] = None, False
    storage_dir = _state['storage']
    if not was or storage_dir is None:
        return True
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
    return True


def check(*_):
    '''Called whenever something ends. Asks for the restart once, when a restart waits and nothing runs any more.'''
    with _lock:
        if not _state['held'] or _state['asking'] or working():
            return
        _state['asking'] = True
        token = _state['token']
    threading.Thread(target=_restart, args=(token,), daemon=True, name='chat-quiet-restart').start()


def _ask_dashboard(token):
    '''Asks for the restart. 'busy' when the dashboard found something running at the last look; raises on any other refusal.'''
    import requests

    import internal_api_client
    answer = requests.post(internal_api_client.CORE_DASHBOARD_URL + RESTART_PATH + token, headers=internal_api_client._headers(),
                           timeout=90)
    if answer.status_code == 409 and answer.json().get('busy') is True:
        return 'busy'
    answer.raise_for_status()
    return None


def _restart(token):
    try:
        if _ask_dashboard(token) == 'busy':  # keep waiting; the end of what runs asks again
            with _lock:
                if _state['token'] == token:
                    _state['asking'] = False
            check()
            return
        why = 'the dashboard answered but this process was not restarted'  # a restart that works ends this process during the call
    except Exception as exc:  # noqa: BLE001 -- whatever went wrong, the hold must not stay
        why = f'{type(exc).__name__}: {exc}'
    if _state['token'] != token:
        return  # this wait was given up; a later one is not this call's to lift
    log.error('the restart at a quiet moment did not happen: %s', why)
    _state['error'] = why
    release(failed=True)
