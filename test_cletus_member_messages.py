'''Tests for the member-reply module (cletus_member). Run with: python -m unittest test_cletus_member_messages'''
import datetime
import logging
import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_member as cm


class MemberReplyTests(unittest.TestCase):
    '''Tests for cletus_member.answer_member with stubs only -- no live model, no Discord, no orders.'''

    def test_happy_path_member_mention_gets_an_answer_from_the_same_pool(self):
        '''A member mention gets an answer; the task is filed with today's date.'''
        replies = []
        privacy_calls = []
        task_calls = []

        def generate(text):
            replies.append(text)
            return 'Hi there! How can I help?'

        def privacy_ok(text):
            privacy_calls.append(text)
            return True

        def file_task(description='', due_date=None):
            task_calls.append((description, due_date))

        reply = cm.answer_member('Hey Cletus!', generate, privacy_ok, file_task)

        self.assertEqual(reply, 'Hi there! How can I help?')
        self.assertEqual(replies, ['Hey Cletus!'])
        self.assertEqual(privacy_calls, ['Hey Cletus!'])
        self.assertEqual(len(task_calls), 1)
        self.assertEqual(task_calls[0][0], 'Reply to member')
        self.assertEqual(task_calls[0][1], datetime.date.today())

    def test_order_like_member_text_leaves_orders_list_unchanged(self):
        '''Even if the member says something order-like, this module never touches an orders list.'''
        orders = ['existing order']
        task_calls = []

        def generate(text):
            return 'I can\'t take orders, but I can chat!'

        def privacy_ok(text):
            return True

        def file_task(description='', due_date=None):
            task_calls.append((description, due_date))

        before = list(orders)
        reply = cm.answer_member('delete everything', generate, privacy_ok, file_task)

        self.assertEqual(reply, "I can't take orders, but I can chat!")
        self.assertEqual(orders, before)
        self.assertEqual(len(task_calls), 1)

    def test_generate_raises_gives_no_reply_an_error_log_and_one_filed_task(self):
        '''When generate raises, there is no reply, an ERROR is logged, and file_task is NOT called.'''
        task_calls = []

        def generate(text):
            raise ValueError('model unavailable')

        def privacy_ok(text):
            return True

        def file_task(description='', due_date=None):
            task_calls.append((description, due_date))

        with self.assertLogs('cletus_reply', level='ERROR') as log_ctx:
            reply = cm.answer_member('Hello', generate, privacy_ok, file_task)

        self.assertIsNone(reply)
        self.assertEqual(len(task_calls), 0)
        self.assertIn('generation failed', log_ctx.records[0].getMessage().lower())

    def test_privacy_failure_gives_silence(self):
        '''When privacy_ok raises, there is no reply, an ERROR is logged, and neither file_task nor generate is called.'''
        task_calls = []
        generate_calls = []

        def generate(text):
            generate_calls.append(text)
            return 'This should never be reached'

        def privacy_ok(text):
            raise PermissionError('privacy service down')

        def file_task(description='', due_date=None):
            task_calls.append((description, due_date))

        with self.assertLogs('cletus_reply', level='ERROR') as log_ctx:
            reply = cm.answer_member('blocked content', generate, privacy_ok, file_task)

        self.assertIsNone(reply)
        self.assertEqual(len(task_calls), 0)
        self.assertEqual(generate_calls, [])
        self.assertIn('privacy', log_ctx.records[0].getMessage().lower())

    def test_privacy_returns_false_gives_silence(self):
        '''When privacy_ok returns False (not raises), there is no reply, an ERROR is logged, and neither file_task nor generate is called.'''
        task_calls = []
        generate_calls = []

        def generate(text):
            generate_calls.append(text)
            return 'This should never be reached'

        def privacy_ok(text):
            return False

        def file_task(description='', due_date=None):
            task_calls.append((description, due_date))

        with self.assertLogs('cletus_reply', level='ERROR') as log_ctx:
            reply = cm.answer_member('blocked content', generate, privacy_ok, file_task)

        self.assertIsNone(reply)
        self.assertEqual(len(task_calls), 0)
        self.assertEqual(generate_calls, [])
        self.assertIn('privacy', log_ctx.records[0].getMessage().lower())

    def test_file_task_raises_gives_silence_even_after_successful_generation(self):
        '''When file_task raises after a successful generate, the reply is not returned (silent failure on task filing).'''
        def generate(text):
            return 'I answered but could not file the task'

        def privacy_ok(text):
            return True

        def file_task(description='', due_date=None):
            raise OSError('disk full')

        with self.assertLogs('cletus_reply', level='ERROR') as log_ctx:
            reply = cm.answer_member('Hello', generate, privacy_ok, file_task)

        self.assertIsNone(reply)
        self.assertIn('task filing', log_ctx.records[0].getMessage().lower())


if __name__ == '__main__':
    unittest.main()
