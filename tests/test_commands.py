import re
import subprocess
import sys

import pytest

from konvolut import cards
from konvolut.commands import run_command
from konvolut.errors import KonvolutError
from konvolut.state import MapState

from conftest import EXE, clean_env


def run(inst, *argv, topic='garden'):
    return run_command(inst, list(argv), env={'TOPIC_ID': topic} if topic else {})


def cli(home, *argv, topic='garden'):
    env = clean_env(home, **({'TOPIC_ID': topic} if topic else {}))
    p = subprocess.run([sys.executable, EXE] + list(argv), capture_output=True, text=True, env=env, timeout=30)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def test_conclude_and_debt(inst):
    said = run(inst, 'conclude', 'Mulch', 'in', 'the', 'morning')
    assert run(inst, 'debt', 'Fix the fence') == 'Debt [4] added to the card of topic "Garden".'
    c = cards.load_card(inst, 'garden')
    concl = c.items('conclusions')[-1]
    assert concl['text'] == 'Mulch in the morning'
    # the answer names the conclusion's stamp as the card holds it: the date and the time to the second
    assert said == 'Conclusion recorded in the card of topic "Garden" (%s).' % concl['date']
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', concl['date'])
    assert c.debt(4)['status'] == 'open'


def test_done_drop_defer_reopen(inst):
    assert run(inst, 'done', '1') == 'Debt [1] in topic "Garden" is done.'
    assert run(inst, 'drop', '[2]') == 'Debt [2] in topic "Garden" is dropped.'
    assert run(inst, 'defer', '1', '2099-05-01') == 'Debt [1] in topic "Garden" is deferred until 2099-05-01.'
    assert run(inst, 'defer', '2', '01.06.2099') == 'Debt [2] in topic "Garden" is deferred until 2099-06-01.'
    assert run(inst, 'reopen', '1') == 'Debt [1] in topic "Garden" is open again.'
    c = cards.load_card(inst, 'garden')
    assert [(d['num'], d['status']) for d in c.items('debts')] == [(1, 'open'), (2, 'deferred'), (3, 'deferred')]
    for argv, msg in ((('done',), 'Give the debt number'), (('done', 'x'), 'square brackets'),
                      (('defer', '1'), 'Give the date'), (('done', '9'), 'no debt number 9'),
                      (('defer', '1', '2001-01-01'), 'after today')):
        with pytest.raises(KonvolutError, match=msg):
            run(inst, *argv)


def test_note(inst):
    assert run(inst, 'note', 'attic', 'Seeds', 'dry', 'up', 'here') == 'Note sent to topic "Attic".'
    n = cards.load_card(inst, 'attic').items('inbox')[-1]
    assert (n['from'], n['from_label'], n['status'], n['text']) == ('garden', 'Garden', 'new', 'Seeds dry up here')
    with pytest.raises(KonvolutError, match='There is no topic with id "pond"'):
        run(inst, 'note', 'pond', 'x')
    with pytest.raises(KonvolutError, match='your own topic'):
        run(inst, 'note', 'garden', 'x')
    with pytest.raises(KonvolutError, match='Needed'):
        run(inst, 'note', 'attic')


def test_new(inst):
    out = run(inst, 'new', 'Pond', 'Frogs first', 'then fish', '--mode', 'all')
    assert out == ('Created topic "Pond" (id pond). It sees this topic: everything. '
                   'Its session starts when the owner opens it on the map.')
    st = MapState(inst).load()
    t = st['topics'][-1]
    assert (t['id'], t['family'], t['first_prompt']) == ('pond', 'outdoor', 'Frogs first\nthen fish')
    assert {'from': 'pond', 'to': 'garden', 'mode': 'full_history'} in st['links']
    assert 'It has no link to this topic.' in run(inst, 'new', 'Well', '--mode=none')
    assert 'occasionally looks into the data' in run(inst, 'new', 'Path', '--mode', 'sometimes')
    assert 'only conclusions' in run(inst, 'new', 'Gate')
    with pytest.raises(KonvolutError, match='Mode:'):
        run(inst, 'new', 'X', '--mode', 'maybe')
    with pytest.raises(KonvolutError, match='A name is needed'):
        run(inst, 'new', '--mode', 'all')


def test_topic_comes_from_the_environment(inst):
    with pytest.raises(KonvolutError, match='TOPIC_ID'):
        run(inst, 'conclude', 'x', topic=None)
    with pytest.raises(KonvolutError, match='not on the map'):
        run(inst, 'conclude', 'x', topic='pond')
    with pytest.raises(KonvolutError, match='Commands for a topic session'):
        run(inst, 'dance')


def test_command_line_without_a_server(home):
    assert cli(home, 'debt', 'Sharpen the hoe') == (0, 'Debt [4] added to the card of topic "Garden".', '')
    code, out, err = cli(home, 'done', '42')
    assert (code, out) == (1, '') and 'no debt number 42' in err
    code, out, err = cli(home, 'conclude', 'x', topic=None)
    assert code == 1 and 'TOPIC_ID' in err


def test_commands_with_a_running_server(home, server):
    code, st = server.get('/api/state')
    garden = next(t for t in st['topics'] if t['id'] == 'garden')
    attic = next(t for t in st['topics'] if t['id'] == 'attic')
    assert (garden['open'], attic['unread']) == (1, 0)
    assert cli(home, 'debt', 'Sharpen the hoe')[0] == 0
    assert cli(home, 'note', 'attic', 'Check the roof')[0] == 0
    assert cli(home, 'new', 'Pond', 'Frogs', '--mode', 'conclusions')[0] == 0
    code, st = server.get('/api/state')
    by = {t['id']: t for t in st['topics']}
    assert (by['garden']['open'], by['attic']['unread']) == (2, 1)
    assert 'pond' in by and by['pond']['neighbours']
    assert {'from': 'pond', 'to': 'garden', 'mode': 'conclusions_only'} in st['links']
    code, card = server.get('/api/card?id=garden')
    new = [d for d in card['debts'] if d['new']]
    assert [d['text'] for d in new] == ['Sharpen the hoe']     # a session's change is new for the owner
    code, card = server.get('/api/card?id=pond')
    assert card['about'] == 'Frogs'
