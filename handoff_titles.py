"""Titles for the slugs a hand-off carries (hand-offs entry FF-2, chat plugin side, no UI).

resolve_handoff(slugs, resolver, can_read_closed) is pure. The receiving chat lists one row per slug, in the order sent (a repeated
slug appears once). `resolver` is INJECTED: resolver(slug) returns None when the slug is not found, a plain title string for an
open page, or {'title': str, 'closed': bool}; any closed value other than absent or False counts as closed, so an odd value hides the title. The shared wiki-link resolver is a command and is never called here.
Rows (label is the text to show):
  found, open                      -> label is the title
  closed, reader has access        -> label is the title followed by ' (closed)'
  closed, reader has no access     -> label is the word 'closed' only; the title is never in the row
  not found, or not a slug, or the resolver raised -> label 'not found', and the row keeps the slug
`notFound` lists the slugs the sender is to be told about in the next message. A failure of one slug never stops the others.
"""
import re

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def _row(slug, status, label, title=None, reason=None):
    return {"slug": slug, "status": status, "label": label, "title": title, "reason": reason}


def _one(slug, resolver, can_read_closed):
    if not isinstance(slug, str) or not _SLUG_RE.match(slug):
        return _row(slug, "not-found", "not found", reason="not a valid slug")
    try:
        found = resolver(slug)
    except Exception as exc:  # the injected resolver may fail in any way; the row says so
        return _row(slug, "not-found", "not found", reason="the resolver failed (%s)" % exc.__class__.__name__)
    if isinstance(found, dict):
        title, closed = found.get("title"), found.get("closed") not in (None, False)
    else:
        title, closed = found, False
    if not isinstance(title, str) or not title.strip():
        return _row(slug, "not-found", "not found", reason="no title for this slug")
    if closed and not can_read_closed:
        return _row(slug, "closed", "closed")
    if closed:
        return _row(slug, "closed", title + " (closed)", title=title)
    return _row(slug, "ok", title, title=title)


def resolve_handoff(slugs, resolver, can_read_closed):
    seen, rows = set(), []
    for slug in (slugs if isinstance(slugs, list) else []):
        key = slug if isinstance(slug, str) else repr(slug)
        if key in seen:
            continue
        seen.add(key)
        rows.append(_one(slug, resolver, can_read_closed is True))
    return {"rows": rows, "notFound": [r["slug"] for r in rows if r["status"] == "not-found"]}
