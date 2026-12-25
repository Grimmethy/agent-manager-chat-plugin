"""Streaming filter that removes empty bold markers from a model's answer text.

The model sometimes writes an empty bold pair, either "****" or "** **" (whitespace only between the stars). Those are
artifacts, not content, so EmptyBoldFilter strips them from the streamed text. Real bold such as "**Title**" is untouched.

Like IdFilter and SourcesFilter in cletus_model.py, the filter holds back a tail that could still become the pattern: the
trailing run of stars and whitespace that starts at a star. A pair split across two chunks ("**" then " **") is therefore
still caught. feed() returns what is settled; finish() removes and returns whatever is still held.
"""
import re

# An empty bold pair: two stars with only whitespace between them.
_EMPTY = re.compile(r"\*\*\s*\*\*")
# The trailing run that could still grow into an empty pair: a star followed only by stars and whitespace, to the end.
_HOLD = re.compile(r"\*[*\s]*\Z")


class EmptyBoldFilter:
    """Removes '****' and '** **' from streamed text, holding a trailing star-and-whitespace run until it resolves."""

    def __init__(self):
        self._held = ""

    def feed(self, text):
        buf = _EMPTY.sub("", self._held + text)
        m = _HOLD.search(buf)
        at = m.start() if m else len(buf)
        out, self._held = buf[:at], buf[at:]
        return out

    def finish(self):
        """Removes empty pairs from what is still held and returns it; the held text is then empty."""
        out = _EMPTY.sub("", self._held)
        self._held = ""
        return out
