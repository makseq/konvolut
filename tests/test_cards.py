import datetime
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from konvolut import cards
from konvolut.config import Instance
from konvolut.errors import KonvolutError

from conftest import EXE, clean_env

LENIENT = '''# Pantry

free text before the first section stays

## About
Shelves and jars.

## Conclusions
- 2026-03-01 · Jars go on the top shelf.
- 05.03.2026 · A date written the other way round.
- No date at all.
not a bullet: kept as it is
  - indented: a detail of the item above

## Debts
- [4] open · 2026-03-01 · Fix the door.
- [ ] Buy labels.
- [x] Clean the floor.
- Paint the walls.
- [4] open · 2026-03-02 · Duplicate number gets a new one.
- [7] DROPPED · 2026-03-02 · Upper-case status.
- [8] deferred until 2020-01-01 · 2026-03-02 · Deferral in the past is open again.

## Recipes
- [1] open · this section is unknown, so this is not a debt

## Inbox
- 2026-03-05 · new · from kitchen "Kitchen" · Keep the flour dry.
- 2026-03-06 · read · from garden · Seeds are in the pantry.
- Plain note line.
'''


def test_lenient_parse():
    c = cards.parse_card(LENIENT)
    concl = c.items('conclusions')
    assert [x['date'] for x in concl] == ['2026-03-01', '2026-03-05', '']
    assert concl[2]['text'] == 'No date at all.'
    debts = c.items('debts')
    assert [(d['num'], d['status']) for d in debts] == [(4, 'open'), (9, 'open'), (10, 'done'), (11, 'open'),
                                                       (12, 'open'), (7, 'dropped'), (8, 'deferred')]
    assert cards.debt_state(debts[-1]) == 'open'
    assert debts[-1]['until'] == '2020-01-01'
    notes = c.items('inbox')
    assert [(n['status'], n['from'], n['from_label']) for n in notes] == [('new', 'kitchen', 'Kitchen'),
                                                                        ('read', 'garden', ''), ('new', '', '')]
    assert c.about() == 'Shelves and jars.'
    assert cards.card_summary(c) == {'open': 5, 'unread': 2}


def test_unknown_lines_and_sections_survive_a_write(inst):
    with open(inst.card_path('pantry'), 'w', encoding='utf-8') as f:
        f.write(LENIENT)
    new = cards.add_conclusion(inst, 'pantry', 'A new one', 'Pantry')
    out = open(inst.card_path('pantry'), encoding='utf-8').read()
    for keep in ('free text before the first section stays', 'not a bullet: kept as it is',
                 '  - indented: a detail of the item above', '## Recipes',
                 '- [1] open · this section is unknown, so this is not a debt',
                 '- 05.03.2026 · A date written the other way round.', '- Plain note line.'):
        assert keep in out.split('\n'), keep
    # a new item goes after the last non-empty line of its section
    lines = out.split('\n')
    assert lines.index('  - indented: a detail of the item above') + 1 == lines.index('- %s · A new one' % new['date'])
    # lenient debts got their numbers written, untouched items keep their raw line
    assert '- [9] open · Buy labels.' in lines and '- [10] done · Clean the floor.' in lines
    assert '- [4] open · 2026-03-01 · Fix the door.' in lines


def test_render_canonical_english():
    c = cards.parse_card(cards.new_card_text('Hall', 'Coats and shoes'))
    c.add('conclusions', {'t': 'c', 'date': '2026-04-01', 'text': 'Hooks on the left'})
    c.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '', 'date': '2026-04-01', 'text': 'Buy hooks'})
    c.add('inbox', {'t': 'n', 'date': '2026-04-02', 'status': 'new', 'from': 'garden', 'from_label': 'The "big" garden',
                    'text': 'Boots by the door'})
    text = c.render()
    assert '## About\nCoats and shoes\n' in text
    assert '- 2026-04-01 · Hooks on the left' in text
    assert '- [1] open · 2026-04-01 · Buy hooks' in text
    assert '- 2026-04-02 · new · from garden "The \'big\' garden" · Boots by the door' in text
    again = cards.parse_card(text)
    assert [(n['from'], n['from_label']) for n in again.items('inbox')] == [('garden', "The 'big' garden")]


def test_missing_section_is_created_in_its_place(inst):
    with open(inst.card_path('bare'), 'w', encoding='utf-8') as f:
        f.write('# Bare\n\n## About\nNothing else here.\n')
    cards.add_debt(inst, 'bare', 'First debt')
    cards.add_note(inst, 'bare', 'garden', 'Garden', 'A note')
    cards.add_conclusion(inst, 'bare', 'A conclusion')
    heads = [l for l in open(inst.card_path('bare'), encoding='utf-8').read().split('\n') if l.startswith('## ')]
    assert heads == ['## About', '## Conclusions', '## Debts', '## Inbox']


def test_card_actions(inst):
    it = cards.add_debt(inst, 'attic', 'Fix the window')
    assert it['num'] == 1
    with pytest.raises(KonvolutError):
        cards.add_debt(inst, 'attic', '   ')
    with pytest.raises(KonvolutError, match='after today'):
        cards.set_debt_status(inst, 'attic', 1, 'deferred', '2000-01-01')
    with pytest.raises(KonvolutError, match='YYYY-MM-DD'):
        cards.set_debt_status(inst, 'attic', 1, 'deferred', 'soon')
    with pytest.raises(KonvolutError, match='no debt number 5'):
        cards.set_debt_status(inst, 'attic', 5, 'done')
    d = cards.set_debt_status(inst, 'attic', 1, 'deferred', '2099-12-31')
    assert (d['status'], d['until']) == ('deferred', '2099-12-31')
    assert '- [1] deferred until 2099-12-31 · ' in open(inst.card_path('attic'), encoding='utf-8').read()
    key = cards.load_card(inst, 'kitchen').items('inbox')[0]['key']
    cards.mark_note_read(inst, 'kitchen', key)
    assert cards.load_card(inst, 'kitchen').items('inbox')[0]['status'] == 'read'
    key = cards.load_card(inst, 'kitchen').items('inbox')[0]['key']
    nd = cards.note_to_debt(inst, 'kitchen', key)
    assert nd['text'] == 'Herbs could grow on the kitchen sill. (from a note of topic "Garden")'
    with pytest.raises(KonvolutError, match='Note not found'):
        cards.mark_note_read(inst, 'kitchen', 'n0000000000')


def test_atomic_write_leaves_no_partial_or_temporary_file(inst):
    path = inst.card_path('garden')
    before = open(path, encoding='utf-8').read()

    def boom(card):
        card.add('conclusions', {'t': 'c', 'date': '2026-01-01', 'text': 'never written'})
        raise RuntimeError('fails in the middle of a change')
    with pytest.raises(RuntimeError):
        cards.update_card(inst, 'garden', boom)
    assert open(path, encoding='utf-8').read() == before
    cards.add_conclusion(inst, 'garden', 'written in one step')
    assert not [f for f in os.listdir(inst.cards_dir) if f.endswith('.tmp')]
    after = open(path, encoding='utf-8').read()
    assert 'written in one step' in after and len(after.split('\n')) == len(before.split('\n')) + 1


def test_a_save_in_an_editor_during_a_change_is_not_overwritten(inst):
    path = inst.card_path('garden')

    def editor_saves(change):       # in place, as many editors do
        text = change(open(path, encoding='utf-8').read())
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return text
    calls = []

    def fn(card):                   # the owner saves the card after the program has read it
        calls.append(1)
        if len(calls) == 1:
            editor_saves(lambda t: t.replace('south side', 'sunny south-east side'))
        card.add('conclusions', {'t': 'c', 'date': '2026-03-09', 'text': 'Water in the morning.'})
    cards.update_card(inst, 'garden', fn)
    text = open(path, encoding='utf-8').read()
    assert 'sunny south-east side' in text and 'Water in the morning.' in text and len(calls) == 2
    # an editor that saves again every time: a plain error, and the editor's last save stays as it is
    saved = []

    def fn_busy(card):
        saved.append(editor_saves(lambda t: t + 'edit\n'))
        card.add('conclusions', {'t': 'c', 'date': '2026-03-09', 'text': 'Never written.'})
    with pytest.raises(KonvolutError, match='kept changing'):
        cards.update_card(inst, 'garden', fn_busy)
    assert len(saved) == cards.CARD_TRIES and open(path, encoding='utf-8').read() == saved[-1]


def test_unique_debt_numbers_under_25_concurrent_threads(inst):
    with ThreadPoolExecutor(25) as ex:
        nums = list(ex.map(lambda i: cards.add_debt(inst, 'attic', 'thread debt %d' % i)['num'], range(25)))
    assert sorted(nums) == list(range(1, 26))
    c = cards.load_card(inst, 'attic')
    assert sorted(d['num'] for d in c.items('debts')) == list(range(1, 26))
    assert len({d['text'] for d in c.items('debts')}) == 25


def test_unique_debt_numbers_under_25_concurrent_processes(home):
    # 25 session commands at once, as 25 separate programs
    procs = [subprocess.Popen([sys.executable, EXE, 'debt', 'process debt %d' % i], env=clean_env(home, TOPIC_ID='shed'),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(25)]
    outs = [p.communicate(timeout=60) for p in procs]
    assert all(p.returncode == 0 for p in procs), outs
    nums = sorted(int(re.search(r'Debt \[(\d+)\]', o).group(1)) for o, _ in outs)
    # the shed card already has one (numberless) debt, which becomes [1] on the first write
    assert nums == list(range(2, 27))
    inst = Instance(home, env=clean_env(home))
    assert sorted(d['num'] for d in cards.load_card(inst, 'shed').items('debts')) == list(range(1, 27))


def test_read_settled_waits_for_an_editor_that_empties_the_file(tmp_path):
    p = str(tmp_path / 'card.md')
    open(p, 'w').close()

    def editor():
        import time
        time.sleep(0.15)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# Saved\n')
    t = threading.Thread(target=editor)
    t.start()
    from konvolut.storage import read_settled
    assert read_settled(p) == '# Saved\n'
    t.join()


def test_keys_and_fingerprints():
    c = cards.parse_card(LENIENT)
    d = c.items('debts')
    assert d[0]['key'] == 'd4'
    a = cards.parse_card(LENIENT.replace('Fix the door.', 'Fix the door!'))
    assert a.items('debts')[0]['key'] == 'd4' and a.items('debts')[0]['fp'] != d[0]['fp']
    twice = cards.parse_card('# T\n## Conclusions\n- 2026-01-01 · same\n- 2026-01-01 · same\n')
    k = [x['key'] for x in twice.items('conclusions')]
    assert k[1] == k[0] + '-2'


STAMP = r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}'
STAMPED = '''# Porch

## Conclusions
- 2026-03-01 · Written before the program wrote times.
- 05.03.2026 · A date written the other way round.
- 06.03.2026 10:11:12 · The other way round, with the time.
- 2026-11-30 14:03:22 · Written with the time.

## Debts
- [1] open · 2026-03-01 · An old debt.
- [2] done · 2026-11-30 14:05:09 · Closed with the time.
- [3] deferred until 2099-01-01 · 2026-11-30 14:06:00 · Deferred with the time.

## Inbox
- 2026-03-05 · new · from kitchen "Kitchen" · An old note.
- 2026-11-30 09:00:01 · new · from garden "Garden" · A note with the time.
'''


def test_item_stamps_with_and_without_the_time():
    c = cards.parse_card(STAMPED)
    concl = c.items('conclusions')
    assert [(x['date'], x['text']) for x in concl] == [
        ('2026-03-01', 'Written before the program wrote times.'),
        ('2026-03-05', 'A date written the other way round.'),
        ('2026-03-06 10:11:12', 'The other way round, with the time.'), ('2026-11-30 14:03:22', 'Written with the time.')]
    assert [(d['num'], d['status'], d['until'], d['date']) for d in c.items('debts')] == [
        (1, 'open', '', '2026-03-01'), (2, 'done', '', '2026-11-30 14:05:09'),
        (3, 'deferred', '2099-01-01', '2026-11-30 14:06:00')]
    assert [(n['date'], n['from'], n['text']) for n in c.items('inbox')] == [
        ('2026-03-05', 'kitchen', 'An old note.'), ('2026-11-30 09:00:01', 'garden', 'A note with the time.')]
    # an old item keeps the key it had (made from its date alone), and a card nobody changed is written back
    # byte for byte
    assert concl[0]['key'] == 'c' + cards.short_hash('2026-03-01', concl[0]['text'])
    assert c.render() == STAMPED
    # an item rewritten for another reason (here a duplicate number) keeps its seconds
    dup = cards.parse_card(STAMPED.replace('- [2] done', '- [1] done'))
    assert '- [4] done · 2026-11-30 14:05:09 · Closed with the time.' in dup.render().split('\n')


def test_written_items_carry_the_time_to_the_second(inst):
    before = datetime.datetime.now().replace(microsecond=0)
    written = [cards.add_conclusion(inst, 'attic', 'Boards are dry'), cards.add_debt(inst, 'attic', 'Fix the hatch'),
               cards.add_note(inst, 'attic', 'garden', 'Garden', 'Mind the stairs')]
    for status, until in (('done', None), ('dropped', None), ('deferred', '2099-12-31'), ('open', None)):
        written.append(cards.set_debt_status(inst, 'attic', 1, status, until))
    key = cards.load_card(inst, 'kitchen').items('inbox')[0]['key']
    written.append(cards.note_to_debt(inst, 'kitchen', key))
    after = datetime.datetime.now()
    for it in written:
        assert re.fullmatch(STAMP, it['date']), it
        assert before <= datetime.datetime.strptime(it['date'], '%Y-%m-%d %H:%M:%S') <= after, it
    lines = open(inst.card_path('attic'), encoding='utf-8').read().split('\n')
    assert '- [1] open · %s · Fix the hatch' % written[-2]['date'] in lines
    assert cards.load_card(inst, 'attic').debt(1)['date'] == written[-2]['date']
    # the note made into a debt keeps its old date, and no time is made up for it
    assert '- 2026-03-05 · read · from garden "Garden" · Herbs could grow on the kitchen sill.' in \
        open(inst.card_path('kitchen'), encoding='utf-8').read().split('\n')


def test_a_note_marked_read_keeps_its_stamp_and_key(inst):
    with open(inst.card_path('attic'), 'w', encoding='utf-8') as f:
        f.write('# Attic\n\n## Inbox\n- 2026-11-30 09:00:01 · new · from garden "Garden" · Mind the stairs.\n'
                '- 2026-03-05 · new · from kitchen "Kitchen" · An old note.\n')
    keys = [n['key'] for n in cards.load_card(inst, 'attic').items('inbox')]
    for key in keys:
        cards.mark_note_read(inst, 'attic', key)
    lines = open(inst.card_path('attic'), encoding='utf-8').read().split('\n')
    assert '- 2026-11-30 09:00:01 · read · from garden "Garden" · Mind the stairs.' in lines
    assert '- 2026-03-05 · read · from kitchen "Kitchen" · An old note.' in lines
    notes = cards.load_card(inst, 'attic').items('inbox')
    assert [n['key'] for n in notes] == keys and [n['status'] for n in notes] == ['read', 'read']


def test_a_deferral_until_stays_a_calendar_date(inst):
    cards.add_debt(inst, 'attic', 'Fix the hatch')
    d = cards.set_debt_status(inst, 'attic', 1, 'deferred', '2099-12-31')
    assert d['until'] == '2099-12-31' and re.fullmatch(STAMP, d['date'])
    assert '- [1] deferred until 2099-12-31 · %s · Fix the hatch' % d['date'] in \
        open(inst.card_path('attic'), encoding='utf-8').read().split('\n')
    with pytest.raises(KonvolutError, match='YYYY-MM-DD'):
        cards.set_debt_status(inst, 'attic', 1, 'deferred', '2099-12-31 10:00:00')
    # a time after "until" in a hand-written line is not understood, as any other bad date there
    c = cards.parse_card('# T\n## Debts\n- [1] deferred until 2099-12-31 10:00:00 · 2026-11-30 · Fix the hatch\n')
    assert (c.debt(1)['status'], c.debt(1)['until'], c.debt(1)['date']) == ('open', '', '')
