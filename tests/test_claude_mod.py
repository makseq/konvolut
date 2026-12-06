"""The Claude Code mod that lists the map's topics when "#" is typed in a session's prompt box
(src/konvolut/claude_mod): every session is started with it, from a copy in the map's run folder. With the claude
program on PATH, `claude plugin validate` and `claude plugin test` check the mod itself (they run Claude Code's
engine on the mod's own files and tests: no session, no model); without it they are skipped."""
import os
import shutil
import subprocess

import pytest

from konvolut import claude
from konvolut.state import MapState

MOD = claude.MOD_DIR


def source(rel):
    with open(os.path.join(MOD, rel), encoding='utf-8') as f:
        return f.read()


def test_every_session_is_started_with_the_mod(inst):
    t = MapState(inst).topics()['garden']
    argv, _ = claude.topic_command(inst, t)
    i = argv.index('--plugin-dir')
    assert argv[i + 1] == inst.claude_mod_dir == os.path.join(inst.run_dir, 'claude-mod')
    for rel in claude.MOD_FILES:
        with open(os.path.join(inst.claude_mod_dir, rel), encoding='utf-8') as f:
            assert f.read() == source(rel), rel
    assert sorted(os.listdir(os.path.join(inst.claude_mod_dir, 'hooks'))) == ['hooks.json', 'register.ts',
                                                                           'times.ts']   # no test files
    # a resumed session too
    os.makedirs(inst.session_dir(), exist_ok=True)
    open(os.path.join(inst.session_dir(), t['session'] + '.jsonl'), 'w').close()
    cmd = claude.claude_command(inst, t, 'S', 'G')
    assert cmd[1:3] == ['--resume', t['session']] and cmd[cmd.index('--plugin-dir') + 1] == inst.claude_mod_dir


def test_the_mod_is_written_only_when_it_changed(inst):
    # every running session watches the folder and reloads the mod at a change
    t = MapState(inst).topics()['garden']
    claude.write_session_files(inst, t)
    path = os.path.join(inst.claude_mod_dir, 'hooks', 'register.ts')
    types = os.path.join(inst.claude_mod_dir, '.claude-plugin', 'types', 'claude-code', 'index.d.ts')
    os.makedirs(os.path.dirname(types))
    with open(types, 'w') as f:
        f.write('// what a session writes there itself\n')
    before = os.stat(path)
    claude.write_session_files(inst, MapState(inst).topics()['kitchen'])
    after = os.stat(path)
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    with open(path, 'w') as f:
        f.write('// an older version\n')
    claude.write_session_files(inst, t)
    with open(path, encoding='utf-8') as f:
        assert f.read() == source(os.path.join('hooks', 'register.ts'))
    with open(types) as f:
        assert f.read() == '// what a session writes there itself\n'


def claude_env():
    return {k: v for k, v in os.environ.items() if not k.startswith(('KONVOLUT_', 'TOPIC_', 'CLAUDE'))}


@pytest.mark.skipif(shutil.which('claude') is None, reason='claude is not installed, so the mod is not checked')
def test_the_mod_passes_claude_plugin_validate():
    p = subprocess.run(['claude', 'plugin', 'validate', MOD], capture_output=True, text=True, env=claude_env(),
                       stdin=subprocess.DEVNULL, timeout=120)
    out = p.stdout + p.stderr
    assert p.returncode == 0 and 'Validation passed' in out, out
    assert 'error TS' not in out, out                           # a type error is only a warning there
    assert 'prompt.autocomplete' in out and 'KONVOLUT_HOME, TOPIC_ID' in out, out
    assert 'ui.render' in out and '$.session.info' in out, out    # the time above each message (times.ts)


@pytest.mark.skipif(shutil.which('claude') is None, reason='claude is not installed, so the mod\'s tests do not run')
def test_the_mod_passes_its_own_tests():
    p = subprocess.run(['claude', 'plugin', 'test', MOD], capture_output=True, text=True, env=claude_env(),
                       stdin=subprocess.DEVNULL, timeout=120)
    out = p.stdout + p.stderr
    assert p.returncode == 0 and ' 0 fail' in out, out
    assert not os.path.exists(os.path.join(MOD, '.claude-plugin', 'types')), 'the checks wrote into the repository'
