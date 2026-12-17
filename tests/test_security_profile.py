'''Tests for profiles/security.toml: it parses, holds the nine contract keys with the agreed values, and contains no absolute paths or model names.'''
import os
import re
import tomllib
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE = os.path.join(ROOT, 'profiles', 'security.toml')

EXPECTED = {
    'skill': 'security-reviewer',
    'folders_read_only': [],
    'default_provider': 'local',
    'default_tier': 'local',
    'cloud_lane': False,
    'edits': False,
    'allow_without_asking': ['read', 'search', 'run_break_the_rules'],
    'signin_whitelist': [],
    'starting_pages': ['standing_rules', 'hard_rules', 'security_role_round'],
}

MODEL_NAME = re.compile(r'llama|qwen|gemma|mistral|phi-?\d|gpt|claude|deepseek', re.IGNORECASE)


def string_values(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from string_values(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from string_values(item)


class SecurityProfileTest(unittest.TestCase):
    def setUp(self):
        with open(PROFILE, 'rb') as f:
            self.profile = tomllib.load(f)

    def test_parses_as_toml(self):
        self.assertIsInstance(self.profile, dict)

    def test_has_exactly_the_contract_keys(self):
        self.assertEqual(set(self.profile), set(EXPECTED))

    def test_contract_values(self):
        for key, value in EXPECTED.items():
            with self.subTest(key=key):
                self.assertEqual(self.profile[key], value)

    def test_no_absolute_or_windows_paths(self):
        for value in string_values(self.profile):
            with self.subTest(value=value):
                self.assertFalse(value.startswith('/'))
                self.assertNotIn(':\\', value)

    def test_no_model_names(self):
        for value in string_values(self.profile):
            with self.subTest(value=value):
                self.assertIsNone(MODEL_NAME.search(value))


if __name__ == '__main__':
    unittest.main()
