"""The shipped cletus-handler profile: loads, and a new chat that chooses it gets provider claude, model sonnet, fallback local.

Run: python3 -m unittest test_cletus_handler_profile -v
"""
import os
import unittest
from pathlib import Path

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_profiles as cp
import profession_select

PROFILES = Path(__file__).resolve().parent / 'profiles'


class HandlerProfileTest(unittest.TestCase):
    def test_the_shipped_profile_loads_with_no_refusal(self):
        profile, why = cp.load_profile(str(PROFILES / 'cletus-handler.json'))
        self.assertIsNone(why)
        self.assertEqual(profile['name'], 'cletus-handler')

    def test_choosing_it_for_a_new_chat_gives_claude_sonnet_with_local_fallback(self):
        got = profession_select.choose('cletus-handler', profiles_dir=PROFILES, skills=set())
        self.assertEqual(got['profession'], 'cletus-handler')
        self.assertEqual(got['provider'], 'claude')
        self.assertEqual(got['model'], 'sonnet')
        self.assertEqual(got['fallbackProvider'], 'local')
        self.assertIsNone(got['note'])

    def test_the_profile_says_owner_account_for_the_cloud(self):
        with open(PROFILES / 'cletus-handler.json', encoding='utf-8') as f:
            import json
            data = json.load(f)
        self.assertEqual(data['cloud'], 'owner-account')

    def test_choose_provider_model_and_fallback_match_the_profile_json(self):
        """Assert that choose() returns match the values in profiles/cletus-handler.json."""
        import json
        with open(PROFILES / 'cletus-handler.json', encoding='utf-8') as f:
            profile_data = json.load(f)
        
        got = profession_select.choose('cletus-handler', profiles_dir=PROFILES, skills=set())
        
        self.assertEqual(got['provider'], profile_data['provider'],
                        f"provider mismatch: choose() returned {got['provider']!r}, JSON has {profile_data['provider']!r}")
        self.assertEqual(got['model'], profile_data['model'],
                        f"model mismatch: choose() returned {got['model']!r}, JSON has {profile_data['model']!r}")
        self.assertEqual(got['fallbackProvider'], profile_data['fallbackProvider'],
                        f"fallbackProvider mismatch: choose() returned {got['fallbackProvider']!r}, JSON has {profile_data['fallbackProvider']!r}")


if __name__ == '__main__':
    unittest.main()
