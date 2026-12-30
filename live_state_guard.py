'''A test run, or a process a test run started, may not use the live state folders under the real home.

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
            if os.sep + '.venv' + os.sep not in os.path.realpath(path):  # a library's own test_*.py is not a test run
                return True
    return False


def _is_test_command(argv, cwd):
    '''True when this command line is a Python test run: -m unittest, -m pytest, pytest itself, or a test_*.py file of this repo.'''
    if not argv or not os.path.basename(argv[0]).startswith(('python', 'pytest')):
        return False
    if any(os.path.basename(a) == 'pytest' for a in argv[:2]):
        return True
    for i, arg in enumerate(argv[1:], 1):
        if arg == '-m':
            return argv[i + 1:i + 2] in (['unittest'], ['pytest'])
        if arg == '-c':
            return False
        if not arg.startswith('-'):
            return os.path.basename(arg).startswith('test_') and os.path.realpath(os.path.join(cwd, arg)).startswith(_ROOT)
    return False


def _parent_runs_tests():
    '''True when a process above this one is a test run. A test's child loads no test module and may have an empty environment.'''
    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            return False
        try:
            with open(f'/proc/{pid}/cmdline', 'rb') as handle:
                argv = [a.decode('utf-8', 'replace') for a in handle.read().split(b'\0') if a]
            if _is_test_command(argv, os.readlink(f'/proc/{pid}/cwd')):
                return True
            with open(f'/proc/{pid}/stat', 'rb') as handle:
                pid = int(handle.read().rsplit(b')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
    return False


def refuse_live(folder):
    '''Return folder, or raise when a test run is about to use a folder in the real ~/.local/state.'''
    if _under_test(sys.modules) or _parent_runs_tests():
        live = os.path.realpath(os.path.join(pwd.getpwuid(os.getuid()).pw_dir, '.local', 'state'))
        if (os.path.realpath(folder) + os.sep).startswith(live + os.sep):
            raise RuntimeError(f'a test run may not use the live state folder {folder}: give it a scratch folder')
    return folder
