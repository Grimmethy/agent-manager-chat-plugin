'''Tests for Cletus reading the character book. Run with: python -m unittest test_cletus_characters'''
import os
import tempfile
import unittest

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_characters as cb
import cletus_discord_config as cdc

SETTINGS = {'url': 'http://book', 'projects': ['game'], 'slugs': ['Lucky']}
LIST = [{'slug': 'Hooble', 'name': 'Hooble', 'project': 'game', 'species': 'gnome', 'role': 'wizard'},
        {'slug': 'Lucky', 'name': 'Lucky the Pocket Gnome', 'project': ''},
        {'slug': 'Clients', 'name': 'Clients', 'project': ''}]


def get(url):
    get.asked.append(url)
    if url.endswith('/api/characters'):
        return LIST
    slug = url.rsplit('/', 1)[1]
    return {'name': slug, 'species': 'gnome', 'answers': {'blind_spots': f'{slug} blind spot'}, 'backstory': f'{slug} story',
            'keywords': 'PROMPT WORDS'}


class BookTests(unittest.TestCase):
    def setUp(self):
        get.asked = []

    def load(self, message, history='', **kwargs):
        return cb.load(message, history, SETTINGS, get=get, **kwargs)

    def test_a_named_character_gives_its_page_without_prompt_fields(self):
        text, missing = self.load('What is hooble afraid of?')
        self.assertFalse(missing)
        self.assertIn('Hooble blind spot', text)
        self.assertIn('Hooble story', text)
        self.assertNotIn('PROMPT WORDS', text)

    def test_he_is_told_not_to_fill_gaps_before_and_after_the_pages(self):
        text, _ = self.load('What is Hooble afraid of?')
        first, last = text.index(cb.ONLY_THE_PAGE), text.rindex(cb.ONLY_THE_PAGE)
        self.assertTrue(first < text.index('## Hooble') < last)
        self.assertEqual(self.load('hello')[0].count(cb.ONLY_THE_PAGE), 1)

    def test_only_allowed_entries_are_listed_or_read(self):
        text, _ = self.load('Tell me about Clients and Lucky')
        self.assertIn('Lucky the Pocket Gnome', text)
        self.assertNotIn('Clients', text)
        self.assertEqual([u.rsplit('/', 1)[1] for u in get.asked[1:]], ['Lucky'])

    def test_a_follow_up_reads_the_character_named_last(self):
        self.load('what does she carry?', history='Lucky said hi. Then Hooble left.')
        self.assertEqual(get.asked[-1], 'http://book/api/characters/Hooble')

    def test_a_page_that_does_not_fit_is_named(self):
        text, _ = self.load('Hooble', room=5)
        self.assertIn('lack of room: Hooble', text)

    def test_an_unreachable_book_is_reported(self):
        def down(url):
            raise OSError('refused')
        self.assertEqual(cb.load('Hooble', '', SETTINGS, get=down), ('', True))


class StartTests(unittest.TestCase):
    SETTINGS_START = dict(SETTINGS, start_url='http://start')

    def test_cletus_characters_starts_book_when_down(self):
        calls = {'n': 0}

        def flaky(url):
            if url.endswith('/api/characters'):
                calls['n'] += 1
                if calls['n'] == 1:
                    raise OSError('refused')
            return get(url)

        started = []
        text, missing = cb.load('Hooble', '', self.SETTINGS_START, get=flaky, start=started.append)
        self.assertEqual(started, ['http://start'])
        self.assertFalse(missing)
        self.assertIn('Hooble blind spot', text)

    def test_cletus_characters_start_failure_keeps_missing_note(self):
        def down(url):
            raise OSError('refused')

        def start_refused(url):
            raise OSError('start refused')

        result = cb.load('Hooble', '', self.SETTINGS_START, get=down, start=start_refused)
        self.assertEqual(result, ('', True))
        self.assertEqual(cb.MISSING_NOTE, "(I couldn't open our character book just now.)")


class PrivateTests(unittest.TestCase):
    TEXT = ('Likes tea.\n\nInternal reference (never public): SOURCE.\n\n---\n**Private notes (never public)**\n\n*Meta.* SECRET ONE\n\n'
            '*Open thread.* SECRET TWO\n\n**Character (session)**\n\nRides a snail.\n\n*Meta (private).* SECRET THREE\n\n'
            '**Private truth.** SECRET FOUR\n\nOwns a hat.')

    def test_marked_paragraphs_and_sections_are_removed_and_the_rest_kept(self):
        text = cb.page({'name': 'X', 'backstory': self.TEXT, 'answers': {'want': 'Meta (private). SECRET FIVE', 'speech': 'soft'}})
        for gone in ('SECRET', 'SOURCE', 'want:'):
            self.assertNotIn(gone, text)
        for kept in ('Likes tea.', 'Character (session)', 'Rides a snail.', 'Owns a hat.', 'speech: soft'):
            self.assertIn(kept, text)


class SettingsTests(unittest.TestCase):
    def test_the_book_settings_are_read_and_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            token, conf = os.path.join(tmp, 't.env'), os.path.join(tmp, 'c.toml')
            with open(token, 'w') as f:
                f.write('DISCORD_BOT_TOKEN=x\n')
            base = f'[discord]\nchannel_id="1"\nowner_user_id="2"\ntoken_file="{token}"\n'
            for extra, wanted in (('', None), ('[characters]\nurl="http://b"\nprojects=["g"]\n', {'url': 'http://b', 'projects': ['g']})):
                with open(conf, 'w') as f:
                    f.write(base + extra)
                self.assertEqual(cdc.load(conf)['book'], wanted)
            with open(conf, 'w') as f:
                f.write(base + '[characters]\nprojects="g"\n')
            with self.assertRaises(cdc.ConfigError):
                cdc.load(conf)
            with open(conf, 'w') as f:
                f.write(base.replace('[discord]\n', '[discord]\nextra_channel_ids=["44","55"]\n'))
            self.assertEqual(cdc.load(conf)['extra_channel_ids'], ['44', '55'])
            with open(conf, 'w') as f:
                f.write(base.replace('[discord]\n', '[discord]\nextra_channel_ids=["x"]\n'))
            with self.assertRaises(cdc.ConfigError):
                cdc.load(conf)


if __name__ == '__main__':
    unittest.main()
