'''What the system is doing, read only, for Cletus to tell the owner (awake FF-4).

report() returns a short plain text: which lanes are busy and on what, what is waiting on the owner, and what merged today.
It only reads: two GETs on the core dashboard and the finished-task records of each project's pipeline. A part that cannot
be read says so in the text, so Cletus says he cannot see it instead of guessing.
'''
import collections
import datetime
import json
import logging
import os
import urllib.request

import cletus_requests
import config
from internal_api_client import CORE_DASHBOARD_URL

log = logging.getLogger('cletus_status')

# Lines listed per part, so the report stays about one Discord message long; the rest are counted, never dropped silently.
LIST_LINES = 10
UNSEEN = 'cannot be read right now'
BUILT = 'What we built today (work merged into the system)'


def _get(path):
    # 10 s is what internal_api_client gives its own dashboard reads.
    with urllib.request.urlopen(f'{CORE_DASHBOARD_URL}{path}', timeout=10) as response:
        return json.load(response)


def _listed(lines):
    extra = len(lines) - LIST_LINES
    return lines[:LIST_LINES] + ([f'and {extra} more'] if extra > 0 else [])


def busy_lanes(get=_get):
    lanes = [i for i in get('/api/instances') if i.get('currentTaskId') and not i.get('stale')]
    lines = [f"{i['instanceId']} ({i.get('currentPass') or i.get('status') or 'working'}, {i.get('projectLabel') or 'unknown project'}): "
             f"{i['currentTaskId']}" for i in lanes]
    return f'Busy lanes: {len(lines)}', _listed(lines)


def lane_free(get=_get):
    # True when at least one non-stale worker has no current task. Read failures raise.
    return any(not i.get('stale') and not i.get('currentTaskId') for i in get('/api/instances'))


def waiting_on_owner(get=_get):
    rows = [r for r in get('/api/owner-holds')['rows'] if r.get('mode') == 'on']
    rows.sort(key=lambda r: r.get('ageS') or 0)
    lines = [f"{os.path.basename(str(r.get('project')))}: {r.get('question')}" for r in rows]
    return f'Waiting on the owner: {len(lines)} (newest first)', _listed(lines)


def merged_today(projects_file=None, now=None):
    now = now or datetime.datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with open(projects_file or os.path.join(config.CORE_REPO_ROOT, 'projects.json'), encoding='utf-8') as f:
        projects = json.load(f)
    projects = projects.get('projects', projects) if isinstance(projects, dict) else projects
    merged, seen, unreadable = [], set(), 0
    for project in projects:
        done = os.path.realpath(os.path.join(project.get('pipelineDir') or '', 'queue', 'done'))
        if done in seen or not os.path.isdir(done):
            continue
        seen.add(done)
        for entry in os.scandir(done):
            # A record is rewritten when it merges, so one untouched since midnight cannot have merged today.
            if not entry.name.endswith('.json') or entry.stat().st_mtime < midnight.timestamp():
                continue
            try:
                with open(entry.path, encoding='utf-8') as f:
                    record = json.load(f)
                when = record.get('mergedAt')
                if when and datetime.datetime.fromisoformat(when.replace('Z', '+00:00')) >= midnight:
                    merged.append((when, f"{project.get('label')}: {record.get('title')}"))
            except (OSError, ValueError, TypeError, AttributeError):
                unreadable += 1
    newest = [line for _, line in sorted(merged, reverse=True)]
    lines = _listed(newest)
    if newest:
        # Only the newest titles are listed, so the counts are what lets him sum up the whole day.
        counts = collections.Counter(line.split(': ', 1)[0] for line in newest).most_common()
        lines.insert(0, 'By project: ' + ', '.join(f'{name} {count}' for name, count in counts))
    if unreadable:
        lines.append(f'{unreadable} task records could not be read')
    return f'{BUILT}: {len(merged)} (newest first)', lines


def handler_list(read=cletus_requests.open_requests):
    rows = read()
    lines = [f"{r.get('at')}: {str(r.get('words'))[:120]}" for r in reversed(rows)]
    return f'Waiting on your handler: {len(rows)} (newest first)', _listed(lines)


def report(parts=None):
    '''The whole report. Each part fails on its own.'''
    out = []
    for name, part in parts or (('Busy lanes', busy_lanes), ('Waiting on the owner', waiting_on_owner),
                               ('Waiting on your handler', handler_list), (BUILT, merged_today)):
        try:
            head, lines = part()
        except Exception:
            log.exception('Cletus status part failed: %s', name)
            head, lines = f'{name}: {UNSEEN}', []
        out.append('\n'.join([head] + [f'- {line}' for line in lines]))
    return '\n'.join(out)
