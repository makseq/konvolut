"""konvolut migrate: extract, check, apply and install-skill on invented sessions and maps."""
import json
import os
import re
import shlex
import subprocess
import sys

import pytest

from conftest import CARDS, EXE, clean_env, write_home
from konvolut import cards, config, history, layout, migrate, sessions
from konvolut.config import Instance
from konvolut.errors import KonvolutError
from konvolut.state import MapState, topics_by_id

SID = 'a1b2c3d4-0000-4000-8000-000000000001'


# ---------- an invented session file ----------

def user(uid, ts, content, **kw):
    e = {'type': 'user', 'uuid': uid, 'timestamp': ts, 'message': {'role': 'user', 'content': content}}
    e.update(kw)
    return e


def said(*blocks):
    return {'type': 'assistant', 'message': {'role': 'assistant', 'content': list(blocks)}}


def text(t):
    return {'type': 'text', 'text': t}


TOOL = {'type': 'tool_use', 'id': 't1', 'name': 'Read', 'input': {}}
RESULT = user('r', '2026-03-01T10:00:01.000Z', [{'type': 'tool_result', 'tool_use_id': 't1', 'content': 'file'}])
END = {'type': 'system', 'subtype': 'turn_duration', 'durationMs': 5}


def queued(ts, prompt, mode='prompt', kind='human'):
    a = {'type': 'queued_command', 'commandMode': mode, 'prompt': prompt, 'timestamp': ts}
    if kind:
        a['origin'] = {'kind': kind}
    return {'type': 'attachment', 'uuid': 'q' + ts, 'timestamp': ts, 'attachment': a}


def wake(ts):
    return user('w' + str(ts), ts, '<task-notification>job finished</task-notification>',
                origin={'kind': 'task-notification'})


def base_entries():
    return [
        {'type': 'summary', 'summary': 'Garden talk'},
        user('m0', '2026-03-01T09:00:00.000Z', 'meta, never shown', isMeta=True),
        user('u1', '2026-03-01T10:00:00.000Z', 'Where should the beds go?', origin={'kind': 'human'}),
        said(text('Let me look.'), TOOL),
        RESULT,
        said(text('On the south side.')),
        END,
        user('u2', '2026-03-01T11:00:00.000Z', [{'type': 'image', 'source': {}}], origin={'kind': 'human'}),
        said(text('A photo of clay soil.')),
        END,
        user('s1', '2026-03-01T11:30:00.000Z', 'side chain prompt', isSidechain=True),
        said(text('side chain reply')) | {'isSidechain': True},
        user('u3', '2026-03-01T12:00:00.000Z', 'Which herbs for the kitchen sill?'),
        said(text('I start a search in the background.'), TOOL),
        RESULT,
        queued('2026-03-01T12:01:00.000Z', 'and mint too, please'),
        queued('2026-03-01T12:01:30.000Z', '<task-notification>x</task-notification>', mode='task-notification',
               kind=None),
        said(text('Basil and parsley; the search is still running.')),
        END,
        wake('2026-03-01T12:20:00.000Z'),
        said(TOOL),
        RESULT,
        said(text('The search finished: mint grows well on a sill.')),
        END,
        '{"type": "user", "message": {"content": "broken',
        user('c1', '2026-03-02T08:00:00.000Z', 'This session is being continued from a previous conversation. '
             'Beds south, herbs on the sill.', isCompactSummary=True),
        said(text('Continuing.')),
        user('u4', '2026-03-02T09:00:00.000Z', 'Long notes about the shed: ' + 'hinges and oil. ' * 9000),
        said(text('Noted: ' + 'oil the hinges. ' * 6000)),
    ]


def write_session(path, entries):
    with open(path, 'w', encoding='utf-8') as f:
        for e in entries:
            f.write((e if isinstance(e, str) else json.dumps(e)) + '\n')
    return path


@pytest.fixture
def src(tmp_path):
    return write_session(str(tmp_path / (SID + '.jsonl')), base_entries())


def empty_inst(tmp_path, name='newhome'):
    home = str(tmp_path / name)
    return Instance(home, env=clean_env(home))


# ---------- the shared parser ----------

def test_turn_rules_queued_messages_later_reports_and_images(src):
    turns = sessions.read_turns(src)
    assert [t['uuid'] for t in turns] == ['u1', 'u2', 'u3', 'c1', 'u4']
    t1, t2, t3, t4 = turns[:4]
    assert t1['reply'] == 'On the south side.'
    # an image-only message is a turn of its own; its reply is not given to the turn before
    assert (t2['user'], t2['images'], t2['reply']) == ('[image]', 1, 'A photo of clay soil.')
    # a message typed while the agent worked joins the turn it arrived in, with its time;
    # a background-task notification delivered the same way is not the owner's
    assert t3['user'].startswith('Which herbs for the kitchen sill?\n\n[sent while the agent was working, ')
    assert t3['user'].endswith('] and mint too, please') and t3['queued'] == 1 and 'task-notification' not in t3['user']
    assert t3['base'] == 'Which herbs for the kitchen sill?'
    # the later report after background work is appended, the first answer stays
    first, later = t3['reply'].split('\n\n[later ')
    assert first == 'Basil and parsley; the search is still running.'
    assert later.endswith(']\n\nThe search finished: mint grows well on a sill.')
    assert t4['summary'] and t4['reply'] == 'Continuing.'
    assert sessions.hhmm(t3['ts']) and t3['user'].split('working, ')[1][:5] == sessions.hhmm(
        sessions.local_ts('2026-03-01T12:01:00.000Z'))


def test_reply_without_text_before_the_later_report(tmp_path):
    p = write_session(str(tmp_path / 's.jsonl'), [
        user('a', '2026-03-01T10:00:00.000Z', 'Water the beds'), said(TOOL), END,
        wake('2026-03-01T10:30:00.000Z'), said(text('Watered.')),
        user('b', None, 'Thanks'), said(text('Welcome.')), END, wake(None), said(text('One more thing.')),
    ])
    t = sessions.read_turns(p)
    assert t[0]['reply'].startswith('[later ') and t[0]['reply'].endswith(']\n\nWatered.')
    assert t[1]['reply'] == 'Welcome.\n\n[later]\n\nOne more thing.'


def test_later_reports_after_any_wake_and_in_files_without_stop_marks(tmp_path):
    peer = user('p', '2026-03-01T10:40:00.000Z', 'a message from another session', origin={'kind': 'peer'},
                isMeta=True)
    p = write_session(str(tmp_path / 's.jsonl'), [
        user('a', '2026-03-01T10:00:00.000Z', 'Plan the beds'), said(text('Beds planned.')), END,
        peer, said(TOOL), RESULT, said(text('The other session agrees.')),
        # an older file: no stop marks, a notification as plain text wakes the agent
        user('b', '2026-03-01T11:00:00.000Z', 'Water them'), said(text('Watering started.')),
        user('n', '2026-03-01T11:30:00.000Z', '<task-notification>done</task-notification>'),
        said(text('Watering finished.')),
        # a summary with a few lines before the usual start and a reminder inside
        user('c', '2026-03-02T08:00:00.000Z', 'Header line.\n' + sessions.SUMMARY_PREFIX + ' Beds.\n'
             '<system-reminder>hidden</system-reminder>\nMore.', isCompactSummary=True),
    ])
    t = sessions.read_turns(p)
    assert t[0]['reply'].split('\n\n')[0] == 'Beds planned.' and t[0]['reply'].endswith('The other session agrees.')
    assert '\n\n[later ' in t[0]['reply'] and 'another session' not in t[0]['user']
    assert t[1]['reply'].startswith('Watering started.\n\n[later ') and t[1]['reply'].endswith('Watering finished.')
    assert t[2]['user'] == sessions.SUMMARY_PREFIX + ' Beds.\nMore.' and t[2]['summary']


# ---------- extract ----------

def test_extract_writes_turns_chunks_and_index(tmp_path, src):
    inst = empty_inst(tmp_path)
    out, index = migrate.extract(inst, src, str(tmp_path / 'work'), chunk_chars=60000)
    with open(os.path.join(out, 'turns.jsonl'), encoding='utf-8') as f:
        rows = [json.loads(line) for line in f]
    assert [r['n'] for r in rows] == [1, 2, 3, 4, 5] and index['turns'] == 5 and index['summaries'] == 1
    assert set(rows[0]) == {'n', 'uuid', 'ts', 'user', 'reply', 'summary', 'images', 'queued', 'hash'}
    assert rows[1]['images'] == 1 and rows[2]['queued'] == 1 and rows[3]['summary']
    # the oversized turn stays whole in turns.jsonl and is cut in its chunk
    assert len(rows[4]['user']) > 100000 and len(rows[4]['reply']) > 90000
    assert index['source']['session_id'] == SID and index['source']['size'] == os.path.getsize(src)
    assert index['first_ts'] == rows[0]['ts'] and index['last_ts'] == rows[4]['ts']
    files = [c['file'] for c in index['chunks']]
    assert files == ['chunks/001.md', 'chunks/002.md']
    assert [(c['first'], c['last']) for c in index['chunks']] == [(1, 4), (5, 5)]
    for c in index['chunks']:
        body = open(os.path.join(out, c['file']), encoding='utf-8').read()
        assert len(body) <= 60000 and len(body) == c['chars']
    one = open(os.path.join(out, 'chunks/001.md'), encoding='utf-8').read()
    assert '## Turn 3 · ' in one and 'id u3' in one and 'side chain' not in one and 'meta, never' not in one
    assert 'file' not in one.split('## Turn 1')[1].split('## Turn 2')[0].replace('turns.jsonl', '')
    two = open(os.path.join(out, 'chunks/002.md'), encoding='utf-8').read()
    assert two.count('[... cut here: ') == 2 and 'the whole turn 5 is in turns.jsonl' in two

    # small chunks: a chunk boundary never splits a turn, every turn is in exactly one chunk
    out2, index2 = migrate.extract(inst, src, str(tmp_path / 'work'), chunk_chars=1200)
    spans = [(c['first'], c['last']) for c in index2['chunks']]
    assert sorted(n for a, b in spans for n in range(a, b + 1)) == [1, 2, 3, 4, 5]
    for c in index2['chunks']:
        body = open(os.path.join(out2, c['file']), encoding='utf-8').read()
        assert len(body) <= 1200
        assert [n for n in range(1, 6) if '## Turn %d · ' % n in body] == list(range(c['first'], c['last'] + 1))
    assert sorted(os.listdir(os.path.join(out2, 'chunks'))) == [os.path.basename(f['file']) for f in index2['chunks']]


def test_extract_finds_a_session_by_id_and_defaults_the_folder(tmp_path):
    inst = empty_inst(tmp_path)
    inst.claude_projects_dir = str(tmp_path / 'claude-projects')       # never the real one
    proj = os.path.join(inst.claude_projects_dir, '-work-garden')
    os.makedirs(proj)
    write_session(os.path.join(proj, SID + '.jsonl'), base_entries()[:7])
    out, index = migrate.extract(inst, SID)
    assert out == os.path.join(inst.home, 'migrate', SID) and index['turns'] == 1
    with pytest.raises(KonvolutError, match='No session'):
        migrate.extract(inst, 'b0000000-0000-4000-8000-000000000000')
    with pytest.raises(KonvolutError, match='No such session file'):
        migrate.extract(inst, '/no/such/file.jsonl')


# ---------- plans ----------

def plan_new_map():
    return {
        'session_label': 'spring talk',
        'families': {'outdoor': 'Outdoor', 'indoor': 'Indoor'},
        'topics': [
            {'id': 'soil', 'existing': False, 'label': 'Soil', 'name': 'Soil experiments', 'family': 'outdoor',
             'about': 'Beds and soil.',
             'conclusions': [{'date': '2026-03-01', 'text': 'Beds go to the south side.'}],
             'debts': [{'text': 'Test the clay.', 'status': 'done', 'date': '2026-03-01'},
                       {'text': 'Build a compost box.', 'status': 'deferred', 'date': '2026-03-01',
                        'until': '2026-04-01'},
                       {'text': 'Buy a hose.', 'status': 'open', 'date': '2026-03-01'}]},
            {'id': 'herbs', 'existing': False, 'label': 'Herbs', 'name': 'Herbs on the kitchen sill',
             'family': 'indoor', 'conclusions': [{'date': '2026-03-01', 'text': 'Mint grows well on a sill.'}],
             'debts': [{'text': 'Buy pots.', 'status': 'dropped', 'date': '2026-03-01'}]},
            {'id': 'shed_work', 'existing': False, 'label': 'Shed', 'name': 'Shed repairs', 'family': 'outdoor'},
        ],
        'links': [{'from': 'herbs', 'to': 'soil', 'mode': 'conclusions_only'},
                  {'from': 'shed_work', 'to': 'soil', 'mode': 'occasional_reference'}],
        'assignments': [
            {'n': 1, 'uuid': 'u1', 'topic': 'soil', 'gist': 'Where the beds go'},
            {'n': 2, 'uuid': 'u2', 'topic': 'soil', 'unsure': True},
            {'n': 3, 'uuid': 'u3', 'topic': 'herbs', 'second': 'soil', 'gist': 'Herbs for the sill'},
            {'n': 4, 'uuid': 'c1', 'topic': 'soil'},
            {'n': 5, 'uuid': 'u4', 'topic': 'shed_work', 'gist': 'Shed notes'},
        ],
    }


def work(tmp_path, src, plan, inst=None):
    inst = inst or empty_inst(tmp_path)
    out, _ = migrate.extract(inst, src, str(tmp_path / 'work'))
    save_plan(out, plan)
    return inst, out


def save_plan(out, plan):
    with open(os.path.join(out, 'plan.json'), 'w', encoding='utf-8') as f:
        json.dump(plan, f)


def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def snapshot(inst):
    files = {}
    for root, _, names in os.walk(inst.home):
        if os.sep + 'run' in root or os.sep + 'migrate' in root:
            continue
        for n in names:
            p = os.path.join(root, n)
            if n != 'migrations.json':
                files[os.path.relpath(p, inst.home)] = read(p)
    return files


# ---------- apply into a new map ----------

def test_apply_creates_a_new_map_with_explicit_ids_and_only_the_planned_links(tmp_path, src):
    inst, out = work(tmp_path, src, plan_new_map())
    summary = migrate.check(inst, out)
    assert 'There is no map in this home yet' in summary and 'Unsure assignments (1):' in summary
    assert '#2 -> soil: [image]' in summary and 'The check passed' in summary
    assert not os.path.exists(inst.home + '/state.json')          # check writes nothing
    migrate.apply(inst, out, workdir=str(tmp_path))
    inst = Instance(inst.home, env=clean_env(inst.home))
    st = MapState(inst).load()
    by_id = topics_by_id(st)
    assert [t['id'] for t in st['topics']] == ['soil', 'herbs', 'shed_work']      # exactly the planned ids
    assert (by_id['soil']['label'], by_id['soil']['name'], by_id['soil']['family']) == (
        'Soil', 'Soil experiments', 'outdoor')
    assert by_id['herbs']['family'] == 'indoor' and st['families'] == {'outdoor': 'Outdoor', 'indoor': 'Indoor'}
    assert st['links'] == [{'from': 'herbs', 'to': 'soil', 'mode': 'conclusions_only'},
                           {'from': 'shed_work', 'to': 'soil', 'mode': 'occasional_reference'}]
    assert st['default'] == 'soil' and inst.workdir == str(tmp_path)
    assert layout.check_layout(st['topics'], st['canvas']) == []
    assert layout.all_reachable(layout.compute_neighbours(st['topics']))
    # historical dates and statuses survive
    soil = cards.load_card(inst, 'soil')
    assert soil.about() == 'Beds and soil.'
    assert [(c['date'], c['text']) for c in soil.items('conclusions')] == [('2026-03-01', 'Beds go to the south side.')]
    assert [(d['num'], d['status'], d['until'], d['date']) for d in soil.items('debts')] == [
        (1, 'done', '', '2026-03-01'), (2, 'deferred', '2026-04-01', '2026-03-01'), (3, 'open', '', '2026-03-01')]
    assert '- [2] deferred until 2026-04-01 · 2026-03-01 · Build a compost box.' in read(inst.card_path('soil'))
    assert cards.load_card(inst, 'herbs').items('debts')[0]['status'] == 'dropped'
    # the archive for the Conversation tab and the transcripts
    past = json.load(open(inst.past_messages_path))
    key = migrate.session_key(SID)
    assert past['sessions'][key]['short'] == 'spring talk #{n}'
    assert [(m['num'], m['own'], m['other']) for m in past['topics']['soil']] == [
        (1, True, ''), (2, True, ''), (3, False, 'herbs'), (4, True, '')]
    assert past['topics']['soil'][1]['gist'] == '[image]' and past['topics']['soil'][1]['unsure']
    assert past['topics']['soil'][3]['gist'] == history.SUMMARY_GIST and past['topics']['soil'][3]['summary']
    assert [m['msg'] for m in past['topics']['herbs']] == [key + '3']
    h = read(os.path.join(inst.history_dir, 'herbs.md'))
    assert h.startswith('# Conversation of topic "Herbs" (herbs)')
    assert '<!-- konvolut-import begin %s -->' % key in h and 'mint grows well on a sill' in h
    assert '[sent while the agent was working, ' in h and '[later ' in h
    assert 'Main topic: "Herbs" (herbs)' in read(os.path.join(inst.history_dir, 'soil.md'))
    rec = migrate.load_migrations(inst)['sessions'][SID]
    assert rec['created'] == ['herbs', 'shed_work', 'soil'] and rec['transcripts'] == {
        'herbs': 'owned', 'shed_work': 'owned', 'soil': 'owned'}
    assert [t['uuid'] for t in rec['turns']] == ['u1', 'u2', 'u3', 'c1', 'u4']
    # the start-up text of a topic session points to its transcript
    from konvolut import context
    assert os.path.join(inst.history_dir, 'soil.md') in context.startup_text(inst, by_id['soil'])


def test_reapply_is_idempotent_and_accepts_the_topics_it_created(tmp_path, src):
    inst, out = work(tmp_path, src, plan_new_map())
    migrate.apply(inst, out, workdir=str(tmp_path))
    before = snapshot(inst)
    rec_before = read(migrate.migrations_path(inst))
    summary = migrate.check(inst, out)          # the ids now exist, but this import made them
    assert 'made by the earlier import' in summary and 'card: +0 conclusions, +0 debts (4 applied before)' in summary
    migrate.apply(inst, out)
    assert snapshot(inst) == before and read(migrate.migrations_path(inst)) == rec_before


def test_an_apply_cut_short_is_recognised_as_the_same_import(tmp_path, src, monkeypatch):
    inst, out = work(tmp_path, src, plan_new_map())
    real, calls = cards.update_card, []

    def fail_on_the_second_card(*a, **k):
        calls.append(a[1])
        if len(calls) == 2:
            raise KonvolutError('the editor kept saving the card')
        return real(*a, **k)
    monkeypatch.setattr(cards, 'update_card', fail_on_the_second_card)
    with pytest.raises(KonvolutError, match='kept saving'):
        migrate.apply(inst, out, workdir=str(tmp_path))
    monkeypatch.setattr(cards, 'update_card', real)
    inst = Instance(inst.home, env=clean_env(inst.home))
    assert [t['id'] for t in MapState(inst).load()['topics']] == ['soil', 'herbs', 'shed_work']
    assert 'made by the earlier import' in migrate.check(inst, out)       # not a clash with its own topics
    migrate.apply(inst, out)
    soil = read(inst.card_path('soil'))
    assert soil.count('Beds go to the south side.') == 1 and soil.count('Buy a hose.') == 1
    assert read(inst.card_path('herbs')).count('Mint grows well on a sill.') == 1


def test_an_unrelated_topic_with_the_same_id_is_a_clash(tmp_path, src, home):
    inst = Instance(home, env=clean_env(home))
    plan = plan_new_map()
    plan['topics'][0]['id'] = 'garden'            # on the map already, not made by this import
    for a in plan['assignments']:
        a['topic'] = 'garden' if a['topic'] == 'soil' else a['topic']
        a['second'] = 'garden' if a.get('second') == 'soil' else a.get('second')
    plan['links'] = []
    inst, out = work(tmp_path, src, plan, inst)
    with pytest.raises(KonvolutError, match='the map already has a topic with this id'):
        migrate.check(inst, out)
    with pytest.raises(KonvolutError, match='nothing was written'):
        migrate.apply(inst, out)
    # an orphan card file is a clash too
    plan['topics'][0]['id'] = 'pond'
    for a in plan['assignments']:
        a['topic'] = 'pond' if a['topic'] == 'garden' else a['topic']
        a['second'] = 'pond' if a.get('second') == 'garden' else a.get('second')
    save_plan(out, plan)
    with open(inst.card_path('pond'), 'w') as f:
        f.write('# Pond\n')
    with pytest.raises(KonvolutError, match='belongs to no topic on the map'):
        migrate.check(inst, out)
    # and a topic made by another import is not "made by this import"
    os.remove(inst.card_path('pond'))
    migrate.apply(inst, out)
    other = 'f0000000-0000-4000-8000-000000000002'
    src2 = write_session(str(tmp_path / (other + '.jsonl')), base_entries()[:7])
    out2, _ = migrate.extract(inst, src2, str(tmp_path / 'work2'))
    save_plan(out2, {'families': {}, 'topics': [{'id': 'pond', 'existing': False, 'label': 'Pond', 'name': 'Pond',
                                                 'family': 'outdoor'}],
                     'assignments': [{'n': 1, 'uuid': 'u1', 'topic': 'pond'}]})
    with pytest.raises(KonvolutError, match='the map already has a topic with this id'):
        migrate.check(inst, out2)


# ---------- apply into an existing map ----------

def plan_existing():
    return {
        'session_label': 'spring talk',
        'families': {},
        'topics': [
            {'id': 'garden', 'existing': True,
             'conclusions': [{'date': '2026-02-10', 'text': 'Beds go to the south side.'},      # in the card already
                             {'date': '2026-02-11', 'text': 'Clay needs sand.'}],
             'debts': [{'text': 'Buy a hose.', 'status': 'open', 'date': '2026-02-11'}]},
            {'id': 'kitchen', 'existing': True, 'debts': [{'text': 'Buy pots.', 'status': 'open', 'date': '2026-02-12'}]},
            {'id': 'soil', 'existing': False, 'label': 'Soil', 'name': 'Soil experiments', 'family': 'outdoor'},
        ],
        'links': [{'from': 'kitchen', 'to': 'garden', 'mode': 'conclusions_only'},     # exists: kept as it is
                  {'from': 'soil', 'to': 'garden', 'mode': 'conclusions'}],
        'assignments': [
            {'n': 1, 'uuid': 'u1', 'topic': 'garden'},
            {'n': 2, 'uuid': 'u2', 'topic': 'soil'},
            {'n': 3, 'uuid': 'u3', 'topic': 'kitchen', 'second': 'garden'},
            {'n': 4, 'uuid': 'c1', 'topic': 'garden'},
            {'n': 5, 'uuid': 'u4', 'topic': 'soil'},
        ],
    }


def test_apply_into_an_existing_map_appends_and_preserves(tmp_path, src, inst):
    old_garden_history = read(os.path.join(inst.history_dir, 'garden.md'))
    other = {'msg': 'old1', 'session': 'old', 'num': 1, 'ts': '2026-01-01T10:00', 'gist': 'Beds', 'unsure': False,
             'own': True, 'other': '', 'user': 'Q', 'asst': 'A', 'summary': False}
    with open(inst.past_messages_path, 'w') as f:
        json.dump({'topics': {'garden': [other], 'attic': [dict(other, msg='old2', num=2)]},
                   'sessions': {'old': {'short': 'old #{n}', 'title': 'old {n}'}}}, f)
    state_before = MapState(inst).load()
    inst, out = work(tmp_path, src, plan_existing(), inst)
    summary = migrate.check(inst, out)
    assert 'Links already on the map, kept as they are: kitchen -> garden (sees everything)' in summary
    assert 'existing file kept, a part from this import appended' in summary
    migrate.apply(inst, out)
    st = MapState(inst).load()
    # existing topics untouched, one new topic, one new link, the existing link keeps its mode
    assert [t for t in st['topics'] if t['id'] != 'soil'] == state_before['topics']
    assert {'from': 'kitchen', 'to': 'garden', 'mode': 'full_history'} in st['links']
    assert st['links'][-1] == {'from': 'soil', 'to': 'garden', 'mode': 'conclusions_only'}
    assert len(st['links']) == len(state_before['links']) + 1 and st['default'] == 'kitchen'
    # the card got only what it did not have, with the planned dates; nothing else on it changed
    g = read(inst.card_path('garden'))
    assert g.count('Beds go to the south side.') == 1
    assert '- [3] 2026-02-11 · Clay needs sand.' in g and '- [4] open · 2026-02-11 · Buy a hose.' in g
    # (the conclusions written before items had numbers got theirs: that is all that changed in their lines)
    unnumbered = [re.sub(r'^- \[\d+\] (?=\d{4}-)', '- ', line) for line in g.split('\n')]
    assert all(line in unnumbered for line in CARDS['garden'].split('\n'))
    # the past messages of other sessions are kept
    past = json.load(open(inst.past_messages_path))
    assert past['topics']['attic'] == [dict(other, msg='old2', num=2)] and past['topics']['garden'][0] == other
    assert past['sessions']['old'] == {'short': 'old #{n}', 'title': 'old {n}'}
    assert [m['num'] for m in past['topics']['garden']] == [1, 1, 3, 4]
    # the transcript that was there before is kept; this import's part is appended, delimited
    h = read(os.path.join(inst.history_dir, 'garden.md'))
    assert h.startswith(old_garden_history.rstrip('\n') + '\n\n<!-- konvolut-import begin ')
    assert h.rstrip().endswith('<!-- konvolut-import end %s -->' % migrate.session_key(SID))
    rec = migrate.load_migrations(inst)['sessions'][SID]
    assert rec['transcripts'] == {'garden': 'section', 'kitchen': 'owned', 'soil': 'owned'}
    assert rec['links'] == [['soil', 'garden']] and rec['created'] == ['soil']
    # a second apply changes nothing: the part is replaced by the same part
    before = snapshot(inst)
    migrate.apply(inst, out)
    assert snapshot(inst) == before


def test_edited_and_closed_items_are_not_added_again(tmp_path, src, inst):
    inst, out = work(tmp_path, src, plan_existing(), inst)
    migrate.apply(inst, out)
    # the owner corrects the imported debt and closes it, rewrites a conclusion, removes the imported link
    path = inst.card_path('garden')
    text = read(path).replace('Buy a hose.', 'Buy a long hose.').replace('[4] open', '[4] done')
    text = text.replace('Clay needs sand.', 'Clay needs sand and compost.')
    with open(path, 'w') as f:
        f.write(text)
    MapState(inst).update(lambda s: s.update(links=[l for l in s['links'] if l['from'] != 'soil']))
    migrate.apply(inst, out)
    g = read(path)
    assert 'Buy a hose.' not in g and '- [4] done' in g and 'Clay needs sand.' not in g
    assert not [l for l in MapState(inst).load()['links'] if l['from'] == 'soil']
    assert 'not added again: soil -> garden' in migrate.check(inst, out)


def test_an_unmanaged_transcript_is_preserved(tmp_path, src, inst):
    # garden.md has material that is in no archive (made by hand): it survives the import and its repeat
    p = os.path.join(inst.history_dir, 'garden.md')
    with open(p, 'a') as f:
        f.write('A note written by hand.\n')
    hand = read(p)
    inst, out = work(tmp_path, src, plan_existing(), inst)
    migrate.apply(inst, out)
    plan = plan_existing()
    plan['assignments'][0]['topic'] = 'soil'           # the owner moves turn 1 elsewhere and applies again
    save_plan(out, plan)
    migrate.apply(inst, out)
    h = read(p)
    assert h.startswith(hand.rstrip('\n')) and 'A note written by hand.' in h
    assert h.count('<!-- konvolut-import begin') == 1 and '### spring talk #1 ' not in h
    # all turns move away from garden: its part goes, the file stays as it was
    for a in plan['assignments']:
        if a['topic'] == 'garden':
            a['topic'] = 'soil'
        if a.get('second') == 'garden':
            a['second'] = ''
    save_plan(out, plan)
    migrate.apply(inst, out)
    assert read(p).rstrip('\n') == hand.rstrip('\n')


def test_a_hand_edit_of_a_transcript_the_import_made_is_kept(tmp_path, src):
    inst, out = work(tmp_path, src, plan_new_map())
    migrate.apply(inst, out, workdir=str(tmp_path))
    p = os.path.join(inst.history_dir, 'herbs.md')
    with open(p, 'a', encoding='utf-8') as f:
        f.write('\nA note written by hand: the sill faces east.\n')
    plan = plan_new_map()
    plan['assignments'][2]['gist'] = 'Herbs for the sill, and mint'
    save_plan(out, plan)
    assert 'herbs.md: existing file kept, its part from this import replaced' in migrate.check(inst, out)
    migrate.apply(inst, out)
    h = read(p)
    assert 'A note written by hand: the sill faces east.' in h and 'Herbs for the sill, and mint' in h
    assert h.count('<!-- konvolut-import begin') == 1
    rec = migrate.load_migrations(inst)['sessions'][SID]
    assert rec['transcripts']['herbs'] == 'section' and rec['transcripts']['soil'] == 'owned'
    # a file the import made and nobody touched is still rewritten as a whole
    assert read(os.path.join(inst.history_dir, 'soil.md')).startswith('# Conversation of topic "Soil" (soil)')


# ---------- a grown session ----------

def test_grown_session_adds_new_turns_and_refreshes_the_last_answer(tmp_path, inst):
    entries = base_entries()
    path = str(tmp_path / (SID + '.jsonl'))
    # extracted while turn 3 waited for its background work: the later report is not written yet
    write_session(path, entries[:entries.index(wake('2026-03-01T12:20:00.000Z'))])
    plan = plan_existing()
    plan['assignments'] = plan['assignments'][:3]
    inst, out = work(tmp_path, path, plan, inst)
    migrate.apply(inst, out)
    past = json.load(open(inst.past_messages_path))
    assert '[later' not in past['topics']['kitchen'][0]['asst']
    # the session grew: the later report of turn 3 and two more turns
    write_session(path, base_entries())
    migrate.extract(inst, path, out)
    with pytest.raises(KonvolutError, match='Turns without an assignment: 4-5'):
        migrate.check(inst, out)
    save_plan(out, plan_existing())
    summary = migrate.check(inst, out)
    assert 'imported before (3 turns); new turns now: 2. The answer of turn 3 has grown' in summary
    migrate.apply(inst, out)
    past = json.load(open(inst.past_messages_path))
    k = past['topics']['kitchen']
    assert len(k) == 1 and k[0]['asst'].endswith('mint grows well on a sill.') and '[later ' in k[0]['asst']
    assert [m['num'] for m in past['topics']['soil']] == [2, 5]
    assert read(inst.card_path('garden')).count('Buy a hose.') == 1
    # an earlier turn that changed stops the import
    changed = base_entries()
    changed[2] = user('u1', '2026-03-01T10:00:00.000Z', 'Where should the beds go, really?')
    write_session(path, changed)
    migrate.extract(inst, path, out)
    before = snapshot(inst)
    with pytest.raises(KonvolutError, match=r'has changed since it was imported \(turns 1 are not the same'):
        migrate.apply(inst, out)
    assert snapshot(inst) == before
    write_session(path, base_entries()[:7])
    migrate.extract(inst, path, out)
    with pytest.raises(KonvolutError, match='imported before with 5 turns, the extraction has only 1'):
        migrate.check(inst, out)


# ---------- check: each validation ----------

@pytest.mark.parametrize('change, message', [
    (lambda p: p['topics'].append(dict(p['topics'][0])), 'is in the plan twice'),
    (lambda p: p['topics'][0].update(id='Soil-1'), 'is not valid'),
    (lambda p: p['topics'][0].update(id='soil\n'), 'is not valid'),
    (lambda p: p['topics'][0].pop('existing'), '"existing" must be true or false'),
    (lambda p: p['topics'][0].update(existing=True), 'is marked existing but is not on the map'),
    (lambda p: p['topics'][0].pop('label'), 'needs a "label"'),
    (lambda p: p['topics'][0].update(label='x' * 41), 'needs a "label"'),
    (lambda p: p['topics'][0].pop('name'), 'needs a "name"'),
    (lambda p: p['topics'][0].update(family='water'), 'the family "water" is neither'),
    (lambda p: p['families'].update({'Bad Family': 'x'}), 'Family id "Bad Family"'),
    (lambda p: p['topics'][0]['conclusions'].append({'date': '1.3.2026', 'text': 'x'}), '"date" must be YYYY-MM-DD'),
    (lambda p: p['topics'][0]['conclusions'].append({'date': '2026-03-01', 'text': ' Beds go to the south  side. '}),
     'the same text is in the plan twice'),
    (lambda p: p['topics'][0]['debts'].append({'text': 'x', 'status': 'later'}), '"status" must be one of'),
    (lambda p: p['topics'][0]['debts'].append({'text': 'x', 'status': 'deferred'}), 'needs "until"'),
    (lambda p: p['topics'][0]['debts'].append({'text': 'x', 'status': 'open', 'until': '2026-05-01'}),
     'only a deferred debt has "until"'),
    (lambda p: p['topics'][0]['debts'].append({'text': ''}), 'needs a "text"'),
    (lambda p: p['links'].append({'from': 'soil', 'to': 'pond', 'mode': 'conclusions_only'}), 'both ends must be'),
    (lambda p: p['links'].append({'from': 'soil', 'to': 'soil', 'mode': 'conclusions_only'}), 'cannot look at itself'),
    (lambda p: p['links'].append({'from': 'soil', 'to': 'herbs', 'mode': 'friends'}), 'the mode must be one of'),
    (lambda p: p['links'].append(dict(p['links'][0])), 'is in the plan twice'),
    (lambda p: p['assignments'].pop(1), 'Turns without an assignment: 2'),
    (lambda p: p['assignments'].append(dict(p['assignments'][0])), 'Turns assigned more than once: 1'),
    (lambda p: p['assignments'].append({'n': 9, 'topic': 'soil'}), 'turns that do not exist: 9'),
    (lambda p: p['assignments'][0].update(uuid='u2'), 'Turn 1: "uuid" must be the id of the turn'),
    (lambda p: p['assignments'][0].pop('uuid'), 'Turn 1: "uuid" must be the id of the turn'),
    (lambda p: p['assignments'][0].update(topic='garden'), 'is not in "topics" of the plan'),
    (lambda p: p['assignments'][0].update(second='soil'), '"second" must be another topic'),
    (lambda p: p.update(default='pond'), '"default" must be a topic of the plan'),
    (lambda p: p.update(topics=[]), '"topics" must be a non-empty list'),
])
def test_check_reports_each_problem(tmp_path, src, change, message):
    plan = plan_new_map()
    change(plan)
    inst, out = work(tmp_path, src, plan)
    with pytest.raises(KonvolutError, match=message):
        migrate.check(inst, out)


def test_full_uuid_and_prefix_are_accepted(tmp_path):
    uid = 'c0ffee00-1111-4222-8333-444455556666'
    p = write_session(str(tmp_path / (SID + '.jsonl')), [user(uid, '2026-03-01T10:00:00.000Z', 'Beds?'),
                                                          said(text('South.'))])
    plan = {'families': {'outdoor': 'Outdoor'}, 'topics': [
        {'id': 'beds', 'existing': False, 'label': 'Beds', 'name': 'Beds', 'family': 'outdoor'}],
        'assignments': [{'n': 1, 'uuid': uid[:8], 'topic': 'beds'}]}
    inst, out = work(tmp_path, p, plan)
    assert 'The check passed' in migrate.check(inst, out)
    plan['assignments'][0]['uuid'] = uid[:7]
    save_plan(out, plan)
    with pytest.raises(KonvolutError, match='first 8 characters'):
        migrate.check(inst, out)


# ---------- the skill and the command line ----------

def test_install_skill_copies_the_skill_and_names_the_command(tmp_path):
    dest = migrate.install_skill('/opt/konvolut/bin/konvolut', str(tmp_path / 'skills'))
    assert dest == str(tmp_path / 'skills' / 'konvolut-migrate')
    text = read(os.path.join(dest, 'SKILL.md'))
    assert 'Command path: `/opt/konvolut/bin/konvolut`' in text
    assert migrate.skills_dir({'CLAUDE_CONFIG_DIR': '/cfg'}) == '/cfg/skills'


def test_the_skill_file_is_a_valid_skill():
    text = read(os.path.join(migrate.SKILL_DIR, 'SKILL.md'))
    assert text.startswith('---\n')
    front = text.split('---\n')[1]
    fields = dict(line.split(': ', 1) for line in front.strip().split('\n') if ': ' in line and not line[0].isspace())
    assert fields['name'] == 'konvolut-migrate'
    assert 'migrate' in front.lower() and 'konvolut' in front.lower() and len(front) < 1536
    assert len(text.split('\n')) <= 220 and migrate.SKILL_PATH_LINE.search(text)
    for cmd in ('migrate extract', 'migrate check', 'migrate apply', 'notes.md', 'plan.json'):
        assert cmd in text


def test_command_line(tmp_path, src):
    home = str(tmp_path / 'clihome')
    fake = tmp_path / 'bin'
    fake.mkdir()
    (fake / 'claude').write_text('#!/bin/sh\necho "9.9.9 (Claude Code)"\n')       # never the real claude
    (fake / 'claude').chmod(0o755)
    env = clean_env(home, HOME=str(tmp_path / 'user'), PATH=str(fake) + os.pathsep + os.environ.get('PATH', ''))
    run = lambda *a: subprocess.run([sys.executable, EXE] + list(a), env=env, capture_output=True, text=True)
    r = run('migrate', 'extract', src, '--out', str(tmp_path / 'w'))
    assert r.returncode == 0 and 'Extracted 5 turns' in r.stdout
    save_plan(str(tmp_path / 'w'), plan_new_map())
    r = run('migrate', 'check', str(tmp_path / 'w'), '--home', home)
    assert r.returncode == 0 and 'The check passed' in r.stdout
    r = run('--home', home, 'migrate', 'apply', str(tmp_path / 'w'), '--workdir', str(tmp_path), '--session-chars', 'x')
    assert r.returncode == 1 and '--session-chars needs a positive number' in r.stderr
    r = run('--home', home, 'migrate', 'apply', str(tmp_path / 'w'), '--workdir', str(tmp_path), '--no-sessions')
    assert r.returncode == 0 and 'not written (--no-sessions)' in r.stdout
    projects = str(tmp_path / 'user' / '.claude' / 'projects')
    assert not os.path.exists(projects)
    r = run('--home', home, 'migrate', 'apply', str(tmp_path / 'w'), '--session-chars=100000')
    assert r.returncode == 0 and 'Applied.' in r.stdout and os.path.exists(os.path.join(home, 'state.json'))
    assert 'soil: a new session holds its 4 imported messages' in r.stdout
    seeded = migrate.load_migrations(Instance(home, env=clean_env(home)))['sessions'][SID]['seeded']['soil']['path']
    assert seeded.startswith(sessions.project_dir(projects, str(tmp_path)) + os.sep)
    assert {e['version'] for e in chain(seeded)} == {'9.9.9'}
    r = run('migrate', 'install-skill')
    assert r.returncode == 0 and str(tmp_path / 'user' / '.claude' / 'skills' / 'konvolut-migrate') in r.stdout
    assert os.path.exists(str(tmp_path / 'user' / '.claude' / 'skills' / 'konvolut-migrate' / 'SKILL.md'))
    save_plan(str(tmp_path / 'w'), {'topics': []})
    r = run('migrate', 'check', str(tmp_path / 'w'))
    assert r.returncode == 1 and 'nothing was written' in r.stderr
    assert run('migrate').returncode == 2


def test_new_topics_of_a_family_go_next_to_it(tmp_path, src, home):
    inst = Instance(home, env=clean_env(home))
    plan = plan_existing()
    inst, out = work(tmp_path, src, plan, inst)
    migrate.apply(inst, out)
    st = MapState(inst).load()
    assert layout.check_layout(st['topics'], st['canvas']) == []
    by_id = topics_by_id(st)
    near = min(st['topics'][:-1], key=lambda t: (t['x'] - by_id['soil']['x']) ** 2 + (t['y'] - by_id['soil']['y']) ** 2)
    assert near['family'] == 'outdoor'


def test_write_home_fixture_is_untouched_by_check(tmp_path, src):
    home = write_home(str(tmp_path / 'h'))
    inst = Instance(home, env=clean_env(home))
    inst, out = work(tmp_path, src, plan_existing(), inst)
    before = snapshot(inst)
    migrate.check(inst, out)
    assert snapshot(inst) == before and not os.path.exists(migrate.migrations_path(inst))


# ---------- seeded topic sessions ----------

def session_file(inst, tid):
    inst = Instance(inst.home, env=clean_env(inst.home))
    t = topics_by_id(MapState(inst).load())[tid]
    return sessions.session_path(inst.session_dir(), t['session'])


def records(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def append(path, *entries):
    with open(path, 'a', encoding='utf-8') as f:
        for e in entries:
            f.write(json.dumps(e) + '\n')


def chain(path):
    """The message records of a session file, without the records that name it."""
    return [r for r in records(path) if r.get('type') in ('user', 'assistant')]


def imported_nums(path):
    """The numbers of the imported messages in a seeded session, from their hidden marks."""
    return [r[sessions.IMPORT_FIELD]['message'] for r in chain(path)
            if r['type'] == 'user' and 'message' in r.get(sessions.IMPORT_FIELD, {})]


def test_a_seeded_session_holds_the_imported_turns_in_a_resumable_chain(tmp_path, src):
    inst, out = work(tmp_path, src, plan_new_map())
    report = migrate.apply(inst, out, workdir=str(tmp_path))
    assert '  soil: a new session holds its 4 imported messages; opening the topic resumes it' in report
    path = session_file(inst, 'soil')
    # never the real projects folder: the tests point it at a temporary one
    assert path.startswith(str(tmp_path)) and path.endswith('.jsonl')
    sid = os.path.basename(path)[:-6]
    A = records(path)
    # named after the topic, with the same records claude -n writes for a new topic's session
    assert A[:2] == [{'type': 'custom-title', 'customTitle': 'Soil', 'sessionId': sid},
                     {'type': 'agent-name', 'agentName': 'Soil', 'sessionId': sid}]
    R = A[2:]
    # an opening note, the 4 imported turns, a closing marker
    assert [r['type'] for r in R] == ['user', 'assistant'] * 6
    assert R[0]['parentUuid'] is None and all(R[i]['parentUuid'] == R[i - 1]['uuid'] for i in range(1, len(R)))
    assert len({r['uuid'] for r in R}) == len(R)
    stamps = [r['timestamp'] for r in R]
    assert all(s.endswith('Z') for s in stamps) and stamps == sorted(set(stamps))
    for r in R:
        assert (r['sessionId'], r['cwd'], r['isSidechain'], r['userType']) == (sid, str(tmp_path), False, 'external')
        assert r['version'] == sessions.FALLBACK_VERSION          # the configured claude prints no version
    for r in R[1::2]:
        m = r['message']
        assert m['id'].startswith('msg_konvolut_') and m['role'] == 'assistant' and m['stop_reason'] == 'end_turn'
        assert 'model' not in m          # a model here would be forced on the topic when it is resumed
        assert [b['type'] for b in m['content']] == ['text']
    # every record carries the hidden mark; both records of a pair the same one
    marks = [r[sessions.IMPORT_FIELD] for r in R[0::2]]
    assert marks == [{'note': 'start', 'left_out': 0}, {'message': 1}, {'message': 2},
                     {'message': 3, 'main_topic': 'herbs'}, {'message': 4, 'summary': True}, {'note': 'end'}]
    assert [r[sessions.IMPORT_FIELD] for r in R[1::2]] == marks
    users = [r['message']['content'] for r in R[0::2]]
    transcript = os.path.join(inst.history_dir, 'soil.md')
    assert users[0].startswith('[Konvolut: the messages below are imported from the earlier conversation "spring '
                               'talk" (Claude Code session %s)' % SID)
    assert 'tool calls and intermediate steps are not included' in users[0] and transcript in users[0]
    assert 'not loaded' not in users[0] and users[0].endswith(']')
    # the imported messages hold their own text, with no note in front; turn 3 has soil as second topic
    assert users[1:4] == ['Where should the beds go?', '[image]', sessions.read_turns(src)[2]['user']]
    assert users[3].startswith('Which herbs for the kitchen sill?\n\n[sent while the agent was working, ')
    # a compaction summary is not the owner's words: the one visible mark kept
    assert users[4].startswith(migrate.SUMMARY_NOTE + '\n\nThis session is being continued from a previous')
    assert users[5] == migrate.CLOSING_NOTE
    assert not any(sessions.OLD_IMPORT_NOTE in u for u in users)
    assert R[3]['message']['content'][0]['text'] == 'On the south side.'
    assert R[7]['message']['content'][0]['text'].endswith('mint grows well on a sill.')
    # the parser reads the file back: every turn, the notes too, is marked as written by the import
    turns = sessions.read_turns(path)
    assert len(turns) == 6 and all(t['imported'] for t in turns)
    rec = migrate.load_migrations(inst)['sessions'][SID]['seeded']
    assert sorted(rec) == ['herbs', 'shed_work', 'soil']
    assert rec['soil']['session'] == sid and rec['soil']['path'] == path and rec['soil']['turns'] == [1, 2, 3, 4]
    assert rec['soil']['left_out'] == 0 and rec['soil']['size'] == os.path.getsize(path)
    # what Claude Code needs to resume it: the topic now starts with --resume
    from konvolut.claude import claude_command
    inst2 = Instance(inst.home, env=clean_env(inst.home))
    t = topics_by_id(MapState(inst2).load())['soil']
    assert claude_command(inst2, t, 'S', 'G')[1:3] == ['--resume', sid]


def test_a_topic_that_has_a_session_keeps_it_untouched(tmp_path, src, inst):
    garden = sessions.session_path(inst.session_dir(), topics_by_id(MapState(inst).load())['garden']['session'])
    os.makedirs(os.path.dirname(garden))
    write_session(garden, [user('g1', '2026-02-01T10:00:00.000Z', 'My own talk about the garden'), said(text('Yes.'))])
    before = read(garden)
    MapState(inst).update(lambda s: topics_by_id(s)['kitchen'].update(first_prompt='Plan the new shelves'))
    inst, out = work(tmp_path, src, plan_existing(), inst)
    summary = migrate.check(inst, out)
    assert ('  garden: already has a session; its imported conversation is in the card\'s Conversation tab and the '
            'transcript file') in summary
    assert '  soil: gets a session holding its 2 imported messages' in summary
    report = migrate.apply(inst, out)
    assert read(garden) == before
    assert ('  garden: already has a session; its imported conversation is in the card\'s Conversation tab and the '
            'transcript file') in report
    assert '  kitchen: its session has not started yet and a first thought waits for it, so it is not seeded' in report
    assert not os.path.exists(session_file(inst, 'kitchen'))
    assert '  soil: a new session holds its 2 imported messages' in report and os.path.exists(session_file(inst, 'soil'))
    assert sorted(migrate.load_migrations(inst)['sessions'][SID]['seeded']) == ['soil']


def test_an_empty_session_file_and_one_that_appears_meanwhile_are_kept(tmp_path, src, monkeypatch):
    inst, out = work(tmp_path, src, plan_new_map())
    migrate.apply(inst, out, workdir=str(tmp_path), seed=False)
    soil, herbs = session_file(inst, 'soil'), session_file(inst, 'herbs')
    os.makedirs(os.path.dirname(soil))
    open(soil, 'w').close()                  # an empty file is a session too: never written over
    real = sessions.seeded_session

    def a_session_starts_meanwhile(sid, *a, **kw):
        if herbs.endswith(sid + '.jsonl'):
            append(herbs, {'type': 'user', 'uuid': 'started meanwhile'})
        return real(sid, *a, **kw)
    monkeypatch.setattr(sessions, 'seeded_session', a_session_starts_meanwhile)
    report = migrate.apply(inst, out)
    assert read(soil) == '' and '  soil: already has a session' in report
    assert records(herbs) == [{'type': 'user', 'uuid': 'started meanwhile'}]
    assert '  herbs: its session file appeared while the import was writing it and is left as it is' in report
    assert sorted(migrate.load_migrations(inst)['sessions'][SID]['seeded']) == ['shed_work']


def test_the_budget_keeps_the_newest_turns_and_says_where_the_rest_is(tmp_path, src):
    inst, out = work(tmp_path, src, plan_new_map())
    _, index, turns, plan = migrate.load_work(out)
    st, has_map = migrate.load_map(inst)
    _, ctx = migrate.validate(inst, index, turns, plan, st, has_map, migrate.load_migrations(inst))
    whole, nums, left = migrate.session_pairs(ctx, migrate.messages(ctx)['soil'], 'T.md', 10 ** 9)
    assert nums == [1, 2, 3, 4] and left == 0 and len(whole) == 6
    size = [len(u) + len(a) for u, a, _ in whole[1:-1]]          # the notes do not count
    budget = size[2] + size[3]
    report = migrate.apply(inst, out, workdir=str(tmp_path), session_chars=budget)
    assert ('  soil: a new session holds its 2 imported messages (the newest; 2 earlier ones exceed %d characters '
            'and are only in the transcript file)' % budget) in report
    R = chain(session_file(inst, 'soil'))
    assert [r['type'] for r in R] == ['user', 'assistant'] * 4 and R[0]['parentUuid'] is None
    first = R[0]['message']['content']
    transcript = os.path.join(inst.history_dir, 'soil.md')
    # the opening note says how many are left out: no separate note for it
    assert first.startswith('[Konvolut: the messages below are imported from the earlier conversation "spring talk"')
    assert ('The whole conversation of this topic is in the file %s. 2 earlier messages of it are not loaded into '
            'this session, to keep it small: they are only in that file.]' % transcript) in first
    assert transcript in R[1]['message']['content'][0]['text']
    assert R[0][sessions.IMPORT_FIELD] == {'note': 'start', 'left_out': 2}
    assert imported_nums(session_file(inst, 'soil')) == [3, 4] and R[-2]['message']['content'] == migrate.CLOSING_NOTE
    assert all(t['imported'] for t in sessions.read_turns(session_file(inst, 'soil')))
    # a turn is never split: one character less and only the newest turn fits
    pairs, nums, left = migrate.session_pairs(ctx, migrate.messages(ctx)['soil'], 'T.md', budget - 1)
    assert nums == [4] and left == 3 and len(pairs) == 3
    # a turn larger than the whole budget: only the opening note and the closing marker
    rec = migrate.load_migrations(inst)['sessions'][SID]['seeded']
    assert rec['shed_work']['turns'] == [] and rec['shed_work']['left_out'] == 1
    assert [r[sessions.IMPORT_FIELD] for r in chain(session_file(inst, 'shed_work'))] == [
        {'note': 'start', 'left_out': 1}] * 2 + [{'note': 'end'}] * 2


def test_reapply_rewrites_only_the_seeded_sessions_nobody_continued(tmp_path, inst):
    entries = base_entries()
    path = str(tmp_path / (SID + '.jsonl'))
    write_session(path, entries[:entries.index(wake('2026-03-01T12:20:00.000Z'))])
    plan = plan_existing()
    plan['assignments'] = plan['assignments'][:3]
    inst, out = work(tmp_path, path, plan, inst)
    migrate.apply(inst, out)
    garden, kitchen, soil = (session_file(inst, t) for t in ('garden', 'kitchen', 'soil'))
    assert imported_nums(garden) == [1, 3] and chain(garden)[-2]['message']['content'] == migrate.CLOSING_NOTE
    assert records(garden)[0]['customTitle'] == 'Garden'          # an existing topic: its label on the map
    # nothing new: a second apply leaves every file as it is
    seeded = {p: read(p) for p in (garden, kitchen, soil)}
    assert '  garden: the session this import wrote is unchanged' in migrate.apply(inst, out)
    assert {p: read(p) for p in seeded} == seeded
    # the owner continues the kitchen session
    last = records(kitchen)[-1]['uuid']
    append(kitchen, {'parentUuid': last, 'type': 'user', 'uuid': 'k1', 'timestamp': '2026-03-03T10:00:00.000Z',
                     'message': {'role': 'user', 'content': 'And where does the new tap go?'}},
           said(text('Next to the window.')))
    continued = read(kitchen)
    # the session grew: turn 3 got its later report, turns 4 and 5 are new
    write_session(path, base_entries())
    migrate.extract(inst, path, out)
    save_plan(out, plan_existing())
    report = migrate.apply(inst, out)
    assert read(kitchen) == continued
    assert ('  kitchen: the session this import wrote has been continued since and is left as it is; the new imported '
            'messages are in the card\'s Conversation tab and the transcript file only') in report
    assert '  garden: the session this import wrote, not continued since, now holds its 3 imported messages' in report
    assert imported_nums(garden) == [1, 3, 4]
    # the closing marker moved: it follows the newest imported message
    G = chain(garden)
    assert G[-2]['message']['content'] == migrate.CLOSING_NOTE and G[-3][sessions.IMPORT_FIELD]['message'] == 4
    assert [r['message']['content'] for r in G[0::2]].count(migrate.CLOSING_NOTE) == 1
    assert sessions.read_turns(garden)[2]['reply'].endswith('mint grows well on a sill.')
    assert imported_nums(soil) == [2, 5]
    rec = migrate.load_migrations(inst)['sessions'][SID]['seeded']
    assert rec['garden']['turns'] == [1, 3, 4] and rec['kitchen']['turns'] == [3]       # kitchen: as first written
    assert rec['garden']['size'] == os.path.getsize(garden)


def test_the_conversation_tab_shows_seeded_turns_once_and_the_continuation_as_new_work(tmp_path, src, inst):
    inst, out = work(tmp_path, src, plan_existing(), inst)
    migrate.apply(inst, out)
    path = session_file(inst, 'garden')
    R = records(path)
    append(path, {'parentUuid': R[-1]['uuid'], 'type': 'user', 'uuid': 'n1', 'timestamp': '2026-03-03T10:00:00.000Z',
                  'origin': {'kind': 'human'}, 'message': {'role': 'user', 'content': 'Now, about the greenhouse'}},
           said(text('Glass, not plastic.')), END)
    h = history.TopicHistory(Instance(inst.home, env=clean_env(inst.home)))
    t = topics_by_id(MapState(inst).load())['garden']
    past = h.past['garden']
    assert [m['num'] for m in past if m['session'] == migrate.session_key(SID)] == [1, 3, 4]
    own = h.own(t)
    assert [(m['msg'], m['user'], m['asst']) for m in own] == [('new1', 'Now, about the greenhouse', 'Glass, not plastic.')]
    assert h.count(t) == len(past) + 1


def test_sessions_seeded_by_older_imports_are_still_recognised(inst):
    # older imports put a note in front of every imported message and wrote no hidden mark
    t = topics_by_id(MapState(inst).load())['garden']
    path = sessions.session_path(inst.session_dir(), t['session'])
    os.makedirs(os.path.dirname(path))
    old_note = sessions.OLD_IMPORT_NOTE + ' from the earlier conversation "spring talk", message %d; tool calls are not included.]'
    write_session(path, [
        user('o0', '2026-03-01T09:00:00.000Z', sessions.OLD_IMPORT_NOTE + ': 2 earlier messages of the conversation '
             '"spring talk" that belong to this topic are not loaded into this session.]'),
        said(text('Understood.')),
        user('o3', '2026-03-01T09:00:01.000Z', old_note % 3 + '\n\nWhere should the beds go?'),
        said(text('On the south side.')),
        user('n1', '2026-03-03T10:00:00.000Z', 'Now, about the greenhouse', origin={'kind': 'human'}),
        said(text('Glass, not plastic.')), END])
    assert [r['imported'] for r in sessions.read_turns(path)] == [True, True, False]
    own = history.TopicHistory(inst).own(t)
    assert [(m['msg'], m['user'], m['asst']) for m in own] == [('new1', 'Now, about the greenhouse', 'Glass, not plastic.')]


def test_no_sessions_writes_none(tmp_path, src):
    inst, out = work(tmp_path, src, plan_new_map())
    report = migrate.apply(inst, out, workdir=str(tmp_path), seed=False)
    assert 'Topic sessions:\n  not written (--no-sessions)' in report
    assert not os.path.exists(os.path.dirname(session_file(inst, 'soil')))
    assert 'seeded' not in migrate.load_migrations(inst)['sessions'][SID]
    # a later apply without the switch seeds them
    assert '  soil: a new session holds its 4 imported messages' in migrate.apply(inst, out)
    assert os.path.exists(session_file(inst, 'soil'))


# ---------- corrections: hand edits, saves during apply, interruptions, session ids ----------

def test_a_hand_correction_inside_the_imported_part_is_kept(tmp_path, src, inst):
    inst, out = work(tmp_path, src, plan_existing(), inst)
    migrate.apply(inst, out)
    # the owner corrects a sentence inside the imported part: of a file the import made (kitchen) and of one
    # it did not make (garden)
    garden, kitchen = (os.path.join(inst.history_dir, t + '.md') for t in ('garden', 'kitchen'))
    for p, a, b in ((garden, 'On the south side.', 'On the south side, away from the walnut.'),
                    (kitchen, 'Basil and parsley;', 'Basil, parsley and chives;')):
        t = read(p)
        assert t.count(a) == 1
        with open(p, 'w', encoding='utf-8') as f:
            f.write(t.replace(a, b))
    edited = {p: read(p) for p in (garden, kitchen)}
    report = migrate.apply(inst, out)          # the same plan again
    assert {p: read(p) for p in edited} == edited
    for p in edited:
        assert ('%s: existing file kept as it is: its part from this import was changed by hand since the import '
                'wrote it, so it is not updated' % p) in report
    assert read(os.path.join(inst.history_dir, 'soil.md')).startswith('# Conversation of topic "Soil" (soil)')


def test_a_transcript_saved_during_apply_is_not_overwritten(tmp_path, src, monkeypatch):
    inst, out = work(tmp_path, src, plan_new_map())
    migrate.apply(inst, out, workdir=str(tmp_path))
    herbs = os.path.join(inst.history_dir, 'herbs.md')
    plan = plan_new_map()
    plan['assignments'][2]['gist'] = 'Herbs for the sill, and mint'
    save_plan(out, plan)
    real = migrate.atomic_write

    def an_editor_saves_just_before(path, text, expect_sig=None):
        if path == herbs:
            with open(path, 'a', encoding='utf-8') as f:
                f.write('\nA note saved in an editor just now.\n')
        return real(path, text, expect_sig=expect_sig)
    with monkeypatch.context() as m:
        m.setattr(migrate, 'atomic_write', an_editor_saves_just_before)
        report = migrate.apply(inst, out)
    h = read(herbs)
    assert 'A note saved in an editor just now.' in h and 'Herbs for the sill, and mint' not in h
    assert 'Not written:\n  %s: changed during apply; run apply again' % herbs in report
    migrate.apply(inst, out)
    h = read(herbs)
    assert 'A note saved in an editor just now.' in h and 'Herbs for the sill, and mint' in h


def test_a_session_claude_code_creates_just_before_the_first_seed_is_kept(tmp_path, src, monkeypatch):
    import errno
    inst, out = work(tmp_path, src, plan_new_map())
    migrate.apply(inst, out, workdir=str(tmp_path), seed=False)
    soil, herbs = session_file(inst, 'soil'), session_file(inst, 'herbs')
    talk = json.dumps({'type': 'user', 'uuid': 'a brand-new conversation'}) + '\n'
    link = os.link

    def claude_code_starts_first(real):
        def publish(a, b, *rest, **kw):
            if b == soil and not os.path.exists(soil):
                with open(soil, 'w', encoding='utf-8') as f:
                    f.write(talk)
            if b == herbs and real is link:
                raise OSError(errno.EPERM, 'no hard links on this file system')
            return real(a, b, *rest, **kw)
        return publish
    with monkeypatch.context() as m:
        m.setattr(os, 'replace', claude_code_starts_first(os.replace))
        m.setattr(os, 'link', claude_code_starts_first(os.link))
        report = migrate.apply(inst, out)
    assert read(soil) == talk
    assert '  soil: its session file appeared while the import was writing it and is left as it is' in report
    # without hard links the first seed is still written, by an exclusive create
    assert imported_nums(herbs) == [3] and imported_nums(session_file(inst, 'shed_work')) == [5]
    assert sorted(migrate.load_migrations(inst)['sessions'][SID]['seeded']) == ['herbs', 'shed_work']
    assert not [n for n in os.listdir(os.path.dirname(soil)) if n.endswith('.tmp')]


@pytest.mark.parametrize('step', ['card', 'transcript', 'session'])
def test_an_apply_interrupted_at_any_step_is_continued_without_duplicates(tmp_path, src, monkeypatch, step):
    inst, out = work(tmp_path, src, plan_new_map())

    class Interrupted(Exception):
        pass
    calls = []

    def cut_on_the_second(real, counts=lambda *a, **kw: True):
        def f(*a, **kw):
            if counts(*a, **kw):
                calls.append(1)
                if len(calls) == 2:
                    raise Interrupted()
            return real(*a, **kw)
        return f
    target = {'card': (cards, 'update_card', lambda *a, **kw: True),
              'transcript': (migrate, 'atomic_write', lambda p, *a, **kw: p.startswith(inst.history_dir)),
              'session': (sessions, 'seeded_session', lambda *a, **kw: True)}[step]
    with monkeypatch.context() as m:
        m.setattr(target[0], target[1], cut_on_the_second(getattr(target[0], target[1]), target[2]))
        with pytest.raises(Interrupted):
            migrate.apply(inst, out, workdir=str(tmp_path))
    inst = Instance(inst.home, env=clean_env(inst.home))
    # meanwhile the owner corrects and closes the imported debt and rewords the imported conclusion
    path = inst.card_path('soil')
    t = read(path).replace('Buy a hose.', 'Buy a long hose.').replace('[3] open', '[3] done')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(t.replace('Beds go to the south side.', 'Beds go to the sunny south side.'))
    report = migrate.apply(inst, out)
    g = read(path)
    assert 'Buy a hose.' not in g and '- [3] done' in g and g.count('hose') == 1
    assert 'Beds go to the south side.' not in g and g.count('south side') == 1
    if step == 'session':
        # the session written before the interruption is this import's, not a session of the owner
        assert '  herbs: the session this import wrote is unchanged' in report


@pytest.mark.parametrize('bad', ['../../outside/x', 'absolute', '', '..'])
def test_a_session_id_outside_the_session_folder_is_refused(tmp_path, src, inst, bad):
    bad = str(tmp_path / 'outside' / 'y') if bad == 'absolute' else bad
    MapState(inst).update(lambda s: topics_by_id(s)['garden'].update(session=bad))
    inst, out = work(tmp_path, src, plan_existing(), inst)
    with pytest.raises(KonvolutError, match='session id'):
        migrate.check(inst, out)
    before = snapshot(inst)
    with pytest.raises(KonvolutError, match='nothing was written'):
        migrate.apply(inst, out)
    assert snapshot(inst) == before and not os.path.exists(str(tmp_path / 'outside'))
    assert not os.path.exists(migrate.migrations_path(inst))


# ---------- the folder the topic sessions of a new map run in ----------

def cwd_session(tmp_path, project, first_cwd):
    """A one-turn session that Claude Code filed under `project`, whose first records ran in `first_cwd`."""
    folder = sessions.project_dir(str(tmp_path / 'claude-projects'), project)
    os.makedirs(folder, exist_ok=True)
    entries = [user('u1', '2026-03-01T10:00:00.000Z', 'Where should the beds go?'), said(text('Let me look.'), TOOL),
               RESULT, said(text('On the south side.')), END]
    entries = [dict(e, cwd=first_cwd if k < 2 else project) for k, e in enumerate(entries)]
    return write_session(os.path.join(folder, SID + '.jsonl'), entries)


ONE_TURN = {'families': {'outdoor': 'Outdoor'}, 'assignments': [{'n': 1, 'uuid': 'u1', 'topic': 'beds'}],
            'topics': [{'id': 'beds', 'existing': False, 'label': 'Beds', 'name': 'Beds', 'family': 'outdoor'}]}


def test_a_new_map_runs_its_sessions_in_the_folder_the_session_is_filed_under(tmp_path):
    proj = str(tmp_path / 'proj')
    sub = os.path.join(proj, 'server')
    src = cwd_session(tmp_path, proj, sub)
    inst, out = work(tmp_path, src, ONE_TURN)
    index_path = os.path.join(out, 'index.json')
    index = json.load(open(index_path))
    assert (index['source']['cwd'], index['source']['project_cwd']) == (sub, proj)
    assert '(topic sessions will run in %s)' % proj in migrate.check(inst, out)
    migrate.apply(inst, out, seed=False)
    assert Instance(inst.home, env={}).workdir == proj
    # --workdir still wins
    inst, out = work(tmp_path, src, ONE_TURN, empty_inst(tmp_path, 'second'))
    migrate.apply(inst, out, workdir=str(tmp_path / 'chosen'), seed=False)
    assert Instance(inst.home, env={}).workdir == str(tmp_path / 'chosen')
    # an extraction made before the rule: the first folder the session ran in
    index = json.load(open(index_path))
    del index['source']['project_cwd']
    with open(index_path, 'w') as f:
        json.dump(index, f)
    inst = empty_inst(tmp_path, 'third')
    migrate.apply(inst, out, seed=False)
    assert Instance(inst.home, env={}).workdir == sub


def test_a_map_found_from_a_project_folder_runs_its_sessions_there(tmp_path):
    proj, garden = str(tmp_path / 'proj'), str(tmp_path / 'garden')
    src = cwd_session(tmp_path, proj, proj)
    inst, out = work(tmp_path, src, ONE_TURN, Instance(config.project_home(garden), env={}, project=garden))
    assert '(topic sessions will run in %s)' % garden in migrate.check(inst, out)
    with pytest.raises(KonvolutError, match='--project %s' % proj):
        migrate.apply(inst, out, workdir=proj)
    assert not os.path.exists(inst.config_path)
    migrate.apply(inst, out, workdir=garden, seed=False)
    assert config.open_map(project=garden, env={}).workdir == garden


def test_an_option_after_migrate_chooses_the_map_before_it_is_checked(tmp_path, src):
    """The map of the current folder belongs to another project; a --home or --project given after the
    command is the map that is used, and only that one is checked."""
    proj, garden, home, w = (str(tmp_path / n) for n in ('proj', 'garden', 'chosen', 'w'))
    os.makedirs(proj)
    os.makedirs(garden)
    base = str(tmp_path / 'user' / '.local' / 'share' / 'konvolut')
    taken = os.path.join(base, config.map_name(proj))
    os.makedirs(taken)
    with open(os.path.join(taken, 'config.json'), 'w') as f:
        json.dump({'workdir': '/p/elsewhere'}, f)
    env = clean_env('', HOME=str(tmp_path / 'user'))
    del env['KONVOLUT_HOME']
    run = lambda *a: subprocess.run([sys.executable, EXE] + list(a), env=env, cwd=proj, capture_output=True,
                                    text=True, timeout=60)
    r = run('migrate', 'extract', src, '--out', w, '--home', home)
    assert r.returncode == 0, r.stderr
    save_plan(w, plan_new_map())
    r = run('migrate', 'check', w)
    assert r.returncode == 1 and 'belongs to the project /p/elsewhere' in r.stderr
    r = run('migrate', 'check', w, '--home', home)
    assert r.returncode == 0 and 'The check passed' in r.stdout
    r = run('migrate', 'apply', w, '--project', garden, '--workdir', proj)
    assert r.returncode == 1 and '--project %s' % proj in r.stderr
    r = run('migrate', 'apply', w, '--project=' + garden, '--no-sessions')
    assert r.returncode == 0, r.stderr
    with open(os.path.join(base, config.map_name(garden), 'config.json')) as f:
        assert json.load(f)['workdir'] == garden
    r = run('--home', home, 'migrate', 'check', w, '--project', garden)
    assert r.returncode == 1 and 'either --home or --project' in r.stderr
    r = run('migrate', 'install-skill')
    assert r.returncode == 0 and os.path.exists(str(tmp_path / 'user' / '.claude' / 'skills' / 'konvolut-migrate'))


def test_the_printed_next_command_names_the_map_it_was_given(tmp_path, src):
    """In a topic session $KONVOLUT_HOME is that session's own map: the command extract and check print next
    names the chosen map, so that copying it checks and applies the import there and nowhere else."""
    garden, chosen, session_map, w = (str(tmp_path / n) for n in ('garden', 'my map', 'session-map', 'w'))
    os.makedirs(garden)
    env = clean_env(session_map, HOME=str(tmp_path / 'user'))
    run = lambda *a, **e: subprocess.run([sys.executable, EXE] + list(a), env=dict(env, **e), cwd=garden,
                                         capture_output=True, text=True, timeout=60)
    r = run('--project', garden, 'migrate', 'extract', src, '--out', w)
    assert r.returncode == 0, r.stderr
    hint = r.stdout.split('then run: ')[1].strip()
    assert hint == 'konvolut --project %s migrate check %s' % (garden, w)
    save_plan(w, plan_new_map())
    r = run(*shlex.split(hint)[1:])                                   # the printed command, as it is
    assert r.returncode == 0 and '(topic sessions will run in %s)' % garden in r.stdout, r.stderr
    assert r.stdout.rstrip().endswith(': konvolut --project %s migrate apply %s' % (garden, w))
    # --home is given on (quoted); $KONVOLUT_HOME and the current folder become --home and --project
    r = run('migrate', 'check', w, '--home', chosen)
    assert r.stdout.rstrip().endswith(': konvolut --home %s migrate apply %s' % (shlex.quote(chosen), w))
    r = run('migrate', 'check', w)
    assert r.stdout.rstrip().endswith(': konvolut --home %s migrate apply %s' % (session_map, w))
    r = run('migrate', 'check', w, KONVOLUT_HOME='')
    assert r.stdout.rstrip().endswith(': konvolut --project %s migrate apply %s' % (garden, w))
