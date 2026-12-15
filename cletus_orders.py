'''Whose words are an order (guardrails FF-1).

Only the owner's Discord account, matched by its numeric id, can give Cletus an order: never a display name, a role or what
a message says about itself. Inside the owner's own message, quoted, pasted-as-code and forwarded text is information.
Anything that changes something on an owner's say-so asks order_words() first.
'''
import re

_CODE_BLOCK = re.compile(r'```.*?(```|\Z)', re.S)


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
