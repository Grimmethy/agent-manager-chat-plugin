'''Word search over Cletus's saved page registry. Standard library only; no model call, no network.

The registry holds lines of the form "S<TAB>slug<TAB>page". find() returns the slugs
that hold at least one query word, most matching words first, then shorter slugs.
'''
import re

_WORD = re.compile(r'[a-z0-9]+')


def _words(text):
    return set(_WORD.findall(text.lower()))


def find(registry, query, limit=8):
    '''Return up to `limit` slugs from the registry file that hold query words, best first.'''
    try:
        with open(registry, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f'cannot read page registry {registry}') from error
    wanted = _words(query)
    hits = []
    for line in lines:
        fields = line.split('\t')
        if len(fields) < 2 or fields[0] != 'S':
            continue
        slug = fields[1]
        count = len(wanted & _words(slug))
        if count:
            hits.append((-count, len(slug), slug))
    hits.sort()
    return [slug for _, _, slug in hits[:max(0, limit)]]
