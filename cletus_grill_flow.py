'''The owner's grill in a Discord channel or thread (PIECE 3 of 5).

handle(message, owner_id, send, generate, file_request, state_dir) is called once from cletus_reply's handler, after the freeze
commands and before the ping command and the model. It returns True when the message was a grill step (the rest of the handler
must not see it), False otherwise. With no open grill and no start phrase, plain chat stays plain chat.

Flow:
  start ('grill this' / 'start grilling') -> round 1 posted with recommended answers.
  owner answers ('yes' / 'yes to all' / '2: no, because ...') -> the next round, or the summary when nothing is left.
  summary -> posted in the channel FIRST; only a successful post moves the grill to waiting_for_yes with its message id.
  owner's yes as a reply to that summary -> the whole record goes to the request list (file_request) and the grill is handed over.
  'stop' at any time keeps the record and files nothing. 'send it as it is' posts the summary now.
A bare yes that is not a reply to the summary never hands anything over. A member's message in an open grill is kept as the
member's remark and is not acted on. Nothing reaches the request list before the owner's yes to the summary.
'''
import asyncio
import json
import logging
import os
import re

import cletus_grill_round as grill_round
import cletus_grill_failures as grill_failures
import cletus_grill_store as store
import cletus_orders

log = logging.getLogger('cletus_grill_flow')

GRILL_DIR = os.path.join(os.path.expanduser('~'), '.cletus', 'grills')
START_PHRASES = ('grill this', 'start grilling')
STOP_WORDS = ('stop',)
SUMMARY_NOW = ('send it as it is', 'send it as is', 'summary')
YES_WORDS = ('yes', 'yes to all')
CAN_GRILL_TEXT = ('Yes. I grill an idea round by round: I ask numbered questions, each with a recommended answer, and you answer '
                  'with yes, or by number, for example "2: no, because ...". When nothing is left to ask I post a summary of '
                  'decisions and open points, and nothing goes to the handler until you say yes to that summary. '
                  'Say stop at any time.')
STOPPED_TEXT = 'Stopped. The grill is kept, and nothing goes to the handler.'
SUMMARY_FAILED_TEXT = 'The summary could not be posted, so nothing was handed over. Say "summary" to try again.'
ROUND_FAILED_TEXT = 'I could not make the next round. Say "summary" to post what we have, or "stop".'
HANDOVER_FAILED_TEXT = 'I could not file the request, so the grill is still open. Say yes to the summary to try again.'
DAMAGED_TEXT = 'The grill record in this channel cannot be read, so nothing was changed.'

_NUMBERED = re.compile(r'^\s*(\d+)\s*[:)]\s*(.*\S)\s*$')


def _key(message):
    return str(message.channel.id)


def _latest_round(rec):
    return rec['rounds'][-1] if rec.get('rounds') else []


def _answered_ids(rec):
    return {a['question_id'] for a in rec.get('answers', [])}


def _decisions(rec):
    texts = {}
    for a in rec.get('answers', []):
        texts.setdefault(a['question_id'], []).append(a['text'])
    lines = []
    for rnd in rec.get('rounds', []):
        for q in rnd:
            if q['id'] in texts:
                lines.append(f"- {q['text']} -> {'; '.join(texts[q['id']])}")
            else:
                lines.append(f"- {q['text']} -> open (recommended: {q['recommended_answer']})")
    return lines


def summary_text(rec):
    '''The summary posted in the channel: decisions, open points, and the ask for the owner's yes.'''
    lines = [f"Summary of the grill: {rec['idea']}", '']
    lines += ['Decisions and open points:'] + (_decisions(rec) or ['- none yet'])
    for note in rec.get('notes', []):
        lines.append(f"Member remark (not decided by the owner): {note['text']}")
    lines += ['', 'Reply yes to this message to send the idea to the handler, or stop to keep it here.']
    return '\n'.join(lines)


def round_text(questions):
    lines = []
    for n, q in enumerate(questions, 1):
        lines.append(f"{n}. {q['text']}")
        lines.append(f"Recommended: {q['recommended_answer']}")
    lines += ['', 'Reply yes to take the recommended answers, or number and answer, for example "2: no, because ...".']
    return '\n'.join(lines)


async def _next_round(message, state_dir, key, rec, send, generate):
    result = grill_round.next_round(rec, generate)
    if result['status'] == 'round':
        rec = store.add_round(state_dir, key, result['questions'])
        await send(message, round_text(result['questions']))
        return True
    if result['status'] == 'nothing_left':
        return await _summary(message, state_dir, key, rec, send)
    error = result.get('error') or ''
    log.warning('grill round failed: %s', error)
    if error.startswith(grill_round.GENERATE_RAISED):
        await send(message, ROUND_FAILED_TEXT)
        return True
    kind = grill_failures.KIND_ALL_REPEATS if error == grill_round.REPEAT_WHY else grill_failures.KIND_UNREADABLE_TWICE
    round_id = '%s:%d' % (key, len(rec.get('rounds', [])) + 1)
    try:
        grill_failures.record_failure(state_dir, round_id, kind, [q['id'] for q in _latest_round(rec)])
    except OSError:
        log.exception('could not write the grill failure ledger; the round is still passed on')
    await send(message, grill_failures.PASSING_ON_LINE)
    return True


async def _summary(message, state_dir, key, rec, send):
    '''Post the summary first. Only a posted summary moves the grill to waiting_for_yes.'''
    try:
        posted = await send(message, summary_text(rec))
    except Exception:
        log.exception('Cletus could not post the grill summary')
        return True
    mid = getattr(posted, 'id', None)
    if mid is None:
        log.error('the grill summary was not confirmed by the channel; the grill stays open')
        return True
    store.set_summary(state_dir, key, mid)
    return True


async def _hand_over(message, state_dir, key, rec, send, file_request):
    words = rec['idea']
    try:
        await asyncio.to_thread(file_request, message, words, history=json.dumps(rec, ensure_ascii=False, indent=2),
                                title='grill: ' + rec['idea'][:80])
    except Exception:
        log.exception('Cletus could not file the grilled request')
        await send(message, HANDOVER_FAILED_TEXT)
        return True
    store.set_state(state_dir, key, 'handed_over')
    return True


def _record_numbered(message, state_dir, key, rec, text):
    '''Map "2: no, because ..." to the second question of the latest round. Returns True when at least one was recorded.'''
    qs = _latest_round(rec)
    done = False
    for line in text.splitlines():
        m = _NUMBERED.match(line)
        if not m:
            continue
        n = int(m.group(1))
        if 1 <= n <= len(qs):
            store.record_answer(state_dir, key, qs[n - 1]['id'], m.group(2), message.id)
            done = True
    return done


async def handle(message, owner_id, send, generate, file_request, state_dir=GRILL_DIR):
    text = (message.content or '').strip()
    low = text.casefold()
    key = _key(message)
    is_owner = cletus_orders.is_owner(message, owner_id)
    try:
        rec = store.read_open_grill(state_dir, key)
    except store.GrillStoreError:
        log.exception('grill record cannot be read')
        if is_owner:
            await send(message, DAMAGED_TEXT)
            return True
        return False

    if not is_owner:
        if rec is not None and rec['state'] in store.OPEN_STATES and text:
            store.add_note(state_dir, key, message.author.id, text, message.id)
        return False

    if rec is None:
        if 'grill' in low and ('can you' in low or 'able to' in low):
            await send(message, CAN_GRILL_TEXT)
            return True
        if low.startswith(START_PHRASES):
            rec = store.start_grill(state_dir, key, text, str(owner_id))
            return await _next_round(message, state_dir, key, rec, send, generate)
        return False

    if low in STOP_WORDS:
        store.stop_grill(state_dir, key, 'the owner said stop')
        await send(message, STOPPED_TEXT)
        return True

    if rec['state'] == 'waiting_for_yes' and rec.get('summary_message_id'):
        reply_to = getattr(getattr(message, 'reference', None), 'message_id', None)
        if low == 'yes' and str(reply_to) == str(rec['summary_message_id']):
            return await _hand_over(message, state_dir, key, rec, send, file_request)
        return False

    if low in SUMMARY_NOW:
        return await _summary(message, state_dir, key, rec, send)
    if low in YES_WORDS:
        qs = _latest_round(rec)
        answered = _answered_ids(rec)
        for q in qs:
            if q['id'] not in answered:
                store.record_answer(state_dir, key, q['id'], q['recommended_answer'], message.id)
        return await _next_round(message, state_dir, key, store.read_open_grill(state_dir, key), send, generate)
    if _record_numbered(message, state_dir, key, rec, text):
        return await _next_round(message, state_dir, key, store.read_open_grill(state_dir, key), send, generate)
    return False
