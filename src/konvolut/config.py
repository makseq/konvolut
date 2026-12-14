"""The instance home: the folder where one map keeps its data, and the map's settings.

Each project folder has a map of its own, kept outside the project in BASE (~/.local/share/konvolut),
in a folder named after the project's path (map_name): the map of /p/myproject is
~/.local/share/konvolut/p-myproject. Which map a command uses (choose_home): the folder given with
--home; else the map of the project folder given with --project; else $KONVOLUT_HOME; else the map of
the current folder. A map found from a project folder must belong to it (open_map): when the names of
two paths coincide, the second one gets an error instead of the first one's map. Topic sessions, their
hooks and the terminal are always given the home itself ($KONVOLUT_HOME or --home). A new map gets a
port that no other map in BASE uses (new_port). BASE also holds settings.json, the settings all maps share
(the look of the terminal in the map window, chosen in the page; see settings.py).

The home holds:

  config.json   settings, every key optional (see DEFAULTS)
  state.json    the map: topics, coordinates, links, session ids
  cards/        one card per topic: <topic id>.md
  history/      optional: the earlier conversation of a topic as one readable file, <topic id>.md
  data/         visits.json (what the owner has already seen of each topic) and, optionally,
                past_messages.json (imported earlier messages for the Conversation tab) and
                migrations.json (what each import of an old session did)
  migrate/      work folders of `konvolut migrate` (see migrate.py)
  run/          logs, pid files, the browser profile, start-up texts and settings of topic
                sessions, what each session has already been told, when each session last got
                a message from the owner, last finished answering, last asked the owner something,
                and when its Claude Code process started; for the embedded terminal the tmux socket
                and configuration, the terminal's access token (terminal.token, readable by the
                owner only) and ttyd's page with konvolut's script (ttyd-index.html), for kitty the
                kitty socket

Environment (overrides config.json):
  KONVOLUT_PORT          port of the map server
  KONVOLUT_TERMINAL      "embedded" (topic sessions in tmux, shown in the page through ttyd) or
                         "kitty" (a dedicated kitty window)
  KONVOLUT_TERMINAL_PORT port of ttyd, the embedded terminal (default: the map server's port + 1)
  KONVOLUT_DWELL         seconds the owner has to stay on a topic before its session starts
  KONVOLUT_SOCK          kitty remote-control socket
  KONVOLUT_SETTINGS      the file of the settings shared by all maps, instead of BASE/settings.json (tests and
                         throwaway servers set it, so they never change the real one)
  KONVOLUT_CMD           test mode: run this shell command in a topic tab instead of claude
                         (TOPIC_ID and TOPIC_TITLE are set, the would-be claude command is "$@")
"""
import glob
import hashlib
import json
import os
import re
import shutil
import socket

from .errors import KonvolutError

BASE = '~/.local/share/konvolut'       # the maps of all project folders, one folder each (tests patch it)
NAME_MAX = 40                          # longest map folder name; keeps run/tmux.sock under macOS's 104 bytes
FIRST_PORT, PORT_STEP, PORT_TRIES = 8765, 10, 100     # where a new map looks for its port (new_port)

DEFAULTS = {
    'workdir': None,                 # folder the topic sessions run in (your project); default: your home folder
    'claude_projects_dir': '~/.claude/projects',   # where Claude Code keeps session files of all projects
    'claude_session_dir': None,      # this project's session folder, if it cannot be derived from workdir
    'port': 8765,                    # port of the map server; a new map gets one no other map uses (new_port)
    'dwell': 1.2,                    # a session starts only for a topic the owner stays on this long
    'terminal': 'embedded',          # where topic sessions run: "embedded" (tmux + ttyd, in the page) or "kitty"
    'terminal_port': None,           # port of ttyd; default: port + 1
    'terminal_options': {},          # ttyd client options, merged over TERMINAL_OPTIONS
    'claude': None,                  # path of the claude program; default: found on PATH
    'tmux': None,                    # path of tmux; default: found on PATH
    'ttyd': None,                    # path of ttyd; default: found on PATH
    'kitty': None,                   # path of kitty; default: found on PATH
    'kitten': None,                  # path of kitten; default: found on PATH
}
TERMINALS = ('embedded', 'kitty')
# options of the terminal in the page (xterm.js inside ttyd). scrollback 0: tmux owns the history (the
# terminal shows it on the alternate screen and the wheel scrolls tmux's copy mode), so xterm.js's own
# scrollbar never moves; the page's script (ttyd_page.js) hides it, and with scrollback 0 the fit addon
# gives its width back to the text.
TERMINAL_OPTIONS = {
    'fontSize': 15,
    'fontFamily': 'JetBrains Mono, DejaVu Sans Mono, Menlo, Consolas, monospace',
    'disableLeaveAlert': True,
    'scrollback': 0,
}

REPO_EXECUTABLE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               'bin', 'konvolut')
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')


def _abs(path):
    return os.path.abspath(os.path.expanduser(path))


def map_name(project):
    """The name of a project's map folder: its absolute path with every character other than a Latin
    letter or digit replaced by "-", without "-" at the ends (/p/myproject: p-myproject). When the path
    has any character other than Latin letters, digits, "/", ".", "_" and "-" (a space, a letter of
    another alphabet), or the name is longer than NAME_MAX, the name is cut and ends with 8 characters of
    a hash of the path, so that it stays unique and short. The root folder is "root"."""
    path = _abs(project)
    name = re.sub(r'[^A-Za-z0-9]', '-', path).strip('-')
    if re.search(r'[^A-Za-z0-9/._-]', path) or len(name) > NAME_MAX:
        cut = name[:NAME_MAX - 9].rstrip('-')
        name = (cut + '-' if cut else '') + hashlib.sha1(os.fsencode(path)).hexdigest()[:8]
    return name or 'root'


def project_home(project):
    """The map folder of a project folder."""
    return os.path.join(_abs(BASE), map_name(project))


def choose_home(home=None, project=None, env=None, cwd=None):
    """(the map's home folder, the project folder it was found from, or None when the home was given
    itself): --home, else the map of --project, else $KONVOLUT_HOME, else the map of the current folder.
    Only paths: nothing is read or checked here."""
    env = os.environ if env is None else env
    if home and project:
        raise KonvolutError('Give either --home or --project, not both.')
    if home:
        return _abs(home), None
    if not project and env.get('KONVOLUT_HOME'):
        return _abs(env['KONVOLUT_HOME']), None
    project = _abs(project or cwd or os.getcwd())
    return project_home(project), project


def resolve_home(arg=None, env=None, cwd=None):
    """The home folder a command would use without --project (only the path)."""
    return choose_home(arg, None, env, cwd)[0]


def open_map(home=None, project=None, env=None, cwd=None):
    """The Instance of the map chosen as in choose_home. A map found from a project folder must belong to
    it: when its config.json names another project folder (two paths whose names coincide), it stops."""
    home, project = choose_home(home, project, env, cwd)
    inst = Instance(home, env, project=project)
    if project and os.path.exists(inst.config_path) and inst.workdir != project:
        raise KonvolutError('The map folder %s belongs to the project %s, not to %s (their names coincide). '
                            'Use --home to give this project another folder.' % (home, inst.workdir, project))
    return inst


def executable():
    """The konvolut command: bin/konvolut of this checkout, else the one on PATH."""
    return REPO_EXECUTABLE if os.path.exists(REPO_EXECUTABLE) else (shutil.which('konvolut') or 'konvolut')


def _program(configured, name, fallback):
    if configured:
        return os.path.expanduser(configured)
    return shutil.which(name) or os.path.expanduser(fallback)


class Instance:
    """One map: its home folder, file paths and settings; `project`: the project folder the home was
    found from (see choose_home), None when the home was given itself."""

    def __init__(self, home, env=None, project=None):
        env = os.environ if env is None else env
        self.home = os.path.abspath(os.path.expanduser(home))
        self.project = project
        self.config_path = os.path.join(self.home, 'config.json')
        self.config = dict(DEFAULTS)
        self.config.update(self._read_config())

        self.state_path = os.path.join(self.home, 'state.json')
        self.cards_dir = os.path.join(self.home, 'cards')
        self.history_dir = os.path.join(self.home, 'history')
        self.data_dir = os.path.join(self.home, 'data')
        self.visits_path = os.path.join(self.data_dir, 'visits.json')
        self.past_messages_path = os.path.join(self.data_dir, 'past_messages.json')
        self.run_dir = os.path.join(self.home, 'run')
        self.lock_path = os.path.join(self.run_dir, 'write.lock')
        self.delivered_dir = os.path.join(self.run_dir, 'delivered')
        self.startup_dir = os.path.join(self.run_dir, 'startup')
        self.settings_dir = os.path.join(self.run_dir, 'settings')
        self.activity_dir = os.path.join(self.run_dir, 'activity')
        self.refs_dir = os.path.join(self.run_dir, 'refs')
        self.deleted_dir = os.path.join(self.home, 'deleted')   # what deleted topics leave behind (state.delete_topic)
        self.claude_mod_dir = os.path.join(self.run_dir, 'claude-mod')
        self.hook_log = os.path.join(self.run_dir, 'hook-errors.log')
        self.sock = env.get('KONVOLUT_SOCK') or os.path.join(self.run_dir, 'kitty.sock')
        self.tmux_sock = os.path.join(self.run_dir, 'tmux.sock')
        self.tmux_conf = os.path.join(self.run_dir, 'tmux.conf')
        self.token_path = os.path.join(self.run_dir, 'terminal.token')
        self.settings_path = _abs(env.get('KONVOLUT_SETTINGS') or os.path.join(BASE, 'settings.json'))
        self.web_dir = WEB_DIR
        self.executable = executable()

        c = self.config
        self.workdir = os.path.abspath(os.path.expanduser(c['workdir'] or '~'))
        self.claude_projects_dir = os.path.expanduser(c['claude_projects_dir'])
        self.claude_session_dir = os.path.expanduser(c['claude_session_dir']) if c['claude_session_dir'] else None
        self.claude = _program(c['claude'], 'claude', '~/.local/bin/claude')
        self.kitty = _program(c['kitty'], 'kitty', '~/.local/kitty.app/bin/kitty')
        self.kitten = _program(c['kitten'], 'kitten', '~/.local/kitty.app/bin/kitten')
        self.tmux = _program(c['tmux'], 'tmux', 'tmux')
        self.ttyd = _program(c['ttyd'], 'ttyd', 'ttyd')

        self.test_cmd = env.get('KONVOLUT_CMD') or None
        self.port = int(env.get('KONVOLUT_PORT') or c['port'])
        self.dwell = float(env.get('KONVOLUT_DWELL') or c['dwell'])
        self.url = 'http://127.0.0.1:%d' % self.port
        self.terminal_kind = env.get('KONVOLUT_TERMINAL') or c['terminal']
        if self.terminal_kind not in TERMINALS:
            raise KonvolutError('Unknown terminal "%s" (in %s or $KONVOLUT_TERMINAL): use "embedded" or "kitty".'
                                % (self.terminal_kind, self.config_path))
        self.terminal_port = int(env.get('KONVOLUT_TERMINAL_PORT') or c['terminal_port'] or self.port + 1)
        if not isinstance(c['terminal_options'], dict):
            raise KonvolutError('"terminal_options" in %s must be an object.' % self.config_path)
        self.terminal_options = dict(TERMINAL_OPTIONS, **c['terminal_options'])

    def _read_config(self):
        try:
            with open(self.config_path, encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            raise KonvolutError('Cannot read %s: %s' % (self.config_path, e))
        if not isinstance(data, dict):
            raise KonvolutError('%s must hold a JSON object.' % self.config_path)
        return data

    def session_dir(self):
        """The folder with this project's Claude Code session files."""
        from . import sessions
        return self.claude_session_dir or sessions.project_dir(self.claude_projects_dir, self.workdir)

    def card_path(self, tid):
        return os.path.join(self.cards_dir, tid + '.md')


def taken_ports():
    """The ports the maps in BASE use: of each, "port" (8765 when missing) and "terminal_port" (port + 1
    when missing)."""
    taken = set()
    for path in glob.glob(os.path.join(glob.escape(_abs(BASE)), '*', 'config.json')):
        try:
            with open(path, encoding='utf-8') as f:
                c = json.load(f)
            port = int(c.get('port') or DEFAULTS['port'])
            taken |= {port, int(c.get('terminal_port') or port + 1)}
        except (OSError, ValueError, TypeError, AttributeError):
            continue        # a map whose settings cannot be read says so itself when it is used
    return taken


def port_free(port):
    """True when a program could listen on this port of 127.0.0.1 now."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(('127.0.0.1', port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def new_port():
    """The port of a new map: the first of 8765, 8775, 8785, ... that, with the next one (the terminal's
    port), no other map in BASE uses and nothing listens on now."""
    taken = taken_ports()
    for k in range(PORT_TRIES):
        p = FIRST_PORT + k * PORT_STEP
        if p not in taken and p + 1 not in taken and port_free(p) and port_free(p + 1):
            return p
    raise KonvolutError('Found no free port for a new map between %d and %d: other maps use them all, or other '
                        'programs listen on them. Create the map\'s config.json with a free "port" yourself.'
                        % (FIRST_PORT, FIRST_PORT + (PORT_TRIES - 1) * PORT_STEP + 1))


def write_default_config(home, workdir):
    """config.json for a new home (kept if there is one already): the project folder and a port no other map
    uses (new_port). Returns True if written."""
    path = os.path.join(home, 'config.json')
    if os.path.exists(path):
        return False
    port = new_port()
    os.makedirs(home, exist_ok=True)
    from .storage import atomic_write
    atomic_write(path, json.dumps({'workdir': os.path.abspath(workdir), 'port': port}, indent=1) + '\n')
    return True
