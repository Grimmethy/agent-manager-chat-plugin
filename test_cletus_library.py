'''Tests for Cletus's library. Run with: python -m unittest test_cletus_library'''
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import cletus_library as lib

# A stand-in for wikilink: two packages, one page each the other does not have.
FAKE = '''#!/usr/bin/env python3
import json, sys
a = sys.argv[1:]
package = a[a.index('--profession') + 1]
pages = {'cletus': ['ff/plan', 'ff/private'], 'cletus-open': ['ff/plan']}[package]
if 'package-load' in a:
    print(json.dumps({'ok': True, 'pages': [{'slug': s, 'title': 'T ' + s, 'readable': True} for s in pages] + [{'slug': 'ff/gone', 'readable': False}]}))
else:
    slug = a[a.index('package-open') + 1]
    print(json.dumps({'ok': True, 'text': 'TEXT OF ' + slug + ' ' + 'x' * 50}))
'''


class Status(unittest.TestCase):
    def test_the_status_of_a_request_page_is_counted_from_its_checklist(self):
        with tempfile.TemporaryDirectory() as folder:
            page = os.path.join(folder, 'request.md')
            self.assertIn('unknown', lib._status(page))
            for ticks, said in (('- [ ] a\n- [ ] b\n', '0 of 2 build items done. Nothing'), ('- [x] a\n- [ ] b\n  - [x] sub\n', '1 of 2 build')):
                with open(os.path.join(folder, 'checklist.md'), 'w') as f:
                    f.write(ticks)
                self.assertIn(said, lib._status(page))
            self.assertEqual(lib._status(os.path.join(folder, 'notes.md')), '')

    def test_an_opened_page_carries_its_status(self):
        with tempfile.TemporaryDirectory() as folder:
            answer = {'ok': True, 'text': 'WANTED', 'path': os.path.join(folder, 'request.md')}
            with mock.patch.object(lib, '_run', lambda *a: answer):
                text = lib._open({}, 'cletus', 'ff/x')
        self.assertTrue(text.startswith('BUILD STATUS') and text.endswith('WANTED'))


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

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as f:
            f.write(text)
        return path

    def ask(self, replies, member=False, room=1000, config=None):
        answers = iter(replies)

        def generate(prompt, num_predict=0):
            self.prompts.append(prompt)
            return {'response': next(answers)}
        return lib.wrap(generate, member, room, config or self.config)('Q\n\nCletus:', num_predict=5)['response']

    def test_the_list_is_in_the_prompt_and_an_answer_without_a_read_is_one_call(self):
        self.assertEqual(self.ask(['Baa.']), 'Baa.')
        self.assertIn('ff/private : T ff/private', self.prompts[0])
        self.assertIn('it is not the page', self.prompts[0])
        self.assertNotIn('ff/gone', self.prompts[0])
        self.assertTrue(self.prompts[0].endswith('\n\nCletus:'))
        self.assertEqual(len(self.prompts), 1)

    def test_an_asked_page_is_opened_and_given_to_a_second_call(self):
        self.assertEqual(self.ask(['READ: ff/plan', 'Planned.\nREAD: ff/private']), 'Planned.')
        self.assertIn('TEXT OF ff/plan', self.prompts[1])
        self.assertNotIn('TEXT OF ff/private', self.prompts[1])

    def test_a_member_sees_and_opens_only_the_approved_list(self):
        self.ask(['READ: ff/private', 'No.'], member=True)
        self.assertNotIn('ff/private : ', self.prompts[0])
        self.assertNotIn('TEXT OF', self.prompts[1])
        self.assertIn('[ff/private] is not on your list.', self.prompts[1])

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


if __name__ == '__main__':
    unittest.main()
