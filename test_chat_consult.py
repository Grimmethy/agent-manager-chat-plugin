"""Tests for chat_consult.py: when a Conversational chat would edit, file, hand off or post, it consults a fitting profession instead.

Pure data in, pure data out: nothing here reaches a live service or writes a file.

Run: .venv/bin/python -m unittest test_chat_consult -v
"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import chat_consult as cc  # noqa: E402

HERE = Path(__file__).parent
IDS = cc.palette_ids()
ALL_OPEN = set(IDS)


class ClassifyTests(unittest.TestCase):
    def test_the_palette_ids_come_from_the_profession_file_and_include_conversational(self):
        with open(HERE / 'static' / 'professions.json', encoding='utf-8') as f:
            expected = [p['id'] for p in json.load(f)['professions']]
        self.assertTrue(IDS, 'palette ids are empty')
        self.assertEqual(len(IDS), len(set(IDS)), 'palette repeats a profession id')
        self.assertEqual(IDS, expected)
        self.assertIn('conversational', IDS)

    def test_each_kind_of_action_is_recognised(self):
        cases = {'edit': 'Please fix the login page', 'file': 'Can you file a task for this', 'hand-off': 'hand this over to someone',
                 'post': 'post this to the channel'}
        for kind, text in cases.items():
            with self.subTest(kind=kind):
                self.assertEqual(cc.action_kind(text), kind)

    def test_every_phrase_in_the_action_table_is_recognised_on_its_own(self):
        for kind, phrases in cc.ACTION_PHRASES.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(cc.action_kind('please ' + phrase + ' now'), kind)

    def test_hand_off_is_recognised_in_its_plain_spelling(self):
        self.assertEqual(cc.action_kind('Please hand off the job'), 'hand-off')

    def test_a_request_that_only_talks_has_no_action(self):
        for text in ('What do you think about trees?', 'Explain how the dial works', 'postcard ideas for a story', ''):
            with self.subTest(text=text):
                self.assertIsNone(cc.action_kind(text))

    def test_a_phrase_is_matched_as_a_whole_word_with_its_usual_endings_and_not_inside_a_word(self):
        self.assertIsNone(cc.action_kind('the suffix is long'))
        self.assertIsNone(cc.action_kind('the postage and postcards'))
        for text in ('fixing it', 'he fixed it', 'she posts daily', 'we published it', 'it was deleted', 'announced today'):
            self.assertIsNotNone(cc.action_kind(text), text)
        self.assertEqual(cc.action_kind('Edit it'), 'edit')

    def test_the_fitting_profession_is_the_one_with_most_phrases_and_a_tie_fits_none(self):
        self.assertEqual(cc.fitting_profession('there is a bug in the code', IDS), 'developer')
        self.assertEqual(cc.fitting_profession('a password leak', IDS), 'security')
        self.assertIsNone(cc.fitting_profession('nothing matches here', IDS))
        self.assertIsNone(cc.fitting_profession('the bug in the shop', IDS))

    def test_only_professions_in_the_given_ids_can_fit(self):
        self.assertIsNone(cc.fitting_profession('a bug in the code', [i for i in IDS if i != 'developer']))
        self.assertIsNone(cc.fitting_profession('a bug in the code', ['security']))
        self.assertIsNone(cc.fitting_profession('nothing matches here', ['developer']))
        self.assertEqual(cc.fitting_profession('a bug in the code', ['developer']), 'developer')


class ConsultTests(unittest.TestCase):
    def consult(self, text, **kv):
        args = dict(ids=IDS, open_chats=ALL_OPEN, profiles=ALL_OPEN, wiki_titles=(), context=())
        args.update(kv)
        return cc.build_consult(text, **args)

    def test_a_request_that_only_talks_sends_nothing(self):
        self.assertEqual(self.consult('what is a lane?'), {'route': 'none', 'consult': None, 'note': None})

    def test_an_action_with_a_fitting_open_profession_becomes_one_tagged_question_to_its_chat(self):
        got = self.consult('Please fix the bug in the code', wiki_titles=['Standing rules', 'Hard rules'], context=['we saw it today'])
        self.assertEqual((got['route'], got['to'], got['action'], got['note']), ('chat', 'developer', 'edit', None))
        c = got['consult']
        self.assertEqual((c['tag'], c['sender'], c['to'], c['action']), ('[consult from conversational]', 'conversational', 'developer', 'edit'))
        self.assertEqual(c['question'], 'Please fix the bug in the code')
        self.assertEqual(c['wiki_titles'], ['Standing rules', 'Hard rules'])
        self.assertEqual(c['package'], {'request': 'Please fix the bug in the code', 'context': ['we saw it today']})

    def test_the_package_drops_empty_and_repeated_lines_keeps_order_and_has_no_limit(self):
        many = ['line %d' % i for i in range(500)]
        got = self.consult('fix the code bug', context=['a', '', '  ', 'b', 'a'] + many, wiki_titles=['t', 't', ' ', 'u'])
        self.assertEqual(got['consult']['package']['context'][:2], ['a', 'b'])
        self.assertEqual(len(got['consult']['package']['context']), 502)
        self.assertEqual(got['consult']['wiki_titles'], ['t', 'u'])

    def test_no_fitting_profession_queues_a_concern_for_the_owner_list(self):
        got = self.consult('please edit the thing')
        self.assertEqual((got['route'], got['to'], got['consult']), ('concern', None, None))
        self.assertIn("owner's list", got['note'])
        self.assertIn('No profession fits', got['note'])

    def test_a_profession_whose_chat_is_not_open_waits_as_a_queued_concern_and_says_so(self):
        got = self.consult('fix the code bug', open_chats=['security'])
        self.assertEqual((got['route'], got['to']), ('concern', 'developer'))
        self.assertIsNotNone(got['consult'])
        self.assertIn('is not open', got['note'])
        self.assertIn('developer', got['note'])

    def test_a_profession_with_no_profile_waits_with_a_note_even_when_a_chat_is_open(self):
        got = self.consult('fix the code bug', profiles=['security'])
        self.assertEqual((got['route'], got['to']), ('concern', 'developer'))
        self.assertIn('no profile', got['note'])

    def test_an_explicit_target_is_used_and_an_unknown_or_outside_target_is_refused(self):
        got = self.consult('post this to the channel', target='marketing')
        self.assertEqual((got['route'], got['to']), ('chat', 'marketing'))
        for bad in ('wizard', 'conversational', 'discord', 'owner@example.com', ''):
            with self.subTest(target=bad):
                refused = self.consult('post this to the channel', target=bad)
                self.assertEqual((refused['route'], refused['consult']), ('refused', None))
                self.assertIn('nothing was sent', refused['note'])

    def test_conversational_never_consults_itself_when_it_is_the_only_phrase_match(self):
        got = cc.build_consult('fix the code bug', ids=['conversational'], open_chats=['conversational'], profiles=['conversational'])
        self.assertEqual((got['route'], got['to']), ('concern', None))

    def test_the_answer_comes_back_to_conversational_tagged_with_who_answered(self):
        got = self.consult('fix the code bug')
        back = cc.answer_envelope(got['consult'], '  Done in a branch.  ')
        self.assertEqual(back, {'tag': '[consult answer from developer]', 'sender': 'developer', 'to': 'conversational',
                                'question': 'fix the code bug', 'text': 'Done in a branch.'})

    def test_the_module_acts_on_nothing_and_is_not_wired_into_chats_or_discord(self):
        text = (HERE / 'chat_consult.py').read_text(encoding='utf-8')
        for word in ('subprocess', 'socket', 'requests', 'os.system', 'setInterval', 'time.sleep'):
            self.assertNotIn(word, text)
        for fn in ('chat_sessions.py', 'claude_client.py', 'local_tool_client.py', 'cletus_community_profile.py', 'discord_gateway.py', 'app.py'):
            self.assertNotIn('chat_consult', (HERE / fn).read_text(encoding='utf-8'), fn)


if __name__ == '__main__':
    unittest.main()
