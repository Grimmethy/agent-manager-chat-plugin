"""Parse handoff directives out of a completed turn's text.

A directive is a line of the form::

    handoff <chat-name>: <piece>

This module is a pure parser: it reads text and returns a list of
``(target_chat, piece_text)`` pairs. It does not send, store, or look up
anything -- the caller in ``chat_sessions.py`` is responsible for queuing
the handoff via ``chat_handoff.enqueue``.

A turn that was cut short (``GeneratorExit``) or that was itself started by
a handoff never produces directives: a handoff never starts another handoff.
The caller in ``chat_sessions.py`` passes ``cut_short`` and ``started_by_handoff``
straight through.
"""
import re

_DIRECTIVE_RE = re.compile(r"^handoff\s+(\S[^:]{0,60}?)\s*:\s*(.+)$")  # a name may have spaces: "Goal Checker"
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})([^`]*)$")


def parse_directives(turn_text, cut_short=False, started_by_handoff=False):
    """Return the handoff directives found in ``turn_text``.

    Parameters
    ----------
    turn_text : str
        The full text of the completed turn.
    cut_short : bool
        True when the turn was interrupted (e.g. the user typed ``/stop``).
    started_by_handoff : bool
        True when this turn was itself started by a handoff.

    Returns
    -------
    list[tuple[str, str]]
        ``[(target_chat, piece_text), ...]`` in order of appearance, or ``[]``
        when the turn is cut short, was started by a handoff, or contains no
        directive lines.
    """
    if cut_short or started_by_handoff:
        return []
    if not turn_text:
        return []
    directives = []
    fence = ""  # the marks that opened the code block this line is in
    for line in turn_text.splitlines():
        marks = _FENCE_RE.match(line)
        if marks and not fence:
            fence = marks.group(1)
        elif marks and marks.group(1).startswith(fence) and not marks.group(2).strip():
            fence = ""  # closed only by a bare line of the same marks, at least as many
        if fence:
            continue  # an example in a code block is not an order
        match = _DIRECTIVE_RE.match(line)
        if match:
            target_chat = match.group(1)
            piece_text = match.group(2).strip()
            if piece_text:
                directives.append((target_chat, piece_text))
    return directives
