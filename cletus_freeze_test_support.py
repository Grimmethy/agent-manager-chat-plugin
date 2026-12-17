'''Test helper: lets a test that drives cletus_reply's reply() run with the freeze gate open.

An unconfigured or unreadable freeze state reads as frozen by design (cletus_freeze fails closed), so on a machine with no freeze
config file every test that reaches reply() would be dropped by the gate. A test that is about something else (a member answer, the
ping command, history) calls unfrozen_module() from its setUpModule, or unfrozen(self) from its setUp, and the gate reads "not
frozen" for that test only. The production gate is untouched: only tests/test_cletus_gateway_freeze_gate.py tests the closed paths,
through temporary config files named by CLETUS_FREEZE_CONFIG.
'''
import unittest
from unittest import mock

import cletus_freeze_gate


def _open_gate():
    patch = mock.patch.object(cletus_freeze_gate, '_state', lambda: {'frozen': False})
    patch.start()
    return patch


def unfrozen(testcase):
    '''For a setUp: the gate reads not-frozen until the test ends.'''
    testcase.addCleanup(_open_gate().stop)


def unfrozen_module():
    '''For a setUpModule: the gate reads not-frozen until the module's tests end.'''
    unittest.addModuleCleanup(_open_gate().stop)
