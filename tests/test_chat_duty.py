"""The Dev Manager profession: listed in static/professions.json, its profile loads without a refusal, its persona text is non-empty,
and its colour is at least 30 CIE76 units from every other profession colour and from the reserved colours.

Reads files from the checkout only. No live service, no model.

Run: python3 -m unittest tests.test_chat_duty -v
"""
import json
import math
import tempfile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chat_sessions  # noqa: E402
import cletus_profiles  # noqa: E402

MIN_DISTANCE = 30  # CIE76 units


def _lab(hex_colour):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(hex_colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def _distance(a, b):
    return math.dist(_lab(a), _lab(b))


class DevManagerTest(unittest.TestCase):
    @classmethod
    def setUp(cls):
        with open(ROOT / 'static' / 'professions.json', encoding='utf-8') as f:
            cls.data = json.load(f)

    def test_dev_manager_is_listed_with_its_label(self):
        entry = next((p for p in self.data['professions'] if p['id'] == 'dev-manager'), None)
        self.assertIsNotNone(entry, 'dev-manager is not listed')
        self.assertEqual(entry['label'], 'Dev Manager')
        self.assertNotIn('marker', entry)

    def test_profile_loads_without_a_refusal_and_keeps_its_permissions_closed(self):
        profile, why = cletus_profiles.load_profile(str(ROOT / 'profiles' / 'dev-manager.json'))
        self.assertIsNone(why)
        self.assertIsNotNone(profile)
        self.assertEqual(profile['tools'], [])
        self.assertEqual(profile['sharing'], 'closed')
        self.assertEqual(profile['edits'], 'off')

    def test_persona_text_is_non_empty(self):
        profile, why = cletus_profiles.load_profile(str(ROOT / 'profiles' / 'dev-manager.json'))
        self.assertIsNone(why)
        text = cletus_profiles.resolve_persona(profile, str(ROOT / 'profiles'))
        self.assertTrue(text.strip())

    def test_colour_is_at_least_30_cie76_units_from_every_other_profession_and_reserved_colour(self):
        mine = next(p['colour'] for p in self.data['professions'] if p['id'] == 'dev-manager')
        others = [p['colour'] for p in self.data['professions'] if p['id'] != 'dev-manager']
        reserved = [r['colour'] for r in self.data['reserved']]
        for other in others + reserved:
            self.assertGreaterEqual(_distance(mine, other), MIN_DISTANCE, f'{mine} is too close to {other}')


class ChatDutyTest(unittest.TestCase):
    def _chat(self, storage, profession):
        s = chat_sessions._new_session([], storage, 'test', 'test-model', 'low')
        s['profession'] = profession
        s['transcript'] = [{'role': 'user', 'text': 'hello'}, {'role': 'assistant', 'text': 'hi'}]
        chat_sessions._write_session(storage, s)
        return s['id']

    def test_listed_duty_is_stored_and_unlisted_duty_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            storage = Path(d)
            sid = self._chat(storage, 'dev-manager')
            self.assertIn('session', chat_sessions.set_duty(storage, sid, 'Unblocker'))
            self.assertEqual(chat_sessions._read_session(storage, sid)['duty'], 'Unblocker')
            self.assertIn('refused', chat_sessions.set_duty(storage, sid, 'First Failure'))
            self.assertEqual(chat_sessions._read_session(storage, sid)['duty'], 'Unblocker')

    def test_setting_role_and_duty_keeps_message_count_and_text(self):
        with tempfile.TemporaryDirectory() as d:
            storage = Path(d)
            sid = self._chat(storage, 'developer')
            before = chat_sessions._read_session(storage, sid)['transcript']
            self.assertIn('session', chat_sessions.set_duty(storage, sid, 'First Failure'))
            after = chat_sessions._read_session(storage, sid)
            self.assertEqual(after['duty'], 'First Failure')
            self.assertEqual(len(after['transcript']), len(before))
            self.assertEqual(after['transcript'], before)


if __name__ == '__main__':
    unittest.main()
