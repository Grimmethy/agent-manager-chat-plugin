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
MIN_SENTENCE_WORDS = 10  # a drafted sentence is checked against other speakers' sentences only from this many words
SPEECH_RATIO = 0.85  # a drafted sentence that nearly matches another speaker's sentence about their own system
_SENTENCE_BREAK = re.compile(r'(?<=[.!?])\s+|\n+')
_ASKS_QUOTE = re.compile(r'\b(?:quote|verbatim|word for word|exact words)\b', re.I)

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


def asks_quote(said):
    '''True when `said` asks Cletus to quote something.'''
    return _ASKS_QUOTE.search(said or '') is not None


def _sentences(text):
    '''The sentences of `text`, leaving out quoted lines (starting with ">").'''
    kept = '\n'.join(line for line in (text or '').split('\n') if not line.lstrip().startswith('>'))
    return [s.strip() for s in _SENTENCE_BREAK.split(kept) if s.strip()]


def _norm(s):
    return ' '.join(s.lower().split())


def restated_speech(text, history, said):
    '''[(sentence, ratio, label)] for each sentence of `text` of MIN_SENTENCE_WORDS words or more that nearly matches (SPEECH_RATIO)
    a sentence in `history` said by someone other than the owner or Cletus. A `said` that asks for a repeat or a quote turns this off.'''
    if asks_again(said) or asks_quote(said):
        return []
    others = []
    parts = cletus_history._SPEAKER.split(history or '')
    for label, words in zip(parts[1::2], parts[2::2]):
        if label == 'owner' or label.startswith('you (Cletus)'):
            continue
        others.extend((label, _norm(s)) for s in _sentences(words) if len(_norm(s).split()) >= MIN_SENTENCE_WORDS)
    found = []
    for sentence in _sentences(text):
        key = _norm(sentence)
        if len(key.split()) < MIN_SENTENCE_WORDS:
            continue
        best = None
        for label, other in others:
            ratio = difflib.SequenceMatcher(None, key, other, autojunk=False).ratio()
            if ratio >= SPEECH_RATIO and (best is None or ratio > best[0]):
                best = (ratio, label)
        if best:
            found.append((sentence, best[0], best[1]))
    return found


def _speech_note(found):
    labels = []
    for _sentence, _ratio, label in found:
        if label not in labels:
            labels.append(label)
    who = ' and '.join(labels)
    return (f'Those sentences are said by {who} about their own system, not facts about ours. '
            'Do not state them as facts about ours: say what our pages say, or say you do not know.')


def _drop_sentences(text, sentences):
    out = text
    for sentence in sentences:
        out = out.replace(sentence, '')
    return '\n'.join(line.strip() for line in out.split('\n') if line.strip())


def _redraft(prompt, why):
    head, mark, tail = prompt.rpartition('\n\nCletus:')
    return f'{head}\n\n({why}){mark}{tail}' if mark else f'{prompt}\n\n({why})'


def _filter_closer(result, recent_replies):
    '''`result` with its last sentence dropped when it repeats a closing question of a recent reply; logs the removed sentence once.'''
    if not recent_replies:
        return result
    text = result.get('response') or ''
    kept = drop_repeated_closer(text, recent_replies)
    if kept == text:
        return result
    removed = text[len(kept):].strip()
    log.info('Cletus dropped a repeated closing question: %s', removed)
    return dict(result, response=kept)


def guard(generate, said, history='', recent_replies=None):
    '''`generate` for one message whose words are `said`, after the earlier messages `history`. `recent_replies` (optional) are Cletus's recent replies whose closing questions are not repeated.'''
    def guarded(prompt, **kwargs):
        ask = prompt
        warned = False
        for _attempt in range(2):
            answer = generate(ask, **kwargs)
            reply = (answer.get('response') or '').strip()
            cut = strip_echo(reply, said)
            again = repeats(cut, history, said) or block_repeats(cut, history, said)
            if again:
                log.warning('Cletus drafted an earlier reply again')
                why, notice = POSTED_AGAIN, REPEAT_NOTICE
            elif cut == reply or _says_something(cut):
                if cut != reply:
                    log.warning('Cletus repeated the message back (%s)', 'cut')
                restated = restated_speech(cut, history, said)
                if not restated:
                    return _filter_closer(answer if cut == reply else dict(answer, response=cut), recent_replies)
                if not warned:
                    warned = True
                    log.warning('Cletus drafted a sentence of another speaker about their own system (ratio %.2f)', restated[0][1])
                if _attempt == 0:
                    ask = _redraft(prompt, _speech_note(restated))
                    continue
                kept_text = _drop_sentences(cut, [sentence for sentence, _ratio, _label in restated])
                if _says_something(kept_text):
                    return _filter_closer(dict(answer, response=kept_text), recent_replies)
                notice = NOTICE
                break
            else:
                log.warning('Cletus repeated the message back (%s)', 'nothing else said')
                why, notice = AGAIN, NOTICE
            ask = _redraft(prompt, why)
        kept = '\n'.join(line for line in cut.split('\n') if _CONTROL.match(line.strip()))
        return dict(answer, response=f'{notice}\n{kept}'.strip())

    return guarded
