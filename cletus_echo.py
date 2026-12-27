'''A reply never starts by repeating the message it answers (awake FF-11), and is never an earlier reply posted again.

guard() wraps the model call. A reply that opens with the whole message is cut to what follows; with nothing left the model is
asked once more, and if it only repeats again a fixed line is posted instead. A draft that is
nearly one of Cletus's own earlier posts is treated the same way, unless the message asks for it again. Lines only the code reads (PASS, VOICE NOTE) are
kept, so a request is still passed on.
'''
import difflib
import logging
import re
import unicodedata

import cletus_history
import cletus_orders

log = logging.getLogger('cletus_echo')

MIN_ECHO_WORDS = 4  # shorter messages ("hi", "yes please") open ordinary replies too
AGAIN = 'Your draft only repeated the message back. Do not repeat it: answer it.'
NOTICE = '(I only repeated your message back instead of answering it, so I did not post that. Please try again.)'
REPEAT_MIN_CHARS = 80  # "Yes, will do." may rightly be said twice
REPEAT_RATIO = 0.9  # the same post with a few words added or changed
POSTED_AGAIN = 'Your draft is one of your earlier replies again. Do not post it. Answer the newest message and say only what is new.'
REPEAT_NOTICE = '(I only had one of my earlier replies again, not an answer to this message, so I did not post it. Please try again.)'
MIN_LINE_CHARS = 40  # shorter lines ("Yes.", "Thanks!") are common to any reply
LINE_RATIO = 0.9  # a line of the same words with a few changed
_CLOSER_WINDOW = 5  # the last this many replies are checked for a repeated closing question
REPEAT_BLOCK_LINES = 4  # a run of this many long lines that each nearly match an earlier post counts as a repost

_MENTION = re.compile(r'<@[!&]?\d+>')
_CONTROL = re.compile(r'^\W*(?:PASS|VOICE NOTE):', re.I)
_WRAP = r'[*_"“”\'`]*'
_ASKS_AGAIN = re.compile(r'\b(?:repeat|resend|(?:say|post|send) (?:that|it) again)\b', re.I)
# Lines that differ between two posts of the same answer: quotes, links, the lines code reads and the notes code adds.
_NOT_ITS_WORDS = re.compile(r'>|https?://\S+$|\(.*\)$|\W*(?:PASS|VOICE NOTE):', re.I)


_LIST_MARK = re.compile(r'(?m)^[ \t]*\d+[.)][ \t]+')
_NUMBER = re.compile(r'\d+(?:[.,:/-]\d+)*')


def numbers(text):
    '''The numbers of `text` in order. A list marker at the start of a line is not a number; a date, a time or 1,200 stays whole.'''
    text = cletus_orders.strip_pass_notes(text)[0]
    return _NUMBER.findall(_LIST_MARK.sub('', text))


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


def _closer_key(s):
    '''`s` lowercased, with punctuation, symbols, emoji and joiners removed and whitespace collapsed.'''
    kept = ''.join(ch for ch in s.lower() if unicodedata.category(ch)[0] not in 'PS' and unicodedata.category(ch) not in ('Cf', 'Mn', 'Cs'))
    return ' '.join(kept.split())


def _split_closer(text):
    '''(head, tail): the last sentence of `text` and what comes before it, ignoring trailing emoji and spaces.'''
    body = text.rstrip()
    while body and unicodedata.category(body[-1]) in ('So', 'Sk', 'Mn', 'Cf', 'Zs'):
        body = body[:-1].rstrip()
    matches = list(re.finditer(r'(?<=[.!?])\s+', body))
    if not matches:
        return '', body
    last = matches[-1]
    return body[:last.start()], body[last.end():]


def drop_repeated_closer(text, recent_replies):
    '''`text` without its last sentence when that sentence is a question that is the final question of one of the last
    _CLOSER_WINDOW entries of `recent_replies`. Otherwise `text` unchanged.'''
    if not recent_replies:
        return text
    head, tail = _split_closer(text)
    if not tail.endswith('?'):
        return text
    key = _closer_key(tail)
    if not key:
        return text
    for entry in recent_replies[-_CLOSER_WINDOW:]:
        _, entry_tail = _split_closer(entry)
        if _closer_key(entry_tail) == key:
            return head.rstrip() or text
    return text


def _words(text):
    text = cletus_orders.strip_pass_notes(text)[0]
    return ' '.join(' '.join(line for line in text.split('\n') if not _NOT_ITS_WORDS.match(line.strip())).lower().split())


def asks_again(said):
    '''True when `said` asks Cletus to say an earlier reply again.'''
    return _ASKS_AGAIN.search(said or '') is not None


def repeats(reply, history, said):
    '''True when `reply` is nearly one of Cletus\'s own posts in `history` and `said` did not ask for it again.'''
    draft = _words(reply)
    if len(draft) < REPEAT_MIN_CHARS or asks_again(said):
        return False
    nums = numbers(reply)
    for post in cletus_history.own_posts(history):
        if numbers(post) != nums:
            continue
        same = difflib.SequenceMatcher(None, _words(post), draft, autojunk=False)
        if same.real_quick_ratio() >= REPEAT_RATIO and same.quick_ratio() >= REPEAT_RATIO and same.ratio() >= REPEAT_RATIO:
            return True
    return False


def _long_lines(text):
    '''The lines the block check compares: not blank, not quoted, not a heading or a note, and not short.'''
    text = cletus_orders.strip_pass_notes(text)[0]
    lines = []
    for line in text.split('\n'):
        line = line.strip()
        if len(line) >= MIN_LINE_CHARS and not line.startswith(('>', '#')) and not _NOT_ITS_WORDS.match(line):
            lines.append(' '.join(line.lower().split()))
    return lines


def block_repeats(reply, history, said):
    '''True when at least REPEAT_BLOCK_LINES long lines of `reply` in a row each nearly match a line of one of Cletus\'s own posts
    in `history`, and `said` did not ask for it again. Catches a repeated block under a new opening.'''
    if asks_again(said):
        return False
    draft = _long_lines(reply)
    if len(draft) < REPEAT_BLOCK_LINES:
        return False
    for post in cletus_history.own_posts(history):
        earlier = _long_lines(post)
        run = 0
        for line in draft:
            run = run + 1 if any(numbers(line) == numbers(old) and difflib.SequenceMatcher(None, line, old, autojunk=False).ratio() >= LINE_RATIO for old in earlier) else 0
            if run >= REPEAT_BLOCK_LINES:
                return True
    return False


def _says_something(reply):
    return any(line.strip() and not _CONTROL.match(line.strip()) for line in reply.split('\n'))


def _redraft(prompt, why):
    head, mark, tail = prompt.rpartition('\n\nCletus:')
    return f'{head}\n\n({why}){mark}{tail}' if mark else f'{prompt}\n\n({why})'


def guard(generate, said, history=''):
    '''`generate` for one message whose words are `said`, after the earlier messages `history`.'''
    def guarded(prompt, **kwargs):
        ask = prompt
        for _attempt in range(2):
            answer = generate(ask, **kwargs)
            reply = (answer.get('response') or '').strip()
            cut = strip_echo(reply, said)
            again = repeats(cut, history, said) or block_repeats(cut, history, said)
            if again:
                log.warning('Cletus drafted an earlier reply again')
                why, notice = POSTED_AGAIN, REPEAT_NOTICE
            elif cut == reply:
                return answer
            else:
                log.warning('Cletus repeated the message back (%s)', 'cut' if _says_something(cut) else 'nothing else said')
                if _says_something(cut):
                    return dict(answer, response=cut)
                why, notice = AGAIN, NOTICE
            ask = _redraft(prompt, why)
        kept = '\n'.join(line for line in cut.split('\n') if _CONTROL.match(line.strip()))
        return dict(answer, response=f'{notice}\n{kept}'.strip())

    return guarded
