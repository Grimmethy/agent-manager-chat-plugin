import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import cletus_profiles
import profession_select
import profile_primary

ROOT = os.path.dirname(os.path.abspath(__file__))


def _profile_json(name, **extra):
    '''A minimal profile dict; validate_profile will reject the file if it is not a valid profile, so tests use the real builder profile as the template.'''
    with open(os.path.join(ROOT, 'profiles', 'builder.json'), encoding='utf-8') as f:
        data = json.load(f)
    data['name'] = name
    data.update(extra)
    return data


class PrimaryProfileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        shutil.copy(os.path.join(ROOT, 'profiles', 'builder.persona.txt'), self.dir)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name, data):
        with open(os.path.join(self.dir, name + '.json'), 'w', encoding='utf-8') as f:
            json.dump(data, f)

    def test_builder_profile_from_repo_is_primary_stable(self):
        profile, why = profile_primary.primary_profile('builder')
        self.assertIsNone(why)
        self.assertIsNotNone(profile)
        self.assertEqual(profile['name'], 'builder')

    def test_primary_stable_profile_returns_profile(self):
        self._write('alpha', _profile_json('alpha', primary=True, stability='stable'))
        profile, why = profile_primary.primary_profile('alpha', profiles_dir=self.dir)
        self.assertIsNone(why)
        self.assertEqual(profile['name'], 'alpha')

    def test_experimental_profile_is_refused_with_name(self):
        self._write('alpha', _profile_json('alpha', primary=False, stability='experimental'))
        profile, why = profile_primary.primary_profile('alpha', profiles_dir=self.dir)
        self.assertIsNone(profile)
        self.assertIn('alpha', why)

    def test_non_primary_profile_is_refused_with_name(self):
        self._write('alpha', _profile_json('alpha', primary=False, stability='stable'))
        profile, why = profile_primary.primary_profile('alpha', profiles_dir=self.dir)
        self.assertIsNone(profile)
        self.assertIn('alpha', why)

    def test_missing_file_is_refused_with_name(self):
        profile, why = profile_primary.primary_profile('nosuch', profiles_dir=self.dir)
        self.assertIsNone(profile)
        self.assertIn('nosuch', why)

    def test_invalid_json_is_refused_with_name(self):
        with open(os.path.join(self.dir, 'broken.json'), 'w', encoding='utf-8') as f:
            f.write('{not json')
        profile, why = profile_primary.primary_profile('broken', profiles_dir=self.dir)
        self.assertIsNone(profile)
        self.assertIn('broken', why)

    def test_none_dir_uses_profession_select_profiles_dir(self):
        seen = []
        real = cletus_profiles.load_profile

        def spy(path):
            seen.append(path)
            return real(path)

        with mock.patch.object(profession_select, 'PROFILES_DIR', self.dir), \
                mock.patch.object(cletus_profiles, 'load_profile', side_effect=spy):
            self._write('alpha', _profile_json('alpha'))
            profile, why = profile_primary.primary_profile('alpha')
        self.assertIsNone(why)
        self.assertEqual(seen, [os.path.join(self.dir, 'alpha.json')])

    def test_load_profile_called_exactly_once_per_call(self):
        self._write('alpha', _profile_json('alpha'))
        real = cletus_profiles.load_profile
        with mock.patch.object(cletus_profiles, 'load_profile', side_effect=real) as spy:
            profile_primary.primary_profile('alpha', profiles_dir=self.dir)
        self.assertEqual(spy.call_count, 1)


if __name__ == '__main__':
    unittest.main()
