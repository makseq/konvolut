"""References to topics in the owner's message (#id, #id:all, #id:conclusions, #id:sometimes): what the prompt hook
attaches for that message, the grants that let `konvolut read` show a referenced topic until the next message, and
that neither changes the map's links or the delivery records."""
import datetime
import fcntl
import json
import os
import subprocess
import sys

import pytest

from konvolut import cards, context, reader
from konvolut.errors import KonvolutError
from konvolut.state import MapState
from konvolut.storage import WriteLock

from conftest import EXE, clean_env

HEAD = '# Konvolut: topics this message refers to'


def hook(home, kind, tid, *extra, stdin=''):
    p = subprocess.run([sys.executable, EXE, '--home', home, kind, tid, *extra], capture_output=True, text=True,
                       input=stdin, env=clean_env(home), timeout=30)
    return p.returncode, p.stdout, p.stderr


def message(home, tid, prompt, answered=True, transcript=None):
    """The prompt hook of a message with this text, as Claude Code runs it: (exit code, stdout, stderr). answered:
    the agent then finishes its answer (the Stop hook), so the next message is not one the owner sent while it
    worked (which Claude Code queues, its prompt hook running at once). transcript: the session file's path."""
    data = {'hook_event_name': 'UserPromptSubmit', 'prompt': prompt}
    if transcript:
        data['transcript_path'] = transcript
    r = hook(home, 'hook-prompt', tid, context.MARK_ARG, stdin=json.dumps(data))
    if answered:
        hook(home, 'hook-stop', tid)
    return r


def refs(inst, text, me='kitchen'):
    return context.parse_refs(text, MapState(inst).load(), me)


def text_of(inst, text, me='kitchen'):
    st = MapState(inst).load()
    return context.refs_text(inst, st, me, context.parse_refs(text, st, me))


def read(inst, *args, topic='kitchen'):
    return reader.run(inst, list(args), {'KONVOLUT_HOME': inst.home, 'TOPIC_ID': topic})


def grants(inst, tid):
    try:
        with open(context.grants_path(inst, tid)) as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def add_rooms(inst, n, concl=6, debts=6):
    """n more topics room01..: each with long conclusions and debts and a long name; kitchen sees each one
    everything."""
    long = 'and the window frames are measured again before the paint is ordered for the walls ' * 2
    rooms = ['room%02d' % i for i in range(1, n + 1)]

    def fn(st):
        for i, tid in enumerate(rooms):
            st['topics'].append({'id': tid, 'label': 'Room %02d' % (i + 1), 'name': 'Room %02d: ' % (i + 1) + long,
                                 'family': 'indoor', 'x': 0, 'y': 0, 'session': '00000000-0000-4000-8000-%012d'
                                 % (100 + i), 'msg_count': 0, 'history_count': 0})
            st['links'].append({'from': 'kitchen', 'to': tid, 'mode': 'full_history'})
    MapState(inst).update(fn)
    for tid in rooms:
        text = '# %s\n\n## About\nA room.\n\n## Conclusions\n' % tid
        text += ''.join('- 2026-03-0%d · Conclusion %d of %s: %s\n' % (k % 9 + 1, k, tid, long) for k in range(concl))
        text += '\n## Debts\n' + ''.join('- [%d] open · 2026-03-01 · Debt %d of %s: %s\n' % (k + 1, k, tid, long)
                                          for k in range(debts))
        with open(inst.card_path(tid), 'w', encoding='utf-8') as f:
            f.write(text + '\n## Inbox\n')
    return rooms


# ---------- what a reference is ----------

def test_a_reference_is_a_whole_id_of_another_topic_on_the_map(inst):
    # a plain reference: as this topic's link to it shows it, or its conclusions without a link
    assert refs(inst, 'see #garden') == [('garden', 'full_history', 'link')]
    assert refs(inst, '#attic, #shed and #kitchen') == [('attic', 'conclusions_only', 'link'),
                                                         ('shed', 'occasional_reference', 'link')]   # not its own
    assert refs(inst, 'what about #garden?', me='attic') == [('garden', 'conclusions_only', 'mention')]
    # none: an id not on the map, one that runs on, after a word, a slash or "#" (a URL's fragment, a heading), after
    # "=", "?" or "&" (a URL's query) or a backslash (an escaped "#")
    assert refs(inst, '#pond #gardens #garden2 #Garden x#garden a/#garden https://example.org/p#garden ##garden '
                      '_#garden https://a/?x=#garden https://a/?#garden a&#garden \\#garden') == []


def test_the_type_word_of_a_reference(inst):
    assert refs(inst, '#shed:all.') == [('shed', 'full_history', 'type')]        # at a sentence's end
    assert refs(inst, '(#shed:All)') == [('shed', 'full_history', 'type')]       # in any case
    assert refs(inst, '#garden:conclusions, #attic:SOMETIMES') == [('garden', 'conclusions_only', 'type'),
                                                                   ('attic', 'occasional_reference', 'type')]
    # another word, or one that runs on, leaves a plain reference
    for text in ('#shed:al', '#shed:everything', '#shed:all2', '#shed:all_x', '#shed:'):
        assert refs(inst, text) == [('shed', 'occasional_reference', 'link')], text
    assert refs(inst, '#attic:all2', me='garden') == [('attic', 'conclusions_only', 'mention')]


def test_several_references_to_one_topic_take_the_most_seeing(inst):
    assert refs(inst, '#shed then #attic, then #shed:all and #attic:sometimes') == [
        ('shed', 'full_history', 'type'), ('attic', 'conclusions_only', 'link')]
    assert refs(inst, '#garden:sometimes #garden') == [('garden', 'full_history', 'link')]


# ---------- the text a message gets ----------

def test_the_text_of_each_kind_of_reference(inst):
    exe = inst.executable
    lines = text_of(inst, '#kitchen #attic:all #shed:sometimes', me='garden').split('\n')
    assert lines[0] == HEAD
    assert 'for this message only' in lines[1] and 'the map\'s links are not changed' in lines[1]
    assert 'at least until the owner\'s next message' in lines[1]
    i = lines.index('### "Kitchen" (kitchen): as this topic\'s link to it shows it (sees only conclusions)')
    assert lines[i + 1:i + 5] == [
        'What it is about: Kitchen: layout and appliances. Card: %s' % inst.card_path('kitchen'), 'Conclusions:',
        '- 2026-03-02 · The oven stays by the window.', 'All that holds there: `%s read kitchen --card`.' % exe]
    i = lines.index('### "Attic" (attic): as a link that sees everything shows it')
    assert lines[i + 1:i + 8] == ['What it is about: Attic. Card: %s' % inst.card_path('attic'), 'Conclusions:',
                                  '- 2026-03-03 · Insulate before winter.', 'Open debts:', '- (none)',
                                  'Read its current conversation and its helpers: `%s read attic`, `--agents`.' % exe,
                                  'All that holds there: `%s read attic --card`.' % exe]
    i = lines.index('### "Shed" (shed): as a link that occasionally looks into the data shows it')
    assert lines[i + 1:] == ['What it is about: Shed. Card: %s' % inst.card_path('shed'), '']
    # sees everything: the debts and the archive of the conversation from before the map
    lines = text_of(inst, '#garden').split('\n')
    i = lines.index('### "Garden" (garden): as this topic\'s link to it shows it (sees everything)')
    assert lines[i + 5:i + 7] == ['Open debts:', '- [1] Buy seeds for carrots.']
    assert lines[i + 7].startswith('Archive of its conversation from before the map: %s'
                                   % os.path.join(inst.history_dir, 'garden.md'))
    # a plain reference without a link: its conclusions
    lines = text_of(inst, '#attic', me='garden').split('\n')
    assert lines[3:7] == ['### "Attic" (attic): its conclusions (this topic has no link to it)',
                          'What it is about: Attic. Card: %s' % inst.card_path('attic'), 'Conclusions:',
                          '- 2026-03-03 · Insulate before winter.']
    assert 'Open debts' not in '\n'.join(lines)


def test_long_lists_are_cut_and_point_to_the_card(inst):
    exe = inst.executable
    for i in range(30):
        cards.add_conclusion(inst, 'garden', 'Bed %02d: ' % i + 'compost and mulch before the frost, ' * 8)
        cards.add_debt(inst, 'garden', 'Fence %02d: ' % i + 'mend the gate and oil the hinges, ' * 6)
    text = text_of(inst, '#garden:all #attic:all #kitchen:all', me='shed')
    assert len(text) <= context.REFS_LIMIT
    assert 'Conclusions:\n- (29 more earlier; all that holds: %s read garden --card)\n' % exe in text
    for tid in ('garden', 'attic', 'kitchen'):
        assert 'All that holds there: `%s read %s --card`.' % (exe, tid) in text
    assert 'Bed 29' in text and 'Bed 00' not in text           # the latest items


def test_many_references_keep_every_heading_and_command(inst):
    exe = inst.executable
    rooms = add_rooms(inst, 12)
    text = text_of(inst, ' '.join('#%s:all' % r for r in rooms), me='attic')
    assert len(text) <= context.REFS_LIMIT
    assert 'cut to fit' not in text and 'Conclusion' not in text            # the lists are left out, no topic
    for i, r in enumerate(rooms):
        assert '### "Room %02d" (%s): as a link that sees everything shows it\nWhat it is about: Room %02d: ' \
            % (i + 1, r, i + 1) in text
        assert 'All that holds there: `%s read %s --card`; its conversation: `%s read %s`.' % (exe, r, exe, r) in text


def test_many_sometimes_references_keep_every_heading_and_card(inst):
    rooms = add_rooms(inst, 12)
    text = text_of(inst, ' '.join('#%s:sometimes' % r for r in rooms), me='attic')
    assert len(text) <= context.REFS_LIMIT and 'cut to fit' not in text     # the names are cut, no topic
    for i, r in enumerate(rooms):
        assert '### "Room %02d" (%s): as a link that occasionally looks into the data shows it\nWhat it is about: ' \
            'Room %02d: ' % (i + 1, r, i + 1) in text
        assert '. Card: %s\n' % inst.card_path(r) in text


def test_more_references_than_fit_are_cut_with_the_list_of_their_ids(inst):
    rooms = add_rooms(inst, 30)
    text = text_of(inst, ' '.join('#%s:all' % r for r in rooms), me='attic')
    assert len(text) <= context.REFS_LIMIT
    # whole topic blocks while they fit, never a block cut short; the ids of the rest at the end
    shown = [r for r in rooms if '(%s):' % r in text]
    assert 10 <= len(shown) < 30 and shown == rooms[:len(shown)]
    for r in shown:
        assert '(%s): as a link that sees everything shows it\nWhat it is about: ' % r in text
        assert 'All that holds there: `%s read %s --card`; its conversation: `%s read %s`.\n' \
            % (inst.executable, r, inst.executable, r) in text
    assert text.endswith('\n\n%s (cut to fit: %d more topics this message names, each shown by `%s read ID --card`: '
                         '%s)\n' % (context.ELLIPSIS, 30 - len(shown), inst.executable, ', '.join(rooms[len(shown):])))


# ---------- the prompt hook ----------

def test_the_hook_prints_the_references_before_the_delta_and_leaves_the_map_as_it_was(home, inst):
    exe = inst.executable
    assert hook(home, 'hook-start', 'garden')[0] == 0
    state = open(inst.state_path).read()
    cards.add_conclusion(inst, 'kitchen', 'The sink moves to the wall')
    code, out, err = message(home, 'garden', 'Compare with #attic:all and #shed, please')
    assert (code, err) == (0, '')
    refs_part, delta_part = out.split('\n# Konvolut: new since the previous message\n')
    assert refs_part.startswith(HEAD + '\n') and refs_part.endswith('.\n')
    assert '### "Attic" (attic): as a link that sees everything shows it' in refs_part
    assert '### "Shed" (shed): its conclusions (this topic has no link to it)' in refs_part
    assert 'The sink moves to the wall' in delta_part and 'Insulate before winter' not in delta_part
    assert len(out) <= context.LIMIT
    assert grants(inst, 'garden') == {'attic': 'full_history', 'shed': 'conclusions_only'}
    # the map's links, and what the session is told of the topics it sees, are as they were
    assert open(inst.state_path).read() == state
    rec = context.load_delivered(inst, 'garden')
    assert set(rec['links']) == {'kitchen'} and 'attic' not in rec['c'] and 'shed' not in rec['c']
    # the next message without references: no text of references, and the grants are gone
    assert message(home, 'garden', 'Thanks, go on') == (0, '', '')
    assert grants(inst, 'garden') is None
    # references come also when nothing is new, and before a session's first record
    assert message(home, 'garden', '#attic') == (0, text_of(inst, '#attic', me='garden'), '')
    os.remove(context.delivered_path(inst, 'garden'))
    code, out, _ = message(home, 'garden', 'and #kitchen:all')
    assert code == 0 and out.startswith(HEAD) and 'read kitchen`, `--agents`' in out
    assert 'Read its current conversation and its helpers: `%s read kitchen`' % exe in out


def test_the_delta_fits_in_what_the_references_leave_and_the_cut_follows_later(home, inst):
    rooms = add_rooms(inst, 12, concl=2, debts=0)
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    for r in rooms:
        for k in range(4):
            cards.add_conclusion(inst, r, 'New %d in %s: the skirting boards are fitted after the floor is laid, '
                                 'and the doors are hung last of all' % (k, r))
    code, out, err = message(home, 'kitchen', 'Rooms: ' + ' '.join('#%s:all' % r for r in rooms))
    assert (code, err) == (0, '')
    refs_part, delta_part = out.split('\n# Konvolut: new since the previous message\n')
    assert len(out) <= context.LIMIT and len(refs_part) <= context.REFS_LIMIT
    assert 'cut to fit' in delta_part
    # what the cut left out of the delta comes with the next message (the references say nothing of delivery)
    cut = [r for r in rooms if 'New 3 in %s' % r not in delta_part]
    assert cut
    code, out, _ = message(home, 'kitchen', 'go on')
    assert code == 0 and not out.startswith(HEAD)
    assert all('New 3 in %s' % r in out for r in cut)


def test_the_grants_of_the_previous_message_go_first_whatever_fails_after(home, inst):
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    assert message(home, 'kitchen', '#attic:all')[0] == 0
    assert grants(inst, 'kitchen') == {'attic': 'full_history'}
    # the record lock is busy: the references still come (they need no lock), with their own grants; no delta
    cards.add_conclusion(inst, 'garden', 'Plant beans')
    with context.record_lock(inst):
        code, out, _ = message(home, 'kitchen', '#shed:conclusions')
    assert code == 0 and out.startswith(HEAD) and 'Plant beans' not in out
    assert grants(inst, 'kitchen') == {'shed': 'conclusions_only'}
    # state.json cannot be read: nothing at all, and no grant is left
    good = open(inst.state_path).read()
    with open(inst.state_path, 'w') as f:
        f.write('{"topics": [')
    assert message(home, 'kitchen', '#attic:all') == (0, '', '')
    assert grants(inst, 'kitchen') is None
    with open(inst.state_path, 'w') as f:
        f.write(good)
    # the text cannot be made after the grants were written: none is left either, and the delta comes
    assert message(home, 'kitchen', '#attic:all')[0] == 0
    cards.add_conclusion(inst, 'garden', 'Plant peas')
    os.remove(inst.card_path('shed'))
    os.mkdir(inst.card_path('shed'))                        # reading the card fails (the delta does not read it)
    code, out, _ = message(home, 'kitchen', '#shed:all')
    assert code == 0 and out.startswith('# Konvolut: new since the previous message\n') and 'Plant peas' in out
    assert grants(inst, 'kitchen') is None
    assert ' hook-prompt kitchen: ' in open(inst.hook_log).read()


def test_the_grants_go_even_when_the_map_cannot_be_opened(home, inst):
    assert message(home, 'kitchen', '#attic:all')[0] == 0
    assert grants(inst, 'kitchen') == {'attic': 'full_history'}
    good = open(inst.config_path).read()
    with open(inst.config_path, 'w') as f:
        f.write('{"port": ')                                # the map's configuration cannot be read
    try:
        assert message(home, 'kitchen', '#shed:conclusions') == (0, '', '')
    finally:
        with open(inst.config_path, 'w') as f:
            f.write(good)
    assert grants(inst, 'kitchen') is None


def test_a_message_sent_while_the_agent_works_keeps_the_grants_of_its_turn(home, inst):
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    assert message(home, 'kitchen', '#attic:all, sum it up', answered=False)[0] == 0
    # sent while the agent still works on it (Claude Code queues it): the turn keeps its grants, joined with these
    assert message(home, 'kitchen', 'and the stairs', answered=False) == (0, '', '')
    assert grants(inst, 'kitchen') == {'attic': 'full_history'}
    code, out, _ = message(home, 'kitchen', 'and #shed and #attic:sometimes', answered=False)
    assert code == 0 and '### "Attic" (attic): as a link that occasionally looks into the data shows it' in out
    assert grants(inst, 'kitchen') == {'attic': 'full_history', 'shed': 'occasional_reference'}   # its link's
    with pytest.raises(KonvolutError, match='has no conversation of its own yet'):    # allowed: not "cannot be read"
        read(inst, 'attic')
    # once the agent has answered, the next message ends them
    assert hook(home, 'hook-stop', 'kitchen')[0] == 0
    assert message(home, 'kitchen', 'Next') == (0, '', '')
    assert grants(inst, 'kitchen') is None
    # a time mark that cannot be read: the grants go, a message mark or an answer's end mark alike
    for kind in ('prompt', 'stop'):
        assert message(home, 'kitchen', '#attic:all', answered=kind == 'stop')[0] == 0
        assert grants(inst, 'kitchen') == {'attic': 'full_history'}
        with open(context.activity_path(inst, 'kitchen', kind), 'w') as f:
            f.write('not a time')
        assert message(home, 'kitchen', 'Next') == (0, '', '')
        assert grants(inst, 'kitchen') is None


def test_a_turn_stopped_with_esc_ends_the_grants_of_its_message(home, inst, tmp_path):
    session = str(tmp_path / 'session.jsonl')
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    assert message(home, 'kitchen', '#attic:all, sum it up', answered=False, transcript=session)[0] == 0
    # Esc: Claude Code writes an interrupt into the session file and runs no hook, so no answer's end mark comes
    esc = {'type': 'user', 'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'message': {'role': 'user', 'content': [{'type': 'text', 'text': '[Request interrupted by user]'}]}}
    with open(session, 'a') as f:
        f.write(json.dumps(esc) + '\n')
    assert message(home, 'kitchen', 'Something else', answered=False, transcript=session) == (0, '', '')
    assert grants(inst, 'kitchen') is None
    with pytest.raises(KonvolutError, match='cannot be read from here'):
        read(inst, 'attic')
    # an interrupt from before the message does not count: one queued during its turn keeps its grants
    assert message(home, 'kitchen', '#attic:all', answered=False, transcript=session)[0] == 0
    assert message(home, 'kitchen', 'and the stairs', answered=False, transcript=session) == (0, '', '')
    assert grants(inst, 'kitchen') == {'attic': 'full_history'}


def test_a_queued_reference_whose_text_fails_adds_no_grant(home, inst):
    assert message(home, 'kitchen', 'see #shed', answered=False)[0] == 0
    assert grants(inst, 'kitchen') == {'shed': 'occasional_reference'}
    os.remove(inst.card_path('attic'))
    os.mkdir(inst.card_path('attic'))                       # reading the card fails
    code, out, _ = message(home, 'kitchen', 'and #attic:all', answered=False)
    assert code == 0 and not out.startswith(HEAD)
    assert grants(inst, 'kitchen') == {'shed': 'occasional_reference'}   # the running turn's, without attic
    assert ' hook-prompt kitchen: ' in open(inst.hook_log).read()


# ---------- what a grant lets `konvolut read` show ----------

def test_read_follows_the_grant_of_the_latest_message(home, inst):
    """garden has no link to attic and a "conclusions" link to kitchen."""
    sdir = inst.session_dir()
    os.makedirs(sdir, exist_ok=True)
    with open(os.path.join(sdir, '00000000-0000-4000-8000-000000000002.jsonl'), 'w') as f:
        f.write(json.dumps({'type': 'user', 'timestamp': '2026-03-01T12:00:00.000Z',
                            'message': {'role': 'user', 'content': 'Where does the ladder go?'}}) + '\n')
    cards.add_debt(inst, 'attic', 'Fix the hatch')
    assert hook(home, 'hook-start', 'garden')[0] == 0
    with pytest.raises(KonvolutError, match='"Garden" \\(garden\\) has no link to it; only this topic, the topics it '
                                            'sees everything in, and a topic the owner\'s latest message refers to '
                                            'with #attic:all can be read.$'):
        read(inst, 'attic', topic='garden')
    with pytest.raises(KonvolutError, match='refers to \\(#attic\\) can be read with --card.$'):
        read(inst, 'attic', '--card', topic='garden')
    # #attic:all: the conversation and the card as under "sees everything", until the next message
    assert message(home, 'garden', 'Look at #attic:all')[0] == 0
    assert read(inst, 'attic', topic='garden').startswith('# Conversation of topic "Attic" (attic), 1 of 1 turn')
    page = read(inst, 'attic', '--card', topic='garden')
    assert ', for topic "Garden" (garden), which the owner\'s latest message refers to: shown as a link that sees ' \
        'everything would show it' in page.split('\n')[0]
    assert '- [1] Fix the hatch' in page and reader.NOT_NOTED not in page
    assert message(home, 'garden', 'Next')[0] == 0
    with pytest.raises(KonvolutError, match='has no link to it'):
        read(inst, 'attic', topic='garden')
    with pytest.raises(KonvolutError, match='has no link to it'):
        read(inst, 'attic', '--card', topic='garden')
    # #attic (no link: its conclusions) and #attic:sometimes give the card as such a link shows it, never the
    # conversation
    assert message(home, 'garden', 'and #attic')[0] == 0
    page = read(inst, 'attic', '--card', topic='garden')
    assert '- 2026-03-03 · Insulate before winter.' in page and 'Fix the hatch' not in page
    assert 'Its debts are not shown: this reference shows only conclusions.' in page
    with pytest.raises(KonvolutError, match='has no link to it'):
        read(inst, 'attic', topic='garden')
    assert message(home, 'garden', 'and #attic:sometimes')[0] == 0
    assert read(inst, 'attic', '--card', topic='garden').split('\n')[1:] == [
        'What it is about: Attic. Card: %s' % inst.card_path('attic'), 'Only what it is about is shown under this '
        'reference.', '']
    # a reference never narrows a link: #kitchen:sometimes from garden, whose link sees kitchen's conclusions
    assert message(home, 'garden', 'and #kitchen:sometimes')[0] == 0
    assert '- 2026-03-02 · The oven stays by the window.' in read(inst, 'kitchen', '--card', topic='garden')


def test_a_card_shown_through_a_grant_notes_only_what_the_link_itself_shows(home, inst, monkeypatch):
    """kitchen sees only conclusions in attic: under #attic:all its card shows the debts too, and only the
    conclusions go into the record; a topic without a link notes nothing."""
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    assert hook(home, 'hook-start', 'garden')[0] == 0
    boards = cards.add_conclusion(inst, 'attic', 'Lay new boards')
    hatch = cards.add_debt(inst, 'attic', 'Fix the hatch')
    assert message(home, 'kitchen', '#attic:all')[0] == 0
    page = read(inst, 'attic', '--card')
    assert 'Lay new boards' in page and 'Fix the hatch' in page and reader.NOT_NOTED not in page
    rec = context.load_delivered(inst, 'kitchen')
    assert boards['key'] in rec['c']['attic'] and 'attic' not in rec['d']
    # the conclusion is not sent again as new; the debt never is, the link does not show debts
    assert message(home, 'kitchen', 'go on') == (0, '', '')
    # garden has no link to attic: nothing noted, and no line that says it could not be, also with the record busy
    before = open(context.delivered_path(inst, 'garden')).read()
    assert message(home, 'garden', '#attic:all')[0] == 0
    page = read(inst, 'attic', '--card', topic='garden')
    assert '- [%d] Fix the hatch' % hatch['num'] in page and reader.NOT_NOTED not in page
    path = context.record_lock(inst).path
    monkeypatch.setattr(context, 'record_lock', lambda inst: WriteLock(path, timeout=0.2))
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)                  # another program holds the record
        assert read(inst, 'attic', '--card', topic='garden') == page
        assert read(inst, 'attic', '--card').endswith('\n' + reader.NOT_NOTED + '\n')     # kitchen has a link
    finally:
        os.close(fd)
    assert open(context.delivered_path(inst, 'garden')).read() == before
