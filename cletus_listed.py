'''Listed-member rule: decide whether Cletus answers a listed member's message in a channel without a mention.

load_table(path) reads a JSON file mapping channel id (string) to a list of member ids (strings). Any problem with the
file -- missing, unreadable, bad JSON, or wrong types -- logs one ERROR on the 'cletus_reply' logger that names the path
and reason only (never the contents) and returns {}.

answers_unaddressed(message, bot_user_id, listed) returns True only when the message is from a listed member in a listed
channel, mentions nobody but the bot, and is either not a reply or a reply to one of the bot's messages. Unresolvable
replies fail closed (False).
'''
import json
import logging

log = logging.getLogger('cletus_reply')


def load_table(path):
    '''Read the listed-member table at path. Returns {} and logs one ERROR when the file cannot be used.'''
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except OSError:
        log.error('listed-member table %s could not be read', path)
        return {}
    except ValueError:
        log.error('listed-member table %s is not valid JSON', path)
        return {}
    if not isinstance(data, dict) or not all(
            isinstance(channel, str) and isinstance(members, list) and all(isinstance(m, str) for m in members)
            for channel, members in data.items()):
        log.error('listed-member table %s has the wrong shape', path)
        return {}
    return data


def answers_unaddressed(message, bot_user_id, listed):
    '''True when Cletus should answer this message without a mention, under the listed-member rule.'''
    bot_id = str(bot_user_id or '')
    if not bot_id:
        return False
    author = getattr(message, 'author', None)
    author_id = str(getattr(author, 'id', ''))
    if author_id == bot_id or getattr(author, 'bot', False):
        return False
    channel_id = str(getattr(getattr(message, 'channel', None), 'id', ''))
    if channel_id not in listed:
        return False
    if author_id not in {str(m) for m in listed[channel_id]}:
        return False
    for user in getattr(message, 'mentions', None) or []:
        if str(getattr(user, 'id', '')) != bot_id:
            return False
    reference = getattr(message, 'reference', None)
    if reference is not None:
        replied_to = getattr(reference, 'resolved', None) or getattr(reference, 'cached_message', None)
        if replied_to is None:
            return False
        replied_id = str(getattr(getattr(replied_to, 'author', None), 'id', ''))
        if replied_id != bot_id:
            return False
    return True
