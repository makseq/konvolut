import json
import os

import pytest

from konvolut import layout, state
from konvolut.config import Instance
from konvolut.errors import KonvolutError

from conftest import clean_env


def test_neighbours_follow_the_arrow_cones(inst):
    ms = state.MapState(inst)
    nb = ms.neighbours()
    assert nb['kitchen'] == {'left': 'garden', 'right': None, 'up': None, 'down': 'attic'}
    assert nb['garden'] == {'left': None, 'right': 'kitchen', 'up': None, 'down': 'shed'}
    assert layout.all_reachable(nb)


def test_cached_view_follows_the_file(inst):
    ms = state.MapState(inst)
    v1 = ms.version
    ms.current()
    v2 = ms.version
    assert v1 is None and v2
    st = ms.load()
    st['topics'][0]['x'] = 600
    ms.save(st)
    assert ms.topics()['garden']['x'] == 600
    assert ms.version != v2


def test_create_topic_links_family_and_persistence(inst):
    t = state.create_topic(inst, '  Herb   corner ', 'Basil\nand mint', 'full_history', 'garden')
    assert (t['id'], t['label'], t['name'], t['family']) == ('herb_corner', 'Herb corner', 'Herb corner', 'outdoor')
    assert t['first_prompt'] == 'Basil\nand mint' and t['created'] and len(t['session']) == 36
    again = Instance(inst.home, env=clean_env(inst.home))
    st = state.MapState(again).load()
    assert st['topics'][-1]['id'] == 'herb_corner'
    assert {'from': 'herb_corner', 'to': 'garden', 'mode': 'full_history'} in st['links']
    card = open(again.card_path('herb_corner'), encoding='utf-8').read()
    assert card.startswith('# Herb corner\n') and '## About\nBasil\nand mint\n' in card
    t2 = state.create_topic(inst, 'Herb corner', '', None, 'garden')
    assert t2['id'] == 'herb_corner_2'
    assert not [l for l in state.MapState(inst).load()['links'] if l['from'] == 'herb_corner_2']


def test_create_topic_errors(inst):
    with pytest.raises(KonvolutError):
        state.create_topic(inst, '   ', '', 'conclusions_only', 'garden')
    with pytest.raises(KonvolutError):
        state.create_topic(inst, 'x' * 201, '', 'conclusions_only', 'garden')
    with pytest.raises(KonvolutError):
        state.create_topic(inst, 'Pond', '', 'bogus', 'garden')
    with pytest.raises(KonvolutError):
        state.create_topic(inst, 'Pond', '', 'conclusions_only', 'nowhere')


def test_ids_and_labels(tmp_path):
    taken = {'garden'}
    assert state.make_id('Garden', taken, str(tmp_path)) == 'garden_2'
    assert state.make_id('42 jars', set(), str(tmp_path)) == 'topic_42_jars'
    assert state.make_id('\u03ba\u03ae\u03c0\u03bf\u03c2', set(), str(tmp_path)) == 'topic'   # Greek: no Latin letters
    assert state.make_id('Caf\u00e9 corner', set(), str(tmp_path)) == 'cafe_corner'
    assert state.make_id('A very long name for a topic that goes on', set(), str(tmp_path)) == 'a_very_long_name_for_a'
    (tmp_path / 'pond.md').write_text('# Pond\n')
    assert state.make_id('Pond', set(), str(tmp_path)) == 'pond_2'
    (tmp_path / 'deleted' / 'shed').mkdir(parents=True)                # a deleted topic's id is not given again
    assert state.make_id('Shed', set(), str(tmp_path), str(tmp_path / 'deleted')) == 'shed_2'
    assert state.make_id('Shed', set(), str(tmp_path)) == 'shed'
    assert state.short_label('Short name') == 'Short name'
    assert state.short_label('A rather long name for the label here') == 'A rather long name for\u2026'


def test_placement_is_free_on_canvas_and_reachable(inst):
    made = []
    for i, near in enumerate(['kitchen', 'kitchen', 'garden', 'attic', 'shed', 'kitchen', 'garden', 'attic']):
        made.append(state.create_topic(inst, 'Room %d' % i, '', 'conclusions_only', near))
    st = state.MapState(inst).load()
    assert layout.check_layout(st['topics'], st['canvas']) == []
    assert layout.all_reachable(layout.compute_neighbours(st['topics']))
    # placement is deterministic: the first new topic goes below kitchen, one step round from straight below
    # (straight below, its arrow-key cap would come a hair closer to kitchen's label than the free space kept),
    # on the grid
    assert (made[0]['x'], made[0]['y']) == (420, 300)
    assert all(t['x'] % layout.GRID == 0 and t['y'] % layout.GRID == 0 for t in made)


def test_find_spot_answers_on_the_grid(monkeypatch):
    # near points on the grid and off it, dots off it: every place given is a multiple of GRID and free
    topics = [{'id': 'a', 'label': 'Alpha', 'x': 333, 'y': 217, 'msg_count': 5},
              {'id': 'b', 'label': 'Beta and more', 'x': 471, 'y': 389, 'msg_count': 40}]
    canvas = {'width': 900, 'height': 700}
    new = {'id': 'n', 'label': 'New one', 'x': 0, 'y': 0, 'msg_count': 0}
    for near in ((333, 217), (471.5, 389.25), (460, 340)):
        x, y, w, h = layout.find_spot(topics, canvas, near, new)
        assert x % layout.GRID == 0 and y % layout.GRID == 0, (near, x, y)
        assert layout.check_layout(topics + [dict(new, x=x, y=y)], {'width': w, 'height': h}) == []
    # the last resort, below everything, when no spot near is free (here: everything overlaps everything)
    monkeypatch.setattr(layout, 'gap', lambda s1, s2: -1.0)
    assert layout.find_spot(topics, canvas, (333, 217), new) == (340, 520, 900, 700)


def test_canvas_grows_when_full(inst):
    ms = state.MapState(inst)
    st = ms.load()
    st['canvas'] = {'width': 520, 'height': 520}
    ms.save(st)
    for i in range(24):
        state.create_topic(inst, 'Box %d' % i, '', 'conclusions_only', 'kitchen')
    st = ms.load()
    assert st['canvas']['width'] > 520 or st['canvas']['height'] > 520
    assert layout.check_layout(st['topics'], st['canvas']) == []
    assert layout.all_reachable(layout.compute_neighbours(st['topics']))


@pytest.mark.parametrize('msgs', [0, 60])
@pytest.mark.parametrize('label', ['Shed', 'Terminal and macOS'])
def test_shapes_of_one_topic_keep_apart(msgs, label):
    # on the smallest circle and a large one, with a label of one line and of two: the marks, the label with its
    # tag line and the arrow-key cap (one key or all four) do not overlap each other, the label keeps off the halo
    # (the marks lie on it by design), and the badge, the "?" and the cap keep the mark gap to the circle
    t = {'id': 'a', 'label': label, 'x': 300, 'y': 300, 'msg_count': msgs}
    circle = ('c', 300, 300, layout.radius(t))
    assert len(layout.wrap_label(label)) == (1 if label == 'Shed' else 2)
    for glyphs in (1, 4):
        halo, *parts = layout.shapes(t, glyphs)
        label_box, badge, ask, cap = parts
        for i, p in enumerate(parts):
            for q in parts[i + 1:]:
                assert layout.gap(p, q) > 0, (p, q)
        assert layout.gap(halo, label_box) > 0
        for mark in (badge, ask, cap):
            assert layout.gap(circle, mark) == pytest.approx(layout.MARK_GAP)


def test_init_home_makes_a_working_map(tmp_path):
    home = str(tmp_path / 'fresh')
    inst = Instance(home, env=clean_env(home))
    assert state.init_home(inst) is True
    assert state.init_home(inst) is False
    st = json.load(open(inst.state_path))
    assert st['default'] == 'first' and len(st['topics']) == 1 and st['links'] == []
    assert os.path.exists(inst.card_path('first'))
    t = state.create_topic(inst, 'Second', '', 'conclusions_only', 'first')
    assert t['family'] == 'general'
