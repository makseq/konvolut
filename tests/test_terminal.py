"""The embedded terminal: topic sessions in tmux (against a real tmux on a socket of the test, skipped
without tmux), the access check of `konvolut term-attach`, its settings, the ttyd command line and
what `konvolut start` says when a program is missing. Nothing here runs ttyd or a browser."""
import fcntl
import json
import os
import select
import shutil
import stat
import struct
import subprocess
import sys
import termios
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
def test_sessions_are_listed_in_the_order_they_were_opened(tmux, tmp_path):
    """tmux lists its sessions by name; the map lists them as they were opened (the page's tabs above the
    terminal), also when several start within one second, after the map server restarts and when a session
    is closed and opened again (it goes to the end)."""
    for tid in ('shed', 'kitchen', 'garden'):                   # reverse alphabetical, all within a second
        assert tmux.open_tab(tid, tid, tid, str(tmp_path), {}, ['sleep', '30'], True)[0]
    assert names(tmux) == ['shed', 'kitchen', 'garden']
    assert [x['index'] for x in tmux.tabs(fresh=True)] == [1, 2, 3]
    again = TmuxTerminal(tmux.tmux, tmux.sock, tmux.conf, attach_wait=0)   # the map server started again
    assert names(again) == ['shed', 'kitchen', 'garden']
    assert tmux.run('kill-session', '-t', '=kitchen')[0]
    assert names(tmux) == ['shed', 'garden']
    assert tmux.open_tab('kitchen', 'kitchen', 'kitchen', str(tmp_path), {}, ['sleep', '30'], True)[0]
    assert names(tmux) == ['shed', 'garden', 'kitchen']
    assert tmux.open_tab('attic', 'attic', 'attic', str(tmp_path), {}, ['sleep', '30'], True)[0]
    assert names(again) == ['shed', 'garden', 'kitchen', 'attic']


@needs_tmux
def test_close_tab_ends_the_session_and_waits_for_its_programs(tmux, tmp_path):
    """A deleted topic's session: tmux closes it, and close_tab returns once the pane's shell and the program under it
    have exited (as claude.topic_command runs Claude Code under a shell), even one that takes a moment on SIGHUP."""
    pidfile = tmp_path / 'pid'
    child = "trap 'sleep 0.4; exit 0' HUP; echo $$ > %s; while :; do sleep 0.05; done" % pidfile
    assert tmux.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {}, ['bash', '-c', 'bash -c "$0"; true', child],
                         False)[0]
    assert tmux.open_tab('shed', 'Shed', 'Shed', str(tmp_path), {}, ['sleep', '30'], True)[0]
    assert wait_for(lambda: pidfile.exists() and pidfile.read_text().strip())
    pid = int(pidfile.read_text())
    started = time.monotonic()
    assert tmux.close_tab('garden') is True
    assert time.monotonic() - started >= 0.3                         # it waited for the program's own exit
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert names(tmux) == ['shed'] and tmux.active is None
    assert tmux.close_tab('garden') is True                          # no session: nothing to end
    assert tmux.close_tab('Garden;x') is True and names(tmux) == ['shed']


@needs_tmux
def test_close_tab_gives_up_on_a_program_that_does_not_exit(tmux, tmp_path):
    """A program that ignores SIGHUP outlives the wait: close_tab says so, and the map keeps the session's files."""
    pidfile = tmp_path / 'pid'
    child = "trap '' HUP TERM; echo $$ > %s; while :; do sleep 0.05; done" % pidfile
    assert tmux.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {}, ['bash', '-c', 'bash -c "$0"; true', child],
                         False)[0]
    assert wait_for(lambda: pidfile.exists() and pidfile.read_text().strip())
    pid = int(pidfile.read_text())
    try:
        assert tmux.close_tab('garden', wait=0.3) is False
    finally:
        os.kill(pid, 9)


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


# ---------- requests typed into a session ----------

FAKE_CLAUDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'fake_claude.py')
NBSP, RULE = '\u00a0', '\u2500' * 40
DIM, UNDIM = '\x1b[2m', '\x1b[22m'


def screen(*box, above=('❯ fix the tests', '', '⏺ Done.'), top=RULE):
    """A capture-pane -e text: some transcript, then Claude Code's input box with these rows (none: no box)."""
    rows = list(above)
    if box:
        rows += [top, '❯' + NBSP + box[0]] + ['  ' + r for r in box[1:]] + [RULE, '  ? for shortcuts']
    return '\n'.join(rows) + '\n'


def scrolled(*rows):
    """The box of a text taller than it: the upper rule says how many rows are above, the prompt row is gone."""
    return '\n'.join(['⏺ Done.', '─' * 3 + ' ↑ 3 more ' + '─' * 50 + ' Garden ─']
                     + ['  ' + r for r in rows] + [RULE, '  ? for shortcuts']) + '\n'


def test_the_input_box_is_found_in_the_pane_text():
    ib = terminal.input_box
    assert ib(screen(DIM + 'Try "edit <filepath> to..."' + UNDIM)) == ('Try "edit <filepath> to..."', '', False)
    assert ib(screen('half typed draft')) == ('half typed draft', 'half typed draft', False)
    assert ib(screen('first line', 'second line')) == ('first line\nsecond line', 'first line\nsecond line', False)
    assert ib(screen('  indented', '  code')) == ('indented\n  code', 'indented\n  code', False)
    # busy: the grey prompt sign (a colour, not dim) and the dim placeholder; "38;5;2" is a colour, not dim
    busy = screen(DIM + 'Press up to edit queued messages' + '\x1b[0m')
    assert ib(busy.replace('❯' + NBSP, '\x1b[38;5;246m❯\x1b[39m' + NBSP)) == (
        'Press up to edit queued messages', '', False)
    assert ib(screen('\x1b[38;5;2mgreen words\x1b[39m and plain')) == ('green words and plain',
                                                                        'green words and plain', False)
    assert ib(screen('\x1b[1;2;38;2;10;20;30mdim\x1b[0m bright')) == ('dim bright', 'bright', False)
    # the upper rule may carry the session's name; a text taller than the box shows its end
    named = '\x1b[38;5;244m' + '─' * 60 + ' Garden ─\x1b[39m'
    assert ib(screen('words', top=named)) == ('words', 'words', False)
    assert ib(scrolled('the end of a', 'long request.')) == ('the end of a\nlong request.',
                                                            'the end of a\nlong request.', True)
    # a permission dialog and a question: the prompt sign with a normal space, no box
    assert ib('\n'.join(['Bash command', '  touch x', 'Do you want to proceed?', '❯ 1. Yes', '  2. No', ''])) \
        is None
    assert ib(screen(above=('Which colour?', RULE, '❯ 1. Green', '  2. Blue'))) is None
    # an old message in the transcript, drawn as the box is: the box below it counts
    old = (RULE, '❯' + NBSP + 'an old message', RULE, '')
    assert ib(screen('new words', above=old)) == ('new words', 'new words', False)
    assert ib('\n'.join([RULE, '❯' + NBSP + 'no closing rule', '  more'])) is None    # cut off: not the box
    assert ib(screen('') + '\n\n') == ('', '', False)
    assert ib('') is None


class Scripted(TmuxTerminal):
    """A TmuxTerminal whose tmux answers from a script: the captures in order (the last one stays), and one
    command that fails, the nth time it is run."""

    def __init__(self, *captures, fail=None, nth=1):
        super().__init__('tmux', 'sock', 'conf', attach_wait=0)
        self.captures = list(captures)
        self.fail, self.nth = fail, nth
        self.calls = []
        self.runs = []

    def run(self, *args, timeout=5, input=None):
        self.calls.append('Enter' if args[:1] == ('send-keys',) else args[0])
        self.runs.append(args[0])
        if args[0] == self.fail and self.runs.count(args[0]) == self.nth:
            return False, '', 'no server running on sock'
        if args[0] == 'capture-pane':
            return True, self.captures.pop(0) if len(self.captures) > 1 else self.captures[0], ''
        return True, '', ''


REQUEST = 'Konvolut request: check debt [4] of this topic ("Fix the door."; read its full text in the card first).'


def test_enter_is_pressed_only_on_a_box_that_holds_the_request(monkeypatch):
    monkeypatch.setattr(terminal.time, 'sleep', lambda s: None)
    empty = screen(DIM + 'Try "fix the tests"' + UNDIM)
    holds = screen(REQUEST)
    t = Scripted(empty, empty, holds, empty)
    assert t.send_request('garden', REQUEST) == ('sent', '')
    assert t.calls == ['capture-pane', 'capture-pane', 'copy-mode', 'load-buffer', 'paste-buffer', 'capture-pane',
                       'Enter', 'capture-pane']
    # wrapped in a narrow pane, its end in a box too short for it, or shown as Claude Code's placeholder of a long
    # paste: still the request
    wrapped = screen(REQUEST[:30], REQUEST[30:70], REQUEST[70:])
    for shown in (wrapped, scrolled(REQUEST[40:70], REQUEST[70:]), screen('[Pasted text #1 +3 lines]'),
                  screen('[Pasted text #2]')):
        assert Scripted(empty, empty, shown, empty).send_request('garden', REQUEST) == ('sent', ''), shown
    # the box after the paste holds more than the request, or a dialog opened: no Enter at all
    for after, why in ((screen(REQUEST + ' and more'), terminal.OWNER_TYPED),
                       (screen('x' + REQUEST), terminal.OWNER_TYPED),
                       (screen(REQUEST[40:]), terminal.OWNER_TYPED),
                       (scrolled(REQUEST[40:70], REQUEST[70:] + 'x'), terminal.OWNER_TYPED),
                       (scrolled(REQUEST[40:70]), terminal.OWNER_TYPED),
                       (screen('[Pasted text #1] and more'), terminal.OWNER_TYPED),
                       (screen(), terminal.DIALOG_OPENED)):
        t = Scripted(empty, empty, after)
        assert t.send_request('garden', REQUEST) == ('failed', why) and 'Enter' not in t.calls
    # the first Enter was lost: a second one, again only after a look; never a third
    t = Scripted(empty, empty, holds, holds, empty)
    assert t.send_request('garden', REQUEST) == ('sent', '') and t.calls.count('Enter') == 2
    t = Scripted(empty, empty, holds)
    assert t.send_request('garden', REQUEST) == ('failed', terminal.STAYED) and t.calls.count('Enter') == 2
    assert t.calls[-3:] == ['capture-pane', 'Enter', 'capture-pane']
    # after an Enter only what the box showed right after the paste gets a second one: the same visible end of a
    # box too short for it, the same placeholder
    end = scrolled(REQUEST[40:70], REQUEST[70:])
    pasted = screen('[Pasted text #1]')
    for shown in (end, pasted):
        t = Scripted(empty, empty, shown, shown, empty)
        assert t.send_request('garden', REQUEST) == ('sent', '') and t.calls.count('Enter') == 2, shown
    # the first Enter was lost and the owner typed after it, or changed the request's end: it is still there; no more
    # Enter
    for shown, after in ((holds, screen(REQUEST + ' and my words')),
                         (holds, scrolled(REQUEST[40:70], REQUEST[70:] + ' and my words')),
                         (holds, screen(REQUEST[:-12] + ' tomorrow.')),
                         (end, scrolled(REQUEST[40:70], REQUEST[70:-2] + ')!')),
                         (pasted, screen('[Pasted text #1] and more'))):
        t = Scripted(empty, empty, shown, after)
        assert t.send_request('garden', REQUEST) == ('failed', terminal.STAYED_WITH_TYPED), after
        assert t.calls.count('Enter') == 1 and t.calls[-2:] == ['Enter', 'capture-pane'], after
    # the request went and the owner typed or pasted something new: sent, and his paste gets no Enter
    for shown, after in ((holds, screen('my next words')), (holds, screen('[Pasted text #2 +8 lines]')),
                         (pasted, screen('[Pasted text #2 +8 lines]'))):
        t = Scripted(empty, empty, shown, after)
        assert t.send_request('garden', REQUEST) == ('sent', '') and t.calls.count('Enter') == 1, after
    # held: no box, the owner's draft (also one that appears on the second look, and a box scrolled to the end of a
    # longer text whose rows shown are blank); nothing typed, and the owner's scrolling (copy mode) is left alone
    assert terminal.input_box(scrolled('', '')) == ('', '', True)
    for captures, why in (((screen(),), 'no_box'), ((screen('my draft'),), 'draft'), ((empty, screen()), 'no_box'),
                          ((empty, screen('my draft')), 'draft'), ((empty, scrolled('', '')), 'draft'),
                          ((scrolled('', ''), scrolled('', ''), scrolled(REQUEST[40:70], REQUEST[70:]), empty), 'draft')):
        t = Scripted(*captures)
        assert t.send_request('garden', REQUEST) == ('hold', why) and set(t.calls) == {'capture-pane'}


def test_a_failed_tmux_command_fails_the_request(monkeypatch):
    monkeypatch.setattr(terminal.time, 'sleep', lambda s: None)
    empty = screen(DIM + 'Try "fix the tests"' + UNDIM)
    for cmd in ('copy-mode', 'capture-pane', 'load-buffer', 'paste-buffer', 'send-keys'):
        t = Scripted(empty, empty, screen(REQUEST), empty, fail=cmd)
        assert t.send_request('garden', REQUEST) == ('failed', 'tmux did not take the request: no server running on '
                                                     'sock'), cmd
        assert t.calls.count('Enter') == (1 if cmd == 'send-keys' else 0), cmd
        assert ('delete-buffer' in t.calls) == (cmd == 'paste-buffer'), cmd      # a buffer not pasted is not left
    # a failure after the paste or after an Enter fails it too: the capture after the paste, after the first Enter,
    # the second Enter and the capture after it
    holds = screen(REQUEST)
    for cmd, nth, enters in (('capture-pane', 3, 0), ('capture-pane', 4, 1), ('send-keys', 2, 2),
                             ('capture-pane', 5, 2)):
        t = Scripted(empty, empty, holds, holds, empty, fail=cmd, nth=nth)
        assert t.send_request('garden', REQUEST) == ('failed', 'tmux did not take the request: no server running on '
                                                     'sock'), (cmd, nth)
        assert t.calls.count('Enter') == enters and t.runs.count(cmd) == nth, (cmd, nth)
    t = TmuxTerminal('/nonexistent/tmux', 'sock', 'conf')               # tmux cannot be run at all
    res, why = t.send_request('garden', REQUEST)
    assert res == 'failed' and why.startswith('tmux did not take the request: ')


@needs_tmux
def test_a_request_reaches_a_program_in_tmux(tmux, tmp_path):
    out, mode = tmp_path / 'out.jsonl', tmp_path / 'mode'
    pane = '=garden:'

    def box():
        return terminal.input_box(tmux.run('capture-pane', '-p', '-e', '-t', pane)[1])

    def events():
        return [json.loads(x) for x in out.read_text().splitlines()] if out.exists() else []
    assert tmux.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {},
                         [sys.executable, FAKE_CLAUDE, str(out), str(mode)], False)[0]
    assert wait_for(lambda: box() == ('Try "fix the tests"', '', False))
    # quotes, backticks, $, a backslash, letters of other alphabets and a line break arrive as they are, once, as
    # one message
    text = 'Konvolut request: say "hi" with `echo $HOME` and a \\ here, caf\u00e9 \u0434\u043e\u043c \u2192;\nthen stop.'
    assert tmux.send_request('garden', text) == ('sent', '')
    assert events() == [{'message': text}]
    # a long request wraps in the box and is still recognised
    long = 'Konvolut request: ' + ' '.join('word%d' % i for i in range(60))
    assert tmux.send_request('garden', long) == ('sent', '')
    assert events()[-1] == {'message': long}
    # the owner's draft holds it, and the owner scrolling meanwhile stays where he is
    assert tmux.run('send-keys', '-t', pane, '-l', 'half typed')[0]
    assert wait_for(lambda: box() == ('half typed', 'half typed', False))
    assert tmux.run('copy-mode', '-t', pane)[0]
    assert tmux.send_request('garden', 'Konvolut request: wait.') == ('hold', 'draft')
    assert tmux.run('display-message', '-p', '-t', pane, '#{pane_in_mode}')[1].strip() == '1'
    assert tmux.run('copy-mode', '-q', '-t', pane)[0]
    assert tmux.run('send-keys', '-t', pane, 'C-u')[0]
    assert wait_for(lambda: box() == ('Try "fix the tests"', '', False))
    # a question on screen holds it, and is not answered by it
    mode.write_text('dialog')
    assert wait_for(lambda: box() is None)
    assert tmux.send_request('garden', 'Konvolut request: wait.') == ('hold', 'no_box')
    mode.write_text('')
    assert wait_for(lambda: box() is not None)
    # the owner left the pane in copy mode: the request still gets its Enter
    assert tmux.run('copy-mode', '-t', pane)[0]
    assert tmux.run('display-message', '-p', '-t', pane, '#{pane_in_mode}')[1].strip() == '1'
    assert tmux.send_request('garden', 'Konvolut request: from copy mode.') == ('sent', '')
    assert len(events()) == 3 and events()[-1] == {'message': 'Konvolut request: from copy mode.'}
    # the owner types as the paste lands, or a question opens: no Enter, nothing submitted or answered
    mode.write_text('typed-after-paste')
    assert tmux.send_request('garden', 'Konvolut request: typed over.') == ('failed', terminal.OWNER_TYPED)
    assert box()[1] == 'Konvolut request: typed over. and more' and len(events()) == 3
    assert tmux.run('send-keys', '-t', pane, 'C-u')[0]
    mode.write_text('dialog-after-paste')
    assert wait_for(lambda: box() == ('Try "fix the tests"', '', False))
    assert tmux.send_request('garden', 'Konvolut request: too late.') == ('failed', terminal.DIALOG_OPENED)
    time.sleep(0.3)
    assert box() is None and len(events()) == 3
    assert not [b for b in tmux.run('list-buffers', '-F', '#{buffer_name}')[1].split() if b.startswith('konvolut-')]


def test_only_the_embedded_terminal_takes_requests():
    assert TmuxTerminal.takes_requests is True and KittyTerminal.takes_requests is False
    with pytest.raises(NotImplementedError):
        KittyTerminal('kitten', 'sock').send_request('garden', 'Konvolut request: x')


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
        # releasing the button after a drag, a double and a triple click at the live bottom end in this command
        assert 'copy-pipe-and-cancel' in t.run('list-keys', '-T', 'copy-mode', 'MouseDragEnd1Pane')[1]
        for step in (['copy-mode'], ['send-keys', '-X', 'history-top'], ['send-keys', '-X', 'select-line'],
                     ['send-keys', '-X', 'copy-pipe-and-cancel']):
            assert t.run(step[0], '-t', '=garden:', *step[1:])[0], step
        assert wait_for(lambda: copied.exists() and copied.read_text().strip() == 'beds and soil')
        assert 'MouseDown3Pane' not in t.run('list-keys', '-T', 'root')[1]
    finally:
        t.kill_server()


@needs_tmux
def test_a_selection_made_scrolled_up_is_copied_and_stays(inst, tmp_path, monkeypatch):
    """The command bound to the release of the button after a drag: scrolled up into the history, the selection
    goes to the clipboard program and the view stays where it is, still highlighted; at the live bottom copy mode
    ends, so that what is typed next goes to the program."""
    monkeypatch.setattr(sys, 'platform', 'linux')
    copied = tmp_path / 'copied.txt'
    stub_program(tmp_path / 'bin', 'xclip', 'cat > "%s"' % copied)
    conf = tmp_path / 'tmux.conf'
    conf.write_text(desktop.tmux_conf_text(inst, {'PATH': str(tmp_path / 'bin'), 'DISPLAY': ':0'}))
    t = TmuxTerminal(TMUX, str(tmp_path / 'tmux.sock'), str(conf), attach_wait=0)
    pane = '=garden:'

    def view():
        f = '#{pane_in_mode} #{scroll_position} #{selection_present}'
        return t.run('display-message', '-p', '-t', pane, f)[1].strip()

    def steps(*steps):
        for step in steps:
            assert t.run(step[0], '-t', pane, *step[1:])[0], step

    try:
        assert t.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {},
                          ['sh', '-c', 'i=1; while [ $i -le 100 ]; do echo "line $i"; i=$((i+1)); done; sleep 30'],
                          False)[0]
        assert wait_for(lambda: 'line 100' in t.run('capture-pane', '-p', '-t', pane)[1])
        drag_end = tmp_path / 'drag-end.conf'       # what tmux runs when the button comes up after a drag
        bound = t.run('list-keys', '-T', 'copy-mode', 'MouseDragEnd1Pane')[1]
        # (list-keys joins the commands with "\;", as a bind-key line takes them; a file of commands takes ";")
        drag_end.write_text(bound.split('MouseDragEnd1Pane', 1)[1].replace(' \\; ', ' ; '))
        # scrolled up by 10 lines, the top line of the view selected
        steps(['copy-mode'], ['send-keys', '-X', '-N', '10', 'scroll-up'], ['send-keys', '-X', 'top-line'],
              ['send-keys', '-X', 'select-line'])
        top = t.run('capture-pane', '-p', '-t', pane, '-S', '-10', '-E', '-10')[1].strip()
        assert top.startswith('line ') and view() == '1 10 1'
        assert t.run('source-file', str(drag_end))[0]
        assert wait_for(lambda: copied.exists() and copied.read_text().strip() == top)
        assert view() == '1 10 1'
        # at the live bottom
        copied.unlink()
        steps(['send-keys', '-X', 'cancel'], ['copy-mode'], ['send-keys', '-X', 'cursor-up'],
              ['send-keys', '-X', 'select-line'])
        assert view() == '1 0 1'
        assert t.run('source-file', str(drag_end))[0]
        assert wait_for(lambda: copied.exists() and copied.read_text().strip() == 'line 100')
        assert t.run('display-message', '-p', '-t', pane, '#{pane_in_mode}')[1].strip() == '0'
    finally:
        t.kill_server()


class MouseClient:
    """A tmux client in a terminal of 80x24 (a pseudo-terminal, as ttyd gives the page one), fed the mouse
    reports a terminal sends (SGR: column and row from 1)."""

    def __init__(self, t, session):
        self.fd, tty = os.openpty()
        fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
        env = {k: v for k, v in os.environ.items() if k != 'TMUX'}       # not taken for a nested tmux
        self.p = subprocess.Popen([t.tmux, '-S', t.sock, 'attach', '-t', '=' + session], stdin=tty, stdout=tty,
                                  stderr=tty, env=dict(env, TERM='xterm-256color'), start_new_session=True)
        os.close(tty)
        self.wait(1)

    def wait(self, seconds):
        """Waits, reading what tmux draws, so that tmux is never held up by a full terminal."""
        end = time.time() + seconds
        while time.time() < end:
            if select.select([self.fd], [], [], 0.02)[0]:
                try:
                    os.read(self.fd, 65536)
                except OSError:
                    time.sleep(0.02)

    def mouse(self, button, row, release=False):
        os.write(self.fd, b'\033[<%d;5;%d%s' % (button, row, b'm' if release else b'M'))
        self.wait(0.05)

    def drag(self, row, to):
        """The left button down on a row, moved row by row to another one and released there."""
        self.mouse(0, row)
        for r in range(row, to, 1 if to > row else -1):
            self.mouse(32, r + (1 if to > row else -1))
        self.mouse(0, to, release=True)

    def close(self):
        self.p.kill()
        self.p.wait(timeout=5)
        os.close(self.fd)


def mouse_session(inst, tmp_path):
    """A session of 300 lines of output; then what is typed to the program goes to typed.txt, a line at a time."""
    conf = tmp_path / 'tmux.conf'
    conf.write_text(desktop.tmux_conf_text(inst, {'PATH': '/nonexistent'}))
    t = TmuxTerminal(TMUX, str(tmp_path / 'tmux.sock'), str(conf), attach_wait=0)
    assert t.open_tab('garden', 'Garden', 'Garden', str(tmp_path), {},
                      ['sh', '-c', 'i=1; while [ $i -le 300 ]; do echo "line $i"; i=$((i+1)); done; '
                       'exec cat > "%s"' % (tmp_path / 'typed.txt')], False)[0]
    assert wait_for(lambda: 'line 300' in t.run('capture-pane', '-p', '-t', '=garden:')[1])
    return t, lambda: t.run('display-message', '-p', '-t', '=garden:', '#{pane_in_mode} #{scroll_position}')[1].split()


@needs_tmux
def test_a_drag_made_scrolled_up_leaves_the_view_still(inst, tmp_path):
    """Scrolled up, a drag released in the middle rows leaves the view where it was, in copy mode. Held on the top
    or the bottom row, a drag scrolls the view line by line; released there, the view must stop with it, not run
    on to the start or the end of the history."""
    t, view = mouse_session(inst, tmp_path)
    client = None
    try:
        client = MouseClient(t, 'garden')
        for to in (8, 1, 24):
            assert t.run('copy-mode', '-e', '-t', '=garden:')[0]
            assert t.run('send-keys', '-t', '=garden:', '-X', '-N', '100', 'scroll-up')[0]
            client.drag(12, to)
            client.wait(0.3)
            released = view()
            client.wait(1)
            assert released[0] == '1' and int(released[1]) > 0 and view() == released, (to, released, view())
            assert to != 8 or released == ['1', '100']
            assert t.run('send-keys', '-t', '=garden:', '-X', 'cancel')[0]
    finally:
        t.kill_server()
        if client:
            client.close()


@needs_tmux
def test_a_drag_from_the_live_end_ends_copy_mode_even_when_it_scrolled_up(inst, tmp_path):
    """At the end of the output, a drag up to the top row scrolls the view up a line or more before the button comes
    up. It still ends as with tmux's own bindings: copy mode is left and what is typed next goes to the program.
    A drag made later in that pane, scrolled up with the wheel, still leaves the view where it is."""
    t, view = mouse_session(inst, tmp_path)
    typed = tmp_path / 'typed.txt'
    client = None
    try:
        client = MouseClient(t, 'garden')
        assert view() == ['0']
        client.drag(20, 1)
        client.wait(0.3)
        assert view() == ['0']
        os.write(client.fd, b'typed text\r')
        assert wait_for(lambda: typed.exists() and typed.read_text() == 'typed text\n')
        for _ in range(21):                     # the first turn of the wheel opens copy mode, each next one scrolls 5
            client.mouse(64, 12)
        client.wait(0.3)
        assert view() == ['1', '100']
        client.drag(12, 8)
        client.wait(0.3)
        assert view() == ['1', '100']
    finally:
        t.kill_server()
        if client:
            client.close()


@needs_tmux
def test_a_wheel_turn_during_a_drag_from_the_live_end_keeps_the_selection(inst, tmp_path):
    """At the end of the output the wheel turned down while the button is held cannot scroll further: copy mode must
    stay, so that the release still copies and ends it, as with tmux's own bindings, and leaves no mark of the drag
    behind for a later drag made scrolled up."""
    t, view = mouse_session(inst, tmp_path)
    client = None
    try:
        client = MouseClient(t, 'garden')
        client.mouse(0, 20)
        client.mouse(32, 18)
        client.mouse(65, 18)                    # the wheel turned down, the left button still held
        client.mouse(32, 17)
        client.mouse(0, 17, release=True)
        client.wait(0.3)
        assert view() == ['0']
        assert 'line 295\nline 296\n' in t.run('show-buffer')[1]
        assert t.run('show-options', '-pqv', '-t', '=garden:', '@konvolut-live-drag')[1].strip() == ''
        for _ in range(21):
            client.mouse(64, 12)
        client.wait(0.3)
        client.drag(12, 8)
        client.wait(0.3)
        assert view() == ['1', '100']
    finally:
        t.kill_server()
        if client:
            client.close()


@needs_tmux
@pytest.mark.parametrize('keys', ['emacs', 'vi'])
def test_a_key_that_ends_copy_mode_during_a_drag_from_the_live_end_leaves_no_mark(inst, tmp_path, keys):
    """At the end of the output a key can end copy mode while the button is still held; the release then goes to
    no binding and the mark of the drag stays. The next press in copy mode drops it: a drag made scrolled up later
    still leaves the view where it is."""
    t, view = mouse_session(inst, tmp_path)
    client = None
    try:
        assert t.run('set-option', '-g', 'mode-keys', keys)[0]
        client = MouseClient(t, 'garden')
        client.mouse(0, 20)
        client.mouse(32, 18)
        client.wait(0.2)
        assert view() == ['1', '0']
        os.write(client.fd, b'q')               # q leaves copy mode in both key tables
        client.wait(0.3)
        assert view() == ['0']
        client.mouse(0, 17, release=True)
        client.wait(0.3)
        assert t.run('show-options', '-pqv', '-t', '=garden:', '@konvolut-live-drag')[1].strip() == '1'
        for _ in range(21):
            client.mouse(64, 12)
        client.wait(0.3)
        client.drag(12, 8)
        client.wait(0.3)
        assert view() == ['1', '100']
    finally:
        t.kill_server()
        if client:
            client.close()


LEAVE_COPY_MODE = b'\033[9999~'                 # what the page's script sends before what is typed or pasted


@needs_tmux
@pytest.mark.parametrize('keys', ['emacs', 'vi'])
def test_what_is_typed_after_a_selection_made_scrolled_up_goes_to_the_program(inst, tmp_path, keys):
    """Scrolled up, a selection is copied and copy mode stays, where typed keys would be tmux's own commands. Before
    what is typed the page's script sends a key of its own: it leaves copy mode, and the program gets the typed
    line whole and nothing of that key."""
    t, view = mouse_session(inst, tmp_path)
    typed = tmp_path / 'typed.txt'
    client = None
    try:
        assert t.run('set-option', '-g', 'mode-keys', keys)[0]
        client = MouseClient(t, 'garden')
        for _ in range(21):
            client.mouse(64, 12)
        client.drag(12, 8)
        client.wait(0.3)
        assert view() == ['1', '100']
        os.write(client.fd, LEAVE_COPY_MODE + b'hello\r')
        assert wait_for(lambda: typed.exists() and typed.read_text() == 'hello\n')
        assert view() == ['0']
        client.wait(0.3)
        assert typed.read_text() == 'hello\n'
    finally:
        t.kill_server()
        if client:
            client.close()


@needs_tmux
def test_the_key_of_the_page_reaches_no_program(inst, tmp_path):
    """At the live end (no copy mode) the key the page's script sends is bound to nothing: the program gets only
    what is typed after it."""
    t, view = mouse_session(inst, tmp_path)
    typed = tmp_path / 'typed.txt'
    client = None
    try:
        client = MouseClient(t, 'garden')
        assert view() == ['0']
        os.write(client.fd, LEAVE_COPY_MODE + b'hello\r')
        assert wait_for(lambda: typed.exists() and typed.read_text() == 'hello\n')
        client.wait(0.3)
        assert typed.read_text() == 'hello\n' and view() == ['0']
        # Escape and the next key at once (the page was busy): tmux reads the Escape and that key's own key
        # of the page as one key with Alt; the program still gets Escape and the key, nothing else
        os.write(client.fd, LEAVE_COPY_MODE + b'\033' + LEAVE_COPY_MODE + b'x\r')
        assert wait_for(lambda: typed.read_text().count('\n') == 2)
        client.wait(0.3)
        assert typed.read_bytes() == b'hello\n\033x\n'
    finally:
        t.kill_server()
        if client:
            client.close()


def test_mouse_selections_in_both_copy_mode_key_tables(inst):
    """tmux takes its vi key table when $EDITOR or $VISUAL names vi: the selection bindings are in both tables.
    A drag that starts in the live view marks the pane; at its release copy mode stays only when the view is
    scrolled up and the drag did not start in the live view. A double or a triple click goes by the scroll position
    alone; a plain click removes the highlight and the mark. The key the page's script sends before what is typed
    or pasted leaves copy mode and is bound nowhere else."""
    text = desktop.tmux_conf_text(inst, {'PATH': '/nonexistent'})
    assert ('bind-key -n MouseDrag1Pane if-shell -F "#{||:#{pane_in_mode},#{mouse_any_flag}}" { send-keys -M } '
            '{ copy-mode -M ; set-option -p @konvolut-live-drag 1 }') in text.splitlines()
    assert 'set -s user-keys[0] "\\e[9999~"' in text.splitlines()
    with open(desktop.TTYD_SCRIPT, encoding='utf-8') as f:
        assert "'\\x1b[9999~'" in f.read()
    assert [line for line in text.splitlines() if 'User0' in line] == [
        'bind-key -n M-User0 send-keys Escape',
        'bind-key -T copy-mode User0 send-keys -X cancel', 'bind-key -T copy-mode-vi User0 send-keys -X cancel']
    stay = '{ send-keys -X copy-pipe-no-clear ; send-keys -X stop-selection ; send-keys -X middle-line }'
    drag = ('if-shell -F "#{&&:#{scroll_position},#{!=:#{@konvolut-live-drag},1}}" ' + stay +
            ' { send-keys -X copy-pipe-and-cancel } \\; set-option -pu @konvolut-live-drag')
    done = 'if-shell -F "#{scroll_position}" ' + stay + ' { send-keys -X copy-pipe-and-cancel }'
    for table in ('copy-mode', 'copy-mode-vi'):
        binds = {line.split()[3]: line.split(None, 4)[4] for line in text.splitlines()
                 if line.startswith('bind-key -T %s ' % table)}
        assert binds['MouseDragEnd1Pane'] == drag, table
        assert binds['DoubleClick1Pane'] == 'select-pane \\; send-keys -X select-word \\; run-shell -d 0.3 \\; ' + done
        assert binds['TripleClick1Pane'] == 'select-pane \\; send-keys -X select-line \\; run-shell -d 0.3 \\; ' + done
        assert binds['MouseDown1Pane'] == ('select-pane \\; send-keys -X clear-selection \\; '
                                           'set-option -pu @konvolut-live-drag')


def test_no_clipboard_program_no_copy_command(inst, tmp_path, monkeypatch):
    # nor a note to the page (OSC 52), which would show "Text copied" for a copy that went nowhere
    text = desktop.tmux_conf_text(inst, {'PATH': '/nonexistent', 'DISPLAY': ':0'})
    assert 'copy-command' not in text and 'set -s set-clipboard off' in text.splitlines()
    monkeypatch.setattr(sys, 'platform', 'linux')
    stub_program(tmp_path / 'bin', 'xclip')
    text = desktop.tmux_conf_text(inst, {'PATH': str(tmp_path / 'bin'), 'DISPLAY': ':0'})
    assert 'copy-command' in text and 'set -s set-clipboard external' in text.splitlines()
    assert 'set -s set-clipboard off' not in text


def test_the_terminal_page_gets_the_script_before_its_end():
    with open(desktop.TTYD_SCRIPT, 'rb') as f:
        script = f.read()
    assert b'attachCustomKeyEventHandler' in script and b'registerOscHandler(52' in script
    page = b'<html><head><script>let a = 1;</script></head><body><div id="t"></div></body></html>'
    assert desktop.patched_ttyd_page(page) == (b'<html><head><script>let a = 1;</script></head><body><div id="t"></div>'
                                               b'<script>\n' + script + b'</script>\n</body></html>')
    assert desktop.patched_ttyd_page(b'<html><body><div id="t"></div>') is None


def test_a_page_that_cannot_be_prepared_is_a_reason_not_an_error(inst, monkeypatch):
    """`konvolut start` goes on without the script when its page cannot be prepared: whatever fails is a reason
    (one line for the owner), and neither a page of an earlier start nor a half-written one is left for ttyd."""
    os.makedirs(inst.run_dir, exist_ok=True)
    path = desktop.ttyd_page_path(inst)
    pages = [b'<html><body></body></html>']
    monkeypatch.setattr(desktop, 'fetch_ttyd_page', lambda inst, env: pages[0])
    monkeypatch.setattr(desktop, 'tmux_takes_settings', lambda inst: True)       # no tmux in this test
    assert desktop.write_ttyd_page(inst, {}) is None and os.path.exists(path)
    pages[0] = b'<html><body>'
    assert desktop.write_ttyd_page(inst, {}) == 'ttyd\'s page has no </body>' and not os.path.exists(path)
    pages[0] = b'<html><body></body></html>'
    assert desktop.write_ttyd_page(inst, {}) is None and os.path.exists(path)
    pages[0] = None
    assert desktop.write_ttyd_page(inst, {}) == 'ttyd did not give its page' and not os.path.exists(path)
    pages[0] = b'<html><body></body></html>'
    monkeypatch.setattr(desktop, 'TTYD_SCRIPT', os.path.join(inst.run_dir, 'no-such-script.js'))
    assert desktop.write_ttyd_page(inst, {}).startswith('the page could not be written (')
    assert not os.path.exists(path)
    os.mkdir(path)                              # something else in the page's place: no page for ttyd either
    assert desktop.write_ttyd_page(inst, {}).startswith('the page could not be written (')
    assert '-I' not in desktop.ttyd_argv(inst)


@needs_tmux
def test_a_tmux_server_of_an_earlier_start_takes_the_new_settings(inst, monkeypatch):
    """Sessions that outlived their ttyd run in a tmux server with the settings of the start that made it. Before
    the page with the script is used, that server reads this start's: the key the script sends before every key
    is bound only there, and a server without it would hand the key to the programs. If the server does not take
    them, there is no page."""
    os.makedirs(inst.run_dir, exist_ok=True)
    path = desktop.ttyd_page_path(inst)
    monkeypatch.setattr(desktop, 'fetch_ttyd_page', lambda inst, env: b'<html><body></body></html>')
    with open(inst.tmux_conf, 'w', encoding='utf-8') as f:
        f.write('set -g status off\n')          # the settings of an earlier version
    t = TmuxTerminal(TMUX, inst.tmux_sock, inst.tmux_conf, attach_wait=0)
    try:
        assert t.open_tab('garden', 'Garden', 'Garden', inst.home, {}, ['sleep', '30'], False)[0]
        assert 'User0' not in t.run('list-keys', '-T', 'copy-mode')[1]
        with open(inst.tmux_conf, 'w', encoding='utf-8') as f:
            f.write(desktop.tmux_conf_text(inst, {'PATH': '/nonexistent'}))
        assert desktop.write_ttyd_page(inst, {}) is None and os.path.exists(path)
        assert 'send-keys -X cancel' in t.run('list-keys', '-T', 'copy-mode', 'User0')[1]
        with open(inst.tmux_conf, 'a', encoding='utf-8') as f:
            f.write('no-such-tmux-command\n')
        assert desktop.write_ttyd_page(inst, {}) == 'the tmux server of an earlier start did not take the new settings'
        assert not os.path.exists(path)
    finally:
        t.kill_server()


def test_a_page_cut_off_on_the_way_is_no_page(inst, monkeypatch):
    """The throwaway ttyd can die in the middle of its answer: that is "no page" like any other failure, and the
    throwaway is stopped."""
    import http.client

    class Gone:
        stopped = False

        def poll(self):
            return 1

        def terminate(self):
            self.stopped = True

        def wait(self, timeout=None):
            return 1

    def cut_off(url, timeout=None):
        raise http.client.IncompleteRead(b'<html>')
    gone = Gone()
    monkeypatch.setattr(desktop.subprocess, 'Popen', lambda *a, **k: gone)
    monkeypatch.setattr(desktop.urllib.request, 'urlopen', cut_off)
    assert desktop.fetch_ttyd_page(inst, {}) is None and gone.stopped


def test_a_tmux_that_does_not_answer_gets_no_page(inst, monkeypatch):
    """When tmux does not say whether a server of an earlier start is there (it does not answer), the page with
    the script is not used: that server may still have settings that do not know the script's key."""
    class Silent:
        def tabs(self, fresh=False):
            return None
    os.makedirs(inst.run_dir, exist_ok=True)
    monkeypatch.setattr(desktop, 'fetch_ttyd_page', lambda inst, env: b'<html><body></body></html>')
    monkeypatch.setattr(desktop, 'tmux_terminal', lambda inst: Silent())
    assert desktop.write_ttyd_page(inst, {}) == 'the tmux server of an earlier start did not take the new settings'
    assert not os.path.exists(desktop.ttyd_page_path(inst))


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
    assert 'fontSize=15' in opts and 'disableLeaveAlert=true' in opts and 'scrollback=0' in opts
    assert any(o.startswith('fontFamily=') and 'monospace' in o for o in opts)
    # ttyd takes option-like words anywhere as its own: the command it runs has none
    command = argv[8 + 2 * len(opts):]
    assert command == [sys.executable, inst.executable, 'term-attach']
    assert not any(a.startswith('-') for a in command)
    # ttyd's page with konvolut's script (Shift+Enter, "Text copied"), only when `konvolut start` could write it
    assert '-I' not in argv
    os.makedirs(inst.run_dir, exist_ok=True)
    with open(desktop.ttyd_page_path(inst), 'wb') as f:
        f.write(b'<html></html>')
    assert desktop.ttyd_argv(inst) == argv[:8] + ['-I', desktop.ttyd_page_path(inst)] + argv[8:]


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
