'''Wiring for FF-6 job threads: the only reader of the settings public_threads_enabled,
job_store_path and private_channel_id.

build_job_threads(config) opens the job store, or returns None when it cannot.
on_task_event(event, config, discord_client, store) routes one job task event.
No caller yet: the next step of the chain calls these two functions. No timer, no polling.
'''
import logging

import job_messages
import job_threads
from job_store import JobStore

log = logging.getLogger(__name__)


def build_job_threads(config):
    '''Return a JobStore for config['job_store_path'], or None if the path is missing
    or the file cannot be opened. The error class name is logged.'''
    path = config.get('job_store_path')
    if not path:
        log.warning('job threads: job_store_path is not set; job threads are off')
        return None
    try:
        return JobStore(path)
    except (OSError, ValueError) as exc:
        log.warning('job threads: job store %s could not be opened (%s); job threads are off',
                    path, type(exc).__name__)
        return None


def on_task_event(event, config, discord_client, store):
    '''Route one job task-state event.

    Does nothing unless config['public_threads_enabled'] is exactly True.
    A private event with no private_channel_id is logged and dropped; it is never posted elsewhere.
    With store None, a non-private event's progress text goes to event['source_channel_id'].
    Every other case goes to job_threads.handle_task_event.
    '''
    if config.get('public_threads_enabled') is not True:
        return
    private = bool(event.get('private'))
    if private and not config.get('private_channel_id'):
        log.warning('job threads: private event for job %s dropped; private_channel_id is not set',
                    event.get('job_id'))
        return
    if store is None and not private:
        text = job_messages.build_progress_text(event, config)
        discord_client.post_message(event['source_channel_id'], text)
        return
    job_threads.handle_task_event(event, config, discord_client, store)
