"""Guard: a test run cannot read or write the live settings and state under the real home folder.

Importing this module gives the whole test process an empty temporary HOME, drops the variables that name a live settings or state file,
and refuses connections to the live dashboard (test_no_live_service). Every test module that imports Cletus code imports this before any
project module (the last test below holds them to it); the name sorts first, so `unittest discover` loads it before the other modules.

Why: tests/test_cletus_member_branch.py appended a line to the real voice file, the one Cletus reads on every reply, on every run.
"""
import ast
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_no_live_service  # noqa: F401 -- the socket guard

LIVE_PATH_VARIABLES = (
    'AGENT_MANAGER_CORE_DASHBOARD_URL', 'CHAT_HANDLER_STATE', 'CHAT_PROFILE_GUARD_CONFIG', 'CHAT_WIKILINK_CONFIG', 'CLETUS_DISCORD_CONFIG',
    'CLETUS_FREEZE_CONFIG', 'CLETUS_OUTGOING_DENYLIST', 'XDG_CONFIG_HOME', 'XDG_STATE_HOME',
)

HOME = tempfile.mkdtemp(prefix='cletus-test-home-')
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
os.environ['HOME'] = HOME
for _name in LIVE_PATH_VARIABLES:
    os.environ.pop(_name, None)

ROOT = Path(__file__).resolve().parent
GUARD = 'test_000_sandbox_home'


def _child(code_or_args, home):
    """Run python in the repo root with `home` as HOME. The dashboard URL is a closed port, so even without the guard nothing is filed."""
    env = dict(os.environ, HOME=home, AGENT_MANAGER_CORE_DASHBOARD_URL='http://127.0.0.1:9', PYTHONDONTWRITEBYTECODE='1')
    return subprocess.run([sys.executable, *code_or_args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)


def _imports(path):
    """(line, module name) of every import in the file, at any depth."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            found += [(node.lineno, a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            found += [(node.lineno, f'{node.module}.{a.name}') for a in node.names]
    return sorted(found)


def _is_local(name):
    top = name.split('.')[0]
    return any((folder / f'{top}.py').is_file() or (folder / top).is_dir() for folder in (ROOT, ROOT / 'tests'))


def _is_cletus(name):
    return any(part.startswith(('cletus', 'test_cletus')) or part in ('discord_gateway', 'outgoing_filter') for part in name.split('.'))


class SandboxHomeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name

    def test_the_member_branch_tests_leave_nothing_in_the_home_folder(self):
        done = _child(['-m', 'unittest', 'tests.test_cletus_member_branch'], self.home)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home, '.config', 'cletus-discord', 'voice.md')))
        self.assertEqual([str(p) for p in Path(self.home).rglob('*') if p.is_file()], [])

    def test_importing_the_guard_moves_home_and_drops_the_live_path_variables(self):
        set_all = f'import os\nfor n in {LIVE_PATH_VARIABLES!r}: os.environ[n] = os.environ["HOME"]\n'
        look = (f'import {GUARD}\nprint(os.path.expanduser("~") != {self.home!r}, '
                f'[n for n in {GUARD}.LIVE_PATH_VARIABLES if n in os.environ])')
        done = _child(['-c', set_all + look], self.home)
        self.assertEqual(done.stdout.strip(), 'True []', done.stderr)

    def test_a_missing_voice_file_cannot_file_a_task_on_the_live_dashboard(self):
        # The hook stops a real connection to the dashboard should the guard ever stop doing so, so this test cannot file a task itself.
        hook = ('import sys\ndef stop(event, args):\n    if event == "socket.connect" and args[1][1] == 7420: raise RuntimeError("no guard")\n'
                'sys.addaudithook(stop)\n')
        code = f'{hook}import {GUARD}, cletus_voice\ncletus_voice.file_gap()'
        done = _child(['-c', code], self.home)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('LiveServiceReached', done.stderr)

    def test_every_test_module_that_imports_cletus_code_imports_the_guard_first(self):
        bad, checked = [], 0
        for path in sorted([*ROOT.glob('test*.py'), *ROOT.glob('tests/test*.py')]):
            imports = _imports(path)
            if path.stem == GUARD or not any(_is_cletus(name) for _line, name in imports):
                continue
            checked += 1
            local = [name for _line, name in imports if _is_local(name)]
            if local[0] != GUARD:
                bad.append(f'{path.relative_to(ROOT)}: import {GUARD} before {local[0]}')
        self.assertEqual(bad, [])
        self.assertGreater(checked, 25)


if __name__ == '__main__':
    unittest.main()
