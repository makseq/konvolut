"""Start, stop and status of the three windows-and-processes of a running map:
the map server, a dedicated kitty window (one tab per topic) and the canvas in a browser
app window. Each one is remembered by a pid file in the run folder.

With the i3 window manager the map opens on a free workspace, the terminal on the left and
the canvas on the right (set KONVOLUT_KEEP_WORKSPACE=1 to stay on the current workspace).
"""
import ctypes
import ctypes.util
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import claude, state
from .terminal import KittyTerminal, i3_focus

TERM_CLASS = KittyTerminal.WINDOW_CLASS
CANVAS_CLASS = 'konvolut-canvas'
PROCESSES = ('server', 'kitty', 'browser')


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
            if not (k in ('CLAUDECODE', 'CLAUDE_PID') or k.startswith(('CLAUDE_CODE_', 'KITTY_')))}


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


def kitty_answers(inst):
    try:
        return subprocess.run([inst.kitten, '@', '--to', 'unix:' + inst.sock, 'ls'], capture_output=True,
                              timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def start(inst):
    os.makedirs(inst.run_dir, exist_ok=True)
    if all(alive(inst, n) for n in PROCESSES):
        print('The map is already running. Stop it: konvolut stop')
        return 0
    env = clean_env(os.environ)
    # A server left over from an earlier run keeps that run's settings (for example test mode).
    # When the terminal is gone, start the server afresh so every tab gets the current settings.
    if alive(inst, 'server') and not alive(inst, 'kitty'):
        stop_pid(inst, 'server')
    if state.init_home(inst):
        print('Created a new map in %s.' % inst.home)

    # 1. server
    server_log = os.path.join(inst.run_dir, 'server.log')
    if not alive(inst, 'server'):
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

    # 2. dedicated kitty: own class, own socket, own keys; first tab = default topic
    if not alive(inst, 'kitty'):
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

    # 4. canvas in its own browser window
    browser_log = os.path.join(inst.run_dir, 'browser.log')
    if alive(inst, 'browser'):
        pass
    elif shutil.which('google-chrome'):
        write_pid(inst, 'browser', spawn(['google-chrome', '--app=' + inst.url,
                                          '--user-data-dir=' + os.path.join(inst.run_dir, 'chrome'),
                                          '--class=' + CANVAS_CLASS, '--no-first-run', '--no-default-browser-check'],
                                         browser_log, env))
    elif shutil.which('firefox'):
        profile = os.path.join(inst.run_dir, 'firefox')
        os.makedirs(profile, exist_ok=True)
        write_pid(inst, 'browser', spawn(['firefox', '--new-instance', '--profile', profile, '--class', CANVAS_CLASS,
                                          '--new-window', inst.url], browser_log, env))
    else:
        print('No browser found. Open it by hand: %s' % inst.url)
    print('Konvolut started: terminal on the left, map on the right (%s).' % inst.url)
    print('Keys: on the map the arrows and N (new topic), in the terminal Ctrl+Alt+arrows and Ctrl+Alt+N. '
          'Stop: konvolut stop')
    return 0


def stop(inst):
    print('Stopping Konvolut...')
    for name in ('browser', 'kitty', 'server'):
        stop_pid(inst, name)
    try:
        os.remove(inst.sock)
    except FileNotFoundError:
        pass
    print('Done.')
    return 0


def status(inst):
    for name in PROCESSES:
        if alive(inst, name):
            print('  %s: running (pid %d)' % (name, read_pid(inst, name)))
        else:
            print('  %s: not running' % name)
    try:
        s = json.loads(http_get(inst.url + '/api/state', timeout=5))
        lab = {t['id']: t['label'] for t in s['topics']}
        print('  current topic: %s (%s)' % (lab[s['current']], s['current']))
        print('  open tabs: ' + (', '.join(lab[i] for i in s['open']) or 'none'))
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


def new_form(inst):
    """From the topic terminal (Ctrl+Alt+N): open the new-topic form on the canvas and give it the keyboard."""
    try:
        api_post(inst, '/api/ui', {'action': 'new_topic'})
    except (OSError, urllib.error.URLError):
        pass
    i3_focus(CANVAS_CLASS)
    return 0
