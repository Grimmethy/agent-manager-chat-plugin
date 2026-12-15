'''Whose words are an order (guardrails FF-1).

Only the owner's Discord account, matched by its numeric id, can give Cletus an order: never a display name, a role or what
a message says about itself. Inside the owner's own message, quoted, pasted-as-code and forwarded text is information.
Anything that changes something on an owner's say-so asks order_words() first.
'''
import re

_CODE_BLOCK = re.compile(r'```.*?(```|\Z)', re.S)

PASS_MARKER = 'PASS:'
PASS_INSTRUCTION = (
    f'Only if the owner is asking for something you cannot do yourself (look up more than the status report and earlier '
    f'messages hold, change, build, fix or file something), end your answer with one extra line starting "{PASS_MARKER}" '
    'that says in one short sentence what is asked. Never write it for chat that asks for nothing, and never say yourself '
    'that you passed it on: a line saying so is added for you.'
)
PASSED = '(Passed to my handler.)'
QUEUED = '(Queued for my handler. No handler is waiting right now, so it is not picked up yet.)'
NOT_PASSED = '(I could not pass that on to my handler.)'


def split_pass(reply):
    '''Take the PASS line(s) out of a reply. Returns (reply without them, whether there was one).'''
    kept = [line for line in reply.split('\n') if not line.strip().strip('*_ ').upper().startswith(PASS_MARKER)]
    return '\n'.join(kept).strip(), len(kept) != len(reply.split('\n'))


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


def order_words(message, owner_id):
    '''What the owner themself said in this message, or '' when it holds no order.'''
    flags = getattr(message, 'flags', None)
    if not is_owner(message, owner_id) or getattr(flags, 'forwarded', False):
        return ''
    return own_words(message.content)
