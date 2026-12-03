"""The keyword search (Ctrl+F): its rules (src/konvolut/search.py), the routes /api/search and /api/message on the
invented map, and the page's words and marks (src/konvolut/web/js/search.js, checked by tests/js/search_test.mjs
with node; skipped without node). The Cyrillic texts are written with \\u escapes: the repository is ASCII only."""
import json
import os
import shutil
import subprocess

import pytest

from konvolut import search, sessions

from conftest import FakeTerminal, Server, at, jsonl

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'session.jsonl')
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js', 'search_test.mjs')
GRYADKA, GRYADKI = '\u0433\u0440\u044f\u0434\u043a\u0430', '\u0413\u0420\u042f\u0414\u041a\u0418'   # "bed", "BEDS"


def msg(key, ts, user, asst='', summary=False, own=True, other=''):
    return {'msg': key, 'session': 'old', 'num': int(key[3:]) if key[3:].isdigit() else 0, 'ts': ts, 'gist': '',
            'unsure': False, 'own': own, 'other': other, 'user': user, 'asst': asst, 'summary': summary}


# ---------- the rules ----------

def test_words():
    assert search.words('  Beds   SOIL\tclay\n') == ['beds', 'soil', 'clay']
    assert search.words(GRYADKI) == ['\u0433\u0440\u044f\u0434\u043a\u0438']
    assert search.words(None) == [] and search.words('   ') == []
    assert search.words('ab ' * 100) == ['ab'] * 67              # the first 200 characters
    assert len(''.join(search.words('x' * 500))) == search.QUERY_MAX
    # a word of one character is left out (a Russian preposition, "a", "I"); without a longer one nothing is searched
    assert search.words('a Bed I \u0432 beds') == ['bed', 'beds'] and search.words('a b \u0432') == []
    assert search.words('\U0001f345 tomato') == ['tomato']      # an emoji is one character


def test_matches_every_word_in_any_order_and_case():
    text = 'The Clay beds need SAND before the carrots.'
    assert search.matches(text, ['sand', 'clay'])
    assert search.matches(text, ['arrot'])                       # inside a longer word too
    assert not search.matches(text, ['sand', 'peat'])
    assert search.matches('\u0413\u0440\u044f\u0434\u043a\u0430 \u0443 \u0437\u0430\u0431\u043e\u0440\u0430', [GRYADKA])
    assert not search.matches(None, ['sand']) and search.matches('', [])


def test_snippet():
    assert search.snippet('Short text with Beds.', ['beds']) == 'Short text with Beds.'
    text = 'a' * 100 + ' the  Clay\n\nbeds ' + 'b' * 300
    s = search.snippet(text, ['clay'])
    at_ = text.index('Clay')
    assert s.startswith('…') and s.endswith('…') and 'the Clay beds' in s       # whitespace runs are one space
    assert s == '…' + ' '.join(text[at_ - search.BEFORE:at_ + search.AFTER].split()) + '…'
    assert search.snippet(text, ['beds', 'clay']) == s                          # the earliest of the words
    assert search.snippet('x' * 300, ['none']) == 'x' * search.AFTER + '…'       # none found: the start
    assert search.snippet(None, ['x']) == ''
    assert search.snippet('x' * 100 + ' (y)', ['(y)']) == '…' + 'x' * 59 + ' (y)'   # a word is text, not a pattern


def test_find():
    sources = [
        ('garden', msg('old1', '2026-01-01T10:00:00', 'Where do the carrots go?', 'Along the fence.')),
        ('garden', msg('old2', '2026-01-03T10:00:00', 'Carrots or beets?', 'Carrots, and the fence for beans.')),
        ('kitchen', msg('old3', '2026-01-02T10:00:00', 'Summary: carrots by the fence', 'carrots by the fence too',
                        summary=True)),
        ('kitchen', msg('new1', '', 'carrots without a time')),
        ('attic', msg('new2', 'not a time', 'more carrots without a time')),
        ('attic', msg('old4', '2026-01-03T10:00:00', 'Same minute, CARROTS later in the sources')),
        ('shed', msg('old5', '2026-01-04T10:00:00', GRYADKI + ' and the fence', 'nothing')),
    ]
    hits, total, topics = search.find(sources, ['carrots'], False)
    # newest first, equal times in the order of the sources, no time last; a summary's text is never a question
    assert [h['msg'] for h in hits] == ['old2', 'old4', 'old1', 'new1', 'new2'] and total == 5 and topics == 3
    assert hits[0] == {'topic': 'garden', 'msg': 'old2', 'session': 'old', 'num': 2, 'ts': '2026-01-03T10:00:00',
                       'part': 'user', 'snippet': 'Carrots or beets?'}
    hits, total, topics = search.find(sources, ['fence'], False)
    assert [h['msg'] for h in hits] == ['old5'] and topics == 1
    hits, total, topics = search.find(sources, ['fence'], True)                 # with the answers
    assert [(h['msg'], h['part']) for h in hits] == [('old5', 'user'), ('old2', 'asst'), ('old3', 'asst'),
                                                     ('old1', 'asst')] and total == 4 and topics == 3
    assert [h['msg'] for h in search.find(sources, ['carrots', 'beets'], True)[0]] == ['old2']   # all words
    assert [(h['msg'], h['part']) for h in search.find(sources, ['carrots', 'fence'], True)[0]] == [
        ('old2', 'asst'), ('old3', 'asst')]
    assert search.find(sources, ['carrots'], True)[0][0]['part'] == 'user'          # both match: the question
    assert search.find(sources, [GRYADKA[:-1] + '\u0438'], False)[0][0]['msg'] == 'old5'          # any case, Cyrillic
    hits, total, topics = search.find(sources, ['carrots'], False, limit=2)
    assert [h['msg'] for h in hits] == ['old2', 'old4'] and total == 5 and topics == 3


# ---------- the routes ----------

KITCHEN_T = 1772359200          # the minute of a kitchen turn that an import of its session sorted into the attic
PAST = {'topics': {
    'garden': [msg('old1', '2026-01-01T10:00:00', 'Where do the carrots go?', 'Along the fence.', other='kitchen'),
               msg('old2', '2026-01-02T10:00:00', 'Herbs on the sill?', 'Basil grows well there.', own=False,
                   other='kitchen')],
    'kitchen': [msg('old2', '2026-01-02T10:00:00', 'Herbs on the sill?', 'Basil grows well there.', other='garden'),
                msg('old3', '2026-01-03T10:00:00', 'Summary of the herbs talk', 'Rosemary too.', summary=True)],
    'attic': [msg('old4', '2026-01-04T10:00:00', 'A pond by the herbs?', 'Too much shade.', own=False, other='pond'),
              msg('imp1', '', 'Insulate the roof of the attic', 'Wool between the rafters.')],
    'shed': [msg('old4', '2026-01-04T10:00:00', 'A pond by the herbs?', 'Too much shade.', own=False, other='pond')],
},
    'sessions': {'old': {'short': 'old #{n}', 'title': 'message {n} of the old session'}}}


def turn(t, text):
    return {'type': 'user', 'timestamp': at(t), 'message': {'role': 'user', 'content': text}}


def reply(text):
    return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}}


@pytest.fixture
def map_server(inst):
    os.makedirs(inst.session_dir(), exist_ok=True)
    shutil.copy(FIXTURE, os.path.join(inst.session_dir(), '00000000-0000-4000-8000-000000000000.jsonl'))   # garden
    with open(os.path.join(inst.session_dir(), '00000000-0000-4000-8000-000000000001.jsonl'), 'w') as f:  # kitchen
        f.write(jsonl([
            turn(KITCHEN_T, 'Insulate the roof of the attic'), reply('Wool.'),
            turn(KITCHEN_T + 600, 'And the herbs?'), reply('Basil.'),
        ]))
    past = json.loads(json.dumps(PAST))
    past['topics']['attic'][1]['ts'] = sessions.local_ts(at(KITCHEN_T + 20))      # the same minute
    with open(inst.past_messages_path, 'w') as f:
        json.dump(past, f)
    s = Server(inst, FakeTerminal(), launcher_thread=False)
    yield s
    s.close()


def found(s, q, **args):
    code, r = s.get('/api/search?q=' + q + ''.join('&%s=%s' % kv for kv in args.items()))
    assert code == 200 and r['ok'], r
    return r


def ids(r):
    return [(h['topic'], h['msg']) for h in r['hits']]


def test_search_in_one_topic(map_server):
    s = map_server
    r = found(s, 'carrots', id='garden')
    assert ids(r) == [('garden', 'old1')] and r['total'] == 1 and r['topics'] == 1 and r['words'] == ['carrots']
    assert r['q'] == 'carrots' and r['short'] is False and r['session_labels'] == PAST['sessions']
    assert ids(found(s, 'herbs', id='garden')) == [('garden', 'old2')]           # a copy is in its tab: found
    # the own session after the imported messages; a summary is never found as a question, a message without a time last
    r = found(s, 'BEDS', id='garden')
    assert ids(r) == [('garden', 'new1'), ('garden', 'new4')] and r['hits'][0]['session'] == 'new'
    assert r['hits'][0]['snippet'] == 'How deep should the beds be?' and r['hits'][0]['part'] == 'user'
    assert ids(found(s, 'insulate', id='kitchen')) == [('kitchen', 'new1')]      # its tab shows it: found there
    assert ids(found(s, 'basil', id='kitchen')) == []
    assert ids(found(s, 'basil', id='kitchen', answers=1)) == [('kitchen', 'new2'), ('kitchen', 'old2')]
    assert found(s, 'basil', id='kitchen', answers=1)['hits'][1]['part'] == 'asst'
    assert ids(found(s, 'rosemary', id='kitchen', answers=1)) == [('kitchen', 'old3')]   # a summary's answer is
    assert ids(found(s, 'summary', id='kitchen', answers=1)) == []                       # found, its question not
    assert s.get('/api/search?q=carrots&id=pond')[0] == 404
    assert s.get('/api/search?q=carrots')[0] == 404


def test_search_in_all_topics(map_server):
    s = map_server
    r = found(s, 'herbs', all=1)
    # each message once: a copy under its owner, a message no topic of the map owns under the first topic listing it
    assert ids(r) == [('kitchen', 'new2'), ('attic', 'old4'), ('kitchen', 'old2')]
    assert r['total'] == 3 and r['topics'] == 2
    # a turn of the kitchen's own session that an import sorted into the attic is found once, as imported
    r = found(s, 'insulate%20roof', all=1)
    assert ids(r) == [('attic', 'imp1')] and r['total'] == 1 and r['topics'] == 1
    assert ids(found(s, 'carrots', all=1, id='pond')) == [('garden', 'old1')]    # all topics: the id is not needed
    assert ids(found(s, 'deep+beds', all=1)) == [('garden', 'new1')]
    assert ids(found(s, 'shade', all=1)) == [] and ids(found(s, 'shade', all=1, answers=1)) == [('attic', 'old4')]
    r = found(s, 'a', all=1)
    assert r['short'] is True and r['hits'] == [] and r['total'] == 0 and r['words'] == []
    assert found(s, '%20%20', all=1)['short'] is True
    r = found(s, 'carrots%20z', all=1)                     # a word of one letter is not required
    assert ids(r) == [('garden', 'old1')] and r['words'] == ['carrots'] and r['short'] is False


def test_search_with_a_time_that_is_not_text(map_server, inst):
    """A session line whose timestamp is a number (local_ts passes it through): all topics are still searched."""
    with open(os.path.join(inst.session_dir(), '00000000-0000-4000-8000-000000000002.jsonl'), 'w') as f:   # attic
        f.write(jsonl([{'type': 'user', 'timestamp': 1780000000,
                        'message': {'role': 'user', 'content': 'Paint the beams'}}, reply('Grey.')]))
    r = found(map_server, 'beams', all=1)
    assert ids(r) == [('attic', 'new1')] and r['hits'][0]['ts'] == 1780000000


def test_message_route(map_server):
    s = map_server
    code, r = s.get('/api/message?id=garden&msg=old2')
    assert code == 200 and r == {'ok': True, 'id': 'garden', 'message': PAST['topics']['garden'][1]}
    code, r = s.get('/api/message?id=garden&msg=new1')
    assert code == 200 and r['message']['user'] == 'How deep should the beds be?'
    assert r['message']['asst'] == 'About 30 cm.\n\nThirty centimetres is enough.'
    assert s.get('/api/message?id=attic&msg=old1')[0] == 404
    assert s.get('/api/message?id=pond&msg=old1')[0] == 404
    assert s.get('/api/message?id=garden')[0] == 404


def test_a_search_writes_nothing(map_server, home):
    def files():
        return {os.path.join(r, f): os.stat(os.path.join(r, f)).st_mtime_ns for r, _, fs in os.walk(home) for f in fs}
    before = files()
    found(map_server, 'herbs', all=1, answers=1)
    found(map_server, 'beds', id='garden')
    map_server.get('/api/message?id=garden&msg=new1')
    assert files() == before


# ---------- the page's side ----------

@pytest.mark.skipif(shutil.which('node') is None,
                    reason='node is not installed, so the search\'s words and marks (web/js/search.js) are not checked')
def test_page_words_and_marks():
    res = subprocess.run(['node', SCRIPT], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    assert 'all checks passed' in res.stdout
