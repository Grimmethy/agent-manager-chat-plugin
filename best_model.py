'''One answer for the owner from the best model that can answer now: Opus, then Sonnet, then the local model.

OWNER_MODEL_ORDER names the models to try, separated by commas; `local` alone keeps everything on this machine.
A Claude model is asked for text only: no tools and no folder.
'''
import logging
import os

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


def generate(prompt, order=None, **kwargs):
    '''Same call and answer as ollama_client.generate, plus `model`: the one that answered. An error of the local model
    goes to the caller.'''
    for name in order or model_order():
        if name == 'local':
            break
        try:
            answer = claude_client.generate(prompt, model=name)
        except (claude_client.ClaudeClientError, OSError) as exc:
            log.warning('%s did not answer (%s); asking the next model', name, str(exc)[:200])
            continue
        if (answer.get('response') or '').strip() and not answer.get('degenerate'):
            return dict(answer, model=name)
        log.warning('%s sent no usable answer; asking the next model', name)
    return dict(ollama_client.generate(prompt, **kwargs), model='local')
