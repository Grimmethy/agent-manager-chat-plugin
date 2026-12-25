import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace

import test_000_sandbox_home  # noqa: F401  (must run before any Cletus import)
import cletus_listed

BOT = '999'
MEMBER = '111'
OTHER = '222'
CHANNEL = 'c1'
LISTED = {CHANNEL: [MEMBER]}


def msg(author_id, channel_id=CHANNEL, mentions=(), reference=None, bot=False):
    return SimpleNamespace(
        author=SimpleNamespace(id=author_id, bot=bot),
        channel=SimpleNamespace(id=channel_id),
        mentions=[SimpleNamespace(id=m) for m in mentions],
        reference=reference,
    )


def reply_to(author_id):
    return SimpleNamespace(resolved=SimpleNamespace(author=SimpleNamespace(id=author_id)), cached_message=None)


class ListedMemberRuleTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.old_home = os.environ.get('HOME')
        os.environ['HOME'] = self.home

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop('HOME', None)
        else:
            os.environ['HOME'] = self.old_home
        shutil.rmtree(self.home, ignore_errors=True)

    def test_listed_member_in_listed_channel_is_answered(self):
        self.assertTrue(cletus_listed.answers_unaddressed(msg(MEMBER), BOT, LISTED))

    def test_unlisted_member_is_not_answered(self):
        self.assertFalse(cletus_listed.answers_unaddressed(msg(OTHER), BOT, LISTED))

    def test_listed_member_in_wrong_channel_is_not_answered(self):
        self.assertFalse(cletus_listed.answers_unaddressed(msg(MEMBER, channel_id='c2'), BOT, LISTED))

    def test_message_mentioning_another_user_is_not_answered(self):
        self.assertFalse(cletus_listed.answers_unaddressed(msg(MEMBER, mentions=[OTHER]), BOT, LISTED))

    def test_message_mentioning_only_the_bot_is_answered(self):
        self.assertTrue(cletus_listed.answers_unaddressed(msg(MEMBER, mentions=[BOT]), BOT, LISTED))

    def test_reply_to_another_person_is_not_answered(self):
        self.assertFalse(cletus_listed.answers_unaddressed(msg(MEMBER, reference=reply_to(OTHER)), BOT, LISTED))

    def test_reply_to_the_bot_is_answered(self):
        self.assertTrue(cletus_listed.answers_unaddressed(msg(MEMBER, reference=reply_to(BOT)), BOT, LISTED))

    def test_unresolvable_reply_fails_closed(self):
        ref = SimpleNamespace(resolved=None, cached_message=None)
        self.assertFalse(cletus_listed.answers_unaddressed(msg(MEMBER, reference=ref), BOT, LISTED))

    def test_bot_author_is_not_answered(self):
        self.assertFalse(cletus_listed.answers_unaddressed(msg(BOT), BOT, {CHANNEL: [BOT]}))

    def test_bot_flagged_author_is_not_answered(self):
        self.assertFalse(cletus_listed.answers_unaddressed(msg(MEMBER, bot=True), BOT, LISTED))

    def test_missing_config_file_returns_empty_and_logs_one_error(self):
        path = os.path.join(self.home, 'absent.json')
        with self.assertLogs('cletus_reply', level='ERROR') as cm:
            result = cletus_listed.load_table(path)
        self.assertEqual(result, {})
        self.assertEqual(len(cm.output), 1)
        self.assertNotIn(MEMBER, cm.output[0])

    def test_malformed_config_file_returns_empty_and_logs_one_error(self):
        path = os.path.join(self.home, 'bad.json')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('{not json')
        with self.assertLogs('cletus_reply', level='ERROR') as cm:
            result = cletus_listed.load_table(path)
        self.assertEqual(result, {})
        self.assertEqual(len(cm.output), 1)

    def test_wrong_shape_config_returns_empty_and_logs_one_error(self):
        path = os.path.join(self.home, 'shape.json')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('{"c1": "111"}')
        with self.assertLogs('cletus_reply', level='ERROR') as cm:
            result = cletus_listed.load_table(path)
        self.assertEqual(result, {})
        self.assertEqual(len(cm.output), 1)

    def test_valid_config_is_loaded(self):
        path = os.path.join(self.home, 'ok.json')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('{"c1": ["111"]}')
        self.assertEqual(cletus_listed.load_table(path), {'c1': ['111']})


if __name__ == '__main__':
    unittest.main()
