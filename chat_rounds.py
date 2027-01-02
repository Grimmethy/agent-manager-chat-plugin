'''Starts a chat's next round when the chats it handed work to have reported back, or earlier when one of them is free and there is something to read.

A chat that hands work to others with `handoff <chat>: <piece>` lines (the Manager chat) gets the answers back as stored messages, and a turn
that another chat started hands nothing on (handoff_turns._on_reply), so nobody would start its next round. This module sends it one message
when the round is over. Only the turn of that message may hand on, and only while the chat's switch is on.

The switch is off for every chat until someone turns it on (PATCH api/chat/<id>/auto-rounds); CHAT_HANDOFF_ENABLED must be on as well. It is
kept beside the hand-over queue and not in the chat, so it can be turned off while the chat replies. The page's Stop for hand-overs turns it off.

A round is due when the chat is idle, no round of it is on its way, its last reply ended well, and after that reply a good answer came in or
something new happened (chat_news: a critical item was added or an item of one was done). So the rounds rest by themselves after a round that
handed nothing over, after a Stop or a failed reply, and when every piece failed.

While pieces are still open (one slow chat), a round is due only if at least one chat this chat has handed pieces to before is free: active,
not replying, no open piece addressed to it. The message then names who still works, and that round cannot hand a second piece to a chat that
still has one (handoff_turns). An answer that comes in while such a round runs is kept until its turn ends and is put below its reply, so the
next round reads it. A round the owner asked for with the switch still waits until no piece is open. This is asked
again just before the message goes out (handoff_turns.ready): the owner may have written, stopped or handed something over in between.

A due round is also held back while the weekly Claude allowance is used faster than the owner's settings allow (weekly_pace.py), with one
wake-up for the time it goes on. A round the owner asked for with the switch is never held, and neither is a message of the owner.

Jobs: a second switch of a chat with rounds (PATCH api/chat/<id>/hand-jobs, off until turned on) lets a script hand out the ready jobs that
the chat keeps in its job list (job_list_path; JOBS_TEXT says the form). Each job goes to its chat as an ordinary hand-over of the chat that
wrote the list, as soon as that chat is free, with no model call of the asking chat, and its answer comes back like any other. The asking
chat's round then starts only when a chat that answered got no next job, a job failed, or there is news. A job goes out once: its id is
remembered with the hand-overs, also when it failed or was stopped.
'''
import hashlib
import json
import logging
import os
import tempfile
import threading
import time
from datetime import datetime, timezone

import chat_handoff
import chat_news
import chat_sessions
import handoff_turns
import limit_errors
import question_link
import weekly_pace

SENDER = 'rounds'
FORCED = '.now'  # the end of the id of a round that the owner asked for by turning the switch on
OPEN = (chat_handoff.QUEUED, chat_handoff.SENDING, chat_handoff.WAITING)
TEXT = ('This is the automatic round message of the chat service. {}Start your next round: read what came back, check one claim that matters against the '
        'record behind it, then word the next pieces and hand each over with a line `handoff <chat id or duty>: <piece>` at the end of your reply. '
        'Your role and its limits stay as they are. When nothing is worth doing now, say so and hand nothing over: the rounds then rest until '
        'you hand something over again or something new happens.')
ALL_BACK = 'Every chat you handed work to has reported back. '
SOME_WORK = 'Still working: {}. Their answers come later. Hand pieces only to these free chats: {}. '
WORKING, REPLYING, ARRIVING = 'chats are working', 'it is replying', 'an answer is on its way'
COVERED = 'the job list keeps its chats busy'
JOBS_TEXT = ('\n\nThe job list: while it holds a chat\'s next job, a script hands it over by itself and starts no round for you. Keep it in {path} as one '
             'JSON list, in the order to be done. Each entry: {{"id": "<a new id for every job>", "chat_id": "<chat id or duty>", "text": "<the whole '
             'piece, as after a handoff line>", "waits_for": [], "writer": "<the chat that wrote what this job reads, if it reads a patch>"}}. A job '
             'goes out once and never to its writer. An entry with anything in waits_for stays until you empty it. Do not also hand a listed job '
             'over with a handoff line. Replace the file as a whole.')
LIMIT_PREFIX = 'the rounds wait for the usage limit'
HELD_PREFIX = 'the rounds hold back until'
_dropped = set()  # rounds that ready() took back: they did not fail, so the same answers may still start one
log = logging.getLogger(__name__)
_check_lock = threading.Lock()


_timers = {}  # (chat, reset time) -> True while the one-shot wake-up for that reset time is set
_timers_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc)


def _start_timer(delay, fn, *args):
    timer = threading.Timer(delay, fn, args)
    timer.daemon = True
    timer.start()


def _arm(storage_dir, chat, reset):
    '''One wake-up at the reset time, when the round is due again. After a restart the start-up check asks _look again, which sets it again.'''
    key = (chat, reset.isoformat())
    with _timers_lock:
        if key in _timers:
            return
        _timers[key] = True
    _start_timer(max(0.0, (reset - _now()).total_seconds()), _wake, storage_dir, chat, key)


def _wake(storage_dir, chat, key):
    with _timers_lock:
        _timers.pop(key, None)
    check_safely(storage_dir, chat)


SAVED_ROUNDS = 'saved_rounds'  # the count of rounds that were saved; kept in rounds.json beside the switches
HAND_JOBS = 'hand_jobs'  # in rounds.json: {chat id: true} for each chat whose job list the script hands out


def hand_next_job(jobs, chat_id):
    '''The first job that names chat_id, has text, and waits for nothing; None otherwise. Pure: no I/O.'''
    for job in jobs or []:
        if not isinstance(job, dict) or job.get('chat_id') is None or str(job['chat_id']) != str(chat_id):
            continue
        text = job.get('text')
        if not isinstance(text, str) or not text.strip() or job.get('waits_for'):
            continue
        return job
    return None


def _handoff_payload(job, chat_id):
    '''What a handoff carries: the chat id and the job text, nothing else (never writer patch content).'''
    return {'chat_id': str(chat_id), 'text': job['text']}


def read_job_list(path):
    '''The parsed job list at path, or None when it cannot be read.'''
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def rounds_status_data(folder=None):
    '''The saved-rounds count; 0 when none was saved or rounds.json is unreadable.'''
    if folder is None:
        with chat_handoff._locked() as locked:
            return rounds_status_data(locked)
    value = _switches(folder).get(SAVED_ROUNDS)
    return value if type(value) is int and value > 0 else 0


def _file(folder):
    return os.path.join(folder, 'rounds.json')


def _switches(folder):
    try:
        with open(_file(folder), encoding='utf-8') as f:
            stored = json.load(f)
    except (OSError, ValueError):
        return {}  # never read as on
    return stored if isinstance(stored, dict) else {}


def _store(folder, switches):
    fd, part = tempfile.mkstemp(dir=folder, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(switches, f)
        os.replace(part, _file(folder))
    except BaseException:
        os.unlink(part)
        raise


def set_on(chat_id, value):
    with chat_handoff._locked() as folder:
        _store(folder, dict(_switches(folder), **{str(chat_id): value is True}))


def all_off():
    '''The page's Stop for hand-overs: no chat starts a round after it.'''
    with chat_handoff._locked() as folder:
        switches = _switches(folder)
        if any(value for key, value in switches.items() if key != SAVED_ROUNDS):
            _store(folder, {key: (value if key == SAVED_ROUNDS else False) for key, value in switches.items()})


def is_on(chat_id):
    if not chat_handoff.handoff_enabled():
        return False
    with chat_handoff._locked() as folder:
        return _switches(folder).get(str(chat_id)) is True


def _jobs_switches(switches):
    found = switches.get(HAND_JOBS)
    return found if isinstance(found, dict) else {}  # the Stop for hand-overs stores False here


def set_jobs_on(chat_id, value):
    with chat_handoff._locked() as folder:
        switches = _switches(folder)
        _store(folder, dict(switches, **{HAND_JOBS: dict(_jobs_switches(switches), **{str(chat_id): value is True})}))


def jobs_on(chat_id=None):
    '''Whether the script hands out the job list of this chat; without an id, of any chat.'''
    if not chat_handoff.handoff_enabled():
        return False
    with chat_handoff._locked() as folder:
        found = _jobs_switches(_switches(folder))
    return any(v is True for v in found.values()) if chat_id is None else found.get(str(chat_id)) is True


def job_list_path(chat_id):
    return os.path.join(chat_news.jobs_folder(), f'{chat_id}.json')


def _job_prefix(chat):
    return f'job-{chat}-'


def _job_id(chat, job):
    own = job.get('id')
    if not isinstance(own, str) or not own.strip():
        own = hashlib.sha256(f"{job['chat_id']}\n{job['text']}".encode('utf-8', 'replace')).hexdigest()[:16]
    return _job_prefix(chat) + own.strip()


def _failed_jobs(chat, came_in, rows):
    '''The rows of this chat's jobs that failed since its last reply.'''
    return {key: rows[key] for key in came_in if key.startswith(_job_prefix(chat)) and rows.get(key, {}).get('state') == chat_handoff.FAILED}


def _kept_busy(chat, came_in, rows, later):
    '''Whether every chat whose answer waits to be read already has a next job from the list, or gets one once it is free (later).'''
    answered = {rows[key].get('to_chat') for key in came_in if rows.get(key, {}).get('state') == chat_handoff.SENT}
    on_a_job = {row.get('to_chat') for key, row in rows.items() if key.startswith(_job_prefix(chat)) and _is_open(row)}
    return bool(answered) and answered <= on_a_job | later


def _hand_out(storage_dir, chat):
    '''Hands over each ready job of this chat's list whose chat is free. No model is asked here. Returns the chats whose ready job waits only
    because they were busy when looked at: the end of that work asks again. Never raises: a list that cannot be used leaves the round to
    start as it would without one.'''
    try:
        if jobs_on(chat):
            return _hand_out_jobs(storage_dir, chat)
    except Exception as exc:  # noqa: BLE001
        log.error('the job list of %s could not be handed out: %s: %s', chat, type(exc).__name__, exc)
    return set()


def _hand_out_jobs(storage_dir, chat):
    later = set()
    session = chat_sessions.get_session(storage_dir, chat)
    if not session or session.get('status') != 'active' or chat_sessions.is_busy(chat):
        return later  # while it replies it may be writing the list: the end of its turn asks again
    last, came_in = _last_own_reply(session.get('transcript'))
    if last is None or last.get('pending') or (last.get('error') and not _usage_limited(last)):
        return later  # stopped or broken: nothing of this chat goes on by itself
    path = job_list_path(chat)
    if not os.path.exists(path):
        return later
    jobs = read_job_list(path)
    if not isinstance(jobs, list):
        log.error('the job list %s is not a JSON list', path)
        return later
    until, _ = weekly_pace.check(_now())
    if until is not None:
        _arm(storage_dir, chat, until)
        return later
    with chat_handoff._locked() as folder:
        rows = chat_handoff._latest(chat_handoff._rows(folder))
    waiting_for_a_look = {row.get('to_chat') for row in _failed_jobs(chat, came_in, rows).values()}
    for job in jobs:
        if not isinstance(job, dict) or job.get('chat_id') is None or hand_next_job([job], job['chat_id']) is None:
            continue
        job_id = _job_id(chat, job)
        if job_id in rows:
            continue  # it went out before
        target = handoff_turns._resolve(storage_dir, chat, str(job['chat_id']))
        if target is None:
            log.warning('job %s names no single active chat: %s', job_id, job['chat_id'])
            continue
        to = str(target['id'])
        if str(job.get('writer') or '').strip().lower() in (to.lower(), str(target.get('duty') or to).strip().lower()):
            continue  # a writer never gets its own patch to read
        if to in waiting_for_a_look:
            continue
        if chat_sessions.is_busy(to) or any(_is_open(r) and r.get('to_chat') == to for r in rows.values()):
            later.add(to)
            continue
        row = chat_handoff.enqueue(chat, to, _handoff_payload(job, to)['text'], job_id)
        if row is None:
            return later
        rows[job_id] = row
        _count_saved_round()
        question_link.start_thread(handoff_turns._drain_chat, storage_dir, to)
    return later


def may_hand_on(session, user_row):
    '''Whether the turn this user row started is a round of a chat whose rounds are on: the one turn started by a message that may hand on.'''
    mark = (user_row or {}).get('handoff')
    return isinstance(mark, dict) and mark.get('from') == SENDER and is_on(session.get('id'))


def _is_round(row, chat):
    return row.get('from_chat') == SENDER and row.get('to_chat') == chat


def _last_own_reply(transcript):
    '''The reply that ended the chat's last own turn, and the ids of the answers that came in after it, newest first. Turns of another chat or
    of an answer do not count: they may not hand on, so what came in before them still waits for a round. A failed reply always counts.'''
    came_in, reply = [], None
    for row in reversed(transcript or []):
        if row.get('marker'):
            continue  # a note of the page, for example that the model was changed
        if row.get('role') == 'assistant':
            if row.get('error') or row.get('pending'):
                return row, came_in
            reply = reply or row
        elif row.get('handoffId'):
            came_in.append(row['handoffId'])
        elif row.get('role') == 'user' and reply:  # a user row without a reply was only put into the chat
            mark = row.get('handoff')
            sender = mark.get('from') if isinstance(mark, dict) else None
            if sender == SENDER or not ('handoff' in row or 'answer' in row):  # the same marks as in handoff_turns._on_reply
                return reply, came_in
            reply = None
    return None, came_in


def _is_open(row):
    # A piece that was cancelled while its chat worked on it still runs until that chat is free.
    return row.get('state') in OPEN or (row.get('state') == chat_handoff.CANCELLED and row.get('wasRunning') is True
                                        and chat_sessions.is_busy(str(row.get('to_chat'))))


def _look(storage_dir, chat, forced=False, sending=None, later=frozenset()):
    '''Why no round of this chat is due (an empty text when one is), and the newest good answer it would read.
    sending is the id of the round that is being sent now.'''
    if not chat_handoff.handoff_enabled():
        return 'hand-overs are switched off', ''
    with chat_handoff._locked() as folder:
        switches, rows = _switches(folder), chat_handoff._latest(chat_handoff._rows(folder))
    if switches.get(chat) is not True:
        return 'the rounds are off', ''
    session = chat_sessions.get_session(storage_dir, chat)
    if not session or session.get('status') != 'active':
        return 'the chat is closed', ''
    if any(_is_open(r) and key != sending and _is_round(r, chat) for key, r in rows.items()):
        return WORKING, ''
    if any(_is_open(r) and r.get('from_chat') == chat for r in rows.values()) and (forced or not _hand_over_list(storage_dir, chat, rows)[0]):
        return WORKING, ''
    if chat_sessions.is_busy(chat):
        return REPLYING, ''
    with question_link._lock:
        if any(item['asking_chat'] == chat for item in question_link._kept_returns.values()):
            return ARRIVING, ''
    if forced:
        return '', ''
    last, came_in = _last_own_reply(session.get('transcript'))
    if last is not None and last.get('error') and not last.get('pending') and _usage_limited(last):
        return _after_limit(storage_dir, chat, last, rows, sending)
    if last is None or last.get('error') or last.get('pending'):
        return 'its last reply failed or was stopped', ''
    good = next((key for key in came_in if rows.get(key, {}).get('state') == chat_handoff.SENT), '')
    if _jobs_switches(switches).get(chat) is True:
        failed = next(iter(_failed_jobs(chat, came_in, rows)), '')
        if failed:
            good = good or failed  # a failed job needs a decision, also when nothing else came in
        elif good and _kept_busy(chat, came_in, rows, later) and not _fresh(chat):
            return COVERED, ''
    if not good:
        news = _fresh(chat)
        if not news:
            return 'nothing new came in', ''
        good = 'news-' + hashlib.sha256('\n'.join(news).encode()).hexdigest()[:16]
    if any(_is_round(r, chat) and r.get('state') == chat_handoff.FAILED and key not in _dropped and key.startswith(_round_id(chat, good))
           for key, r in rows.items()):
        return 'its last round could not be started', ''  # never again for the same answers: what stopped it may still be there
    return _paced(storage_dir, chat, good)


def _paced(storage_dir, chat, good):
    '''The last question before a due round starts: may it start at this point of the week?'''
    until, why = weekly_pace.check(_now())
    if until is None:
        return '', good
    _arm(storage_dir, chat, until)
    return f'{HELD_PREFIX} {until:%Y-%m-%d %H:%M UTC}: {why}', ''


def _error_at(row):
    '''The moment the failed reply was written (its timestamp, ISO text ending in Z), or None when it cannot be read.'''
    stamp = row.get('timestamp')
    if not isinstance(stamp, str) or not stamp.endswith('Z'):
        return None
    try:
        return datetime.fromisoformat(stamp[:-1] + '+00:00')
    except ValueError:
        return None


def _usage_limited(row):
    return limit_errors.classify(row.get('text') or '', _error_at(row))['kind'] == 'usage_limit'


def _after_limit(storage_dir, chat, last, rows, sending):
    '''A usage limit ended the last reply: the rounds wait for its reset time, and the round is due then, once for that limit.'''
    error_at = _error_at(last)
    reset = limit_errors.classify(last.get('text') or '', error_at)['reset_time'] if error_at else None
    if reset is None:
        return 'a usage limit ended its last reply and no reset time is known', ''
    if _now() < reset:
        _arm(storage_dir, chat, reset)
        return LIMIT_PREFIX + ' until ' + reset.strftime('%Y-%m-%d %H:%M UTC'), ''
    good = f'limit-{reset:%Y%m%d%H%M%S}'
    if any(key != sending and _is_round(r, chat) and key.startswith(_round_id(chat, good)) and key not in _dropped for key, r in rows.items()):
        return 'its last round was already started for this limit', ''
    return _paced(storage_dir, chat, good)


def _hand_over_list(storage_dir, chat, rows):
    '''The active chats this chat has handed pieces to, as (free, working) lists of their names.'''
    free, working = [], []
    for target in dict.fromkeys(str(r.get('to_chat')) for r in rows.values() if r.get('from_chat') == chat):
        session = chat_sessions.get_session(storage_dir, target)
        if not session or session.get('status') != 'active':
            continue
        taken = chat_sessions.is_busy(target) or any(_is_open(r) and r.get('to_chat') == target for r in rows.values())
        (working if taken else free).append(f'{session.get("duty") or "chat"} ({target})')
    return free, working


def _text(storage_dir, chat):
    with chat_handoff._locked() as folder:
        rows = chat_handoff._latest(chat_handoff._rows(folder))
    jobs = JOBS_TEXT.format(path=job_list_path(chat)) if jobs_on(chat) else ''
    if not any(_is_open(r) and r.get('from_chat') == chat for r in rows.values()):
        return TEXT.format(ALL_BACK) + jobs
    free, working = _hand_over_list(storage_dir, chat, rows)
    return TEXT.format(SOME_WORK.format(', '.join(working) or 'none', ', '.join(free) or 'none')) + jobs


def _fresh(chat):
    with chat_handoff._locked() as folder:
        return chat_news.fresh(folder, chat)


def why_not(storage_dir, chat, forced=False, sending=None):
    return _look(storage_dir, chat, forced, sending)[0]


def _round_id(chat, answer):
    return f'round-{chat}-after-{answer}-'


def ready(storage_dir, rec):
    '''Called right before the message goes out. Raises when the round is not due any more: it is dropped, and the next turn end asks again.'''
    why = why_not(storage_dir, str(rec['to_chat']), str(rec['id']).endswith(FORCED), rec['id'])
    if why:
        _dropped.add(rec['id'])
        raise RuntimeError(f'the round is not due any more: {why}')


def check(storage_dir, chat_id=None, forced=False):
    '''Sends the next round to each chat that is due, or only to chat_id. Returns how many were sent.'''
    import chat_quiet
    sent = 0
    if chat_quiet.held():
        return sent  # a restart waits: release() and the start-up check again
    with _check_lock:
        with chat_handoff._locked() as folder:
            chats = [chat for chat, on in _switches(folder).items() if on is True and chat_id in (None, chat)]
        for chat in chats:
            later = set() if forced else _hand_out(storage_dir, chat)  # a round the owner asked for: the chat may change its list first
            why, answer = _look(storage_dir, chat, forced, later=later)
            if why:
                continue
            round_id, news = f'{_round_id(chat, answer)}{time.time_ns()}{FORCED if forced else ""}', _fresh(chat)
            with chat_handoff._locked() as folder:
                chat_news.carry(folder, round_id, news)
            chat_handoff.enqueue(SENDER, chat, _text(storage_dir, chat) + chat_news.text_for(news), round_id)
            question_link.start_thread(handoff_turns._drain_chat, storage_dir, chat)
            sent += 1
    return sent


def _count_saved_round():
    with chat_handoff._locked() as folder:
        _store(folder, dict(_switches(folder), **{SAVED_ROUNDS: rounds_status_data(folder) + 1}))


def check_safely(storage_dir, chat_id=None, forced=False):
    try:
        check(storage_dir, chat_id, forced)
    except Exception as exc:  # noqa: BLE001 -- a round that cannot start must not end the turn or the start-up that asked for it
        log.error('the next round could not be started: %s: %s', type(exc).__name__, exc)


def status(storage_dir):
    '''chat id -> {on, label} for the page, for each chat whose switch was ever set.'''
    with chat_handoff._locked() as folder:
        switches = _switches(folder)
    found, jobs = {}, _jobs_switches(switches)
    for chat, on in switches.items():
        if chat in (SAVED_ROUNDS, HAND_JOBS):
            continue
        why = why_not(storage_dir, chat) if on is True else ''
        if on is not True:
            label = 'Waits for you between rounds'
        elif why in ('', WORKING, REPLYING, ARRIVING, COVERED):
            label = 'Starts its next round when something came in and a chat is free'
        elif why.startswith((LIMIT_PREFIX, HELD_PREFIX)):
            label = f'{why[0].upper()}{why[1:]}. The next round then starts by itself'
        else:
            label = f'Rounds are resting: {why}. Turn them off and on to start one'
        if on is True and not why.startswith(HELD_PREFIX):
            until, note = weekly_pace.check(_now())
            note = '' if until else note  # a hold is only said for a round that is due
            label = '. '.join(filter(None, (label, note)))
        found[chat] = {'on': on is True, 'label': label}
        if on is True and jobs.get(chat) is True:
            saved = rounds_status_data()
            found[chat] = {'on': True, 'label': f'{label}. A script hands out the listed jobs; rounds saved so far: {saved}', 'jobs': True,
                           'savedRounds': saved}
    return found


def _on_turn_ended(storage_dir, session_id):
    if is_on(session_id):
        question_link.start_thread(check_safely, storage_dir, str(session_id))
    elif jobs_on():  # another chat became free: a listed job may be for it
        question_link.start_thread(check_safely, storage_dir)


def _returned(handoff_id, text, done):
    # Called before the round is marked sent, so no other round can start with the same news.
    with chat_handoff._locked() as folder:
        chat_news.settle(folder, handoff_id.removeprefix('round-').split('-after-')[0], handoff_id, done)
    if not done:
        log.warning('%s did not run: %s', handoff_id, text)


handoff_turns.outside[SENDER] = _returned
handoff_turns.ready[SENDER] = ready
handoff_turns.may_hand_on.append(may_hand_on)
handoff_turns.drained.append(check_safely)
chat_sessions.turn_listeners.append(_on_turn_ended)  # after question_link's own, which puts the kept answers into the chat first
