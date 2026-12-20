"""Context panel rows for a chat (context-panel entry FF-1, chat plugin side, no UI). Pure: no call, no file, no clock.

A chat's context is a list of wiki slugs. A link posted into a chat is written [[slug]] (or [[slug|shown text]]; only the slug part
counts). The shared wiki-link resolver is a command and is INJECTED, never called here:
    resolver(slug) -> a title string; Closed(row) when this chat's reader may not see the page; None when the slug is not found
    size_fn(slug)  -> a size as a non-negative number, or None when it is not known
Either may raise; that slug's row is flagged and the other rows are unaffected. A resolver that could not ask at all raises
ResolverUnavailable: the row then shows the plain link text, the note in reason and the time in since.
wikilink_resolver.py is the resolver that runs the wikilink command. No panel is shown yet; profession_context.py uses build_row on a chat turn.
A row is {slug, title, size, unresolved, source, reason, closed, since}. A closed row shows only the title and the word closed and has no
size. An unresolved row whose page was looked up and not found shows the label 'not found' as its title (the sender is told
by the caller from rows with unresolved true) and keeps the slug. add_links_from_message appends rows for new slugs only, with source
'posted link', and returns what it ignored. remove_row and search_rows return new lists and never change their input.
"""
import re

_LINK_RE = re.compile(r"\[\[([^\[\]]*?)\]\]")
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
NOT_FOUND = "not found"
UNAVAILABLE = "wikilink unavailable"


class Closed:
    """The resolver's answer for a page this reader may not see. row is the one line to show (title and the word closed)."""

    def __init__(self, row):
        self.row = row


class ResolverUnavailable(Exception):
    """The resolver could not ask (not set up, command missing or failed). since is when that was first seen, detail says why."""

    def __init__(self, detail, since):
        super().__init__(detail)
        self.detail, self.since = detail, since


def extract_links(message):
    """{'slugs': [distinct valid slugs in order], 'ignored': [link texts that are not a valid slug]} from one chat message."""
    slugs, ignored = [], []
    for raw in _LINK_RE.findall(message if isinstance(message, str) else ""):
        slug = raw.split("|", 1)[0].strip()
        if _SLUG_RE.match(slug):
            if slug not in slugs:
                slugs.append(slug)
        elif raw not in ignored:
            ignored.append(raw)
    return {"slugs": slugs, "ignored": ignored}


def _size(size_fn, slug):
    try:
        value = size_fn(slug)
    except Exception:  # the injected function may fail; the size is then unknown
        return None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def _row(slug, title, source, size=None, unresolved=False, reason=None, closed=False, since=None):
    return {"slug": slug, "title": title, "size": size, "unresolved": unresolved, "source": source, "reason": reason, "closed": closed, "since": since}


def build_row(slug, resolver, size_fn, source="context"):
    try:
        title = resolver(slug)
        failure = None
    except ResolverUnavailable as exc:
        return _row(slug, "[[%s]]" % slug, source, unresolved=True, reason="%s: %s" % (UNAVAILABLE, exc.detail), since=exc.since)
    except Exception as exc:  # the injected resolver may fail in any way
        title, failure = None, "the resolver failed (%s)" % exc.__class__.__name__
    if isinstance(title, Closed):
        return _row(slug, title.row, source, closed=True)
    if isinstance(title, str) and title.strip():
        return _row(slug, title, source, size=_size(size_fn, slug))
    return _row(slug, NOT_FOUND, source, unresolved=True, reason=failure or "no page for this slug")


def panel_rows(slugs, resolver, size_fn, source="context"):
    seen, rows = set(), []
    for slug in (slugs if isinstance(slugs, list) else []):
        if not isinstance(slug, str) or not _SLUG_RE.match(slug) or slug in seen:
            continue
        seen.add(slug)
        rows.append(build_row(slug, resolver, size_fn, source))
    return rows


def add_links_from_message(rows, message, resolver, size_fn):
    """{'rows': rows plus one row per NEW slug linked in the message, 'added': [slugs], 'ignored': [...]}."""
    current = list(rows) if isinstance(rows, list) else []
    have = {r.get("slug") for r in current if isinstance(r, dict)}
    found = extract_links(message)
    fresh = [s for s in found["slugs"] if s not in have]
    return {"rows": current + panel_rows(fresh, resolver, size_fn, "posted link"), "added": fresh, "ignored": found["ignored"]}


def remove_row(rows, slug):
    return [r for r in (rows if isinstance(rows, list) else []) if not (isinstance(r, dict) and r.get("slug") == slug)]


def search_rows(rows, query):
    """Rows whose slug or title contains the query, case-insensitively; an empty query gives every row."""
    needle = query.strip().lower() if isinstance(query, str) else ""
    rows = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    if not needle:
        return rows
    return [r for r in rows if needle in str(r.get("slug", "")).lower() or needle in str(r.get("title", "")).lower()]
