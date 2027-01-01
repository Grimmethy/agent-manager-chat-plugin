'''Tests for cletus_orders.needs_pass when the owner asks the handler to reply. Run with:
python -m unittest tests.test_cletus_orders_handler_ask
Pure string functions only: nothing reaches Discord or a model.'''
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_000_sandbox_home  # noqa: F401
import cletus_orders  # noqa: E402

REFUSAL = "I can't do that, I'm the one who replies here"


class HandlerAskTests(unittest.TestCase):
    def test_exact_owner_sentence_with_refusal_needs_pass(self):
        self.assertTrue(cletus_orders.needs_pass('Cletus Ask your handler to reply for you', REFUSAL))

    def test_pass_that_to_handler_needs_pass_whatever_the_reply(self):
        self.assertTrue(cletus_orders.needs_pass('pass that to your handler', 'Sure.'))
        self.assertTrue(cletus_orders.needs_pass('pass that to your handler', REFUSAL))

    def test_each_verb_with_handler_needs_pass(self):
        for verb in ('ask', 'tell', 'get', 'have', 'let', 'pass', 'send', 'call'):
            with self.subTest(verb=verb):
                self.assertTrue(cletus_orders.needs_pass(f'{verb} your handler about it', REFUSAL))

    def test_question_about_handler_stays_false(self):
        self.assertFalse(cletus_orders.needs_pass('who is your handler?', REFUSAL))

    def test_statement_about_handler_stays_false(self):
        self.assertFalse(cletus_orders.needs_pass('my handler is great', REFUSAL))

    def test_handler_inside_another_word_does_not_count(self):
        self.assertFalse(cletus_orders._asks_handler('ask the handlers team'))

    def test_empty_owner_text_is_not_a_handler_ask(self):
        self.assertFalse(cletus_orders._asks_handler(None))
        self.assertFalse(cletus_orders._asks_handler(''))

    def test_upper_case_owner_sentence_needs_pass(self):
        self.assertTrue(cletus_orders.needs_pass('CLETUS ASK YOUR HANDLER TO REPLY FOR YOU', REFUSAL))
        self.assertTrue(cletus_orders._asks_handler('Tell Your HANDLER to reply'))

    def test_trailing_punctuation_and_spaces_still_need_pass(self):
        self.assertTrue(cletus_orders.needs_pass('ask your handler.', REFUSAL))
        self.assertTrue(cletus_orders.needs_pass('  ask your handler to reply!  ', REFUSAL))

    def test_verb_inside_another_word_does_not_count_for_owner_ask(self):
        self.assertFalse(cletus_orders.needs_pass('mask your handler', REFUSAL))
        self.assertFalse(cletus_orders.needs_pass('task your handler', REFUSAL))
        self.assertFalse(cletus_orders._asks_handler('task your handler'))
        self.assertFalse(cletus_orders._asks_handler('mask your handler'))


if __name__ == '__main__':
    unittest.main()
