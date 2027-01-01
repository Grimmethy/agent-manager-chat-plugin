"""Limit-error classifier + sample recorder for failed Claude chat turns (HUB0008 8/11).

The classifier recognises real provider limit errors by the API error field
`usage_limit_reached` (underscores, not spaces) and by the presence of a
"resets <time> (<tz>)" clause, which also signals a usage limit even when the
literal phrase is absent. Both `usage limit` and `limit reached` (with spaces)
remain recognised as ASSUMED phrases for older providers.

`record_sample` keeps the LAST 500 characters of a long error so the cause
(not the preamble of warnings) is captured.

Stdlib only; both functions take a storage_dir (path or str).
"""
import json
import os
import re
from datetime import datetime, timezone, timedelta

SAMPLES_FILE = "limit-error-samples.jsonl"
_USAGE_LIMIT_PHRASES = ("usage limit", "limit reached")
_RATE_LIMIT_PHRASES = ("429", "rate limit", "rate_limit")

# Matches: "resets <value> (<tz>)" -- captures the value string and the
# timezone name in parentheses. The prefix allows any non-alpha characters
# (like a bullet `·`) before the required whitespace.
_RESET_RE = re.compile(
    r"resets\s+"
    r"(\S+(?:\s+\S+)*)\s*"
    r"\(([^)]+)\)",
    re.IGNORECASE,
)

_MONTH_MAP = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}

_VALID_TIMEZONES = None
_MINUTE = timedelta(minutes=1)


def _get_valid_timezones():
    """Return the set of valid IANA timezone names (cached)."""
    global _VALID_TIMEZONES
    if _VALID_TIMEZONES is None:
        try:
            import zoneinfo
            _VALID_TIMEZONES = zoneinfo.available_timezones()
        except Exception:
            _VALID_TIMEZONES = set()
    return _VALID_TIMEZONES


def _normalize_value(value_str):
    """Normalize a reset value string: strip, remove commas, collapse whitespace."""
    value_str = value_str.strip()
    value_str = value_str.replace(",", " ")
    value_str = re.sub(r"\s+", " ", value_str).strip()
    return value_str


def _parse_time_12h(hour_s, min_s, ampm):
    """Convert 12-hour time to 24-hour hour integer."""
    h = int(hour_s)
    if ampm:
        ampm_lower = ampm.lower()
        if ampm_lower == 'pm' and h != 12:
            h += 12
        elif ampm_lower == 'am' and h == 12:
            h = 0
    mi = int(min_s) if min_s else 0
    return h, mi


def _end_of_minute(stated):
    """The messages give a reset time only to the minute, so the limit is surely over only once that minute has ended."""
    return stated.astimezone(timezone.utc) + _MINUTE


def _is_time_like(value_str):
    """Check if value_str looks like a time-like token (time, month+day, or full date)."""
    normalized = _normalize_value(value_str)
    parts = normalized.split()

    # Time only: "10pm", "3:30pm", "11:30am"
    if len(parts) == 1 and re.match(r"^\d{1,2}(?::\d{2})?\s*(am|pm)?$", parts[0], re.IGNORECASE):
        return True

    # Full date: "Jan 2 2027 11am" or "Jan 2 2027 11:30 AM"
    if (len(parts) >= 4 and _MONTH_MAP.get(parts[0][:3].lower()) and
            parts[2].isdigit() and len(parts[2]) == 4):
        return True

    # Month+day: "Dec 26 11am" or "Dec 26 11:30 AM"
    if (len(parts) >= 2 and _MONTH_MAP.get(parts[0][:3].lower()) and
            parts[1].isdigit()):
        return True

    return False


def _parse_reset_time(text, error_at=None):
    """Return an aware UTC datetime for a 'resets <value> (<tz>)' clause in *text*: the END of the stated minute,
    or None if the clause is missing or cannot be parsed. Never guesses.

    *error_at* is the moment the error occurred (default: now UTC). Used to
    find the next occurrence of a time-only or month+day form; a stated minute counts as past only once it is over."""
    if error_at is None:
        error_at = datetime.now(timezone.utc)

    m = _RESET_RE.search(text)
    if not m:
        return None

    value_str = _normalize_value(m.group(1))
    tz_name = m.group(2).strip()

    # Validate timezone is real IANA
    valid_zones = _get_valid_timezones()
    if tz_name not in valid_zones:
        return None
    try:
        import zoneinfo
        tz = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        return None

    parts = value_str.split()

    # Full date: [Month] [Day] [Year] [time]
    if (len(parts) >= 4 and _MONTH_MAP.get(parts[0][:3].lower()) and
            parts[1].isdigit() and parts[2].isdigit() and len(parts[2]) == 4):
        month_name, day_s, year_s = parts[0], parts[1], parts[2]
        month = _MONTH_MAP.get(month_name[:3].lower())
        if month is None:
            return None
        # Parse time part
        time_parts = parts[3:]
        hour_s, min_s, ampm = '12', '00', None
        if len(time_parts) >= 1:
            time_str = time_parts[0]
            tm = re.match(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", time_str, re.IGNORECASE)
            if tm:
                hour_s, min_s, ampm = tm.groups()
        h, mi = _parse_time_12h(hour_s, min_s, ampm)
        naive = datetime(int(year_s), month, int(day_s), h, mi, 0)
        return _end_of_minute(naive.replace(tzinfo=tz))

    # Month+day: [Month] [Day] [optional time]
    if (len(parts) >= 2 and _MONTH_MAP.get(parts[0][:3].lower()) and
            parts[1].isdigit()):
        month_name, day_s = parts[0], parts[1]
        month = _MONTH_MAP.get(month_name[:3].lower())
        if month is None:
            return None
        # Parse time part if present
        hour_s, min_s, ampm = '12', '00', None
        if len(parts) > 2:
            time_str = " ".join(parts[2:])
            tm = re.match(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", time_str, re.IGNORECASE)
            if tm:
                hour_s, min_s, ampm = tm.groups()
        h, mi = _parse_time_12h(hour_s, min_s, ampm)
        now_in_tz = error_at.astimezone(tz)
        year = now_in_tz.year
        candidate = datetime(year, month, int(day_s), h, mi, 0, tzinfo=tz)
        if _end_of_minute(candidate) <= error_at:
            candidate = candidate.replace(year=year + 1)
        return _end_of_minute(candidate)

    # Time only: [Hour]:[Min] [AM/PM]
    if len(parts) >= 1:
        time_str = " ".join(parts)
        tm = re.match(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", time_str, re.IGNORECASE)
        if tm:
            hour_s, min_s, ampm = tm.groups()
            h, mi = _parse_time_12h(hour_s, min_s, ampm)
            now_in_tz = error_at.astimezone(tz)
            today = now_in_tz.replace(hour=h, minute=mi, second=0, microsecond=0)
            if _end_of_minute(today) <= error_at:
                today = today + timedelta(days=1)
            return _end_of_minute(today)

    return None


def classify(error_text, error_at=None):
    """Return {'kind': 'usage_limit' | 'rate_limit' | None, 'reset_time': <aware UTC datetime | None>}
    for a failed Claude turn's error text. The classifier recognises usage
    limits by: the literal 'usage_limit_reached' (underscores), the ASSUMED
    phrases 'usage limit' / 'limit reached' (with spaces), or a 'resets ...'
    clause that signals a usage limit even when the literal phrase is absent.
    'rate_limit' is returned only when no usage-limit signal is present but a
    rate-limit signal is. 'None' is returned when neither signal is present.
    `reset_time` is parsed from the message when possible, else None.

    *error_at* is the moment the error occurred (default: now UTC). Used by
    the reset-time parser to find the next occurrence of a time-only or
    month+day form."""
    text = error_text or ""
    text_lower = text.lower()

    # Usage-limit detection: literal api_error field or ASSUMED phrases
    if "usage_limit_reached" in text_lower:
        return {"kind": "usage_limit", "reset_time": _parse_reset_time(text, error_at)}
    if any(p in text_lower for p in _USAGE_LIMIT_PHRASES):
        return {"kind": "usage_limit", "reset_time": _parse_reset_time(text, error_at)}

    # Check for "resets <time-like> (<tz>)" pattern -- only classify as usage
    # limit when the value is time-like AND the timezone is a real IANA zone.
    m = _RESET_RE.search(text)
    if m:
        value_str = m.group(1)
        tz_name = m.group(2).strip()
        valid_zones = _get_valid_timezones()
        if tz_name in valid_zones and _is_time_like(value_str):
            return {"kind": "usage_limit", "reset_time": _parse_reset_time(text, error_at)}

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
