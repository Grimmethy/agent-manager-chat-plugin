'''The freeze gate: while Cletus is frozen, a Discord message goes no further than this check (FF-3 step 3).

admit(message, owner_id, send) is the one call, made first in cletus_reply's handler, before the ping command, the member
reply, the model and any tool. It asks cletus_freeze (the sole owner of the freeze state) and:
  not frozen                       -> True, the message goes on as before.
  frozen, the owner's !freeze or !release command -> True, so step 4's owner command handler can deal with it.
  frozen, anyone else                -> False, nothing else runs. The owner's message gets ONE fixed notice per freeze through
                                        send(message, text); a member's message gets nothing, and a bot or webhook is never the owner.
A state that cannot be read counts as frozen (cletus_freeze does that), and the owner gets the same single notice for it.
is_release_or_freeze_command(text) is the one place that says what an owner freeze or release command looks like; step 4 reuses it.
'''
import logging
import threading

import cletus_discord_config as cdc
import cletus_freeze
import cletus_orders

log = logging.getLogger('cletus_freeze_gate')

FROZEN_NOTICE = 'Cletus is frozen.'
COMMAND_WORDS = ('!freeze', '!release')

_lock = threading.Lock()
_noticed = None  # the key of the freeze the owner was last told about, None while not frozen


def is_release_or_freeze_command(text):
    '''True when the text starts with the owner command word "!freeze" or "!release" (any case, anything may follow).'''
    parts = (text or '').strip().split(None, 1)
    return bool(parts) and parts[0].lower() in COMMAND_WORDS


def _state():
    try:
        return cletus_freeze.get_state()
    except Exception:
        log.exception('freeze state check failed; treating Cletus as frozen')
        return {'frozen': True, 'reason': cletus_freeze.UNREADABLE, 'timestamp': None, 'message_id': None}


def _first_notice(state):
    '''True once per freeze: the key is the freeze's own reason, time and message, and an unreadable state is one freeze.'''
    global _noticed
    key = ('unreadable',) if state.get('reason') == cletus_freeze.UNREADABLE else (state.get('reason'), state.get('timestamp'), state.get('message_id'))
    with _lock:
        if key == _noticed:
            return False
        _noticed = key
        return True


def is_frozen():
    '''True while Cletus is frozen (an unreadable state counts as frozen). For callers that are not a reply to a message, such as the join greeting.'''
    return bool(_state()['frozen'])


async def admit(message, owner_id, send):
    '''True when the message may go on to the handler. See the module text for the three outcomes.'''
    global _noticed
    state = _state()
    if not state['frozen']:
        with _lock:
            _noticed = None
        return True
    if not cletus_orders.is_owner(message, owner_id):
        return False
    if is_release_or_freeze_command(message.content):
        return True
    if _first_notice(state):
        try:
            await send(message, FROZEN_NOTICE)
        except Exception as exc:
            cdc.set_status('error', f'the frozen notice could not be sent ({type(exc).__name__})')
            log.exception('Cletus could not tell the owner he is frozen')
    return False
