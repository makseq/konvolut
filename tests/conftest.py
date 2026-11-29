"""Shared fixtures: a small invented map (garden, kitchen, attic, shed), a fake terminal and a
real server on an ephemeral port. Nothing here needs Claude, kitty, a browser or the network."""
import json
import os
import sys
import threading
import urllib.request

import pytest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from konvolut import cards  # noqa: E402
from konvolut.config import Instance  # noqa: E402
from konvolut.server import App, make_server  # noqa: E402
from konvolut.terminal import Terminal  # noqa: E402

REPO = os.path.dirname(SRC)
EXE = os.path.join(REPO, 'bin', 'konvolut')

TOPICS = [
    # id, label, family, x, y, msg_count
    ('garden', 'Garden', 'outdoor', 200, 200, 9),
    ('kitchen', 'Kitchen', 'indoor', 450, 200, 16),
    ('attic', 'Attic', 'indoor', 450, 450, 4),
    ('shed', 'Shed', 'outdoor', 200, 450, 4),
]
LINKS = [
    {'from': 'kitchen', 'to': 'garden', 'mode': 'full_history'},
    {'from': 'kitchen', 'to': 'attic', 'mode': 'conclusions_only'},
    {'from': 'kitchen', 'to': 'shed', 'mode': 'occasional_reference'},
    {'from': 'garden', 'to': 'kitchen', 'mode': 'conclusions_only'},
]
CARDS = {
    'garden': '''# Garden: beds, soil and watering

## About
Where the beds go and what grows in them.

## Conclusions
- 2026-03-01 · Beds go to the south side.
- 2026-03-04 · The soil is clay: add sand.

## Debts
- [1] open · 2026-03-01 · Buy seeds for carrots.
- [2] done · 2026-03-02 · Measure the beds.
- [3] deferred until 2099-01-01 · 2026-03-03 · Build a greenhouse.

## Inbox
''',
    'kitchen': '''# Kitchen: layout and appliances

## About
Where the oven, the sink and the table go.

## Conclusions
- 2026-03-02 · The oven stays by the window.

## Debts
- [1] open · 2026-03-02 · Order a new tap.

## Inbox
- 2026-03-05 · new · from garden "Garden" · Herbs could grow on the kitchen sill.
''',
    'attic': '''# Attic

## About
(not described yet)

## Conclusions
- 2026-03-03 · Insulate before winter.

## Debts

## Inbox
''',
    'shed': '''# Shed

## About
Tools and the bicycle.

## Conclusions

## Debts
- Oil the hinges.

## Inbox
''',
}


def clean_env(home, **extra):
    """An environment for an Instance or a subprocess that carries nothing from the caller."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('KONVOLUT_', 'TOPIC_', 'CLAUDE'))}
    env['KONVOLUT_HOME'] = home
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env.update(extra)
    return env


def write_home(home, workdir=None):
    os.makedirs(os.path.join(home, 'cards'), exist_ok=True)
    os.makedirs(os.path.join(home, 'history'), exist_ok=True)
    os.makedirs(os.path.join(home, 'data'), exist_ok=True)
    topics = [{'id': i, 'label': l, 'name': cards.parse_card(CARDS[i]).head[0][2:], 'family': f, 'x': x, 'y': y,
               'session': '00000000-0000-4000-8000-%012d' % n, 'msg_count': m, 'history_count': m}
              for n, (i, l, f, x, y, m) in enumerate(TOPICS)]
    st = {'default': 'kitchen', 'canvas': {'width': 880, 'height': 760},
          'families': {'indoor': 'Indoor', 'outdoor': 'Outdoor'}, 'topics': topics, 'links': [dict(l) for l in LINKS]}
    with open(os.path.join(home, 'state.json'), 'w', encoding='utf-8') as f:
        json.dump(st, f, indent=1)
    for tid, text in CARDS.items():
        with open(os.path.join(home, 'cards', tid + '.md'), 'w', encoding='utf-8') as f:
            f.write(text)
    with open(os.path.join(home, 'history', 'garden.md'), 'w', encoding='utf-8') as f:
        f.write('# Garden: earlier conversation\n\n' + 'Owner: where do the beds go?\n' * 50)
    cfg = {'workdir': workdir or home, 'claude_session_dir': os.path.join(home, 'sessions'),
           'claude': '/bin/true', 'dwell': 0}
    with open(os.path.join(home, 'config.json'), 'w', encoding='utf-8') as f:
        json.dump(cfg, f, indent=1)
    return home


@pytest.fixture(autouse=True)
def no_real_claude(tmp_path, monkeypatch):
    """No test writes into the real Claude Code projects folder or runs the real claude program."""
    from konvolut import config
    monkeypatch.setitem(config.DEFAULTS, 'claude_projects_dir', str(tmp_path / 'claude-projects'))
    monkeypatch.setitem(config.DEFAULTS, 'claude', '/bin/true')


@pytest.fixture
def home(tmp_path):
    return write_home(str(tmp_path / 'home'))


@pytest.fixture
def inst(home):
    return Instance(home, env=clean_env(home))


class FakeTerminal(Terminal):
    """Tabs in memory; open_tab records what would have been started."""

    def __init__(self, reachable=True):
        self.reachable = reachable
        self.list = []
        self.opened = []
        self.raised = 0

    def tabs(self, fresh=False):
        if not self.reachable:
            return None
        return [dict(t) for t in self.list]

    def switch_to(self, tab):
        for t in self.list:
            t['active'] = t['index'] == tab['index']
        return True, ''

    def open_tab(self, topic_id, tab_title, window_title, cwd, env, argv, keep_focus):
        self.opened.append({'topic': topic_id, 'title': tab_title, 'cwd': cwd, 'env': env, 'argv': argv,
                            'keep_focus': keep_focus})
        if not keep_focus:
            for t in self.list:
                t['active'] = False
        self.list.append({'index': len(self.list) + 1, 'id': len(self.list) + 100, 'topic': topic_id,
                          'active': not keep_focus})
        return True, ''

    def raise_window(self):
        self.raised += 1


class Server:
    def __init__(self, inst, terminal, launcher_thread=True):
        self.app = App(inst, terminal)
        self.app.start(launcher_thread=launcher_thread)
        self.httpd = make_server(self.app, 0)
        self.url = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url + path, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def raw(self, path):
        with urllib.request.urlopen(self.url + path, timeout=10) as r:
            return r.status, r.headers.get('Content-Type'), r.read()

    def post(self, path, body, ctype='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method='POST', headers={'Content-Type': ctype})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def terminal():
    return FakeTerminal()


@pytest.fixture
def server(inst, terminal):
    s = Server(inst, terminal)
    yield s
    s.close()
