"""Limit-error classifier + sample recorder for failed Claude chat turns (HUB0008 8/11).

The classifier recognises real provider limit errors by the API error field
`usage_limit_reached` (underscores, not spaces) and by the presence of a
"resets <date> (<tz>)" clause, which also signals a usage limit even when the
literal phrase is absent. Both `usage limit` and `limit reached` (with spaces)
remain recognised as ASSUMED phrases for older providers.

`record_sample` keeps the LAST 500 characters of a long error so the cause
(not the preamble of warnings) is captured.

Stdlib only; both functions take a storage_dir (path or str).
"""
import json
import os
import re
from datetime import datetime, timezone

SAMPLES_FILE = "limit-error-samples.jsonl"
_USAGE_LIMIT_PHRASES = ("usage limit", "limit reached")
_RATE_LIMIT_PHRASES = ("429", "rate limit", "rate_limit")

# Matches: "resets <date> (<tz>)" or "reset <date> (<tz>)" -- captures the date
# string and the IANA timezone name in parentheses. The prefix allows any
# non-alpha characters (like a bullet `·`) before the required whitespace.
_RESET_RE = re.compile(
    r"resets?\s*"
    r"((?:[A-Za-z]+\s+)?\d{1,2},?\s+\d{4},?\s+\d{1,2}(:\d{2})?(am|pm)?)\s*"
    r"\(([^)]+)\)",
    re.IGNORECASE,
)


def _parse_reset_time(text):
    """Return an aware UTC datetime for a 'resets <date> (<tz>)' clause in *text*,
    or None if the clause is missing or cannot be parsed. Never guesses."""
    m = _RESET_RE.search(text)
    if not m:
        return None
    date_str = m.group(1)
    tz_name = m.group(4)  # group(2) is optional colon-time, group(3) is am/pm
    # Normalise: strip trailing comma after the day, collapse whitespace around
    # the time, and accept both "11am" and "11:00 AM" forms.
    date_str = date_str.strip()
    date_str = re.sub(r",\s*([A-Za-z]+)", r" \1", date_str)
    date_str = re.sub(r"\s+", " ", date_str).strip()
    # Try "Jan 2, 2027, 11am" / "Jan 2, 2027, 11:00 AM" first.
    for fmt in ("%b %d, %Y, %I%p", "%b %d, %Y, %I:%M %p"):
        try:
            naive = datetime.strptime(date_str, fmt)
            break
        except ValueError:
            continue
    else:
        # Fallback: "Jan 2 2027 11am" (no commas).
        for fmt in ("%b %d %Y %I%p", "%b %d %Y %I:%M %p"):
            try:
                naive = datetime.strptime(date_str, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    try:
        import zoneinfo
        tz = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        tz = None
    if tz is None:
        return None
    aware = naive.replace(tzinfo=tz)
    return aware.astimezone(timezone.utc)


def classify(error_text):
    """Return {'kind': 'usage_limit' | 'rate_limit' | None, 'reset_time': <aware UTC datetime | None>}
    for a failed Claude turn's error text. The classifier recognises usage
    limits by: the literal 'usage_limit_reached' (underscores), the ASSUMED
    phrases 'usage limit' / 'limit reached' (with spaces), or a 'resets ...'
    clause that signals a usage limit even when the literal phrase is absent.
    'rate_limit' is returned only when no usage-limit signal is present but a
    rate-limit signal is. 'None' is returned when neither signal is present.
    `reset_time` is parsed from the message when possible, else None."""
    text = error_text or ""
    text_lower = text.lower()
    reset_time = None
    # Usage-limit detection: literal api_error field, ASSUMED phrases, or a
    # 'resets ...' clause that implies a usage limit (even if the date is
    # unreadable -- the timezone in parentheses is itself a signal).
    if "usage_limit_reached" in text_lower:
        return {"kind": "usage_limit", "reset_time": _parse_reset_time(text)}
    if any(p in text_lower for p in _USAGE_LIMIT_PHRASES):
        return {"kind": "usage_limit", "reset_time": _parse_reset_time(text)}
    # Check for "resets <something> (<tz>)" pattern -- the timezone in parens
    # is a usage-limit signal even if the date is unreadable.
    if re.search(r"resets?\s+.+\s+\([^)]+\)", text, re.IGNORECASE):
        return {"kind": "usage_limit", "reset_time": _parse_reset_time(text)}
    if any(p in text_lower for p in _RATE_LIMIT_PHRASES):
        return {"kind": "rate_limit", "reset_time": None}
    return {"kind": None, "reset_time": None}


def record_sample(storage_dir, error_text):
    """Append one JSON line {"at": <iso timestamp>, "text": last 500 chars of
    error_text} to <storage_dir>/limit-error-samples.jsonl (file mode 0600).
    Called only for failed Claude turns, and the ERROR TEXT ONLY is stored --
    never a prompt. The *last* 500 characters are kept so the cause (not the
    preamble of warnings) is captured."""
    storage_dir = os.path.abspath(str(storage_dir))
    os.makedirs(storage_dir, exist_ok=True, mode=0o700)
    os.chmod(storage_dir, 0o700)  # makedirs' mode is ignored when the dir pre-exists
    text = str(error_text)
    if len(text) > 500:
        text = text[-500:]
    line = {
        "at": datetime.now(timezone.utc).isoformat(),
        "text": text,
    }
    target = os.path.join(storage_dir, SAMPLES_FILE)
    with open(target, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
    os.chmod(target, 0o600)
