'''Tests for cletus_freeze: the freeze state file, the owner-only release, and a freeze that survives a restart.'''
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import test_000_sandbox_home  # noqa: F401,E402 -- first: a temporary HOME
import cletus_freeze  # noqa: E402 -- an ImportError here is the failure when the module is absent

OWNER = '7' * 18  # a fake owner ID, built at runtime so no digit literal sits in the code


class FreezeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = os.path.join(tmp.name, 'state', 'freeze.json')
        self.config = os.path.join(tmp.name, 'freeze.toml')
        self.alerts = []
        self.write_config(OWNER)
        patch = mock.patch.dict(os.environ, {cletus_freeze.CONFIG_ENV: self.config})
        patch.start()
        self.addCleanup(patch.stop)
        cletus_freeze.set_alert_callback(lambda *args: self.alerts.append(args))
        self.addCleanup(cletus_freeze.set_alert_callback, None)

    def write_config(self, owner):
        with open(self.config, 'w', encoding='utf-8') as f:
            f.write('state_path = ' + json.dumps(self.state) + '\n')
            if owner is not None:
                f.write('owner_user_id = ' + json.dumps(owner) + '\n')

    def write_raw_state(self, text):
        os.makedirs(os.path.dirname(self.state), exist_ok=True)
        with open(self.state, 'w', encoding='utf-8') as f:
            f.write(text)

    def test_missing_file_is_unfrozen(self):
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertFalse(cletus_freeze.get_state()['frozen'])
        self.assertEqual(self.alerts, [])

    def test_corrupt_json_is_frozen_and_alerts_once(self):
        self.write_raw_state('{not json')
        with self.assertLogs('cletus_freeze', 'ERROR'):
            self.assertTrue(cletus_freeze.is_frozen())
        self.assertEqual(len(self.alerts), 1)
        reason, timestamp, message_id = self.alerts[0]
        self.assertEqual(reason, 'state unreadable')
        self.assertIsNotNone(timestamp)
        self.assertIsNone(message_id)

    def test_non_owner_release_leaves_state_frozen(self):
        cletus_freeze.freeze('leak detected', '42')
        with self.assertRaises(cletus_freeze.FreezeError):
            cletus_freeze.release('999')
        self.assertTrue(cletus_freeze.is_frozen())

    def test_owner_release_unfreezes(self):
        cletus_freeze.freeze('leak detected', '42')
        cletus_freeze.release(OWNER)
        self.assertFalse(cletus_freeze.is_frozen())
        self.assertEqual(self.alerts, [])

    def test_freeze_still_reads_frozen_in_a_fresh_process(self):
        cletus_freeze.freeze('broken rule', '7')
        result = subprocess.run(
            [sys.executable, '-c', 'import cletus_freeze, sys; sys.stdout.write(str(cletus_freeze.is_frozen()))'],
            cwd=ROOT, env=dict(os.environ), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'True')

    def test_alert_failure_is_logged_and_freeze_holds(self):
        def broken(*args):
            raise RuntimeError('alert channel down')
        cletus_freeze.set_alert_callback(broken)
        self.write_raw_state('{not json')
        with self.assertLogs('cletus_freeze', 'ERROR') as logs:
            self.assertTrue(cletus_freeze.is_frozen())
        self.assertTrue(any('alert callback failed' in line for line in logs.output))

    def test_missing_owner_refuses_freeze_and_release(self):
        cletus_freeze.freeze('kept', '1')
        with open(self.state, encoding='utf-8') as f:
            before = f.read()
        self.write_config(None)
        with self.assertLogs('cletus_freeze', 'ERROR'):
            with self.assertRaises(cletus_freeze.FreezeError):
                cletus_freeze.freeze('again', '2')
            with self.assertRaises(cletus_freeze.FreezeError):
                cletus_freeze.release(OWNER)
        with open(self.state, encoding='utf-8') as f:
            self.assertEqual(f.read(), before)


if __name__ == '__main__':
    unittest.main()
