'''Cletus updates himself: when merged code is newer than the running revision, finish the replies in progress, move the
clone to the merged revision, restart, check he is connected and can answer, and go back to the previous revision (and say
so) when he cannot.

Nothing here polls or sleeps: the caller runs perform_self_update when the shared restart trigger (or a change of the
repo's HEAD / merged ref) fires. Waiting for replies to end is chat_quiet.wait_until_quiet, woken by chat_quiet.check().
Local changes in the running clone are never touched: a dirty clone means no update and a message to the owner.

The parts that reach the outside (wait for quiet, restart, health check, tell the owner) are passed in as hooks, so tests
run on a scratch clone without any live system.
'''
import json
import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)


def _git(repo, *args):
    done = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def _git_ok(repo, *args):
    code, out, err = _git(repo, *args)
    if code != 0:
        raise RuntimeError(f'git {" ".join(args)} failed: {err or out}')
    return out


def is_clone_dirty(repo):
    '''True when the clone has uncommitted changes (modified, staged or untracked files).'''
    return bool(_git_ok(repo, 'status', '--porcelain', '--untracked-files=all'))


def current_revision(repo):
    return _git_ok(repo, 'rev-parse', 'HEAD')


def is_update_needed(repo, target):
    '''True when target is a commit that is a strict descendant of the running revision.'''
    code, resolved, _ = _git(repo, 'rev-parse', '--verify', '--quiet', f'{target}^{{commit}}')
    if code != 0:
        return False
    head = current_revision(repo)
    if resolved == head:
        return False
    return _git(repo, 'merge-base', '--is-ancestor', head, resolved)[0] == 0


def write_rollback_record(record_dir, record):
    '''Files the rollback: one JSON file per rollback, never deleted by this module.'''
    folder = Path(record_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'rollback-{int(time.time() * 1000)}-{record["from"][:8]}.json'
    path.write_text(json.dumps(record, indent=2, sort_keys=True))
    return str(path)


def _tell(notify, text):
    try:
        notify(text)
    except Exception:  # noqa: BLE001 -- a failed message must not undo or hide the update result
        log.exception('self-update: telling the owner failed: %s', text)


def _healthy(health, timeout):
    try:
        return bool(health(timeout)), ''
    except Exception as exc:  # noqa: BLE001 -- any failure to check means not healthy
        return False, f'{type(exc).__name__}: {exc}'


def perform_self_update(repo, target, *, wait_quiet, restart, health, notify, record_dir, drain_deadline_s=None,
                        health_timeout_s=None):
    '''Returns a dict with 'status': 'current', 'dirty', 'busy', 'updated', 'rolled-back' or 'rollback-unhealthy'.

    wait_quiet(timeout) -> True once no reply is in progress; restart() restarts the process on the clone as it is;
    health(timeout) -> True when he is connected and can answer; notify(text) tells the owner.'''
    import config
    drain = config.SELF_UPDATE_DRAIN_DEADLINE_S if drain_deadline_s is None else drain_deadline_s
    limit = config.SELF_UPDATE_HEALTH_TIMEOUT_S if health_timeout_s is None else health_timeout_s
    if is_clone_dirty(repo):  # before anything else: not one file or revision is touched
        _tell(notify, 'Update skipped: the running clone has local changes. I left them alone; commit or remove them and I will update.')
        return {'status': 'dirty'}
    previous = current_revision(repo)
    if not is_update_needed(repo, target):
        return {'status': 'current', 'revision': previous}
    new = _git_ok(repo, 'rev-parse', f'{target}^{{commit}}')
    if not wait_quiet(drain):  # replies in progress did not finish by the deadline: nothing was changed
        _tell(notify, f'Update to {new[:8]} not started: replies in progress did not finish within {drain:g}s.')
        return {'status': 'busy', 'revision': previous}
    if is_clone_dirty(repo):  # changed while waiting
        _tell(notify, 'Update skipped: the running clone got local changes while I waited. I left them alone.')
        return {'status': 'dirty'}
    _git_ok(repo, 'merge', '--ff-only', new)
    restart()
    ok, why = _healthy(health, limit)
    if ok:
        _tell(notify, f'Updated to {new[:8]} and answering.')
        return {'status': 'updated', 'revision': new, 'previous': previous}
    _git_ok(repo, 'reset', '--hard', previous)  # the clone was clean: no local change is lost
    restart()
    back_ok, back_why = _healthy(health, limit)
    record = {'from': new, 'to': previous, 'reason': why or 'health check failed', 'previous_healthy': back_ok,
              'previous_reason': back_why, 'at': time.time()}
    record['path'] = write_rollback_record(record_dir, record)
    if back_ok:
        _tell(notify, f'Update to {new[:8]} was unhealthy ({record["reason"]}); went back to {previous[:8]}. Record: {record["path"]}')
        return {'status': 'rolled-back', 'revision': previous, 'record': record['path']}
    _tell(notify, f'Update to {new[:8]} was unhealthy and {previous[:8]} is not answering either. Record: {record["path"]}')
    return {'status': 'rollback-unhealthy', 'revision': previous, 'record': record['path']}
