import json
import os
import tempfile
import unittest

import cletus_profiles as cp

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES = os.path.join(HERE, 'profiles')
GITHUB = ['github_search_repos', 'github_repo_overview', 'github_list_contents',
          'github_read_file', 'github_search_code', 'github_recent_commits']


def good():
    '''A valid profile, the base for each refusal case.'''
    return {
        'name': 'tmp',
        'persona': {'ref': 'cletus_prompt'},
        'tools': ['github_search_repos'],
        'sources': ['open-source-repos'],
        'sharing': 'public-only',
        'allowedUrls': ['https://100xbuilder.io/my/pulse.html'],
        'approval': {'start': 'owner-starts', 'send': 'brief-approved-until-95'},
    }


def changed(**kv):
    d = good()
    d.update(kv)
    return d


def without(key):
    d = good()
    del d[key]
    return d


REFUSALS = {
    'missing key': without('sharing'),
    'unknown key': changed(extra=1),
    'name not a string': changed(name=3),
    'name not the file stem': changed(name='other'),
    'name with capitals': changed(name='Tmp'),
    'tools not a list': changed(tools='github_search_repos'),
    'unknown tool': changed(tools=['github_delete_repo']),
    'tool listed twice': changed(tools=['github_search_repos', 'github_search_repos']),
    'unknown source': changed(sources=['the-internet']),
    'unknown sharing': changed(sharing='anything-goes'),
    'sharing not a string': changed(sharing=['public-only']),
    'http url': changed(allowedUrls=['http://100xbuilder.io/my/pulse.html']),
    'bare https url': changed(allowedUrls=['https://']),
    'url with a space': changed(allowedUrls=['https://100xbuilder.io/my pulse.html']),
    'approval missing send': changed(approval={'start': 'owner-starts'}),
    'approval unknown start': changed(approval={'start': 'always', 'send': 'auto'}),
    'approval unknown send': changed(approval={'start': 'owner-starts', 'send': 'blast'}),
    'approval not an object': changed(approval='auto'),
    'approval start not a string': changed(approval={'start': ['x'], 'send': 'auto'}),
    'persona escapes profiles': changed(persona='../x.txt'),
    'persona absolute': changed(persona='/tmp/x.txt'),
    'persona file missing': changed(persona='missing.txt'),
    'persona not a txt file': changed(persona='builder.json'),
    'persona unknown reference': changed(persona={'ref': 'secrets'}),
}


class ProfileTests(unittest.TestCase):
    def write_and_load(self, data, raw=None):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'tmp.json')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(raw if raw is not None else json.dumps(data))
            return cp.load_profile(path)

    def assertRefused(self, data, raw=None):
        profile, why = self.write_and_load(data, raw)
        self.assertIsNone(profile)
        self.assertTrue(why)
        return why

    def test_base_fixture_is_valid(self):
        profile, why = self.write_and_load(good())
        self.assertIsNone(why)
        self.assertEqual(profile['name'], 'tmp')

    def test_refusals(self):
        for label, data in REFUSALS.items():
            with self.subTest(label):
                self.assertRefused(data)

    def test_invalid_json_refused(self):
        self.assertRefused(None, raw='{"name": ')

    def test_bad_file_is_refused_not_loaded(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'tmp.json'), 'w', encoding='utf-8') as f:
                json.dump(good(), f)
            with open(os.path.join(d, 'bad.json'), 'w', encoding='utf-8') as f:
                json.dump(changed(name='bad', sharing='anything-goes'), f)
            profiles, refused = cp.load_profiles(d)
        self.assertEqual(sorted(profiles), ['tmp'])
        self.assertEqual([fn for fn, _ in refused], ['bad.json'])

    def test_shipped_profiles_load(self):
        profiles, refused = cp.load_profiles(PROFILES)
        self.assertEqual(refused, [])
        self.assertEqual(sorted(profiles), ['builder', 'property-forager'])

    def test_builder_offered_github_tools(self):
        offer = cp.session_offer('builder', PROFILES)
        self.assertEqual(offer['tools'], GITHUB)
        self.assertEqual(offer['sources'], ['open-source-repos'])
        self.assertEqual(offer['sharing'], 'public-only')
        self.assertEqual(offer['allowedUrls'], ['https://100xbuilder.io/my/pulse.html'])
        self.assertEqual(offer['approval'], {'start': 'owner-starts', 'send': 'brief-approved-until-95'})

    def test_property_forager_not_offered_github(self):
        offer = cp.session_offer('property-forager', PROFILES)
        self.assertEqual(offer['tools'], [])
        self.assertEqual(offer['allowedUrls'], [])
        self.assertEqual(offer['sources'], ['real-estate'])
        for t in GITHUB:
            self.assertNotIn(t, offer['tools'])

    def test_property_forager_persona_is_cletus_prompt(self):
        import cletus_prompt
        profile, why = cp.load_profile(os.path.join(PROFILES, 'property-forager.json'))
        self.assertIsNone(why)
        self.assertEqual(cp.resolve_persona(profile, PROFILES), cletus_prompt.system_message()['content'])

    def test_builder_persona_is_its_own_text(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'builder.json'))
        self.assertIsNone(why)
        text = cp.resolve_persona(profile, PROFILES)
        self.assertIn('Builder', text)
        self.assertNotIn('Property Forager', text)

    def test_unknown_or_unsafe_profile_name_raises(self):
        for name in ('nope', '../builder', 'Builder'):
            with self.subTest(name), self.assertRaises(cp.ProfileError):
                cp.session_offer(name, PROFILES)


if __name__ == '__main__':
    unittest.main()
