"""Start, stop and status of a running map.

Embedded terminal (the default): the map server, ttyd (the terminal in the page, one process for
the whole map, on 127.0.0.1 only), a tmux server with one session per topic, and one browser
window that shows the current topic's terminal on the left and the map on the right. Closing the
window leaves the sessions running; `konvolut start` opens it again.

Kitty: the map server, a dedicated kitty window (one tab per topic) and the canvas in a browser app
window. With the i3 window manager the map opens on a free workspace, the terminal on the left and
the canvas on the right (set KONVOLUT_KEEP_WORKSPACE=1 to stay on the current workspace).

Each process is remembered by a pid file in the run folder; the tmux server by its socket.
"""
import ctypes
import ctypes.util
import gzip
import http.client
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib

from . import claude, settings, state
from .terminal import KittyTerminal, TmuxTerminal, i3_focus, make_token

TERM_CLASS = KittyTerminal.WINDOW_CLASS
CANVAS_CLASS = 'konvolut-canvas'
PROCESSES = {'kitty': ('server', 'kitty', 'browser'), 'embedded': ('server', 'ttyd', 'browser')}
MAC_CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'

# keys inside the embedded terminal: bound in tmux, without its prefix key
TMUX_KEYS = [('C-M-Left', 'move left'), ('C-M-Right', 'move right'), ('C-M-Up', 'move up'),
             ('C-M-Down', 'move down'), ('C-M-n', 'new-form'), ('C-M-Space', 'focus-map')]
TMUX_CONF = """# written by konvolut start; changes here are lost
set -g status off
set -g mouse on
set -sg escape-time 0
set -g history-limit 50000
set -g default-terminal "tmux-256color"
set -gq allow-passthrough on
set -sq extended-keys on
set -asq terminal-features ",xterm-256color:RGB"
set -g focus-events on
# no prefix key (Ctrl+B): its commands would open windows, detach or switch the terminal to another
# topic's session behind the map's back, and Claude Code uses Ctrl+B itself
set -g prefix None
set -g prefix2 None
# the scroll position marker in the corner (and the selection) in grey instead of yellow
set -g mode-style "fg=colour252,bg=colour238"
# the right button is the browser's (its menu pastes): tmux would draw a menu of its own under that one
unbind-key -q -n MouseDown3Pane
unbind-key -q -n M-MouseDown3Pane
"""
# Mouse selections in copy mode (both key tables: tmux takes vi keys when $EDITOR or $VISUAL names vi).
# One made scrolled up into the history is copied and stays highlighted where it is; a plain click removes
# the highlight. (tmux's own bindings always end copy mode, which throws the view to the bottom.) One that
# starts at the live end is copied and copy mode ends, as with tmux's own bindings, so that what is typed
# next goes to the program, even when the drag scrolled the view up on the top row: that drag opens copy
# mode and marks the pane until the release (without -e, as tmux's own binding: with it, the wheel turned
# down while the button is held would end copy mode at the end and lose the selection). A drag held on the
# top or the bottom row scrolls line by line, and tmux does not stop that on the release while copy mode
# stays: stop-selection and middle-line freeze the selection and take tmux's cursor off that row, which
# stops it. A press in copy mode starts a new gesture: it also drops the mark of a live-end drag whose copy
# mode a key ended before the release (the release then went to no binding).
# Typing or pasting always goes to the program: the page's script (ttyd_page.js) sends a key of its own
# (User0) before every key and every paste; in copy mode it leaves copy mode, elsewhere it is not bound and
# reaches no program. (Escape typed just before another key can reach tmux glued to that key's User0, which
# tmux reads as Alt+User0: that is bound to Escape, or the program would get a stray byte for it.)
COPY_STAY = '{ send-keys -X copy-pipe-no-clear ; send-keys -X stop-selection ; send-keys -X middle-line }'
COPY_DONE = 'if-shell -F "#{scroll_position}" %s { send-keys -X copy-pipe-and-cancel }' % COPY_STAY
DRAG_DONE = ('if-shell -F "#{&&:#{scroll_position},#{!=:#{@konvolut-live-drag},1}}" %s '
             '{ send-keys -X copy-pipe-and-cancel } \\; set-option -pu @konvolut-live-drag' % COPY_STAY)
COPY_BINDINGS = '# mouse selections: scrolled up, copy and stay; from the live end, copy and leave copy mode\n' + (
    'bind-key -n MouseDrag1Pane if-shell -F "#{||:#{pane_in_mode},#{mouse_any_flag}}" { send-keys -M } '
    '{ copy-mode -M ; set-option -p @konvolut-live-drag 1 }\n'
    '# the key the page sends before what is typed or pasted (ttyd_page.js): leaves copy mode\n'
    'set -s user-keys[0] "\\e[9999~"\n'
    '# Escape that arrives glued to the next key (the page was busy) reads as Alt + that key: it is Escape\n'
    'bind-key -n M-User0 send-keys Escape\n') + ''.join(
    'bind-key -T %s MouseDown1Pane select-pane \\; send-keys -X clear-selection \\; '
    'set-option -pu @konvolut-live-drag\n'
    'bind-key -T %s MouseDragEnd1Pane %s\n'
    'bind-key -T %s DoubleClick1Pane select-pane \\; send-keys -X select-word \\; run-shell -d 0.3 \\; %s\n'
    'bind-key -T %s TripleClick1Pane select-pane \\; send-keys -X select-line \\; run-shell -d 0.3 \\; %s\n'
    'bind-key -T %s User0 send-keys -X cancel\n'
    % (table, table, DRAG_DONE, table, COPY_DONE, table, COPY_DONE, table)
    for table in ('copy-mode', 'copy-mode-vi'))
TTYD_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ttyd_page.js')


def pid_path(inst, name):
    return os.path.join(inst.run_dir, name + '.pid')


def read_pid(inst, name):
    try:
        with open(pid_path(inst, name), encoding='ascii') as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def alive(inst, name):
    pid = read_pid(inst, name)
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def write_pid(inst, name, pid):
    with open(pid_path(inst, name), 'w', encoding='ascii') as f:
        f.write('%d\n' % pid)


def stop_pid(inst, name):
    """SIGTERM, wait up to 5 seconds, then SIGKILL."""
    pid = read_pid(inst, name)
    if pid is not None and alive(inst, name):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(50):
            if not alive(inst, name):
                break
            time.sleep(0.1)
        if alive(inst, name):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        print('  stopped: %s (pid %d)' % (name, pid))
    try:
        os.remove(pid_path(inst, name))
    except FileNotFoundError:
        pass


def clean_env(env):
    """Do not leak the variables of the terminal or Claude session this was started from into the
    topic tabs (claude refuses to start "inside" another Claude Code session)."""
    return {k: v for k, v in env.items()
            if not (k in ('CLAUDECODE', 'CLAUDE_PID', 'TMUX', 'TMUX_PANE') or k.startswith(('CLAUDE_CODE_', 'KITTY_')))}


def spawn(argv, log_path, env):
    """Starts a detached process (own session, no terminal); its output goes to log_path."""
    with open(log_path, 'ab') as log, open(os.devnull, 'rb') as devnull:
        p = subprocess.Popen(argv, stdin=devnull, stdout=log, stderr=subprocess.STDOUT, env=env,
                             start_new_session=True)
    return p.pid


def http_get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def server_answers(inst):
    try:
        http_get(inst.url + '/api/state', timeout=2)
        return True
    except (OSError, urllib.error.URLError, ValueError):
        return False


def api_post(inst, path, body, timeout=15):
    req = urllib.request.Request(inst.url + path, data=json.dumps(body).encode('utf-8'), method='POST',
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', errors='replace')


def tail(path, n=5):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read().splitlines()[-n:]
    except OSError:
        return []


def free_i3_workspace():
    try:
        out = subprocess.run(['i3-msg', '-t', 'get_workspaces'], capture_output=True, text=True, timeout=3).stdout
        used = {w.get('num') for w in json.loads(out)}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return next((n for n in range(1, 11) if n not in used), None)


def i3(*args):
    try:
        return subprocess.run(['i3-msg'] + list(args), capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''


def first_session_file(inst, path, tid=None):
    """A kitty session file whose only tab is the topic (the default topic if none is given)."""
    ms = state.MapState(inst)
    st = ms.load()
    tid = tid or st['default']
    t = state.topics_by_id(st)[tid]
    argv, env = claude.topic_command(inst, t, with_prompt=False)   # a session file is line based: no multi-line prompt
    text = KittyTerminal.session_file_text(tid, t['label'], t['name'], inst.workdir, env, argv)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def layout_variants(key='n'):
    """X11 key codes that the physical key of `key` produces in the other keyboard layouts of the
    current keymap. kitty matches a ctrl+alt shortcut by the key the layout produces, so a shortcut
    on N needs these too to work while, say, a Greek or Cyrillic layout is active. [] if unknown."""
    try:
        x = ctypes.cdll.LoadLibrary(ctypes.util.find_library('X11') or 'libX11.so.6')
    except OSError:
        return []
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x.XStringToKeysym.argtypes = [ctypes.c_char_p]
    x.XStringToKeysym.restype = ctypes.c_ulong
    x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x.XKeysymToKeycode.restype = ctypes.c_ubyte
    x.XkbKeycodeToKeysym.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_int, ctypes.c_int]
    x.XkbKeycodeToKeysym.restype = ctypes.c_ulong
    d = x.XOpenDisplay(None)
    if not d:
        return []
    try:
        base = x.XStringToKeysym(key.encode('ascii'))
        code = x.XKeysymToKeycode(d, base)
        out = []
        for group in range(4):
            ks = x.XkbKeycodeToKeysym(d, code, group, 0) if code else 0
            if ks and ks != base and ks not in out:
                out.append(ks)
        return out
    finally:
        x.XCloseDisplay(d)


def kitty_argv(inst, session_file):
    exe = '%s --home %s' % (shlex.quote(inst.executable), shlex.quote(inst.home))
    keys = [('ctrl+alt+left', 'move left'), ('ctrl+alt+right', 'move right'), ('ctrl+alt+up', 'move up'),
            ('ctrl+alt+down', 'move down'), ('ctrl+alt+n', 'new-form')]
    # the same physical N key in the other keyboard layouts, by kitty's native key code
    keys += [('ctrl+alt+0x%x' % ks, 'new-form') for ks in layout_variants('n')]
    argv = [inst.kitty, '--class', TERM_CLASS, '--listen-on', 'unix:' + inst.sock,
            '-o', 'allow_remote_control=yes',
            '-o', 'confirm_os_window_close=0',
            '-o', 'tab_bar_edge=top',
            '-o', 'tab_bar_min_tabs=1',
            '-o', 'tab_bar_style=separator',
            '-o', 'tab_separator=" │ "',
            '-o', 'tab_title_template=" {title} "',
            '-o', 'active_tab_font_style=bold',
            '-o', 'window_title_bar=top',
            '-o', 'window_title_bar_min_windows=1']
    for key, cmd in keys:
        argv += ['-o', 'map=%s launch --type=background %s %s' % (key, exe, cmd)]
    return argv + ['--session', session_file]


def tmux_quote(text):
    """A string for tmux's configuration parser, also safe from run-shell's format expansion."""
    return '"%s"' % text.replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('#', '##')


def clipboard_command(env):
    """The shell command that puts its input into the system clipboard, or None when no such program is here.
    tmux has the mouse in the embedded terminal (the wheel scrolls its history), so text selected with the
    mouse is tmux's selection, and ttyd's page cannot take it from tmux (it knows no OSC 52): tmux pipes it
    to this command instead. The browser and tmux are on the same computer, so its clipboard is the right one."""
    if sys.platform == 'darwin':
        programs = [('pbcopy', '')]
    else:
        programs = [('wl-copy', '')] if env.get('WAYLAND_DISPLAY') else []
        if env.get('DISPLAY'):
            programs += [('xclip', ' -selection clipboard -in'), ('xsel', ' --clipboard --input')]
    for name, args in programs:
        path = shutil.which(name, path=env.get('PATH'))
        if path:
            # xclip stays behind to serve the clipboard: it must not keep the output tmux waits on
            return shlex.quote(path) + args + ' >/dev/null 2>&1'
    return None


def tmux_conf_text(inst, env=None):
    exe = '%s --home %s' % (shlex.quote(inst.executable), shlex.quote(inst.home))
    # run-shell shows a command's output and failures over the terminal: there is nothing to show
    binds = ['bind-key -n %s run-shell -b %s\n' % (key, tmux_quote('%s %s >/dev/null 2>&1 || true' % (exe, cmd)))
             for key, cmd in TMUX_KEYS]
    copy = clipboard_command(os.environ if env is None else env)
    # what the mouse selects goes to the system clipboard when the button is released (tmux does not expand
    # formats in this option, so no "#" is doubled); without a clipboard program tmux keeps it in its own
    # buffer and does not tell the page (OSC 52), which would show "Text copied"
    if copy:      # (set-clipboard is said both ways: a tmux server that outlived its ttyd reads these again)
        clip = 'set -s set-clipboard external\nset -sq copy-command "%s"\n' % re.sub(r'([\\"$])', r'\\\1', copy)
    else:
        clip = 'set -s set-clipboard off\n'
    return TMUX_CONF + COPY_BINDINGS + clip + ''.join(binds)


def tmux_terminal(inst):
    return TmuxTerminal(inst.tmux, inst.tmux_sock, inst.tmux_conf)


def client_option(value):
    """A ttyd client option value: ttyd reads JSON values (true, 15) and takes anything else as text."""
    if isinstance(value, str):
        return value
    return json.dumps(value)


def ttyd_page_path(inst):
    return os.path.join(inst.run_dir, 'ttyd-index.html')


def patched_ttyd_page(page):
    """ttyd's page (bytes) with the script of ttyd_page.js added before </body>, or None without </body>."""
    end = page.rfind(b'</body>')
    if end < 0:
        return None
    with open(TTYD_SCRIPT, 'rb') as f:
        script = f.read()
    return page[:end] + b'<script>\n' + script + b'</script>\n' + page[end:]


def fetch_ttyd_page(inst, env):
    """ttyd's own page, from a throwaway ttyd on a free port (stopped again), or None if it does not answer."""
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    with open(os.devnull, 'rb') as devnull_in, open(os.devnull, 'wb') as devnull_out:
        p = subprocess.Popen([inst.ttyd, '-i', '127.0.0.1', '-p', str(port), 'true'], stdin=devnull_in,
                             stdout=devnull_out, stderr=devnull_out, env=env, start_new_session=True)
    deadline = time.time() + 5
    try:
        while True:
            try:
                with urllib.request.urlopen('http://127.0.0.1:%d/' % port, timeout=2) as r:
                    data, encoding = r.read(), r.headers.get('Content-Encoding')
                break
            except (OSError, urllib.error.URLError, http.client.HTTPException, ValueError):
                if p.poll() is not None or time.time() > deadline:
                    return None
                time.sleep(0.1)
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    try:
        return gzip.decompress(data) if encoding == 'gzip' else data
    except (OSError, EOFError, zlib.error):
        return None


def tmux_takes_settings(inst):
    """Topic sessions that outlived their ttyd run in a tmux server with the settings of the start that made
    it. It reads this start's now: the page's script sends a key that only they bind (a server without them
    would hand it to the programs). False when there is such a server and it does not take them, or when tmux
    does not say whether there is one."""
    t = tmux_terminal(inst)
    tabs = t.tabs(fresh=True)
    return tabs is not None and (not tabs or t.run('source-file', inst.tmux_conf)[0] is True)


def write_ttyd_page(inst, env):
    """Writes ttyd's page with the script of ttyd_page.js for ttyd's -I. Returns None, or why it could not."""
    path = ttyd_page_path(inst)
    try:
        os.remove(path)                      # a page from an earlier start is not used when this one fails
    except FileNotFoundError:
        pass
    except OSError as e:
        return 'the page could not be written (%s)' % e.strerror
    if not tmux_takes_settings(inst):
        return 'the tmux server of an earlier start did not take the new settings'
    page = fetch_ttyd_page(inst, env)
    if page is None:
        return 'ttyd did not give its page'
    try:
        patched = patched_ttyd_page(page)
        if patched is None:
            return 'ttyd\'s page has no </body>'
        with open(path, 'wb') as f:
            f.write(patched)
    except OSError as e:                     # the script not readable, the disk full: no half-written page
        try:
            os.remove(path)
        except OSError:
            pass
        return 'the page could not be written (%s)' % e.strerror
    return None


def ttyd_argv(inst):
    argv = [inst.ttyd, '-W', '-O', '-a', '-i', '127.0.0.1', '-p', str(inst.terminal_port)]
    if os.path.isfile(ttyd_page_path(inst)):
        argv += ['-I', ttyd_page_path(inst)]
    # the look chosen in the page's settings panel (settings.py), over config.json's: every terminal of this run
    # starts with it (the page sends a later change to the terminals that are open, and to those that open later)
    options = dict(inst.terminal_options, **settings.ttyd_options(settings.read(inst.settings_path),
                                                                 inst.terminal_options.get('theme')))
    for key, value in options.items():
        argv += ['-t', '%s=%s' % (key, client_option(value))]
    # ttyd takes option-like words anywhere on its command line as its own options, so the command it
    # runs for a frame has none: the home comes in $KONVOLUT_HOME, topic and token from the frame's address
    return argv + [sys.executable, inst.executable, 'term-attach']


def missing_programs(inst):
    """The programs the embedded terminal needs and that are not there, as they are shown."""
    out = []
    for name, path in (('tmux', inst.tmux), ('ttyd', inst.ttyd)):
        if not shutil.which(path):
            out.append(name if path == name else '%s (%s)' % (name, path))
    return out


def missing_programs_message(inst, missing):
    lines = ['The terminal in the map window needs tmux and ttyd. Not found: %s.' % ', '.join(missing)]
    if any(m.startswith('tmux') for m in missing):
        lines.append('  tmux: sudo apt install tmux   or   brew install tmux')
    if any(m.startswith('ttyd') for m in missing):
        lines.append('  ttyd: sudo apt install ttyd   or   brew install ttyd   or   a binary from '
                     'https://github.com/tsl0922/ttyd/releases')
    lines.append('A program that is not on PATH: set its path as "tmux" or "ttyd" in %s.' % inst.config_path)
    lines.append('To use a kitty window for the sessions instead, put "terminal": "kitty" into %s.' % inst.config_path)
    return '\n'.join(lines)


def port_answers(port):
    try:
        http_get('http://127.0.0.1:%d/' % port, timeout=2)
        return True
    except (OSError, urllib.error.URLError, ValueError):
        return False


def port_taken(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', port)) == 0


def other_terminal(inst):
    """The terminal of the other kind, still running from a start with the other setting, or None."""
    if inst.terminal_kind == 'embedded':
        return 'a kitty window' if alive(inst, 'kitty') else None
    return 'tmux and ttyd' if alive(inst, 'ttyd') or tmux_terminal(inst).tabs(fresh=True) else None


def terminal_alive(inst):
    if inst.terminal_kind == 'kitty':
        return alive(inst, 'kitty')
    return bool(tmux_terminal(inst).tabs(fresh=True))


def kitty_answers(inst):
    try:
        return subprocess.run([inst.kitten, '@', '--to', 'unix:' + inst.sock, 'ls'], capture_output=True,
                              timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def start(inst):
    embedded = inst.terminal_kind == 'embedded'
    if embedded and missing_programs(inst):
        print(missing_programs_message(inst, missing_programs(inst)))
        return 1
    os.makedirs(inst.run_dir, exist_ok=True)
    other = other_terminal(inst)
    if other:      # its sessions would run a second time next to those of the new terminal
        print('The map is running with the other terminal (%s). Stop it first: konvolut stop' % other)
        print('To keep using it, set "terminal": "%s" in %s.'
              % ('kitty' if inst.terminal_kind == 'embedded' else 'embedded', inst.config_path))
        return 1
    if all(alive(inst, n) for n in PROCESSES[inst.terminal_kind]):
        print('The map is already running. Stop it: konvolut stop')
        return 0
    if embedded and not alive(inst, 'ttyd') and port_taken(inst.terminal_port):
        print('Port %d of the terminal is in use by another program. Choose another one: "terminal_port" in %s.'
              % (inst.terminal_port, inst.config_path))
        return 1
    env = clean_env(os.environ)
    # A server left over from an earlier run keeps that run's settings (for example test mode).
    # When the terminal is gone, start the server afresh so every tab gets the current settings.
    if alive(inst, 'server') and not terminal_alive(inst):
        stop_pid(inst, 'server')
    if state.init_home(inst):
        print('Created a new map in %s for the project %s.' % (inst.home, inst.workdir))
    if embedded:
        with open(inst.tmux_conf, 'w', encoding='utf-8') as f:     # read when the tmux server starts
            f.write(tmux_conf_text(inst, env))

    # 1. server
    server_log = os.path.join(inst.run_dir, 'server.log')
    new_server = not alive(inst, 'server')
    if new_server:
        write_pid(inst, 'server', spawn([sys.executable, inst.executable, '--home', inst.home, 'serve'],
                                        server_log, env))
    for _ in range(50):
        if server_answers(inst):
            break
        time.sleep(0.1)
    if not server_answers(inst):
        print('The map server did not come up. Last lines of its log %s:' % server_log)
        for line in tail(server_log):
            print(line)
        try:
            os.remove(pid_path(inst, 'server'))
        except FileNotFoundError:
            pass
        return 1

    if embedded:
        # 2. ttyd: the terminal in the page, with a new access token for each of its runs
        ttyd_log = os.path.join(inst.run_dir, 'ttyd.log')
        if not alive(inst, 'ttyd'):
            make_token(inst.token_path)
            problem = write_ttyd_page(inst, env)
            if problem:
                print('The terminal runs without konvolut\'s page script: %s. Off: Shift+Enter (a new line), the '
                      '"Text copied" note, and typing while the view is scrolled up (scroll down to the end or '
                      'press q first).' % problem)
            write_pid(inst, 'ttyd', spawn(ttyd_argv(inst), ttyd_log, dict(env, KONVOLUT_HOME=inst.home)))
            for _ in range(50):
                if port_answers(inst.terminal_port):
                    break
                time.sleep(0.1)
            if not (alive(inst, 'ttyd') and port_answers(inst.terminal_port)):
                print('The terminal (ttyd) did not come up on port %d. Last lines of its log %s:'
                      % (inst.terminal_port, ttyd_log))
                for line in tail(ttyd_log):
                    print(line)
                return 1
        # 3. a new server makes the default topic current: its session starts
        if new_server:
            default = state.MapState(inst).load()['default']
            try:
                api_post(inst, '/api/focus', {'id': default, 'source': 'canvas'})
            except (OSError, urllib.error.URLError):
                pass
    elif not alive(inst, 'kitty'):
        # 2. dedicated kitty: own class, own socket, own keys; first tab = default topic
        if shutil.which('i3-msg') and not env.get('KONVOLUT_KEEP_WORKSPACE'):
            ws = free_i3_workspace()
            if ws:
                i3('-q', 'workspace number %d' % ws)
                print('Opening on the free workspace %d.' % ws)
        session_file = os.path.join(inst.run_dir, 'first.session')
        first_session_file(inst, session_file)
        try:
            os.remove(inst.sock)
        except FileNotFoundError:
            pass
        write_pid(inst, 'kitty', spawn(kitty_argv(inst, session_file), os.path.join(inst.run_dir, 'kitty.log'), env))
        for _ in range(100):
            if kitty_answers(inst):
                break
            time.sleep(0.1)
        if not kitty_answers(inst):
            print('kitty does not answer on the socket %s. Log: %s' % (inst.sock, os.path.join(inst.run_dir, 'kitty.log')))
            return 1
        # 3. i3: the canvas should open to the right of the terminal
        if shutil.which('i3-msg'):
            for _ in range(50):
                if '"class":"%s"' % TERM_CLASS in i3('-t', 'get_tree'):
                    break
                time.sleep(0.1)
            i3('-q', '[class="^%s$"] focus; [class="^%s$"] split horizontal' % (TERM_CLASS, TERM_CLASS))

    # 4. the page in its own browser window
    if not alive(inst, 'browser'):
        open_browser(inst, env)
    if embedded:
        print('Konvolut started: one window, the terminal of the current topic on the left, the map on the right (%s).'
              % inst.url)
        print('Keys: on the map the arrows, N (new topic), M (hide or show Konvolut) and Ctrl+Alt+Space (keyboard '
              'to the terminal); in the terminal Ctrl+Alt+arrows, Ctrl+Alt+N and Ctrl+Alt+Space (keyboard to the map).')
        print('Closing the window keeps the sessions running: konvolut start opens it again. Stop: konvolut stop')
    else:
        print('Konvolut started: terminal on the left, map on the right (%s).' % inst.url)
        print('Keys: on the map the arrows and N (new topic), in the terminal Ctrl+Alt+arrows and Ctrl+Alt+N. '
              'Stop: konvolut stop')
    return 0


def open_browser(inst, env):
    """Chrome as an app window, else Firefox, both with a profile of their own; else the system's opener."""
    browser_log = os.path.join(inst.run_dir, 'browser.log')

    def chrome(program):
        write_pid(inst, 'browser', spawn([program, '--app=' + inst.url,
                                          '--user-data-dir=' + os.path.join(inst.run_dir, 'chrome'),
                                          '--class=' + CANVAS_CLASS, '--no-first-run', '--no-default-browser-check'],
                                         browser_log, env))
    opener = 'open' if sys.platform == 'darwin' else 'xdg-open'
    if shutil.which('google-chrome'):
        chrome('google-chrome')
    elif shutil.which('firefox'):
        profile = os.path.join(inst.run_dir, 'firefox')
        os.makedirs(profile, exist_ok=True)
        write_pid(inst, 'browser', spawn(['firefox', '--new-instance', '--profile', profile, '--class', CANVAS_CLASS,
                                          '--new-window', inst.url], browser_log, env))
    elif os.path.exists(MAC_CHROME):
        chrome(MAC_CHROME)
    elif shutil.which(opener):
        spawn([opener, inst.url], browser_log, env)      # hands the address over and exits: no pid to keep
        print('Opened the map in your default browser: %s' % inst.url)
    else:
        print('No browser found. Open it by hand: %s' % inst.url)


def stop(inst):
    print('Stopping Konvolut...')
    for name in ('browser', 'kitty', 'ttyd', 'server'):
        stop_pid(inst, name)
    if tmux_terminal(inst).kill_server():
        print('  stopped: tmux server with the topic sessions')
    for path in (inst.sock, inst.tmux_sock, inst.token_path):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    print('Done.')
    return 0


def status(inst):
    if os.path.exists(inst.config_path):
        print('  map folder: %s\n  project folder: %s' % (inst.home, inst.workdir))
    else:
        print('  map folder: %s (there is no map in it yet: konvolut start creates one)' % inst.home)
    print('  terminal: %s' % ('in the map window (tmux and ttyd)' if inst.terminal_kind == 'embedded' else 'kitty window'))
    for name in PROCESSES[inst.terminal_kind]:
        if alive(inst, name):
            print('  %s: running (pid %d)' % (name, read_pid(inst, name)))
        else:
            print('  %s: not running' % name)
    if inst.terminal_kind == 'embedded':
        tabs = tmux_terminal(inst).tabs(fresh=True)
        print('  tmux server: ' + ('running (sessions: %d)' % len(tabs) if tabs else 'not running'))
    try:
        s = json.loads(http_get(inst.url + '/api/state', timeout=5))
        lab = {t['id']: t['label'] for t in s['topics']}
        print('  current topic: %s (%s)' % (lab[s['current']], s['current']))
        print('  topics with an open session: ' + (', '.join(lab[i] for i in s['open']) or 'none'))
        print('  open sessions: %d' % s['sessions'])
        if s.get('launching'):
            print('  starting: ' + lab[s['launching']])
        if s.get('queue'):
            print('  queued: ' + ', '.join(lab[i] for i in s['queue']))
        if s.get('notice'):
            print('  ' + s['notice'])
        print('  connection to the terminal: ' + ('yes' if s['terminal'] else 'no'))
    except (OSError, urllib.error.URLError, ValueError, KeyError):
        print('  the map server does not answer at %s' % inst.url)
    return 0


def ui_request(inst, action):
    try:
        api_post(inst, '/api/ui', {'action': action})
    except (OSError, urllib.error.URLError):
        pass


def new_form(inst):
    """From the topic terminal (Ctrl+Alt+N): open the new-topic form on the canvas and give it the keyboard."""
    ui_request(inst, 'new_topic')
    if inst.terminal_kind == 'kitty':
        i3_focus(CANVAS_CLASS)
    return 0


def focus_map(inst):
    """From the embedded terminal (Ctrl+Alt+Space): the keyboard goes to the map."""
    ui_request(inst, 'focus_map')
    return 0
