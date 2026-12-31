import asyncio
import threading
import time
import types
import unittest
from unittest import mock

import job_discord
import job_threads


class Store:
    def get_thread_id(self, job_id):
        return '9'


class PostOnceTest(unittest.TestCase):
    def test_a_send_that_timed_out_does_not_go_out_later(self):
        loop = asyncio.new_event_loop()
        thread = threading.Thread(target=loop.run_forever, daemon=True)
        thread.start()
        self.addCleanup(loop.call_soon_threadsafe, loop.stop)
        while not loop.is_running():
            time.sleep(0.01)
        sent = []

        async def slow():
            await asyncio.sleep(0.3)
            sent.append(1)

        discord_client = job_discord.JobDiscord(types.SimpleNamespace(client_loop=loop), '1')
        with mock.patch.object(job_discord, 'SEND_WAIT_SECONDS', 0.05, create=True):
            with self.assertRaises(Exception):
                discord_client._run(slow())
        time.sleep(0.6)
        self.assertEqual(sent, [])

    def test_a_retry_of_the_final_line_does_not_repeat_the_progress_line(self):
        posts = []

        class Client:
            def post_message(self, channel_id, text):
                if 'merged:' in text and len(posts) == 1:
                    posts.append('failed')
                    raise OSError('net')
                posts.append(text)

        event = {'job_id': 't1', 'task_id': 't1', 'state': 'merged', 'private': False, 'source_channel_id': '3',
                 'stop_reason': None, 'merged_summary': 'x'}
        with self.assertRaises(OSError):
            job_threads.handle_task_event(event, {}, Client(), Store())
        job_threads.handle_task_event(event, {}, Client(), Store())
        self.assertEqual([p for p in posts if p != 'failed'], ['Job t1: merged. Task: t1.', 'Job t1 merged: x'])


if __name__ == '__main__':
    unittest.main()
