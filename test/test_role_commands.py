# Tests for role_commands.check (FF-1). Run from the repo root:
#   python3 -m unittest discover -s test -p test_role_commands.py
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import role_commands  # noqa: E402

SHIPPED = ROOT / 'role-commands.json'
CEO_ACTIONS = ['answer', 'correction', 'pin', 'give-to-idle-lane', 'premium', 'file-fix', 'leave', 'rewrite']
CEO_ALLOW = sorted(['manager-act ' + a for a in CEO_ACTIONS] + ['file-request'])
OWNER_ONLY = ['manager-act pay', 'manager-act post-public', 'manager-act delete-permanent',
              'manager-act product-choice', 'manager-act loosen-check']
NL = chr(10)


class RoleCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, text):
        path = self.dir / 'roles.json'
        path.write_text(text, encoding='utf-8')
        return path

    def check(self, command, role='ceo', roles_path=None):
        return role_commands.check(role, command, roles_path=roles_path or SHIPPED)

    def test_ceo_allowed_commands_pass(self):
        shipped = json.loads(SHIPPED.read_text(encoding='utf-8'))
        for command in shipped['roles']['ceo']['allow']:
            with self.subTest(command=command):
                self.assertEqual(self.check(command)['decision'], 'allow')
        self.assertEqual(self.check('manager-act answer')['decision'], 'allow')
        self.assertEqual(self.check('file-request')['decision'], 'allow')

    def test_delete_push_and_unknown_refused_with_reason(self):
        for command in ['manager-act delete', 'git push', 'make me a sandwich']:
            with self.subTest(command=command):
                result = self.check(command)
                self.assertEqual(result['decision'], 'refuse')
                self.assertTrue(result['reason'])

    def test_shell_joins_and_substitutions_refused_before_lookup(self):
        joined = [
            'manager-act answer; manager-act merge',
            'manager-act answer && manager-act merge',
            'manager-act answer | manager-act merge',
            'manager-act $(echo merge)',
            'manager-act `echo merge`',
            'manager-act answer' + NL + 'manager-act merge',
        ]
        # The fixture allows every joined string, so only the shell check can refuse them.
        roles_path = self.write(json.dumps({'roles': {'ceo': {'allow': joined, 'ask_owner': []}}}))
        for command in joined:
            with self.subTest(command=command):
                result = self.check(command, roles_path=roles_path)
                self.assertEqual(result['decision'], 'refuse')
                self.assertIn('shell', result['reason'])

    def test_missing_file_refuses_every_command(self):
        missing = self.dir / 'nope.json'
        for command in ['manager-act answer', 'file-request']:
            with self.subTest(command=command):
                result = self.check(command, roles_path=missing)
                self.assertEqual(result['decision'], 'refuse')
                self.assertEqual(result['reason'], 'role list unreadable')

    def test_invalid_json_refuses_every_command(self):
        result = self.check('manager-act answer', roles_path=self.write('{not json'))
        self.assertEqual(result['decision'], 'refuse')
        self.assertEqual(result['reason'], 'role list unreadable')

    def test_bad_shape_refuses_every_command(self):
        bad = json.dumps({'roles': {'ceo': {'allow': 'manager-act answer', 'ask_owner': []}}})
        result = self.check('manager-act answer', roles_path=self.write(bad))
        self.assertEqual(result['decision'], 'refuse')
        self.assertEqual(result['reason'], 'role list unreadable')

    def test_overlapping_lists_refuse_every_command(self):
        overlap = json.dumps({'roles': {'ceo': {'allow': ['manager-act answer'], 'ask_owner': ['manager-act answer']}}})
        result = self.check('manager-act answer', roles_path=self.write(overlap))
        self.assertEqual(result['decision'], 'refuse')
        self.assertEqual(result['reason'], 'role list unreadable')

    def test_money_public_permanent_delete_and_loosen_ask_the_owner(self):
        for command in OWNER_ONLY:
            with self.subTest(command=command):
                result = self.check(command)
                self.assertEqual(result['decision'], 'refuse')
                self.assertEqual(result['reason'], 'ask the owner')

    def test_shipped_file_lists_exactly_the_ceo_commands(self):
        shipped = json.loads(SHIPPED.read_text(encoding='utf-8'))
        self.assertEqual(sorted(shipped['roles']['ceo']['allow']), CEO_ALLOW)
        result = self.check('manager-act merge')
        self.assertEqual(result['decision'], 'refuse')
        self.assertEqual(result['reason'], 'not on the ceo list')

    def test_other_roles_refuse_everything(self):
        self.assertEqual(self.check('manager-act answer', role='developer')['decision'], 'refuse')
        self.assertEqual(self.check('manager-act answer', role='nobody')['reason'], 'unknown role')


if __name__ == '__main__':
    unittest.main()
