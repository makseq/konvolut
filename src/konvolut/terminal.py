"""Where topic sessions run: one terminal tab per topic.

Terminal is the interface the launcher uses; KittyTerminal drives a dedicated kitty window
through its remote-control socket. A tab knows its topic through the kitty user variable
"topic".
"""
import json
import os
import shlex
import shutil
import subprocess
import time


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
