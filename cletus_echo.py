'''A reply never starts by repeating the message it answers (awake FF-11).

guard() wraps the model call. A reply that opens with the whole message is cut to what follows; with nothing left the model is
asked once more, and if it only repeats again a fixed line is posted instead. Lines only the code reads (PASS, VOICE NOTE) are
kept, so a request is still passed on.
'''
import logging
import re

log = logging.getLogger('cletus_echo')

MIN_ECHO_WORDS = 4  # shorter messages ("hi", "yes please") open ordinary replies too
AGAIN = 'Your draft only repeated the message back. Do not repeat it: answer it.'
NOTICE = '(I only repeated your message back instead of answering it, so I did not post that. Please try again.)'

_MENTION = re.compile(r'<@[!&]?\d+>')
_CONTROL = re.compile(r'^\W*(?:PASS|VOICE NOTE):', re.I)
_WRAP = r'[*_"“”\'`]*'


def strip_echo(reply, said):
    '''`reply` without a copy of `said` at its start. A copy ends at punctuation or at the end of a line.'''
    words = _MENTION.sub(' ', said or '').split()
    if len(words) < MIN_ECHO_WORDS:
        return reply
    words[-1] = words[-1].rstrip('.?!…') or words[-1]
    copy = (r'^[\s>]*' + _WRAP + r'[\s>]+'.join(map(re.escape, words)) + _WRAP
            + r'(?:[.?!…]+' + _WRAP + r'(?=\s|$)|(?=[ \t]*(?:\n|$)))')
    found = re.match(copy, reply, re.I)
    return reply[found.end():].strip() if found else reply


def _says_something(reply):
    return any(line.strip() and not _CONTROL.match(line.strip()) for line in reply.split('\n'))


def _redraft(prompt, why):
    head, mark, tail = prompt.rpartition('\n\nCletus:')
    return f'{head}\n\n({why}){mark}{tail}' if mark else f'{prompt}\n\n({why})'


def guard(generate, said):
    '''`generate` for one message whose words are `said`.'''
    def guarded(prompt, **kwargs):
        ask = prompt
        for _attempt in range(2):
            answer = generate(ask, **kwargs)
            reply = (answer.get('response') or '').strip()
            cut = strip_echo(reply, said)
            if cut == reply:
                return answer
            log.warning('Cletus repeated the message back (%s)', 'cut' if _says_something(cut) else 'nothing else said')
            if _says_something(cut):
                return dict(answer, response=cut)
            ask = _redraft(prompt, AGAIN)
        return dict(answer, response=f'{NOTICE}\n{cut}'.strip())

    return guarded
