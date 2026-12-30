'''A process that has loaded a test module of this repo may not use the live state folders under the real home.

Why: on 2026-12-30 a test that emptied os.environ lost its scratch HOME, `~` fell back to the account's home, and a test request
reached the live Discord request list. The import guard (test_000_sandbox_home) protects only a run that loads it first, and only
while the environment stays as it set it. This check is made where the folder is used, and reads the home from the account
database, so no way of starting a test and no change to the environment gets around it.
'''
import os
import pwd
import sys

_ROOT = os.path.dirname(os.path.realpath(__file__)) + os.sep


def _under_test(modules):
    '''True when a test_*.py file of this repo is loaded, under any module name (a script run directly is __main__).'''
    for module in list(modules.values()):
        path = getattr(module, '__file__', None)
        if isinstance(path, str) and os.path.basename(path).startswith('test_') and os.path.realpath(path).startswith(_ROOT):
            return True
    return False


def refuse_live(folder):
    '''Return folder, or raise when a test run is about to use a folder in the real ~/.local/state.'''
    if _under_test(sys.modules):
        live = os.path.realpath(os.path.join(pwd.getpwuid(os.getuid()).pw_dir, '.local', 'state'))
        if (os.path.realpath(folder) + os.sep).startswith(live + os.sep):
            raise RuntimeError(f'a test run may not use the live state folder {folder}: give it a scratch folder')
    return folder
