"""The instance home: the folder where one map keeps its data, and the map's settings.

The home is taken from --home, else from $KONVOLUT_HOME, else ~/.local/share/konvolut.
It holds:

  config.json   settings, every key optional (see DEFAULTS)
  state.json    the map: topics, coordinates, links, session ids
  cards/        one card per topic: <topic id>.md
  history/      optional: the earlier conversation of a topic as one readable file, <topic id>.md
  data/         visits.json (what the owner has already seen of each topic) and, optionally,
                past_messages.json (imported earlier messages for the reading panel) and
                migrations.json (what each import of an old session did)
  migrate/      work folders of `konvolut migrate` (see migrate.py)
  run/          logs, pid files, the kitty socket, the browser profile, start-up texts and
                settings of topic sessions, what each session has already been told, and
                when each session last got a message from the owner, last finished answering, last
                asked the owner something, and when its Claude Code process started

Environment (overrides config.json):
  KONVOLUT_PORT          port of the map server
  KONVOLUT_DWELL         seconds the owner has to stay on a topic before its session starts
  KONVOLUT_SOCK          kitty remote-control socket
  KONVOLUT_CMD           test mode: run this shell command in a topic tab instead of claude
                         (TOPIC_ID and TOPIC_TITLE are set, the would-be claude command is "$@")
"""
import json
import os
import shutil

from .errors import KonvolutError

DEFAULT_HOME = '~/.local/share/konvolut'

DEFAULTS = {
    'workdir': None,                 # folder the topic sessions run in (your project); default: your home folder
    'claude_projects_dir': '~/.claude/projects',   # where Claude Code keeps session files of all projects
    'claude_session_dir': None,      # this project's session folder, if it cannot be derived from workdir
    'port': 8765,
    'dwell': 1.2,                    # a session starts only for a topic the owner stays on this long
    'claude': None,                  # path of the claude program; default: found on PATH
    'kitty': None,                   # path of kitty; default: found on PATH
    'kitten': None,                  # path of kitten; default: found on PATH
}

REPO_EXECUTABLE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               'bin', 'konvolut')
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')


def resolve_home(arg=None, env=None):
    env = os.environ if env is None else env
    return os.path.abspath(os.path.expanduser(arg or env.get('KONVOLUT_HOME') or DEFAULT_HOME))


def _program(configured, name, fallback):
    if configured:
        return os.path.expanduser(configured)
    return shutil.which(name) or os.path.expanduser(fallback)


class Instance:
    """One map: its home folder, file paths and settings."""

    def __init__(self, home, env=None):
        env = os.environ if env is None else env
        self.home = os.path.abspath(os.path.expanduser(home))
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
        self.hook_log = os.path.join(self.run_dir, 'hook-errors.log')
        self.sock = env.get('KONVOLUT_SOCK') or os.path.join(self.run_dir, 'kitty.sock')
        self.web_dir = WEB_DIR
        self.executable = REPO_EXECUTABLE if os.path.exists(REPO_EXECUTABLE) else (shutil.which('konvolut') or 'konvolut')

        c = self.config
        self.workdir = os.path.abspath(os.path.expanduser(c['workdir'] or '~'))
        self.claude_projects_dir = os.path.expanduser(c['claude_projects_dir'])
        self.claude_session_dir = os.path.expanduser(c['claude_session_dir']) if c['claude_session_dir'] else None
        self.claude = _program(c['claude'], 'claude', '~/.local/bin/claude')
        self.kitty = _program(c['kitty'], 'kitty', '~/.local/kitty.app/bin/kitty')
        self.kitten = _program(c['kitten'], 'kitten', '~/.local/kitty.app/bin/kitten')

        self.test_cmd = env.get('KONVOLUT_CMD') or None
        self.port = int(env.get('KONVOLUT_PORT') or c['port'])
        self.dwell = float(env.get('KONVOLUT_DWELL') or c['dwell'])
        self.url = 'http://127.0.0.1:%d' % self.port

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


def write_default_config(home, workdir):
    """config.json for a new home (kept if there is one already). Returns True if written."""
    path = os.path.join(home, 'config.json')
    if os.path.exists(path):
        return False
    os.makedirs(home, exist_ok=True)
    from .storage import atomic_write
    atomic_write(path, json.dumps({'workdir': os.path.abspath(workdir)}, indent=1) + '\n')
    return True
