"""The map: state.json with topics, their coordinates, links between topics and session ids.

state.json is changed at runtime by the server and by the session commands; every write
goes through MapState.update (one lock file, re-read, atomic replace). The server reads it
through MapState.current(), which re-reads the file whenever it changed on disk.

  {"default": topic id, "canvas": {"width", "height"}, "families": {family id: label},
   "topics": [{"id", "label", "name", "family", "color"?, "x", "y", "session", "msg_count",
               "history_count", "created"?, "first_prompt"?}],
   "links": [{"from", "to", "mode"}]}

A link "from A to B" says how much topic A sees of topic B (see MODES). "color" is a colour the owner
chose for the topic (see own_color); without it the topic has its family's colour.
"""
import datetime
import json
import os
import re
import threading
import unicodedata
import uuid

from . import cards, layout
from .errors import KonvolutError
from .storage import WriteLock, atomic_write, file_sig

MODES = {
    'full_history': 'sees everything',
    'conclusions_only': 'sees only conclusions',
    'occasional_reference': 'occasionally looks into the data',
}
MODE_HOW = {'full_history': 'everything', 'conclusions_only': 'only conclusions',
            'occasional_reference': 'occasionally looks into the data'}
MODE_ORDER = {'full_history': 0, 'conclusions_only': 1, 'occasional_reference': 2}
MODE_ARGS = {
    'all': 'full_history', 'full': 'full_history',
    'conclusions': 'conclusions_only',
    'sometimes': 'occasional_reference', 'occasional': 'occasional_reference',
    'none': None,
}
# The page's palette of topic colours (web/style.css, --col-0 to --col-7; web/js/constants.js counts them too): the
# families take the first five, a topic's own colour may be any of them.
COLORS = 8


def own_color(v):
    """v as a topic's own colour: an index into the page's palette, else None (the family's colour). Python counts
    true and false as numbers; here they are not."""
    return v if type(v) is int and 0 <= v < COLORS else None


def topics_by_id(st):
    return {t['id']: t for t in st['topics']}


class MapState:
    """state.json of one instance, with a cached view that follows changes on disk."""

    def __init__(self, inst):
        self.inst = inst
        self.path = inst.state_path
        self._lock = threading.Lock()
        self._sig = None
        self._st = None
        self._by_id = {}
        self._nb = {}

    # -- reading and writing the file --

    def load(self):
        with open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def save(self, st):
        atomic_write(self.path, json.dumps(st, ensure_ascii=False, indent=1) + '\n')

    def update(self, fn):
        """fn(state dict) under the write lock on a fresh read; the state is saved afterwards."""
        with WriteLock(self.inst.lock_path):
            st = self.load()
            res = fn(st)
            self.save(st)
            return res

    # -- the cached view used by the server --

    def view(self):
        """(state, topics by id, neighbours, version), all of one and the same reading of the file."""
        sig = file_sig(self.path)
        with self._lock:
            if sig != self._sig or self._st is None:
                st = self.load()
                self._sig, self._st = sig, st
                self._by_id = topics_by_id(st)
                self._nb = layout.compute_neighbours(st['topics'])
            return self._st, self._by_id, self._nb, self._sig

    def current(self):
        return self.view()[0]

    def topics(self):
        self.current()
        return self._by_id

    def neighbours(self):
        self.current()
        return self._nb

    @property
    def version(self):
        return self._sig

    def invalidate(self):
        with self._lock:
            self._sig = None

    def mutate(self, fn):
        """update() and forget the cached view."""
        res = self.update(fn)
        self.invalidate()
        return res


# ---------- creating a topic ----------

def make_id(name, taken, cards_dir, deleted_dir=None):
    """A short id from the name: ASCII letters, digits and '_'. Names without Latin letters get 'topic'. Never the id
    of a card file there is, nor of a deleted topic (its folder in deleted_dir): the map's marks of a session and its
    imported messages are kept by id."""
    s = unicodedata.normalize('NFKD', name.lower()).encode('ascii', 'ignore').decode('ascii')
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    if len(s) > 24:
        cut = s[:24]
        s = cut[:cut.rfind('_')] if cut.rfind('_') >= 8 else cut
        s = s.strip('_')
    if not s or s[0].isdigit():
        s = 'topic' + ('_' + s if s else '')
    base, n = s, 2
    while (s in taken or os.path.exists(os.path.join(cards_dir, s + '.md'))
           or deleted_dir and os.path.exists(os.path.join(deleted_dir, s))):
        s = '%s_%d' % (base, n)
        n += 1
    return s


def short_label(name):
    if len(name) <= 26:
        return name
    cut = name[:25]
    sp = cut.rfind(' ')
    return (cut[:sp] if sp >= 12 else cut).rstrip(' ,.:;-–') + cards.ELLIPSIS


def new_topic(tid, name, family, thought=''):
    return {
        'id': tid,
        'label': short_label(name),
        'name': name,
        'family': family,
        'x': 0, 'y': 0,
        'session': str(uuid.uuid4()),
        'msg_count': 0,
        'history_count': 0,
        'created': datetime.datetime.now().isoformat(timespec='seconds'),
        'first_prompt': thought,
    }


def create_topic(inst, name, thought='', mode='conclusions_only', near_id=None):
    """Adds a topic next to near_id (same family), its card and the link new -> near_id in `mode`
    (None: no link). Returns the new topic (a dict as stored in state.json)."""
    name = cards.one_line(name)
    if not name:
        raise KonvolutError('A new topic needs a name.')
    if len(name) > 200:
        raise KonvolutError('The name is too long: at most 200 characters.')
    if mode is not None and mode not in MODES:
        raise KonvolutError('Unknown link mode: %s' % mode)
    thought = (thought or '').strip()

    def fn(st):
        by_id = topics_by_id(st)
        near = by_id.get(near_id) if near_id else None
        if near_id and not near:
            raise KonvolutError('No such topic: %s' % near_id)
        t = new_topic(make_id(name, set(by_id), inst.cards_dir, inst.deleted_dir), name,
                      near['family'] if near else 'other', thought)
        place_topic(st, t, near)
        if near and mode:
            st['links'].append({'from': t['id'], 'to': near['id'], 'mode': mode})
        atomic_write(inst.card_path(t['id']), cards.new_card_text(name, thought))
        return t
    return MapState(inst).update(fn)


def place_topic(st, t, near=None):
    """Puts the topic t on a free spot next to the topic `near` (the middle of the canvas without one)
    and adds it to the state dict st."""
    canvas = st['canvas']
    point = (near['x'], near['y']) if near else (canvas['width'] / 2, canvas['height'] / 2)
    x, y, w, h = layout.find_spot(st['topics'], canvas, point, t)
    t['x'], t['y'] = x, y
    canvas['width'], canvas['height'] = w, h
    st['topics'].append(t)
    return t


def add_named_topic(inst, st, tid, label, name, family, about=''):
    """For a caller that holds the write lock and changes the state dict st: adds a topic with exactly
    this id, label and family (no links), next to the last topic of its family, and its card unless the
    card file is there already. The caller has checked the id."""
    near = next((o for o in reversed(st['topics']) if o['family'] == family), None)
    t = new_topic(tid, name, family)
    t['label'] = label
    place_topic(st, t, near)
    if not os.path.exists(inst.card_path(tid)):
        atomic_write(inst.card_path(tid), cards.new_card_text(name, about))
    return t


# ---------- renaming and deleting a topic ----------

def rename_topic(inst, tid, name):
    """Gives topic tid the full name `name`. Its short name, the one the map shows, follows when it was the old name's
    own shortening (a topic made on the map) and stays when it was chosen apart from the name (an imported topic's).
    The title line of its card follows too. Returns the topic as stored."""
    name = cards.one_line(name)
    if not name:
        raise KonvolutError('A topic needs a name.')
    if len(name) > 200:
        raise KonvolutError('The name is too long: at most 200 characters.')

    def fn(st):
        t = topics_by_id(st).get(tid)
        if t is None:
            raise KonvolutError('No such topic: %s' % tid)
        if t['label'] == short_label(t['name']):
            t['label'] = short_label(name)
        t['name'] = name
        return dict(t)
    t = MapState(inst).update(fn)
    cards.set_title(inst, tid, name)
    return t


def delete_topic(inst, tid):
    """Takes topic tid off the map with its links (another topic becomes the default one if it was) and, under the same
    lock, moves its card and its imported conversation into deleted/<id>/, with topic.json: the topic and its links as
    state.json had them, so it can be put back by hand. The last topic of a map stays.
    Returns (the topic as it was stored, the folder)."""
    def fn(st):
        t = topics_by_id(st).get(tid)
        if t is None:
            raise KonvolutError('No such topic: %s' % tid)
        if len(st['topics']) < 2:
            raise KonvolutError('The last topic of the map cannot be deleted.')
        links = [l for l in st['links'] if tid in (l['from'], l['to'])]
        st['topics'] = [o for o in st['topics'] if o['id'] != tid]
        st['links'] = [l for l in st['links'] if tid not in (l['from'], l['to'])]
        if st['default'] == tid:
            st['default'] = st['topics'][0]['id']
        base = d = os.path.join(inst.deleted_dir, tid)
        n = 2
        while os.path.exists(d):
            d = '%s_%d' % (base, n)
            n += 1
        os.makedirs(d)
        for src, name in ((inst.card_path(tid), 'card.md'), (os.path.join(inst.history_dir, tid + '.md'), 'history.md')):
            if os.path.exists(src):
                os.replace(src, os.path.join(d, name))
        atomic_write(os.path.join(d, 'topic.json'), json.dumps(
            {'deleted': datetime.datetime.now().isoformat(timespec='seconds'), 'topic': t, 'links': links},
            ensure_ascii=False, indent=1) + '\n')
        return t, d
    return MapState(inst).update(fn)


# ---------- a new home ----------

FIRST_TOPIC = ('first', 'First topic')
FIRST_FAMILY = ('general', 'General')


def initial_state():
    """A map with one topic in the middle of the canvas."""
    canvas = {'width': 880, 'height': 760}
    t = new_topic(FIRST_TOPIC[0], FIRST_TOPIC[1], FIRST_FAMILY[0])
    t['x'], t['y'] = canvas['width'] // 2, canvas['height'] // 2
    return {'default': t['id'], 'canvas': canvas, 'families': {FIRST_FAMILY[0]: FIRST_FAMILY[1]},
            'topics': [t], 'links': []}


def init_home(inst):
    """Creates state.json with one topic and its card when the home has no map yet.
    Returns True when something was created."""
    for d in (inst.cards_dir, inst.data_dir, inst.run_dir):
        os.makedirs(d, exist_ok=True)
    with WriteLock(inst.lock_path):
        if os.path.exists(inst.state_path):
            return False
        st = initial_state()
        t = st['topics'][0]
        if not os.path.exists(inst.card_path(t['id'])):
            atomic_write(inst.card_path(t['id']), cards.new_card_text(t['name'], ''))
        MapState(inst).save(st)
        return True
