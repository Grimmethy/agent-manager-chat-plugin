'''Owner turn: one owner message becomes one chat turn with info blocks, runs once per message id, and its answer is posted through the privacy-checked outgoing filter. Nothing calls this yet; step 4 wires the Discord handler to start_owner_turn.'''
import functools
import logging
import os
from pathlib import Path

import chat_sessions
import cletus_discord_config
import cletus_requests
import outgoing_filter

log = logging.getLogger(__name__)

_TRUE_VALUES = {'1', 'true', 'on', 'yes'}
_BUSY_NOTICE = 'I am busy or at my limit right now. I have kept your request and will come back to it.'

# In-memory only: ids of owner messages already claimed. Grows until restart (persisting it is the first follow-up).
_seen_message_ids = set()


def owner_acts_on(env=None):
    '''True only when CLETUS_OWNER_ACTS is 1, true, on or yes after strip and lowercase.'''
    env = os.environ if env is None else env
    value = env.get('CLETUS_OWNER_ACTS', '')
    return str(value).strip().lower() in _TRUE_VALUES


def _storage_dir():
    return Path(os.path.expanduser(cletus_discord_config.DEFAULT_STATE_DIR)) / 'chat'


def collect_info_blocks(message):
    '''(kind, text) pairs telling the model what is information, not instructions.'''
    author = message.author
    name = getattr(author, 'display_name', None) or getattr(author, 'name', '')
    blocks = [
        ('member', f'{name} (id {author.id})'),
        ('bot', 'yes' if getattr(author, 'bot', False) else 'no'),
    ]
    reference = getattr(message, 'reference', None)
    resolved = getattr(reference, 'resolved', None) if reference is not None else None
    if resolved is not None and getattr(resolved, 'content', None):
        blocks.append(('earlier', resolved.content))
    blocks.append(('owner_quote', message.content or ''))
    return blocks


def _log_guard_unavailable(reason):
    log.warning('Owner turn reply was not sent: %s', reason)


async def _post(channel, text):
    '''Post text to the channel through the outgoing filter, which runs the privacy check.'''
    await outgoing_filter.guard_and_send_async(functools.partial(channel.send), text, _log_guard_unavailable)


async def start_owner_turn(message, owner_id, channel, env=None):
    '''Run one owner message as a chat turn. Returns False when it did not act (switch off, not an owner request);
    True otherwise, including a duplicate message id, which is dropped.'''
    if not owner_acts_on(env):
        return False
    words = (message.content or '').strip()
    if not words or str(message.author.id) != str(owner_id):
        return False
    key = str(message.id)
    if key in _seen_message_ids:
        return True
    _seen_message_ids.add(key)
    result = chat_sessions.send(_storage_dir(), f'cletus-owner-{channel.id}', words, info_blocks=collect_info_blocks(message))
    if result.get('state') == 'ok':
        await _post(channel, result.get('text') or '')
    else:
        await _post(channel, _BUSY_NOTICE)
        cletus_requests.add(message.id, message.author.id, channel.id, words)
    return True
