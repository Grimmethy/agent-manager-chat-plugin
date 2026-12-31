'''FF-6 job threads: one public thread per job; private jobs stay in the private channel.

Event fields follow the FF-4 contract used by job_messages. Interfaces the caller provides:
  store.get_thread_id(job_id) -> thread_id or None
  store.set_thread_id(job_id, thread_id)
  store.record_thread_error(job_id, reason)
  discord_client.create_thread(channel_id, name) -> thread_id
  discord_client.post_message(channel_id, text)
No retry loop, no timer, no polling.
'''
import job_messages


def _create_thread(config, discord_client, job_id):
    '''Return (thread_id, None) on success or (None, reason) on failure. One call only.'''
    try:
        thread_id = discord_client.create_thread(
            config['clankers_channel_id'], 'job-%s' % job_id)
    except Exception as exc:
        return None, str(exc) or type(exc).__name__
    if not thread_id:
        return None, 'create_thread returned no id'
    return thread_id, None


def handle_task_event(event, config, discord_client, store):
    '''Route one job task-state event.

    Private jobs: progress goes only to config['private_channel_id'], or to the owner as a private message when that is not set; no thread calls.
    Public jobs: reuse the stored thread, or create one and store its id before posting.
    If thread creation fails, progress goes to the source channel and the reason is recorded.
    '''
    text = job_messages.build_progress_text(event, config)
    job_id = event['job_id']
    if event.get('private'):
        if config.get('private_channel_id'):
            discord_client.post_message(config['private_channel_id'], text)
        else:
            discord_client.post_to_owner(text)
        return
    thread_id = store.get_thread_id(job_id)
    if not thread_id:
        thread_id, reason = _create_thread(config, discord_client, job_id)
        if reason is not None:
            discord_client.post_message(event['source_channel_id'], text)
            store.record_thread_error(job_id, reason)
            return
        store.set_thread_id(job_id, thread_id)
    if not event.get('progress_posted'):
        discord_client.post_message(thread_id, text)
        event['progress_posted'] = True  # kept with the event, so a retry of the final line does not repeat this one
    if event['state'] in ('merged', 'stopped'):
        discord_client.post_message(thread_id, job_messages.build_final_text(event))
