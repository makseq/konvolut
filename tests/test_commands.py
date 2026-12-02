import json
import os
import re
import subprocess
import sys
import threading
import time

import pytest

from konvolut import cards, context
from konvolut.commands import NOT_NOTED, run_command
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
    assert said == 'Conclusion [3] recorded in the card of topic "Garden" (%s).' % concl['date']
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


def lines(inst, tid='garden'):
    return open(inst.card_path(tid), encoding='utf-8').read().split('\n')


def test_done_and_drop_say_who_and_why(inst):
    assert run(inst, 'done', '1', '--by', 'check', '--why', 'the seeds are in the shed · see the photo') == \
        'Debt [1] in topic "Garden" is done (by check).'
    d = cards.load_card(inst, 'garden').debt(1)
    assert '- [1] done · %s · Buy seeds for carrots. · by check: the seeds are in the shed, see the photo' % d['date'] \
        in lines(inst)
    # the session on its own: "by session", with or without a reason; --name=value works as well
    assert run(inst, 'reopen', '1') == 'Debt [1] in topic "Garden" is open again.'
    assert '- [1] open · %s · Buy seeds for carrots. · by session' % cards.load_card(inst, 'garden').debt(1)['date'] \
        in lines(inst)
    assert run(inst, 'drop', '[1]', '--why=sown last year') == 'Debt [1] in topic "Garden" is dropped.'
    assert cards.load_card(inst, 'garden').debt(1)['raw'].endswith(' · Buy seeds for carrots. · by session: sown last '
                                                                   'year')
    assert run(inst, 'done', '3', '--why', 'built', '--by', 'build') == 'Debt [3] in topic "Garden" is done (by build).'
    assert run(inst, 'defer', '2', '2099-05-01', '--why', 'after the move') == \
        'Debt [2] in topic "Garden" is deferred until 2099-05-01.'
    assert cards.load_card(inst, 'garden').debt(2)['raw'].endswith(' · Measure the beds. · by session: after the move')
    # a quoted reason that merely contains an option word is the reason
    run(inst, 'reopen', '2', '--why', 'the --why above was wrong')
    assert cards.load_card(inst, 'garden').debt(2)['why'] == 'the --why above was wrong'


def test_keep_a_debt(inst):
    before = cards.load_card(inst, 'garden').debt(1)
    assert run(inst, 'keep', '1', '--why', 'no seeds in the shed') == 'Debt [1] in topic "Garden" stays open (checked).'
    d = cards.load_card(inst, 'garden').debt(1)
    assert (d['status'], d['date'], d['by'], d['why']) == ('open', before['date'], 'check', 'no seeds in the shed')
    assert '- [1] open · 2026-03-01 · Buy seeds for carrots. · checked %s by check: no seeds in the shed' % d['at'] \
        in lines(inst)
    assert run(inst, 'keep', '3', '--why', 'still wanted') == \
        'Debt [3] in topic "Garden" stays deferred until 2099-01-01 (checked).'
    with pytest.raises(KonvolutError, match=r'^Debt \[2\] is done, not open: reopen it first, or leave it\.$'):
        run(inst, 'keep', '2', '--why', 'x')


def test_archive_confirm_and_restore(inst):
    assert run(inst, 'archive', '1', '--why', 'the south side is shaded now') == \
        'Conclusion [1] in topic "Garden" is archived.'
    c = cards.load_card(inst, 'garden').numbered('conclusions', 1)
    assert '- [1] 2026-03-01 · Beds go to the south side. · archived %s by session: the south side is shaded now' \
        % c['at'] in lines(inst)
    assert run(inst, 'restore', '[1]') == 'Conclusion [1] in topic "Garden" holds again.'
    assert '- [1] 2026-03-01 · Beds go to the south side.' in lines(inst)
    assert run(inst, 'confirm', '2', '--why', 'the soil test says clay') == \
        'Conclusion [2] in topic "Garden" still holds (checked).'
    c = cards.load_card(inst, 'garden').numbered('conclusions', 2)
    assert '- [2] 2026-03-04 · The soil is clay: add sand. · checked %s by check: the soil test says clay' % c['at'] \
        in lines(inst)
    assert run(inst, 'archive', '2', '--by', 'check', '--why', 'it is loam') == \
        'Conclusion [2] in topic "Garden" is archived (by check).'
    assert cards.load_card(inst, 'garden').numbered('conclusions', 2)['by'] == 'check'
    for argv, msg in ((('archive', '2', '--why', 'x'), r'Conclusion \[2\] is already archived\.'),
                      (('restore', '1'), r'Conclusion \[1\] is not archived\.'),
                      (('confirm', '2', '--why', 'x'), r'Conclusion \[2\] is archived: restore it first\.'),
                      (('archive', '7', '--why', 'x'), r'The card has no conclusion number 7 \(there are: 1, 2\)\.'),
                      (('archive',), 'Give the conclusion number, for example: konvolut archive 3'),
                      (('restore',), 'Give the conclusion number, for example: konvolut restore 3'),
                      (('archive', 'x', '--why', 'y'), 'The conclusion number is the number in square brackets')):
        with pytest.raises(KonvolutError, match=msg):
            run(inst, *argv)


def test_conclude_replaces(inst):
    said = run(inst, 'conclude', 'Beds go north, in sandy soil.', '--replaces', '1,2')
    new = cards.load_card(inst, 'garden').numbered('conclusions', 3)
    assert said == ('Conclusion [3] recorded in the card of topic "Garden" (%s). Archived as replaced by [3]: [1], [2].'
                    % new['date'])
    for line in ('- [1] 2026-03-01 · Beds go to the south side.', '- [2] 2026-03-04 · The soil is clay: add sand.'):
        assert line + ' · archived %s by session: replaced by [3]' % new['date'] in lines(inst)
    # every spelling takes all its numbers: "4, 7" in two words, "[4] [7]", "4,7" and --replaces=
    for spelling in (['{a},', '{b}'], ['[{a}]', '[{b}]'], ['{a},{b}'], ['--replaces={a}', '{b}']):
        a = cards.add_conclusion(inst, 'garden', 'One')['num']
        b = cards.add_conclusion(inst, 'garden', 'Two')['num']
        words = [w.format(a=a, b=b) for w in spelling]
        said = run(inst, 'conclude', 'They', 'are', 'one.', *(words if words[0].startswith('--') else
                                                               ['--replaces'] + words))
        assert said.endswith('Archived as replaced by [%d]: [%d], [%d].' % (b + 1, a, b))
        c = cards.load_card(inst, 'garden')
        assert c.numbered('conclusions', b + 1)['text'] == 'They are one.'
        assert [c.numbered('conclusions', n)['state'] for n in (a, b)] == ['archived', 'archived']
    # a number that is not a conclusion that holds: nothing is written
    before = open(inst.card_path('garden'), encoding='utf-8').read()
    for argv, msg in ((('X', '--replaces', '3', '1'), r'--replaces names conclusions of this topic that hold, for '
                                                      r'example --replaces 4,7; \[1\] is not one\.'),
                      (('X', '--replaces', '99'), r'\[99\] is not one'),
                      (('X', '--replaces=4a'), '--replaces takes the numbers of the conclusions it replaces'),
                      (('X', '--replaces', 'four'), r'--replaces needs the numbers: --replaces 4,7\.'),
                      (('X', '--replaces'), r'--replaces needs the numbers')):
        with pytest.raises(KonvolutError, match=msg):
            run(inst, 'conclude', *argv)
    assert open(inst.card_path('garden'), encoding='utf-8').read() == before
    # a quoted text that merely contains an option, even at its start, is text
    run(inst, 'conclude', 'Always pass --replaces when a conclusion replaces one')
    assert cards.load_card(inst, 'garden').items('conclusions')[-1]['text'] == \
        'Always pass --replaces when a conclusion replaces one'
    run(inst, 'conclude', '--replaces 4 replaces conclusion 4')
    assert cards.load_card(inst, 'garden').items('conclusions')[-1]['text'] == '--replaces 4 replaces conclusion 4'


def test_the_fate_of_a_note(inst):
    assert run(inst, 'inbox', '1', 'noted', '--why', 'herbs are on the list', topic='kitchen') == \
        'Note [1] in topic "Kitchen" is noted.'
    n = cards.load_card(inst, 'kitchen').items('inbox')[0]
    assert '- [1] 2026-03-05 · read · from garden "Garden" · Herbs could grow on the kitchen sill. · noted %s by ' \
        'session: herbs are on the list' % n['at'] in lines(inst, 'kitchen')
    assert run(inst, 'inbox', '[1]', 'OBSOLETE', '--why', 'the sill is gone', topic='kitchen') == \
        'Note [1] in topic "Kitchen" is obsolete.'
    assert cards.load_card(inst, 'kitchen').items('inbox')[0]['fate'] == 'obsolete'
    assert run(inst, 'inbox', '1', 'debt', '--text', 'Put a pot of basil on the sill', topic='kitchen') == \
        'Note [1] in topic "Kitchen" became debt [2].'
    c = cards.load_card(inst, 'kitchen')
    assert c.debt(2)['text'] == 'Put a pot of basil on the sill (from a note of topic "Garden")'
    assert (c.items('inbox')[0]['fate'], c.items('inbox')[0]['fnum'], c.items('inbox')[0]['by']) == \
        ('debt', 2, 'session')
    with pytest.raises(KonvolutError, match=r'^Note \[1\] already became debt \[2\]\.$'):
        run(inst, 'inbox', '1', 'debt', topic='kitchen')
    # without --text the debt is worded as the note
    cards.add_note(inst, 'kitchen', 'attic', 'Attic', 'Mind the stairs')
    assert run(inst, 'inbox', '2', 'debt', topic='kitchen') == 'Note [2] in topic "Kitchen" became debt [3].'
    assert cards.load_card(inst, 'kitchen').debt(3)['text'] == 'Mind the stairs (from a note of topic "Attic")'
    for argv, msg in ((('1',), r'Give the note number and its fate, for example: konvolut inbox 3 noted --why '
                               r'"\.\.\."'),
                      (('1', 'maybe'), r'^The fate of a note is debt, noted or obsolete\.$'),
                      (('1', 'undecided'), r'^The fate of a note is debt, noted or obsolete\.$'),
                      (('2', 'noted'), r'^--why is needed: say in one line why\.$'),
                      (('2', 'obsolete', '--why', ' · '), r'^--why is needed'),
                      (('2', 'noted', '--why', 'x', '--text', 'y'), '--text words the debt a note becomes'),
                      (('5', 'noted', '--why', 'x'), r'The card has no note number 5 \(there are: 1, 2\)\.'),
                      (('x', 'noted', '--why', 'y'), 'The note number is the number in square brackets')):
        with pytest.raises(KonvolutError, match=msg):
            run(inst, 'inbox', *argv, topic='kitchen')


def test_option_errors(inst):
    before = open(inst.card_path('garden'), encoding='utf-8').read()
    for argv, msg in (
            (('done', '1', '--by', 'owner'), r"^--by is session, check or build \(the owner's changes come from the "
                                             r"map page\)\.$"),
            (('done', '1', '--by', 'robot', '--why', 'x'), r'^--by is session, check or build'),
            (('drop', '1', '--by', 'build', '--why', 'x'), r'^--by for konvolut drop is session or check'),
            (('archive', '1', '--by', 'build', '--why', 'x'), r'^--by for konvolut archive is session or check'),
            (('done', '1', '--by', 'check'), r'^A done from a check or a build needs the evidence: --why "a commit, a '
                                             r'file or a command\'s result"\.$'),
            (('done', '1', '--by', 'build'), r'^A done from a check or a build needs the evidence'),
            (('drop', '1', '--by', 'check'), r'^--why is needed: say in one line why\.$'),
            (('keep', '1'), r'^--why is needed: say in one line why\.$'),
            (('archive', '1'), r'^--why is needed'),
            (('confirm', '1'), r'^--why is needed'),
            (('keep', '1', '--by', 'check', '--why', 'x'), r'^Unknown option --by for konvolut keep\.$'),
            (('done', '1', '--force'), r'^Unknown option --force for konvolut done\.$'),
            (('restore', '1', '--why', 'x'), r'^Unknown option --why for konvolut restore\.$'),
            (('conclude', 'x', '--why', 'y'), r'^Unknown option --why for konvolut conclude\.$'),
            (('done', '1', '--why'), r'^--why needs a text: --why "one line"\.$'),
            (('done', '1', '--why', '--by', 'check'), r'^--why needs a text'),
            (('done', '1', '--why='), r'^--why needs a text'),
            (('done', '1', '--by'), r'^--by needs who: --by session, check or build\.$'),
            (('inbox', '1', 'debt', '--text'), r'^--text needs a text'),
            (('done', '1', 'the', 'seeds', 'came'), r'^konvolut done does not take "the seeds came"\. Say why with '
                                                    r'--why "one line"\.$'),
            (('restore', '1', '2'), r'^konvolut restore does not take "2"\.$'),
            (('keep',), 'Give the debt number, for example: konvolut keep 3')):
        with pytest.raises(KonvolutError, match=msg):
            run(inst, *argv, topic='kitchen' if argv[0] == 'inbox' else 'garden')
    assert open(inst.card_path('garden'), encoding='utf-8').read() == before
    # debt and note take every word as their text, options or not
    assert run(inst, 'debt', 'Try', '--why', 'later') == 'Debt [4] added to the card of topic "Garden".'
    assert cards.load_card(inst, 'garden').debt(4)['text'] == 'Try --why later'


def test_a_new_command_through_the_command_line(home, inst):
    assert cli(home, 'keep', '1', '--why', 'no seeds yet') == \
        (0, 'Debt [1] in topic "Garden" stays open (checked).', '')
    assert cards.load_card(inst, 'garden').debt(1)['why'] == 'no seeds yet'
    code, out, err = cli(home, 'inbox', '1', 'noted', topic='kitchen')
    assert (code, out, err) == (1, '', '--why is needed: say in one line why.')


# ---------- the session's own commands and its delivery record ----------

OWN_HEAD = "Changed on this topic's own card, not by this session's commands:"


def begin(inst, tid):
    """A session of topic tid starts: its delivery record is written."""
    context.save_delivered(inst, tid, context.session_start_text(inst, tid)[1])


def told(inst, tid):
    """The text before the session's next message, delivered."""
    text, now = context.prompt_delta_text(inst, tid)
    context.save_delivered(inst, tid, now)
    return text


def test_the_sessions_own_commands_are_not_named_as_changes_of_its_card(inst):
    for text in ('Herbs need a sunny bed', 'Seeds keep in the attic', 'The sill is cold'):
        cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', text)
    begin(inst, 'garden')
    for argv in (('conclude', 'Mulch in spring.'), ('conclude', 'Beds go east.', '--replaces', '1,3'),
                 ('archive', '2', '--by', 'check', '--why', 'it is loam'), ('restore', '2'),
                 ('archive', '4', '--why', 'east is shaded'), ('debt', 'Fix the fence'),
                 ('done', '1', '--by', 'build', '--why', 'see the receipt'), ('reopen', '1', '--why', 'too few'),
                 ('drop', '4', '--by', 'check', '--why', 'no fence'), ('defer', '1', '2099-05-01'), ('reopen', '3'),
                 ('done', '3', '--by', 'check', '--why', 'built'), ('inbox', '1', 'debt'),
                 ('inbox', '2', 'noted', '--why', 'they are there'), ('inbox', '3', 'obsolete', '--why', 'it is warm')):
        assert '\n' not in run(inst, *argv)
        assert told(inst, 'garden') == '', argv
    c = cards.load_card(inst, 'garden')
    assert [x['state'] for x in c.items('conclusions')] == ['archived', 'active', 'archived', 'archived']
    assert [cards.debt_state(x) for x in c.items('debts')] == ['deferred', 'done', 'done', 'dropped', 'open']
    assert [cards.note_fate(x) for x in c.items('inbox')] == ['debt', 'noted', 'obsolete']


def test_conclude_replaces_acknowledges_what_its_own_write_archived(inst, monkeypatch):
    """The conclusions a conclude --replaces archived come from the write that archived them, not from a second read of
    the card, where a change made in between would pass for the command's own."""
    begin(inst, 'garden')

    def no_read(*a, **k):
        raise AssertionError('the card was read again')
    with monkeypatch.context() as m:
        m.setattr(cards, 'load_card', no_read)
        said = run(inst, 'conclude', 'Beds go east.', '--replaces', '1,2')
    assert said.endswith(' Archived as replaced by [3]: [1], [2].')
    assert told(inst, 'garden') == ''


def test_an_owners_change_made_before_a_sessions_command_is_still_named(inst):
    begin(inst, 'garden')
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=1)     # the owner, on the page
    cards.add_debt(inst, 'garden', 'Water the beds')
    run(inst, 'archive', '2', '--why', 'it is loam')                                         # then the session
    run(inst, 'debt', 'Fix the fence')
    run(inst, 'done', '1', '--why', 'bought')
    assert told(inst, 'garden') == (
        '# Konvolut: new since the previous message\n\n%s\n- conclusion [1] archived %s by owner: shaded: Beds go to '
        'the south side.\n- debt [4] is open (added or reopened): Water the beds\n' % (OWN_HEAD, a['at']))
    assert told(inst, 'garden') == ''


def test_a_commands_acknowledgement_waits_while_a_hook_holds_the_record(inst):
    """The read-change-write of a delivery record holds its lock: a command that acknowledges its change while a hook
    holds the record waits, then changes the record the hook saved."""
    begin(inst, 'garden')
    cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=1)
    said = []
    with context.record_lock(inst):
        th = threading.Thread(target=lambda: said.append(run(inst, 'debt', 'Fix the fence')))
        th.start()
        time.sleep(0.5)
        assert not said                             # it waits
        text = told(inst, 'garden')                 # the hook: it names the owner's change
        assert '- conclusion [1] archived ' in text
    th.join(10)
    assert said == ['Debt [4] added to the card of topic "Garden".']
    o = json.load(open(context.delivered_path(inst, 'garden')))['o']
    assert cards.load_card(inst, 'garden').numbered('conclusions', 1)['key'] not in o['c']      # the hook's save holds
    assert context.debt_entry(cards.load_card(inst, 'garden').debt(4)) in o['d']               # and the command's
    assert told(inst, 'garden') == ''


@pytest.mark.skipif(os.geteuid() == 0, reason='root writes into a folder without write permission')
def test_a_command_whose_record_cannot_be_written_still_answers(home, inst):
    begin(inst, 'garden')
    os.chmod(inst.delivered_dir, 0o500)
    try:
        code, out, err = cli(home, 'debt', 'Fix the fence')
    finally:
        os.chmod(inst.delivered_dir, 0o755)
    assert (code, err) == (0, '')
    assert out == 'Debt [4] added to the card of topic "Garden".\n' + NOT_NOTED
    assert NOT_NOTED == 'Konvolut could not note this change, so it may mention it again with the next message.'
    assert cards.load_card(inst, 'garden').debt(4)['text'] == 'Fix the fence'
    assert '- debt [4] is open (added or reopened): Fix the fence' in told(inst, 'garden')     # mentioned again
