'''Whose words are an order (guardrails FF-1).

Only the owner's Discord account, matched by its numeric id, can give Cletus an order: never a display name, a role or what
a message says about itself. Inside the owner's own message, quoted, pasted-as-code and forwarded text is information.
Anything that changes something on an owner's say-so asks order_words() first.
'''
import re

_CODE_BLOCK = re.compile(r'```.*?(```|\Z)', re.S)

PASS_MARKER = 'PASS:'
PASS_INSTRUCTION = (
    'When the owner asks you for something you cannot answer or do from what you are given (a question whose answer you do '
    'not know, a name or thing you do not recognise, or something to look up, change, build, fix or file), say plainly what '
    f'you do not know or cannot do, and end your answer with one extra line starting "{PASS_MARKER}" that says in one short '
    'sentence what is asked, naming the thing in full (the item, the file, the name) and never a bare "it", "them" or "that". Write that line only when you pass a request to my handler. Never write it for chat that asks '
    'for nothing or when your answer already covers what was asked, and never say yourself that you passed it on: a line '
    'saying so is added for you.'
)
_ACTION_STEMS = r'fil(?:e|es|ed|ing)|build(?:s|ing)?|fix(?:es|ed|ing)?|chang(?:e|es|ed|ing)|sen[dt](?:s|ing)?|mark(?:s|ed|ing)?|look(?:s|ed|ing)?\s+up'
ACTION_RE = re.compile(r'\b(?:' + _ACTION_STEMS + r')\b', re.I)
PROMISE_RE = re.compile(r'\bI(?:[\x27\u2019]ll|\s+will|[\x27\u2019]m\s+going\s+to|\s+am\s+going\s+to)\b[^.!?\n]*?\b(?:' + _ACTION_STEMS + r')\b', re.I)
PASSED = '(Passed to my handler. The handler chat is open.)'
QUEUED = '(Passed to my handler. The handler chat is closed, so it is not picked up yet.)'
NOT_PASSED = '(This was not recorded: I could not pass that on to my handler.)'
ACK_AHEAD_TEXT = '(There are {} jobs ahead of you.)'
ACK_FAILED_TEXT = '(I could not get an answer.)'


_PASS_NOTE = re.compile(r'[ \t]*\(\s*(?:passed to my handler|queued for my handler|i could not pass that on|this was not recorded)[^)]*\)', re.I)


def strip_pass_notes(text):
    '''Take out "(Passed to my handler.)" and its like, which only the code may add: the model copies them from the channel.
    Returns (text without them, whether there was one).'''
    cleaned, found = _PASS_NOTE.subn('', text or '')
    return cleaned.strip(), bool(found)


def _is_pass(line):
    return line.strip().strip('*_ ').upper().startswith(PASS_MARKER)


def pass_sentence(reply):
    '''What the PASS line(s) of a reply say is asked, or None when nothing is asked: no PASS line, an empty one, or one whose
    only words are function words and bare pronouns (it, them, that...), so the handler could not tell what to do.'''
    said = ' '.join(line.strip().strip('*_ ')[len(PASS_MARKER):].strip('*_ ') for line in (reply or '').split('\n') if _is_pass(line)).strip()
    filler = {'the', 'a', 'an', 'to', 'please', 'do', 'fix', 'check', 'look', 'up', 'it', 'them', 'that', 'this', 'those', 'these', 'they', 'is', 'for', 'me', 'on', 'and', 'or', 'of', 'with', 'in'}
    if not [word for word in re.findall(r"[a-z0-9']+", said.lower()) if word not in filler]:
        return None
    return said


def split_pass(reply):
    '''Take the PASS line(s) out of a reply. Returns (reply without them, whether there was one).'''
    kept = [line for line in reply.split('\n') if not _is_pass(line)]
    return '\n'.join(kept).strip(), len(kept) != len(reply.split('\n'))


_HANDLER_WORD = re.compile(r'\bhandler\b', re.I)
_HANDLER_VERB = re.compile(r'\b(?:ask|tell|get|have|let|pass|send|call)\b', re.I)


def _asks_handler(owner_text):
    '''True when the owner words name the handler together with a verb of asking or telling. Questions about the handler
    ("who is your handler?") have no such verb and do not count.'''
    text = str(owner_text or '')
    return bool(_HANDLER_WORD.search(text) and _HANDLER_VERB.search(text))


_LOOKUP_RE = re.compile(r'\b(?:check|find|show|list|look\s+up)\b', re.I)


def owner_order_is_request(words):
    '''True when the owner words ask for an action or a lookup. A plain question ("who is your handler?") has neither and is False.'''
    text = str(words or '')
    return bool(text.strip() and (ACTION_RE.search(text) or _LOOKUP_RE.search(text)))


def needs_pass(owner_text, reply):
    '''True when an owner request, or a promise to act, is answered without a PASS line, so the handler must be told.'''
    reply = str(reply or '')
    if _asks_handler(owner_text):
        return True
    if split_pass(reply)[1]:
        return False
    return bool(ACTION_RE.search(str(owner_text or '')) or PROMISE_RE.search(strip_pass_notes(reply)[0]))


def is_owner(message, owner_id):
    '''True for a message typed by the configured owner account. With no owner id set nobody is the owner.'''
    owner = str(owner_id or '').strip()
    author = message.author
    return bool(owner) and not author.bot and not getattr(message, 'webhook_id', None) and str(author.id) == owner


def own_words(text):
    '''The text without code blocks and quoted lines. ">>> " quotes everything after it.'''
    kept = []
    for line in _CODE_BLOCK.sub('\n', text or '').split('\n'):
        plain = line.lstrip()
        if plain.startswith('>>> '):
            break
        if not plain.startswith('> '):
            kept.append(line)
    return '\n'.join(kept).strip()


def order_words(message, owner_id, text=None):
    '''What the owner themself said in this message, or '' when it holds no order. text, when given, is the message's text
    (its message.txt when Discord attached long text).'''
    flags = getattr(message, 'flags', None)
    if not is_owner(message, owner_id) or getattr(flags, 'forwarded', False):
        return ''
    return own_words(message.content if text is None else text)
