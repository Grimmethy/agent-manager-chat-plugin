'''Tests for Cletus's library. Run with: python -m unittest test_cletus_library'''
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_library as lib

# A stand-in for wikilink: two packages, one page each the other does not have.
FAKE = '''#!/usr/bin/env python3
import json, sys
a = sys.argv[1:]
package = a[a.index('--profession') + 1]
pages = {'cletus': ['ff/plan', 'ff/private', 'ff/wf-bravo-longname', 'ff/worldforge-tower-plan', 'ff/wf-alpha-one', 'ff/wf-alpha-two'], 'cletus-open': ['ff/plan']}[package]
if 'package-load' in a:
    print(json.dumps({'ok': True, 'pages': [{'slug': s, 'title': 'T ' + s, 'readable': True} for s in pages] + [{'slug': 'ff/gone', 'readable': False}]}))
else:
    slug = a[a.index('package-open' if 'package-open' in a else 'resolve') + 1]
    print(json.dumps({'ok': True, 'text': 'TEXT OF ' + slug + ' ' + 'x' * 50}))
'''


class Library(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = folder.name
        self.fake = self.write('wikilink', FAKE)
        os.chmod(self.fake, 0o700)
        for name in ('cletus', 'cletus-open'):
            self.write(name + '.package', '')
        self.config = self.write('library.toml', f'command="{self.fake}"\nregistry="r"\npackages="{self.tmp}"\nroots=["ff=x"]\n')
        self.prompts = []
        self.num_predicts = []

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as f:
            f.write(text)
        return path

    def ask(self, replies, member=False, room=1000, config=None):
        answers = iter(replies)

        def generate(prompt, num_predict=0):
            self.prompts.append(prompt)
            self.num_predicts.append(num_predict)
            return {'response': next(answers)}
        return lib.wrap(generate, member, room, config or self.config)('Q\n\nCletus:', num_predict=5)['response']

    def test_a_cut_short_slug_opens_its_page(self):
        self.assertEqual(self.ask(['READ: ff/wf-bravo', 'Opened.']), 'Opened.')
        self.assertIn('TEXT OF ff/wf-bravo-longname', self.prompts[1])

    def test_a_slug_with_one_wrong_word_opens_its_page(self):
        self.assertEqual(self.ask(['READ: ff/worldforge-tower-plon', 'Opened.']), 'Opened.')
        self.assertIn('TEXT OF ff/worldforge-tower-plan', self.prompts[1])

    def test_a_prefix_that_fits_two_slugs_opens_neither(self):
        self.assertEqual(self.ask(['READ: ff/wf-alpha', 'Neither is clear.']), 'Neither is clear.')
        self.assertEqual(len(self.prompts), 2)
        self.assertNotIn('TEXT OF ff/wf-alpha-', ''.join(self.prompts))

    def test_a_members_near_match_to_an_owner_only_slug_opens_nothing(self):
        self.assertEqual(self.ask(['READ: ff/privat', 'Nothing.'], member=True), 'Nothing.')
        self.assertNotIn('TEXT OF ff/private', ''.join(self.prompts))

    def test_a_members_exact_owner_only_slug_opens_nothing(self):
        self.assertEqual(self.ask(['READ: ff/private', 'Nothing.'], member=True), 'Nothing.')
        self.assertNotIn('TEXT OF ff/private', ''.join(self.prompts))

    def test_an_owners_exact_owner_only_slug_opens_its_page(self):
        self.assertEqual(self.ask(['READ: ff/private', 'Done.']), 'Done.')
        self.assertIn('TEXT OF ff/private', self.prompts[1])

    def test_a_page_marked_unreadable_is_not_opened(self):
        self.assertEqual(self.ask(['READ: ff/gone', 'x']), 'x')
        self.assertNotIn('TEXT OF ff/gone', ''.join(self.prompts))

    def test_the_token_budget_reaches_the_model(self):
        self.ask(['Hi.'])
        self.assertEqual(self.num_predicts[0], 5)

    def test_a_miss_is_logged_with_the_name_written(self):
        with self.assertLogs('cletus_library', level='INFO') as logs:
            self.ask(['READ: ff/privat', 'Nothing.'], member=True)
        self.assertTrue(any('ff/privat' in line for line in logs.output))

    def test_all_names_missed_twice_still_ends_in_an_answer(self):
        self.assertEqual(self.ask(['READ: ff/nope', 'READ: ff/nada', 'No page for that.']), 'No page for that.')
        self.assertEqual(len(self.prompts), 3)
        self.assertIn('as you wrote it: ff/nope', self.prompts[1])
        self.assertIn('[ff/nada] is not on your list.', self.prompts[2])

    def test_a_page_whose_first_open_timed_out_is_given_from_the_second_open(self):
        calls = []

        def flaky(config, package, slug):
            calls.append(slug)
            if len(calls) == 1:
                raise subprocess.TimeoutExpired('wikilink', 30)
            return 'TEXT OF ff/plan after a retry'

        with mock.patch.object(lib, '_open', side_effect=flaky):
            self.assertEqual(self.ask(['READ: ff/plan', 'Opened.']), 'Opened.')
        self.assertEqual(calls, ['ff/plan', 'ff/plan'])
        self.assertIn('TEXT OF ff/plan after a retry', self.prompts[1])

    def test_a_page_that_times_out_twice_is_named_as_not_opened_and_the_other_pages_stay(self):
        def slow(config, package, slug):
            if slug == 'ff/plan':
                raise subprocess.TimeoutExpired('wikilink', 30)
            return 'TEXT OF ' + slug

        with mock.patch.object(lib, '_open', side_effect=slow):
            self.assertEqual(self.ask(['READ: ff/plan\nREAD: ff/wf-alpha-one', 'Done.']), 'Done.')
        self.assertIn('[T ff/plan] could not be opened just now.', self.prompts[1])
        self.assertIn('TEXT OF ff/wf-alpha-one', self.prompts[1])

    def test_short_pages_asked_after_a_long_one_are_given_whole(self):
        texts = {'ff/wf-bravo-longname': 'L' * 1000, 'ff/plan': 'P' * 20, 'ff/wf-alpha-one': 'A' * 30}

        with mock.patch.object(lib, '_open', side_effect=lambda config, package, slug: texts[slug]):
            self.ask(['READ: ff/wf-bravo-longname\nREAD: ff/plan\nREAD: ff/wf-alpha-one', 'Done.'], room=200)
        self.assertIn('P' * 20, self.prompts[1])
        self.assertIn('A' * 30, self.prompts[1])
        self.assertIn('L' * 150, self.prompts[1])
        self.assertNotIn('L' * 151, self.prompts[1])

    def test_the_list_is_in_the_prompt_and_an_answer_without_a_read_is_one_call(self):
        self.assertEqual(self.ask(['Baa.']), 'Baa.')
        self.assertIn('ff/private : T ff/private', self.prompts[0])
        self.assertIn('it is not the page', self.prompts[0])
        self.assertIn('feature status pages', self.prompts[0])
        self.assertNotIn('ff/gone', self.prompts[0])
        self.assertTrue(self.prompts[0].endswith('\n\nCletus:'))
        self.assertEqual(len(self.prompts), 1)

    def test_an_asked_page_is_opened_and_given_to_a_second_call(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'Planned.\nREAD: ff/plan']), 'Planned.')
        self.assertIn('TEXT OF ff/plan', self.prompts[1])
        self.assertNotIn('TEXT OF ff/private', self.prompts[1])

    def test_a_member_sees_and_opens_only_the_approved_list(self):
        self.ask(['READ: ff/private', 'No.'], member=True)
        self.assertNotIn('ff/private : ', self.prompts[0])
        self.assertNotIn('TEXT OF', self.prompts[1])
        self.assertEqual(len(self.prompts), 2)
        self.assertIn('ff/plan : T ff/plan', self.prompts[1])
        self.assertNotIn('TEXT OF ff/private', self.prompts[1])

    def test_page_text_stops_at_the_room_there_is(self):
        self.ask(['READ: ff/plan\nREAD: ff/private', 'ok'], room=10)
        self.assertNotIn('xxxx', self.prompts[1])
        self.assertIn('cut short', self.prompts[1])

    def test_no_settings_file_means_no_library(self):
        self.ask(['Baa.'], config=os.path.join(self.tmp, 'none.toml'))
        self.assertEqual(self.prompts[0], 'Q\n\nCletus:')

    def test_a_broken_list_is_said_and_the_question_still_answered(self):
        os.remove(self.fake)
        self.assertEqual(self.ask(['Baa.']), 'Baa.')
        self.assertIn(lib.BROKEN, self.prompts[0])

    def test_a_member_has_no_list_until_one_is_approved(self):
        os.remove(os.path.join(self.tmp, 'cletus-open.package'))
        self.ask(['Baa.'], member=True)
        self.assertEqual(self.prompts[0], 'Q\n\nCletus:')


    def test_a_page_that_times_out_on_every_open_gives_an_answer_without_its_text(self):
        def always_slow(config, package, slug):
            raise subprocess.TimeoutExpired('wikilink', 30)

        with mock.patch.object(lib, '_open', side_effect=always_slow) as opened:
            reply = self.ask(['READ: ff/plan', 'No page to show.'])
        self.assertEqual(reply, 'No page to show.')
        self.assertEqual(opened.call_count, 2)
        self.assertEqual(len(self.prompts), 2)
        self.assertIn('[T ff/plan] could not be opened just now.', self.prompts[1])
        self.assertNotIn('TEXT OF ff/plan', ''.join(self.prompts))

    def test_a_long_page_is_cut_to_the_room_and_marked(self):
        reply = self.ask(['READ: ff/plan', 'Got it.'], room=40)
        self.assertEqual(reply, 'Got it.')
        self.assertIn('x' * 24, self.prompts[1])
        self.assertNotIn('x' * 25, self.prompts[1])
        self.assertIn('(cut short: no more room)', self.prompts[1])

    def search_config(self, registry_text):
        registry = self.write('registry.tsv', registry_text)
        return self.write('search.toml', f'command="{self.fake}"\nregistry="{registry}"\npackages="{self.tmp}"\nroots=["ff=x"]\n')

    def test_search_then_read_then_answer_makes_three_calls(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        self.assertEqual(self.ask(['SEARCH: hit', 'READ: ff/search-hit', 'Found it.'], config=config), 'Found it.')
        self.assertEqual(len(self.prompts), 3)
        self.assertIn('TEXT OF ff/search-hit', self.prompts[2])

    def test_a_slug_neither_listed_nor_found_is_not_opened(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        self.ask(['SEARCH: hit', 'READ: ff/gone', 'Neither.'], config=config)
        self.assertEqual(len(self.prompts), 3)
        self.assertNotIn('TEXT OF ff/gone', ''.join(self.prompts))
        self.assertIn('[ff/gone] is not on your list.', self.prompts[2])

    def test_a_members_search_line_runs_no_search_and_is_not_posted(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        self.assertEqual(self.ask(['SEARCH: hit\nBaa.'], member=True, config=config), 'Baa.')
        self.assertEqual(len(self.prompts), 1)

    def test_a_second_search_in_one_turn_is_not_run_or_posted(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        self.assertEqual(self.ask(['SEARCH: hit', 'SEARCH: other\nFine.'], config=config), 'Fine.')
        self.assertEqual(len(self.prompts), 2)

    def test_a_reply_of_only_search_lines_gets_one_more_try_never_an_empty_reply(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        self.assertEqual(self.ask(['SEARCH: hit', 'SEARCH: other', 'Fine.'], config=config), 'Fine.')
        self.assertEqual(len(self.prompts), 3)
        self.assertIn(lib.NO_SEARCH, self.prompts[2])
        self.assertEqual(self.ask(['SEARCH: hit', 'Baa.'], member=True, config=config), 'Baa.')

    def test_a_search_that_finds_nothing_is_said_with_its_words(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        reply = self.ask(['SEARCH: zebra', 'No page for zebra. Shall I pass it to the handler?'], config=config)
        self.assertEqual(reply, 'No page for zebra. Shall I pass it to the handler?')
        self.assertIn('zebra', self.prompts[1])
        self.assertIn('found no page', self.prompts[1])

    def test_a_search_that_cannot_be_read_is_said(self):
        config = self.write('broken-search.toml', f'command="{self.fake}"\nregistry="{self.tmp}/no-such-registry"\npackages="{self.tmp}"\nroots=["ff=x"]\n')
        with self.assertLogs('cletus_library', level='ERROR'):
            self.ask(['SEARCH: hit', 'Answering from what I have.'], config=config)
        self.assertEqual(len(self.prompts), 2)
        self.assertIn('could not be run', self.prompts[1])


    def test_index_then_a_named_page_then_an_answer_makes_three_calls(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'READ: ff/worldforge-tower-plan', 'Built: nothing.']), 'Built: nothing.')
        self.assertEqual(len(self.prompts), 3)
        self.assertIn('TEXT OF ff/plan', self.prompts[2])
        self.assertIn('TEXT OF ff/worldforge-tower-plan', self.prompts[2])

    def test_words_beside_a_second_read_line_are_not_posted_as_the_answer(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'Let me look.\nREAD: ff/worldforge-tower-plan', 'Built: nothing.']), 'Built: nothing.')
        self.assertEqual(len(self.prompts), 3)

    def test_words_beside_a_page_already_given_are_the_answer(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'Planned.\nREAD: ff/plan']), 'Planned.')
        self.assertEqual(len(self.prompts), 2)

    def test_an_answer_after_the_first_round_makes_two_calls(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'Planned.']), 'Planned.')
        self.assertEqual(len(self.prompts), 2)

    def test_read_lines_after_the_second_round_are_not_run_or_posted(self):
        reply = self.ask(['READ: ff/plan', 'READ: ff/worldforge-tower-plan', 'Done.\nREAD: ff/private'])
        self.assertEqual(reply, 'Done.')
        self.assertEqual(len(self.prompts), 3)
        self.assertNotIn('TEXT OF ff/private', ''.join(self.prompts))

    def test_a_last_reply_of_only_read_lines_gets_one_try_in_words(self):
        reply = self.ask(['READ: ff/plan', 'READ: ff/worldforge-tower-plan', 'READ: ff/private', 'Words at last.'])
        self.assertEqual(reply, 'Words at last.')
        self.assertEqual(len(self.prompts), 4)
        self.assertIn(lib.NO_READ, self.prompts[3])

    def test_a_reply_that_stays_read_only_is_never_empty(self):
        reply = self.ask(['READ: ff/plan', 'READ: ff/worldforge-tower-plan', 'READ: ff/private', 'READ: ff/private'])
        self.assertEqual(reply, lib.NO_ANSWER)
        self.assertEqual(len(self.prompts), 4)

    def test_a_members_second_round_cannot_open_an_owner_only_page(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'READ: ff/private', 'Done.'], member=True), 'Done.')
        self.assertEqual(len(self.prompts), 3)
        self.assertNotIn('TEXT OF ff/private', ''.join(self.prompts))

    def test_both_rounds_share_one_room(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'READ: ff/worldforge-tower-plan', 'Done.'], room=10), 'Done.')
        self.assertEqual(len(self.prompts), 3)
        self.assertIn('cut short', self.prompts[1])
        self.assertNotIn('TEXT OF ff/worldforge-tower-plan', self.prompts[2])
        self.assertIn('no more room', self.prompts[2])

    def test_an_owner_page_that_does_not_answer_then_a_search_reads_the_found_page(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        reply = self.ask(['READ: ff/plan', 'SEARCH: hit', 'READ: ff/search-hit', 'Found it.'], config=config)
        self.assertEqual(reply, 'Found it.')
        self.assertEqual(len(self.prompts), 4)
        self.assertIn(lib.SEARCH_AFTER, self.prompts[1])
        self.assertIn('TEXT OF ff/search-hit', self.prompts[3])

    def test_a_member_search_line_after_a_page_runs_no_search_and_no_search_sentence_is_sent(self):
        config = self.search_config('S\tff/search-hit\tpage\n')
        with mock.patch.object(lib.cletus_search, 'find') as find:
            reply = self.ask(['READ: ff/plan', 'SEARCH: hit\nBaa.'], member=True, config=config)
        self.assertEqual(reply, 'Baa.')
        find.assert_not_called()
        self.assertEqual(len(self.prompts), 2)
        self.assertFalse(any(lib.SEARCH_AFTER in p for p in self.prompts))

    def test_a_second_search_line_after_the_found_pages_is_not_run(self):
        with mock.patch.object(lib.cletus_search, 'find', return_value=['ff/search-hit']) as find:
            reply = self.ask(['READ: ff/plan', 'SEARCH: hit', 'SEARCH: other\nREAD: ff/search-hit', 'Found it.'])
        self.assertEqual(reply, 'Found it.')
        self.assertEqual(find.call_count, 1)

    def test_an_owner_search_after_a_page_that_finds_nothing_says_it_did_not_find_a_page(self):
        with mock.patch.object(lib.cletus_search, 'find', return_value=[]):
            reply = self.ask(['READ: ff/plan', 'SEARCH: zebra'])
        self.assertEqual(reply, lib.NOT_FOUND)
        self.assertEqual(len(self.prompts), 2)

    def test_an_owner_search_after_a_page_that_cannot_run_says_it_did_not_find_a_page(self):
        with self.assertLogs('cletus_library', level='ERROR'), mock.patch.object(lib.cletus_search, 'find', side_effect=OSError('no registry')):
            reply = self.ask(['READ: ff/plan', 'SEARCH: zebra'])
        self.assertEqual(reply, lib.NOT_FOUND)


if __name__ == '__main__':
    unittest.main()
