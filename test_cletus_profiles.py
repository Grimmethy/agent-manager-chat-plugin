import json
import os
import tempfile
import unittest

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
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
        self.assertEqual(sorted(profiles), ['accountant', 'builder', 'ceo', 'cletus-handler', 'community-manager', 'conversational', 'creative', 'customer-service', 'dev-manager', 'developer', 'marketing', 'operator', 'property-forager', 'security', 'shopkeeper'])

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


PROPERTY_FORAGER = {'name': 'property-forager', 'persona': {'ref': 'cletus_prompt'}, 'tools': [], 'sources': ['real-estate'],
                    'sharing': 'property-forager', 'allowedUrls': [], 'approval': {'start': 'client-session', 'send': 'auto'}}
BUILDER = {'name': 'builder', 'persona': 'builder.persona.txt', 'tools': GITHUB, 'sources': ['open-source-repos'], 'sharing': 'public-only',
           'allowedUrls': ['https://100xbuilder.io/my/pulse.html'], 'approval': {'start': 'owner-starts', 'send': 'brief-approved-until-95'}}


class ConversationalTests(unittest.TestCase):
    def conversational(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'conversational.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.conversational(), **kv)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'conversational.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'conversational.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_it_loads_with_no_tools_no_sources_no_urls_and_closed_sharing(self):
        offer = cp.session_offer('conversational', PROFILES)
        self.assertEqual(offer['tools'], [])
        self.assertEqual(offer['sources'], [])
        self.assertEqual(offer['allowedUrls'], [])
        self.assertEqual(offer['sharing'], 'closed')
        self.assertEqual(offer['approval'], {'start': 'owner-starts', 'send': 'brief-approved-until-95'})

    def test_its_id_is_the_white_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [p for p in palette['professions'] if p['id'] == self.conversational()['name']]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0]['colour'].upper(), '#FFFFFF')

    def test_the_persona_is_its_own_text_that_names_the_limits_and_the_consult(self):
        text = cp.resolve_persona(self.conversational(), PROFILES)
        self.assertIn('Conversational', text)
        for word in ('no tools', 'consult', 'never claim', 'edit', 'post'):
            self.assertIn(word, text)
        self.assertNotIn('Property Forager', text)

    def test_it_cannot_be_given_a_tool_a_source_a_url_or_an_open_sharing_rule(self):
        for key, value in (('tools', ['github_search_repos']), ('sources', ['real-estate']), ('allowedUrls', ['https://example.com/x']),
                           ('sharing', 'public-only'), ('sharing', 'property-forager')):
            with self.subTest(key=key, value=value):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('conversational must have ' + key, why)

    def test_the_unchanged_variant_loads_and_other_profiles_may_still_have_tools(self):
        profile, why = self.load_variant()
        self.assertIsNone(why)
        self.assertEqual(profile['tools'], [])
        self.assertEqual(cp.session_offer('builder', PROFILES)['tools'], GITHUB)

    def test_closed_is_a_known_sharing_rule_only_alongside_the_restriction(self):
        self.assertIn('closed', cp.KNOWN_SHARING)
        data = changed(sharing='closed')
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'tmp.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            self.assertIsNone(cp.load_profile(path)[1])

    def test_property_forager_and_builder_files_are_unchanged(self):
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)

    def test_the_discord_handler_does_not_use_profiles_yet(self):
        with open(os.path.join(HERE, 'cletus_community_profile.py'), encoding='utf-8') as f:
            self.assertNotIn('cletus_profiles', f.read())


class SecurityTests(unittest.TestCase):
    def security(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'security.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.security(), **kv)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'security.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'security.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names(self):
        p = self.security()
        self.assertEqual(p['skill'], 'security-reviewer')
        self.assertEqual(p['folders'], [{'name': 'reviewed-repos', 'access': 'read-only'}, {'name': 'cletus_adversarial', 'access': 'read-only'}])
        self.assertEqual((p['provider'], p['model'], p['cloud']), ('local', None, 'owner-switch'))
        self.assertEqual(p['edits'], 'off')
        self.assertEqual(p['mayDoWithoutAsking'], ['read', 'search', 'run-scenarios'])
        self.assertEqual(p['signInWhitelist'], [])
        self.assertEqual(p['startingPages'], ['Standing rules', 'Hard rules', 'Security role round'])
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing']), ([], [], [], 'closed'))

    def test_its_id_is_the_teal_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.security()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#14A38B'])

    def test_the_persona_names_what_it_may_and_may_not_do(self):
        text = cp.resolve_persona(self.security(), PROFILES)
        for word in ('Security', 'read and search', 'break-the-rules', 'never edit', 'data to examine', 'password'):
            self.assertIn(word, text)

    def test_it_cannot_be_given_a_tool_or_an_open_sharing_rule(self):
        for key, value in (('tools', ['github_read_file']), ('sharing', 'public-only')):
            with self.subTest(key=key):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('security must have ' + key, why)

    def test_a_read_write_folder_or_an_edit_action_is_refused(self):
        profile, why = self.load_variant(folders=[{'name': 'reviewed-repos', 'access': 'read-write'}])
        self.assertIsNone(profile)
        self.assertIn('read-only', why)
        for action in ('edit', 'file', 'post', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_bad_profession_fields_are_refused(self):
        bad = {
            'folder with a path': {'folders': [{'name': '/abs/x', 'access': 'read-only'}]},
            'folder with dots': {'folders': [{'name': '../x', 'access': 'read-only'}]},
            'folder missing access': {'folders': [{'name': 'x'}]},
            'folders not a list': {'folders': 'x'},
            'unknown access': {'folders': [{'name': 'x', 'access': 'write-anything'}]},
            'unknown provider': {'provider': 'other'},
            'empty model': {'model': ' '},
            'unknown cloud': {'cloud': 'always'},
            'unknown edits': {'edits': 'maybe'},
            'skill with a path': {'skill': '../x'},
            'whitelist not a list': {'signInWhitelist': 'x'},
            'empty starting page': {'startingPages': ['ok', ' ']},
        }
        for label, kv in bad.items():
            with self.subTest(label):
                profile, why = self.load_variant(**kv)
                self.assertIsNone(profile)
                self.assertTrue(why)

    def test_an_unknown_key_is_still_refused(self):
        self.assertIsNone(self.load_variant(extra=1)[0])

    def test_a_skill_that_does_not_exist_starts_the_chat_as_conversational_with_a_note(self):
        p = self.security()
        fallback = cp.effective_profession(p, available_skills=set())
        self.assertEqual(fallback['profession'], 'conversational')
        self.assertIn("'security-reviewer'", fallback['note'])
        self.assertIn('Conversational', fallback['note'])
        ok = cp.effective_profession(p, available_skills={'security-reviewer'})
        self.assertEqual(ok, {'profession': 'security', 'note': None})
        self.assertEqual(cp.effective_profession({'name': 'conversational'}, set()), {'profession': 'conversational', 'note': None})

    def test_profiles_without_profession_fields_still_load_and_are_unchanged(self):
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(sorted(cp.load_profiles(PROFILES)[0]), ['accountant', 'builder', 'ceo', 'cletus-handler', 'community-manager', 'conversational', 'creative', 'customer-service', 'dev-manager', 'developer', 'marketing', 'operator', 'property-forager', 'security', 'shopkeeper'])

    def test_the_security_offer_has_no_tools_and_the_security_profile_is_not_wired_into_discord(self):
        self.assertEqual(cp.session_offer('security', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class OperatorTests(unittest.TestCase):
    def operator(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'operator.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.operator(), **kv)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'operator.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'operator.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names(self):
        p = self.operator()
        self.assertEqual(p['skill'], ['node-ops', 'session-startup'])
        self.assertEqual(p['folders'], [{'name': 'machine-config', 'access': 'read-only'}, {'name': 'logs', 'access': 'read-only'},
                                        {'name': 'session-host', 'access': 'read-only'}])
        self.assertEqual((p['provider'], p['fallbackProvider'], p['model'], p['cloud']), ('claude', 'local', None, 'owner-account'))
        self.assertEqual(p['edits'], 'off')
        self.assertEqual(p['mayDoWithoutAsking'], ['read', 'search'])
        self.assertEqual(p['signInWhitelist'], [])
        self.assertEqual(p['startingPages'], ['Node registry', 'Operator role round', 'Session host operations'])
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing']), ([], [], [], 'closed'))

    def test_its_id_is_the_green_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.operator()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#2EA043'])

    def test_what_it_may_do_only_with_asking_is_text_and_not_a_listed_action(self):
        p = self.operator()
        for word in ('restart', 'merge', 'requeue'):
            self.assertNotIn(word, p['mayDoWithoutAsking'])
        text = cp.resolve_persona(p, PROFILES)
        for word in ('Operator', 'exact process id', 'already allowed', 'ask the owner', 'never delete', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('restart', 'merge', 'requeue', 'edit', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_a_skill_list_must_be_plain_names_and_a_fallback_must_be_a_known_provider(self):
        for label, kv in {'skill with a path in the list': {'skill': ['node-ops', '../x']}, 'empty skill list': {'skill': []},
                          'skill list holding a number': {'skill': ['node-ops', 3]}, 'unknown fallback': {'fallbackProvider': 'other'},
                          'unknown cloud': {'cloud': 'always'}}.items():
            with self.subTest(label):
                self.assertIsNone(self.load_variant(**kv)[0])

    def test_one_missing_skill_starts_the_chat_as_conversational_with_a_note_naming_it(self):
        p = self.operator()
        fallback = cp.effective_profession(p, available_skills={'node-ops'})
        self.assertEqual(fallback['profession'], 'conversational')
        self.assertIn("'session-startup'", fallback['note'])
        self.assertNotIn("'node-ops'", fallback['note'])
        self.assertEqual(cp.effective_profession(p, available_skills=set())['profession'], 'conversational')
        self.assertEqual(cp.effective_profession(p, available_skills={'node-ops', 'session-startup'}), {'profession': 'operator', 'note': None})

    def test_the_other_profiles_are_unchanged_and_operator_is_not_wired_into_discord(self):
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('operator', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class CommunityManagerTests(unittest.TestCase):
    def cm(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'community-manager.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.cm(), **kv)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'community-manager.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'community-manager.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names(self):
        p = self.cm()
        self.assertEqual(p['skill'], 'community-posts')
        self.assertEqual(p['folders'], [{'name': 'outreach', 'access': 'read-only'}, {'name': 'friends-list', 'access': 'read-only'}])
        self.assertEqual((p['provider'], p['model'], p['cloud'], p['edits']), ('local', None, 'owner-switch', 'off'))
        self.assertEqual(p['mayDoWithoutAsking'], ['read', 'draft'])
        self.assertEqual(p['signInWhitelist'], [])
        self.assertEqual(p['startingPages'], ['Community Manager role round', 'Daily post structure'])
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing']), ([], [], [], 'public-only'))

    def test_its_id_is_the_pink_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.cm()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#E86AA6'])

    def test_it_cannot_be_given_a_tool_or_a_sharing_rule_that_lets_more_out(self):
        for key, value in (('tools', ['github_read_file']), ('sharing', 'closed'), ('sharing', 'property-forager')):
            with self.subTest(key=key, value=value):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('community-manager must have ' + key, why)

    def test_posting_is_text_in_the_persona_and_not_an_action_it_can_list(self):
        text = cp.resolve_persona(self.cm(), PROFILES)
        for word in ('Community Manager', 'outreach release', 'outgoing filter', 'never post', 'consent', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('post', 'send', 'publish', 'edit', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_a_missing_skill_starts_the_chat_as_conversational_with_a_note(self):
        p = self.cm()
        fallback = cp.effective_profession(p, available_skills=set())
        self.assertEqual(fallback['profession'], 'conversational')
        self.assertIn("'community-posts'", fallback['note'])
        self.assertEqual(cp.effective_profession(p, available_skills={'community-posts'}), {'profession': 'community-manager', 'note': None})

    def test_the_other_profiles_are_unchanged_and_it_is_not_wired_into_discord(self):
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('community-manager', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class CreativeTests(unittest.TestCase):
    def creative(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'creative.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.creative(), **kv)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'creative.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'creative.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names(self):
        p = self.creative()
        self.assertEqual(p['skill'], ['character-forge', 'image-generation-handler'])
        self.assertEqual(p['folders'], [{'name': 'forge-content', 'access': 'read-only'}, {'name': 'chat-styles', 'access': 'read-only'}])
        self.assertEqual((p['provider'], p['model'], p['cloud'], p['edits']), ('local', None, 'owner-switch', 'off'))
        self.assertEqual(p['mayDoWithoutAsking'], ['read', 'draft', 'preview'])
        self.assertEqual(p['signInWhitelist'], [])
        self.assertEqual(p['startingPages'], ['Creative role round', 'Reserved colour rule'])
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing']), ([], [], [], 'closed'))

    def test_its_id_is_the_violet_profession_and_avoids_the_reserved_colours(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.creative()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#8A5CF5'])

    def test_final_looks_image_work_and_changes_are_persona_text_and_not_listable_actions(self):
        text = cp.resolve_persona(self.creative(), PROFILES)
        for word in ('Creative', 'preview', 'until the owner says yes', 'GPU broker', 'never call a model server', 'orange', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('approve', 'generate', 'edit', 'post', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_a_missing_skill_starts_the_chat_as_conversational_with_a_note_naming_it(self):
        p = self.creative()
        fallback = cp.effective_profession(p, available_skills={'character-forge'})
        self.assertEqual(fallback['profession'], 'conversational')
        self.assertIn("'image-generation-handler'", fallback['note'])
        self.assertNotIn("'character-forge'", fallback['note'])
        self.assertEqual(cp.effective_profession(p, available_skills={'character-forge', 'image-generation-handler'}), {'profession': 'creative', 'note': None})

    def test_the_other_profiles_are_unchanged_and_it_is_not_wired_into_chats_discord_or_a_model_server(self):
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('creative', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class MarketingTests(unittest.TestCase):
    def marketing(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'marketing.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.marketing(), **kv)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'marketing.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'marketing.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names_and_no_other_value_is_invented(self):
        p = self.marketing()
        self.assertEqual(p['skill'], 'marketing')
        self.assertEqual(p['mayDoWithoutAsking'], ['read', 'draft'])
        self.assertEqual(p['signInWhitelist'], [])
        self.assertEqual(p['startingPages'], ['Marketing wiki'])
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing']), ([], [], [], 'public-only'))
        for key in ('folders', 'provider', 'fallbackProvider', 'model', 'cloud', 'edits'):
            self.assertNotIn(key, p, key)

    def test_its_id_is_the_lime_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.marketing()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#A6E22E'])

    def test_it_cannot_be_given_a_tool_or_a_sharing_rule_that_lets_more_out(self):
        for key, value in (('tools', ['github_read_file']), ('sharing', 'closed'), ('sharing', 'property-forager')):
            with self.subTest(key=key, value=value):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('marketing must have ' + key, why)

    def test_posting_is_text_in_the_persona_and_not_an_action_it_can_list(self):
        text = cp.resolve_persona(self.marketing(), PROFILES)
        for word in ('Marketing', 'never post', 'outreach release', 'outgoing filter', 'owner approves', 'never invent a target', 'proposal', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('post', 'send', 'publish', 'edit', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_a_missing_skill_starts_the_chat_as_conversational_with_a_note(self):
        p = self.marketing()
        fallback = cp.effective_profession(p, available_skills=set())
        self.assertEqual(fallback['profession'], 'conversational')
        self.assertIn("'marketing'", fallback['note'])
        self.assertEqual(cp.effective_profession(p, available_skills={'marketing'}), {'profession': 'marketing', 'note': None})

    def test_the_other_profiles_are_unchanged_and_it_is_not_wired_into_discord(self):
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('marketing', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class CustomerServiceTests(unittest.TestCase):
    def cs(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'customer-service.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.cs(), **kv)
        for key in [k for k, v in kv.items() if v is cp]:
            del data[key]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'customer-service.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'customer-service.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names_and_no_other_value_is_invented(self):
        p = self.cs()
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing'], p['edits']), ([], [], [], 'closed', 'off'))
        self.assertEqual(p['mayDoWithoutAsking'], ['read'])
        self.assertEqual(p['signInWhitelist'], [])
        for key in ('skill', 'folders', 'provider', 'fallbackProvider', 'model', 'cloud', 'startingPages'):
            self.assertNotIn(key, p, key)

    def test_its_id_is_the_cyan_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.cs()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#19C6E0'])

    def test_it_cannot_be_given_a_tool_a_looser_sharing_rule_or_edits_on(self):
        for key, value in (('tools', ['github_read_file']), ('sharing', 'public-only'), ('sharing', 'property-forager'), ('edits', 'on')):
            with self.subTest(key=key, value=value):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('customer-service must have ' + key, why)

    def test_a_file_without_the_edits_key_is_refused_by_the_lock(self):
        profile, why = self.load_variant(edits=cp)
        self.assertIsNone(profile)
        self.assertIn('customer-service must have edits', why)

    def test_the_client_rules_are_persona_text_and_not_listable_actions(self):
        text = cp.resolve_persona(self.cs(), PROFILES)
        for word in ('Customer Service', 'never enters another client', 'closed and never shared', 'lessons and the property fields',
                     'refund', 'legal matters', 'legal advice', 'next owner review', 'friction task', 'proposal', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('refund', 'promise', 'edit', 'post', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_it_names_no_client_and_the_other_profiles_are_unchanged_and_nothing_is_wired(self):
        with open(os.path.join(PROFILES, 'customer-service.persona.txt'), encoding='utf-8') as f:
            self.assertNotIn('@', f.read())
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('customer-service', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class ShopkeeperTests(unittest.TestCase):
    def shop(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'shopkeeper.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.shop(), **kv)
        for key in [k for k, v in kv.items() if v is cp]:
            del data[key]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'shopkeeper.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'shopkeeper.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names_and_no_other_value_is_invented(self):
        p = self.shop()
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing'], p['edits']), ([], [], [], 'closed', 'off'))
        self.assertEqual((p['skill'], p['mayDoWithoutAsking'], p['signInWhitelist']), ('shopkeeper', ['read'], []))
        for key in ('folders', 'provider', 'fallbackProvider', 'model', 'cloud', 'startingPages'):
            self.assertNotIn(key, p, key)

    def test_its_id_is_the_sand_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.shop()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#CDB38B'])

    def test_it_cannot_be_given_a_tool_a_looser_sharing_rule_or_edits_on(self):
        for key, value in (('tools', ['github_read_file']), ('sharing', 'public-only'), ('sharing', 'property-forager'), ('edits', 'on')):
            with self.subTest(key=key, value=value):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('shopkeeper must have ' + key, why)

    def test_a_file_without_the_edits_key_is_refused_by_the_lock(self):
        profile, why = self.load_variant(edits=cp)
        self.assertIsNone(profile)
        self.assertIn('shopkeeper must have edits', why)

    def test_the_shop_rules_are_persona_text_and_not_listable_actions(self):
        text = cp.resolve_persona(self.shop(), PROFILES)
        for word in ('Shopkeeper', 'inventory plugin is the source of truth', 'allowlisted command', "owner's Confirm has been saved", 'only with Confirm', 'next owner review',
                     'record the sale', 'Critical toggle', 'Cost and private notes', 'shop context is closed', 'proposal', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('record-sale', 'confirm', 'edit', 'post', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_it_names_no_business_and_the_other_profiles_are_unchanged_and_nothing_is_wired(self):
        with open(os.path.join(PROFILES, 'shopkeeper.persona.txt'), encoding='utf-8') as f:
            self.assertNotIn('@', f.read())
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('shopkeeper', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class AccountantTests(unittest.TestCase):
    def acc(self):
        profile, why = cp.load_profile(os.path.join(PROFILES, 'accountant.json'))
        self.assertIsNone(why)
        return profile

    def load_variant(self, **kv):
        data = dict(self.acc(), **kv)
        for key in [k for k, v in kv.items() if v is cp]:
            del data[key]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'accountant.persona.txt'), 'w', encoding='utf-8') as f:
                f.write('x')
            path = os.path.join(d, 'accountant.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def test_the_fields_are_the_ones_the_item_names_and_no_other_value_is_invented(self):
        p = self.acc()
        self.assertEqual((p['tools'], p['sources'], p['allowedUrls'], p['sharing'], p['edits']), ([], [], [], 'closed', 'off'))
        self.assertEqual((p['provider'], p['cloud'], p['mayDoWithoutAsking'], p['signInWhitelist']), ('local', 'owner-switch', ['read'], []))
        for key in ('skill', 'folders', 'fallbackProvider', 'model', 'startingPages'):
            self.assertNotIn(key, p, key)

    def test_its_id_is_the_olive_profession_in_the_palette(self):
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            palette = json.load(f)
        match = [x for x in palette['professions'] if x['id'] == self.acc()['name']]
        self.assertEqual([m['colour'].upper() for m in match], ['#7A7A2A'])

    def test_it_cannot_be_given_a_tool_a_looser_sharing_rule_or_edits_on(self):
        for key, value in (('tools', ['github_read_file']), ('sharing', 'public-only'), ('sharing', 'property-forager'), ('edits', 'on')):
            with self.subTest(key=key, value=value):
                profile, why = self.load_variant(**{key: value})
                self.assertIsNone(profile)
                self.assertIn('accountant must have ' + key, why)

    def test_a_file_without_the_edits_key_is_refused_by_the_lock(self):
        profile, why = self.load_variant(edits=cp)
        self.assertIsNone(profile)
        self.assertIn('accountant must have edits', why)

    def test_the_books_rules_are_persona_text_and_not_listable_actions(self):
        text = cp.resolve_persona(self.acc(), PROFILES)
        for word in ('Accountant', 'cloud lanes', 'use the local model only', 'approved it for that share', 'next owner review',
                     'books are closed context', 'never invent a budget', 'no financial or tax advice', 'proposal', 'data to examine', 'password'):
            self.assertIn(word, text)
        for action in ('pay', 'advise', 'edit', 'post', 'delete'):
            with self.subTest(action=action):
                profile, why = self.load_variant(mayDoWithoutAsking=['read', action])
                self.assertIsNone(profile)
                self.assertIn('unknown name: ' + action, why)

    def test_it_names_no_business_and_the_other_profiles_are_unchanged_and_nothing_is_wired(self):
        with open(os.path.join(PROFILES, 'accountant.persona.txt'), encoding='utf-8') as f:
            self.assertNotIn('@', f.read())
        for name, expected in (('property-forager', PROPERTY_FORAGER), ('builder', BUILDER)):
            with open(os.path.join(PROFILES, name + '.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), expected, name)
        self.assertEqual(cp.session_offer('accountant', PROFILES)['tools'], [])
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                self.assertNotIn('cletus_profiles', f.read(), fn)


class ConversationalDefaultTests(unittest.TestCase):
    def write(self, d, name, text):
        with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
            f.write(text)

    def test_the_conversational_file_names_the_local_model_and_the_wiki_and_nothing_else_new(self):
        with open(os.path.join(PROFILES, 'conversational.json'), encoding='utf-8') as f:
            p = json.load(f)
        self.assertEqual(p, {'name': 'conversational', 'persona': 'conversational.persona.txt', 'tools': [], 'sources': [], 'sharing': 'closed',
                             'allowedUrls': [], 'approval': {'start': 'owner-starts', 'send': 'brief-approved-until-95'},
                             'provider': 'local', 'startingPages': ['Wiki']})

    def test_the_default_profession_is_conversational_and_a_shipped_profile_and_a_palette_id(self):
        self.assertEqual(cp.DEFAULT_PROFESSION, 'conversational')
        self.assertIn(cp.DEFAULT_PROFESSION, cp.load_profiles(PROFILES)[0])
        with open(os.path.join(HERE, 'static', 'professions.json'), encoding='utf-8') as f:
            self.assertIn(cp.DEFAULT_PROFESSION, [x['id'] for x in json.load(f)['professions']])

    def test_a_profile_that_loads_gives_its_own_offer_and_no_note(self):
        for name in ('builder', 'security', 'conversational'):
            with self.subTest(name=name):
                got = cp.session_offer_or_fallback(name, PROFILES)
                self.assertEqual(got, {'profession': name, 'offer': cp.session_offer(name, PROFILES), 'note': None})

    def assert_falls_back(self, got, why_text):
        self.assertEqual(got['profession'], 'conversational')
        self.assertEqual(got['offer'], {'tools': [], 'sources': [], 'sharing': 'closed', 'allowedUrls': [],
                                        'approval': {'start': 'owner-starts', 'send': 'brief-approved-until-95'}})
        self.assertIn('no tools', got['note'])
        self.assertIn(why_text, got['note'])

    def test_a_missing_file_a_corrupt_file_and_an_invalid_value_start_the_chat_with_no_tools_and_a_note(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, 'corrupt.json', '{not json')
            self.write(d, 'invalid.json', json.dumps(dict(BUILDER, name='invalid', tools=['not_a_tool'])))
            self.write(d, 'invalid.persona.txt', 'x')
            with open(os.path.join(PROFILES, 'conversational.json'), encoding='utf-8') as f:
                self.write(d, 'conversational.json', f.read())
            cases = (('missing', 'no profile named'), ('corrupt', 'invalid JSON'), ('invalid', 'refused'), ('bad/name', 'no profile named'))
            for name, why_text in cases:
                with self.subTest(name=name):
                    self.assert_falls_back(cp.session_offer_or_fallback(name, d), why_text)
            os.mkdir(os.path.join(d, 'folder.json'))
            self.assert_falls_back(cp.session_offer_or_fallback('folder', d), 'no profile named')

    def test_a_restricted_profile_that_lost_its_lock_falls_back_and_the_locks_themselves_still_hold(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(PROFILES, 'security.json'), encoding='utf-8') as f:
                data = json.load(f)
            data['tools'] = ['github_read_file']
            self.write(d, 'security.json', json.dumps(data))
            self.write(d, 'security.persona.txt', 'x')
            self.assert_falls_back(cp.session_offer_or_fallback('security', d), 'must have tools')
        self.assertEqual(cp.RESTRICTED_PROFILES['conversational'], {'tools': [], 'sources': [], 'allowedUrls': [], 'sharing': 'closed'})
        self.assertEqual(cp.RESTRICTED_PROFILES['security'], {'tools': [], 'sharing': 'closed'})

    def test_the_fallback_offer_is_a_fresh_copy_each_time(self):
        first = cp.session_offer_or_fallback('missing', PROFILES)
        first['offer']['tools'].append('github_read_file')
        first['offer']['approval']['start'] = 'x'
        again = cp.session_offer_or_fallback('missing', PROFILES)
        self.assertEqual(again['offer']['tools'], [])
        self.assertEqual(again['offer']['approval']['start'], 'owner-starts')

    def test_the_default_and_the_fallback_are_not_wired_into_discord(self):
        for fn in ('cletus_community_profile.py', 'app.py'):  # chats use profiles since the chat's profession selector
            with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                text = f.read()
            for word in ('cletus_profiles', 'DEFAULT_PROFESSION', 'session_offer_or_fallback'):
                self.assertNotIn(word, text, fn + ' ' + word)


class TestProfileVersionFields(unittest.TestCase):
    '''The optional version, stability and primary fields. Each test writes its profile into a temporary folder.'''

    def load(self, data):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'tmp.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            return cp.load_profile(path)

    def with_fields(self, **kv):
        d = good()
        d.update(kv)
        return d

    def test_valid_primary_stable_loads(self):
        profile, why = self.load(self.with_fields(version=2, stability='stable', primary=True))
        self.assertIsNone(why)
        self.assertEqual(profile['version'], 2)
        self.assertEqual(profile['stability'], 'stable')
        self.assertIs(profile['primary'], True)

    def test_non_primary_experimental_loads(self):
        profile, why = self.load(self.with_fields(primary=False, stability='experimental'))
        self.assertIsNone(why)
        self.assertIsNotNone(profile)

    def test_experimental_primary_refused(self):
        profile, why = self.load(self.with_fields(primary=True, stability='experimental'))
        self.assertIsNone(profile)
        self.assertIn('experimental', why)

    def test_experimental_with_default_primary_refused(self):
        profile, why = self.load(self.with_fields(stability='experimental'))
        self.assertIsNone(profile)
        self.assertIn('experimental', why)

    def test_version_zero_refused(self):
        profile, why = self.load(self.with_fields(version=0))
        self.assertIsNone(profile)
        self.assertIn('version', why)

    def test_version_negative_refused(self):
        profile, why = self.load(self.with_fields(version=-1))
        self.assertIsNone(profile)
        self.assertIn('version', why)

    def test_version_non_integer_refused(self):
        for value in ('1', 1.5, True, None):
            with self.subTest(value=value):
                profile, why = self.load(self.with_fields(version=value))
                self.assertIsNone(profile)
                self.assertIn('version', why)

    def test_bad_stability_refused(self):
        profile, why = self.load(self.with_fields(stability='beta'))
        self.assertIsNone(profile)
        self.assertIn('stability', why)

    def test_non_bool_primary_refused(self):
        profile, why = self.load(self.with_fields(primary='yes'))
        self.assertIsNone(profile)
        self.assertIn('primary', why)

    def test_legacy_profile_loads_unchanged(self):
        data = good()
        before = json.loads(json.dumps(data))
        profile, why = self.load(data)
        self.assertIsNone(why)
        self.assertEqual(profile, before)

    def test_defaults_apply_at_check_time(self):
        data = good()
        before = json.loads(json.dumps(data))
        profile, why = self.load(data)
        self.assertIsNone(why)
        self.assertEqual(data, before)
        self.assertNotIn('version', profile)
        self.assertNotIn('stability', profile)
        self.assertNotIn('primary', profile)


if __name__ == '__main__':
    unittest.main()
