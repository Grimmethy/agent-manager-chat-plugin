"""Context panel rows for a chat (context-panel entry FF-1, chat plugin side, no UI). Pure: no call, no file, no clock.

A chat's context is a list of wiki slugs. A link posted into a chat is written [[slug]] (or [[slug|shown text]]; only the slug part
counts). The shared wiki-link resolver is a command and is INJECTED, never called here:
    resolver(slug) -> a title string, or None when the slug is not found
    size_fn(slug)  -> a size as a non-negative number, or None when it is not known
Either may raise; that slug's row is flagged and the other rows are unaffected.
A row is {slug, title, size, unresolved, source, reason}. An unresolved row shows the label 'not found' as its title (the sender is told
by the caller from rows with unresolved true) and keeps the slug. add_links_from_message appends rows for new slugs only, with source
'posted link', and returns what it ignored. remove_row and search_rows return new lists and never change their input.
"""
import re

_LINK_RE = re.compile(r"\[\[([^\[\]]*?)\]\]")
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
NOT_FOUND = "not found"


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


def build_row(slug, resolver, size_fn, source="context"):
    try:
        title = resolver(slug)
        failure = None
    except Exception as exc:  # the injected resolver may fail in any way
        title, failure = None, "the resolver failed (%s)" % exc.__class__.__name__
    if isinstance(title, str) and title.strip():
        return {"slug": slug, "title": title, "size": _size(size_fn, slug), "unresolved": False, "source": source, "reason": None}
    return {"slug": slug, "title": NOT_FOUND, "size": None, "unresolved": True, "source": source, "reason": failure or "no page for this slug"}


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
