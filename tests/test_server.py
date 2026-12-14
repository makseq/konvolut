import datetime
import json
import os
import posixpath
import re
import shutil
import subprocess
import threading
import time
import urllib.request

import pytest

from konvolut import cards, context, delivery, launcher, sessions
from konvolut.config import Instance
from konvolut.state import MapState, create_topic
from konvolut.storage import atomic_write

from conftest import (FakeTerminal, Server, bash_launch, clean_env, jsonl, monitor_launch, notice, tool_result,
                      tool_use)

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'session.jsonl')
STATE_KEYS = {'version', 'default', 'canvas', 'families', 'modes', 'topics', 'links', 'current', 'history_count',
              'open', 'open_in_order', 'project', 'terminal', 'launching', 'queue', 'sessions', 'notice', 'ui', 'term', 'settings',
              'requests'}
TOPIC_KEYS = {'id', 'label', 'name', 'family', 'color', 'x', 'y', 'msg_count', 'neighbours', 'open', 'unread', 'card',
              'working', 'waiting', 'background', 'replied', 'replied_at'}
CARD_KEYS = {'ok', 'id', 'label', 'name', 'family', 'about', 'file', 'sig', 'last_visit', 'today', 'conclusions',
             'debts', 'notes', 'sees', 'seen_by'}


def make(home, terminal=None, **env):
    return Server(Instance(home, env=clean_env(home, **env)), terminal or FakeTerminal())


def wait_for(cond, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_state_shape(server):
    code, st = server.get('/api/state')
    assert code == 200 and set(st) == STATE_KEYS
    assert all(set(t) == TOPIC_KEYS for t in st['topics'])
    assert st['current'] == 'kitchen' and st['terminal'] is True and st['sessions'] == 0
    assert st['modes']['full_history'] == 'sees everything'
    assert st['notice'] == 'Topic "Kitchen" has no open session. Click its dot to start it.'
    by = {t['id']: t for t in st['topics']}
    assert (by['garden']['open'], by['kitchen']['unread'], by['shed']['open']) == (1, 1, 1)
    assert by['kitchen']['neighbours'] == {'left': 'garden', 'right': None, 'up': None, 'down': 'attic'}
    assert st['ui']['n'] == 0 and st['requests'] == {}


def test_state_project_name(server):
    # the header shows the project folder the sessions run in; nothing when they run in the home folder
    assert server.get('/api/state')[1]['project'] == os.path.basename(server.app.inst.workdir)
    server.app.inst.workdir = os.path.abspath(os.path.expanduser('~'))
    assert server.get('/api/state')[1]['project'] == ''

def test_card_view(server):
    code, c = server.get('/api/card?id=kitchen')
    assert code == 200 and set(c) == CARD_KEYS
    assert c['about'] == 'Where the oven, the sink and the table go.'
    assert [(s['to'], s['mode']) for s in c['sees']] == [('garden', 'full_history'), ('attic', 'conclusions_only'),
                                                        ('shed', 'occasional_reference')]
    assert [(s['from'], s['mode']) for s in c['seen_by']] == [('garden', 'conclusions_only')]
    assert c['notes'][0]['from_label'] == 'Garden' and c['notes'][0]['status'] == 'new'
    assert not any(x['new'] for k in ('conclusions', 'debts', 'notes', 'sees', 'seen_by') for x in c[k])
    assert server.get('/api/card?id=pond')[0] == 404
    code, g = server.get('/api/card?id=garden')
    assert [(d['num'], d['state']) for d in g['debts']] == [(1, 'open'), (2, 'done'), (3, 'deferred')]


def test_history(home, inst):
    os.makedirs(inst.session_dir(), exist_ok=True)
    shutil.copy(FIXTURE, os.path.join(inst.session_dir(), '00000000-0000-4000-8000-000000000000.jsonl'))
    past = {'topics': {'garden': [{'msg': 'old1', 'session': 'old', 'num': 1, 'ts': '2026-01-01T10:00', 'gist': 'Beds',
                                   'unsure': False, 'own': True, 'other': 'kitchen', 'user': 'Q', 'asst': 'A',
                                   'summary': False}]},
            'sessions': {'old': {'short': 'old No. {n}', 'title': 'message {n} of the old session'}}}
    with open(inst.past_messages_path, 'w') as f:
        json.dump(past, f)
    s = make(home)
    try:
        code, h = s.get('/api/history?id=garden')
        assert code == 200 and h['seeded'] is True and h['messages'] == past['topics']['garden']
        assert h['session_labels'] == past['sessions'] and len(h['new_work']) == 5
        assert s.get('/api/history?id=kitchen')[1]['messages'] == []
        assert s.get('/api/history?id=pond')[0] == 404
        s.post('/api/focus', {'id': 'garden'})
        assert s.get('/api/state')[1]['history_count'] == 6
    finally:
        s.close()


def test_imported_archive_is_reloaded_when_it_changes(home, inst):
    """An import while the server runs: the Conversation tab shows the new archive without a restart."""
    s = make(home)
    try:
        assert s.get('/api/history?id=garden')[1]['messages'] == []
        msg = {'msg': 'imp1', 'session': 'imp', 'num': 1, 'ts': '2026-03-01T10:00:00', 'gist': 'Beds', 'unsure': False,
               'own': True, 'other': '', 'user': 'Q', 'asst': 'A', 'summary': False}
        atomic_write(inst.past_messages_path, json.dumps({'topics': {'garden': [msg]},
                                                          'sessions': {'imp': {'short': 'spring #{n}'}}}))
        h = s.get('/api/history?id=garden')[1]
        assert h['messages'] == [msg] and h['session_labels'] == {'imp': {'short': 'spring #{n}'}} and h['seeded']
        atomic_write(inst.past_messages_path, json.dumps({'topics': {'garden': [msg, dict(msg, msg='imp2', num=2)]}}))
        assert [m['num'] for m in s.get('/api/history?id=garden')[1]['messages']] == [1, 2]
        os.remove(inst.past_messages_path)
        assert s.get('/api/history?id=garden')[1]['messages'] == []
    finally:
        s.close()


def test_focus_queue_start_and_switch(home):
    term = FakeTerminal()
    s = make(home, term)
    try:
        code, r = s.post('/api/focus', {'id': 'garden', 'source': 'canvas'})
        assert r == {'ok': True, 'action': 'queued', 'current': 'garden'}
        assert wait_for(lambda: len(term.opened) == 1)
        o = term.opened[0]
        assert o['topic'] == 'garden' and o['keep_focus'] is False and o['cwd'] == s.app.inst.workdir
        assert o['env'] == {'TOPIC_ID': 'garden', 'TOPIC_TITLE': 'Garden', 'KONVOLUT_HOME': home}
        assert o['argv'][:2] == ['bash', '-c'] and o['argv'][3:7] == ['topic', '/bin/true', '-n', 'Garden']
        assert wait_for(lambda: s.get('/api/state')[1]['launching'] is None)
        assert s.post('/api/focus', {'id': 'kitchen'})[1]['action'] == 'queued'
        assert wait_for(lambda: len(term.opened) == 2)
        assert wait_for(lambda: s.get('/api/state')[1]['launching'] is None)
        st = s.get('/api/state')[1]
        assert st['open'] == ['garden', 'kitchen'] and st['sessions'] == 2 and st['notice'] is None
        assert s.post('/api/focus', {'id': 'garden', 'source': 'terminal'})[1]['action'] == 'switched'
        assert term.raised == 1
        # no cap on open sessions: every topic gets its own, and so does a new one
        for n, tid in enumerate(('attic', 'shed'), 3):
            assert s.post('/api/focus', {'id': tid})[1]['action'] == 'queued'
            assert wait_for(lambda: len(term.opened) == n)
        r = s.post('/api/topic/create', {'name': 'Pantry', 'mode': 'none', 'from': 'shed'})[1]
        assert r['action'] == 'queued' and wait_for(lambda: len(term.opened) == 5)
        assert [o['topic'] for o in term.opened] == ['garden', 'kitchen', 'attic', 'shed', 'pantry']
        assert wait_for(lambda: s.get('/api/state')[1]['sessions'] == 5)
        assert s.post('/api/focus', {'id': 'pond'})[1] == {'ok': False, 'message': 'No such topic: pond',
                                                           'current': 'pantry'}
    finally:
        s.close()


def test_open_sessions_keep_the_terminals_order(home):
    """The state lists the open sessions in the terminal's order (tmux: as they were opened), not by name,
    and says so: the page's tabs above the terminal follow it."""
    term = FakeTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'shed', 'active': False},
                 {'index': 2, 'id': 2, 'topic': 'kitchen', 'active': False},
                 {'index': 3, 'id': 3, 'topic': 'pond', 'active': False},        # not a topic of the map
                 {'index': 4, 'id': 4, 'topic': 'attic', 'active': True}]
    s = make(home, term)
    try:
        st = s.get('/api/state')[1]
        assert st['open'] == ['shed', 'kitchen', 'attic'] and st['open_in_order'] is True and st['sessions'] == 3
        assert s.post('/api/focus', {'id': 'garden', 'source': 'canvas'})[1]['action'] == 'queued'
        assert wait_for(lambda: s.get('/api/state')[1]['open'] == ['shed', 'kitchen', 'attic', 'garden'])
    finally:
        s.close()


def test_a_tab_switched_in_the_terminal_moves_the_canvas(home):
    term = FakeTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'garden', 'active': False},
                 {'index': 2, 'id': 2, 'topic': 'shed', 'active': True}]
    s = make(home, term)
    try:
        assert s.get('/api/state')[1]['current'] == 'shed'
    finally:
        s.close()


class SlowListTerminal(FakeTerminal):
    """The tab list of a page poll arrives late, as `kitten @ ls` can."""

    def tabs(self, fresh=False):
        tabs = super().tabs(fresh)
        if not fresh:
            time.sleep(0.8)
        return tabs


def test_a_tab_opening_during_a_poll_keeps_the_current_topic(home):
    term = SlowListTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'kitchen', 'active': True}]
    s = make(home, term, KONVOLUT_DWELL='0.5')
    try:
        s.get('/api/state')
        s.post('/api/focus', {'id': 'garden'})        # garden's tab opens 0.5 s later,
        time.sleep(0.25)
        st = s.get('/api/state')[1]                   # while this poll's tab list is on its way
        assert st['current'] == 'garden' and wait_for(lambda: term.opened)
    finally:
        s.close()


class TopicCreatedDuringListTerminal(FakeTerminal):
    """A session command creates a topic while the tab list of a page poll is on its way."""

    def __init__(self, inst):
        super().__init__()
        self.inst = inst

    def tabs(self, fresh=False):
        if self.inst:
            create_topic(self.inst, 'Pantry', '', None, 'kitchen')
            self.inst = None
        return super().tabs(fresh)


def test_a_state_answer_never_pairs_old_topics_with_a_new_version(home, inst):
    s = make(home, TopicCreatedDuringListTerminal(inst))
    try:
        first, second = s.get('/api/state')[1], s.get('/api/state')[1]
        assert [t['id'] for t in second['topics']][-1] == 'pantry'
        # the page rebuilds its points only when the version changes: the same version must mean the same topics
        assert first['version'] != second['version'] or first['topics'] == second['topics']
    finally:
        s.close()


def test_skips_topics_passed_through(home):
    term = FakeTerminal()
    s = make(home, term, KONVOLUT_DWELL='0.4')
    try:
        s.post('/api/focus', {'id': 'garden'})
        s.post('/api/move', {'dir': 'down'})          # garden -> shed before garden's session started
        assert wait_for(lambda: len(term.opened) == 1)
        time.sleep(0.3)
        assert [o['topic'] for o in term.opened] == ['shed']
    finally:
        s.close()


def test_no_terminal(home):
    s = make(home, FakeTerminal(reachable=False))
    try:
        assert s.post('/api/focus', {'id': 'garden'})[1] == {'ok': True, 'action': 'no_terminal', 'current': 'garden'}
        st = s.get('/api/state')[1]
        assert st['terminal'] is False and st['notice'] is None and st['current'] == 'garden'
        assert s.post('/api/move', {'dir': 'up'})[1]['message'] == 'There are no topics in that direction.'
        assert s.post('/api/move', {'dir': 'right'})[1]['current'] == 'kitchen'
        assert s.post('/api/move', {'dir': 'sideways'})[1]['ok'] is False
    finally:
        s.close()


def test_create_place_and_links(server, terminal):
    code, r = server.post('/api/topic/create', {'name': 'Pantry', 'thought': 'Jars\nand flour', 'mode': 'all_wrong',
                                                'from': 'kitchen'})
    assert r == {'ok': False, 'message': 'Unknown link mode: all_wrong', 'current': 'kitchen'}
    code, r = server.post('/api/topic/create', {'name': 'Pantry', 'thought': 'Jars\nand flour', 'mode': 'full_history',
                                                'from': 'kitchen'})
    assert r['ok'] and r['id'] == 'pantry' and r['action'] == 'queued' and r['message'] == 'Created topic "Pantry".'
    st = server.get('/api/state')[1]
    t = next(x for x in st['topics'] if x['id'] == 'pantry')
    assert (t['family'], st['current']) == ('indoor', 'pantry') and {'from': 'pantry', 'to': 'kitchen',
                                                                     'mode': 'full_history'} in st['links']
    c = server.get('/api/card?id=pantry')[1]
    assert c['about'] == 'Jars\nand flour' and not any(x['new'] for x in c['sees'])
    assert not any(x['new'] for x in server.get('/api/card?id=kitchen')[1]['seen_by'])
    assert server.post('/api/topic/place', {'id': 'pantry', 'x': 5000, 'y': -5})[1] == {
        'ok': True, 'id': 'pantry', 'x': 856, 'y': 24, 'current': 'pantry'}
    assert server.post('/api/topic/place', {'id': 'pantry', 'x': 'left'})[1]['ok'] is False
    assert server.post('/api/link/set', {'from': 'attic', 'to': 'attic', 'mode': 'full_history'})[1]['message'] == \
        'A topic cannot look at itself.'
    assert server.post('/api/link/set', {'from': 'attic', 'to': 'shed', 'mode': 'x'})[1]['message'] == 'Unknown link mode.'
    assert server.post('/api/link/set', {'from': 'attic', 'to': 'shed', 'mode': 'occasional_reference'})[1]['ok']
    assert server.post('/api/link/set', {'from': 'attic', 'to': 'shed', 'mode': 'conclusions_only'})[1]['ok']
    links = server.get('/api/state')[1]['links']
    assert [l for l in links if l['from'] == 'attic'] == [{'from': 'attic', 'to': 'shed', 'mode': 'conclusions_only'}]
    assert not any(x['new'] for x in server.get('/api/card?id=attic')[1]['sees'])
    assert server.post('/api/link/remove', {'from': 'attic', 'to': 'shed'})[1]['ok']
    assert not [l for l in server.get('/api/state')[1]['links'] if l['from'] == 'attic']


def test_topic_colour(server, inst):
    """A topic's own colour: set, cleared, refused when it is no index into the page's palette; the map's topics
    and both link lists of a card carry it, and the map version changes, so the page draws the map anew."""
    def saved():
        with open(inst.state_path, encoding='utf-8') as f:
            return {t['id']: t for t in json.load(f)['topics']}

    def colours():
        return {t['id']: t['color'] for t in server.get('/api/state')[1]['topics']}

    # the fixture's state.json has no colours: every topic keeps its family's
    assert not any('color' in t for t in saved().values())
    assert colours() == {'garden': None, 'kitchen': None, 'attic': None, 'shed': None}
    v0 = server.get('/api/state')[1]['version']
    assert server.post('/api/topic/color', {'id': 'garden', 'color': 6})[1] == {
        'ok': True, 'id': 'garden', 'color': 6, 'current': 'kitchen'}
    assert saved()['garden']['color'] == 6 and colours()['garden'] == 6
    assert server.get('/api/state')[1]['version'] != v0
    # kitchen sees garden, garden looks at kitchen
    assert [(x['to'], x['color']) for x in server.get('/api/card?id=kitchen')[1]['sees']] == [
        ('garden', 6), ('attic', None), ('shed', None)]
    assert [(x['from'], x['color']) for x in server.get('/api/card?id=kitchen')[1]['seen_by']] == [('garden', 6)]
    # a new topic next to it gets the family (and its colour), not the topic's own colour
    pid = server.post('/api/topic/create', {'name': 'Meadow', 'mode': 'none', 'from': 'garden'})[1]['id']
    meadow = next(t for t in server.get('/api/state')[1]['topics'] if t['id'] == pid)
    assert (meadow['family'], meadow['color']) == ('outdoor', None) and 'color' not in saved()[pid]
    assert server.post('/api/topic/color', {'id': 'garden', 'color': 0})[1]['ok']   # the first colour is one too
    assert saved()['garden']['color'] == 0 and colours()['garden'] == 0
    v1 = server.get('/api/state')[1]['version']
    for bad in (True, False, '3', 3.0, 1.5, -1, 8, 100, [2], {'n': 2}):
        r = server.post('/api/topic/color', {'id': 'garden', 'color': bad})[1]
        assert r['ok'] is False, bad
        assert r['message'] == 'A colour is a whole number from 0 to 7, or null for the family\'s colour.'
    assert server.post('/api/topic/color', {'id': 'garden'})[1]['ok'] is False
    assert server.post('/api/topic/color', {'id': 'pond', 'color': 1})[1]['message'] == 'No such topic: pond'
    assert saved()['garden']['color'] == 0 and server.get('/api/state')[1]['version'] == v1
    assert server.post('/api/topic/color', {'id': 'garden', 'color': None})[1]['ok']
    assert 'color' not in saved()['garden'] and colours()['garden'] is None
    assert server.get('/api/card?id=kitchen')[1]['sees'][0]['color'] is None
    # one written into state.json by hand that is no index into the palette: the family's colour
    MapState(inst).update(lambda st: st['topics'][0].update(color='red'))
    assert saved()['garden']['color'] == 'red' and colours()['garden'] is None
    assert server.get('/api/card?id=kitchen')[1]['sees'][0]['color'] is None


def test_rename_topic(server, inst):
    """A new full name: in state.json and on the card's title line. The short name the map shows follows when it was the
    old name's own shortening (Attic) and stays when it was chosen apart from the name (Garden)."""
    def saved():
        with open(inst.state_path, encoding='utf-8') as f:
            return {t['id']: (t['label'], t['name']) for t in json.load(f)['topics']}

    def title(tid):
        with open(inst.card_path(tid), encoding='utf-8') as f:
            return f.readline().rstrip('\n')

    v0 = server.get('/api/state')[1]['version']
    assert server.post('/api/topic/rename', {'id': 'attic', 'name': '  Loft  and   boxes '})[1] == {
        'ok': True, 'id': 'attic', 'name': 'Loft and boxes', 'label': 'Loft and boxes', 'current': 'kitchen'}
    assert saved()['attic'] == ('Loft and boxes', 'Loft and boxes') and title('attic') == '# Loft and boxes'
    assert server.get('/api/state')[1]['version'] != v0
    # a long name: the short name is its shortening
    long = 'Loft, boxes, the old lamps and the winter clothes'
    assert server.post('/api/topic/rename', {'id': 'attic', 'name': long})[1]['label'] == 'Loft, boxes, the old…'
    # Garden's short name is its own: it stays
    assert server.post('/api/topic/rename', {'id': 'garden', 'name': 'Garden and orchard'})[1]['label'] == 'Garden'
    assert saved()['garden'] == ('Garden', 'Garden and orchard') and title('garden') == '# Garden and orchard'
    c = server.get('/api/card?id=garden')[1]
    assert (c['name'], len(c['conclusions']), len(c['debts'])) == ('Garden and orchard', 2, 3)   # the card is intact
    # the links of other cards carry the new name
    assert [x['name'] for x in server.get('/api/card?id=kitchen')[1]['sees'] if x['to'] == 'garden'] == [
        'Garden and orchard']
    v1 = server.get('/api/state')[1]['version']
    for bad, why in (('', 'A topic needs a name.'), ('  \n ', 'A topic needs a name.'),
                     ('x' * 201, 'The name is too long: at most 200 characters.')):
        assert server.post('/api/topic/rename', {'id': 'garden', 'name': bad})[1] == {
            'ok': False, 'message': why, 'current': 'kitchen'}
    assert server.post('/api/topic/rename', {'id': 'pond', 'name': 'Pond'})[1]['message'] == 'No such topic: pond'
    assert server.get('/api/state')[1]['version'] == v1


def test_delete_topic(inst, home):
    """A deleted topic leaves the map with its links; its card and imported conversation are kept in deleted/<id>/ with
    the topic as state.json had it; its session in the terminal ends and the map's marks of it go; Claude Code's files
    of its own conversation go only when asked, those of a conversation it went on in never. A current topic gives way
    to a neighbour. The id is not given again."""
    term = FakeTerminal()
    server = make(home, term)
    try:
        sd = inst.session_dir()
        os.makedirs(sd)
        own = {t['id']: t['session'] for t in MapState(inst).load()['topics']}
        fork = '00000000-0000-4000-8000-00000000f0f0'     # where kitchen's session went on after a /bg
        for sid in list(own.values()) + [fork]:
            with open(sessions.session_path(sd, sid), 'w') as f:
                f.write('{}\n')
        os.makedirs(os.path.join(sd, own['kitchen'], 'subagents'))
        context.record_activity(inst, 'kitchen', 'start', {'offset': 0, 'session': fork})
        context.record_activity(inst, 'kitchen', 'prompt')
        context.record_activity(inst, 'garden', 'stop')
        os.makedirs(inst.settings_dir, exist_ok=True)
        with open(os.path.join(inst.settings_dir, 'kitchen.json'), 'w') as f:
            f.write('{}')
        server.post('/api/focus', {'id': 'kitchen', 'source': 'canvas'})
        assert wait_for(lambda: [x['topic'] for x in term.list] == ['kitchen'])

        # garden: not open, its session kept
        r = server.post('/api/topic/delete', {'id': 'garden'})[1]
        folder = os.path.join(inst.deleted_dir, 'garden')
        assert r == {'ok': True, 'id': 'garden', 'folder': folder, 'session_deleted': False, 'current': 'kitchen',
                     'message': 'Deleted topic "Garden". Its card is kept in %s.' % folder}
        st = server.get('/api/state')[1]
        assert [t['id'] for t in st['topics']] == ['kitchen', 'attic', 'shed']
        assert not any('garden' in (l['from'], l['to']) for l in st['links'])
        assert sorted(os.listdir(folder)) == ['card.md', 'history.md', 'topic.json']
        assert not os.path.exists(inst.card_path('garden'))
        assert not os.path.exists(os.path.join(inst.history_dir, 'garden.md'))
        with open(os.path.join(folder, 'topic.json'), encoding='utf-8') as f:
            kept = json.load(f)
        assert kept['topic']['id'] == 'garden' and kept['topic']['session'] == own['garden']
        assert [(l['from'], l['to']) for l in kept['links']] == [('kitchen', 'garden'), ('garden', 'kitchen')]
        assert cards.parse_card(open(os.path.join(folder, 'card.md'), encoding='utf-8').read()).items('debts')
        assert os.path.exists(sessions.session_path(sd, own['garden'])) and term.closed == []
        assert context.activity_mark(inst, 'garden', 'stop') is None and context.activity_time(inst, 'garden', 'stop') is None
        assert server.get('/api/card?id=garden')[0] == 404
        assert server.post('/api/focus', {'id': 'garden', 'source': 'canvas'})[1]['ok'] is False

        # kitchen: current and open, its own session deleted too; the conversation it went on in (after a /bg, run
        # outside the terminal, or another topic's it resumed) is kept and named
        context.record_activity(inst, 'kitchen', 'ask', {'offset': 0, 'session': own['attic']})
        r = server.post('/api/topic/delete', {'id': 'kitchen', 'session': True})[1]
        assert r['ok'] and r['session_deleted'] is True and r['current'] == 'attic'   # its neighbour below
        assert r['message'].endswith(' Its Claude Code session was deleted too. Its conversation went on in Claude '
                                     'Code session %s, %s (after /clear or /bg); that one is kept.' % (fork, own['attic']))
        assert term.closed == ['kitchen']
        assert not os.path.exists(sessions.session_path(sd, own['kitchen']))
        assert not os.path.exists(os.path.join(sd, own['kitchen']))
        assert os.path.exists(sessions.session_path(sd, fork))
        assert all(os.path.exists(sessions.session_path(sd, own[t])) for t in ('garden', 'attic', 'shed'))
        assert not any(os.path.exists(context.activity_path(inst, 'kitchen', k)) for k in ('start', 'prompt', 'ask'))
        assert not os.path.exists(os.path.join(inst.settings_dir, 'kitchen.json'))
        st = server.get('/api/state')[1]
        assert st['current'] == 'attic' and st['default'] == 'attic' and st['links'] == []
        assert MapState(inst).load()['default'] == 'attic'

        # attic's session went on in pond's conversation (a /resume of it there): pond's file stays
        pond = server.post('/api/topic/create', {'name': 'Pond', 'mode': 'none', 'from': 'attic'})[1]['id']
        sid = next(t['session'] for t in MapState(inst).load()['topics'] if t['id'] == pond)
        with open(sessions.session_path(sd, sid), 'w') as f:
            f.write('{}\n')
        context.record_activity(inst, 'attic', 'start', {'offset': 0, 'session': sid})
        r = server.post('/api/topic/delete', {'id': pond, 'session': True})[1]
        assert r['ok'] and r['session_deleted'] is False
        assert r['message'].endswith(' Its Claude Code session is kept: the session of "Attic" goes on in it.')
        assert os.path.exists(sessions.session_path(sd, sid))

        # a session that does not end in time keeps its files
        server.post('/api/focus', {'id': 'shed', 'source': 'canvas'})
        assert wait_for(lambda: 'shed' in [x['topic'] for x in term.list])
        term.ends = False
        r = server.post('/api/topic/delete', {'id': 'shed', 'session': True})[1]
        assert r['ok'] and r['session_deleted'] is False and r['current'] == 'attic'
        assert r['message'].endswith(' Its Claude Code session is kept: it did not end in time.')
        assert os.path.exists(sessions.session_path(sd, own['shed']))

        # a terminal that does not answer: the session cannot be ended, the topic stays
        term.reachable = False
        r = server.post('/api/topic/delete', {'id': 'attic', 'session': True})[1]
        assert r['ok'] is False and r['message'] == ('The map terminal does not answer, so the session of "Attic" '
                                                     'cannot be ended: try again in a moment.')
        assert os.path.exists(inst.card_path('attic')) and os.path.exists(sessions.session_path(sd, own['attic']))
        term.reachable = True

        # the last topic stays; a deleted topic's id is not given to a new one
        r = server.post('/api/topic/delete', {'id': 'attic'})[1]
        assert r['ok'] is False and r['message'] == 'The last topic of the map cannot be deleted.'
        assert os.path.exists(inst.card_path('attic'))
        assert server.post('/api/topic/create', {'name': 'Garden', 'mode': 'none', 'from': 'attic'})[1]['id'] == 'garden_2'
        assert server.post('/api/topic/delete', {'id': 'pond'})[1]['message'] == 'No such topic: pond'
    finally:
        server.close()


def test_delete_topic_while_its_session_opens(inst, home):
    """A start of the topic's session already under way when the delete comes (the launcher opens tabs under its
    lock): the delete sees the tab and ends it, or the start finds the topic gone. No session of it is left."""
    class Racy(FakeTerminal):
        app, opener = None, None

        def tabs(self, fresh=False):
            out = super().tabs(fresh)
            if self.app and self.opener is None:
                L = self.app.launcher

                def start():
                    with L.cond:
                        try:
                            self.started = L.start_tab('garden')
                        except Exception as e:      # noqa: BLE001 - the launcher thread would die of it
                            self.started = e
                self.opener = threading.Thread(target=start)
                self.opener.start()
                self.opener.join(0.3)       # while the delete holds the lock the start waits for it
            return out

    term = Racy()
    server = Server(Instance(home, env=clean_env(home)), term, launcher_thread=False)
    try:
        term.app = server.app
        assert server.post('/api/topic/delete', {'id': 'garden', 'session': True})[1]['ok']
        term.opener.join(5)
        assert term.started is False                 # the start found the topic gone
        assert 'garden' not in [t['id'] for t in MapState(inst).load()['topics']]
        assert 'garden' not in [x['topic'] for x in term.list]
    finally:
        server.close()


def test_delete_topic_open_in_kitty(inst, home):
    """A session the map cannot end (kitty): the topic is not deleted while its tab is open."""
    term = FakeTerminal()
    term.can_close = False
    server = make(home, term)
    try:
        server.post('/api/focus', {'id': 'garden', 'source': 'canvas'})
        assert wait_for(lambda: [x['topic'] for x in term.list] == ['garden'])
        r = server.post('/api/topic/delete', {'id': 'garden', 'session': True})[1]
        assert r['ok'] is False and r['message'] == (
            'Close the tab of "Garden" in the terminal first: the map cannot end a session there.')
        assert 'garden' in [t['id'] for t in MapState(inst).load()['topics']] and os.path.exists(inst.card_path('garden'))
        assert term.closed == []
        r = server.post('/api/topic/delete', {'id': 'shed'})[1]      # one with no tab open goes
        assert r['ok'] and 'shed' not in [t['id'] for t in MapState(inst).load()['topics']]
    finally:
        server.close()


def test_card_actions(server):
    r = server.post('/api/debt/add', {'id': 'attic', 'text': 'Fix the hatch'})[1]
    assert r['ok'] and r['card']['debts'][0]['text'] == 'Fix the hatch' and r['card']['debts'][0]['new'] is False
    r = server.post('/api/conclusion/add', {'id': 'attic', 'text': 'Boards are dry'})[1]
    assert r['card']['conclusions'][-1]['text'] == 'Boards are dry'
    r = server.post('/api/debt/status', {'id': 'attic', 'num': 1, 'status': 'deferred', 'until': '2099-02-03'})[1]
    assert (r['card']['debts'][0]['state'], r['card']['debts'][0]['until']) == ('deferred', '2099-02-03')
    assert server.post('/api/debt/status', {'id': 'attic', 'num': 'x', 'status': 'done'})[1]['message'] == 'No debt number.'
    key = server.get('/api/card?id=kitchen')[1]['notes'][0]['key']
    # the endpoints of an older page: "mark read" is noted, "make a debt" the fate debt, both by the owner
    r = server.post('/api/note/read', {'id': 'kitchen', 'key': key})[1]
    assert [r['card']['notes'][0][k] for k in ('status', 'fate', 'by')] == ['read', 'noted', 'owner']
    r = server.post('/api/note/debt', {'id': 'kitchen', 'key': key})[1]
    assert r['card']['debts'][-1]['text'].endswith('(from a note of topic "Garden")')
    assert [r['card']['notes'][0][k] for k in ('status', 'fate', 'debt', 'by')] == ['read', 'debt', 2, 'owner']
    assert server.post('/api/note/debt', {'id': 'kitchen', 'key': 'nope'})[1]['ok'] is False
    assert server.post('/api/debt/add', {'id': 'pond', 'text': 'x'})[1]['message'] == 'No such topic: pond'



def test_card_view_and_owner_actions(server, inst):
    def lines(tid):
        return open(inst.card_path(tid), encoding='utf-8').read().split('\n')

    def unread(tid):
        return topics_of(server)[tid]['unread']
    # the fixture's cards were written before items had numbers: the numbers the page is shown are in the file
    c = server.get('/api/card?id=kitchen')[1]
    assert '- [1] 2026-03-02 · The oven stays by the window.' in lines('kitchen')
    assert '- [1] 2026-03-05 · new · from garden "Garden" · Herbs could grow on the kitchen sill.' in lines('kitchen')
    concl, note, debt = c['conclusions'][0], c['notes'][0], c['debts'][0]
    assert concl == {'key': concl['key'], 'num': 1, 'date': '2026-03-02', 'text': 'The oven stays by the window.',
                     'new': False, 'state': 'active', 'verb': '', 'at': '', 'by': '', 'why': ''}
    assert {k: note[k] for k in ('num', 'status', 'fate', 'debt', 'at', 'by', 'why', 'from', 'from_label')} == \
        {'num': 1, 'status': 'new', 'fate': 'undecided', 'debt': None, 'at': '', 'by': '', 'why': '', 'from': 'garden',
         'from_label': 'Garden'}
    assert {k: debt[k] for k in ('num', 'state', 'at', 'by', 'why')} == {'num': 1, 'state': 'open', 'at': '', 'by': '',
                                                                       'why': ''}
    assert unread('kitchen') == 1
    # the page's changes are the owner's: written "by owner", and not new for him
    r = server.post('/api/debt/status', {'id': 'kitchen', 'num': 1, 'status': 'done'})[1]
    d = r['card']['debts'][0]
    assert (d['state'], d['by'], d['why'], d['new']) == ('done', 'owner', '', False)
    assert '- [1] done · %s · Order a new tap. · by owner' % d['date'] in lines('kitchen')
    r = server.post('/api/conclusion/state', {'id': 'kitchen', 'key': concl['key'], 'state': 'archived'})[1]
    x = r['card']['conclusions'][0]
    assert (x['key'], x['state'], x['verb'], x['by'], x['why'], x['new']) == (concl['key'], 'archived', 'archived',
                                                                             'owner', '', False)
    assert '- [1] 2026-03-02 · The oven stays by the window. · archived %s by owner' % x['at'] in lines('kitchen')
    r = server.post('/api/conclusion/state', {'id': 'kitchen', 'key': concl['key'], 'state': 'active'})[1]
    assert r['card']['conclusions'][0] == concl
    assert server.post('/api/conclusion/state', {'id': 'kitchen', 'key': concl['key'], 'state': 'gone'})[1] == \
        {'ok': False, 'message': 'Unknown conclusion state: gone', 'current': 'kitchen'}
    for fate, status in (('noted', 'read'), ('undecided', 'new'), ('obsolete', 'read')):
        r = server.post('/api/note/fate', {'id': 'kitchen', 'key': note['key'], 'fate': fate})[1]
        n = r['card']['notes'][0]
        assert (n['key'], n['fate'], n['status'], n['by'], n['new']) == \
            (note['key'], fate, status, '' if fate == 'undecided' else 'owner', False)
        assert unread('kitchen') == (1 if fate == 'undecided' else 0)       # "unread" counts the undecided notes
    r = server.post('/api/note/fate', {'id': 'kitchen', 'key': note['key'], 'fate': 'debt'})[1]
    n = r['card']['notes'][0]
    assert (n['fate'], n['debt'], n['by']) == ('debt', 2, 'owner')
    assert r['card']['debts'][1]['text'] == 'Herbs could grow on the kitchen sill. (from a note of topic "Garden")'
    assert server.post('/api/note/fate', {'id': 'kitchen', 'key': note['key'], 'fate': 'noted'})[1]['message'] == \
        'Note [1] already became debt [2].'
    # a number with a key: the item with that number must still be the one the page showed
    g = server.get('/api/card?id=garden')[1]
    c1, c2 = g['conclusions']
    for path, body in (('/api/conclusion/state', {'num': 1, 'key': c2['key'], 'state': 'archived'}),
                       ('/api/debt/status', {'num': 1, 'key': 'd2', 'status': 'done'})):
        assert server.post(path, dict(body, id='garden'))[1]['message'] == 'The card has changed: look at it again.'
    assert server.post('/api/conclusion/state', {'id': 'garden', 'num': 'x', 'state': 'archived'})[1]['message'] == \
        'Not an item number.'
    r = server.post('/api/conclusion/state', {'id': 'garden', 'num': 2, 'key': c2['key'], 'state': 'archived'})[1]
    assert [x['state'] for x in r['card']['conclusions']] == ['active', 'archived']
    # what a session decides is new for the owner
    cards.confirm_conclusion(inst, 'garden', 1, 'still south')
    g = server.get('/api/card?id=garden')[1]
    assert [(x['verb'], x['by'], x['why'], x['new']) for x in g['conclusions']] == \
        [('checked', 'check', 'still south', True), ('archived', 'owner', '', False)]

def test_a_card_answer_carries_the_stamps_as_stored(server, inst):
    atomic_write(inst.card_path('attic'), '# Attic\n\n## Conclusions\n- 2026-03-03 · Insulate before winter.\n'
                 '- 2026-11-30 14:03:22 · Boards are dry.\n\n## Debts\n'
                 '- [1] done · 2026-11-30 14:05:09 · Fix the hatch.\n\n'
                 '## Inbox\n- 2026-11-30 09:00:01 · new · from garden "Garden" · Mind the stairs.\n')
    c = server.get('/api/card?id=attic')[1]
    assert [x['date'] for x in c['conclusions']] == ['2026-03-03', '2026-11-30 14:03:22']
    assert (c['debts'][0]['date'], c['notes'][0]['date']) == ('2026-11-30 14:05:09', '2026-11-30 09:00:01')
    r = server.post('/api/debt/status', {'id': 'attic', 'num': 1, 'status': 'open'})[1]
    assert r['card']['debts'][0]['date'] == cards.load_card(inst, 'attic').debt(1)['date']
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', r['card']['debts'][0]['date'])


def test_new_marks_and_visits(server, monkeypatch, inst):
    monkeypatch.setattr(launcher, 'VISIT_MIN', 0.0)
    cards.add_conclusion(inst, 'garden', 'A session wrote this')
    c = server.get('/api/card?id=garden')[1]
    assert [x['text'] for x in c['conclusions'] if x['new']] == ['A session wrote this'] and c['last_visit'] is None
    server.post('/api/focus', {'id': 'garden'})
    server.post('/api/focus', {'id': 'kitchen'})        # leaving garden ends the visit
    c = server.get('/api/card?id=garden')[1]
    assert not any(x['new'] for x in c['conclusions']) and c['last_visit']
    visits = json.load(open(inst.visits_path))
    assert visits['garden']['at'] == c['last_visit']


T0 = 1780000000.0       # some moment in 2026


def mark(inst, tid, kind, t):
    """A time mark as the hooks leave it, at a chosen time."""
    atomic_write(context.activity_path(inst, tid, kind), repr(t))


def utc(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat(timespec='milliseconds').replace(
        '+00:00', 'Z')


def topics_of(s):
    return {t['id']: t for t in s.get('/api/state')[1]['topics']}


def test_the_map_shows_an_agent_at_work(home, inst):
    term = FakeTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'kitchen', 'active': True},
                 {'index': 2, 'id': 2, 'topic': 'garden', 'active': False}]
    s = make(home, term)
    path = sessions.session_path(inst.session_dir(), '00000000-0000-4000-8000-000000000000')    # garden's session
    try:
        assert not any(t['working'] for t in topics_of(s).values())
        mark(inst, 'garden', 'prompt', T0)
        assert topics_of(s)['garden']['working'] is True             # the owner's message, no answer yet
        mark(inst, 'garden', 'stop', T0 + 5)
        assert topics_of(s)['garden']['working'] is False            # answered
        mark(inst, 'garden', 'prompt', T0 + 10)
        assert topics_of(s)['garden']['working'] is True
        mark(inst, 'shed', 'prompt', T0 + 10)
        assert topics_of(s)['shed']['working'] is False              # its tab is not open
        term.list.pop()
        assert topics_of(s)['garden']['working'] is False            # the tab was closed
        term.list.append({'index': 2, 'id': 2, 'topic': 'garden', 'active': False})
        # Esc: no Stop hook, only the session file tells
        os.makedirs(inst.session_dir(), exist_ok=True)
        atomic_write(path, json.dumps({'type': 'user', 'timestamp': utc(T0 + 12),
                                       'message': {'content': [{'type': 'text',
                                                                'text': '[Request interrupted by user]'}]}}) + '\n')
        assert topics_of(s)['garden']['working'] is False
        mark(inst, 'garden', 'prompt', T0 + 20)                       # a new message after the interrupt
        assert topics_of(s)['garden']['working'] is True
    finally:
        s.close()


def ask_mark(inst, tid, t, tool_use_id, tool_name='AskUserQuestion', offset=0, session=None):
    """The mark the ask hook leaves, at a chosen time."""
    atomic_write(context.activity_path(inst, tid, 'ask'), json.dumps(
        {'time': t, 'tool_use_id': tool_use_id, 'tool_name': tool_name, 'subagent': False, 'offset': offset,
         'session': session}))


def append(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(jsonl(entries))


def test_the_map_shows_an_agent_waiting_for_the_owner(home, inst):
    term = FakeTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'kitchen', 'active': True},
                 {'index': 2, 'id': 2, 'topic': 'garden', 'active': False}]
    s = make(home, term)
    path = sessions.session_path(inst.session_dir(), '00000000-0000-4000-8000-000000000000')    # garden's session

    def garden():
        g = topics_of(s)['garden']
        return g['waiting'], g['working']
    try:
        assert not any(t['waiting'] for t in topics_of(s).values())
        mark(inst, 'garden', 'prompt', T0)
        append(path, [tool_use(T0 + 5, 'toolu_q1', 'AskUserQuestion')])
        ask_mark(inst, 'garden', T0 + 5.05, 'toolu_q1')
        assert garden() == (True, False)                     # it asks: not shown as working meanwhile
        mark(inst, 'shed', 'prompt', T0)
        ask_mark(inst, 'shed', T0 + 5, 'toolu_s1')
        assert topics_of(s)['shed']['waiting'] is False      # its tab is not open
        # the answer is in the session file: the agent works on
        append(path, [tool_result(T0 + 60, {'answers': {}}, 'User has answered your questions: ...', tuid='toolu_q1')])
        assert garden() == (False, True)
        append(path, [{'type': 'file-history-snapshot', 'snapshot': 'x' * 1000}] * 300)     # 300 KB more work
        assert garden() == (False, True)
        # Esc at the question
        append(path, [tool_use(T0 + 70, 'toolu_q2', 'AskUserQuestion')])
        ask_mark(inst, 'garden', T0 + 70.05, 'toolu_q2', offset=os.path.getsize(path))
        assert garden() == (True, False)
        append(path, [{'type': 'user', 'timestamp': utc(T0 + 80), 'message': {'content': [
            {'type': 'text', 'text': '[Request interrupted by user for tool use]'}]}}])
        assert garden() == (False, False)
        # the owner writes a new message instead of answering; the turn ends
        ask_mark(inst, 'garden', T0 + 90, 'toolu_q3')
        assert garden() == (True, False)
        mark(inst, 'garden', 'prompt', T0 + 95)
        assert garden() == (False, True)
        ask_mark(inst, 'garden', T0 + 100, 'toolu_q4', 'ExitPlanMode')
        assert garden() == (True, False)
        mark(inst, 'garden', 'stop', T0 + 105)
        assert garden() == (False, False)
        # a permission dialog: no id
        mark(inst, 'garden', 'prompt', T0 + 110)
        append(path, [tool_use(T0 + 120, 'toolu_b1', 'Bash', command='rm -rf build')])
        ask_mark(inst, 'garden', T0 + 120.05, None, 'Bash', os.path.getsize(path))
        assert garden() == (True, False)
        append(path, [tool_result(T0 + 130, {'stdout': ''}, '', tuid='toolu_b1')])
        assert garden() == (False, True)
        # the tab is closed while it asks
        ask_mark(inst, 'garden', T0 + 140, 'toolu_q5')
        assert garden() == (True, False)
        term.list.pop()
        assert garden() == (False, False)
        # the current topic reports its question too (the page does not mark it there), and is not working
        mark(inst, 'kitchen', 'prompt', T0)
        ask_mark(inst, 'kitchen', T0 + 5, 'toolu_k1')
        k = topics_of(s)['kitchen']
        assert (k['waiting'], k['working'], s.get('/api/state')[1]['current']) == (True, False, 'kitchen')
    finally:
        s.close()


def test_after_clear_the_marks_name_the_new_session_file(home, inst):
    # /clear goes on in a new session file under a new id; the topic keeps its own id, the marks name the new one
    term = FakeTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'garden', 'active': True}]
    s = make(home, term)
    old = sessions.session_path(inst.session_dir(), '00000000-0000-4000-8000-000000000000')    # garden's session
    sid = '11111111-2222-4333-8444-555555555555'
    new = sessions.session_path(inst.session_dir(), sid)

    def garden():
        g = topics_of(s)['garden']
        return g['waiting'], g['working'], g['background']
    try:
        append(new, [{'type': 'system', 'timestamp': utc(T0)}])
        offset = os.path.getsize(new)
        append(old, [{'type': 'file-history-snapshot', 'snapshot': 'x' * 1000}] * 5 +
               [bash_launch(T0 + 1, 'bold00001')])          # read from `offset` on, the old file would count this
        atomic_write(context.activity_path(inst, 'garden', 'start'),
                     json.dumps({'time': T0, 'offset': offset, 'session': sid}))
        append(new, [bash_launch(T0 + 1, 'bash00001'), bash_launch(T0 + 2, 'bash00002')])
        assert garden() == (False, False, 2)
        mark(inst, 'garden', 'prompt', T0 + 3)
        append(new, [tool_use(T0 + 5, 'toolu_q1', 'AskUserQuestion')])
        ask_mark(inst, 'garden', T0 + 5.05, 'toolu_q1', offset=os.path.getsize(new), session=sid)
        assert garden() == (True, False, 2)
        append(new, [tool_result(T0 + 60, {'answers': {}}, 'User has answered your questions: ...', tuid='toolu_q1')])
        assert garden() == (False, True, 2)
        # a mark without a session (an older hook) reads the topic's own file
        ask_mark(inst, 'garden', T0 + 70, 'toolu_q1')
        assert garden()[0] is True
    finally:
        s.close()


def test_the_map_counts_background_tasks(home, inst):
    term = FakeTerminal()
    term.list = [{'index': 1, 'id': 1, 'topic': 'garden', 'active': True}]
    s = make(home, term)
    path = sessions.session_path(inst.session_dir(), '00000000-0000-4000-8000-000000000000')    # garden's session

    def background():
        return topics_of(s)['garden']['background']
    try:
        append(path, [bash_launch(T0 - 100, 'bold00001')])
        offset = os.path.getsize(path)
        append(path, [bash_launch(T0 + 1, 'bash00001')])
        assert background() == 0                             # no mark of the process start: an older session
        atomic_write(context.activity_path(inst, 'garden', 'start'), json.dumps({'time': T0, 'offset': offset}))
        assert background() == 1
        append(path, [monitor_launch(T0 + 2, 'bmon00001')])
        g = topics_of(s)['garden']
        assert (g['background'], g['working'], g['waiting']) == (2, False, False)   # the page draws the rings for these
        append(path, [notice(T0 + 3, ['bash00001'])])
        assert background() == 1
        atomic_write(context.activity_path(inst, 'garden', 'start'), json.dumps({'time': T0 + 10, 'offset': 0}))
        assert background() == 0                             # a new process: the Monitor died with the old one
        append(path, [bash_launch(T0 + 11, 'bash00002')])
        assert background() == 1
        term.list = []
        assert background() == 0                             # the tab was closed
        assert topics_of(s)['shed']['background'] == 0
    finally:
        s.close()


def test_the_map_shows_an_answer_not_read_yet(home, inst, monkeypatch):
    monkeypatch.setattr(launcher, 'VISIT_MIN', 0.0)
    s = make(home, FakeTerminal(reachable=False))
    try:
        assert not any(t['replied'] or t['replied_at'] for t in topics_of(s).values())
        mark(inst, 'garden', 'stop', T0)
        mark(inst, 'kitchen', 'stop', T0)
        by = topics_of(s)
        assert by['garden']['replied'] is True and by['garden']['working'] is False
        assert by['garden']['replied_at'] == datetime.datetime.fromtimestamp(T0).strftime('%Y-%m-%dT%H:%M:%S')
        assert by['kitchen']['replied'] is False                     # the current topic: the owner sees it
        s.post('/api/focus', {'id': 'garden'})
        assert topics_of(s)['garden']['replied'] is False
        s.post('/api/focus', {'id': 'kitchen'})                       # the visit of garden ends: the answer is seen
        assert topics_of(s)['garden']['replied'] is False
        assert json.load(open(inst.visits_path))['garden']['reply'] == T0
        s.post('/api/debt/add', {'id': 'garden', 'text': 'Water the beds'})
        assert json.load(open(inst.visits_path))['garden']['reply'] == T0     # an owner's change keeps it
        mark(inst, 'garden', 'stop', T0 + 60)
        assert topics_of(s)['garden']['replied'] is True              # a newer answer
    finally:
        s.close()


def test_visits_of_older_versions_have_no_reply_time(home, inst):
    atomic_write(inst.visits_path, json.dumps({tid: {'at': None, 'seen': []}
                                               for tid in ('garden', 'kitchen', 'attic', 'shed')}))
    s = make(home, FakeTerminal(reachable=False))
    try:
        assert topics_of(s)['garden']['replied'] is False
        mark(inst, 'garden', 'stop', T0)
        assert topics_of(s)['garden']['replied'] is True              # never seen: new
    finally:
        s.close()


# ---------- requests of the card's buttons to the topic sessions ----------

def by_hand(home, term):
    """A server whose threads do not run: the test visits the requests itself (app.delivery.tick())."""
    return Server(Instance(home, env=clean_env(home)), term, launcher_thread=False)


def tabs_of(*tids):
    return [{'index': i + 1, 'id': i + 1, 'topic': tid, 'active': i == 0} for i, tid in enumerate(tids)]


def asking(s, tid, kind=None, num=None, **body):
    if kind:
        body['kind'] = kind
    if num is not None:
        body['num'] = num
    return s.post('/api/request', dict(body, id=tid))[1]


def requests_of(s, tid):
    return [(r['kind'], r['num'], r['state'], r['reason']) for r in s.get('/api/state')[1]['requests'].get(tid, [])]


def test_a_request_is_typed_into_an_open_session(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    s = by_hand(home, term)
    try:
        r = asking(s, 'garden', 'check_debt', 1)
        assert r['ok'] and r['message'] == 'Asked the session of "Garden" to check debt [1].'
        assert r['request'] == {'id': r['request']['id'], 'kind': 'check_debt', 'num': 1, 'state': 'held',
                                'reason': 'queued', 'label': 'check debt [1]'}
        assert s.get('/api/state')[1]['requests'] == {'garden': [r['request']]}
        s.app.delivery.tick()
        exe, card = inst.executable, inst.card_path('garden')
        assert term.sent == [('garden', (
            'Konvolut request: check debt [1] of this topic ("Buy seeds for carrots."; read its full text in %s '
            'first). Is it still needed? If it is already done and you can show evidence (a commit, a file, a '
            'command\'s result), run `%s done 1 --by check --why "<the evidence>"`. If it has lost its meaning, run '
            '`%s drop 1 --by check --why "<the reason>"`. Otherwise, and whenever there is no evidence, run `%s keep 1 '
            '--why "<why it is still needed>"`. Then give your verdict in one line.') % (card, exe, exe, exe))]
        assert requests_of(s, 'garden') == [('check_debt', 1, 'sent', '')]
        # the end of the turn finishes nothing (the request may wait behind other work): only the card does
        mark(inst, 'garden', 'prompt', time.time() + 1)
        mark(inst, 'garden', 'stop', time.time() + 2)
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debt', 1, 'sent', '')]
        assert asking(s, 'garden', 'check_debt', 1)['message'] == 'Already asked: the session of "Garden" has this request.'
        cards.keep_debt(inst, 'garden', 1, 'the seeds are not bought yet')
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [] and len(term.sent) == 1
        assert asking(s, 'garden', 'check_debt', 1)['ok']                 # asked again: a new request
    finally:
        s.close()


def test_a_sent_request_stays_until_every_item_has_its_verdict(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    s = by_hand(home, term)
    try:
        cards.add_debt(inst, 'garden', 'Water the beds.')                       # debt 4: open, as debt 1
        assert asking(s, 'garden', 'check_debts')['ok']
        assert asking(s, 'garden', 'check_conclusions')['ok']
        s.app.delivery.tick()
        assert [k for k, _, st, _ in requests_of(s, 'garden') if st == 'sent'] == ['check_debts', 'check_conclusions']
        assert '(2: numbers 1, 4;' in term.sent[0][1] and '(2: numbers 1, 2;' in term.sent[1][1]
        cards.add_debt(inst, 'garden', 'Fence the beds.')                       # came later: not in the request
        cards.set_debt_status(inst, 'garden', 1, 'done', by='check', why='commit 1a2b3c4')
        cards.confirm_conclusion(inst, 'garden', 1, 'the sun is there')
        s.app.delivery.tick()
        assert [k for k, _, _, _ in requests_of(s, 'garden')] == ['check_debts', 'check_conclusions']
        cards.set_conclusion_state(inst, 'garden', 'archived', 'check', 'sand did not help', num=2)
        cards.keep_debt(inst, 'garden', 4, 'not watered yet')
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == []
        # the session closes: its sent requests go, whatever the card says
        assert asking(s, 'garden', 'build_debt', 4)['ok']
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('build_debt', 4, 'sent', '')]
        term.list = tabs_of('kitchen')
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [] and [t['topic'] for t in term.opened] == []
    finally:
        s.close()


def test_a_request_waits_while_the_session_asks(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    s = by_hand(home, term)
    try:
        mark(inst, 'garden', 'prompt', T0)
        ask_mark(inst, 'garden', T0 + 5, 'toolu_q1')
        assert asking(s, 'garden', 'process_inbox')['message'] == 'Nothing to process: every note has its fate.'
        assert asking(s, 'garden', 'build_debt', 1)['ok']
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('build_debt', 1, 'held', 'asking')] and term.sent == []
        mark(inst, 'garden', 'stop', T0 + 9)                    # the turn ended (or the owner answered)
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('build_debt', 1, 'sent', '')]
        exe = inst.executable
        assert term.sent == [('garden', (
            'Konvolut request: implement debt [1] of this topic ("Buy seeds for carrots."; read its full text in %s '
            'first). When it is finished, run `%s done 1 --by build --why "<what was done: commits, files>"`. If you '
            'cannot finish it, leave it open and say in one line what is missing.') % (inst.card_path('garden'), exe))]
    finally:
        s.close()


def test_a_request_opens_a_closed_session(home, inst, monkeypatch):
    term = FakeTerminal()
    term.screen['garden'] = 'none'                              # claude is still starting: no input box yet
    s = by_hand(home, term)
    try:
        assert asking(s, 'garden', 'check_conclusion', 2)['ok']
        s.app.delivery.tick()
        assert [(t['topic'], t['keep_focus']) for t in term.opened] == [('garden', True)]   # the owner is elsewhere
        assert requests_of(s, 'garden') == [('check_conclusion', 2, 'held', 'opening')]
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_conclusion', 2, 'held', 'no_box')] and term.sent == []
        term.screen['garden'] = 'box'
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_conclusion', 2, 'sent', '')]
        assert term.sent[0][1].startswith('Konvolut request: check conclusion [2] of this topic ("The soil is clay: '
                                          'add sand."; read its full text in ')
        assert len(term.opened) == 1
        # a session that does not open: the request fails when the wait is over, and says so
        term.list = []
        monkeypatch.setattr(term, 'open_tab', lambda *a: (True, ''))
        assert asking(s, 'garden', 'check_debt', 1)['ok']
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debt', 1, 'held', 'opening')]
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debt', 1, 'held', 'opening')]
        monkeypatch.setattr(delivery, 'OPEN_WAIT', 0)
        s.app.delivery.tick()
        st = s.get('/api/state')[1]
        assert st['requests'] == {} and st['notice'] == ('The request to check debt [1] was not sent to the session '
                                                         'of "Garden": the session did not open, or it closed again.')
        # the terminal refuses to open it
        monkeypatch.setattr(term, 'open_tab', lambda *a: (False, 'no space left'))
        assert asking(s, 'garden', 'check_debt', 1)['ok']
        s.app.delivery.tick()
        st = s.get('/api/state')[1]
        assert st['requests'] == {} and st['notice'] == (
            'The request to check debt [1] was not sent to the session of "Garden": the session did not open (The '
            'terminal did not open the session of "Garden": no space left).')
    finally:
        s.close()


def test_a_draft_holds_and_a_held_request_can_be_withdrawn(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    term.screen['garden'] = 'draft'
    s = by_hand(home, term)
    try:
        rid = asking(s, 'garden', 'check_debt', 3)['request']['id']         # a deferred debt can be checked
        later = asking(s, 'garden', 'build_debt', 1)['request']['id']
        s.app.delivery.tick()
        # the first one held stops the visit: the later one is not tried
        assert requests_of(s, 'garden') == [('check_debt', 3, 'held', 'draft'), ('build_debt', 1, 'held', 'queued')]
        assert term.sent == []
        assert asking(s, 'garden', cancel=rid) == {'ok': True, 'message': 'Request withdrawn.', 'current': 'kitchen'}
        assert asking(s, 'garden', cancel=later)['message'] == 'Request withdrawn.'
        assert requests_of(s, 'garden') == []
        assert asking(s, 'garden', cancel=rid)['message'] == 'No such request.'
        # while it is being typed it can be neither withdrawn nor dismissed; once sent it can be dismissed
        term.screen['garden'] = 'box'
        rid = asking(s, 'garden', 'check_debt', 3)['request']['id']
        during = []
        typed = term.send_request
        term.send_request = lambda tid, text: (during.append((requests_of(s, tid), asking(s, tid, cancel=rid))),
                                               typed(tid, text))[1]
        s.app.delivery.tick()
        assert during == [([('check_debt', 3, 'sending', '')], {
            'ok': False, 'message': 'The request is being typed into the session right now: try again in a moment.',
            'current': 'kitchen'})]
        assert requests_of(s, 'garden') == [('check_debt', 3, 'sent', '')]
        assert asking(s, 'garden', cancel=rid)['message'] == 'Request forgotten: the session still has it.'
        assert requests_of(s, 'garden') == [] and len(term.sent) == 1
    finally:
        s.close()


def test_a_held_request_is_made_again_from_the_card_before_it_is_typed(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    term.screen['garden'] = 'draft'
    s = by_hand(home, term)
    typed = term.send_request
    calls = []
    term.send_request = lambda tid, text: (calls.append(text), typed(tid, text))[1]
    try:
        # the owner decides the only undecided note himself while the request is held: it is not sent
        note = cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'The hose leaks.')
        assert asking(s, 'garden', 'process_inbox')['ok']
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('process_inbox', None, 'held', 'draft')] and len(calls) == 1
        cards.set_note_fate(inst, 'garden', 'noted', 'owner', key=note['key'])
        term.screen['garden'] = 'box'
        s.app.delivery.tick()
        st = s.get('/api/state')[1]
        assert st['requests'] == {} and len(calls) == 1 and term.sent == []
        assert st['notice'] == ('The request to sort out its inbox was not sent to the session of "Garden": Nothing '
                                'to process: every note has its fate.')
        # the open debts change while "check all" is held: it names the ones open when it is typed
        term.screen['garden'] = 'draft'
        assert asking(s, 'garden', 'check_debts')['ok']
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debts', None, 'held', 'draft')]
        cards.add_debt(inst, 'garden', 'Water the beds.')                       # debt 4
        cards.set_debt_status(inst, 'garden', 1, 'done', by='owner')
        term.screen['garden'] = 'box'
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debts', None, 'sent', '')]
        assert '(1: numbers 4;' in term.sent[-1][1] and calls[-1] == term.sent[-1][1]
        debt4 = cards.load_card(inst, 'garden').numbered('debts', 4)
        assert s.app.delivery.items['garden'][0]['targets'] == {debt4['key']: debt4['fp']}
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debts', None, 'sent', '')]     # debt 4 has no verdict yet
        # a hand edit gives the number of a held one-item request to another item: it is not sent
        term.screen['garden'] = 'draft'
        assert asking(s, 'garden', 'check_conclusion', 1)['ok']
        s.app.delivery.tick()
        path = inst.card_path('garden')
        text = open(path, encoding='utf-8').read()
        assert '- [1] 2026-03-01 · Beds go to the south side.\n' in text
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace('Beds go to the south side.', 'Beds go east.'))
        term.screen['garden'] = 'box'
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('check_debts', None, 'sent', '')] and len(term.sent) == 1
        assert s.get('/api/state')[1]['notice'] == ('The request to check conclusion [1] was not sent to the session '
                                                    'of "Garden": The card has changed: look at it again.')
    finally:
        s.close()


def test_requests_of_a_busy_topic_go_in_order(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    s = by_hand(home, term)
    try:
        mark(inst, 'garden', 'prompt', time.time())                         # at work on the owner's message
        assert topics_of(s)['garden']['working'] is True
        for kind, num in (('check_debts', None), ('build_debt', 1), ('check_conclusions', None)):
            assert asking(s, 'garden', kind, num)['ok']
        assert asking(s, 'garden', 'check_debts')['message'] == 'Already asked: the session of "Garden" has this request.'
        assert asking(s, 'garden', 'check_debt', 1)['message'] == \
            'Already asked: the session of "Garden" has the request to check its open debts.'
        s.app.delivery.tick()
        assert [text.split(' of this topic')[0] for _, text in term.sent] == [
            'Konvolut request: check every open debt', 'Konvolut request: implement debt [1]',
            'Konvolut request: check every conclusion']
        assert [st for _, _, st, _ in requests_of(s, 'garden')] == ['sent'] * 3
    finally:
        s.close()


def test_a_request_is_refused_when_it_cannot_be_made(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    s = by_hand(home, term)
    try:
        g = s.get('/api/card?id=garden')[1]
        c1, c2 = g['conclusions']
        for body, message in (
                ({'id': 'pond', 'kind': 'check_debts'}, 'No such topic: pond'),
                ({'id': 'garden', 'kind': 'paint'}, 'Unknown request.'),
                ({'id': 'garden', 'kind': 'check_debt'}, 'The request needs the number of the debt.'),
                ({'id': 'garden', 'kind': 'check_debt', 'num': 'x'}, 'Not an item number.'),
                ({'id': 'garden', 'kind': 'check_debt', 'num': 2}, 'Debt [2] is not an open or deferred debt of "Garden".'),
                ({'id': 'garden', 'kind': 'check_debt', 'num': 9}, 'Debt [9] is not an open or deferred debt of "Garden".'),
                ({'id': 'garden', 'kind': 'build_debt', 'num': 3}, 'Debt [3] is not an open debt of "Garden".'),
                ({'id': 'garden', 'kind': 'check_conclusion', 'num': 1, 'key': c2['key']},
                 'The card has changed: look at it again.'),
                ({'id': 'attic', 'kind': 'check_debts'}, 'There are no open debts to check.'),
                ({'id': 'shed', 'kind': 'check_conclusions'}, 'There are no conclusions to check.')):
            assert s.post('/api/request', body)[1]['message'] == message, body
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', num=1)
        assert asking(s, 'garden', 'check_conclusion', 1, key=c1['key'])['message'] == \
            'Conclusion [1] is not an active conclusion of "Garden".'
        assert asking(s, 'garden', 'check_conclusions')['request']['label'] == 'check its conclusions'
        # the numbers a request names are in the card file (they came from lines written before items had them)
        r = asking(s, 'kitchen', 'process_inbox')
        assert r['request']['label'] == 'sort out its inbox'
        assert '- [1] 2026-03-05 · new · from garden "Garden" · Herbs could grow on the kitchen sill.' in \
            open(inst.card_path('kitchen'), encoding='utf-8').read()
        term.reachable = False
        assert asking(s, 'garden', 'build_debt', 1)['message'] == \
            'The map terminal is not running, so the request cannot reach the session.'
    finally:
        s.close()
    kitty = FakeTerminal()
    kitty.takes_requests = False
    s = by_hand(home, kitty)
    try:
        assert asking(s, 'garden', 'check_debts')['message'] == \
            'Requests to a session work with the terminal in the map window, not with kitty.'
    finally:
        s.close()


def test_a_request_that_fails_is_removed_and_says_why(home, inst, monkeypatch):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    term.screen['garden'] = 'stuck'
    s = by_hand(home, term)
    try:
        assert asking(s, 'garden', 'check_debt', 1)['ok']
        s.app.delivery.tick()
        st = s.get('/api/state')[1]
        assert st['requests'] == {} and st['notice'] == ('The request to check debt [1] was not sent to the session of '
                                                         '"Garden": it stayed in the input box of the session: press '
                                                         'Enter there to send it.')
        s.post('/api/focus', {'id': 'garden'})                              # shown until the next click
        assert s.get('/api/state')[1]['notice'] is None
        # the terminal stops answering: the held requests wait a while, then fail; the sent ones stay
        term.screen['garden'] = 'box'
        assert asking(s, 'garden', 'build_debt', 1)['ok']
        s.app.delivery.tick()
        assert asking(s, 'garden', 'check_conclusions')['ok']
        term.reachable = False
        s.app.delivery.tick()
        assert requests_of(s, 'garden') == [('build_debt', 1, 'sent', ''), ('check_conclusions', None, 'held', 'queued')]
        monkeypatch.setattr(delivery, 'DOWN_WAIT', 0)
        s.app.delivery.tick()
        st = s.get('/api/state')[1]
        assert requests_of(s, 'garden') == [('build_debt', 1, 'sent', '')]
        assert st['notice'] == ('The request to check its conclusions was not sent to the session of "Garden": the map '
                                'terminal is not running.')
    finally:
        s.close()


def test_an_error_in_a_visit_puts_the_request_back_and_the_thread_goes_on(home, inst):
    term = FakeTerminal()
    term.list = tabs_of('kitchen', 'garden')
    s = by_hand(home, term)
    typed = term.send_request
    calls = []

    def flaky(tid, text):
        calls.append(tid)
        if len(calls) == 1:
            raise RuntimeError('the pane went away')
        return typed(tid, text)
    term.send_request = flaky
    try:
        assert asking(s, 'garden', 'check_debt', 1)['ok']
        s.app.delivery.tick()
        st = s.get('/api/state')[1]
        assert requests_of(s, 'garden') == [('check_debt', 1, 'held', 'queued')] and term.sent == []
        assert st['notice'] == 'Sending the requests to the session of "Garden" failed: the pane went away. The map ' \
                               'tries again.'
        # in the thread: a visit that raises does not end it
        lists = []
        tabs = term.tabs

        def tabs_once_broken(fresh=False):
            if threading.current_thread().name == 'delivery':
                lists.append(fresh)
                if len(lists) == 1:
                    raise OSError('tmux hung up')
            return tabs(fresh)
        term.tabs = tabs_once_broken
        th = s.app.delivery.start_thread()
        assert wait_for(lambda: requests_of(s, 'garden') == [('check_debt', 1, 'sent', '')])
        assert len(term.sent) == 1 and th.is_alive() and len(lists) > 1
        assert asking(s, 'garden', 'build_debt', 1)['ok']                    # a new request wakes it at once
        assert wait_for(lambda: len(term.sent) == 2, timeout=2)
    finally:
        s.close()


def test_the_requests_say_what_to_run(inst):
    """Each kind for the fixture map: one line (a paste of one line stays one message), the fixed first words, the
    exact commands, short of the length at which Claude Code shows a paste as a placeholder."""
    long = 'Seal the cellar\x1b[201~\x07 ' + 'and the drain ' * 20 + 'before rain.'    # ESC [201~ would end the paste
    cards.add_debt(inst, 'garden', long)
    cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'The sink drains into the beds.')
    card = cards.ready_card(inst, 'garden')
    exe = inst.executable
    commands = {'check_debt': ['%s done 4 --by check --why' % exe, '%s drop 4 --by check --why' % exe,
                               '%s keep 4 --why' % exe],
                'build_debt': ['%s done 4 --by build --why' % exe],
                'check_debts': ['%s done N --by check --why' % exe, '%s drop N --by check --why' % exe,
                                '%s keep N --why' % exe, '(2: numbers 1, 4;'],
                'check_conclusion': ['%s confirm 2 --why' % exe, '%s archive 2 --by check --why' % exe],
                'check_conclusions': ['%s confirm N --why' % exe, '%s archive N --by check --why' % exe,
                                      '(2: numbers 1, 2;'],
                'process_inbox': ['%s inbox N debt' % exe, '%s inbox N noted --why' % exe,
                                  '%s inbox N obsolete --why' % exe, '(1: numbers 1;']}
    for kind in delivery.KINDS:
        num = {'check_debt': 4, 'build_debt': 4, 'check_conclusion': 2}.get(kind)
        label, text, targets = delivery.compose(inst, 'garden', card, kind, num)
        assert '\n' not in text and text.startswith('Konvolut request: ') and len(text) < 800, kind
        assert all(c in text for c in commands[kind]), kind
        assert inst.card_path('garden') in text, kind
        assert targets and all(card.find(k)['fp'] == fp for k, fp in targets.items()), kind
    text = delivery.compose(inst, 'garden', card, 'check_debt', 4)[1]
    quoted = text.split('("', 1)[1].split('"; ', 1)[0]
    assert len(quoted) == delivery.TEXT_MAX and quoted.endswith('…')
    assert quoted.startswith('Seal the cellar [201~ and the drain') and '\x1b' not in text and '\x07' not in text


def test_ui_request(server):
    assert server.post('/api/ui', {'action': 'new_topic'})[1] == {'ok': True, 'current': 'kitchen'}
    ui = server.get('/api/state')[1]['ui']
    assert ui['n'] == 1 and ui['action'] == 'new_topic' and 0 <= ui['age'] < 5
    assert server.post('/api/ui', {'action': 'dance'})[1]['message'] == 'Unknown action.'


def test_protocol_errors(server):
    assert server.post('/api/focus', b'id=garden', ctype='application/x-www-form-urlencoded')[0] == 415
    assert server.post('/api/focus', b'{not json')[0] == 400
    assert server.post('/api/focus', b'[1, 2]')[0] == 400
    assert server.post('/api/nothing', {})[0] == 404
    assert server.get('/api/nothing')[0] == 404


def test_requests_from_other_sites_are_refused(server):
    """DNS rebinding: a page of another site reaches the server under its own host name; it must not read
    or change anything. The page itself (same loopback origin) and the command line (no Origin) still work."""
    import http.client
    port = server.httpd.server_address[1]

    def ask(method, path, host, origin=None):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        headers = {'Host': host, 'Content-Type': 'application/json'}
        if origin:
            headers['Origin'] = origin
        c.request(method, path, b'{"name": "Pantry", "from": "kitchen"}' if method == 'POST' else None, headers)
        status = c.getresponse().status
        c.close()
        return status
    assert ask('GET', '/api/state', 'rebound.example:%d' % port) == 403
    assert ask('GET', '/', 'rebound.example:%d' % port) == 403
    assert ask('GET', '/api/state', '127.0.0.1:%d' % (port + 1 if port < 65535 else 1)) == 403
    assert ask('POST', '/api/topic/create', '127.0.0.1:%d' % port, 'http://rebound.example:%d' % port) == 403
    assert 'pantry' not in [t['id'] for t in server.get('/api/state')[1]['topics']]
    assert ask('GET', '/api/state', '127.0.0.1:%d' % port) == 200
    assert ask('GET', '/api/state', 'localhost:%d' % port, 'http://localhost:%d' % port) == 200
    assert ask('POST', '/api/topic/create', '[::1]:%d' % port, 'http://[::1]:%d' % port) == 200


def test_no_other_site_may_frame_the_map(server):
    # clickjacking: a page of another site must not show the map (and its terminal) in a frame of its own
    for path in ('/', '/api/state'):
        with urllib.request.urlopen(server.url + path, timeout=10) as r:
            assert r.headers.get('X-Frame-Options') == 'DENY', path
            assert r.headers.get('Content-Security-Policy') == "frame-ancestors 'none'", path


def test_static_files(server, inst):
    code, ctype, body = server.raw('/')
    assert code == 200 and ctype.startswith('text/html') and body.startswith(b'<!DOCTYPE html>')
    assert server.raw('/index.html')[2] == body
    for bad in ('/../config.json', '/%2e%2e/config.json', '/nope.js', '/index.html/x'):
        assert server.get(bad)[0] == 404, bad
    # a file that exists, with a served extension, but outside the web folder
    assert server.get('/' + os.path.relpath(os.path.join(inst.home, 'state.json'), inst.web_dir))[0] == 404


# a relative module import or re-export, also minified (import{a as b}from"./x.js") and over several lines
FETCHED_FILE = re.compile(r'''\bfetch\(['"](/[\w./-]+\.json)['"]''')    # a data file of the web folder a script reads
MODULE_IMPORT = re.compile(r'''(?:^|[\s;}])(?:import|export)\s*(?:[\w$*{},\s]*?\bfrom\s*)?['"](\.{1,2}/[^'"]+)['"]''', re.M)


def test_page_files_resolve(server):
    """Every script and style the page refers to, every module those scripts import and every data file they
    fetch is served; the page loads nothing from elsewhere, and only js/lib.js imports the vendored libraries."""
    page = server.raw('/')[2].decode()
    assert not re.search(r'<script(?![^>]*\bsrc=)[^>]*>', page), 'inline script'
    todo = ['/' + p for p in re.findall(r'(?:src|href)="([^":]+\.(?:js|css))"', page)]
    seen, imports = set(), {}
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        code, ctype, body = server.raw(path)
        assert code == 200, path
        if path.endswith('.js'):
            assert ctype.startswith('text/javascript'), path
            base = posixpath.dirname(path)
            imports[path] = [posixpath.normpath(posixpath.join(base, m)) for m in MODULE_IMPORT.findall(body.decode())]
            todo += imports[path] + FETCHED_FILE.findall(body.decode())
        elif path.endswith('.json'):
            assert ctype.startswith('application/json'), path
            json.loads(body)
        else:
            assert ctype.startswith('text/css'), path
    assert {'/style.css', '/js/main.js', '/js/keys.js', '/js/lib.js', '/vendor/preact.js',
            '/vendor/preact-hooks.js', '/vendor/htm.js'} <= seen
    assert {p for p, ms in imports.items() if p.startswith('/js/') and any(m.startswith('/vendor/') for m in ms)} \
        == {'/js/lib.js'}, 'only js/lib.js imports the vendored libraries'
    web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'konvolut', 'web')
    on_disk = {'/' + os.path.relpath(os.path.join(r, f), web) for r, _, fs in os.walk(web) for f in fs}
    docs = {p for p in on_disk if p.startswith('/vendor/') and re.match(r'(README\.md|LICENSE-.+)$', posixpath.basename(p))}
    assert on_disk - docs - seen == {'/index.html'}, 'files of the web folder nothing uses'


def test_session_files_and_hooks_in_settings(server, terminal, inst):
    server.post('/api/focus', {'id': 'garden'})
    assert wait_for(lambda: terminal.opened)
    settings = json.load(open(os.path.join(inst.settings_dir, 'garden.json')))
    start = settings['hooks']['SessionStart'][0]['hooks'][0]
    assert start['command'].endswith("%s --home %s hook-start garden || true" % (inst.executable, inst.home))
    prompt = settings['hooks']['UserPromptSubmit'][0]['hooks'][0]
    assert prompt['command'].endswith("%s --home %s hook-prompt garden mark || true" % (inst.executable, inst.home))
    assert prompt['timeout'] == 5
    for event in ('Stop', 'StopFailure'):
        h = settings['hooks'][event][0]['hooks'][0]
        assert h['command'].endswith("%s --home %s hook-stop garden || true" % (inst.executable, inst.home))
        assert (h['type'], h['timeout']) == ('command', 5)
    # the agent asks the owner: a question or a plan (with the call's id), a permission dialog of any tool
    pre, perm = settings['hooks']['PreToolUse'], settings['hooks']['PermissionRequest']
    assert pre[0]['matcher'] == 'AskUserQuestion|ExitPlanMode' and 'matcher' not in perm[0]
    for h in (pre[0]['hooks'][0], perm[0]['hooks'][0]):
        assert h['command'].endswith("%s --home %s hook-ask garden || true" % (inst.executable, inst.home))
        assert (h['type'], h['timeout']) == ('command', 5)
    assert len(pre) == len(perm) == len(pre[0]['hooks']) == len(perm[0]['hooks']) == 1
    allow = settings['permissions']['allow']
    assert 'Bash(%s conclude:*)' % inst.executable in allow and 'Read(/%s/**)' % inst.cards_dir in allow
    assert open(os.path.join(inst.startup_dir, 'garden.md')).read().startswith('# This session is about one topic')


def test_a_hook_exits_0_when_its_program_is_gone(inst, tmp_path):
    # the checkout was moved while tabs still have the old settings: Python exits 2 ("can't open file"), and exit
    # code 2 would refuse the question (PreToolUse), drop the owner's message or keep the agent working (Stop)
    from konvolut.claude import hook_command
    inst.executable = str(tmp_path / 'moved' / 'konvolut')
    for kind in ('hook-start', 'hook-prompt', 'hook-stop', 'hook-ask'):
        cmd = hook_command(inst, kind, 'garden')
        p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        assert (p.returncode, p.stdout) == (0, '')
    p = subprocess.run(['bash', '-c', cmd[:-len(' || true')]], capture_output=True, stdin=subprocess.DEVNULL,
                       timeout=30)
    assert p.returncode == 2                                 # what the command guards against


def test_an_existing_session_is_resumed(inst):
    from konvolut.claude import claude_command
    t = {'id': 'garden', 'label': 'Garden', 'session': '00000000-0000-4000-8000-000000000000', 'first_prompt': 'Two words'}
    assert claude_command(inst, t, 'S', 'G')[1:5] == ['-n', 'Garden', '--session-id', t['session']]
    os.makedirs(inst.session_dir(), exist_ok=True)
    shutil.copy(FIXTURE, os.path.join(inst.session_dir(), t['session'] + '.jsonl'))
    cmd = claude_command(inst, t, 'S', 'G')
    assert cmd[1:3] == ['--resume', t['session']] and '-n' not in cmd and cmd[-1] == 'G'   # no first prompt again


@pytest.mark.parametrize('first', ['-x', '/clear', '!ls', 'update', 'Two words'])
def test_first_prompt_argument(first):
    from konvolut.claude import first_prompt_arg
    out = first_prompt_arg(first)
    assert out == first if first == 'Two words' else out == 'First thought on this topic:\n' + first
