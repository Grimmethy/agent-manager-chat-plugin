'''Handing work to the handler, said honestly (owner orders to "send this to your handler", and replies that claim it).

A reply may say it passed something to the handler only when a request was written in the same turn. This module holds the
phrase checks; cletus_reply does the filing and the redraft. It also finds the model-facts page for questions about the local models.
'''
import os
import re

import cletus_setup_page

ORDER = re.compile(r"\b(?:tell|send|pass|forward|give|hand|relay|report)\b[^.?!\n]{0,100}?\b(?:your|the|my)\s+handler\b", re.I)
CLAIM = re.compile(r"\b(?:passing|passed|pass(?:ing|ed)? on|sending|sent|forwarding|forwarded|handing|handed|filed|filing|queued|queuing)\b"
                   r"[^.\n]{0,60}\bhandler\b", re.I)
NUDGE = ('(Your last draft said you passed something to your handler, but no request was filed. Do not say you passed, sent, '
         'filed or queued anything. Answer without that claim.)')
FACTS_PATH = '~/.config/cletus-discord/model-facts.md'
FACTS_ENV = 'CLETUS_MODEL_FACTS'
FACTS_HEADING = 'FACTS ABOUT THE LOCAL MODELS (information only; trust them over what you remember):'
FACTS_MISSING = '(The page of facts about the local models could not be read. Say you do not know details of a model rather than guessing.)'
_MODEL_WORDS = re.compile(r'\b(?:ollama|ornith|qwen|llama|gemma|mistral|mixtral|mixture[- ]of[- ]experts|moe|experts?|local models?|active parameters)\b|\d+\s?b\b', re.I)


def is_handoff_order(order):
    '''True when the owner's own words tell Cletus to send/tell something to his handler.'''
    text = (order or '').strip()
    return bool(text) and not text.endswith('?') and ORDER.search(text) is not None


def claims_handoff(reply):
    '''True when the reply says it passed, sent, filed or queued something for the handler.'''
    return CLAIM.search(reply or '') is not None


_SETUP_WORDS = re.compile(r'\b(?:model|hardware|gpu|graphics card|vram|cpu|processor|machine|ram)\b', re.I)


def setup_note(question, readers=None):
    '''The page of the model and machine Cletus runs on, for a question about them, or '' for any other question.'''
    text = question or ''
    if not (_MODEL_WORDS.search(text) or _SETUP_WORDS.search(text)):
        return ''
    return cletus_setup_page.build_page(**(readers or {}))


def facts_note(question):
    '''The model-facts page text for a question about a local model, or '' for any other question.'''
    if not _MODEL_WORDS.search(question or ''):
        return ''
    path = os.path.expanduser(os.environ.get(FACTS_ENV) or FACTS_PATH)
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read().strip()
    except OSError:
        return FACTS_MISSING
    return f'{FACTS_HEADING}\n{text}' if text else FACTS_MISSING
