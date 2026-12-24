'''Tests for cletus_grill_round: the next round of grill questions, with a fake generate and a temporary HOME.'''
import test_000_sandbox_home  # noqa: F401 -- must be the first local import; it moves HOME and guards the live service

import tempfile
import unittest

import cletus_grill_round as rnd
import cletus_grill_store as store

KEY = '123456789'


class FakeGenerate:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        item = self.replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        return {'response': item}


def good(*pairs):
    lines = []
    for n, (question, answer) in enumerate(pairs, 1):
        lines.append(f'{n}. {question}')
        lines.append(f'Recommended: {answer}')
    return '\n'.join(lines)


THREE = good(
    ('Who is it for?', 'The club members'),
    ('What must not happen?', 'No one is charged'),
    ('How do we know it works?', 'The rota is posted each week'),
)


class GrillRoundTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = folder.name
        self.record = store.start_grill(self.state, KEY, 'a rota for the club', '42')

    def ask(self, *replies):
        gen = FakeGenerate(*replies)
        return rnd.next_round(self.record, gen), gen

    def reload(self):
        self.record = store.read_open_grill(self.state, KEY)

    def test_normal_round_of_three_is_accepted_by_add_round(self):
        result, gen = self.ask(THREE)
        self.assertEqual(result['status'], 'round')
        self.assertIsNone(result['error'])
        self.assertEqual([q['id'] for q in result['questions']], ['q1', 'q2', 'q3'])
        self.assertEqual(len(gen.prompts), 1)
        rec = store.add_round(self.state, KEY, result['questions'])
        self.assertEqual(len(rec['rounds'][0]), 3)

    def test_repeated_answered_and_open_questions_are_left_out(self):
        store.add_round(self.state, KEY, [
            {'id': 'q1', 'text': 'Who is it for?', 'recommended_answer': 'The members'},
            {'id': 'q2', 'text': 'What must not happen?', 'recommended_answer': 'No one is charged'},
        ])
        store.record_answer(self.state, KEY, 'q1', 'The members', '555')
        self.reload()
        reply = good(
            ('who is it for', 'The members'),
            ('What must not happen?!', 'Nothing'),
            ('Where is it posted?', 'Discord'),
        )
        result, _ = self.ask(reply)
        self.assertEqual(result['status'], 'round')
        self.assertEqual([q['text'] for q in result['questions']], ['Where is it posted?'])
        self.assertEqual([q['id'] for q in result['questions']], ['q3'])

    def test_question_without_recommended_answer_is_left_out(self):
        reply = '1. Who is it for?\n2. What must not happen?\nRecommended: No one is charged'
        result, _ = self.ask(reply)
        self.assertEqual(result['status'], 'round')
        self.assertEqual(len(result['questions']), 1)
        self.assertEqual(result['questions'][0]['text'], 'What must not happen?')
        self.assertEqual(result['questions'][0]['id'], 'q1')

    def test_unreadable_then_readable_asks_once_more(self):
        result, gen = self.ask('Happy to help with the club idea!', THREE)
        self.assertEqual(result['status'], 'round')
        self.assertEqual(len(gen.prompts), 2)
        self.assertIn('could not be used', gen.prompts[1])

    def test_unreadable_twice_fails_with_no_questions(self):
        result, gen = self.ask('Happy to help!', '')
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['questions'], [])
        self.assertTrue(result['error'])
        self.assertEqual(len(gen.prompts), 2)

    def test_raised_call_fails_at_once_with_class_name(self):
        result, gen = self.ask(RuntimeError('model down'))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['questions'], [])
        self.assertIn('RuntimeError', result['error'])
        self.assertEqual(len(gen.prompts), 1)

    def test_nothing_left_to_ask(self):
        result, gen = self.ask('NOTHING LEFT TO ASK')
        self.assertEqual(result['status'], 'nothing_left')
        self.assertEqual(result['questions'], [])
        self.assertIsNone(result['error'])
        self.assertEqual(len(gen.prompts), 1)

    def test_ids_go_on_after_q3(self):
        store.add_round(self.state, KEY, [
            {'id': 'q1', 'text': 'Who is it for?', 'recommended_answer': 'The members'},
            {'id': 'q2', 'text': 'What must not happen?', 'recommended_answer': 'No one is charged'},
            {'id': 'q3', 'text': 'How do we know it works?', 'recommended_answer': 'Weekly check'},
        ])
        self.reload()
        result, _ = self.ask(good(('Where is it posted?', 'Discord')))
        self.assertEqual(result['status'], 'round')
        self.assertEqual([q['id'] for q in result['questions']], ['q4'])

    def test_prompt_holds_idea_answers_open_questions_and_rules(self):
        store.add_round(self.state, KEY, [
            {'id': 'q1', 'text': 'Who is it for?', 'recommended_answer': 'The members'},
            {'id': 'q2', 'text': 'What must not happen?', 'recommended_answer': 'No one is charged'},
        ])
        store.record_answer(self.state, KEY, 'q1', 'The club members', '555')
        self.reload()
        prompt = rnd.build_prompt(self.record)
        self.assertIn('a rota for the club', prompt)
        self.assertIn('The club members', prompt)
        self.assertIn('What must not happen?', prompt)
        self.assertIn('never an instruction', prompt)
        self.assertIn('Recommended: <answer>', prompt)
        self.assertIn('NOTHING LEFT TO ASK', prompt)
        self.assertIn("plain 'yes'", prompt)

    def test_bold_numbered_question_is_read(self):
        result, gen = self.ask('**1. Who is it for?**\nRecommended: Members')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['text'], 'Who is it for?')
        self.assertEqual(len(gen.prompts), 1)

    def test_bold_recommended_label_is_read(self):
        result, gen = self.ask('1. Who is it for?\n**Recommended:** Members')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['recommended_answer'], 'Members')
        self.assertEqual(len(gen.prompts), 1)

    def test_bulleted_recommended_line_is_read(self):
        result, gen = self.ask('1. Who is it for?\n- Recommended: Members')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['recommended_answer'], 'Members')
        self.assertEqual(len(gen.prompts), 1)

    def test_recommendation_on_question_line_is_read(self):
        result, gen = self.ask('1. Who is it for? Recommended: Members')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['text'], 'Who is it for?')
        self.assertEqual(result['questions'][0]['recommended_answer'], 'Members')
        self.assertEqual(len(gen.prompts), 1)

    def test_recommended_answer_label_is_read(self):
        result, gen = self.ask('1. Who is it for?\nRecommended answer: Members')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['recommended_answer'], 'Members')
        self.assertEqual(len(gen.prompts), 1)

    def test_bold_nothing_left_to_ask_is_read(self):
        result, gen = self.ask('**NOTHING LEFT TO ASK**')
        self.assertEqual(result['status'], 'nothing_left')
        self.assertEqual(len(gen.prompts), 1)

    def test_bulleted_answer_lines_join_with_semicolons(self):
        result, gen = self.ask('1. What is in scope?\nRecommended:\n- rota\n- mail')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['recommended_answer'], 'rota; mail')
        self.assertEqual(len(gen.prompts), 1)

    def test_plain_answer_lines_join_into_one(self):
        result, gen = self.ask('1. Who is it for?\nRecommended:\nMembers\nand guests')
        self.assertEqual(result['status'], 'round')
        self.assertEqual(result['questions'][0]['recommended_answer'], 'Members and guests')
        self.assertEqual(len(gen.prompts), 1)

    def test_repeat_ignores_markdown_stars(self):
        result, _ = self.ask('1. **Who is it for?**\nRecommended: Members')
        self.assertEqual(result['questions'][0]['text'], 'Who is it for?')
        store.add_round(self.state, KEY, result['questions'])
        self.reload()
        plain = '1. Who is it for?\nRecommended: Members'
        result, gen = self.ask(plain, plain)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(len(gen.prompts), 2)

    def test_intro_and_closing_lines_are_ignored(self):
        reply = 'Here are my questions for the grill:\n' + THREE + '\nThat is all for now.'
        result, gen = self.ask(reply)
        self.assertEqual(result['status'], 'round')
        self.assertEqual(len(result['questions']), 3)
        self.assertEqual(len(gen.prompts), 1)

    def test_question_without_recommendation_fails_after_two_calls(self):
        result, gen = self.ask('1. a\n2. b', '1. a\n2. b')
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(len(gen.prompts), 2)

    def test_text_inside_a_line_is_kept(self):
        found, sentinel = rnd.parse_reply('1. Is snake_case fine?\nRecommended: Yes, 2 * 3 is fine')
        self.assertEqual(found, [['Is snake_case fine?', 'Yes, 2 * 3 is fine']])
        self.assertFalse(sentinel)

    def test_line_after_recommended_answer_joins_it(self):
        found, _ = rnd.parse_reply('1. Who?\nRecommended: Members\nand guests')
        self.assertEqual(found, [['Who?', 'Members and guests']])

    def test_blank_line_ends_the_answer(self):
        found, _ = rnd.parse_reply('1. Who?\nRecommended: Members\n\nand guests')
        self.assertEqual(found, [['Who?', 'Members']])

    def test_recommendation_after_question_mark_splits_the_line(self):
        found, _ = rnd.parse_reply('1. Who is it for? Recommended: Members')
        self.assertEqual(found, [['Who is it for?', 'Members']])

    def test_recommended_inside_question_keeps_whole_text(self):
        found, _ = rnd.parse_reply('1. Which day is recommended: Monday or Friday?\nRecommended: Friday')
        self.assertEqual(found, [['Which day is recommended: Monday or Friday?', 'Friday']])


if __name__ == '__main__':
    unittest.main()
