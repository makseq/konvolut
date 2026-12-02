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
                 '- [1] open · this section is unknown, so this is not a debt'):
        assert keep in out.split('\n'), keep
    # the conclusions and notes written before items had numbers got theirs, in the canonical form
    lines = out.split('\n')
    assert '- [2] 2026-03-05 · A date written the other way round.' in lines and '- [3] new · Plain note line.' in lines
    # a new item goes after the last non-empty line of its section
    assert lines.index('  - indented: a detail of the item above') + 1 == \
        lines.index('- [4] %s · A new one' % new['date'])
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
    assert '- [1] 2026-04-01 · Hooks on the left' in text
    assert '- [1] open · 2026-04-01 · Buy hooks' in text
    assert '- [1] 2026-04-02 · new · from garden "The \'big\' garden" · Boots by the door' in text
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
STAMPED_NUMBERED = (STAMPED.replace('- 2026-03-01 · Written', '- [1] 2026-03-01 · Written')
                    .replace('- 05.03.2026 · A date', '- [2] 2026-03-05 · A date')
                    .replace('- 06.03.2026 10:11:12', '- [3] 2026-03-06 10:11:12')
                    .replace('- 2026-11-30 14:03:22', '- [4] 2026-11-30 14:03:22')
                    .replace('- 2026-03-05 · new', '- [1] 2026-03-05 · new')
                    .replace('- 2026-11-30 09:00:01', '- [2] 2026-11-30 09:00:01'))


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
    # an old item keeps the key it had (made from its date alone); its conclusions and notes get their numbers
    # (the date written the other way round becomes canonical), and a card nobody changed after that is written
    # back byte for byte
    assert concl[0]['key'] == 'c' + cards.short_hash('2026-03-01', concl[0]['text'])
    assert c.render() == STAMPED_NUMBERED
    assert cards.parse_card(STAMPED_NUMBERED).render() == STAMPED_NUMBERED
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
    # the note made into a debt keeps its old date, and no time is made up for it; the time of the decision is
    # in its tail
    assert '- [1] 2026-03-05 · read · from garden "Garden" · Herbs could grow on the kitchen sill. · debt [2] %s by ' \
        'owner' % written[-1]['date'] in open(inst.card_path('kitchen'), encoding='utf-8').read().split('\n')


def test_a_note_marked_read_keeps_its_stamp_and_key(inst):
    with open(inst.card_path('attic'), 'w', encoding='utf-8') as f:
        f.write('# Attic\n\n## Inbox\n- 2026-11-30 09:00:01 · new · from garden "Garden" · Mind the stairs.\n'
                '- 2026-03-05 · new · from kitchen "Kitchen" · An old note.\n')
    keys = [n['key'] for n in cards.load_card(inst, 'attic').items('inbox')]
    for key in keys:
        cards.mark_note_read(inst, 'attic', key)
    text = open(inst.card_path('attic'), encoding='utf-8').read()
    assert re.search(r'^- \[1\] 2026-11-30 09:00:01 · read · from garden "Garden" · Mind the stairs\. · noted %s '
                     r'by owner$' % STAMP, text, re.M)
    assert re.search(r'^- \[2\] 2026-03-05 · read · from kitchen "Kitchen" · An old note\. · noted %s by owner$'
                     % STAMP, text, re.M)
    notes = cards.load_card(inst, 'attic').items('inbox')
    assert [n['key'] for n in notes] == keys and [n['status'] for n in notes] == ['read', 'read']
    assert [cards.note_fate(n) for n in notes] == ['noted', 'noted']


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


# ---------- numbers and tails: who changed an item, when and why ----------

NEW_LINES = '''# Garden

## Conclusions
- [3] 2026-03-01 · Beds go to the south side.
- [4] 2026-03-04 09:12:40 · The soil is clay: add sand. · archived 2026-12-02 10:00:00 by check: the soil test showed loam
- [5] 2026-03-05 · Beds go north. · archived 2026-12-02 10:01:00 by session: replaced by [9]
- [6] 2026-03-06 · Water at dawn. · checked 2026-12-02 10:02:00 by check: the leaves still burn at noon

## Debts
- [4] dropped · 2026-12-02 10:00:00 · Fix the door. · by check: the door was replaced in November
- [5] done · 2026-12-02 10:05:00 · Add the export button. · by build: commit 1a2b3c4, tests pass
- [6] open · 2026-11-20 09:00:00 · Write the README part. · checked 2026-12-02 10:06:00 by check: still missing in README.md
- [7] deferred until 2027-01-10 · 2026-12-02 10:07:00 · Order a tap. · by owner

## Inbox
- [2] 2026-12-01 16:44:21 · new · from kitchen "Kitchen" · Herbs could grow on the sill.
- [3] 2026-12-01 16:50:02 · read · from kitchen "Kitchen" · Use the old tap. · noted 2026-12-02 10:00:00 by session: matches conclusion [4]
- [4] 2026-12-01 17:00:00 · read · from attic "Attic" · Check the beams. · debt [12] 2026-12-02 10:02:00 by owner
- [5] 2026-12-01 17:05:00 · read · from shed "Shed" · Sell the mower. · obsolete 2026-12-02 10:03:00 by session: the mower was sold
'''


def fields(it, names):
    return tuple(it[k] for k in names)


def test_new_lines_round_trip():
    c = cards.parse_card(NEW_LINES)
    assert [fields(x, ('num', 'date', 'text', 'state', 'verb', 'at', 'by', 'why')) for x in c.items('conclusions')] == [
        (3, '2026-03-01', 'Beds go to the south side.', 'active', '', '', '', ''),
        (4, '2026-03-04 09:12:40', 'The soil is clay: add sand.', 'archived', 'archived', '2026-12-02 10:00:00',
         'check', 'the soil test showed loam'),
        (5, '2026-03-05', 'Beds go north.', 'archived', 'archived', '2026-12-02 10:01:00', 'session',
         'replaced by [9]'),
        (6, '2026-03-06', 'Water at dawn.', 'active', 'checked', '2026-12-02 10:02:00', 'check',
         'the leaves still burn at noon')]
    assert [fields(x, ('num', 'status', 'until', 'date', 'text', 'at', 'by', 'why')) for x in c.items('debts')] == [
        (4, 'dropped', '', '2026-12-02 10:00:00', 'Fix the door.', '', 'check', 'the door was replaced in November'),
        (5, 'done', '', '2026-12-02 10:05:00', 'Add the export button.', '', 'build', 'commit 1a2b3c4, tests pass'),
        # a kept debt keeps the stamp of its last status change; the check has its own
        (6, 'open', '', '2026-11-20 09:00:00', 'Write the README part.', '2026-12-02 10:06:00', 'check',
         'still missing in README.md'),
        (7, 'deferred', '2027-01-10', '2026-12-02 10:07:00', 'Order a tap.', '', 'owner', '')]
    assert [fields(x, ('num', 'date', 'status', 'from', 'from_label', 'text', 'fate', 'fnum', 'at', 'by', 'why'))
            for x in c.items('inbox')] == [
        (2, '2026-12-01 16:44:21', 'new', 'kitchen', 'Kitchen', 'Herbs could grow on the sill.', '', None, '', '', ''),
        (3, '2026-12-01 16:50:02', 'read', 'kitchen', 'Kitchen', 'Use the old tap.', 'noted', None,
         '2026-12-02 10:00:00', 'session', 'matches conclusion [4]'),
        (4, '2026-12-01 17:00:00', 'read', 'attic', 'Attic', 'Check the beams.', 'debt', 12, '2026-12-02 10:02:00',
         'owner', ''),
        (5, '2026-12-01 17:05:00', 'read', 'shed', 'Shed', 'Sell the mower.', 'obsolete', None, '2026-12-02 10:03:00',
         'session', 'the mower was sold')]
    assert [cards.note_fate(n) for n in c.items('inbox')] == ['undecided', 'noted', 'debt', 'obsolete']
    assert [x['num'] for x in cards.active_conclusions(c)] == [3, 6]
    assert [n['num'] for n in cards.undecided_notes(c)] == [2]
    assert cards.card_summary(c, datetime.date(2026, 12, 2)) == {'open': 1, 'unread': 1}
    # the program writes every one of them back byte for byte from its fields
    keys = [(x['key'], x['fp']) for k in cards.ITEM_KINDS for x in c.items(k)]
    for k in cards.ITEM_KINDS:
        for x in c.items(k):
            x['dirty'] = True
    c.finalize()
    assert c.render() == NEW_LINES
    assert [(x['key'], x['fp']) for k in cards.ITEM_KINDS for x in c.items(k)] == keys


def old_key(it):
    """The keys main gave an item before items had numbers and tails."""
    if it['t'] == 'c':
        return 'c' + cards.short_hash(it['date'], it['text'])
    if it['t'] == 'd':
        return 'd%d' % it['num']
    return 'n' + cards.short_hash(it['date'], it['from'], it['text'])


def test_legacy_lines_parse_as_before():
    c = cards.parse_card(LENIENT)
    concl, debts, notes = c.items('conclusions'), c.items('debts'), c.items('inbox')
    assert [fields(x, ('num', 'date', 'text', 'state', 'by')) for x in concl] == [
        (1, '2026-03-01', 'Jars go on the top shelf.', 'active', ''),
        (2, '2026-03-05', 'A date written the other way round.', 'active', ''),
        (3, '', 'No date at all.', 'active', '')]
    assert [fields(d, ('num', 'status', 'until', 'date', 'text', 'by')) for d in debts] == [
        (4, 'open', '', '2026-03-01', 'Fix the door.', ''), (9, 'open', '', '', 'Buy labels.', ''),
        (10, 'done', '', '', 'Clean the floor.', ''), (11, 'open', '', '', 'Paint the walls.', ''),
        (12, 'open', '', '2026-03-02', 'Duplicate number gets a new one.', ''),
        (7, 'dropped', '', '2026-03-02', 'Upper-case status.', ''),
        (8, 'deferred', '2020-01-01', '2026-03-02', 'Deferral in the past is open again.', '')]
    assert [fields(n, ('num', 'date', 'status', 'from', 'from_label', 'text', 'fate')) for n in notes] == [
        (1, '2026-03-05', 'new', 'kitchen', 'Kitchen', 'Keep the flour dry.', ''),
        (2, '2026-03-06', 'read', 'garden', '', 'Seeds are in the pantry.', ''),
        (3, '', 'new', '', '', 'Plain note line.', '')]
    assert [cards.note_fate(n) for n in notes] == ['undecided', 'noted', 'undecided']
    for it in concl + debts + notes:
        assert it['key'] == old_key(it), it
    # numbers came in memory only: the lines that need one are written with it on the next write
    assert [x.get('dirty', False) for x in concl] == [True, True, True]
    assert [d.get('dirty', False) for d in debts] == [False, True, True, True, True, False, False]

    # no number, no tail: a line without a number reads as it always did, all of its rest is text; when the card
    # numbers it, a text that would then read as a tail gets a comma (see the guard's test)
    for kind, line, text in (
            ('conclusions', '- 2026-03-01 · Old logs · archived 2026-12-02 10:00:00 by owner: gone',
             'Old logs · archived 2026-12-02 10:00:00 by owner: gone'),
            ('debts', '- open · 2026-03-01 · Ask the neighbour · by owner', 'Ask the neighbour · by owner'),
            ('debts', '- [ ] Buy rope · by check: x', 'Buy rope · by check: x'),
            ('inbox', '- 2026-03-05 · new · from shed · Sell it · noted by session: done',
             'Sell it · noted by session: done')):
        it = cards.parse_item(kind, line)
        assert (it['num'], it['text'], it['by'], it.get('verb', ''), it.get('fate', '')) == (None, text, '', '', ''), \
            line
        old = cards.parse_card('# T\n## %s\n%s\n' % (cards.SECTION_TITLE[kind], line)).items(kind)[0]
        assert (old['num'], old['text'], old['by']) == (1, text.replace(' · ', ', ', 1), '')

    # the known residue: a line in Conclusions or Inbox written without a number whose text starts with "[4] "
    # reads 4 as its number (none of the real cards has one); "[4]" without a space after it stays text
    odd = cards.parse_card('# T\n## Conclusions\n- [4] Hooks on the left.\n- [5]x stays text\n'
                           '## Inbox\n- [4] 2026-03-05 · new · from shed · A note.\n')
    assert [fields(x, ('num', 'text')) for x in odd.items('conclusions')] == [(4, 'Hooks on the left.'),
                                                                             (5, '[5]x stays text')]
    assert fields(odd.items('inbox')[0], ('num', 'date', 'from', 'text')) == (4, '2026-03-05', 'shed', 'A note.')


@pytest.mark.parametrize('legacy', [LENIENT, STAMPED], ids=['lenient', 'stamped'])
def test_first_write_numbers_legacy_items_and_keeps_keys(inst, legacy):
    with open(inst.card_path('pantry'), 'w', encoding='utf-8') as f:
        f.write(legacy)
    before = cards.load_card(inst, 'pantry')
    cards.add_debt(inst, 'pantry', 'One more debt')
    after = cards.load_card(inst, 'pantry')
    lines = open(inst.card_path('pantry'), encoding='utf-8').read().split('\n')
    names = ('num', 'date', 'text', 'status', 'until', 'from', 'from_label', 'key', 'fp')
    for kind in cards.ITEM_KINDS:
        old = [x for x in before.items(kind)]
        new = after.items(kind)[:len(old)]
        assert [fields(x, [k for k in names if k in x]) for x in new] == \
            [fields(x, [k for k in names if k in x]) for x in old], kind
        assert all(x['key'] == old_key(x) for x in new)
        if kind != 'debts':
            # each kind numbers its own items, in file order, and every line now carries its number
            assert [x['num'] for x in new] == list(range(1, len(old) + 1))
            assert all(line.startswith('- [%d] ' % x['num']) for x, line in zip(new, (x['raw'] for x in new)))
            assert all(x['raw'] in lines for x in new)
    # the second write changes nothing that was there: the card is numbered now
    text = open(inst.card_path('pantry'), encoding='utf-8').read()
    assert cards.parse_card(text).render() == text


def test_the_tail_is_the_last_by_segment():
    c = cards.parse_card('# T\n## Conclusions\n'
                         '- [1] 2026-03-01 · Old logs · archived\n'
                         '- [2] 2026-03-01 · Old logs · archived by nobody\n'
                         '- [3] 2026-03-01 · Old logs · ARCHIVED 2026-12-02 BY Check: x\n'
                         '- [4] 2026-03-01 · Old logs · archived by owner\n'
                         '## Debts\n'
                         '- [1] open · 2026-03-01 · Ask him · by check: x · more\n'
                         '- [2] open · 2026-03-01 · Ask him · by check · 2 Dec\n'
                         '- [3] open · 2026-03-01 · by owner\n'
                         '- [4] open · 2026-03-01 · Ask him · by checking the logs\n'
                         '- [5] open · 2026-03-01 · Ask him · by check: x · by owner: the real one\n'
                         '## Inbox\n'
                         '- [1] 2026-03-05 · new · from shed · Sell it · noted\n'
                         '- [2] 2026-03-05 · new · from shed · Sell it · debt [x] by owner\n')
    concl = c.items('conclusions')
    assert [x['text'] for x in concl[:2]] == ['Old logs · archived', 'Old logs · archived by nobody']
    assert [x['state'] for x in concl] == ['active', 'active', 'archived', 'archived']
    assert fields(concl[2], ('text', 'verb', 'at', 'by', 'why')) == ('Old logs', 'archived', '2026-12-02', 'check', 'x')
    assert fields(concl[3], ('at', 'by', 'why')) == ('', 'owner', '')       # a tail written by hand needs no time
    debts = c.items('debts')
    assert [d['text'] for d in debts[:4]] == ['Ask him · by check: x · more', 'Ask him · by check · 2 Dec', 'by owner',
                                              'Ask him · by checking the logs']
    assert [d['by'] for d in debts] == ['', '', '', '', 'owner']
    assert fields(debts[4], ('text', 'why')) == ('Ask him · by check: x', 'the real one')
    assert [(n['text'], n['fate']) for n in c.items('inbox')] == [('Sell it · noted', ''),
                                                                 ('Sell it · debt [x] by owner', '')]


def test_the_guard_keeps_a_text_that_looks_like_a_tail(inst):
    # a new item whose text ends like a tail is written with a comma there, before its key is made
    d = cards.add_debt(inst, 'attic', 'Ask the neighbour · by owner')
    cc = cards.add_conclusion(inst, 'attic', 'Old logs · archived 2026-12-02 10:00:00 by owner: gone')
    n = cards.add_note(inst, 'attic', 'shed', 'Shed', 'Sell it · noted by session: done')
    twice = cards.add_debt(inst, 'attic', 'Rope · by owner: long · by check: short')
    assert d['text'] == 'Ask the neighbour, by owner' and d['by'] == ''
    assert cc['text'] == 'Old logs, archived 2026-12-02 10:00:00 by owner: gone' and cc['state'] == 'active'
    assert n['text'] == 'Sell it, noted by session: done' and n['fate'] == ''
    assert twice['text'] == 'Rope, by owner: long, by check: short'          # again until nothing reads as a tail
    back = cards.load_card(inst, 'attic')
    for it in (d, cc, n, twice):
        again = back.find(it['key'])
        assert fields(again, ('text', 'by', 'num')) == fields(it, ('text', 'by', 'num'))
    assert cc['key'] == 'c' + cards.short_hash(cc['date'], cc['text'])
    # a text that merely starts with "[digits] " needs nothing: the real number comes first
    s = cards.add_conclusion(inst, 'attic', '[3] was wrong')
    assert cards.load_card(inst, 'attic').find(s['key'])['text'] == '[3] was wrong'
    # a line without a number gets one on the next write; its text would read as a tail then, so it gets the
    # comma too, and its key changes (it is delivered once more)
    with open(inst.card_path('shed'), 'w', encoding='utf-8') as f:
        f.write('# Shed\n\n## Conclusions\n- 2026-03-01 · Old logs · archived 2026-12-02 10:00:00 by owner: gone\n')
    old_text = 'Old logs · archived 2026-12-02 10:00:00 by owner: gone'
    mem = cards.load_card(inst, 'shed').items('conclusions')[0]
    assert mem['text'] == 'Old logs, archived 2026-12-02 10:00:00 by owner: gone'
    assert mem['key'] != 'c' + cards.short_hash('2026-03-01', old_text)
    written = cards.ready_card(inst, 'shed').items('conclusions')[0]
    assert '- [1] 2026-03-01 · Old logs, archived 2026-12-02 10:00:00 by owner: gone' in \
        open(inst.card_path('shed'), encoding='utf-8').read().split('\n')
    assert fields(cards.load_card(inst, 'shed').items('conclusions')[0], ('text', 'state', 'key')) == \
        fields(written, ('text', 'state', 'key')) == fields(mem, ('text', 'state', 'key'))


def card_lines(inst, tid):
    return open(inst.card_path(tid), encoding='utf-8').read().split('\n')


def test_debt_who_and_why(inst):
    stamp = cards.add_debt(inst, 'attic', 'Fix the hatch')['date']
    d = cards.set_debt_status(inst, 'attic', 1, 'done', by='check', why='the hatch  closes ·  see\nthe photo')
    assert (d['by'], d['why'], d['at']) == ('check', 'the hatch closes, see the photo', '')
    assert '- [1] done · %s · Fix the hatch · by check: the hatch closes, see the photo' % d['date'] in \
        card_lines(inst, 'attic')
    # the next change replaces the tail, or removes it
    d = cards.set_debt_status(inst, 'attic', 1, 'open', by='owner')
    assert '- [1] open · %s · Fix the hatch · by owner' % d['date'] in card_lines(inst, 'attic')
    d = cards.set_debt_status(inst, 'attic', 1, 'dropped', why='a reason without anyone is not written')
    assert '- [1] dropped · %s · Fix the hatch' % d['date'] in card_lines(inst, 'attic')
    with pytest.raises(KonvolutError, match='Who made a change'):
        cards.set_debt_status(inst, 'attic', 1, 'done', by='robot')
    # keep: an open debt stays open, its stamp stays that of its last status change, the check has its own
    d = cards.set_debt_status(inst, 'attic', 1, 'open')
    k = cards.keep_debt(inst, 'attic', 1, 'still · needed')
    assert (k['status'], k['date'], k['by'], k['why']) == ('open', d['date'], 'check', 'still, needed')
    assert re.fullmatch(STAMP, k['at']) and k['fp'] != d['fp']
    assert '- [1] open · %s · Fix the hatch · checked %s by check: still, needed' % (d['date'], k['at']) in \
        card_lines(inst, 'attic')
    # a status change replaces the whole tail, the check included
    d = cards.set_debt_status(inst, 'attic', 1, 'deferred', '2099-12-31', by='session', why='after the winter')
    assert '- [1] deferred until 2099-12-31 · %s · Fix the hatch · by session: after the winter' % d['date'] in \
        card_lines(inst, 'attic')
    # a deferred debt can be kept and stays deferred; so does one whose deferral has passed (it counts as open)
    k = cards.keep_debt(inst, 'attic', 1, 'still needed')
    assert (k['status'], k['until'], k['date'], k['by']) == ('deferred', '2099-12-31', d['date'], 'check')
    with open(inst.card_path('shed'), 'w', encoding='utf-8') as f:
        f.write('# Shed\n\n## Debts\n- [3] deferred until 2020-01-01 · 2019-12-01 · Oil the hinges.\n')
    k = cards.keep_debt(inst, 'shed', 3, 'they squeak')
    assert (k['status'], k['until'], k['date'], cards.debt_state(k)) == ('deferred', '2020-01-01', '2019-12-01', 'open')
    # a closed debt is not kept: it is reopened first
    cards.set_debt_status(inst, 'attic', 1, 'done')
    with pytest.raises(KonvolutError, match=r'Debt \[1\] is done, not open: reopen it first, or leave it\.'):
        cards.keep_debt(inst, 'attic', 1, 'x')
    with pytest.raises(KonvolutError, match=r'no debt number 9 \(there are: 1\)'):
        cards.keep_debt(inst, 'attic', 9, 'x')
    assert stamp


def test_clean_why():
    assert cards.clean_why('  one\n two ·three · ') == 'one two, three'
    assert cards.clean_why('') == ''
    long = cards.clean_why('word ' * 100)
    assert len(long) == cards.WHY_MAX and long.endswith(cards.ELLIPSIS)


def test_archive_restore_and_replaces(inst):
    garden = cards.load_card(inst, 'garden')
    c1, c2 = garden.items('conclusions')
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', key=c1['key'])
    assert (a['key'], a['state'], a['by'], a['why'], a['num']) == (c1['key'], 'archived', 'owner', '', 1)
    assert a['fp'] != c1['fp'] and re.fullmatch(STAMP, a['at'])
    assert '- [1] 2026-03-01 · Beds go to the south side. · archived %s by owner' % a['at'] in \
        card_lines(inst, 'garden')
    assert [x['num'] for x in cards.active_conclusions(cards.load_card(inst, 'garden'))] == [2]
    with pytest.raises(KonvolutError, match=r'Conclusion \[1\] is already archived\.'):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'session', num=1)
    r = cards.set_conclusion_state(inst, 'garden', 'active', num=1)
    assert (r['key'], r['fp'], r['state'], r['by']) == (c1['key'], c1['fp'], 'active', '')
    assert '- [1] 2026-03-01 · Beds go to the south side.' in card_lines(inst, 'garden')
    with pytest.raises(KonvolutError, match=r'Conclusion \[1\] is not archived\.'):
        cards.set_conclusion_state(inst, 'garden', 'active', num=1)
    with pytest.raises(KonvolutError, match=r'The card has no conclusion number 7 \(there are: 1, 2\)\.'):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'session', num=7)
    with pytest.raises(KonvolutError, match='Conclusion not found'):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', key='c0000000000')
    with pytest.raises(KonvolutError, match='The card has changed: look at it again'):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', num=1, key=c2['key'])
    # confirm: a check found it still true; an archived one is restored first; archiving replaces the mark
    k = cards.confirm_conclusion(inst, 'garden', 2, 'the sand · helped')
    assert (k['state'], k['verb'], k['by'], k['why'], k['key']) == ('active', 'checked', 'check', 'the sand, helped',
                                                                   c2['key'])
    assert '- [2] 2026-03-04 · The soil is clay: add sand. · checked %s by check: the sand, helped' % k['at'] in \
        card_lines(inst, 'garden')
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'check', 'it was loam', num=2)
    assert '- [2] 2026-03-04 · The soil is clay: add sand. · archived %s by check: it was loam' % a['at'] in \
        card_lines(inst, 'garden')
    with pytest.raises(KonvolutError, match=r'Conclusion \[2\] is archived: restore it first\.'):
        cards.confirm_conclusion(inst, 'garden', 2, 'x')
    # replaces: the new conclusion and the archiving of the ones it replaces are one write
    before = open(inst.card_path('garden'), encoding='utf-8').read()
    for bad in ((1, 7), (1, 2)):            # 7 does not exist, 2 is archived: nothing is written
        with pytest.raises(KonvolutError, match=r'--replaces names conclusions of this topic that hold, for example '
                                                r'--replaces 4,7; \[%d\] is not one\.' % bad[1]):
            cards.add_conclusion(inst, 'garden', 'Beds go north.', replaces=bad)
        assert open(inst.card_path('garden'), encoding='utf-8').read() == before
    cards.set_conclusion_state(inst, 'garden', 'active', num=2)
    new = cards.add_conclusion(inst, 'garden', 'Beds go north, in sandy soil.', replaces=[1, 2, 1])
    assert new['num'] == 3
    lines = card_lines(inst, 'garden')
    for line in ('- [1] 2026-03-01 · Beds go to the south side.', '- [2] 2026-03-04 · The soil is clay: add sand.'):
        assert line + ' · archived %s by session: replaced by [3]' % new['date'] in lines
    assert '- [3] %s · Beds go north, in sandy soil.' % new['date'] in lines


def test_add_conclusion_hands_back_what_it_archived_once(inst, monkeypatch):
    """The list given to add_conclusion holds the conclusions that write archived, also when the card changed under
    the first try and the change ran again."""
    write, tries = cards.atomic_write, []

    def first_fails(path, text, expect_sig=None):
        tries.append(path)
        return len(tries) > 1 and write(path, text, expect_sig=expect_sig)
    monkeypatch.setattr(cards, 'atomic_write', first_fails)
    old = ['left from before']
    new = cards.add_conclusion(inst, 'garden', 'Beds go north.', replaces=[2, 1], archived=old)
    assert len(tries) == 2 and new['num'] == 3
    assert [(c['num'], c['state'], c['why']) for c in old] == [(2, 'archived', 'replaced by [3]'),
                                                               (1, 'archived', 'replaced by [3]')]


def test_note_fates(inst):
    nk = cards.load_card(inst, 'kitchen').items('inbox')[0]
    assert cards.note_fate(nk) == 'undecided' and cards.card_summary(cards.load_card(inst, 'kitchen'))['unread'] == 1
    n = cards.set_note_fate(inst, 'kitchen', 'noted', 'session', 'herbs · are on the list', num=1)
    assert (n['key'], n['status'], n['fate'], n['by'], n['why']) == (nk['key'], 'read', 'noted', 'session',
                                                                     'herbs, are on the list')
    assert n['fp'] != nk['fp']
    assert '- [1] 2026-03-05 · read · from garden "Garden" · Herbs could grow on the kitchen sill. · noted %s by ' \
        'session: herbs, are on the list' % n['at'] in card_lines(inst, 'kitchen')
    assert cards.card_summary(cards.load_card(inst, 'kitchen'))['unread'] == 0
    # deciding again overwrites; back to the inbox removes the tail and the note is undecided and unchanged
    o = cards.set_note_fate(inst, 'kitchen', 'obsolete', 'owner', key=nk['key'])
    assert o['fp'] != n['fp']           # a new verdict is new for the owner, though the status word stays "read"
    n = o
    assert '- [1] 2026-03-05 · read · from garden "Garden" · Herbs could grow on the kitchen sill. · obsolete %s by ' \
        'owner' % n['at'] in card_lines(inst, 'kitchen')
    u = cards.set_note_fate(inst, 'kitchen', 'undecided', num=1)
    assert (u['key'], u['fp'], u['status'], cards.note_fate(u)) == (nk['key'], nk['fp'], 'new', 'undecided')
    assert '- [1] 2026-03-05 · new · from garden "Garden" · Herbs could grow on the kitchen sill.' in \
        card_lines(inst, 'kitchen')
    # a debt: added in the same write, named in the note's tail; worded by the session if it likes
    n, d = cards.set_note_fate(inst, 'kitchen', 'debt', 'session', num=1, text='Plant basil on the sill')
    assert (n['fate'], n['fnum'], d['num'], d['status']) == ('debt', 2, 2, 'open')
    assert d['text'] == 'Plant basil on the sill (from a note of topic "Garden")'
    lines = card_lines(inst, 'kitchen')
    assert '- [1] 2026-03-05 · read · from garden "Garden" · Herbs could grow on the kitchen sill. · debt [2] %s by ' \
        'session' % n['at'] in lines
    assert '- [2] open · %s · Plant basil on the sill (from a note of topic "Garden")' % d['date'] in lines
    # a note that became a debt keeps that fate: no second debt, no way back to the inbox, no other fate
    before = open(inst.card_path('kitchen'), encoding='utf-8').read()
    for fate in ('debt', 'undecided', 'noted'):
        with pytest.raises(KonvolutError, match=r'Note \[1\] already became debt \[2\]\.'):
            cards.set_note_fate(inst, 'kitchen', fate, 'owner', 'x', num=1)
    with pytest.raises(KonvolutError, match=r'Note \[1\] already became debt \[2\]\.'):
        cards.note_to_debt(inst, 'kitchen', nk['key'])
    assert open(inst.card_path('kitchen'), encoding='utf-8').read() == before
    with pytest.raises(KonvolutError, match='The fate of a note is debt, noted or obsolete'):
        cards.set_note_fate(inst, 'kitchen', 'read', 'owner', num=1)
    with pytest.raises(KonvolutError, match=r'The card has no note number 4 \(there are: 1\)\.'):
        cards.set_note_fate(inst, 'kitchen', 'noted', 'session', 'x', num=4)
    with pytest.raises(KonvolutError, match='Note not found'):
        cards.set_note_fate(inst, 'kitchen', 'noted', 'owner', key='n0000000000')
    with pytest.raises(KonvolutError, match='Who made a change'):
        cards.set_note_fate(inst, 'kitchen', 'noted', '', num=1)
    # the page's old "mark read" and "make a debt": by the owner
    cards.add_note(inst, 'attic', 'shed', 'Shed', 'Mind the ladder')
    key = cards.load_card(inst, 'attic').items('inbox')[0]['key']
    assert cards.mark_note_read(inst, 'attic', key)['by'] == 'owner'
    d = cards.note_to_debt(inst, 'attic', key)
    assert d['text'] == 'Mind the ladder (from a note of topic "Shed")'
    n = cards.load_card(inst, 'attic').items('inbox')[0]
    assert (n['fate'], n['fnum'], n['by']) == ('debt', d['num'], 'owner')


def test_ready_card_writes_numbers_before_they_are_shown(inst):
    path = inst.card_path('garden')
    before = open(path, encoding='utf-8').read()
    # a pure read writes nothing, though it shows numbers made in memory
    assert [x['num'] for x in cards.load_card(inst, 'garden').items('conclusions')] == [1, 2]
    assert open(path, encoding='utf-8').read() == before
    c = cards.ready_card(inst, 'garden')
    lines = card_lines(inst, 'garden')
    assert [x['num'] for x in c.items('conclusions')] == [1, 2]
    assert '- [1] 2026-03-01 · Beds go to the south side.' in lines
    assert '- [2] 2026-03-04 · The soil is clay: add sand.' in lines
    assert [(x['key'], x['num']) for k in cards.ITEM_KINDS for x in c.items(k)] == \
        [(x['key'], x['num']) for k in cards.ITEM_KINDS for x in cards.load_card(inst, 'garden').items(k)]
    # a card that has all its numbers is not written again; a topic without a card gets none
    from konvolut.storage import file_sig
    sig = file_sig(path)
    cards.ready_card(inst, 'garden')
    assert file_sig(path) == sig
    assert cards.ready_card(inst, 'pond') is None and not os.path.exists(inst.card_path('pond'))


# the three regexes of the program before items had numbers and tails (main at 5c14085), copied as they were
OLD_STAMP = r'(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4})(?:\s+\d{2}:\d{2}:\d{2})?'
OLD_CONCL_RE = re.compile(r'^[-*•]\s+(?:(?P<date>' + OLD_STAMP + r')\s*·\s*)?(?P<text>\S.*?)\s*$')
OLD_DEBT_RE = re.compile(
    r'^[-*•]\s+(?:\[(?P<num>\d+)\]\s*)?'
    r'(?:(?P<status>open|done|dropped|deferred\s+until\s+(?P<until>\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}))'
    r'\s*(?:·\s*(?P<date>' + OLD_STAMP + r')\s*)?·\s*)?'
    r'(?P<text>\S.*?)\s*$', re.I)
OLD_NOTE_RE = re.compile(
    r'^[-*•]\s+(?:(?P<date>' + OLD_STAMP + r')\s*·\s*)?'
    r'(?:(?P<status>new|read)\s*·\s*)?'
    r'(?:from\s+(?P<from>[A-Za-z0-9_]+)(?:\s*"(?P<flabel>[^"]*)")?\s*·\s*)?'
    r'(?P<text>\S.*?)\s*$', re.I)


def test_an_older_program_reads_the_new_lines():
    """What a program from before this change makes of the new lines (only a server left running over the
    upgrade, or a rolled-back checkout, could meet them): debts keep number, status and stamp with the tail in
    their text; numbered conclusions and notes lose their stamp and sender into the text."""
    lines = NEW_LINES.split('\n')
    debt = OLD_DEBT_RE.match(next(l for l in lines if l.startswith('- [6] open')))
    assert (debt['num'], debt['status'], debt['date']) == ('6', 'open', '2026-11-20 09:00:00')
    assert debt['text'] == 'Write the README part. · checked 2026-12-02 10:06:00 by check: still missing in README.md'
    concl = OLD_CONCL_RE.match(next(l for l in lines if l.startswith('- [4] 2026-03-04')))
    assert concl['date'] is None and concl['text'].startswith('[4] 2026-03-04 09:12:40 · The soil is clay')
    note = OLD_NOTE_RE.match(next(l for l in lines if l.startswith('- [3] 2026-12-01')))
    assert (note['date'], note['status'], note['from']) == (None, None, None)
    assert note['text'].startswith('[3] 2026-12-01 16:50:02 · read · from kitchen')
    # and every line without a number reads the same in both programs
    c = cards.parse_card(LENIENT)
    for kind, rx in (('conclusions', OLD_CONCL_RE), ('inbox', OLD_NOTE_RE)):
        for it in c.items(kind):
            m = rx.match(it['raw'])
            assert (cards.norm_stamp(m['date']), m['text']) == (it['date'], it['text'])
