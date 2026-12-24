"""The one host-clock reader for reply prompts.

Pure date helpers plus host_now() for the live clock. now_context() builds the block that tells the model today's weekday, date,
time and zone, and the business days ahead. Weekends are skipped; holidays are not.
"""
from datetime import date, datetime, timedelta

WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def host_now():
    """The current time on the host, timezone-aware."""
    return datetime.now().astimezone()


def add_business_days(start_date, n):
    """The date reached after counting n weekdays forward from start_date.

    Weekends are skipped and holidays are not. n == 0 returns start_date unchanged. Raises ValueError when n < 0.
    """
    if n < 0:
        raise ValueError(f"n must be >= 0, got {n}")
    current = start_date
    remaining = n
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def business_day_table(start_date, count=10):
    """(offset, weekday name, ISO date) for the next `count` business days after start_date."""
    rows = []
    for offset in range(1, count + 1):
        d = add_business_days(start_date, offset)
        rows.append((offset, WEEKDAY_NAMES[d.weekday()], d.isoformat()))
    return rows


def now_context(now=None):
    """The three-line calendar block for a reply prompt. Falls back to host_now() when now is None."""
    if now is None:
        now = host_now()
    days = ", ".join(f"+{offset} {weekday} {iso}" for offset, weekday, iso in business_day_table(now.date()))
    return "\n".join([
        f"Today is {WEEKDAY_NAMES[now.weekday()]}, {now.date().isoformat()}.",
        f"Time: {now:%H:%M} {now.tzname()}.",
        f"Business days from today: {days}.",
    ])
