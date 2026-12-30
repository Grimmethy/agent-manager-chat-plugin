'''A chat reply is not cut after a fixed number of steps: what the chat asks for reaches the command that runs Claude.'''
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import chat_sessions


class NoStepLimitTest(unittest.TestCase):
    def test_a_claude_turn_asks_for_far_more_steps_than_a_long_job_needs(self):
        with tempfile.TemporaryDirectory() as folder:
            session = chat_sessions._new_session([folder], None, 'claude', 'sonnet', None)
            chat_sessions._write_session(Path(folder), session)
            answer = {'response': 'done', 'model': 'sonnet', 'sessionId': None}
            with mock.patch.object(chat_sessions.claude_client, 'generate', return_value=answer) as generate, \
                    mock.patch.object(chat_sessions.model_stats_client, 'record_call'):
                list(chat_sessions.stream_message(Path(folder), session['id'], 'a long job'))
            self.assertGreaterEqual(generate.call_args.kwargs['max_turns'], 1000)
            self.assertEqual(generate.call_args.kwargs['timeout_s'], chat_sessions.CHAT_CLAUDE_TIMEOUT_S)


if __name__ == '__main__':
    unittest.main()
