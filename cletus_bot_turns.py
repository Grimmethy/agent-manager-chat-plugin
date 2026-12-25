'''Bot turn rule: decide whether Cletus answers a bot's message in a listed channel, with a turn limit so two bots never loop.

load_table(path) reads a JSON file mapping channel id (string) to a list of bot user ids (strings). A missing file means
no bots and logs nothing. Any other problem -- unreadable, bad JSON, or wrong types -- logs one ERROR on the
'cletus_reply' logger that names the path and reason only (never the contents) and returns {}.

BotTurns(table, clock, max_turns=6, gap_seconds=30) tracks, per channel, how many bot messages Cletus has answered since
the last human message. listed() says whether a bot is listed for a channel or a thread of it. decide() answers 'answer',
'close' (once, when the limit is reached) or 'silent'. note_human() resets a channel's count. State is held in memory only;
nothing is persisted and no background timer runs.
'''
import json
import logging
import os

log = logging.getLogger('cletus_reply')


def load_table(path):
    '''Read the listed-bot table at path. A missing file is {} with no log; any other problem logs one ERROR and returns {}.'''
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except OSError:
        log.error('listed-bot table %s could not be read', path)
        return {}
    except ValueError:
        log.error('listed-bot table %s is not valid JSON', path)
        return {}
    if not isinstance(data, dict) or not all(
            isinstance(channel, str) and isinstance(bots, list) and all(isinstance(b, str) for b in bots)
            for channel, bots in data.items()):
        log.error('listed-bot table %s has the wrong shape', path)
        return {}
    return data


class BotTurns:
    '''Per-channel turn limit and gap for bot-to-bot answers.'''

    def __init__(self, table, clock, max_turns=6, gap_seconds=30):
        self.table = table
        self.clock = clock
        self.max_turns = max_turns
        self.gap_seconds = gap_seconds
        self._state = {}

    def listed(self, channel_id, parent_id, author_id):
        '''True when author_id is a listed bot for channel_id, or for parent_id when the message is in a thread of it.'''
        author = str(author_id)
        for key in (channel_id, parent_id):
            if key is None:
                continue
            if author in self.table.get(str(key), []):
                return True
        return False

    def decide(self, channel_id):
        '''Return 'answer', 'close' or 'silent' for a bot message in channel_id. 'answer' records the turn itself.'''
        key = str(channel_id)
        state = self._state.setdefault(key, {'count': 0, 'last_answer': None, 'closed': False})
        if state['count'] >= self.max_turns:
            if not state['closed']:
                state['closed'] = True
                return 'close'
            return 'silent'
        now = self.clock()
        if state['last_answer'] is not None and now - state['last_answer'] < self.gap_seconds:
            return 'silent'
        state['count'] += 1
        state['last_answer'] = now
        return 'answer'

    def note_human(self, channel_id):
        '''A human spoke in channel_id: reset that channel's count, gap and close state. Other channels are untouched.'''
        self._state.pop(str(channel_id), None)
