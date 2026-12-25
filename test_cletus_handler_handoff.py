'''Tests for handing work to the handler honestly. Run with: python -m unittest test_cletus_handler_handoff'''
import asyncio
import os
import tempfile
import unittest

import test_000_sandbox_home  # noqa: F401  (must run before any Cletus import)
import cletus_handoff_claim as chc
import cletus_reply as cr
import cletus_requests as rq
from test_cletus_requests import Base, OWNER, message

ORDER = ('Your job would be to send this information to your handler so that the handler can make sure the different '
         'pieces of it go to the right place.')


class HandoffTests(Base):
    def run_with(self, msg, answers, prompts=None):
        answers = list(answers)

        def generate(prompt, num_predict=0):
            if prompts is not None:
                prompts.append(prompt)
            return {'response': answers.pop(0) if len(answers) > 1 else answers[0]}
        handler = cr.make_handler(OWNER, generate=generate, status=lambda: 'idle')
        asyncio.run(handler.reply(msg))
        return '\n'.join(msg.channel.sent)

    def test_the_owners_order_is_filed_and_its_id_quoted(self):
        msg = message(ORDER, number=4242)
        said = self.run_with(msg, ['Got it - passing this to the handler.'])
        [row] = rq.open_requests()
        self.assertIn(ORDER, row['words'] if row['words'] == ORDER else row['words'])
        self.assertEqual(row['id'], '4242')
        self.assertIn('4242', said)

    def test_phrasings_create_exactly_one_request(self):
        for number, text in enumerate(('tell your handler to look at the logs', 'send this to your handler', 'pass this to the handler'), 10):
            self.run_with(message(text, number=number), ['Ok.'])
        self.assertEqual(len(rq.all_requests()), 3)

    def test_a_member_or_a_quote_files_nothing(self):
        self.run_with(message('send this to your handler', author='333'), ['Ok.'])
        self.run_with(message('> send this to your handler'), ['Ok.'])
        self.assertEqual(rq.all_requests(), [])

    def test_a_claim_with_no_request_is_redrafted(self):
        prompts = []
        msg = message('nice weather today')
        said = self.run_with(msg, ['Passed to my handler.', 'It is nice.'], prompts)
        self.assertEqual(said, 'It is nice.')
        self.assertEqual(len(prompts), 2)
        self.assertIn(chc.NUDGE, prompts[1])
        self.assertEqual(rq.all_requests(), [])

    def test_a_claim_that_stays_is_never_sent(self):
        msg = message('nice weather today')
        with self.assertLogs('cletus_reply', 'ERROR'):
            said = self.run_with(msg, ['I passed this to my handler.'])
        self.assertNotIn('handler', said.lower().replace('privacy', ''))

    def test_the_model_facts_reach_the_prompt(self):
        with tempfile.TemporaryDirectory() as folder:
            page = os.path.join(folder, 'facts.md')
            with open(page, 'w') as f:
                f.write('ornith 35b is a mixture of experts with about 3B active.')
            os.environ[chc.FACTS_ENV] = page
            self.addCleanup(os.environ.pop, chc.FACTS_ENV, None)
            prompts = []
            self.run_with(message('do you know ornith 35b?'), ['Yes.'], prompts)
        self.assertIn('about 3B active', prompts[0])


if __name__ == '__main__':
    unittest.main()
