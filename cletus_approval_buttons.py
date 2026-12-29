'''The owner's button in Discord for a command that a chat proposed (FF-5).

After the turn of an owner request, each command it proposed goes to the owner as a DIRECT message with Approve and Refuse; the command text can be
private, so it is never posted in a channel. A press is judged only here: command_runs.owner_decide checks the account and the wording, the decision is
stored before anything runs, and a refused press is stored too. The button carries the chat, the proposal and the start of its digest, so it still works
after a restart. The dashboard's Confirm button is unchanged and stays the other way to decide.
'''
import json
import logging
import re

import cletus_freeze_gate
import cletus_owner_turn
import command_runs

log = logging.getLogger('cletus_approval_buttons')

DIGEST_CHARS = 24
MAX_ID = 100  # Discord's limit for a custom_id
MAX_TEXT = 1900  # Discord's limit for a message is 2000
_ID_RE = re.compile(r'cmd1:([ad]):([A-Za-z0-9_.-]+):([A-Za-z0-9_.-]+):([0-9a-f]{%d})' % DIGEST_CHARS)
IN_DASHBOARD = 'Decide on it in the chat in the dashboard.'
NOT_SENT = '(I need your approval for a command, but could not send you the button as a direct message. ' + IN_DASHBOARD + ')'


def custom_id(action, session_id, proposal):
    '''The id of one button, or None when it does not fit or cannot be read back.'''
    made = f"cmd1:{action[0]}:{session_id}:{proposal['proposalId']}:{command_runs.current_digest(proposal)[:DIGEST_CHARS]}"
    return made if len(made) <= MAX_ID and _ID_RE.fullmatch(made) else None


def pending(session):
    '''The commands proposed in the last reply of this session that nobody decided on yet.'''
    try:
        rows = [row for row in (session or {}).get('transcript') or [] if row.get('role') == 'assistant']
        return [p for p in (rows[-1].get('commandProposals') or [] if rows else []) if p.get('status') == 'pending']
    except (AttributeError, TypeError):  # a damaged chat must not cost the owner the answer
        log.exception('Could not read the proposed commands of a chat; none is offered')
        return []


def offer(session_id, proposal):
    '''(text, approve id, refuse id) for one proposal. Both ids are None when the whole command cannot be shown: nobody approves what they cannot read.'''
    # Everything a model wrote stands inside the code block: outside it Discord would read links and spoiler bars in it.
    whole = (f"May I run this? Kind: {proposal['kind']}\n```\ncommand: {json.dumps(proposal['argv'])}\nwhere: {json.dumps(proposal['repo'])}\n"
             f"why: {json.dumps(proposal['why'])}\n```")
    ids = custom_id('approve', session_id, proposal), custom_id('deny', session_id, proposal)
    if len(whole) > MAX_TEXT or whole.count('```') != 2 or None in ids:
        return 'I need your approval for a command that I cannot show here in full. ' + IN_DASHBOARD, None, None
    return whole, ids[0], ids[1]


async def send_offers(user, session, make_view):
    '''Send the owner one direct message per pending proposal. `make_view(approve_id, refuse_id)` builds the buttons. Raises what Discord raises.'''
    for proposal in pending(session):
        text, approve, refuse = offer(session['id'], proposal)
        await (user.send(text, view=make_view(approve, refuse)) if approve else user.send(text))


def make_view(approve, refuse):
    '''The two buttons. They have no code of their own: every press arrives at the client's on_interaction, also after a restart.'''
    import discord
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label='Approve', style=discord.ButtonStyle.danger, custom_id=approve))
    view.add_item(discord.ui.Button(label='Refuse', style=discord.ButtonStyle.secondary, custom_id=refuse))
    return view


def is_ours(pressed_id):
    return isinstance(pressed_id, str) and pressed_id.startswith('cmd1:')


def _result(row, reply):
    '''What the owner is told. "It did not run" only when core refused it: a command that was stopped, or whose answer was lost, may have done part of its work.'''
    said = '\n'.join(part.strip() for part in (row['stdout'], row['stderr']) if part and part.strip())[-1500:]
    if row['ok']:
        head = 'Done.'
    elif row['exitCode'] is not None:
        head = f"It ended with exit code {row['exitCode']}."
    elif 'exitCode' in reply:
        head = 'It was started and then stopped before it ended. Part of it may be done: check before you ask for it again.'
    elif reply.get('unknown'):
        head = 'I lost contact while it ran, so I do not know whether it ran. Check before you ask for it again.'
    else:
        head = 'It did not run.'
    return head + ('\n' + said if said else '')


def press(storage_dir, pressed_id, account_id, owner_user_id):
    '''One press. Returns (decided, text): decided is True when this press settled the proposal, so its buttons can go. Blocks until an approved command
    has ended, so call it in a thread. Raises OSError when the chat cannot be stored: nothing has run when that was the decision, but it has when it was the result.'''
    import chat_sessions
    import internal_api_client
    found = _ID_RE.fullmatch(pressed_id)
    if found is None:
        return False, 'I do not know this button.'
    action, session_id, proposal_id, shown = found.groups()
    if not cletus_owner_turn.acts_on() or cletus_freeze_gate.is_frozen():
        return False, 'I am not allowed to act right now. Nothing was decided.'
    try:
        with chat_sessions.hold_session(storage_dir, session_id):
            session = chat_sessions.get_session(storage_dir, session_id)
            _, proposal = command_runs.find_proposal(session or {}, proposal_id)
            if proposal is None or session.get('status') != 'active':
                return False, 'That chat or command is gone. Nothing was decided.'
            current = command_runs.current_digest(proposal)
            refused = None
            try:
                command_runs.owner_decide(session, proposal_id, 'confirm' if action == 'a' else 'deny', str(account_id), str(owner_user_id or ''),
                                          current if current.startswith(shown) else shown)
            except PermissionError as exc:
                refused = str(exc)
            except ValueError as exc:
                return False, f'{exc}.'
            chat_sessions._write_session(storage_dir, session)  # the decision, or the refused press, is on disk before anything runs
            if refused:
                return False, f'Refused: {refused}. Nothing was decided.'
            if action == 'd':
                return True, 'Refused, it will not run.'
            try:
                reply = internal_api_client.run_command(proposal['argv'], proposal['repo'], proposal_id, proposal['decidedAt'], session_id)
            except internal_api_client.InternalApiError as exc:
                reply = {'ok': False, 'refused': str(exc), 'unknown': True}
            row = command_runs.record_execution(session, proposal_id, reply)
            chat_sessions._write_session(storage_dir, session)
            return True, _result(row, reply)
    except chat_sessions.ChatBusyError:
        return False, 'That chat is busy. Nothing was decided; press again when it has finished.'
