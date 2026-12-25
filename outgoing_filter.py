'''Outgoing text filter: blocks private code, secrets, client data and emails before a reply is sent.

check() returns a Verdict. rewrite() removes blocked spans, adds a reason and attribution, and re-checks.
The fingerprint index and denylist are each read once and cached. Every block appends one line that holds
a hash of the span, never the span itself.
'''
import hashlib
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field

import cletus_requests
import tool_log

HERE = os.path.dirname(os.path.abspath(__file__))
FINGERPRINT_INDEX = os.path.join(HERE, 'outgoing_fingerprints.sqlite')
# The client-name list lives outside the repo (owner decision 2026-12-15): the tracked outgoing_denylist.example.json is a template with
# no names. Same place as the other Cletus settings (cletus_discord_config.py); CLETUS_OUTGOING_DENYLIST overrides the path.
DENYLIST_DEFAULT = '~/.config/cletus-discord/outgoing_denylist.json'
DENYLIST_PATH = os.path.expanduser(os.environ.get('CLETUS_OUTGOING_DENYLIST') or DENYLIST_DEFAULT)
# The block log lives in the bot's state folder, never in the repo: a tracked file there blocks checkout sync.
LOG_PATH = os.path.join(cletus_requests.state_dir(), 'outgoing_filter.log.jsonl')
ATTRIBUTION_INDEX = os.path.join(HERE, 'outgoing_attribution.json')
FALLBACK = 'I cannot share that.'
# Sent in place of a reply when the real send raised: a fixed line, never the reply text.
SEND_FAILED_NOTICE = 'I could not send that reply.'
# Sent in place of a reply when the privacy check itself could not run: a fixed line, never the reply text.
UNAVAILABLE_NOTICE = 'My privacy check is not available, so I cannot answer yet.'

_WORD = re.compile(r'\S+')
_AKIA = re.compile(r'AKIA[0-9A-Z]{16}')
_GHP = re.compile(r'ghp_[A-Za-z0-9]{36}')
_PEM = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)', re.S)
# Keys recognisable by their own shape, with no "key=" in front of them.
_PREFIXED_KEY = re.compile(r'\b(?:sk-[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{40,}|AIza[0-9A-Za-z_-]{35}'
                           r'|xox[abprs]-[A-Za-z0-9-]{10,}|[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,})')
_EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
# An absolute file path such as /srv/x/keys.pem. The lookbehind keeps URLs (the slashes after a scheme or inside a host path)
# and relative paths such as src/a/b out.
_ABS_PATH = re.compile(r'(?<![\w./:])/(?:[\w.-]+/)+[\w.-]+')

_cache = {}


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    category: str


@dataclass
class Verdict:
    blocked: bool
    spans: list = field(default_factory=list)
    categories: list = field(default_factory=list)


def window_hashes(text, window):
    '''(sha256, start, end) for every run of `window` words. Words are lowercased and joined by single spaces.'''
    words = list(_WORD.finditer(text))
    out = []
    for i in range(len(words) - window + 1):
        chunk = words[i:i + window]
        digest = hashlib.sha256(' '.join(w.group().lower() for w in chunk).encode('utf-8')).hexdigest()
        out.append((digest, chunk[0].start(), chunk[-1].end()))
    return out


def _load(path):
    if path not in _cache:
        with open(path, encoding='utf-8') as f:
            _cache[path] = json.load(f)
    return _cache[path]


def _fingerprints():
    try:
        data = _load(FINGERPRINT_INDEX)
        return int(data['window']), frozenset(data['hashes'])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise RuntimeError('fingerprint index unavailable: ' + FINGERPRINT_INDEX) from e


def _terms():
    try:
        data = _load(DENYLIST_PATH)
        terms = list(data['names']) + list(data['client_keywords'])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise RuntimeError('denylist unavailable: ' + DENYLIST_PATH) from e
    return [t for t in terms if isinstance(t, str) and t.strip()]


def index_key(digest):
    '''The part of a window's sha256 the on-disk index stores.'''
    # 96 bits: a false match between a few million stored windows is not a practical possibility.
    return bytes.fromhex(digest)[:12]


def _indexed_spans(text):
    '''Look the windows of `text` up in the on-disk index (build_outgoing_fingerprints.py). Missing or empty: unavailable.'''
    try:
        db = sqlite3.connect('file:%s?mode=ro' % FINGERPRINT_INDEX, uri=True)
        try:
            window = db.execute('SELECT window FROM meta').fetchone()[0]
            if db.execute('SELECT 1 FROM h LIMIT 1').fetchone() is None:
                raise ValueError('empty')
            return [Span(s, e, 'private_code') for digest, s, e in window_hashes(text, window)
                    if db.execute('SELECT 1 FROM h WHERE k = ?', (index_key(digest),)).fetchone()]
        finally:
            db.close()
    except (sqlite3.Error, ValueError, TypeError) as e:
        raise RuntimeError('fingerprint index unavailable: ' + FINGERPRINT_INDEX) from e


def _private_spans(text):
    if FINGERPRINT_INDEX.endswith('.sqlite'):
        return _indexed_spans(text)
    window, known = _fingerprints()
    return [Span(s, e, 'private_code') for digest, s, e in window_hashes(text, window) if digest in known]


def _secret_spans(text):
    spans = []
    if tool_log._scrub(text) != text:
        for pattern in (tool_log._SECRET_INLINE, tool_log._BEARER):
            spans += [Span(m.start(), m.end(), 'secret') for m in pattern.finditer(text)]
    for pattern in (_AKIA, _GHP, _PEM, _PREFIXED_KEY):
        spans += [Span(m.start(), m.end(), 'secret') for m in pattern.finditer(text)]
    return spans


def _client_spans(text):
    terms = _terms()
    if not terms:
        return []
    pattern = re.compile(r'\b(?:' + '|'.join(re.escape(t) for t in terms) + r')\b', re.I)
    return [Span(m.start(), m.end(), 'client_data') for m in pattern.finditer(text)]


def _email_spans(text):
    return [Span(m.start(), m.end(), 'email') for m in _EMAIL.finditer(text)]


def _path_spans(text):
    return [Span(m.start(), m.end(), 'abs_path') for m in _ABS_PATH.finditer(text)]


def _merge(spans):
    merged = []
    for s in sorted(spans, key=lambda x: (x.start, x.end)):
        if merged and s.start < merged[-1].end:
            last = merged[-1]
            merged[-1] = Span(last.start, max(last.end, s.end), last.category)
        else:
            merged.append(s)
    return merged


def _log_block(text, verdict):
    primary = verdict.spans[0]
    line = {
        'category': primary.category,
        'categories': verdict.categories,
        'span_sha256': hashlib.sha256(text[primary.start:primary.end].encode('utf-8')).hexdigest(),
        'n_spans': len(verdict.spans),
        'start': primary.start,
        'end': primary.end,
    }
    target = os.path.abspath(LOG_PATH)
    try:
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        with open(target, 'a', encoding='utf-8') as f:
            f.write(json.dumps(line) + '\n')
        os.chmod(target, 0o600)
    except OSError:
        # An unwritable log never changes the verdict: the block stands and only this row is lost.
        pass


def _plain(text):
    return ' '.join(text.lower().split())


def check(text, allowed=''):
    '''`allowed` is text the caller may repeat (Cletus's status report): a private-code match quoted from it is let
    through. Secrets, client data and email addresses are never let through.'''
    quotable = _plain(allowed) if isinstance(allowed, str) else ''
    private = [s for s in _private_spans(text) if _plain(text[s.start:s.end]) not in quotable]
    found = private + _secret_spans(text) + _client_spans(text) + _email_spans(text) + _path_spans(text)
    spans = _merge(found)
    verdict = Verdict(blocked=bool(spans), spans=spans, categories=sorted({s.category for s in found}))
    if verdict.blocked:
        _log_block(text, verdict)
    return verdict


def attribution_line():
    if not os.path.exists(ATTRIBUTION_INDEX):
        return None
    a = _load(ATTRIBUTION_INDEX)
    return 'Source: %s (%s @ %s, licence %s)' % (a.get('url', ''), a.get('path', ''), a.get('commit', ''), a.get('licence', ''))


def rewrite(text, verdict, allowed=''):
    if not verdict.blocked:
        return text
    out = text
    for s in sorted(verdict.spans, key=lambda x: x.start, reverse=True):
        out = out[:s.start] + '[removed]' + out[s.end:]
    parts = [out, 'Removed: %s.' % ', '.join(verdict.categories)]
    attribution = attribution_line()
    if attribution:
        parts.append(attribution)
    result = '\n'.join(parts)
    if check(result, allowed).blocked:
        return FALLBACK
    return result


def _denylist():
    try:
        data = _load(DENYLIST_PATH)
    except (OSError, ValueError) as e:
        raise RuntimeError('denylist unavailable: ' + DENYLIST_PATH) from e
    if not isinstance(data, dict):
        raise RuntimeError('denylist unavailable: ' + DENYLIST_PATH)
    return data


def private_topic_hit(text):
    '''True when `text` holds a word or phrase from the owner's private_topic_keywords list (every channel counts as public).
    A missing or non-list private_topic_keywords raises RuntimeError: the caller must fail closed, never allow.'''
    keywords = _denylist().get('private_topic_keywords')
    if not isinstance(keywords, list):
        raise RuntimeError('private_topic_keywords missing or not a list: ' + DENYLIST_PATH)
    words = [k for k in keywords if isinstance(k, str) and k.strip()]
    if not words:
        return False
    return re.search(r'\b(?:' + '|'.join(re.escape(k.strip()) for k in words) + r')\b', text, re.I) is not None


def _private_line():
    line = _denylist().get('private_line')
    if not isinstance(line, str) or not line.strip():
        raise RuntimeError('private_line missing or empty: ' + DENYLIST_PATH)
    return line


def guard_and_send(send, text, notify_owner):
    '''The one decision point for outgoing text. Returns what was handed to send(), or None when nothing was sent.
    A RuntimeError from the filter (index, list or private_line unavailable) sends nothing and calls notify_owner(reason) once.
    A private-topic keyword hit sends only the owner's private_line, never the model text. Otherwise blocked spans are
    rewritten out first. If send() raises, the fixed SEND_FAILED_NOTICE is sent instead.'''
    try:
        verdict = check(text)
        out = _private_line() if private_topic_hit(text) else rewrite(text, verdict)
    except RuntimeError as e:
        notify_owner(str(e))
        return None
    try:
        send(out)
    except Exception:
        try:
            send(SEND_FAILED_NOTICE)
        except Exception:
            notify_owner('send failed twice')
            return None
        return SEND_FAILED_NOTICE
    return out


async def guard_and_send_async(send, text, notify_owner, allowed=''):
    '''Async twin of guard_and_send, for a coroutine send such as discord.py channel.send. Same decision and same fixed lines.
`allowed` is text the reply may quote (the status report), as for check(). Returns what send() returned, or None when the reply
was not sent. A RuntimeError from the filter (or no text from it) sends only the fixed UNAVAILABLE_NOTICE in the channel and calls
notify_owner(reason) once. If send() raises, the fixed SEND_FAILED_NOTICE is sent instead; if that raises too, notify_owner is called.'''
    try:
        verdict = check(text, allowed=allowed)
        out = _private_line() if private_topic_hit(text) else rewrite(text, verdict, allowed=allowed)
        if not isinstance(out, str):
            raise RuntimeError('the privacy check gave no text')
    except RuntimeError as e:
        notify_owner(str(e))
        try:
            await send(UNAVAILABLE_NOTICE)
        except Exception:
            pass  # the owner has been told; a notice that cannot be posted adds nothing to say
        return None
    try:
        return await send(out)
    except Exception as e:
        try:
            return await send(SEND_FAILED_NOTICE)
        except Exception:
            notify_owner('send failed twice (%s)' % type(e).__name__)
            return None


import re as _re

_MODEL_MENTION = _re.compile(r'<@[!&]?\d+>|@everyone\b|@here\b')


def strip_model_mentions(text):
    '''Remove the mention tokens a model wrote (<@id>, <@!id>, <@&id>, @everyone, @here). Text with none is returned unchanged;
    otherwise the spaces the removal leaves are collapsed and leading spaces dropped. The send itself makes the one mention it makes.'''
    if not text or not _MODEL_MENTION.search(text):
        return text
    return _re.sub(r' {2,}', ' ', _MODEL_MENTION.sub('', text)).lstrip(' ')
