'''Checks the cletus-handler profile and its persona text. Local files only: no network, no model call, no chat wiring.'''
import os
import re
import shutil
import sys
import tempfile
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


class CletusHandlerSkillPageTest(unittest.TestCase):
    '''The handler's context loads skills/chat-handler; a missing page leaves the base page and names the reason on every load.'''

    def setUp(self):
        import profession_context  # noqa: E402  (imported after the sandbox home is set)
        self.pc = profession_context
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profiles = os.path.join(tmp.name, 'profiles')
        self.skills = os.path.join(tmp.name, 'skills')
        os.makedirs(self.profiles)
        os.makedirs(self.skills)
        shutil.copy(PROFILE_PATH, self.profiles)
        shutil.copy(PERSONA_PATH, self.profiles)
        with open(PERSONA_PATH, encoding='utf-8') as f:
            self.session = {'profession': 'cletus-handler', 'persona': f.read()}

    def load(self):
        return self.pc.load(self.session, profiles_dir=self.profiles, skills_dir=self.skills)

    def test_the_profile_names_the_chat_handler_skill_page_and_it_exists(self):
        profile, why = cletus_profiles.load_profile(PROFILE_PATH)
        self.assertIsNone(why)
        self.assertEqual(profile['startingPages'], ['skills/chat-handler'])
        self.assertTrue(os.path.isfile(os.path.join(ROOT, 'skills', 'chat-handler.md')))
        with open(os.path.join(ROOT, 'skills', 'chat-handler.md'), encoding='utf-8') as f:
            self.assertTrue(f.read().strip(), 'skills/chat-handler.md is blank')

    def test_the_page_present_is_in_the_loaded_context(self):
        with open(os.path.join(self.skills, 'chat-handler.md'), 'w', encoding='utf-8') as f:
            f.write('HANDLER-SKILL-BODY')
        text, note = self.load()
        self.assertIsNone(note)
        self.assertIn('HANDLER-SKILL-BODY', text)
        self.assertIn('[skills/chat-handler]', text)

    def test_the_page_body_follows_its_label_in_the_loaded_text(self):
        with open(os.path.join(self.skills, 'chat-handler.md'), 'w', encoding='utf-8') as f:
            f.write('HANDLER-SKILL-BODY')
        text, note = self.load()
        self.assertIsNone(note)
        self.assertEqual(text, self.pc.HEADER + '\n\n### chat-handler [skills/chat-handler]\n\nHANDLER-SKILL-BODY')

    def test_another_profession_does_not_get_the_handler_page(self):
        with open(os.path.join(self.skills, 'chat-handler.md'), 'w', encoding='utf-8') as f:
            f.write('HANDLER-SKILL-BODY')
        session = {'profession': 'developer', 'persona': self.session['persona']}
        text, note = self.pc.load(session, profiles_dir=self.profiles, skills_dir=self.skills)
        self.assertIsNone(note)
        self.assertEqual(text, '')
        self.assertNotIn('HANDLER-SKILL-BODY', text)

    def test_the_page_missing_gives_the_base_page_only_and_the_reason_on_every_load(self):
        for _ in range(2):
            text, note = self.load()
            self.assertEqual(note, 'Not loaded for the cletus-handler profession: skills/chat-handler (skill page missing).')
            self.assertEqual(text, note)
            self.assertNotIn(self.pc.HEADER, text)


if __name__ == '__main__':
    unittest.main()
