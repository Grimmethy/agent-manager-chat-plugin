'''Member-reply module (step 1 of 3): answer a member's message with silent failure handling.

Takes a member's message text and three injected dependencies -- a generate callable, a privacy_ok callable, and a
file_task callable -- and returns either a reply string or None. On any failure (privacy check rejects, generation
raises, task filing raises) the function logs an ERROR on the 'cletus_reply' logger and returns None (silence). On
success it files a same-day task describing the reply and returns the generated text.

This module never touches the orders list, never references the owner, and never touches Discord. It exists to be
testable in isolation and to separate the member-reply decision from the owner-reply and gateway wiring that come in
later steps.
'''
import datetime
import logging

log = logging.getLogger('cletus_reply')


def answer_member(message_text, generate, privacy_ok, file_task):
    '''Answer a member's message.

    Parameters
    ----------
    message_text : str
        The member's message text.
    generate : callable
        A callable taking the message text and returning the reply string. Raises on failure.
    privacy_ok : callable
        A callable taking the message text and returning True if the message passes privacy. Raises or returns False
        on failure.
    file_task : callable
        A callable taking description= and due_date= keyword arguments. Raises on failure.

    Returns
    -------
    str or None
        The reply string on success, or None if privacy, generation, or task filing failed.
    '''
    try:
        if not privacy_ok(message_text):
            log.error('Member reply blocked by privacy check: %s', message_text)
            return None
    except Exception:
        log.exception('Member reply privacy check failed')
        return None

    try:
        reply = generate(message_text)
    except Exception:
        log.exception('Member reply generation failed')
        return None

    try:
        file_task(description='Reply to member', due_date=datetime.date.today())
    except Exception:
        log.exception('Member reply task filing failed')
        return None

    return reply
