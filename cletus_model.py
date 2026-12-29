"""Cletus gateway, part 2b: the model stream.

generate_stream(payload) is the generator the route streams from: it asks the resident Ollama model for an answer to the messages
cletus_prompt builds, yields the answer text as it arrives, and RETURNS the validated sources.

 * The request uses ollama_client's pinned values (num_ctx from pinned_num_ctx(), keep_alive from KEEP_ALIVE, the model from MODEL()),
   read when the request is built and never hard coded here: the owner rule is never to unload or swap a model, and a request with a
   different num_ctx would make Ollama reload it. Temperature 0.3, at most 500 tokens, no thinking, streaming.
 * The model ends an answer with one line starting SOURCES:. That line is WITHHELD from the streamed text (SourcesFilter), and its ids
   are checked against the payload: a lesson id must be one of the kb sections supplied, a field name one of the property fields. An
   id the gateway was not given is dropped, so a model cannot cite something invented.
 * No model configured, a connection error, a timeout or a broken stream raise gw.Napping, which the route turns into a napping error.
   Nothing here logs a question or an answer.
"""
import json
import re
import urllib.error
import urllib.request

from cletus_bold_filter import EmptyBoldFilter
import cletus_figures
import cletus_gateway as gw
import cletus_prompt
import ollama_client

temperature = 0.3
max_tokens = 500
request_timeout_s = 300
sources_marker = "SOURCES:"


class SourcesFilter:
    """Withholds a SOURCES: line (the token anywhere in a line) when its text is ids-only; any other line is released as text.

    sources_line becomes a list of id tokens once an accepted line is seen (None before). Spaces and a partial token are held so
    a token split across chunks is still found, and the spaces before an accepted token are trimmed.
    """

    _token = "SOURCES:"
    _ids_only = re.compile(r"[\s,\w:\-]*")

    def __init__(self):
        self.sources_line = None
        self._held = ""  # unreleased text: spaces and a partial token, or the token and the rest of its line
        self._in_token = False
        self._line_text = False  # the current line has released visible text

    def feed(self, text):
        out = []
        for ch in text:
            self._held += ch
            if self._in_token:
                if ch == "\n":
                    self._end_line(out)
                continue
            self._release_settled(out)
        return "".join(out)

    def _release_settled(self, out):
        while self._held:
            stripped = self._held.lstrip(" \t")
            if not stripped:
                return  # only spaces so far: they may come before a token
            if stripped.startswith(self._token):
                self._in_token = True
                return
            if self._token.startswith(stripped):
                return  # a partial token: hold it
            out.append(self._held[0])
            self._line_text = self._held[0] != "\n"
            self._held = self._held[1:]

    def _end_line(self, out):
        held, self._held = self._held, ""
        self._in_token = False
        i = held.index(self._token)
        rest = held[i + len(self._token):]
        end = "\n" if rest.endswith("\n") else ""
        body = rest[:-1] if end else rest
        if self._ids_only.fullmatch(body):
            ids = [t for t in re.split(r"[,\s]+", body.strip()) if t]
            self.sources_line = (self.sources_line or []) + ids
            if self._line_text and end:
                out.append(end)  # text before the marker keeps its line break; an empty line adds nothing
            self._line_text = False
        else:
            out.append(held)  # not ids-only: an ordinary line
            self._line_text = not held.endswith("\n")

    def finish(self):
        out = []
        if self._in_token:
            self._end_line(out)
        else:
            out.append(self._held)
            self._held = ""
        return "".join(out)


class IdFilter:
    """Removes internal id tokens (lesson:<id>, field:<name>, property:<id>) from the streamed answer text.

    The prompt tells the model never to write ids, but it sometimes does, for example "(lesson:ba-u02-s01)". A token inside
    parentheses is removed with the parentheses and the space before them; a bare token is removed with the space before it.
    Text that could still turn into a token (a chunk that ends in "lesson:ba-u0", "(", "(les") is held until it resolves, the same
    way SourcesFilter holds a partial SOURCES: marker, so a token split across chunks is removed too. finish() flushes what is held.
    """

    _names = "lesson|field|property"
    _token = re.compile(r"[ \t]?\(\s*(?:%s):[\w.\-]+\s*\)|[ \t]?(?:%s):[\w.\-]+" % (_names, _names), re.IGNORECASE)
    _open_tail = re.compile(r"(?:[ \t]?\(\s*(?:%s):[\w.\-]*\s*|[ \t]?(?:%s):[\w.\-]*)$" % (_names, _names), re.IGNORECASE)
    _prefixes = {lead + (name + ":")[:j] for lead in ("", " ", "(", " (", "( ", " ( ", "\t") for name in ("lesson", "field", "property")
                 for j in range(0, len(name) + 2)} - {""}

    def __init__(self):
        self._buf = ""

    def _clean(self, text):
        return self._token.sub("", text)

    def _hold_at(self, buf):
        m = self._open_tail.search(buf)
        at = m.start() if m else len(buf)
        for k in range(min(len(buf), 12), 0, -1):
            if buf[-k:].lower() in self._prefixes and len(buf) - k < at:
                at = len(buf) - k
        return at

    def feed(self, text):
        self._buf += text
        at = self._hold_at(self._buf)
        out, self._buf = self._buf[:at], self._buf[at:]
        return self._clean(out)

    def finish(self):
        out, self._buf = self._buf, ""
        return self._clean(out)


# Price-basis rewrite. A bare or bold rmv (not in parentheses, not inside another word) becomes
# "the county's assessed market value (RMV)"; a code-style sale (bold, backticked or quoted) becomes "the recent sale price".
# An optional leading "the " is absorbed so "the rmv" does not become "the the county's...". Idempotent: the output
# contains "(RMV)", which the lookbehind excludes, and no code-style sale, so a second pass changes nothing.
_PB_RMV_TEXT = "the county's assessed market value (RMV)"
_PB_SALE_TEXT = "the recent sale price"
_PB_RMV = re.compile(r"(?<![\w(*])(?:the\s+)?(?:\*\*rmv\*\*|rmv)(?![\w)*])", re.IGNORECASE)
# A quoted sale may carry the sentence's punctuation inside the quotes ("sale," seen live 2026-12-08, harness h1-price-basis-sale): the
# punctuation is kept after the plain words.
_PB_SALE = re.compile(r"(?<!\w)(?:the\s+)?(?:\*\*sale\*\*|`sale`|([\"'])sale([,.;:!?]?)\1)(?!\w)", re.IGNORECASE)


def _pb_sale(m):
    return _PB_SALE_TEXT + (m.group(2) or "")


# A quoted or backticked rmv (punctuation inside the quotes allowed) loses its quotes: "rmv," becomes the plain words then the comma.
_PB_RMV_QUOTED = re.compile(r"(?<!\w)(?:the\s+)?([\"'`])rmv([,.;:!?]?)\1(?!\w)", re.IGNORECASE)


def _pb_rmv_quoted(m):
    return _PB_RMV_TEXT + (m.group(2) or "")


def _pb_rmv(m):
    # keeps a leading capital "The" when the match began with one
    return ("The" + _PB_RMV_TEXT[3:]) if m.group(0)[:3] == "The" else _PB_RMV_TEXT


def rewrite_price_basis(text, about_price_basis):
    """Rewrites bare or bold rmv and code-style sale in text. Pure: no model calls. A no-op unless about_price_basis is true."""
    if not about_price_basis:
        return text
    text = _PB_RMV_QUOTED.sub(_pb_rmv_quoted, text)
    text = _PB_RMV.sub(_pb_rmv, text)
    return _PB_SALE.sub(_pb_sale, text)


class PhraseFilter:
    """Rewrites the internal phrase "data block" (with a leading your, the or my) to "the information I have" in the streamed text.

    The prompt forbids the words, but the model still says "none of the lessons in your data block". A chunk that ends in a possible
    start of the phrase ("your da", "data") is held until it resolves, as IdFilter and SourcesFilter hold theirs; finish() flushes.
    """

    _phrase = re.compile(r"\b(?:(?:your|the|my)\s+)?data\s+block\b", re.IGNORECASE)
    _prefixes = {full[:j] for full in ("your data block", "the data block", "my data block", "data block") for j in range(1, len(full) + 1)}
    replacement = "the information I have"
    # The model streams a price-basis code in pieces ('"', 'sale', ',"'), so a chunk that ends in a possible start of one (a quote, a
    # backtick, ** or the first letters of rmv or sale, with one punctuation mark) is held until it resolves, and the code is rewritten
    # whole (live 2026-12-08, harness h1-price-basis-sale and h1-price-basis-rmv). The tail is at most nine characters.
    _code_tail = re.compile(r"(?<!\w)(?:\*\*|[\"'`])?(?:rmv|rm|r|sale|sal|sa|s)?[,.;:!?]?(?:\*\*|[\"'`*])?$", re.IGNORECASE)
    # "price basis", "price  basis" or the field name priceBasis, also when it was split across chunks
    _trigger = re.compile(r"price\s*basis", re.IGNORECASE)

    def __init__(self):
        self._buf = ""
        self._price_basis = False  # sticky: set once "price basis" (or priceBasis) has appeared in the streamed text
        self._recent = ""  # the last characters released, so a trigger split across chunks is still seen

    def _hold_at(self, buf):
        at = len(buf)
        for k in range(min(len(buf), 16), 0, -1):
            tail = buf[-k:].lower()  # a possible start of the phrase, at a word boundary
            if tail in self._prefixes and len(buf) - k < at and (k == len(buf) or not buf[-k - 1].isalnum()):
                at = len(buf) - k
        m = self._code_tail.search(buf)
        if m and m.start() < at:
            at = m.start()
        return at

    def feed(self, text):
        self._buf += text
        at = self._hold_at(self._buf)
        out, self._buf = self._buf[:at], self._buf[at:]
        return self._rewrite(out)

    def _rewrite(self, text):
        # Streaming limit: text released before the price basis is mentioned is not revisited.
        self._price_basis = self._price_basis or bool(self._trigger.search(self._recent + text))
        self._recent = (self._recent + text)[-24:]
        text = rewrite_price_basis(text, self._price_basis)

        def swap(m):
            r = self.replacement
            return r[0].upper() + r[1:] if m.group(0)[0].isupper() else r
        return self._phrase.sub(swap, text)

    def finish(self):
        out, self._buf = self._buf, ""
        return self._rewrite(out)


def parse_sources(line, payload):
    """The ids on a SOURCES: line that match what the payload supplied, in order, without repeats."""
    context = payload.get("context") or {}
    lessons = {item["sectionId"]: item["lessonId"] for item in (context.get("kb") or [])}
    fields = set(((context.get("property") or {}).get("fields") or {}).keys())
    out = []
    seen = set()
    tokens = line if isinstance(line, list) else re.split(r"[,\s]+", line[len(sources_marker):].strip())
    for token in tokens:
        if not token or token in seen:
            continue
        kind, _, ident = token.partition(":")
        if kind == "lesson" and ident in lessons:
            out.append({"kind": "lesson", "lessonId": lessons[ident], "sectionId": ident})
        elif kind == "field" and ident in fields:
            out.append({"kind": "field", "name": ident})
        else:
            continue
        seen.add(token)
    return out


_infer_stop = frozenset("that this with from your have will what when where which their there about into than then them they were been being more most some such only also just like make made does done each other these those would could should over under after before while because".split())
infer_min_shared = 15      # distinct words an answer shares with a lesson section before it counts as drawn from it
infer_min_share = 0.25     # and the share of the answer's distinct words that must be in the section
infer_max = 2


def _distinct_words(text):
    return {w for w in re.findall(r"[a-z]{4,}", str(text).lower()) if w not in _infer_stop}


def infer_sources(answer, payload):
    """Lesson sources worked out from the answer text, for an answer whose SOURCES: line is missing or empty.

    In a longer chat the earlier answers in the history carry no SOURCES line, so the model copied that shape and wrote none (0 of 4 with a
    one-turn history, measured live 2026-11-11), and the one-click lesson link under the answer disappeared. A lesson section counts as used
    when the answer shares at least infer_min_shared distinct words with it and those are at least infer_min_share of the answer's words;
    the best infer_max sections are returned. An answer that used no lesson (a decline, a greeting) gets none. Only sections the payload
    supplied can be named, so a source can never be invented.
    """
    words = _distinct_words(answer)
    if not words:
        return []
    scored = []
    for item in ((payload.get("context") or {}).get("kb") or []):
        shared = len(words & _distinct_words(item.get("text", "")))
        if shared >= infer_min_shared and shared / len(words) >= infer_min_share:
            scored.append((shared, item))
    scored.sort(key=lambda x: -x[0])
    return [{"kind": "lesson", "lessonId": i["lessonId"], "sectionId": i["sectionId"]} for _, i in scored[:infer_max]]


def county_sources(answer, payload):
    """A county source {kind, key, county, state} for each ranked county the answer names, in ranking order.

    Only counties in the payload's rankings can be named, so a source is never invented. A county name that two ranked counties share
    (the same name in two states) counts only when the answer puts that county's state right after it, as in "Orange County, NJ".
    """
    ranked = (((payload.get("context") or {}).get("rankings") or {}).get("top")) or []
    out = []
    for c in ranked:
        name = str(c.get("county") or "")
        if not name or not c.get("key"):
            continue
        same_name = [o for o in ranked if str(o.get("county") or "").lower() == name.lower()]
        pattern = r"\b" + re.escape(name) + r"\b"
        if len(same_name) > 1:
            if not c.get("state"):
                continue
            pattern += r"\W{1,4}" + re.escape(str(c["state"]))
        if re.search(pattern, str(answer), re.IGNORECASE):
            out.append({"kind": "county", "key": c["key"], "county": name, "state": c.get("state")})
    return out


def request_body(payload, model):
    return {
        "model": model,
        "messages": cletus_prompt.build_messages(payload),
        "stream": True,
        "think": False,
        "keep_alive": ollama_client.KEEP_ALIVE,
        "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": ollama_client.pinned_num_ctx()},
    }


def _default_post(body):
    """POST to Ollama's /api/chat and yield each streamed JSON line."""
    req = urllib.request.Request(
        f"{ollama_client.base_url()}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=request_timeout_s) as resp:
        for raw in resp:
            line = raw.strip()
            if line:
                yield json.loads(line)


def _filtered(send, body):
    """One model call through the three filters. Yields the cleaned text; RETURNS the withheld SOURCES line (or None)."""
    flt = SourcesFilter()
    bold = EmptyBoldFilter()
    ids = IdFilter()
    phrases = PhraseFilter()
    try:
        for part in send(body):
            if not isinstance(part, dict):
                continue
            if part.get("error"):
                raise gw.Napping()
            text = (part.get("message") or {}).get("content") or ""
            if text:
                out = phrases.feed(ids.feed(bold.feed(flt.feed(text))))
                if out:
                    yield out
            if part.get("done"):
                break
    except gw.Napping:
        raise
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise gw.Napping() from e
    tail = phrases.feed(ids.feed(bold.feed(flt.finish()) + bold.finish()) + ids.finish()) + phrases.finish()
    if tail:
        yield tail
    return flt.sources_line


# What the guard has done since the process started: answers checked, answers asked for again, answers replaced. Counts only, no text.
guard_stats = {"checked": 0, "retried": 0, "fallback": 0}


def _fixed(v):
    return "not available" if v is None else cletus_prompt.neutralise(v)


def fallback_ranking_answer(context):
    """The county answer built from the supplied ranking alone, used when the model twice states a figure that was not supplied."""
    rankings = (context or {}).get("rankings") or {}
    lines = ["According to our records, the three counties with the highest median cap rate among the counties we can rank are:"]
    for c in rankings.get("top") or []:
        where = cletus_prompt.neutralise(c.get("county")) + (f", {cletus_prompt.neutralise(c['state'])}" if c.get("state") else "")
        share = c.get("mailablePct")
        owners = ("none have an owner name we can write to (0%)" if share == 0 else f"{_fixed(share)}% have an owner name we can write to") if share is not None else "the share with an owner name is not available"
        lines.append(f"- {where}: cap rate {_fixed(c.get('capRate'))}% over {_fixed(c.get('capRateN'))} properties; "
                     f"{_fixed(c.get('properties'))} multifamily properties in the county; {owners}.")
    lines.append("The Area Screener and Market Reports let you change the filters.")
    lines.append(cletus_prompt.disclaimer_line)
    return "\n".join(lines)


def _ask_again(body, bad):
    """The same request with one corrective line added to the last user message, naming the figure that was not supplied."""
    messages = [dict(m) for m in body["messages"]]
    messages[-1]["content"] += (f"\n\n(Your last answer stated {bad[0]}, which is not in the COUNTY RANKING. "
                                "Answer again using only the figures written in the COUNTY RANKING.)")
    return dict(body, messages=messages)


def generate_stream(payload, post=None):
    model = ollama_client.MODEL()
    if not model:
        raise gw.Napping()
    body = request_body(payload, model)
    send = post or _default_post
    context = payload.get("context") or {}
    if (context.get("rankings") or {}).get("top"):
        return (yield from _guarded(payload, body, send, context))
    emitted = []
    gen = _filtered(send, body)
    while True:
        try:
            out = next(gen)
        except StopIteration as stop:
            sources_line = stop.value
            break
        emitted.append(out)
        yield out
    text = "".join(emitted)
    found = parse_sources(sources_line, payload) if sources_line else []
    return (found or infer_sources(text, payload)) + county_sources(text, payload)


def _collect(send, body):
    """Run one filtered model call to the end without streaming it: (text, sources line)."""
    parts = []
    gen = _filtered(send, body)
    while True:
        try:
            parts.append(next(gen))
        except StopIteration as stop:
            return "".join(parts), stop.value


def _guarded(payload, body, send, context):
    """A county-ranking answer is held back until its figures are checked against the ranking, so a figure the model made up is never shown.

    Every percentage and every count of properties must be one the ranking, a lesson section or a property field supplies. If one is not, the
    model is asked once more with the figure named; if the second answer is also wrong the answer is built from the ranking itself. The
    answer is then sent in one piece. Nothing here records the question or the answer.
    """
    guard_stats["checked"] += 1
    text, sources_line = _collect(send, body)
    bad = cletus_figures.unsupplied_figures(text, context)
    if bad:
        guard_stats["retried"] += 1
        text, sources_line = _collect(send, _ask_again(body, bad))
        bad = cletus_figures.unsupplied_figures(text, context)
    if bad:
        guard_stats["fallback"] += 1
        text, sources_line = fallback_ranking_answer(context), None
    if text:
        yield text
    found = parse_sources(sources_line, payload) if sources_line else []
    return (found or infer_sources(text, payload)) + county_sources(text, payload)
