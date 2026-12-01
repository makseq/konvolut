"""Where topic sessions run: one terminal tab per topic.

Terminal is the interface the launcher uses. Two implementations:

  TmuxTerminal   the embedded terminal (the default): one tmux session per topic, named by the
                 topic id, on a tmux server of its own (a socket in the run folder). The page shows
                 the current topic's session in a frame served by ttyd; ttyd runs
                 `konvolut term-attach TOPIC TOKEN` for each frame, and attach() lets it in only
                 with the access token of this run.
  KittyTerminal  a dedicated kitty window driven through its remote-control socket; a tab knows
                 its topic through the kitty user variable "topic".
"""
import hmac
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time

TOPIC_ID = re.compile(r'[a-z0-9_]+')


class Terminal:
    """The terminal window with the topic tabs."""

    def tabs(self, fresh=False):
        """[{index (1-based), id, topic, active}], or None when the terminal is not reachable."""
        raise NotImplementedError

    def switch_to(self, tab):
        """Makes this tab active without pulling the keyboard to the terminal. Returns (ok, error)."""
        raise NotImplementedError

    def open_tab(self, topic_id, tab_title, window_title, cwd, env, argv, keep_focus):
        """Opens a tab running argv. keep_focus: do not switch to it. Returns (ok, error)."""
        raise NotImplementedError

    def raise_window(self):
        """Brings the terminal window to the front (for moves started from the terminal)."""


def i3_focus(window_class):
    if shutil.which('i3-msg'):
        try:
            subprocess.run(['i3-msg', '-q', '[class="^%s$"] focus' % window_class], capture_output=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass


class KittyTerminal(Terminal):
    WINDOW_CLASS = 'konvolut'

    def __init__(self, kitten, sock):
        self.kitten = kitten
        self.sock = sock
        self._cache = (0.0, None)

    def rc(self, *args, timeout=5):
        try:
            p = subprocess.run([self.kitten, '@', '--to', 'unix:' + self.sock] + list(args),
                               capture_output=True, text=True, timeout=timeout)
            return p.returncode == 0, p.stdout, p.stderr.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, '', str(e)

    def tabs(self, fresh=False):
        now = time.time()
        if not fresh and now - self._cache[0] < 0.3:
            return self._cache[1]
        tabs = None
        if os.path.exists(self.sock):
            ok, out, _ = self.rc('ls', timeout=3)
            if ok:
                try:
                    os_windows = json.loads(out)
                    tabs = []
                    for os_win in os_windows[:1]:
                        for i, tab in enumerate(os_win.get('tabs', [])):
                            topic = None
                            for w in tab.get('windows', []):
                                topic = (w.get('user_vars') or {}).get('topic') or topic
                            tabs.append({'index': i + 1, 'id': tab.get('id'), 'topic': topic,
                                         'active': bool(tab.get('is_active'))})
                except (ValueError, AttributeError):
                    tabs = None
        self._cache = (now, tabs)
        return tabs

    def switch_to(self, tab):
        # goto_tab switches the tab inside kitty without pulling focus to the kitty window
        ok, _, err = self.rc('action', 'goto_tab', str(tab['index']))
        if ok:
            self._cache = (0.0, None)
        return ok, err

    def open_tab(self, topic_id, tab_title, window_title, cwd, env, argv, keep_focus):
        args = ['launch', '--type=tab', '--tab-title', tab_title, '--title', window_title, '--cwd', cwd,
                '--var', 'topic=' + topic_id]
        if keep_focus:
            args.append('--keep-focus')
        for k, v in env.items():
            args += ['--env', '%s=%s' % (k, v)]
        ok, _, err = self.rc(*(args + ['--'] + argv), timeout=10)
        self._cache = (0.0, None)
        return ok, err

    def raise_window(self):
        i3_focus(self.WINDOW_CLASS)

    @staticmethod
    def session_file_text(topic_id, tab_title, window_title, cwd, env, argv):
        """A kitty session file with a single tab (used for the first tab when kitty starts)."""
        opts = ['--title', window_title, '--var', 'topic=' + topic_id]
        for k, v in env.items():
            opts += ['--env', '%s=%s' % (k, v)]
        return 'new_tab %s\ncd %s\nlaunch %s %s\n' % (tab_title, shlex.quote(cwd), shlex.join(opts), shlex.join(argv))


# The command of a new tmux session waits until the page has attached to the session (at most
# a few seconds), so that the program starts at the size of its frame and draws its first screen
# once. $0 is the tmux program; inside the session $TMUX names the server and $TMUX_PANE the pane.
WAIT_FOR_CLIENT = ('i=0; while [ "$i" -lt %d ] && '
                   '[ "$("$0" display-message -p -t "$TMUX_PANE" "#{session_attached}" 2>/dev/null)" = 0 ]; '
                   'do sleep 0.1; i=$((i+1)); done; exec "$@"')


class TmuxTerminal(Terminal):
    """Topic sessions in tmux. "Active" is the topic the page shows: the last one switched to or
    opened in the foreground. attach_wait: seconds a new session waits for the page to attach."""

    def __init__(self, tmux, sock, conf, attach_wait=5.0):
        self.tmux = tmux
        self.sock = sock
        self.conf = conf
        self.attach_wait = attach_wait
        self.active = None
        self._cache = (0.0, None)

    def run(self, *args, timeout=5):
        """(ok, stdout, stderr); ok is None when tmux cannot be run at all."""
        try:
            p = subprocess.run([self.tmux, '-S', self.sock, '-f', self.conf] + list(args), capture_output=True,
                               text=True, timeout=timeout, stdin=subprocess.DEVNULL)
            return p.returncode == 0, p.stdout, p.stderr.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, '', str(e)

    def tabs(self, fresh=False):
        """In the order the sessions were opened, the oldest first (the page's tabs above the terminal
        follow it). None only when the tmux program cannot be run or does not answer. No tmux server
        is not an error: tmux exits with its last session and starts again with the next one, so it
        is simply no sessions."""
        now = time.time()
        if not fresh and now - self._cache[0] < 0.3:
            return self._cache[1]
        # tmux lists its sessions by name. Its session id ("$" and a number) grows by one with every
        # session the server makes, so it orders them as they were opened: session_created has whole
        # seconds only, and two sessions often start within one
        ok, out, _ = self.run('list-sessions', '-F', '#{session_id} #{session_name}', timeout=3)
        if ok is None:
            tabs = None
        else:
            listed = []
            for line in out.splitlines() if ok else []:
                sid, _, name = line.partition(' ')
                if TOPIC_ID.fullmatch(name) and sid[1:].isdigit():
                    listed.append((int(sid[1:]), name))
            tabs = [{'index': i + 1, 'id': n, 'topic': n, 'active': n == self.active}
                    for i, (_, n) in enumerate(sorted(listed))]
        self._cache = (now, tabs)
        return tabs

    def switch_to(self, tab):
        self.active = tab['topic']
        self._cache = (0.0, None)
        return True, ''

    def open_tab(self, topic_id, tab_title, window_title, cwd, env, argv, keep_focus):
        cmd = (['sh', '-c', WAIT_FOR_CLIENT % int(self.attach_wait * 10), self.tmux, 'env']
               + ['%s=%s' % kv for kv in env.items()] + list(argv))
        # one shell-quoted string: tmux reads separate arguments with its own parser, where an argument
        # ending in ";" (a topic titled "Garden;") ends the command
        ok, _, err = self.run('new-session', '-d', '-s', topic_id, '-c', cwd, shlex.join(cmd), timeout=10)
        self._cache = (0.0, None)
        if ok and not keep_focus:
            self.active = topic_id
        return bool(ok), err

    def has_session(self, topic_id):
        return bool(TOPIC_ID.fullmatch(topic_id or '')) and self.run('has-session', '-t', '=' + topic_id)[0] is True

    def kill_server(self):
        """Ends every session. True if a tmux server was running."""
        return self.run('kill-server')[0] is True


def make_token(path):
    """A new random access token for the embedded terminal, readable by the owner only."""
    token = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(token + '\n')
    return token


def read_token(path):
    try:
        with open(path, encoding='ascii') as f:
            return f.read().strip() or None
    except (OSError, ValueError):
        return None


def attach(inst, args):
    """`konvolut term-attach TOPIC TOKEN`, run by ttyd for a frame of the page: attaches to exactly
    that topic's session, and only with this run's token. ttyd passes the words of the frame's
    address, so anyone who reaches ttyd can pass anything here."""
    topic, token = (list(args) + ['', ''])[:2]
    stored = read_token(inst.token_path)
    if not stored or not hmac.compare_digest(token.encode('utf-8', 'surrogateescape'), stored.encode('ascii')):
        return refuse('Refused: this terminal address has no valid access token. Reload the map page.')
    term = TmuxTerminal(inst.tmux, inst.tmux_sock, inst.tmux_conf)
    if not TOPIC_ID.fullmatch(topic) or not term.has_session(topic):
        return refuse('Topic %s has no open session.' % (topic if TOPIC_ID.fullmatch(topic) else '(invalid name)'))
    env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
    os.execvpe(inst.tmux, [inst.tmux, '-S', inst.tmux_sock, '-f', inst.tmux_conf, 'attach-session', '-t', '=' + topic],
               env)


def refuse(msg):
    sys.stdout.write(msg + '\n')
    sys.stdout.flush()
    return 1
