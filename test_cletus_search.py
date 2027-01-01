'''Tests for Cletus's page search. Run with: python3 -m unittest test_cletus_search'''
import os
import tempfile
import unittest

import test_000_sandbox_home  # noqa: F401
import cletus_search as search

REGISTRY = '\n'.join([
    'S\tff/app\tpages/app.md',
    'S\tagent-manager/phone-app-ui\tpages/phone.md',
    'S\tff/unrelated\tpages/other.md',
    'S\tagent-manager-phone-app-ui-2-0\tpages/idea.md',
    'P\tff/app\tpages/not-a-slug-line.md',
    'S\tgarden\tpages/garden.md',
]) + '\n'


class Search(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.registry = os.path.join(folder.name, 'registry.txt')
        with open(self.registry, 'w', encoding='utf-8') as f:
            f.write(REGISTRY)

    def test_a_slug_with_more_query_words_ranks_above_one_with_only_app(self):
        result = search.find(self.registry, 'agent manager phone app UI 2.0')
        self.assertEqual(result[0], 'agent-manager-phone-app-ui-2-0')
        self.assertLess(result.index('agent-manager/phone-app-ui'), result.index('ff/app'))
        self.assertNotIn('garden', result)
        self.assertNotIn('ff/unrelated', result)

    def test_no_matching_word_gives_an_empty_list(self):
        self.assertEqual(search.find(self.registry, 'zebra quartz'), [])

    def test_limit_caps_the_result(self):
        self.assertEqual(len(search.find(self.registry, 'agent manager phone app UI 2.0', limit=2)), 2)
        self.assertEqual(search.find(self.registry, 'app', limit=0), [])

    def test_a_missing_registry_raises_value_error_naming_the_file(self):
        missing = os.path.join(os.path.dirname(self.registry), 'nope.txt')
        with self.assertRaises(ValueError) as caught:
            search.find(missing, 'app')
        self.assertIn(missing, str(caught.exception))


if __name__ == '__main__':
    unittest.main()
