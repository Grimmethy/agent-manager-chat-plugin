'''Grill records for Cletus: one record per Discord channel or thread, kept in the caller's state folder.

Every public function takes state_dir first. This module reads no config, calls no chat service, model or external process, and keeps no
in-memory state, so a fresh call after a restart reads the same record. Each write replaces the whole record file in one step
(temp file, fsync, os.replace), so a crash leaves the previous record. A damaged file raises GrillStoreError and is left
byte-for-byte unchanged; no function overwrites it. Nothing is deleted: stopped and finished grills keep their file.
'''
import datetime
import json
import os
import tempfile

VERSION = 1
OPEN_STATES = ('open', 'waiting_for_yes')
TERMINAL_STATES = ('handed_over', 'sent_back', 'stopped')
STATES = OPEN_STATES + TERMINAL_STATES
_DIGITS = frozenset('0123456789')


class GrillStoreError(RuntimeError):
    '''A grill call was refused, or a record file cannot be used. The message names the path or the open grill.'''


def _key(key):
    text = str(key)
    if not text or not set(text) <= _DIGITS:
        raise GrillStoreError(f'grill key must be a channel or thread id of digits only: {key!r}')
    return text


def _path(state_dir, key):
    return os.path.join(state_dir, 'grills', f'{_key(key)}.json')


def _is_str(value):
    return isinstance(value, str)


def _check_record(rec, path, key):
    def bad(why):
        raise GrillStoreError(f'grill record {path} is damaged ({why}); left unchanged')

    if not isinstance(rec, dict):
        bad('not an object')
    if rec.get('version') != VERSION:
        bad('unknown version')
    if rec.get('key') != key:
        bad('key does not match the file name')
    if rec.get('state') not in STATES:
        bad('unknown state')
    if not _is_str(rec.get('idea')) or not _is_str(rec.get('started_by')):
        bad('idea or started_by missing')
    if rec.get('stop_reason') is not None and not _is_str(rec.get('stop_reason')):
        bad('stop_reason is not text')
    rounds = rec.get('rounds')
    if not isinstance(rounds, list):
        bad('rounds is not a list')
    for rnd in rounds:
        if not isinstance(rnd, list):
            bad('a round is not a list')
        for q in rnd:
            if not isinstance(q, dict) or not all(_is_str(q.get(f)) for f in ('id', 'text', 'recommended_answer')):
                bad('a question is missing id, text or recommended_answer')
    answers = rec.get('answers')
    if not isinstance(answers, list):
        bad('answers is not a list')
    for a in answers:
        if not isinstance(a, dict) or not all(_is_str(a.get(f)) for f in ('question_id', 'text', 'message_id')):
            bad('an answer is missing question_id, text or message_id')
    open_items = rec.get('open_items')
    if not isinstance(open_items, list) or not all(_is_str(i) for i in open_items):
        bad('open_items is not a list of text')


def _load(state_dir, key):
    '''The record for key, or None when there is no file. Raises GrillStoreError for an unreadable or damaged file.'''
    key = _key(key)
    path = _path(state_dir, key)
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise GrillStoreError(f'grill record {path} cannot be read ({exc.__class__.__name__}); left unchanged') from exc
    try:
        rec = json.loads(text)
    except ValueError as exc:
        raise GrillStoreError(f'grill record {path} is not valid JSON; left unchanged') from exc
    _check_record(rec, path, key)
    return rec


def _write(path, record):
    '''Write a temp file in the same folder, flush it to disk, then replace the record in one step.'''
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.grill-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(record, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _require(state_dir, key):
    rec = _load(state_dir, key)
    if rec is None:
        raise GrillStoreError(f'there is no grill in {_key(key)}')
    return rec


def _question_ids(rec):
    return {q['id'] for rnd in rec['rounds'] for q in rnd}


def _archive(state_dir, key):
    '''Move the finished record for key aside in the same folder under a UTC time stamp. Never deletes it.'''
    path = _path(state_dir, key)
    folder = os.path.dirname(path)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    target = os.path.join(folder, f'{key}.{stamp}.json')
    n = 1
    while os.path.exists(target):
        n += 1
        target = os.path.join(folder, f'{key}.{stamp}-{n}.json')
    os.replace(path, target)
    return target


def start_grill(state_dir, key, idea, started_by):
    '''Start a grill in key. Refused, naming the open grill, while another grill in key is not finished.'''
    key = _key(key)
    if not _is_str(idea) or not idea.strip():
        raise GrillStoreError('a grill needs the idea in the owner\'s words')
    if not _is_str(started_by) or not started_by.strip():
        raise GrillStoreError('a grill needs the id of the user who started it')
    existing = _load(state_dir, key)
    if existing is not None and existing['state'] not in TERMINAL_STATES:
        raise GrillStoreError(
            f'a grill is already open in {key}: idea {existing["idea"]!r}, started by {existing["started_by"]}')
    if existing is not None:
        _archive(state_dir, key)
    rec = {'version': VERSION, 'key': key, 'idea': idea, 'started_by': started_by, 'state': 'open',
           'rounds': [], 'answers': [], 'open_items': [], 'stop_reason': None}
    _write(_path(state_dir, key), rec)
    return rec


def add_round(state_dir, key, questions):
    '''Append a round of questions, each with its recommended answer. The grill then waits for a yes.'''
    key = _key(key)
    rec = _require(state_dir, key)
    if rec['state'] not in OPEN_STATES:
        raise GrillStoreError(f'the grill in {key} is {rec["state"]}; a round needs an open grill')
    if not isinstance(questions, list) or not questions:
        raise GrillStoreError('a round needs at least one question')
    known = _question_ids(rec)
    new_round = []
    for q in questions:
        if not isinstance(q, dict):
            raise GrillStoreError('each question must be a mapping with id, text and recommended_answer')
        qid, text, recommended = q.get('id'), q.get('text'), q.get('recommended_answer')
        if not all(_is_str(v) and v.strip() for v in (qid, text, recommended)):
            raise GrillStoreError('each question needs a non-empty id, text and recommended_answer')
        if qid in known:
            raise GrillStoreError(f'question id {qid!r} is already used in this grill')
        known.add(qid)
        new_round.append({'id': qid, 'text': text, 'recommended_answer': recommended})
    rec['rounds'].append(new_round)
    rec['state'] = 'waiting_for_yes'
    rec.pop('summary_message_id', None)
    _write(_path(state_dir, key), rec)
    return rec


def record_answer(state_dir, key, question_id, text, message_id):
    '''Store an answer with the id of the message it came from. The state does not change.'''
    key = _key(key)
    rec = _require(state_dir, key)
    if rec['state'] in TERMINAL_STATES:
        raise GrillStoreError(f'the grill in {key} is {rec["state"]}; it takes no answers')
    if message_id is None or not str(message_id).strip():
        raise GrillStoreError('an answer needs the id of the message it came from')
    if not _is_str(question_id) or question_id not in _question_ids(rec):
        raise GrillStoreError(f'question id {question_id!r} is not in the grill in {key}')
    if not _is_str(text) or not text.strip():
        raise GrillStoreError('an answer needs text')
    rec['answers'].append({'question_id': question_id, 'text': text, 'message_id': str(message_id)})
    _write(_path(state_dir, key), rec)
    return rec


def set_state(state_dir, key, new_state):
    '''Move an open grill to waiting_for_yes, handed_over or sent_back. Use stop_grill to stop one.'''
    key = _key(key)
    if new_state not in STATES or new_state == 'stopped':
        raise GrillStoreError(f'{new_state!r} is not a state set_state can take; use stop_grill to stop a grill')
    rec = _require(state_dir, key)
    if rec['state'] in TERMINAL_STATES:
        raise GrillStoreError(f'the grill in {key} is {rec["state"]} and cannot change')
    rec['state'] = new_state
    _write(_path(state_dir, key), rec)
    return rec


def stop_grill(state_dir, key, reason):
    '''Stop the open grill in key and keep its file with the reason.'''
    key = _key(key)
    if not _is_str(reason) or not reason.strip():
        raise GrillStoreError('stopping a grill needs a reason')
    rec = _require(state_dir, key)
    if rec['state'] in TERMINAL_STATES:
        raise GrillStoreError(f'the grill in {key} is already {rec["state"]}')
    rec['state'] = 'stopped'
    rec['stop_reason'] = reason
    _write(_path(state_dir, key), rec)
    return rec


def add_note(state_dir, key, author_id, text, message_id):
    '''Keep a remark from a member (or the owner) in the grill, marked with its author. The state does not change.'''
    key = _key(key)
    rec = _require(state_dir, key)
    if rec['state'] in TERMINAL_STATES:
        raise GrillStoreError(f'the grill in {key} is {rec["state"]}; it takes no remarks')
    if not _is_str(text) or not text.strip():
        raise GrillStoreError('a remark needs text')
    rec.setdefault('notes', []).append({'author_id': str(author_id), 'text': text, 'message_id': str(message_id)})
    _write(_path(state_dir, key), rec)
    return rec


def set_summary(state_dir, key, summary_message_id):
    '''Record that the summary was posted as summary_message_id, and wait for the owner's yes to it. Call only after the post.'''
    key = _key(key)
    rec = _require(state_dir, key)
    if rec['state'] in TERMINAL_STATES:
        raise GrillStoreError(f'the grill in {key} is {rec["state"]}; it cannot take a summary')
    if not rec['rounds']:
        raise GrillStoreError('a summary needs at least one round')
    rec['state'] = 'waiting_for_yes'
    rec['summary_message_id'] = str(summary_message_id)
    _write(_path(state_dir, key), rec)
    return rec


def read_open_grill(state_dir, key):
    '''The record of the unfinished grill in key, or None. Raises GrillStoreError for a damaged file.'''
    rec = _load(state_dir, key)
    if rec is None or rec['state'] in TERMINAL_STATES:
        return None
    return rec
