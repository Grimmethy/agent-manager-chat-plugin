'''FF-6 owner and member comment routing in job threads.

Run: .venv/bin/python -m unittest tests.test_job_comments
'''
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import job_comments  # noqa: E402

OWNER = '42'
MEMBER = '77'


def make_job_map():
    return {'thread-1': {'job_id': 'job-7', 'state': 'building'}}


class OwnerCommentTest(unittest.TestCase):
    def test_owner_comment_on_known_thread_returns_owner(self):
        jobs = make_job_map()
        branch = job_comments.route_thread_comment(
            jobs, 'thread-1', OWNER, OWNER, 'please keep scope small')
        self.assertEqual(branch, 'owner')

    def test_owner_comment_is_appended_to_job_comments(self):
        jobs = make_job_map()
        job_comments.route_thread_comment(
            jobs, 'thread-1', OWNER, OWNER, 'please keep scope small')
        self.assertEqual(
            jobs['thread-1']['comments'],
            [{'author_id': OWNER, 'text': 'please keep scope small'}])

    def test_owner_comment_does_not_change_status(self):
        jobs = make_job_map()
        job_comments.route_thread_comment(
            jobs, 'thread-1', OWNER, OWNER, 'hi')
        self.assertEqual(jobs['thread-1']['state'], 'building')

    def test_owner_comment_on_unknown_thread_raises(self):
        with self.assertRaises(ValueError):
            job_comments.route_thread_comment(
                make_job_map(), 'thread-missing', OWNER, OWNER, 'hi')

    def test_missing_owner_id_raises(self):
        with self.assertRaises(ValueError):
            job_comments.route_thread_comment(
                make_job_map(), 'thread-1', MEMBER, None, 'hi')

    def test_missing_owner_id_raises_even_for_owner_looking_author(self):
        with self.assertRaises(ValueError):
            job_comments.route_thread_comment(
                make_job_map(), 'thread-1', None, None, 'hi')


class MemberCommentTest(unittest.TestCase):
    def test_member_comment_on_known_thread_returns_member(self):
        jobs = make_job_map()
        branch = job_comments.route_thread_comment(
            jobs, 'thread-1', MEMBER, OWNER, 'nice work')
        self.assertEqual(branch, 'member')

    def test_member_comment_goes_to_member_comments_only(self):
        jobs = make_job_map()
        job_comments.route_thread_comment(
            jobs, 'thread-1', MEMBER, OWNER, 'nice work')
        self.assertEqual(
            jobs['thread-1']['member_comments'],
            [{'author_id': MEMBER, 'text': 'nice work'}])
        self.assertNotIn('comments', jobs['thread-1'])

    def test_member_comment_leaves_status_unchanged(self):
        jobs = make_job_map()
        job_comments.route_thread_comment(
            jobs, 'thread-1', MEMBER, OWNER, 'nice work')
        self.assertEqual(jobs['thread-1']['state'], 'building')

    def test_member_comment_on_unknown_thread_returns_member_and_changes_nothing(self):
        jobs = make_job_map()
        before = repr(jobs)
        branch = job_comments.route_thread_comment(
            jobs, 'thread-missing', MEMBER, OWNER, 'nice work')
        self.assertEqual(branch, 'member')
        self.assertEqual(repr(jobs), before)


if __name__ == '__main__':
    unittest.main()
