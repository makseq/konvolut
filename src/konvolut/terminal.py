"""Where topic sessions run: one terminal tab per topic.

Terminal is the interface the launcher uses. Two implementations:

  TmuxTerminal   the embedded terminal (the default): one tmux session per topic, named by the
                 topic id, on a tmux server of its own (a socket in the run folder). The page shows
                 the current topic's session in a frame served by ttyd; ttyd runs
                 `konvolut term-attach TOPIC TOKEN` for each frame, and attach() lets it in only
                 with the access token of this run.
  KittyTerminal  a dedicated kitty window driven through its remote-control socket; a tab knows
                 its topic through the kitty user variable "topic".

Only TmuxTerminal takes requests (send_request: the map types a request of a card's button into a
topic's session, see delivery.py); kitty would need its own check of the input box first.
"""
import hmac
import itertools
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
    """The terminal window with the topic tabs. takes_requests: send_request works; can_close: close_tab works."""

    takes_requests = False
    can_close = False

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

    def send_request(self, topic_id, text):
        """Types text into the topic's session and submits it, as if the owner had. Returns ('sent', ''),
        ('hold', 'no_box' | 'draft'): it cannot take typed text now, try again later, or ('failed', why)."""
        raise NotImplementedError

    def close_tab(self, topic_id):
        """Ends the topic's session (a deleted topic) and waits a little for its programs to exit. True when they have,
        or it had none."""
        return False


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _with_children(pids):
    """The processes and their children: a pane's shell and the program it runs (claude.topic_command's wrapper and
    Claude Code)."""
    try:
        out = subprocess.run(['ps', '-A', '-o', 'pid=,ppid='], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return list(pids)
    kids = [int(a) for a, b in (line.split() for line in out.splitlines() if len(line.split()) == 2)
            if a.isdigit() and b.isdigit() and int(b) in pids]
    return list(pids) + kids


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

# Claude Code's input box as `capture-pane -p -e` shows it (observed with Claude Code 2.1.334): a rule of
# "─" (it may carry the session's name), a row starting with the prompt sign "❯" and a NO-BREAK SPACE, more
# rows of the text (indented by two spaces), and a closing rule. Dialogs, and copies of past messages in the
# transcript, draw "❯" with a normal space, so the no-break space tells the box apart. Ghost suggestions
# and placeholders ("Press up to edit queued messages") are dim; what the owner typed is not. A text taller
# than the box scrolls in it: the upper rule then reads "─── ↑ 3 more ───", the prompt row is out of sight,
# and the rows shown are the end of the text, where the caret is.
PROMPT = '\u276f\u00a0'
RULE = re.compile(r' *\u2500{3}')
MORE_ABOVE = re.compile(r' *\u2500+ \u2191 \d+ more ')
SGR = re.compile(r'\x1b\[([0-9;:]*)m')
OTHER_ESC = re.compile(r'\x1b(?:\[[0-9;:?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|.)')
PLACEHOLDER = re.compile(r'\[Pasted text #\d+(?: \+\d+ lines?)?\]')


def _rows(capture):
    """[(plain text, text without its dim parts)] of each row; only normal spaces are taken off the right
    (Python's rstrip() would take the no-break space of an empty box too)."""
    rows = []
    for raw in capture.split('\n'):
        plain, bright, dim, pos = [], [], False, 0
        for m in list(SGR.finditer(raw)) + [None]:
            chunk = OTHER_ESC.sub('', raw[pos:m.start() if m else len(raw)])
            plain.append(chunk)
            if not dim:
                bright.append(chunk)
            if m is None:
                break
            pos = m.end()
            codes = m.group(1).split(';') if m.group(1) else ['0']
            i = 0
            while i < len(codes):
                c = codes[i]
                if c in ('38', '48', '58'):         # a colour: its numbers are not attributes ("38;5;2" is green)
                    i += {'5': 3, '2': 5}.get(codes[i + 1] if i + 1 < len(codes) else '', 1)
                    continue
                if c in ('0', '', '22'):
                    dim = False
                elif c == '2':
                    dim = True
                i += 1
        rows.append((''.join(plain).rstrip(' '), ''.join(bright).rstrip(' ')))
    return rows


def input_box(capture):
    """Claude Code's input box in the text of `capture-pane -p -e`: (its text, the part the owner typed: the
    text without its dim parts, cut: the start of the text is scrolled out of the box), the lines joined with
    newlines; None when the screen shows no input box (the session is starting, or shows a dialog or a menu).
    The box is the lowest prompt row right under a rule (or the row under a rule that says more is above), and
    runs to the next rule; without a closing rule it is not the box."""
    rows = _rows(capture)
    for i in range(len(rows) - 1, 0, -1):
        plain, bright = rows[i]
        cut = bool(MORE_ABOVE.match(rows[i - 1][0]))
        if not (plain.startswith(PROMPT) or cut) or not RULE.match(rows[i - 1][0]):
            continue
        text, typed = [], []
        for k, (p, b) in enumerate(rows[i:]):
            if k and RULE.match(p):
                return '\n'.join(text).strip(' \n'), '\n'.join(typed).strip(' \n'), cut
            lead = PROMPT if not k and p.startswith(PROMPT) else '  '      # the prompt sign, or the indent
            text.append(p[2:] if p.startswith(lead) else p)
            typed.append(b[2:] if b.startswith(lead) else b)
        return None
    return None


def _squeezed(s):
    return re.sub(r'\s+', '', s)


# why a request was not sent (TmuxTerminal.send_request), as the page's message bar ends it
DIALOG_OPENED = ('a dialog or a menu opened while the request was being typed, so it was not sent. Look at the '
                 'session: the request\'s text may be in a question\'s answer field or in the input box; remove it '
                 'before pressing Enter there.')
OWNER_TYPED = ('you typed in the session while the request was being typed, so it was not sent: it is left in the '
               'session\'s input')
STAYED = 'it stayed in the input box of the session: press Enter there to send it'
STAYED_WITH_TYPED = ('it stayed in the session\'s input, changed or together with what you typed there, so it was not '
                     'sent: press Enter there to send it, or remove it')


class TmuxFailed(Exception):
    """A tmux command of send_request failed."""


class TmuxTerminal(Terminal):
    """Topic sessions in tmux. "Active" is the topic the page shows: the last one switched to or
    opened in the foreground. attach_wait: seconds a new session waits for the page to attach."""

    takes_requests = True
    can_close = True

    def __init__(self, tmux, sock, conf, attach_wait=5.0):
        self.tmux = tmux
        self.sock = sock
        self.conf = conf
        self.attach_wait = attach_wait
        self.active = None
        self._cache = (0.0, None)
        self._buffers = itertools.count(1)

    def run(self, *args, timeout=5, input=None):
        """(ok, stdout, stderr); ok is None when tmux cannot be run at all. input: the text tmux reads on stdin.
        UTF-8 whatever the locale says: a request's text and the screen's signs are not ASCII."""
        try:
            p = subprocess.run([self.tmux, '-S', self.sock, '-f', self.conf] + list(args), capture_output=True,
                               encoding='utf-8', errors='replace', timeout=timeout,
                               **({'stdin': subprocess.DEVNULL} if input is None else {'input': input}))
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

    def close_tab(self, topic_id, wait=5.0):
        """Ends the topic's tmux session: its programs get SIGHUP. Waits, at most `wait` seconds, until the pane's shell
        and its children (Claude Code) have exited, so nothing of the session writes its files any more."""
        if not TOPIC_ID.fullmatch(topic_id or ''):
            return True
        ok, out, _ = self.run('list-panes', '-s', '-t', '=' + topic_id, '-F', '#{pane_pid}')
        if not ok:
            return ok is False and not self.has_session(topic_id)   # no such session: nothing to end
        pids = _with_children([int(x) for x in out.split() if x.isdigit()])
        self.run('kill-session', '-t', '=' + topic_id)
        self._cache = (0.0, None)
        if self.active == topic_id:
            self.active = None
        end = time.monotonic() + wait
        while True:
            pids = [p for p in pids if _alive(p)]
            if not pids or time.monotonic() >= end:
                return not pids
            time.sleep(0.05)

    def send_request(self, topic_id, text):
        """Pastes text into Claude Code's input box in the topic's session and presses Enter (the recipe observed in
        a live session: docs/design/card-actions.md). A bracketed paste keeps the text one message and nothing in it
        is read as a key. Enter is pressed only right after a look at the screen that shows the box holding exactly
        the request (or Claude Code's placeholder for a long paste), at most twice: an Enter that reached a question
        or a permission dialog instead would answer it. After an Enter the box must show exactly what it showed right
        after the paste for a second Enter; the request changed or among other text there (the Enter was lost and
        the owner typed) fails it, nothing more pressed; anything else is sent. Any tmux command that fails fails
        the request. Never sends Escape, Ctrl+C or Ctrl+S: they interrupt the turn, clear the box or swap
        the owner's draft."""
        pane = '=%s:' % topic_id        # a pane target needs the ":"; "=name" alone names the session

        def tmux(*args, input=None):
            ok, out, err = self.run(*args, input=input)
            if not ok:
                raise TmuxFailed(err or 'tmux %s failed' % args[0])
            return out

        def box():
            return input_box(tmux('capture-pane', '-p', '-e', '-t', pane))

        def holds(b):
            """The box holds the request and nothing else (a box too short for it shows its end)."""
            if b is None:
                return False
            shown, whole = _squeezed(b[1]), _squeezed(text)
            return (shown == whole or bool(PLACEHOLDER.fullmatch(b[1]))
                    or b[2] and len(shown) < len(whole) and whole.endswith(shown) and bool(shown))
        try:
            for look in range(2):
                if look:
                    time.sleep(0.5)                     # a box drawn a moment ago may still lose the Enter
                b = box()                               # (the live screen, also while the owner scrolls)
                if b is None:
                    return 'hold', 'no_box'
                if b[1] or b[2]:                        # a scrolled box has text above, even when the
                    return 'hold', 'draft'              # rows shown are blank
            # copy mode (the owner scrolled) would eat the Enter; left only now, so that a held request does
            # not end the owner's scrolling twice a second
            tmux('copy-mode', '-q', '-t', pane)
            name = 'konvolut-request-%d' % next(self._buffers)
            tmux('load-buffer', '-b', name, '-', input=text)
            try:
                tmux('paste-buffer', '-p', '-d', '-b', name, '-t', pane)
            except TmuxFailed:
                self.run('delete-buffer', '-b', name)
                raise
            time.sleep(0.3)
            b = box()
            if b is None:
                return 'failed', DIALOG_OPENED
            if not holds(b):
                return 'failed', OWNER_TYPED
            # what the box shows of the request; after an Enter only that is still the request (any paste shows a
            # placeholder), and its placeholder, or its first or last 40 characters or the first 40 of what the box
            # showed (the start of the visible end of a box too short for it), among other text are it too
            mine, whole = _squeezed(b[1]), _squeezed(text)
            parts = [mine] if PLACEHOLDER.fullmatch(b[1]) else [whole[:40], whole[-40:], mine[:40]]
            for _ in range(2):
                tmux('send-keys', '-t', pane, 'Enter')
                time.sleep(1.0)
                b = box()
                if b is not None and _squeezed(b[1]) == mine:
                    continue                    # the Enter was lost
                if b is not None and any(part in _squeezed(b[1]) for part in parts):
                    return 'failed', STAYED_WITH_TYPED      # still there, changed or with the owner's text
                return 'sent', ''               # submitted, or queued while the session is busy
            return 'failed', STAYED
        except TmuxFailed as e:
            return 'failed', 'tmux did not take the request: %s' % e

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
