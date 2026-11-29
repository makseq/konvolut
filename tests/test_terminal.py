"""The embedded terminal: topic sessions in tmux (against a real tmux on a socket of the test, skipped
without tmux), the access check of `konvolut term-attach`, its settings, the ttyd command line and
what `konvolut start` says when a program is missing. Nothing here runs ttyd or a browser."""
import json
import os
import shutil
import stat
import subprocess
import sys
import time

import pytest

from konvolut import desktop, terminal
from konvolut.config import TERMINAL_OPTIONS, Instance
from konvolut.errors import KonvolutError
from konvolut.server import App
from konvolut.terminal import KittyTerminal, TmuxTerminal

from conftest import EXE, Server, clean_env
from test_server import wait_for

TMUX = shutil.which('tmux')
needs_tmux = pytest.mark.skipif(not TMUX, reason='tmux is not installed')


def configure(home, **cfg):
    path = os.path.join(home, 'config.json')
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    data.update(cfg)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


@pytest.fixture
def tmux(tmp_path):
    """A tmux server of this test only (a socket in the test folder), with no wait for a page."""
    conf = tmp_path / 'tmux.conf'
    conf.write_text('set -g status off\n')
    t = TmuxTerminal(TMUX or 'tmux', str(tmp_path / 'tmux.sock'), str(conf), attach_wait=0)
    yield t
    t.kill_server()


def names(t):
    return [x['topic'] for x in t.tabs(fresh=True)]


# ---------- TmuxTerminal ----------

@needs_tmux
def test_no_tmux_server_is_no_sessions_not_no_terminal(tmux):
    # tmux exits with its last session: no server must still let the first session start
    assert tmux.tabs(fresh=True) == [] and tmux.kill_server() is False


def test_a_missing_tmux_program_is_no_terminal(tmp_path):
    t = TmuxTerminal(str(tmp_path / 'no-tmux'), str(tmp_path / 's'), str(tmp_path / 'c'))
    assert t.tabs(fresh=True) is None
    ok, err = t.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {}, ['true'], False)
    assert ok is False and err


@needs_tmux
def test_open_list_switch_and_session_end(tmux, tmp_path):
    work = tmp_path / 'work'
    work.mkdir()
    out = tmp_path / 'out.txt'
    script = 'printf "%s|%s|%s" "$TOPIC_ID" "$TOPIC_TITLE" "$PWD" > ' + str(out) + '; sleep 30'
    env = {'TOPIC_ID': 'garden', 'TOPIC_TITLE': 'Garden and beds;'}   # a trailing ";" must not end the tmux command
    assert tmux.open_tab('garden', 'Garden', 'Garden', str(work), env, ['sh', '-c', script], False) == (True, '')
    assert wait_for(lambda: out.exists() and out.read_text())
    assert out.read_text() == 'garden|Garden and beds;|%s' % work      # environment and folder reach the command
    assert tmux.tabs(fresh=True) == [{'index': 1, 'id': 'garden', 'topic': 'garden', 'active': True}]
    # opened in the background: the page keeps showing garden
    assert tmux.open_tab('kitchen', 'Kitchen', 'Kitchen', str(work), {}, ['sleep', '30'], True)[0]
    assert {x['topic']: x['active'] for x in tmux.tabs(fresh=True)} == {'garden': True, 'kitchen': False}
    assert tmux.switch_to({'index': 2, 'id': 'kitchen', 'topic': 'kitchen', 'active': False}) == (True, '')
    assert {x['topic']: x['active'] for x in tmux.tabs(fresh=True)} == {'garden': False, 'kitchen': True}
    assert tmux.open_tab('garden', 'Garden', 'Garden', str(work), {}, ['sleep', '30'], False)[0] is False
    # session names match exactly: no prefix, nothing malformed
    assert tmux.has_session('garden') and not tmux.has_session('gard') and not tmux.has_session('Garden;x')
    # the command ends: its session and its tab are gone, as a closed kitty tab
    assert tmux.open_tab('attic', 'Attic', 'Attic', str(work), {}, ['sh', '-c', 'sleep 0.3'], True)[0]
    assert 'attic' in names(tmux)
    assert wait_for(lambda: 'attic' not in names(tmux))
    assert tmux.kill_server() is True and tmux.tabs(fresh=True) == []


@needs_tmux
def test_a_new_session_waits_for_the_page(tmp_path):
    """The command starts once a client is attached or after attach_wait, so it can start at its frame's size."""
    conf = tmp_path / 'tmux.conf'
    conf.write_text('')
    t = TmuxTerminal(TMUX, str(tmp_path / 'tmux.sock'), str(conf), attach_wait=1.5)
    out = tmp_path / 'started'
    try:
        assert t.open_tab('shed', 'Shed', 'Shed', str(tmp_path), {}, ['sh', '-c', 'touch %s; sleep 30' % out], False)[0]
        time.sleep(0.4)
        assert not out.exists()
        assert wait_for(out.exists, timeout=5)
    finally:
        t.kill_server()


@needs_tmux
def test_the_generated_tmux_configuration_binds_the_keys(inst, tmp_path):
    conf = tmp_path / 'tmux.conf'
    conf.write_text(desktop.tmux_conf_text(inst))
    t = TmuxTerminal(TMUX, str(tmp_path / 'tmux.sock'), str(conf), attach_wait=0)
    try:
        assert t.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {}, ['sleep', '30'], False)[0]
        keys = t.run('list-keys', '-T', 'root')[1]
        for key, cmd in desktop.TMUX_KEYS:
            line = next((x for x in keys.splitlines() if (' %s ' % key) in x), '')
            assert 'run-shell -b' in line and cmd in line and inst.home in line, key
        assert t.run('show-options', '-g', 'status')[1].strip() == 'status off'
        # no prefix key: its commands would make windows or switch the frame to another topic's session
        assert t.run('show-options', '-g', 'prefix')[1].strip() == 'prefix None'
        assert t.run('show-options', '-g', 'prefix2')[1].strip() == 'prefix2 None'
    finally:
        t.kill_server()


def test_tmux_quoting():
    assert desktop.tmux_quote('a "b" $HOME \\ #{x}') == '"a \\"b\\" \\$HOME \\\\ ##{x}"'


def stub_program(folder, name, body='exit 0'):
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text('#!/bin/sh\n%s\n' % body)
    path.chmod(0o755)
    return path


def test_the_clipboard_program_follows_the_desktop(tmp_path, monkeypatch):
    """Text selected with the mouse leaves tmux through the desktop's clipboard program."""
    monkeypatch.setattr(sys, 'platform', 'linux')
    progs = tmp_path / 'bin'
    for name in ('xclip', 'xsel', 'wl-copy', 'pbcopy'):
        stub_program(progs, name)
    x11 = {'PATH': str(progs), 'DISPLAY': ':0'}
    assert desktop.clipboard_command(x11) == '%s -selection clipboard -in >/dev/null 2>&1' % (progs / 'xclip')
    assert desktop.clipboard_command(dict(x11, WAYLAND_DISPLAY='wayland-0')) == '%s >/dev/null 2>&1' % (progs / 'wl-copy')
    (progs / 'xclip').unlink()
    assert desktop.clipboard_command(x11) == '%s --clipboard --input >/dev/null 2>&1' % (progs / 'xsel')
    assert desktop.clipboard_command({'PATH': str(progs)}) is None                      # no desktop to copy to
    assert desktop.clipboard_command({'PATH': str(tmp_path), 'DISPLAY': ':0'}) is None    # no program for it
    monkeypatch.setattr(sys, 'platform', 'darwin')
    assert desktop.clipboard_command({'PATH': str(progs)}) == '%s >/dev/null 2>&1' % (progs / 'pbcopy')


@needs_tmux
def test_a_mouse_selection_goes_to_the_clipboard_program(inst, tmp_path, monkeypatch):
    """The generated configuration: what the mouse selected in a topic's terminal is piped to the clipboard
    program when the selection ends, and the right button opens no tmux menu (the browser shows its own)."""
    monkeypatch.setattr(sys, 'platform', 'linux')
    copied = tmp_path / 'copied.txt'
    progs = tmp_path / 'my "bin" $x #1'                 # a path the configuration has to quote
    stub_program(progs, 'xclip', 'cat > "%s"' % copied)
    conf = tmp_path / 'tmux.conf'
    conf.write_text(desktop.tmux_conf_text(inst, {'PATH': str(progs), 'DISPLAY': ':0'}))
    t = TmuxTerminal(TMUX, str(tmp_path / 'tmux.sock'), str(conf), attach_wait=0)
    try:
        assert t.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {},
                          ['sh', '-c', 'echo "beds and soil"; sleep 30'], False)[0]
        assert wait_for(lambda: 'beds and soil' in t.run('capture-pane', '-p', '-t', '=garden:')[1])
        # releasing the button after a drag, a double and a triple click all end in this command
        assert 'copy-pipe-and-cancel' in t.run('list-keys', '-T', 'copy-mode', 'MouseDragEnd1Pane')[1]
        for step in (['copy-mode'], ['send-keys', '-X', 'history-top'], ['send-keys', '-X', 'select-line'],
                     ['send-keys', '-X', 'copy-pipe-and-cancel']):
            assert t.run(step[0], '-t', '=garden:', *step[1:])[0], step
        assert wait_for(lambda: copied.exists() and copied.read_text().strip() == 'beds and soil')
        assert 'MouseDown3Pane' not in t.run('list-keys', '-T', 'root')[1]
    finally:
        t.kill_server()


def test_no_clipboard_program_no_copy_command(inst):
    assert 'copy-command' not in desktop.tmux_conf_text(inst, {'PATH': '/nonexistent', 'DISPLAY': ':0'})


# ---------- konvolut term-attach: the access check ----------

def attach(home, *args):
    p = subprocess.run([sys.executable, EXE, 'term-attach'] + list(args), capture_output=True, text=True, timeout=30,
                       env=clean_env(home))
    return p.returncode, p.stdout + p.stderr


def test_attach_refuses_without_the_token(inst, home):
    os.makedirs(inst.run_dir, exist_ok=True)
    code, out = attach(home, 'garden', 'anything')                 # no token yet: nothing gets in
    assert code == 1 and out.startswith('Refused')
    token = terminal.make_token(inst.token_path)
    assert stat.S_IMODE(os.stat(inst.token_path).st_mode) == 0o600 and terminal.read_token(inst.token_path) == token
    for args in (('garden', 'x' + token), ('garden', token[:-1]), ('garden',), ()):
        code, out = attach(home, *args)
        assert code == 1 and out.startswith('Refused') and token not in out, args
    code, out = attach(home, 'Garden;ls', token)
    assert code == 1 and out.strip() == 'Topic (invalid name) has no open session.'
    code, out = attach(home, 'pond', token)
    assert code == 1 and out.strip() == 'Topic pond has no open session.'


def test_attach_joins_exactly_that_session(inst, monkeypatch):
    os.makedirs(inst.run_dir, exist_ok=True)
    token = terminal.make_token(inst.token_path)
    monkeypatch.setattr(TmuxTerminal, 'has_session', lambda self, tid: tid == 'garden')
    monkeypatch.setenv('TMUX', '/elsewhere,1,0')
    calls = []
    monkeypatch.setattr(os, 'execvpe', lambda prog, argv, env: calls.append((prog, argv, env)))
    assert terminal.attach(inst, ['garden', token]) is None
    prog, argv, env = calls[0]
    assert prog == inst.tmux and argv == [inst.tmux, '-S', inst.tmux_sock, '-f', inst.tmux_conf, 'attach-session',
                                          '-t', '=garden']
    assert 'TMUX' not in env
    assert terminal.attach(inst, ['kitchen', token]) == 1 and len(calls) == 1


# ---------- settings ----------

def test_terminal_settings(home):
    inst = Instance(home, env=clean_env(home))
    assert (inst.terminal_kind, inst.terminal_port, inst.terminal_options) == ('embedded', 8766, TERMINAL_OPTIONS)
    assert inst.tmux_sock == os.path.join(inst.run_dir, 'tmux.sock')
    configure(home, terminal='kitty', port=9000, terminal_options={'fontSize': 18, 'cursorBlink': True})
    inst = Instance(home, env=clean_env(home))
    assert (inst.terminal_kind, inst.terminal_port) == ('kitty', 9001)
    assert inst.terminal_options == dict(TERMINAL_OPTIONS, fontSize=18, cursorBlink=True)
    configure(home, terminal_port=9100)
    inst = Instance(home, env=clean_env(home, KONVOLUT_TERMINAL='embedded', KONVOLUT_TERMINAL_PORT='9200'))
    assert (inst.terminal_kind, inst.terminal_port) == ('embedded', 9200)
    assert Instance(home, env=clean_env(home)).terminal_port == 9100
    with pytest.raises(KonvolutError, match='Unknown terminal "tty"'):
        Instance(home, env=clean_env(home, KONVOLUT_TERMINAL='tty'))
    configure(home, terminal_options=['fontSize'])
    with pytest.raises(KonvolutError, match='must be an object'):
        Instance(home, env=clean_env(home))


def test_the_app_takes_the_terminal_of_the_settings(home):
    assert isinstance(App(Instance(home, env=clean_env(home))).terminal, TmuxTerminal)
    assert isinstance(App(Instance(home, env=clean_env(home, KONVOLUT_TERMINAL='kitty'))).terminal, KittyTerminal)


def test_state_tells_the_page_about_the_terminal(home, inst):
    s = Server(inst, None)
    try:
        assert s.get('/api/state')[1]['term'] == {'kind': 'embedded', 'port': inst.terminal_port, 'token': None}
        os.makedirs(inst.run_dir, exist_ok=True)
        token = terminal.make_token(inst.token_path)          # written by `konvolut start` with ttyd
        assert s.get('/api/state')[1]['term']['token'] == token
        assert s.post('/api/ui', {'action': 'focus_map'})[1]['ok'] is True
        assert s.get('/api/state')[1]['ui']['action'] == 'focus_map'
    finally:
        s.close()
    s = Server(Instance(home, env=clean_env(home, KONVOLUT_TERMINAL='kitty')), None)
    try:
        assert s.get('/api/state')[1]['term'] == {'kind': 'kitty'}
    finally:
        s.close()


# ---------- what konvolut start runs or says ----------

def test_ttyd_command_line(inst):
    argv = desktop.ttyd_argv(inst)
    assert argv[:8] == [inst.ttyd, '-W', '-O', '-a', '-i', '127.0.0.1', '-p', str(inst.terminal_port)]
    opts = [argv[i + 1] for i, a in enumerate(argv) if a == '-t']
    assert 'fontSize=15' in opts and 'disableLeaveAlert=true' in opts and 'scrollback=20000' in opts
    assert any(o.startswith('fontFamily=') and 'monospace' in o for o in opts)
    # ttyd takes option-like words anywhere as its own: the command it runs has none
    command = argv[8 + 2 * len(opts):]
    assert command == [sys.executable, inst.executable, 'term-attach']
    assert not any(a.startswith('-') for a in command)


def test_start_says_what_is_missing(home, capsys):
    configure(home, tmux='/nonexistent/tmux', ttyd='/nonexistent/ttyd')
    inst = Instance(home, env=clean_env(home))
    assert desktop.start(inst) == 1
    out = capsys.readouterr().out
    assert 'Not found: tmux (/nonexistent/tmux), ttyd (/nonexistent/ttyd).' in out
    assert 'apt install tmux' in out and 'brew install ttyd' in out and 'github.com/tsl0922/ttyd/releases' in out
    assert '"terminal": "kitty"' in out and inst.config_path in out
    assert not os.path.exists(inst.run_dir)                        # nothing was started


def test_start_refuses_while_the_other_terminal_runs(home, capsys):
    # its sessions would run a second time, next to those of the new terminal
    configure(home, tmux='/bin/true', ttyd='/bin/true')
    for kind, other in (('embedded', 'kitty'), ('kitty', 'ttyd')):
        inst = Instance(home, env=clean_env(home, KONVOLUT_TERMINAL=kind))
        os.makedirs(inst.run_dir, exist_ok=True)
        desktop.write_pid(inst, other, os.getpid())          # a live process stands for it
        try:
            assert desktop.start(inst) == 1
        finally:
            os.remove(desktop.pid_path(inst, other))
        out = capsys.readouterr().out
        assert 'running with the other terminal' in out and 'konvolut stop' in out, kind
        assert not os.path.exists(desktop.pid_path(inst, 'server'))   # nothing was started


def test_start_refuses_a_terminal_port_in_use(home, capsys):
    import socket
    configure(home, tmux='/bin/true', ttyd='/bin/true')
    s = socket.socket()
    try:
        s.bind(('127.0.0.1', 0))
        s.listen(1)
        port = s.getsockname()[1]
        inst = Instance(home, env=clean_env(home, KONVOLUT_TERMINAL_PORT=str(port)))
        assert desktop.start(inst) == 1
    finally:
        s.close()
    out = capsys.readouterr().out
    assert 'Port %d of the terminal is in use' % port in out and '"terminal_port"' in out
    assert not os.path.exists(desktop.pid_path(inst, 'server'))       # nothing was started


def test_clean_env_drops_an_outer_tmux():
    env = desktop.clean_env({'PATH': '/bin', 'TMUX': '/x,1,0', 'TMUX_PANE': '%1', 'CLAUDECODE': '1'})
    assert env == {'PATH': '/bin'}
