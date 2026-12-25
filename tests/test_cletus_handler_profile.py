'''Checks the cletus-handler profile and its persona text. Local files only: no network, no model call, no chat wiring.'''
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402  (must run before any Cletus import)
import cletus_profiles  # noqa: E402

PROFILES_DIR = os.path.join(ROOT, 'profiles')
PROFILE_PATH = os.path.join(PROFILES_DIR, 'cletus-handler.json')
PERSONA_PATH = os.path.join(PROFILES_DIR, 'cletus-handler.persona.txt')
PERSONA_NAME = 'cletus-handler.persona.txt'

# Patterns for a literal path, host, address or URL. The profile's persona value is checked separately.
BAD_PATTERNS = [
    re.compile(r'https?://', re.IGNORECASE),
    re.compile(r'\b[\w-]+\.(com|org|net|io|dev|local|lan|internal)\b', re.IGNORECASE),
    re.compile(r'\b\d{1,3}(\.\d{1,3}){3}\b'),
    re.compile(r'[A-Za-z]:\\'),
    re.compile(r'(^|\s)/[\w.-]+'),
    re.compile(r'@'),
]


def _scan(text):
    found = []
    for pat in BAD_PATTERNS:
        m = pat.search(text)
        if m:
            found.append(m.group(0))
    return found


class CletusHandlerProfileTest(unittest.TestCase):
    def setUp(self):
        if not os.path.isfile(PROFILE_PATH):
            self.fail('profile missing: profiles/cletus-handler.json')
        self.profile, why = cletus_profiles.load_profile(PROFILE_PATH)
        self.assertIsNone(why, 'profile refused: ' + str(why))
        self.persona = cletus_profiles.resolve_persona(self.profile, PROFILES_DIR)

    def test_profile_loads_without_refusal(self):
        self.assertEqual(self.profile['name'], 'cletus-handler')
        self.assertEqual(self.profile['persona'], PERSONA_NAME)
        self.assertEqual(self.profile['sharing'], 'closed')
        self.assertEqual(self.profile['tools'], [])
        self.assertEqual(self.profile['sources'], [])

    def test_persona_has_marker(self):
        self.assertIn('Cletus-Handler-', self.persona)

    def test_persona_section_line_counts(self):
        sections = {}
        current = None
        for line in self.persona.splitlines():
            stripped = line.strip()
            if stripped.endswith(':') and not stripped.startswith('-'):
                current = stripped[:-1]
                sections[current] = 0
            elif stripped.startswith('- ') and current is not None:
                sections[current] += 1
        self.assertEqual(sections.get('Duties'), 4)
        self.assertEqual(sections.get('Decides alone'), 4)
        self.assertEqual(sections.get('Never'), 5)
        self.assertEqual(sections.get('Passes up to the CEO, never straight to the owner'), 7)

    def test_persona_has_never_list(self):
        self.assertIn('Never:', self.persona)

    def test_persona_passes_up_to_ceo_names_required_topics(self):
        self.assertIn('Passes up to the CEO', self.persona)
        section = self.persona.split('Passes up to the CEO', 1)[1].lower()
        for word in ('money', 'delete', 'public', 'permission'):
            self.assertIn(word, section, 'escalation list must name ' + word)

    def test_no_literal_path_host_or_address(self):
        with open(PROFILE_PATH, encoding='utf-8') as f:
            profile_text = f.read()
        self.assertEqual(_scan(self.persona), [])
        self.assertEqual(_scan(profile_text), [])


if __name__ == '__main__':
    unittest.main()
