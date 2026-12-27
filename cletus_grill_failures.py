'''Ledger of grill rounds that failed (piece 5 of 5).

A round fails with one of two kinds: unreadable_twice (the second reply could not be used) or all_repeats (every question with a
recommended answer repeated a question already in the grill). Each failure is one JSON line in state_dir/grill_failures.jsonl and
holds the reason, the kind, the round id and the ids of the questions the round was built on. It holds no message text.

No model is called here, and nothing here can start a larger model. The handler reads the counts; the escalation rules are not
decided and are not written in this module.
'''
import json
import os

FAILED_REASON = 'grill round failed'
KIND_UNREADABLE_TWICE = 'unreadable_twice'
KIND_ALL_REPEATS = 'all_repeats'
KINDS = (KIND_UNREADABLE_TWICE, KIND_ALL_REPEATS)
LEDGER_NAME = 'grill_failures.jsonl'
PASSING_ON_LINE = 'I could not make this round, so I am passing it on to the handler.'


def ledger_path(state_dir):
    return os.path.join(state_dir, LEDGER_NAME)


def record_failure(state_dir, round_id, kind, what_failed):
    '''Append one failure line and return the record. Any kind other than the two above raises ValueError.'''
    if kind not in KINDS:
        raise ValueError('unknown grill failure kind: %r' % (kind,))
    record = {'reason': FAILED_REASON, 'kind': kind, 'round_id': round_id, 'what_failed': list(what_failed)}
    os.makedirs(state_dir, exist_ok=True)
    with open(ledger_path(state_dir), 'a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')
    return record


def _records(state_dir):
    try:
        with open(ledger_path(state_dir), encoding='utf-8') as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in lines if line.strip()]


def count_by_kind(state_dir):
    '''How many failed rounds of each kind the ledger holds. Zero for each kind when the ledger is missing.'''
    counts = {kind: 0 for kind in KINDS}
    for rec in _records(state_dir):
        if rec.get('kind') in counts:
            counts[rec['kind']] += 1
    return counts
