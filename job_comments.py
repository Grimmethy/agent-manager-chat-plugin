'''Route owner and member comments posted in job threads.

route_thread_comment makes no Discord calls and persists nothing. It only
mutates the job record dict it is given. Owner comments are recorded on the
job because the readiness doc confirms there is no job intake yet.
'''


def route_thread_comment(job_map, thread_id, author_id, owner_id, text):
    if owner_id is None:
        raise ValueError('owner_id is required')
    job = job_map.get(thread_id)
    if author_id == owner_id:
        if job is None:
            raise ValueError('no job for thread %r' % (thread_id,))
        job.setdefault('comments', []).append(
            {'author_id': author_id, 'text': text})
        return 'owner'
    if job is not None:
        job.setdefault('member_comments', []).append(
            {'author_id': author_id, 'text': text})
    return 'member'
