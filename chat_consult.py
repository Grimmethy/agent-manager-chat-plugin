'''Conversational consult: when a Conversational chat would edit, file, hand off or post, it asks a fitting profession instead.

Pure decisions only: this module reads no service, sends nothing and starts nothing. A caller (the chat turn runner or the concerns tab,
later) hands it the request text and what it knows (the wiki link titles the chat carries, a few context lines, which profession chats
are open, which professions have a profile) and gets back DATA describing the consult to send, or the concern to queue, or why nothing
is sent. Nothing in the chat clients or the Discord handler calls it yet.

A consult reaches only professions inside the system, by their ids in static/professions.json (never the conversational id itself, and
never anything outside): an id that is not in the palette is refused.

The keyword tables below are a starting proposal for the owner to correct; they only choose a profession, they never act.
'''
import json
import os
import re

CONSULT_TAG = '[consult from conversational]'
SENDER = 'conversational'

# What counts as wanting to act. One table: the action kind and the phrases that show it.
ACTION_PHRASES = {
    'edit': ['edit', 'change the', 'modify', 'rewrite', 'fix', 'update the', 'delete', 'rename'],
    'file': ['file a', 'file this', 'file it', 'open a task', 'create a task', 'queue a task', 'log a task'],
    'hand-off': ['hand off', 'hand this', 'pass this to', 'forward this'],
    'post': ['post', 'publish', 'announce', 'tweet', 'send to the channel'],
}

# Which profession a request fits: phrases per profession id. The profession with the most phrases in the request wins; a tie fits none.
FIT_PHRASES = {
    'developer': ['code', 'bug', 'repo', 'test', 'function', 'branch'],
    'security': ['security', 'vulnerability', 'password', 'exploit', 'leak'],
    'operator': ['restart', 'service', 'server', 'node', 'logs'],
    'community-manager': ['friend', 'community', 'welcome', 'discord', 'member'],
    'creative': ['picture', 'image', 'story', 'character', 'colour', 'palette'],
    'marketing': ['marketing', 'audience', 'campaign'],
    'customer-service': ['client', 'refund', 'support ticket', 'feedback'],
    'shopkeeper': ['inventory', 'listing', 'sale', 'shop'],
    'accountant': ['spend', 'budget', 'usage', 'cost', 'lane'],
    'ceo': ['priority', 'goal', 'roadmap'],
}


def palette_ids(path=None):
    '''The profession ids in static/professions.json, in palette order.'''
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'professions.json')
    with open(path, encoding='utf-8') as f:
        return [p['id'] for p in json.load(f)['professions']]


def _has(text, phrase):
    return re.search(r'\b' + re.escape(phrase) + r'(?:s|es|d|ed|ing)?\b', text) is not None


def action_kind(request_text):
    '''The kind of action the request would need ('edit', 'file', 'hand-off' or 'post'), or None when it only asks to talk.'''
    text = str(request_text).lower()
    for kind, phrases in ACTION_PHRASES.items():
        if any(_has(text, p) for p in phrases):
            return kind
    return None


def fitting_profession(request_text, ids):
    '''The one profession id (from ids) whose phrases the request matches most; None when none matches or two tie.'''
    text = str(request_text).lower()
    scores = {pid: sum(1 for p in phrases if _has(text, p)) for pid, phrases in FIT_PHRASES.items() if pid in ids}
    best = max(scores.values(), default=0)
    winners = [pid for pid, s in scores.items() if s == best]
    return winners[0] if best > 0 and len(winners) == 1 else None


def _clean(items):
    out = []
    for item in items or ():
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
    return out


def build_consult(request_text, ids, open_chats=(), profiles=(), wiki_titles=(), context=(), target=None):
    '''Decide what happens to a request a Conversational chat would act on. Returns a dict with 'route':
      'none'     the request only asks to talk: nothing to consult ('consult' is None)
      'chat'     send the consult now to the open chat of the profession ('to')
      'concern'  queue it as a concern ('to' is the profession or None for the owner's list); 'note' says why, for the thread
      'refused'  the target is not a profession inside the system ('note' says so)
    ids is the palette ids, open_chats the professions with an open chat, profiles the professions that have a profile file, target an
    explicit profession id (else the fitting one is chosen). The consult is one tagged question with the sender, the wiki link titles and
    a pruned context package (empty and repeated lines dropped, order kept, no limit).'''
    ids = list(ids)
    kind = action_kind(request_text)
    if kind is None:
        return {'route': 'none', 'consult': None, 'note': None}
    pool = [i for i in ids if i != SENDER]
    if target is not None and target not in pool:
        return {'route': 'refused', 'consult': None, 'to': None, 'action': kind,
                'note': 'No profession named ' + repr(target) + ' inside the system, so nothing was sent.'}
    to = target if target is not None else fitting_profession(request_text, pool)
    consult = None
    if to is not None:
        consult = {'tag': CONSULT_TAG, 'sender': SENDER, 'to': to, 'action': kind, 'question': str(request_text).strip(),
                   'wiki_titles': _clean(wiki_titles), 'package': {'request': str(request_text).strip(), 'context': _clean(context)}}
    if to is None:
        return {'route': 'concern', 'consult': None, 'to': None, 'action': kind,
                'note': 'No profession fits this request, so it is queued for the owner\'s list.'}
    if to not in set(profiles):
        return {'route': 'concern', 'consult': consult, 'to': to, 'action': kind,
                'note': 'The ' + to + ' profession has no profile yet, so the question waits as a queued concern.'}
    if to not in set(open_chats):
        return {'route': 'concern', 'consult': consult, 'to': to, 'action': kind,
                'note': 'The ' + to + ' chat is not open, so the question waits as a queued concern.'}
    return {'route': 'chat', 'consult': consult, 'to': to, 'action': kind, 'note': None}


def answer_envelope(consult, answer_text):
    '''The answer going back to the Conversational chat, tagged with who answered and what was asked.'''
    return {'tag': '[consult answer from ' + consult['to'] + ']', 'sender': consult['to'], 'to': SENDER,
            'question': consult['question'], 'text': str(answer_text).strip()}
