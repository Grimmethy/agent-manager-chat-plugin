'''Answer one member request (step 2 of 3): frozen check, one draft, the privacy gate with one reword, the reply path, or escalation.

handle_member_request runs once per member request handed to it. No timers, polls or sleep loops. The only second model
call is the single reword. Member text and drafts stay in memory: the model and the CEO requests list get them, and the
outcome ledger gets only the message id, outcome and reason (cletus_outcome_ledger.record_outcome).

Collaborators are keyword parameters with production defaults so tests can pass fakes. Nothing here is wired into the
intake yet; that is step 3.
'''
import logging

import cletus_discord_config as cdc
import cletus_freeze
import cletus_member
import cletus_outcome_ledger
import cletus_reply
import cletus_requests
import ollama_client
import outgoing_filter

log = logging.getLogger('cletus_handler')

DRAFT_PROMPT = 'Answer this member message briefly and helpfully.\n\nMember: {text}\n\nCletus:'
REWORD_PROMPT = ('Reword the reply below so it shares no private client details, emails, code or file paths. '
                 'Keep it short and friendly. Reply with the reworded text only.\n\n{draft}')


def _default_draft(text):
    return ollama_client.generate(DRAFT_PROMPT.format(text=text))['response'].strip()


def _default_reword(draft):
    return ollama_client.generate(REWORD_PROMPT.format(draft=draft))['response'].strip()


def _default_privacy_ok(text):
    '''True when the sharing filter finds no category in the text.'''
    verdict = outgoing_filter.check(text)
    return not (getattr(verdict, 'categories', []) or [])


def _unwired_send(text):
    raise RuntimeError('no reply sender is wired to the member answer path yet')


def _unwired_file_task(description, due_date):
    raise RuntimeError('no task filer is wired to the member answer path yet')


def status_text(message_id, outcome, reason):
    '''The one-line status for a request, for the status strip and error status.'''
    return f'Member request {message_id}: {outcome} ({reason})'


def _send(send, text, message_id):
    try:
        send(text)
        return True
    except Exception:
        log.exception('Member request %s: send failed', message_id)
        return False


def _escalate(message_id, message_text, why, requests_add, asker, asker_id, channel_id):
    '''Put the request on the CEO's list. Returns the (outcome, reason) for it.'''
    try:
        requests_add(message_id, asker_id, channel_id, message_text, asker=asker)
    except Exception as exc:
        log.error('Member request %s: escalation to the CEO failed after %s (%s)', message_id, why, type(exc).__name__)
        cdc.set_status('error', status_text(message_id, 'declined', 'escalation_failed'))
        return 'declined', 'escalation_failed'
    return 'asked', 'escalated_to_ceo'


def _decide(message_id, message_text, *, is_frozen, generate, reword, privacy_ok, send, file_task,
            requests_add, held_notice, asker, asker_id, channel_id):
    '''Compute (outcome, reason) for one request. Sends nothing when frozen or when the privacy gate blocks twice.'''
    if is_frozen():
        return 'no-action', 'frozen'

    try:
        draft = generate(message_text)
    except Exception:
        log.exception('Member request %s: draft generation failed', message_id)
        return _escalate(message_id, message_text, 'generation_failed', requests_add, asker, asker_id, channel_id)
    if not draft or not str(draft).strip():
        log.error('Member request %s: the draft was empty', message_id)
        return _escalate(message_id, message_text, 'generation_failed', requests_add, asker, asker_id, channel_id)

    reason = 'answered'
    try:
        passed = privacy_ok(draft)
    except Exception:
        log.exception('Member request %s: privacy check failed', message_id)
        return 'declined', 'privacy_blocked'
    if not passed:
        try:
            draft = reword(draft)
            passed = privacy_ok(draft)
        except Exception:
            log.exception('Member request %s: reword or re-check failed', message_id)
            passed = False
        if not passed:
            log.error('Member request %s: privacy check blocked the draft and the reword', message_id)
            return 'declined', 'privacy_blocked_after_reword'
        reason = 'reworded_after_privacy_block'

    filing = {'failed': False}

    def file_wrapper(**kwargs):
        try:
            return file_task(**kwargs)
        except Exception:
            filing['failed'] = True
            raise

    # The draft is already approved above, so the generate and privacy arguments just hand it back.
    # answer_member folds failures into None; filing_failed covers every None.
    reply = cletus_member.answer_member(message_text, lambda _text: draft, lambda _text: True, file_wrapper)
    if reply is None:
        log.error('Member request %s: answer_member returned nothing (filing failed=%s)', message_id, filing['failed'])
        return _escalate(message_id, message_text, 'filing_failed', requests_add, asker, asker_id, channel_id)

    try:
        notice = held_notice(reply, message_id)
    except Exception:
        log.exception('Member request %s: held check failed', message_id)
        return _escalate(message_id, message_text, 'held_check_failed', requests_add, asker, asker_id, channel_id)
    if notice is not None:
        if not _send(send, notice, message_id):
            return _escalate(message_id, message_text, 'send_failed', requests_add, asker, asker_id, channel_id)
        return 'declined', 'held_by_safety_check'

    if not _send(send, reply, message_id):
        return _escalate(message_id, message_text, 'send_failed', requests_add, asker, asker_id, channel_id)
    return 'answered', reason


def handle_member_request(message_id, message_text, *, is_frozen=cletus_freeze.is_frozen,
                          generate=_default_draft, reword=_default_reword, privacy_ok=_default_privacy_ok,
                          send=_unwired_send, file_task=_unwired_file_task,
                          requests_add=cletus_requests.add, held_notice=cletus_reply.held_notice,
                          record_outcome=cletus_outcome_ledger.record_outcome,
                          asker='member', asker_id='', channel_id=''):
    '''Answer one member request. Returns {outcome, reason, message_id}; the ledger gets the same outcome and reason.'''
    outcome, reason = _decide(
        message_id, message_text, is_frozen=is_frozen, generate=generate, reword=reword, privacy_ok=privacy_ok,
        send=send, file_task=file_task, requests_add=requests_add, held_notice=held_notice,
        asker=asker, asker_id=asker_id, channel_id=channel_id)
    record_outcome(message_id, outcome, reason)
    return {'outcome': outcome, 'reason': reason, 'message_id': message_id}
