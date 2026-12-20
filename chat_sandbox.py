'''Chat sandbox policy: what a chat may touch while its Edits toggle is off (the default), as pure data and pure checks.

This module only decides. It reads no service, starts no process and writes nothing; a caller (the chat turn runner, later) asks
resolve_policy() what mode a chat is in and check_write() / check_change() before it lets a tool act. The chat turn path does not use
these modes yet: it uses edits_locked() only, and a chat with Edits off is simply read-only (chat_sessions.writes_enabled), with no
scratch folder. Wiring the 'sandbox' mode to a real bwrap launch is a later item.

Modes (see resolve_policy):
  'open'       Edits on. Writes are allowed anywhere. The red mark shows.
  'sandbox'    Edits off. Repos are read-only, the chat may write only inside its scratch folder, and a change reaches a repo only
               through the pipeline (the queue_reviewed_task command) or a command on the owner's allowlist.
  'read-only'  Edits off and the sandbox could not start (or the profession is always off and the sandbox is unavailable): nothing is
               writable, not even the scratch folder, and the reason is a note for the next message.
'''
import os

# Cletus professions are always off, whatever the toggle asks. Property Forager is the Cletus profession that exists today; add a
# profession here to lock its toggle.
ALWAYS_OFF_PROFESSIONS = frozenset(['property-forager'])

# The one pipeline command a chat with Edits off may use to get a change into a repo.
PIPELINE_COMMAND = 'queue_reviewed_task'


def scratch_dir_for(storage_dir, session_id):
    '''Where a chat's scratch folder lives: next to its stored session. Computed only; the caller creates it.'''
    return os.path.join(str(storage_dir), 'scratch', str(session_id))


def edits_locked(profession):
    '''(True, reason) when this profession can never have Edits on, else (False, None).'''
    if profession in ALWAYS_OFF_PROFESSIONS:
        return True, 'Edits are always off for the ' + str(profession) + ' profession.'
    return False, None


def resolve_policy(edits_on, profession, scratch_dir, sandbox_error=None):
    '''The policy for one chat. edits_on is the toggle; sandbox_error is the reason the sandbox could not start (or None).
    Returns {'edits', 'mode', 'mark', 'scratch', 'note'}. A locked profession is off whatever edits_on says (note says why).'''
    locked, reason = edits_locked(profession)
    if locked:
        edits_on = False
    if edits_on:
        return {'edits': True, 'mode': 'open', 'mark': 'red', 'scratch': scratch_dir, 'note': None}
    if sandbox_error:
        return {'edits': False, 'mode': 'read-only', 'mark': None, 'scratch': None,
                'note': 'The sandbox could not start (' + str(sandbox_error) + '), so this chat stays read-only.'}
    return {'edits': False, 'mode': 'sandbox', 'mark': None, 'scratch': scratch_dir, 'note': reason}


def _inside(path, root):
    path = os.path.realpath(path)
    root = os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def check_write(policy, path):
    '''May a chat in this policy write to path? Returns {'allowed': bool, 'reason': text}. Symlinks are resolved first, so a link in the
    scratch folder that points at a repo is a repo path.'''
    mode = policy['mode']
    if mode == 'open':
        return {'allowed': True, 'reason': 'Edits are on.'}
    if mode == 'read-only':
        return {'allowed': False, 'reason': policy['note'] or 'The chat is read-only.'}
    if policy['scratch'] and _inside(path, policy['scratch']):
        return {'allowed': True, 'reason': 'Inside the scratch folder.'}
    return {'allowed': False, 'reason': 'Edits are off: only the scratch folder is writable; a change reaches a repo through the pipeline or an allowlisted command.'}


def check_change(policy, route, command, allowlist=()):
    '''May a chat in this policy send a change to a repo by route ('pipeline' or 'allowlist') with this command name?
    allowlist is the names the owner has enabled. Returns {'allowed': bool, 'reason': text}.'''
    mode = policy['mode']
    if mode == 'open':
        return {'allowed': True, 'reason': 'Edits are on.'}
    if mode == 'read-only':
        return {'allowed': False, 'reason': policy['note'] or 'The chat is read-only.'}
    if route == 'pipeline' and command == PIPELINE_COMMAND:
        return {'allowed': True, 'reason': 'Through the pipeline.'}
    if route == 'allowlist' and command in tuple(allowlist):
        return {'allowed': True, 'reason': 'An allowlisted command.'}
    return {'allowed': False, 'reason': 'Edits are off: a change reaches a repo only through ' + PIPELINE_COMMAND + ' or a command the owner has allowlisted.'}
