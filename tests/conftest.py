"""Shared fixtures: a small invented map (garden, kitchen, attic, shed), a fake terminal and a
real server on an ephemeral port. Nothing here needs Claude, kitty, a browser or the network."""
import datetime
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
from konvolut.terminal import STAYED, Terminal  # noqa: E402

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


# ---------- session file lines in the shapes of real files (Claude Code 2.1.332), cut down ----------

def at(t):
    """Epoch seconds as a session timestamp."""
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat(timespec='milliseconds').replace(
        '+00:00', 'Z')


def jsonl(entries):
    """Lines as Claude Code writes them: compact JSON, one per line."""
    return ''.join(json.dumps(e, ensure_ascii=False, separators=(',', ':')) + '\n' for e in entries)


def tool_use(t, tuid, name, **inp):
    return {'parentUuid': 'p0', 'isSidechain': False, 'type': 'assistant', 'timestamp': at(t),
            'message': {'model': 'claude-opus-5-5', 'role': 'assistant',
                        'content': [{'type': 'tool_use', 'id': tuid, 'name': name, 'input': inp}]}}


def tool_result(t, r, text, tuid='toolu_01', is_error=False):
    block = {'tool_use_id': tuid, 'type': 'tool_result', 'content': text}
    if is_error:
        block['is_error'] = True
    return {'parentUuid': 'p1', 'isSidechain': False, 'type': 'user', 'timestamp': at(t),
            'message': {'role': 'user', 'content': [block]}, 'toolUseResult': r, 'sourceToolAssistantUUID': 'p0'}


def notice(t, ids, status='completed', via='user', event=None):
    """A task notice as one of the three entries that carry it: 'user', 'attachment' or 'queue' (enqueued only)."""
    text = '<task-notification>\n' + ''.join('<task-id>%s</task-id>\n' % i for i in ids)
    text += '<output-file>/tmp/claude-1000/-w/s/tasks/%s.output</output-file>\n' % ids[0]
    text += ('<status>%s</status>\n' % status if status else '') + '<summary>Background command "x" done</summary>\n'
    text += ('<event>%s</event>\n' % event if event else '') + '</task-notification>'
    if via == 'user':
        return {'type': 'user', 'timestamp': at(t), 'origin': {'kind': 'task-notification'}, 'isSidechain': False,
                'message': {'role': 'user', 'content': text}}
    if via == 'attachment':
        return {'type': 'attachment', 'timestamp': at(t), 'isSidechain': False,
                'attachment': {'type': 'queued_command', 'prompt': text, 'commandMode': 'task-notification',
                               'timestamp': at(t)}}
    return {'type': 'queue-operation', 'operation': 'enqueue', 'timestamp': at(t), 'sessionId': 's', 'content': text}


def bash_launch(t, tid):
    return tool_result(t, {'stdout': '', 'stderr': '', 'interrupted': False, 'isImage': False,
                           'noOutputExpected': False, 'backgroundTaskId': tid},
                       'Command running in background with ID: %s. Output is being written to: /tmp/claude-1000/-w/s/'
                       'tasks/%s.output. You will be notified when it completes.' % (tid, tid))


def monitor_launch(t, tid, ms=1800000):
    return tool_result(t, {'taskId': tid, 'timeoutMs': ms, 'persistent': ms == 0},
                       'Monitor started (task %s, timeout %dms). You will be notified on each event.' % (tid, ms))


def agent_launch(t, aid):
    return tool_result(t, {'isAsync': True, 'status': 'async_launched', 'agentId': aid, 'description': 'Review',
                           'outputFile': '/tmp/claude-1000/-w/s/tasks/%s.output' % aid, 'canReadOutputFile': True},
                       [{'type': 'text', 'text': 'Async agent launched successfully.\nagentId: %s' % aid}])


def workflow_launch(t, wid):
    return tool_result(t, {'status': 'async_launched', 'taskId': wid, 'taskType': 'local_workflow',
                           'workflowName': 'review', 'runId': 'wf_0'},
                       'Workflow launched in background. Task ID: ' + wid)


def agent_woken(t, aid):
    r = {'success': True, 'message': 'Resuming agent ' + aid[:7], 'resumedAgentId': aid}
    return tool_result(t, r, [{'type': 'text', 'text': json.dumps(r)}])


def mcp_launch(t, kid):
    blocks = [{'type': 'text', 'text': 'MCP tool "codex/codex" is still running after 120s. It was moved to the '
               'background as task %s and keeps running; you\'ll receive a notification with the result when it '
               'completes. Note: it does not survive exiting this session.' % kid}]
    return tool_result(t, blocks, blocks)


def task_stopped(t, tid):
    r = {'message': 'Successfully stopped task: %s (sleep 600)' % tid, 'task_id': tid, 'task_type': 'local_bash',
         'command': 'sleep 600'}
    return tool_result(t, r, json.dumps(r))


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
    """No test writes into the real Claude Code projects folder or starts the real claude program as a session (only
    tests/test_claude_mod.py runs it, to check the mod)."""
    from konvolut import config
    monkeypatch.setitem(config.DEFAULTS, 'claude_projects_dir', str(tmp_path / 'claude-projects'))
    monkeypatch.setitem(config.DEFAULTS, 'claude', '/bin/true')


@pytest.fixture(autouse=True)
def no_real_maps(tmp_path, monkeypatch):
    """No test reads or writes the owner's maps: the folder of the maps of all projects is a temporary one
    (a test that runs the konvolut command and needs that folder gives the command a temporary HOME)."""
    from konvolut import config
    monkeypatch.setattr(config, 'BASE', str(tmp_path / 'maps'))


@pytest.fixture
def home(tmp_path):
    return write_home(str(tmp_path / 'home'))


@pytest.fixture
def inst(home):
    return Instance(home, env=clean_env(home))


class FakeTerminal(Terminal):
    """Tabs in memory; open_tab records what would have been started, send_request what would have been typed
    (screen: per topic what its session shows, 'box' when not set: the input box, empty; 'draft': the owner's
    text in it; 'none': no box, a dialog or a session starting; 'stuck': the request stays in the box); close_tab
    records the sessions it ended, which end in time unless `ends` is false."""

    takes_requests = True
    can_close = True

    def __init__(self, reachable=True):
        self.reachable = reachable
        self.list = []
        self.opened = []
        self.closed = []
        self.ends = True          # close_tab: the session's programs exit in time
        self.raised = 0
        self.screen = {}
        self.sent = []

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

    def close_tab(self, topic_id):
        self.closed.append(topic_id)
        self.list = [t for t in self.list if t['topic'] != topic_id]
        for i, t in enumerate(self.list):
            t['index'] = i + 1
        return self.ends

    def send_request(self, topic_id, text):
        screen = self.screen.get(topic_id, 'box')
        if screen in ('none', 'draft'):
            return 'hold', 'no_box' if screen == 'none' else 'draft'
        if screen == 'stuck':
            return 'failed', STAYED
        self.sent.append((topic_id, text))
        return 'sent', ''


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
