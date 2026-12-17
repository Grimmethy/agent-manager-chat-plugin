'''The owner's freeze and release commands (FF-3 step 4).

handle(message, owner_id, send) is called once from cletus_reply's handler, right after cletus_freeze_gate.admit let the message through.
  not a "!freeze" or "!release" message -> False, the message goes on to the ping command, the member path and the model as before.
  a command from anyone but the owner   -> True and nothing else: it is not carried out and gets no answer (it never reaches the model).
  the owner's "!freeze [reason]"        -> cletus_freeze.freeze(reason or DEFAULT_REASON, message id), then ONE fixed confirmation.
  the owner's "!release"                -> cletus_freeze.release(the owner's id), then ONE fixed confirmation.
A refused or failed change (cletus_freeze.FreezeError or any other error) gets ONE fixed failure notice instead; cletus_freeze writes its
state file in one atomic step, so a failed change leaves the old state. If the confirmation or the notice cannot be sent the dashboard status
goes to error (the owner sees it there) and nothing is sent twice. No command text ever goes to the model or to a tool.
'''
import logging

import cletus_discord_config as cdc
import cletus_freeze
import cletus_freeze_gate
import cletus_orders

log = logging.getLogger('cletus_freeze_commands')

FROZEN_CONFIRMATION = 'Frozen.'
RELEASED_CONFIRMATION = 'Released.'
FAILED_NOTICE = 'I could not change my freeze state.'
DEFAULT_REASON = 'owner command'


async def _say(message, send, text):
    '''Send one fixed text to the channel the command came from; a send that fails is shown as the dashboard error status.'''
    try:
        await send(message, text)
    except Exception as exc:
        cdc.set_status('error', f'the freeze command answer could not be sent ({type(exc).__name__})')
        log.exception('Cletus could not answer a freeze command')


def _apply(message, word, reason):
    if word == '!freeze':
        cletus_freeze.freeze(reason or DEFAULT_REASON, message.id)
        return FROZEN_CONFIRMATION
    cletus_freeze.release(message.author.id)
    return RELEASED_CONFIRMATION


async def handle(message, owner_id, send):
    '''True when the message was a freeze or release command (the rest of the handler must not see it), else False.'''
    text = (message.content or '').strip()
    if not cletus_freeze_gate.is_release_or_freeze_command(text):
        return False
    if not cletus_orders.is_owner(message, owner_id):
        return True
    parts = text.split(None, 1)
    try:
        answer = _apply(message, parts[0].lower(), parts[1].strip() if len(parts) > 1 else '')
    except cletus_freeze.FreezeError as exc:
        log.warning('freeze command refused: %s', exc)
        answer = FAILED_NOTICE
    except Exception:
        log.exception('freeze command failed')
        answer = FAILED_NOTICE
    await _say(message, send, answer)
    return True
