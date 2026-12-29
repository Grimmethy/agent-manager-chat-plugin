'''Answers for the owner from the best model that can answer now: Opus, then Sonnet, then the local model.

OWNER_MODEL_ORDER names the models to try, separated by commas; `local` alone keeps everything on this machine.
A Claude model is asked for text only: no tools, no folder, no settings. It signs in with the chat page's live account.
'''
import logging
import os
from pathlib import Path

import accounts
import claude_client
import ollama_client

log = logging.getLogger(__name__)

DEFAULT_ORDER = 'opus,sonnet,local'
CLAUDE_MODELS = ('opus', 'sonnet', 'haiku', 'fable')


def model_order(env=None):
    '''The models to try, in order. `local` is always the last one; an unknown word is left out and logged.'''
    words = ((os.environ if env is None else env).get('OWNER_MODEL_ORDER') or DEFAULT_ORDER).lower().split(',')
    order = []
    for word in (w.strip() for w in words):
        if word in CLAUDE_MODELS and word not in order:
            order.append(word)
        elif word and word != 'local' and word not in order:
            log.warning('OWNER_MODEL_ORDER names an unknown model: %s', word)
    return order + ['local']


def live_token_file():
    '''The token file of the chat page's live account (the folder app.py keeps its accounts in), None without one.'''
    folder = os.environ.get('AGENT_MANAGER_CHAT_STORAGE_DIR') or Path.home() / '.local/state/agent-manager-chat-plugin/sessions'
    return next((a.get('tokenFile') for a in accounts.load(folder) if a.get('live')), None)


def for_reply(order=None):
    '''A generate() for one reply, which may ask several times: same call and answer as ollama_client.generate, plus `model`, the
    one that answered. A model that failed is not asked again in this reply. An error of the local model goes to the caller.'''
    left = [name for name in order or model_order() if name != 'local']

    def generate(prompt, **kwargs):
        while left:
            name = left[0]
            try:
                answer = claude_client.generate(prompt, model=name, text_only=True, token_file=live_token_file())
                if (answer.get('response') or '').strip() and not answer.get('degenerate'):
                    log.info('%s answered', name)
                    return dict(answer, model=name)
                why = 'no usable answer'
            except (claude_client.ClaudeClientError, OSError) as exc:
                why = str(exc)[:200]
            log.warning('%s did not answer (%s); asking the next model', name, why)
            left.remove(name)
        return dict(ollama_client.generate(prompt, **kwargs), model='local')
    return generate
