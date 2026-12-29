"""Plain string builders for FF-6 job thread messages.

No model call, no timer, no network. The event fields follow the FF-4 contract:
job_id, task_id, state (building|in_review|merged|stopped), private (bool),
source_channel_id, stop_reason, merged_summary.
"""

PROGRESS_STATES = ('building', 'in_review', 'merged', 'stopped')

_PROGRESS_LINES = {
    'building': 'Job {job_id}: building.',
    'in_review': 'Job {job_id}: in review.',
    'merged': 'Job {job_id}: merged.',
    'stopped': 'Job {job_id}: stopped.',
}


def _state_of(event):
    state = event.get('state')
    return state


def build_progress_text(event, config):
    """Return the progress message for a job event in one of the four states.

    Raises ValueError for any other state so the caller sees the bad state.
    A private job omits its task_id; the job_id line is always present.
    """
    state = _state_of(event)
    if state not in PROGRESS_STATES:
        raise ValueError('unknown job state: %r' % (state,))
    job_id = event.get('job_id')
    text = _PROGRESS_LINES[state].format(job_id=job_id)
    if not event.get('private') and event.get('task_id') is not None:
        text += ' Task: %s.' % event['task_id']
    owner_id = config.get('owner_id') if config else None
    if owner_id:
        text = '<@%s> %s' % (owner_id, text)
    return text


def build_final_text(event):
    """Return the final message: what was merged, or why the job was stopped.

    Raises ValueError for any state other than merged or stopped.
    A missing summary or reason is said explicitly, never left blank.
    """
    state = _state_of(event)
    job_id = event.get('job_id')
    if state == 'merged':
        summary = event.get('merged_summary')
        if not summary:
            summary = 'no summary given'
        return 'Job %s merged: %s' % (job_id, summary)
    if state == 'stopped':
        reason = event.get('stop_reason')
        if not reason:
            reason = 'no stop reason given'
        return 'Job %s stopped: %s' % (job_id, reason)
    raise ValueError('no final message for job state: %r' % (state,))
