'''Spreads the weekly Claude allowance over the week: says until when the automatic rounds hold back (chat_rounds.py).

The owner sets two values in the dashboard's dashboard-settings.json. Neither has a default, and one that is not set limits nothing:
    chatRoundsAheadHours   how far ahead of an even spread over the week the rounds may run, in hours (0 or more)
    chatRoundsFreePercent  the share of the weekly allowance the rounds leave free for urgent work, in percent (0 to 100)
The settings are read each time, so a change needs no restart.

The usage is read from the plan-usage.json files the model gateways write ({"at", "sevenDay": {"utilization" 0-1, "resetsAt" epoch
seconds}}); no model call is made. AGENT_MANAGER_CHAT_PLAN_USAGE is the file pattern to look at. The newest reading of all matches
counts, so the pattern must only match gateways of the login the chats use. A reading older than usage.STALE_AFTER_SECONDS, or of a week
that has been reset since, is old. A missing or old reading holds nothing back.
'''
import glob
import json
import math
import os
from datetime import datetime, timedelta, timezone

import config
import usage

AHEAD_KEY, FREE_KEY = 'chatRoundsAheadHours', 'chatRoundsFreePercent'
PATTERN_VAR = 'AGENT_MANAGER_CHAT_PLAN_USAGE'
DEFAULT_PATTERN = '~/.local/state/*/*/plan-usage.json'
WEEK = timedelta(days=7)
NO_READING = 'No usage reading was found, so the weekly pace is not checked'
OLD_READING = 'The usage reading is old, so the weekly pace is not checked'


def _json(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _number(value, low, high):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and low <= value <= high
    return value if ok else None


def _settings():
    '''(ahead hours, free percent, a note about a value that cannot be used). A value that is not set is None.'''
    stored = _json(os.path.join(str(config.CORE_REPO_ROOT), 'dashboard-settings.json'))
    values, wrong = [], []
    for key, high in ((AHEAD_KEY, 24 * 7), (FREE_KEY, 100)):
        raw = stored.get(key)
        values.append(_number(raw, 0, high))
        if values[-1] is None and raw not in (None, ''):
            wrong.append(f'The setting {key} needs a number from 0 to {high} and is not used')
    return values[0], values[1], '. '.join(wrong)


def _reading(path):
    '''(written at, share used 0-1, reset time) of one plan-usage.json, or None.'''
    data = _json(path)
    week = data.get('sevenDay')
    if not isinstance(week, dict):
        return None
    used, resets = _number(week.get('utilization'), 0, 10), _number(week.get('resetsAt'), 1, 1e11)
    try:
        at = datetime.fromisoformat(str(data.get('at')).replace('Z', '+00:00'))
    except ValueError:
        return None
    if used is None or resets is None or at.tzinfo is None:
        return None
    return at, used, datetime.fromtimestamp(resets, timezone.utc)


def _newest():
    pattern = os.path.expanduser(os.environ.get(PATTERN_VAR) or DEFAULT_PATTERN)
    found = [reading for reading in map(_reading, glob.glob(pattern)) if reading]
    return max(found, default=None)


def check(now):
    '''(until, note). until is the time the rounds go on when they hold back now, else None. note is plain text for the status: why they
    hold back, or why the pace is not checked; empty when there is nothing to say.'''
    ahead, free, wrong = _settings()
    if ahead is None and free is None:
        return None, wrong
    reading = _newest()
    if reading is None:
        return None, '. '.join(filter(None, (wrong, NO_READING)))
    at, used, reset = reading
    if now >= reset or (now - at).total_seconds() > usage.STALE_AFTER_SECONDS:
        return None, '. '.join(filter(None, (wrong, OLD_READING)))
    start = reset - WEEK
    until, why = None, ''
    if ahead is not None:
        due = min(start + used * WEEK - timedelta(hours=ahead), reset)
        if now < due:
            passed = max(0.0, (now - start) / WEEK)
            until, why = due, f'{used:.0%} of the weekly allowance is used and {passed:.0%} of the week has passed'
    if free is not None and used >= 1 - free / 100 - 1e-9:
        until, why = reset, f'{used:.0%} of the weekly allowance is used and {free:g}% is to stay free for urgent work'
    return until, why if until else wrong
