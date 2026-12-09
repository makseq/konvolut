import datetime
import json
import os
import random
import re
import subprocess
import sys
import time

import pytest

from konvolut import cards, claude, commands, context
from konvolut.config import Instance
from konvolut.state import MapState, topics_by_id

from conftest import EXE, clean_env, write_home


def hook(home, kind, tid, *extra, stdin=''):
    p = subprocess.run([sys.executable, EXE, '--home', home, kind, tid, *extra], capture_output=True, text=True,
                       input=stdin, env=clean_env(home), timeout=30)
    return p.returncode, p.stdout, p.stderr


def start(inst, tid):
    text, now = context.session_start_text(inst, tid)
    context.save_delivered(inst, tid, now)
    return text


def delta(inst, tid):
    text, now = context.prompt_delta_text(inst, tid)
    if now is not None:
        context.save_delivered(inst, tid, now)
    return text


def set_link(inst, a, b, mode):
    def fn(st):
        st['links'] = [l for l in st['links'] if not (l['from'] == a and l['to'] == b)]
        if mode:
            st['links'].append({'from': a, 'to': b, 'mode': mode})
    MapState(inst).update(fn)


def test_session_start_shows_the_three_link_modes(inst):
    exe = inst.executable
    text = start(inst, 'kitchen')
    lines = text.split('\n')
    assert lines[0].startswith('# Konvolut: fresh card of topic "Kitchen" (id kitchen) as of ')
    assert '- [1] Order a new tap.' in lines
    assert '- [1] 2026-03-05 · from "Garden" (garden): Herbs could grow on the kitchen sill.' in lines
    # sees everything: conclusions, open debts and the conversation file, then the command for all that holds there
    i = lines.index('### "Garden" (garden): this topic sees everything in it')
    assert lines[i + 1:i + 6] == ['Conclusions:', '- 2026-03-01 · Beds go to the south side.',
                                  '- 2026-03-04 · The soil is clay: add sand.', 'Open debts:',
                                  '- [1] Buy seeds for carrots.']
    assert lines[i + 6].startswith('Archive of its conversation from before the map: %s (about ' % os.path.join(inst.history_dir, 'garden.md'))
    assert lines[i + 8:i + 10] == ['All that holds there: %s read garden --card' % exe, '']
    # sees only conclusions: no debts
    i = lines.index('### "Attic" (attic): this topic sees only conclusions in it')
    assert lines[i + 1:i + 5] == ['Conclusions:', '- 2026-03-03 · Insulate before winter.',
                                  'All that holds there: %s read attic --card' % exe, '']
    # occasionally looks in: one line, with the card file
    assert ('### "Shed" (shed): this topic occasionally looks into its data. What it is about: Shed. Card: %s'
            % inst.card_path('shed')) in lines
    assert lines[-2] == 'garden: Garden; kitchen: Kitchen; attic: Attic; shed: Shed'
    # the order of the links: everything, conclusions, occasionally
    assert text.index('"Garden" (garden)') < text.index('"Attic" (attic)') < text.index('"Shed" (shed)')


def test_session_start_names_the_topics_own_conversation_file(inst):
    # Claude Code reuses the start-up text of a session's first request on every resume: a session that began
    # before an import wrote the topic's conversation file learns of the file from this text only
    lines = start(inst, 'garden').split('\n')
    assert lines[2].startswith('Earlier conversation of this topic: %s (about ' % os.path.join(inst.history_dir, 'garden.md'))
    assert 'Earlier conversation of this topic' not in start(inst, 'kitchen')


def test_session_start_names_the_read_command(inst):
    exe = inst.executable
    text = start(inst, 'kitchen')
    assert ('Read this topic\'s own conversation, including what was said before a compaction, and its helpers: '
            '`%s read kitchen`, `--agents`, `--agent ID`, `--grep TEXT`, `--page N`.' % exe) in text
    # a link that sees everything: its current conversation; the other link modes: not offered
    assert 'Read its current conversation and its helpers: `%s read garden`, `--agents`.' % exe in text
    assert 'read attic`' not in text and 'read shed' not in text


def test_prompt_delta_names_the_read_command_when_a_link_starts_to_see_everything(inst):
    start(inst, 'kitchen')
    set_link(inst, 'kitchen', 'attic', 'full_history')
    text = delta(inst, 'kitchen')
    assert ('### "Attic" (attic): this topic now sees everything in it\nRead its current conversation and its helpers: '
            '`%s read attic`, `--agents`.' % inst.executable) in text
    set_link(inst, 'kitchen', 'attic', 'conclusions_only')
    assert 'read attic' not in delta(inst, 'kitchen')


def test_settings_allow_the_read_command(inst):
    allow = claude.settings_obj(inst, 'kitchen')['permissions']['allow']
    assert 'Bash(%s read:*)' % inst.executable in allow


def test_closed_and_deferred_debts_are_only_counted(inst):
    text = start(inst, 'garden')
    assert '- [1] Buy seeds for carrots.' in text
    assert 'Measure the beds' not in text and 'greenhouse' not in text
    assert '2 more debts are closed or deferred: they are in the card file.' in text


def test_prompt_delta_only_once(inst):
    assert delta(inst, 'kitchen') == ''          # nothing delivered yet: counting starts here
    start(inst, 'kitchen')
    assert delta(inst, 'kitchen') == ''
    cards.add_conclusion(inst, 'attic', 'Lay new boards')
    text = delta(inst, 'kitchen')
    assert text.startswith('# Konvolut: new since the previous message\n')
    assert 'New conclusions in "Attic" (attic):' in text and 'Lay new boards' in text
    assert delta(inst, 'kitchen') == ''
    cards.add_debt(inst, 'attic', 'Not visible: only conclusions')
    assert delta(inst, 'kitchen') == ''
    cards.add_debt(inst, 'garden', 'Visible: sees everything')
    text = delta(inst, 'kitchen')
    assert 'New open debts in "Garden" (garden):' in text and '- [4] Visible: sees everything' in text
    assert delta(inst, 'kitchen') == ''


def test_prompt_delta_link_changes_and_notes(inst):
    start(inst, 'kitchen')
    set_link(inst, 'kitchen', 'shed', 'full_history')
    set_link(inst, 'kitchen', 'attic', None)
    note = cards.add_note(inst, 'kitchen', 'attic', 'Attic', 'Mind the stairs')
    text = delta(inst, 'kitchen')
    assert '### "Shed" (shed): this topic now sees everything in it' in text
    assert 'No conclusions yet.' in text
    assert 'This topic no longer sees "Attic" (attic).' in text
    # the session reads the note's stamp as the card holds it, with the time to the second
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', note['date'])
    assert ('New notes for this topic (decide the fate of each one now: {0} inbox N debt, {0} inbox N noted --why '
            '"..." or {0} inbox N obsolete --why "..."):\n- [2] {1} · from "Attic" (attic): Mind the stairs'
            .format(inst.executable, note['date'])) in text
    set_link(inst, 'kitchen', 'shed', 'occasional_reference')
    text = delta(inst, 'kitchen')
    assert 'this topic now occasionally looks into its data. What it is about: Shed.' in text
    assert delta(inst, 'kitchen') == ''


def test_size_limit(inst):
    def fill(card):
        for i in range(120):
            card.add('conclusions', {'t': 'c', 'date': '2026-01-01', 'text': ('conclusion %d ' % i) + 'x' * 900})
        for i in range(80):
            card.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '', 'date': '', 'text': 'y' * 700})
    cards.update_card(inst, 'garden', fill)
    cards.update_card(inst, 'kitchen', fill)
    text = start(inst, 'kitchen')
    assert len(text) <= context.LIMIT
    # the rest is pointed to with the command that shows all of it: of this topic, and of a topic it sees
    assert re.search(r'^- \(\d+ more earlier; all of them: %s read --card\)$' % re.escape(inst.executable), text, re.M)
    assert re.search(r'^- \(\d+ more earlier; all that holds: %s read garden --card\)$' % re.escape(inst.executable),
                     text, re.M)
    assert 'more earlier: in the file' not in text
    assert 'conclusion 119 ' in text and 'conclusion 0 ' not in text
    assert any(line.endswith('…') for line in text.split('\n'))


def test_what_the_size_cut_leaves_out_arrives_later(inst):
    """A text too long even with the tightest caps is cut at the end; what the cut left out (here: link
    sections and the new notes) must arrive with the next messages, not be counted as delivered."""
    rooms = ['room%02d' % i for i in range(60)]

    def add_rooms(st):
        for i, rid in enumerate(rooms):
            st['topics'].append({'id': rid, 'label': 'Room %d' % i, 'name': 'Room %d, what is stored in it and where' % i,
                                 'family': 'indoor', 'x': 100, 'y': 100})
            st['links'].append({'from': 'kitchen', 'to': rid, 'mode': 'occasional_reference'})

    def deltas():
        out = [delta(inst, 'kitchen') for _ in range(6)]
        assert all(len(t) <= context.LIMIT for t in out) and out[-1] == ''
        return [t for t in out if t]
    # the text before a message
    start(inst, 'kitchen')
    MapState(inst).update(add_rooms)
    cards.add_note(inst, 'kitchen', 'garden', 'Garden', 'Water the herbs')
    texts = deltas()
    assert 'cut to fit' in texts[0] and 'Water the herbs' not in texts[0]
    got = '\n'.join(texts)
    assert 'Water the herbs' in got and all('(%s)' % r in got for r in rooms)
    # the text at the start of a new session (no delivery record yet: a resumed one keeps what it was told
    # before, see test_a_resumed_session_keeps_what_it_was_told_of_a_topic_its_start_text_left_out)
    os.remove(context.delivered_path(inst, 'kitchen'))
    first = start(inst, 'kitchen')
    assert 'cut to fit' in first and not all('(%s)' % r in first for r in rooms)
    got = first + '\n'.join(deltas())
    assert all('(%s)' % r in got for r in rooms)


def test_startup_text(inst):
    t = MapState(inst).topics()['garden']
    text = context.startup_text(inst, t)
    assert text.startswith('# This session is about one topic: "Garden" (id garden)\n')
    assert "Answer the owner in the owner's language" in text
    for cmd in ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'keep', 'archive', 'confirm', 'restore',
                'inbox', 'note', 'new'):
        assert '%s %s' % (inst.executable, cmd) in text
    assert '%s conclude "text" --replaces 4,7 (they are archived as replaced)' % inst.executable in text
    assert 'Add --why "one line" to say why (for done: the evidence' in text
    assert 'Requests from the map start with "Konvolut request:"' in text
    assert ('new conclusions in the topics this topic sees, what stopped holding there (archived or replaced '
            'conclusions, closed debts), what the owner changed on this topic\'s own card on the map page (your own '
            'commands are not repeated to you), and new notes for it.') in text
    assert ("{0} read --card shows this topic's card as it is now (what holds, numbered) with what it sees in other "
            "topics; {0} read TOPIC_ID --card shows all that holds now in a topic this one sees.".format(
                inst.executable)) in text
    assert ('When an item stops holding, stop relying on it; if a conclusion of this topic rests on it, check that '
            'conclusion and archive or replace it; tell the owner when work was based on it.') in text
    assert '- Give every new note from another topic its fate as soon as you receive it.' in text
    assert 'The numbers are in square brackets in the card and in the texts Konvolut sends.' in text
    assert 'The earlier conversation of this topic is in the file %s' % os.path.join(inst.history_dir, 'garden.md') in text
    assert 'can be read page by page with %s read [TOPIC_ID]' % inst.executable in text
    assert ('apart from the messages an import copied from it to the start of this session (between Konvolut\'s '
            'opening note and its marker where the imported messages end)') in text
    shed = context.startup_text(inst, MapState(inst).topics()['shed'])
    assert 'This topic has no earlier conversation: it is a new topic.' in shed


def test_hooks_through_the_command_line(home, inst):
    code, out, err = hook(home, 'hook-start', 'kitchen')
    assert code == 0 and out.startswith('# Konvolut: fresh card of topic "Kitchen"') and err == ''
    assert os.path.exists(context.delivered_path(inst, 'kitchen'))
    assert hook(home, 'hook-prompt', 'kitchen') == (0, '', '')
    cards.add_conclusion(inst, 'garden', 'Plant beans')
    code, out, _ = hook(home, 'hook-prompt', 'kitchen')
    assert code == 0 and 'Plant beans' in out
    assert hook(home, 'hook-prompt', 'kitchen') == (0, '', '')


def test_the_prompt_hook_marks_the_owners_message(home, inst):
    before = time.time()
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    assert context.activity_time(inst, 'kitchen', 'prompt') is None       # a session start is not a message
    # a session started by an older version has no Stop hook to end the mark: it leaves none
    cards.add_conclusion(inst, 'garden', 'Plant beans')
    code, out, err = hook(home, 'hook-prompt', 'kitchen')
    assert code == 0 and out.startswith('# Konvolut: new since the previous message\n') and 'Plant beans' in out
    assert context.activity_time(inst, 'kitchen', 'prompt') is None
    cards.add_conclusion(inst, 'garden', 'Plant leeks')
    code, out, err = hook(home, 'hook-prompt', 'kitchen', context.MARK_ARG)
    assert code == 0 and out.startswith('# Konvolut: new since the previous message\n') and 'Plant leeks' in out
    assert 'Plant beans' not in out and err == ''
    assert before <= context.activity_time(inst, 'kitchen', 'prompt') <= time.time()
    assert context.activity_time(inst, 'kitchen', 'stop') is None
    # the mark and the text do not depend on each other
    os.remove(context.activity_path(inst, 'kitchen', 'prompt'))
    os.rmdir(inst.activity_dir)
    open(inst.activity_dir, 'w').close()                  # the mark cannot be written now
    cards.add_conclusion(inst, 'garden', 'Plant peas')
    code, out, _ = hook(home, 'hook-prompt', 'kitchen', context.MARK_ARG)
    assert code == 0 and 'Plant peas' in out
    assert open(inst.hook_log).read().count(' hook-prompt kitchen: ') == 1
    os.remove(inst.activity_dir)
    with open(inst.state_path, 'w') as f:
        f.write('{"topics": [')                           # the text cannot be made now
    assert hook(home, 'hook-prompt', 'kitchen', context.MARK_ARG) == (0, '', '')
    assert context.activity_time(inst, 'kitchen', 'prompt') is not None


def test_a_session_that_starts_or_resumes_is_not_working(home, inst):
    # closed in the middle of an answer, or resumed after Esc: no Stop came, the message mark must go
    def start_with(source, tid='kitchen'):
        assert hook(home, 'hook-prompt', 'kitchen', context.MARK_ARG)[0] == 0
        code, out, err = hook(home, 'hook-start', tid, stdin=json.dumps({'hook_event_name': 'SessionStart',
                                                                         'source': source}))
        assert code == 0 and out.startswith('# Konvolut: fresh card of topic') == (tid == 'kitchen') and err == ''
        return context.activity_time(inst, 'kitchen', 'prompt')
    for source in ('startup', 'resume', 'clear'):
        assert start_with(source) is None
    assert start_with('compact') is not None             # an automatic compaction comes in the middle of a turn
    assert start_with(None) is not None                  # the source cannot be told: the mark stays
    assert start_with('resume', '../activity/kitchen') is not None     # not a topic id: no file is touched
    assert hook(home, 'hook-start', 'kitchen', stdin='{not json')[0] == 0
    assert context.activity_time(inst, 'kitchen', 'prompt') is not None
    assert ' hook-start kitchen: ' not in open(inst.hook_log).read()        # an unreadable input is no error


def test_the_stop_hook_marks_the_end_of_an_answer_and_says_nothing(home, inst):
    # a Stop hook that prints a decision or exits with code 2 would keep the agent working
    before = time.time()
    assert hook(home, 'hook-stop', 'garden') == (0, '', '')
    assert before <= context.activity_time(inst, 'garden', 'stop') <= time.time()
    assert context.activity_time(inst, 'garden', 'prompt') is None
    assert not os.path.exists(context.delivered_path(inst, 'garden'))
    # the id becomes a file name: anything else writes nothing
    for bad in ('../garden', 'Garden', 'a b', ''):
        assert hook(home, 'hook-stop', bad) == (0, '', '')
    assert marks_in(home) == ['run/activity/garden.stop']
    with open(os.path.join(home, 'config.json'), 'w') as f:
        f.write('[')
    assert hook(home, 'hook-stop', 'garden') == (0, '', '')


def marks_in(home):
    """Every time mark file anywhere in the home folder (an id such as "../garden" would leave one outside
    run/activity)."""
    return sorted(os.path.relpath(os.path.join(r, f), home) for r, _, fs in os.walk(home) for f in fs
                  if f.endswith(('.prompt', '.stop', '.ask', '.start')))


def ask_input(event='PreToolUse', tool='AskUserQuestion', transcript='', **extra):
    """A PreToolUse or PermissionRequest hook input as Claude Code 2.1.332 builds it, cut down."""
    v = {'session_id': '00000000-0000-4000-8000-000000000000', 'transcript_path': transcript, 'cwd': '/w',
         'permission_mode': 'bypassPermissions', 'hook_event_name': event, 'tool_name': tool,
         'tool_input': {'questions': [{'question': 'Clay or sand?'}]}}
    if event == 'PreToolUse':
        v['tool_use_id'] = 'toolu_01QMMky3xAdZgBqJZGgUziFW'
    else:
        v['permission_suggestions'] = []
    v.update(extra)
    return json.dumps(v)


def test_the_ask_hook_marks_a_question_and_says_nothing(home, inst, tmp_path):
    # any output could refuse or change the call (PreToolUse) or answer the dialog (PermissionRequest)
    transcript = tmp_path / 's.jsonl'
    transcript.write_text('{"type":"user"}\n' * 3)
    before = time.time()
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input(transcript=str(transcript))) == (0, '', '')
    ask = context.activity_mark(inst, 'garden', 'ask')
    assert before <= ask.pop('time') <= time.time()
    assert ask == {'tool_use_id': 'toolu_01QMMky3xAdZgBqJZGgUziFW', 'tool_name': 'AskUserQuestion', 'subagent': False,
                   'offset': transcript.stat().st_size, 'session': '00000000-0000-4000-8000-000000000000'}
    assert context.activity_time(inst, 'garden', 'prompt') is None
    assert not os.path.exists(context.delivered_path(inst, 'garden'))
    # the same question's permission dialog comes next, without the id: the mark stays as it was
    first = open(context.activity_path(inst, 'garden', 'ask')).read()
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input('PermissionRequest')) == (0, '', '')
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input('PermissionRequest', 'ExitPlanMode')) == (0, '', '')
    assert open(context.activity_path(inst, 'garden', 'ask')).read() == first
    # a permission dialog of another tool, of the agent or of a subagent
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input('PermissionRequest', 'Bash')) == (0, '', '')
    ask = context.activity_mark(inst, 'garden', 'ask')
    assert (ask['tool_use_id'], ask['tool_name'], ask['subagent'], ask['offset']) == (None, 'Bash', False, None)
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input('PermissionRequest', 'Bash', agent_id='a1b2c3')) == \
        (0, '', '')
    assert context.activity_mark(inst, 'garden', 'ask')['subagent'] is True
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input('PermissionRequest', 'Bash', session_id='served:x')) == \
        (0, '', '')
    assert context.activity_mark(inst, 'garden', 'ask')['session'] is None     # not an id of a session file
    # an id that is not a topic id, or an input that cannot be read, writes nothing
    for bad in ('../garden', 'Garden', ''):
        assert hook(home, 'hook-ask', bad, stdin=ask_input()) == (0, '', '')
    for broken in ('{not json', '', '[1, 2]'):
        assert hook(home, 'hook-ask', 'shed', stdin=broken) == (0, '', '')
    assert marks_in(home) == ['run/activity/garden.ask']
    assert not os.path.exists(inst.hook_log)
    with open(os.path.join(home, 'config.json'), 'w') as f:
        f.write('[')
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input()) == (0, '', '')


def test_the_start_hook_records_the_process_start(home, inst, tmp_path):
    transcript = tmp_path / 's.jsonl'
    transcript.write_text('{"type":"user"}\n' * 5)

    def start_with(source, **extra):
        stdin = json.dumps(dict({'hook_event_name': 'SessionStart', 'source': source,
                                 'transcript_path': str(transcript),
                                 'session_id': '00000000-0000-4000-8000-000000000000'}, **extra))
        assert hook(home, 'hook-start', 'garden', stdin=stdin)[0] == 0
        return context.activity_mark(inst, 'garden', 'start'), context.activity_mark(inst, 'garden', 'ask')
    for source in ('startup', 'resume', 'clear'):
        assert hook(home, 'hook-ask', 'garden', stdin=ask_input())[0] == 0
        before = time.time()
        start, ask = start_with(source)
        assert ask is None                                   # the question of the previous process is gone
        assert before <= start['time'] <= time.time() and start['offset'] == transcript.stat().st_size
        assert start['session'] == '00000000-0000-4000-8000-000000000000'
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input())[0] == 0
    start, ask = start_with('compact')                       # in the middle of a turn: tasks and questions stay
    assert ask is not None and start['time'] < ask['time']
    start, _ = start_with('startup', transcript_path=str(tmp_path / 'not-yet.jsonl'))
    assert start['offset'] == 0                              # a new session has no file yet
    # after /clear Claude Code goes on in a new file under a new id: the mark names it
    start, _ = start_with('clear', session_id='11111111-2222-4333-8444-555555555555')
    assert start['session'] == '11111111-2222-4333-8444-555555555555'
    start, _ = start_with('resume', session_id='../../etc/passwd')
    assert start['session'] is None


def test_a_fork_moves_the_start_mark_and_a_spare_changes_nothing(home, inst, tmp_path):
    # /bg sends the conversation to a background session: a process of the background service goes on with it in a
    # new file under a new id (SessionStart "fork"), and the service starts a spare process, with the same hooks,
    # for the next one: a new, empty session under an id of its own ("startup"), which holds no conversation of the
    # topic. (The map starts a topic's new session under the topic's own id.)
    own = '00000000-0000-4000-8000-000000000000'          # garden's session in the test map
    old, new = tmp_path / 'old.jsonl', tmp_path / 'new.jsonl'
    old.write_text('{"type":"user"}\n' * 5)
    new.write_text('{"type":"user"}\n' * 9)
    delivered = context.delivered_path(inst, 'garden')

    def start_with(source, path, sid):
        stdin = json.dumps({'hook_event_name': 'SessionStart', 'source': source, 'transcript_path': str(path),
                            'session_id': sid})
        return hook(home, 'hook-start', 'garden', stdin=stdin)

    def marks():    # a mark or the delivery record written again, even the same, has a new time or a new file
        return [context.activity_mark(inst, 'garden', k) for k in ('start', 'ask')] + \
            [context.activity_time(inst, 'garden', 'prompt'), open(delivered).read(), os.stat(delivered).st_ino]

    assert start_with('resume', old, own)[0] == 0
    assert hook(home, 'hook-prompt', 'garden', context.MARK_ARG)[0] == 0
    assert hook(home, 'hook-ask', 'garden', stdin=ask_input())[0] == 0
    before = marks()
    # the spare: no output, no mark, nothing counted as delivered to the topic's session
    assert start_with('startup', tmp_path / 'spare.jsonl', '00000000-0000-4000-8000-000000000002') == (0, '', '')
    assert marks() == before
    # the fork: the start mark names the new file, read from its size then; the turn's message and question stay
    t0 = time.time()
    code, out, _ = start_with('fork', new, '00000000-0000-4000-8000-000000000003')
    assert code == 0 and out.startswith('# Konvolut: fresh card of topic')
    start = context.activity_mark(inst, 'garden', 'start')
    assert start['session'] == '00000000-0000-4000-8000-000000000003' and start['offset'] == new.stat().st_size
    assert t0 <= start['time'] <= time.time()
    assert context.activity_mark(inst, 'garden', 'ask') == before[1]
    assert context.activity_time(inst, 'garden', 'prompt') == before[2]
    # a session cleared or resumed under another id is the topic's: it goes on in a new file
    start_with('clear', new, '00000000-0000-4000-8000-000000000004')
    assert context.activity_mark(inst, 'garden', 'start')['session'] == '00000000-0000-4000-8000-000000000004'
    assert context.activity_time(inst, 'garden', 'prompt') is None
    # a new session under the topic's own id is the topic's (the map started it)
    code, out, _ = start_with('startup', tmp_path / 'fresh.jsonl', own)
    assert out.startswith('# Konvolut: fresh card of topic')
    assert context.activity_mark(inst, 'garden', 'start')['session'] == own
    # and so is one whose map cannot be read: the start is taken as the topic's, as before
    with open(inst.state_path) as f:
        kept = f.read()
    with open(inst.state_path, 'w') as f:
        f.write('{"topics": [')
    start_with('startup', tmp_path / 'other.jsonl', '00000000-0000-4000-8000-000000000005')
    assert context.activity_mark(inst, 'garden', 'start')['session'] == '00000000-0000-4000-8000-000000000005'
    with open(inst.state_path, 'w') as f:
        f.write(kept)


def test_hooks_never_fail(home, inst):
    # unknown topic, broken delivered file, broken card
    assert hook(home, 'hook-prompt', 'pond') == (0, '', '')
    code, out, _ = hook(home, 'hook-start', 'pond')
    assert (code, out) == (0, '')
    os.makedirs(inst.delivered_dir, exist_ok=True)
    with open(context.delivered_path(inst, 'garden'), 'w') as f:
        f.write('{not json')
    assert hook(home, 'hook-prompt', 'garden') == (0, '', '')
    assert json.load(open(context.delivered_path(inst, 'garden')))['links'] == {'kitchen': 'conclusions_only'}
    with open(inst.card_path('attic'), 'wb') as f:
        f.write(b'\xff\xfe\x00garbage\n## Debts\n- [x\n')
    code, out, _ = hook(home, 'hook-start', 'kitchen')
    assert code == 0 and '"Attic" (attic)' in out
    # broken state: no output, a line in the error log, exit code 0
    with open(inst.state_path, 'w') as f:
        f.write('{"topics": [')
    for kind in ('hook-start', 'hook-prompt'):
        assert hook(home, kind, 'kitchen') == (0, '', '')
    assert open(inst.hook_log).read().count(' kitchen: ') == 2
    # broken settings: still no output and exit code 0
    with open(os.path.join(home, 'config.json'), 'w') as f:
        f.write('[')
    assert hook(home, 'hook-start', 'kitchen') == (0, '', '')


def test_session_start_shows_what_holds_and_what_is_undecided(inst):
    exe = inst.executable
    cards.set_conclusion_state(inst, 'garden', 'archived', 'check', 'the south side is shaded now', num=1)
    cards.add_note(inst, 'kitchen', 'attic', 'Attic', 'Mind the stairs')
    cards.set_note_fate(inst, 'kitchen', 'noted', 'session', 'done', num=1)
    # the topic's own conclusions that hold, with their numbers; an archived one is not mentioned
    lines = start(inst, 'garden').split('\n')
    i = lines.index('## Conclusions of this topic (the number in brackets is for %s archive N --why "..."; a new '
                    'conclusion that replaces some names them: %s conclude "text" --replaces N,M)' % (exe, exe))
    assert lines[i + 1:i + 3] == ['- [2] 2026-03-04 · The soil is clay: add sand.', '']
    assert '## Open debts of this topic (the number in brackets is for the done, drop, defer and reopen commands; ' \
        'add --why "one line" to say why)' in lines
    assert 'south side' not in '\n'.join(lines)
    # another topic's conclusions: only those that hold, without numbers; only the undecided notes, numbered,
    # with what to do with them
    lines = start(inst, 'kitchen').split('\n')
    i = lines.index('### "Garden" (garden): this topic sees everything in it')
    assert lines[i + 1:i + 4] == ['Conclusions:', '- 2026-03-04 · The soil is clay: add sand.', 'Open debts:']
    i = lines.index('## Undecided notes for this topic from other topics (decide the fate of each one now: {0} inbox N '
                    'debt, {0} inbox N noted --why "what you did with it" or {0} inbox N obsolete --why "the '
                    'reason")'.format(exe))
    assert lines[i + 1] == '- [2] %s · from "Attic" (attic): Mind the stairs' % cards.load_card(
        inst, 'kitchen').items('inbox')[1]['date']
    assert 'Herbs could grow' not in '\n'.join(lines)
    cards.set_note_fate(inst, 'kitchen', 'obsolete', 'owner', num=2)
    assert '## Undecided notes' not in start(inst, 'kitchen')


def test_the_numbers_a_session_is_shown_are_in_the_card(inst):
    # a card from before items had numbers gets them written before a session sees them
    start(inst, 'kitchen')
    text = open(inst.card_path('kitchen'), encoding='utf-8').read()
    assert '- [1] 2026-03-02 · The oven stays by the window.' in text.split('\n')
    assert '- [1] 2026-03-05 · new · from garden "Garden" · Herbs could grow on the kitchen sill.' in text.split('\n')
    # another topic's card is only read: its conclusions are shown without numbers
    assert '- 2026-03-01 · Beds go to the south side.' in open(inst.card_path('garden'), encoding='utf-8').read()
    with open(inst.card_path('kitchen'), 'a', encoding='utf-8') as f:
        f.write('- Added by hand.\n')
    cards.add_note(inst, 'kitchen', 'attic', 'Attic', 'Mind the stairs')
    with open(inst.card_path('kitchen'), 'a', encoding='utf-8') as f:
        f.write('- Added by hand too.\n')
    text = delta(inst, 'kitchen')
    stamp = cards.load_card(inst, 'kitchen').numbered('inbox', 3)['date']
    assert text.endswith('- [2] from "?" (?): Added by hand.\n- [3] %s · from "Attic" (attic): Mind the stairs\n'
                         '- [4] from "?" (?): Added by hand too.\n' % stamp)
    assert '- [4] new · Added by hand too.' in open(inst.card_path('kitchen'), encoding='utf-8').read().split('\n')


def test_prompt_delta_never_sends_an_archived_conclusion(inst):
    start(inst, 'kitchen')
    c1 = cards.load_card(inst, 'garden').items('conclusions')[0]
    it = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'the south side is shaded now', key=c1['key'])
    # the session received it: it is told once that it no longer holds, with who and why, never as a conclusion
    text = delta(inst, 'kitchen')
    assert text == ('# Konvolut: new since the previous message\n\nNo longer holds in "Garden" (garden): stop relying '
                    'on these, and check anything of this topic that rests on them:\n- 2026-03-01 · Beds go to the '
                    'south side. (archived %s by owner: the south side is shaded now)\n' % it['at'])
    assert delta(inst, 'kitchen') == ''
    assert c1['key'] not in json.load(open(context.delivered_path(inst, 'kitchen')))['c']['garden']
    # a conclusion archived before the session saw it is never sent; a check that confirms one sends nothing
    new = cards.add_conclusion(inst, 'garden', 'Beds go north.')
    cards.set_conclusion_state(inst, 'garden', 'archived', 'session', 'wrong', num=new['num'])
    cards.confirm_conclusion(inst, 'garden', 2, 'still clay')
    assert delta(inst, 'kitchen') == ''
    # restored: it holds again, so it is sent again, without its number
    cards.set_conclusion_state(inst, 'garden', 'active', num=1)
    text = delta(inst, 'kitchen')
    assert 'New conclusions in "Garden" (garden):\n- 2026-03-01 · Beds go to the south side.\n' in text
    assert 'Beds go north' not in text and delta(inst, 'kitchen') == ''


def gone_head(label, tid):
    return ('No longer holds in "%s" (%s): stop relying on these, and check anything of this topic that rests on '
            'them:' % (label, tid))


def test_a_session_is_told_once_when_a_conclusion_it_received_is_archived_or_replaced(inst):
    start(inst, 'kitchen')
    # by the owner on the page, and by a check (kitchen sees only conclusions in attic)
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'the south side is shaded now', num=1)
    b = cards.set_conclusion_state(inst, 'attic', 'archived', 'check', 'the attic stays unheated', num=1)
    text = delta(inst, 'kitchen')
    assert ('%s\n- 2026-03-01 · Beds go to the south side. (archived %s by owner: the south side is shaded now)\n'
            % (gone_head('Garden', 'garden'), a['at'])) in text
    assert ('%s\n- 2026-03-03 · Insulate before winter. (archived %s by check: the attic stays unheated)\n'
            % (gone_head('Attic', 'attic'), b['at'])) in text
    assert 'New conclusions' not in text and delta(inst, 'kitchen') == ''
    # replaced by a conclusion that holds: its text is quoted (a session sees another topic's conclusions without
    # numbers), before the new conclusion itself
    new = cards.add_conclusion(inst, 'garden', 'The soil is loam now.', replaces=[2])
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n%s\n- 2026-03-04 · The soil is clay: add sand. (archived %s '
        'by session; replaced by: "The soil is loam now.")\nNew conclusions in "Garden" (garden):\n- %s · The soil '
        'is loam now.\n' % (gone_head('Garden', 'garden'), new['date'], new['date']))
    assert delta(inst, 'kitchen') == ''
    # further words of the reason are kept after the quote
    wool = cards.add_conclusion(inst, 'attic', 'Use wool insulation.')
    cellulose = cards.add_conclusion(inst, 'attic', 'Use cellulose insulation.')
    delta(inst, 'kitchen')
    c = cards.set_conclusion_state(inst, 'attic', 'archived', 'check', 'replaced by [%d]: wool is hard to find'
                                   % cellulose['num'], num=wool['num'])
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n%s\n- %s · Use wool insulation. (archived %s by check; '
        'replaced by: "Use cellulose insulation.": wool is hard to find)\n' % (gone_head('Attic', 'attic'),
                                                                             wool['date'], c['at']))
    # the replacement no longer holds either: the reason is printed as written, and the replacement, which the
    # session never received, is not named at all
    dawn = cards.add_conclusion(inst, 'garden', 'Water at dawn.')
    delta(inst, 'kitchen')
    dusk = cards.add_conclusion(inst, 'garden', 'Water at dusk.', replaces=[dawn['num']])
    cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'too late in the day', num=dusk['num'])
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n%s\n- %s · Water at dawn. (archived %s by session: replaced '
        'by [%d])\n' % (gone_head('Garden', 'garden'), dawn['date'], dusk['date'], dusk['num']))
    assert delta(inst, 'kitchen') == ''


def test_a_session_is_told_once_when_a_debt_it_received_is_closed(inst):
    nums = [cards.add_debt(inst, 'garden', text)['num'] for text in ('Water the beds', 'Fix the fence', 'Oil the gate')]
    assert nums == [4, 5, 6]
    start(inst, 'kitchen')                          # kitchen sees everything in garden: its open debts 1, 4, 5, 6
    cards.set_debt_status(inst, 'garden', 1, 'done', by='session', why='bought at the market')
    cards.set_debt_status(inst, 'garden', 4, 'dropped', by='owner', why='the rain is enough')
    cards.set_debt_status(inst, 'garden', 5, 'deferred', '2099-06-01', by='owner', why='after the harvest')
    cards.set_debt_status(inst, 'garden', 6, 'done')                # no tail: who and why are not known
    assert delta(inst, 'kitchen') == ('# Konvolut: new since the previous message\n\n'
                                      'No longer open in "Garden" (garden):\n'
                                      '- [1] Buy seeds for carrots. (done, by session: bought at the market)\n'
                                      '- [4] Water the beds (dropped, by owner: the rain is enough)\n'
                                      '- [5] Fix the fence (deferred until 2099-06-01, by owner: after the harvest)\n'
                                      '- [6] Oil the gate (done)\n')
    assert delta(inst, 'kitchen') == ''
    # a link changed from "everything" to "only conclusions" names no debt as closed
    cards.add_debt(inst, 'garden', 'Paint the gate')
    assert '- [7] Paint the gate' in delta(inst, 'kitchen')
    cards.set_debt_status(inst, 'garden', 7, 'done', by='session', why='painted')
    set_link(inst, 'kitchen', 'garden', 'conclusions_only')
    text = delta(inst, 'kitchen')
    assert '### "Garden" (garden): this topic now sees only conclusions in it' in text
    assert 'No longer' not in text and 'Paint' not in text
    assert delta(inst, 'kitchen') == ''


def test_a_session_is_told_how_many_items_it_received_are_no_longer_on_the_card(inst):
    start(inst, 'kitchen')
    p = inst.card_path('garden')
    text = open(p, encoding='utf-8').read()
    for old, new in (('- 2026-03-01 · Beds go to the south side.\n', ''),
                     ('The soil is clay: add sand.', 'The soil is clay: add a lot of sand.'),
                     ('- [1] open · 2026-03-01 · Buy seeds for carrots.\n', '')):
        assert old in text
        text = text.replace(old, new)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text)
    # a deleted line and a reworded one (its key changed) are counted; the reworded one also arrives as new
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n%s\n- (3 received earlier are no longer on that card: '
        'removed or reworded by hand)\nNew conclusions in "Garden" (garden):\n- 2026-03-04 · The soil is clay: add a '
        'lot of sand.\n' % gone_head('Garden', 'garden'))
    assert delta(inst, 'kitchen') == ''
    # one, after lines that name others
    wool = cards.add_conclusion(inst, 'attic', 'Use wool insulation.')
    delta(inst, 'kitchen')
    a = cards.set_conclusion_state(inst, 'attic', 'archived', 'owner', 'too dear', num=1)
    p = inst.card_path('attic')
    text = open(p, encoding='utf-8').read()
    assert text.count(wool['text']) == 1
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text.replace(wool['text'], 'Use sheep wool insulation.'))
    assert delta(inst, 'kitchen').startswith(
        '# Konvolut: new since the previous message\n\n%s\n- 2026-03-03 · Insulate before winter. (archived %s by '
        'owner: too dear)\n- (1 more received earlier is no longer on that card: removed or reworded by hand)\n'
        % (gone_head('Attic', 'attic'), a['at']))
    assert delta(inst, 'kitchen') == ''


def test_what_stopped_holding_beyond_the_cap_follows_with_the_next_message(inst):
    beds = ['Bed %d gets compost.' % i for i in range(10)]
    for text in beds:
        cards.add_conclusion(inst, 'garden', text)
    start(inst, 'kitchen')
    for c in cards.load_card(inst, 'garden').items('conclusions'):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'the beds moved', num=c['num'])
    texts = [delta(inst, 'kitchen') for _ in range(3)]
    lines = texts[0].split('\n')
    i = lines.index(gone_head('Garden', 'garden'))
    assert [line for line in lines if '(archived ' in line] == lines[i + 1:i + 9]
    assert lines[i + 9] == '- (4 more will follow with the next message)'
    assert 'Beds go to the south side.' in texts[0] and 'Bed 9 gets compost.' in texts[1]
    assert texts[1].count('(archived ') == 4 and 'will follow' not in texts[1] and texts[2] == ''
    # nothing is lost and nothing is told twice; none of them is sent as a conclusion
    both = texts[0] + texts[1]
    for text in ['Beds go to the south side.', 'The soil is clay: add sand.'] + beds:
        assert both.count(text) == 1, text
    assert 'New conclusions' not in both


def seen_rooms(inst, n=60):
    """n invented topics that kitchen sees only the conclusions of, each with one conclusion; their ids."""
    rooms = ['room%02d' % i for i in range(n)]

    def fn(st):
        for i, rid in enumerate(rooms):
            st['topics'].append({'id': rid, 'label': 'Room %02d' % i, 'name': 'Room %02d' % i, 'family': 'indoor',
                                 'x': 100, 'y': 100})
            st['links'].append({'from': 'kitchen', 'to': rid, 'mode': 'conclusions_only'})
    MapState(inst).update(fn)
    for i, rid in enumerate(rooms):     # written directly: making a card that is not there yet waits a second
        with open(inst.card_path(rid), 'w', encoding='utf-8') as f:
            f.write('# Room %02d\n\n## Conclusions\n- [1] 2026-03-06 · Room %02d keeps the winter clothes, '
                    'sorted by size and season.\n' % (i, i))
    return rooms


def drain(inst, tid):
    """The texts before the next messages, until one is empty."""
    out = [delta(inst, tid) for _ in range(8)]
    assert all(len(t) <= context.LIMIT for t in out) and out[-1] == ''
    return [t for t in out if t]


@pytest.fixture
def built(monkeypatch):
    """The lines of the last build of each hook text, by the text, for whole_lines."""
    out, fit = {}, context._fit

    def spy(build, *args):
        last = []
        text, kept = fit(lambda cap: last.append(build(cap)) or last[-1], *args)
        out[text] = last[-1]
        return text, kept
    monkeypatch.setattr(context, '_fit', spy)
    return out


def whole_lines(text, built):
    """The lines of a hook text that are whole. A text cut to fit ends in its last line before the cut and the
    note: that line is whole when it is the whole line of the build (built: the lines of each text's last build),
    also when the cut falls exactly at its end."""
    lines = text.split('\n')[:-1]
    if not lines or not lines[-1].endswith(" shows this topic's card and what it sees in full)"):
        return lines
    head = lines[:-1]
    return head if head[-1] == built[text][len(head) - 1] else head[:-1]


def test_what_stopped_holding_where_the_size_cut_ended_the_text_arrives_later(inst, built):
    beds = ['Bed %d gets compost.' % i for i in range(6)]
    for text in beds:
        cards.add_conclusion(inst, 'garden', text)
    rooms = seen_rooms(inst)
    start(inst, 'kitchen')
    drain(inst, 'kitchen')                          # what the cut left out of the start text
    for tid in ['garden'] + rooms:
        for c in cards.active_conclusions(cards.load_card(inst, tid)):
            cards.set_conclusion_state(inst, tid, 'archived', 'owner', 'moved to the cellar', num=c['num'])
    texts = drain(inst, 'kitchen')
    assert 'cut to fit' in texts[0] and not all('Room %02d keeps' % i in texts[0] for i in range(60))
    got = '\n'.join(line for t in texts for line in whole_lines(t, built))
    for text in ['Beds go to the south side.', 'The soil is clay: add sand.'] + beds + \
            ['Room %02d keeps' % i for i in range(60)]:
        assert got.count(text) == 1, text


def test_what_stopped_holding_where_the_size_cut_ended_a_session_start_arrives_later(inst, built):
    rooms = seen_rooms(inst)
    start(inst, 'kitchen')
    drain(inst, 'kitchen')
    for rid in rooms:
        cards.set_conclusion_state(inst, rid, 'archived', 'owner', 'the clothes moved to the cellar, where it is dry '
                                   'and there is room for all of them', num=1)
    first = start(inst, 'kitchen')                  # resumed: the list of what stopped holding is cut too
    assert 'cut to fit' in first and '## No longer holds since' in first
    assert not all('Room %02d keeps' % i in first for i in range(60))
    got = '\n'.join(line for t in [first] + drain(inst, 'kitchen') for line in whole_lines(t, built))
    for i in range(60):
        assert got.count('Room %02d keeps' % i) == 1, i


def test_a_withdrawal_printed_before_the_size_cut_is_told_once(inst, monkeypatch, built):
    """The cut ends the text inside a topic's section after its withdrawal line: the section's new items
    arrive later, the withdrawal is not named again, and a restore that follows is news."""
    start(inst, 'kitchen')
    for num, text in ((1, '2026-03-01 · Beds go to the south side.'), (2, '2026-03-04 · The soil is clay: add sand.')):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=num)
        beds = [cards.add_conclusion(inst, 'garden', 'Bed %d of %d gets a full barrow of compost every spring.'
                                     % (i, num))['text'] for i in range(4)]
        with monkeypatch.context() as m:
            m.setattr(context, 'LIMIT', 400)
            cut = delta(inst, 'kitchen')
        assert 'cut to fit' in cut and beds[-1] not in cut
        assert [line for line in whole_lines(cut, built) if '(archived ' in line] == [
            '- %s (archived %s by owner: shaded)' % (text, cards.load_card(
                inst, 'garden').numbered('conclusions', num)['at'])]
        if num == 2:
            cards.set_conclusion_state(inst, 'garden', 'active', num=2)     # restored before the next message
        later = delta(inst, 'kitchen')
        assert '(archived ' not in later and all(b in later for b in beds)
        assert (text in later) == (num == 2) and delta(inst, 'kitchen') == ''


def test_a_withdrawal_line_that_ends_where_the_size_cut_falls_is_whole(inst, monkeypatch, built):
    """The cut falls exactly at the end of a withdrawal line: the line is whole, so it is told once and a restore
    before the next message is news. One character earlier it is not whole, and it comes again, whole, with the
    next message. The limit is measured on the text before the cut."""
    start(inst, 'kitchen')
    for num, text, at_end in ((1, '2026-03-01 · Beds go to the south side.', True),
                              (2, '2026-03-04 · The soil is clay: add sand.', False)):
        a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=num)
        beds = [cards.add_conclusion(inst, 'garden', 'Bed %d of %d gets a full barrow of compost every spring.'
                                     % (i, num))['text'] for i in range(4)]
        line = '- %s (archived %s by owner: shaded)' % (text, a['at'])
        full = context.prompt_delta_text(inst, 'kitchen')[0]       # not delivered: only measured
        end = full.index(line + '\n') + len(line) - (0 if at_end else 1)
        with monkeypatch.context() as m:
            m.setattr(context, 'LIMIT', end + 120)                  # the cut falls at LIMIT - 120
            cut = delta(inst, 'kitchen')
        assert 'cut to fit' in cut and cut.split('\n')[-3] == full[:end].split('\n')[-1]
        assert (line in whole_lines(cut, built)) == at_end
        if at_end:
            cards.set_conclusion_state(inst, 'garden', 'active', num=num)       # restored before the next message
        later = delta(inst, 'kitchen')
        assert all(b in later for b in beds) and delta(inst, 'kitchen') == ''
        if at_end:
            assert '(archived ' not in later and 'New conclusions in "Garden" (garden):\n- %s\n' % text in later
        else:
            assert later.count(line + '\n') == 1


def test_a_replacement_quoted_in_a_printed_withdrawal_line_is_told(inst, monkeypatch):
    """The cut ends the text inside the heading of the new conclusions, after a whole withdrawal line that quotes
    the replacement: the session was shown the replacement, so it is not sent again as new, and it is told when
    the replacement stops holding in turn."""
    start(inst, 'kitchen')
    old = 2
    for n, text in enumerate(('The soil is loam now.', 'The soil is sandy loam now.')):
        beds = [cards.add_conclusion(inst, 'garden', 'Bed %d of %d gets a full barrow of compost every spring.'
                                     % (i, n))['text'] for i in range(4)]
        new = cards.add_conclusion(inst, 'garden', text, replaces=[old])
        full = context.prompt_delta_text(inst, 'kitchen')[0]       # not delivered: only measured
        heading = full.index('New conclusions in "Garden" (garden):')
        with monkeypatch.context() as m:
            m.setattr(context, 'LIMIT', heading + len('New conc') + 120)
            cut = delta(inst, 'kitchen')
        lines = cut.split('\n')
        assert lines[-3] == 'New conc' and lines[-4].endswith('; replaced by: "%s")' % text)
        if n == 1:
            a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'too dry', num=new['num'])
        later = delta(inst, 'kitchen')
        assert all(b in later for b in beds) and delta(inst, 'kitchen') == ''
        if n == 0:          # not sent again as a new conclusion
            assert text not in later
        else:               # named when it stops holding
            assert ('%s\n- %s · %s (archived %s by owner: too dry)\n' % (gone_head('Garden', 'garden'), new['date'],
                                                                        text, a['at'])) in later
        old = new['num']


def test_a_resumed_session_keeps_what_it_was_told_of_a_topic_its_start_text_left_out(inst):
    """The size cut ends a resumed (or compacted) session's start text before a topic's section: the topic stays
    as the session was told it before, so a conclusion it received that is archived afterwards is named, and
    what is new there since the previous delivery arrives with the next message."""
    seen_rooms(inst)
    start(inst, 'kitchen')
    drain(inst, 'kitchen')                          # every room's conclusion is delivered
    new = cards.add_conclusion(inst, 'room59', 'Room 59 gets a dehumidifier.')
    first = start(inst, 'kitchen')
    assert 'cut to fit' in first and '"Room 59" (room59)' not in first
    a = cards.set_conclusion_state(inst, 'room59', 'archived', 'owner', 'the clothes moved to the cellar', num=1)
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n%s\n- 2026-03-06 · Room 59 keeps the winter clothes, sorted '
        'by size and season. (archived %s by owner: the clothes moved to the cellar)\nNew conclusions in "Room 59" '
        '(room59):\n- %s · Room 59 gets a dehumidifier.\n' % (gone_head('Room 59', 'room59'), a['at'], new['date']))
    assert delta(inst, 'kitchen') == ''


def test_a_resumed_session_is_told_what_stopped_holding_since_it_was_last_told(inst):
    head = ('## No longer holds since this session was last told: stop relying on these (they may still be in your '
            'memory or in a summary), and check anything of this topic that rests on them')
    assert head not in start(inst, 'kitchen')       # a first start: no record yet, nothing to name
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'the south side is shaded now', num=1)
    cards.set_debt_status(inst, 'garden', 1, 'done', by='session', why='bought at the market')
    lines = start(inst, 'kitchen').split('\n')      # resumed, or compacted
    i = lines.index(head)
    assert lines[i - 2].startswith("Read this topic's own conversation") and lines[i - 1] == ''
    assert lines[i + 1:i + 5] == [
        'In "Garden" (garden):',
        '- 2026-03-01 · Beds go to the south side. (archived %s by owner: the south side is shaded now)' % a['at'],
        '- no longer open: [1] Buy seeds for carrots. (done, by session: bought at the market)', '']
    assert lines[i + 5].startswith('## Conclusions of this topic')
    assert delta(inst, 'kitchen') == '' and head not in start(inst, 'kitchen')     # told once
    # more than the cap: the rest follows with the next message
    beams = ['Beam %d is sound.' % i for i in range(10)]
    for text in beams:
        cards.add_conclusion(inst, 'attic', text)
    delta(inst, 'kitchen')
    for c in cards.active_conclusions(cards.load_card(inst, 'attic')):
        cards.set_conclusion_state(inst, 'attic', 'archived', 'check', 'rot found', num=c['num'])
    text = start(inst, 'kitchen')
    assert text.count('(archived ') == 8 and '- (3 more will follow with the next message)\n\n## Conclusions' in text
    rest = delta(inst, 'kitchen')
    assert gone_head('Attic', 'attic') in rest and rest.count('(archived ') == 3
    assert all((text + rest).count(b) == 1 for b in beams) and delta(inst, 'kitchen') == ''
    # a session of an older version that is resumed: the update lines come first
    cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'clay after all', num=2)
    old_record(inst, 'kitchen')
    text = start(inst, 'kitchen')
    update = '\n'.join(context.update_lines(inst, 'kitchen', {}, start=True))
    assert text.index(update) < text.index(head) < text.index('## Conclusions of this topic')
    assert 'The soil is clay: add sand. (archived ' in text


def test_prompt_delta_lists_only_undecided_notes(inst):
    exe = inst.executable
    start(inst, 'kitchen')
    a = cards.add_note(inst, 'kitchen', 'attic', 'Attic', 'Mind the stairs')
    b = cards.add_note(inst, 'kitchen', 'shed', 'Shed', 'The ladder is in the shed')
    cards.set_note_fate(inst, 'kitchen', 'noted', 'owner', key=b['key'])      # decided before the session saw it
    text = delta(inst, 'kitchen')
    assert text.endswith('New notes for this topic (decide the fate of each one now: {0} inbox N debt, {0} inbox N '
                         'noted --why "..." or {0} inbox N obsolete --why "..."):\n- [2] {1} · from "Attic" (attic): '
                         'Mind the stairs\n'.format(exe, a['date']))
    assert 'ladder' not in text
    assert delta(inst, 'kitchen') == ''             # both count as delivered
    cards.set_note_fate(inst, 'kitchen', 'undecided', key=b['key'])
    cards.set_note_fate(inst, 'kitchen', 'obsolete', 'owner', 'x', num=2)
    # a fate decided later changes no key: no note is sent again as new (the changes are named as the owner's)
    text = delta(inst, 'kitchen')
    assert 'New notes' not in text and 'note [2] from "Attic" was decided: obsolete, by owner: x' in text


def old_record(inst, tid, v=None):
    """The delivery record as a version before the cards had numbers wrote it: no "v"; with v=2, as the version
    before a session was told what stops holding wrote it. Neither has "o"."""
    p = context.delivered_path(inst, tid)
    rec = json.load(open(p))
    del rec['o']
    if v is None:
        del rec['v']
    else:
        rec['v'] = v
    context.save_delivered(inst, tid, rec)


def test_a_running_session_is_told_the_new_commands_once(inst):
    start(inst, 'kitchen')
    assert json.load(open(context.delivered_path(inst, 'kitchen')))['v'] == context.DELIVERED_V
    assert delta(inst, 'kitchen') == ''
    old_record(inst, 'kitchen')
    text = delta(inst, 'kitchen')
    update = '\n'.join(context.update_lines(inst, 'kitchen', {})) + '\n'
    assert text == update and len(update) < 1800
    assert text.startswith('Konvolut update: the cards have new commands (run them as %s COMMAND).\n' % inst.executable)
    card = inst.card_path('kitchen')
    for part in ('conclude "text" --replaces N,M', 'archive N --why', 'confirm N --why', 'restore N', 'keep N --why',
                 'done N and drop N take --why', 'inbox N debt | noted --why', '| obsolete --why',
                 "The numbers of this topic's conclusions, debts and notes are in its card: %s." % card):
        assert part in text
    assert delta(inst, 'kitchen') == ''             # never twice
    # with changes to deliver as well: the update comes first, the changes follow
    old_record(inst, 'kitchen')
    cards.add_conclusion(inst, 'attic', 'Lay new boards')
    text = delta(inst, 'kitchen')
    assert text.startswith(update + '\n# Konvolut: new since the previous message\n') and 'Lay new boards' in text
    assert delta(inst, 'kitchen') == ''
    # a session start sets the version too: no update after it
    old_record(inst, 'kitchen')
    start(inst, 'kitchen')
    assert delta(inst, 'kitchen') == ''


def test_a_running_session_that_compacts_first_is_told_the_new_commands_at_its_start(inst):
    update = '\n'.join(context.update_lines(inst, 'kitchen', {}, start=True))
    text = start(inst, 'kitchen')                   # a new session: no record yet, nothing to update
    assert 'Konvolut update' not in text
    old_record(inst, 'kitchen')                     # a session of an older version compacts before the next message
    text = start(inst, 'kitchen')
    assert text.count(update) == 1 and text.index(update) < text.index('## Conclusions of this topic')
    assert json.load(open(context.delivered_path(inst, 'kitchen')))['v'] == context.DELIVERED_V
    assert delta(inst, 'kitchen') == ''                             # not again with the next message
    assert 'Konvolut update' not in start(inst, 'kitchen')         # nor at the next start


def test_settings_allow_the_card_commands(inst):
    allow = claude.settings_obj(inst, 'kitchen')['permissions']['allow']
    for cmd in ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'keep', 'archive', 'confirm', 'restore', 'inbox',
                'note', 'new'):
        assert 'Bash(%s %s:*)' % (inst.executable, cmd) in allow


# ---------- the topic's own card ----------

OWN_HEAD = "Changed on this topic's own card, not by this session's commands:"


def own_changes(*lines):
    """A text before a message that names only these changes of the own card."""
    return '# Konvolut: new since the previous message\n\n%s\n%s\n' % (OWN_HEAD, '\n'.join(lines))


def test_the_owners_changes_to_the_own_card_are_named_once(inst, monkeypatch):
    """The owner changes the session's own card on the map page (the server calls the card functions with by='owner'):
    each change is named once, with the next message."""
    cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'Herbs need a sunny bed')
    cards.add_note(inst, 'garden', 'attic', 'Attic', 'Seeds keep in the attic')
    start(inst, 'garden')
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=1)
    cards.set_debt_status(inst, 'garden', 1, 'done', by='owner', why='bought')
    cards.add_debt(inst, 'garden', 'Fix the fence')
    cards.add_conclusion(inst, 'garden', 'Mulch in spring.')
    cards.set_note_fate(inst, 'garden', 'noted', 'owner', 'planned', num=1)
    cards.set_note_fate(inst, 'garden', 'debt', 'owner', num=2)
    assert delta(inst, 'garden') == own_changes(
        '- conclusion [1] archived %s by owner: shaded: Beds go to the south side.' % a['at'],
        '- conclusion [3] is on the card (added or restored): Mulch in spring.',
        '- debt [1] is done, by owner: bought: Buy seeds for carrots.',
        '- debt [4] is open (added or reopened): Fix the fence',
        '- debt [5] is open (added or reopened): Seeds keep in the attic (from a note of topic "Attic")',
        '- note [1] from "Kitchen" was decided: noted, by owner: planned',
        '- note [2] from "Attic" was decided: became debt [5], by owner')
    assert delta(inst, 'garden') == ''
    cards.set_conclusion_state(inst, 'garden', 'active', num=1)
    cards.set_debt_status(inst, 'garden', 1, 'open', by='owner', why='the seeds were wrong')
    cards.set_debt_status(inst, 'garden', 4, 'deferred', '2099-06-01', by='owner')
    cards.set_note_fate(inst, 'garden', 'undecided', num=1)
    assert delta(inst, 'garden') == own_changes(
        '- conclusion [1] is on the card (added or restored): Beds go to the south side.',
        '- debt [4] is deferred until 2099-06-01, by owner: Fix the fence',
        '- debt [1] is open (added or reopened, by owner: the seeds were wrong): Buy seeds for carrots.',
        '- note [1] from "Kitchen" is undecided again: Herbs need a sunny bed')
    assert delta(inst, 'garden') == ''
    # deferral dates that have passed
    monkeypatch.setattr(cards, 'today', lambda: datetime.date(2099, 6, 2))
    assert delta(inst, 'garden') == own_changes(
        '- debt [3] is open again: its deferral date 2099-01-01 has passed: Build a greenhouse.',
        '- debt [4] is open again: its deferral date 2099-06-01 has passed: Fix the fence')
    assert delta(inst, 'garden') == ''


def test_a_resumed_session_is_told_what_the_owner_changed_on_its_card(inst):
    """At a resume or a compaction, what left the own card is named with what stopped holding elsewhere; what entered
    is in the fresh lists. A first start names nothing."""
    cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'Herbs need a sunny bed')
    assert 'On this topic' not in start(inst, 'garden')
    a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=1)
    cards.set_debt_status(inst, 'garden', 1, 'dropped', by='owner', why='no carrots this year')
    cards.set_note_fate(inst, 'garden', 'obsolete', 'owner', 'the herbs went to the attic', num=1)
    cards.add_conclusion(inst, 'garden', 'Mulch in spring.')
    cards.set_conclusion_state(inst, 'kitchen', 'archived', 'owner', 'the oven moved', num=1)
    lines = start(inst, 'garden').split('\n')
    i = lines.index("On this topic's own card:")
    assert lines[i - 1].startswith('## No longer holds since this session was last told')
    assert lines[i + 1:i + 5] == [
        '- conclusion [1] archived %s by owner: shaded: Beds go to the south side.' % a['at'],
        '- debt [1] is dropped, by owner: no carrots this year: Buy seeds for carrots.',
        '- note [1] from "Kitchen" was decided: obsolete, by owner: the herbs went to the attic',
        'In "Kitchen" (kitchen):']
    assert '- [3] ' in '\n'.join(lines) and 'Mulch in spring.' not in '\n'.join(lines[i:i + 5])
    assert delta(inst, 'garden') == '' and 'On this topic' not in start(inst, 'garden')


def test_a_session_with_an_older_record_is_told_once_and_then_hears_the_owners_changes(inst):
    """A record of version 2 (or without a version) has no own card's part: the session is told what is new once (a
    record without a version also the commands of the version before), nothing about the own card that time, and
    from then on the owner's changes."""
    exe = inst.executable
    new = context.update_lines(inst, 'kitchen', {'v': 2})
    old = context.update_lines(inst, 'kitchen', {})
    assert old[0].startswith('Konvolut update: the cards have new commands') and old[-len(new):] == new
    assert not any('the cards have new commands' in line for line in new)
    assert ("- `{0} read --card`: this topic's card as it is now with what it sees in other topics; `{0} read TOPIC_ID "
            "--card`: all that holds now in a topic this one sees.".format(exe)) in new
    assert new[-1] == ("- Changes the owner made on this topic's card before now were never reported: run `%s read "
                       "--card` once." % exe)
    assert context.update_lines(inst, 'kitchen', {'v': context.DELIVERED_V}) == []
    for v, lines in ((2, new), (None, old)):
        start(inst, 'kitchen')
        old_record(inst, 'kitchen', v)
        d = cards.add_debt(inst, 'kitchen', 'Paint the walls %s' % v)         # before the record had the own card
        assert delta(inst, 'kitchen') == '\n'.join(lines) + '\n'
        assert delta(inst, 'kitchen') == ''
        cards.set_debt_status(inst, 'kitchen', d['num'], 'dropped', by='owner', why='white is fine')
        assert delta(inst, 'kitchen') == own_changes(
            '- debt [%d] is dropped, by owner: white is fine: Paint the walls %s' % (d['num'], v))
    # at a session start, which shows the fresh card: without the last line
    old_record(inst, 'kitchen', 2)
    cards.set_conclusion_state(inst, 'kitchen', 'archived', 'owner', 'the oven moved', num=1)
    text = start(inst, 'kitchen')
    assert '\n'.join(new[:-1]) + '\n\n## Conclusions' in text and new[-1] not in text and 'On this topic' not in text
    assert delta(inst, 'kitchen') == ''


def reword(inst, tid, old, new):
    p = inst.card_path(tid)
    text = open(p, encoding='utf-8').read()
    assert text.count(old) == 1
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text.replace(old, new))


def test_a_debt_reworded_under_its_number_is_named_once_with_how_it_reads_now(inst):
    start(inst, 'kitchen')                          # it sees everything in garden
    start(inst, 'garden')
    reword(inst, 'garden', 'Buy seeds for carrots.', 'Buy seeds for beets.')
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\nNo longer open in "Garden" (garden):\n- [1] was reworded, it '
        'now reads: Buy seeds for beets.\n')
    assert delta(inst, 'garden') == own_changes('- debt [1] was reworded: Buy seeds for beets.')
    assert delta(inst, 'kitchen') == '' and delta(inst, 'garden') == ''
    # a number used again after its line was deleted, at a resume
    reword(inst, 'garden', '2026-03-01 · Buy seeds for beets.', '2026-03-07 · Rake the leaves.')
    text = start(inst, 'kitchen')
    assert 'In "Garden" (garden):\n- [1] was reworded, it now reads: Rake the leaves.\n' in text
    assert 'Open debts:\n- [1] Rake the leaves.\n' in text
    assert "On this topic's own card:\n- debt [1] was reworded: Rake the leaves.\n" in start(inst, 'garden')
    assert delta(inst, 'kitchen') == '' and delta(inst, 'garden') == ''
    # an entry of an older version (the number alone) matches the debt by its number: nothing is named
    entry = context.debt_entry(cards.load_card(inst, 'garden').debt(1))
    for tid, part, sub in (('kitchen', 'd', 'garden'), ('garden', 'o', 'd')):
        rec = json.load(open(context.delivered_path(inst, tid)))
        assert rec[part][sub] == [entry]
        rec[part][sub] = ['d1']
        context.save_delivered(inst, tid, rec)
    assert delta(inst, 'kitchen') == '' and delta(inst, 'garden') == ''
    assert json.load(open(context.delivered_path(inst, 'kitchen')))['d']['garden'] == [entry]


def test_more_reworded_debts_than_the_cap_shows_each_reach_the_session_once(inst):
    """Each reworded debt of a topic it sees reaches the session in one line with how it reads now, over the following
    messages, before a message or at a resume; the record has each present entry at once, and one the cap left out
    keeps its old entry beside it until then."""
    for i in range(11):
        cards.add_debt(inst, 'garden', 'Weed bed %02d.' % i)
    start(inst, 'kitchen')
    for told_first, word in ((delta, 'Twice.'), (start, 'Again.')):
        debts = cards.open_debts(cards.load_card(inst, 'garden'))
        assert len(debts) == 12
        for d in debts:
            reword(inst, 'garden', ' %s\n' % d['text'], ' %s %s\n' % (d['text'], word))
        now = cards.open_debts(cards.load_card(inst, 'garden'))
        first = told_first(inst, 'kitchen')
        assert '\n- (4 more will follow with the next message)\n' in first
        shown = {int(n) for n in re.findall(r'^- \[(\d+)\] was reworded', first, re.M)}
        assert len(shown) == 8
        listed = {int(n) for n in re.findall(r'^- \[(\d+)\] (?!was reworded).* %s$' % re.escape(word), first, re.M)}
        assert len(listed) == (6 if told_first is start else 0)
        rec = json.load(open(context.delivered_path(inst, 'kitchen')))['d']['garden']
        assert sorted(rec) == sorted([context.debt_entry(d) for d in now] +
                                     [context.debt_entry(was) for d, was in zip(now, debts) if d['num'] not in shown])
        texts = [first] + drain(inst, 'kitchen')
        assert len(texts) == 2
        lines = [line for t in texts for line in t.split('\n')]
        for d in now:
            assert lines.count('- [%d] was reworded, it now reads: %s' % (d['num'], d['text'])) == 1, d['text']
            # before a message in no other line; a start text has them in its list of open debts too
            assert told_first is start or sum(d['text'] in line for line in lines) == 1, d['text']
        assert 'New open debts' not in ''.join(texts)
        assert json.load(open(context.delivered_path(inst, 'kitchen')))['d']['garden'] == [context.debt_entry(d)
                                                                                           for d in now]


@pytest.mark.parametrize('then', ['back', 'again', 'closed'])
def test_a_debt_whose_reword_notice_the_cap_held_back_is_named_once_with_what_holds_then(inst, then):
    """Nine debts of a topic the session sees are reworded while it is away. At its resume the cap holds back the
    notice of one, whose new wording the list of open debts shows; then the others are reworded again, and their
    notices fill the cap before the next message once more. The record keeps the wording the session was shown, so
    what the owner does next is named in one line with what holds then: the first wording put back, a third wording,
    or the debt closed."""
    for i in range(8):
        cards.add_debt(inst, 'garden', 'Weed bed %02d.' % i)
    start(inst, 'kitchen')                          # it sees everything in garden
    first = {d['num']: d['text'] for d in cards.open_debts(cards.load_card(inst, 'garden'))}
    assert len(first) == 9
    for text in first.values():
        reword(inst, 'garden', ' %s\n' % text, ' %s Twice.\n' % text)
    text = start(inst, 'kitchen')
    assert '\n- (1 more will follow with the next message)\n' in text
    shown = {int(n) for n in re.findall(r'^- \[(\d+)\] was reworded', text, re.M)}
    held = [d for d in cards.open_debts(cards.load_card(inst, 'garden')) if d['num'] not in shown]
    assert len(shown) == 8 and len(held) == 1
    held = held[0]
    assert 'Open debts:\n' in text and '\n- [%d] %s\n' % (held['num'], held['text']) in text
    for num in shown:
        reword(inst, 'garden', ' %s Twice.\n' % first[num], ' %s Thrice.\n' % first[num])
    text = delta(inst, 'kitchen')
    assert text.count(' was reworded, ') == 8 and '[%d]' % held['num'] not in text
    assert '\n- (1 more will follow with the next message)\n' in text
    if then == 'closed':
        cards.set_debt_status(inst, 'garden', held['num'], 'done', by='owner', why='weeded')
        line = '- [%d] %s (done, by owner: weeded)' % (held['num'], held['text'])
    else:
        now = first[held['num']] if then == 'back' else held['text'] + ' Thrice.'
        reword(inst, 'garden', ' %s\n' % held['text'], ' %s\n' % now)
        line = '- [%d] was reworded, it now reads: %s' % (held['num'], now)
    texts = drain(inst, 'kitchen')
    assert [x for t in texts for x in t.split('\n') if x.startswith('- [%d] ' % held['num'])] == [line]
    assert 'New open debts' not in ''.join(texts)
    assert json.load(open(context.delivered_path(inst, 'kitchen')))['d']['garden'] == [
        context.debt_entry(d) for d in cards.open_debts(cards.load_card(inst, 'garden'))]


def test_the_owners_changes_beyond_the_cap_or_the_size_cut_follow_with_the_next_message(inst, monkeypatch, built):
    beds = ['Bed %d gets compost.' % i for i in range(13)]
    for text in beds:
        cards.add_conclusion(inst, 'garden', text)
    start(inst, 'garden')
    for c in cards.active_conclusions(cards.load_card(inst, 'garden')):
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'the beds moved', num=c['num'])
    texts = drain(inst, 'garden')
    assert len(texts) == 2 and texts[0].count(' archived ') == 10
    assert texts[0].endswith('\n- (5 more will follow with the next message)\n')
    for text in ['Beds go to the south side.', 'The soil is clay: add sand.'] + beds:
        assert (texts[0] + texts[1]).count(': ' + text + '\n') == 1, text
    # a cut before the own card's changes (lines short enough for the caps to change nothing): the record's own card
    # stays as it was, and all of them follow
    cards.set_conclusion_state(inst, 'garden', 'active', num=1)
    cards.set_debt_status(inst, 'garden', 1, 'done', by='owner', why='bought')
    cards.set_conclusion_state(inst, 'kitchen', 'archived', 'owner', 'the oven moved to the corner', num=1)
    before = json.load(open(context.delivered_path(inst, 'garden')))['o']
    full = context.prompt_delta_text(inst, 'garden')[0]         # not delivered: only measured
    with monkeypatch.context() as m:
        m.setattr(context, 'LIMIT', full.index(OWN_HEAD) + 120)
        cut = delta(inst, 'garden')
    assert 'cut to fit' in cut and 'oven' in cut and 'debt [1]' not in cut
    assert json.load(open(context.delivered_path(inst, 'garden')))['o'] == before
    # a cut inside them: the one printed whole is not named again, the others follow
    cards.add_debt(inst, 'garden', 'Water the beds every morning before the sun is high')
    full = context.prompt_delta_text(inst, 'garden')[0]
    with monkeypatch.context() as m:
        m.setattr(context, 'LIMIT', full.index('- debt [1] ') + 120)
        cut = delta(inst, 'garden')
    assert 'cut to fit' in cut
    got = [line for t in [cut] + drain(inst, 'garden') for line in whole_lines(t, built) if line.startswith('- ')]
    assert got == ['- conclusion [1] is on the card (added or restored): Beds go to the south side.',
                   '- debt [1] is done, by owner: bought: Buy seeds for carrots.',
                   '- debt [4] is open (added or reopened): Water the beds every morning before the sun is high']
    # new notes the cut left out are new next time, and never named as decided when the owner decides them first
    cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'the beds moved again', num=1)
    n = cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'Herbs need a sunny bed')
    full = context.prompt_delta_text(inst, 'garden')[0]
    with monkeypatch.context() as m:
        m.setattr(context, 'LIMIT', full.index('New notes for this topic') + 120)
        cut = delta(inst, 'garden')
    assert '- conclusion [1] archived ' in cut and 'Herbs' not in cut
    cards.set_note_fate(inst, 'garden', 'noted', 'owner', key=n['key'])
    assert delta(inst, 'garden') == ''


def test_a_resumed_session_is_told_what_entered_its_card_beyond_the_fresh_lists(inst, monkeypatch, built):
    """At a resume, an item the owner put on the session's own card counts as told only when its line in the fresh
    lists is printed: one the caps or the size cut left out is named with the next message, once."""
    for i in range(20):
        cards.add_debt(inst, 'garden', 'Weed bed %02d.' % i)
    cards.set_debt_status(inst, 'garden', 23, 'done', by='owner', why='weeded')
    start(inst, 'garden')
    # (a) a debt reopened early in the list, and one at its end
    cards.set_debt_status(inst, 'garden', 2, 'open', by='owner', why='measured wrong')
    cards.set_debt_status(inst, 'garden', 23, 'open', by='owner', why='weeds again')
    text = start(inst, 'garden')
    assert '- [23] Weed bed 19.' in text and '- [2] Measure the beds.' not in text
    assert delta(inst, 'garden') == own_changes(
        '- debt [2] is open (added or reopened, by owner: measured wrong): Measure the beds.')
    assert delta(inst, 'garden') == ''
    # (b) conclusions the owner added beyond the cap
    beds = [cards.add_conclusion(inst, 'garden', 'Bed %02d gets compost.' % i) for i in range(12)]
    text = start(inst, 'garden')
    assert beds[2]['text'] in text and beds[1]['text'] not in text
    assert delta(inst, 'garden') == own_changes(
        *['- conclusion [%d] is on the card (added or restored): %s' % (b['num'], b['text']) for b in beds[:2]])
    assert delta(inst, 'garden') == ''
    # (c) the size cut ends the start text before the own debts
    fence = cards.add_debt(inst, 'garden', 'Fix the fence')
    with monkeypatch.context() as m:
        m.setattr(context, 'LIMIT', 300)            # measured on the last build, with the tightest caps; not delivered
        last = '\n'.join(built[context.session_start_text(inst, 'garden')[0]])
        m.setattr(context, 'LIMIT', last.index('## Open debts of this topic') + 120)
        cut = start(inst, 'garden')
    assert 'cut to fit' in cut and 'Fix the fence' not in cut and beds[-1]['text'] in cut
    assert delta(inst, 'garden') == own_changes('- debt [%d] is open (added or reopened): Fix the fence' % fence['num'])
    assert delta(inst, 'garden') == ''


def test_a_resumed_session_whose_notes_the_cut_left_out_keeps_those_it_had(inst, monkeypatch):
    """The size cut ends a session start before its notes: a note the session had received stays known, so the
    owner's decision is named; one that arrived meanwhile is sent as new with the next message."""
    herbs = cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'Herbs need a sunny bed')
    start(inst, 'garden')
    cards.add_note(inst, 'garden', 'attic', 'Attic', 'Seeds keep in the attic')
    full = context.session_start_text(inst, 'garden')[0]
    with monkeypatch.context() as m:
        m.setattr(context, 'LIMIT', full.index('## Undecided notes for this topic') + 120)
        cut = start(inst, 'garden')
    assert 'cut to fit' in cut and 'Herbs' not in cut and 'Seeds keep' not in cut
    cards.set_note_fate(inst, 'garden', 'noted', 'owner', 'planned', key=herbs['key'])
    text = delta(inst, 'garden')
    assert '\n%s\n- note [1] from "Kitchen" was decided: noted, by owner: planned\n' % OWN_HEAD in text
    assert text.endswith(' from "Attic" (attic): Seeds keep in the attic\n') and 'New notes for this topic' in text
    assert delta(inst, 'garden') == ''


@pytest.mark.parametrize('at_start', [False, True])
def test_a_new_note_printed_before_the_size_cut_stays_known(inst, monkeypatch, built, at_start):
    """The size cut ends a text inside its new notes, before a message or in the start text of a session that was away
    when they arrived: a note whose line was printed is known, so it is not sent again and the owner's decision on it
    is named; the others arrive as new with the next message."""
    make, tell = (context.session_start_text, start) if at_start else (context.prompt_delta_text, delta)
    start(inst, 'garden')
    for word, decided in (('basil', True), ('mint', False)):
        notes = [cards.add_note(inst, 'garden', 'kitchen', 'Kitchen', 'Herb %s %d wants a sunny bed out of the wind, '
                                'near the kitchen door.' % (word, i)) for i in range(3)]
        with monkeypatch.context() as m:
            m.setattr(context, 'LIMIT', 300)        # measured on the last build, with the tightest caps; not delivered
            last = '\n'.join(built[make(inst, 'garden')[0]])
            m.setattr(context, 'LIMIT', last.index(notes[0]['text']) + len(notes[0]['text']) + 120)
            cut = tell(inst, 'garden')
        assert 'cut to fit' in cut and notes[0]['text'] in cut and notes[1]['text'] not in cut
        if decided:
            cards.set_note_fate(inst, 'garden', 'obsolete', 'owner', 'the herbs went to the attic', key=notes[0]['key'])
        text = delta(inst, 'garden')
        assert ('\n%s\n- note [%d] from "Kitchen" was decided: obsolete, by owner: the herbs went to the attic\n'
                % (OWN_HEAD, notes[0]['num']) in text) == decided == (OWN_HEAD in text)
        assert notes[0]['text'] not in text and 'New notes for this topic' in text
        assert all(n['text'] in text for n in notes[1:])
        assert delta(inst, 'garden') == ''


def cut_after(inst, monkeypatch, built, make, tell, text):
    """The text `tell` gives and delivers for kitchen when the size cut falls right after the line that ends with
    `text`; the limit is measured on the last build of `make`, with the tightest caps, which is not delivered."""
    with monkeypatch.context() as m:
        m.setattr(context, 'LIMIT', 300)
        last = '\n'.join(built[make(inst, 'kitchen')[0]])
        m.setattr(context, 'LIMIT', last.index(text + '\n') + len(text) + 120)
        return tell(inst, 'kitchen')


@pytest.mark.parametrize('kind', ['c', 'd'])
@pytest.mark.parametrize('archived', [False, True])
def test_a_new_item_of_a_seen_topic_printed_before_the_size_cut_is_known(inst, monkeypatch, built, kind, archived):
    """The size cut ends a text before a message inside a topic's new conclusions (or, under "sees everything", its
    new debts), after one whole line: that item is known, so it is not sent again and is named when it stops
    holding; the others arrive with the next message."""
    start(inst, 'kitchen')                          # it sees everything in garden
    if kind == 'c':
        new = [cards.add_conclusion(inst, 'garden', 'Bed %d gets a full barrow of compost every spring.' % i)
               for i in range(2)]
    else:
        new = [cards.add_debt(inst, 'garden', 'Weed bed %d before the first frost of the year.' % i) for i in range(2)]
    beam = cards.add_conclusion(inst, 'attic', 'The beams are sound, the roof needs no new rafters this year.')
    cut = cut_after(inst, monkeypatch, built, context.prompt_delta_text, delta, new[0]['text'])
    assert 'cut to fit' in cut and new[0]['text'] in cut and new[1]['text'] not in cut
    if archived and kind == 'c':
        a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=new[0]['num'])
        named = '%s\n- %s · %s (archived %s by owner: shaded)\n' % (gone_head('Garden', 'garden'), new[0]['date'],
                                                                   new[0]['text'], a['at'])
    elif archived:
        cards.set_debt_status(inst, 'garden', new[0]['num'], 'done', by='owner', why='weeded')
        named = 'No longer open in "Garden" (garden):\n- [%d] %s (done, by owner: weeded)\n' % (new[0]['num'],
                                                                                           new[0]['text'])
    later = delta(inst, 'kitchen')
    assert new[1]['text'] in later and beam['text'] in later
    assert later.count(new[0]['text']) == archived
    if archived:
        assert named in later
    assert delta(inst, 'kitchen') == ''


@pytest.mark.parametrize('resumed', [False, True])
@pytest.mark.parametrize('archived', [False, True])
def test_a_seen_topics_conclusion_printed_before_the_size_cut_of_a_start_text_is_known(inst, monkeypatch, built,
                                                                                      resumed, archived):
    """The size cut ends a session start text inside the conclusions of a topic it sees, after one whole line, at a
    resume or at a first start: that conclusion is known, so it is not sent again with the next message and is
    named when it stops holding; the one after it arrives with the next message."""
    if resumed:
        start(inst, 'kitchen')
    new = [cards.add_conclusion(inst, 'garden', 'Bed %d gets a full barrow of compost.' % i) for i in range(2)]
    cut = cut_after(inst, monkeypatch, built, context.session_start_text, start, new[0]['text'])
    assert 'cut to fit' in cut and new[0]['text'] in cut and new[1]['text'] not in cut
    if archived:
        a = cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=new[0]['num'])
    later = delta(inst, 'kitchen')
    assert new[1]['text'] in later and later.count(new[0]['text']) == archived
    if archived:
        assert '%s\n- %s · %s (archived %s by owner: shaded)\n' % (gone_head('Garden', 'garden'), new[0]['date'],
                                                                  new[0]['text'], a['at']) in later
    assert delta(inst, 'kitchen') == ''


@pytest.mark.parametrize('at_start', [False, True])
def test_a_reworded_debt_printed_before_the_size_cut_is_not_sent_again_as_new(inst, monkeypatch, built, at_start):
    """The size cut ends a text inside the section of a topic the session sees, right after the line that names one
    of its debts as reworded: that topic goes back to how the record had it, and the printed line puts the debt's
    present wording in, so the next message does not send the debt again as new."""
    make, tell = (context.session_start_text, start) if at_start else (context.prompt_delta_text, delta)
    start(inst, 'kitchen')                          # it sees everything in garden
    now = 'Buy seeds for beets, two rows by the fence.'
    reword(inst, 'garden', 'Buy seeds for carrots.', now)
    beds = [cards.add_conclusion(inst, 'garden', 'Bed %d gets a full barrow of compost every spring.' % i)
            for i in range(3)]
    cut = cut_after(inst, monkeypatch, built, make, tell, now)
    assert 'cut to fit' in cut and cut.count(now) == 1 and '- [1] was reworded, it now reads: %s\n' % now in cut
    later = ''.join(drain(inst, 'kitchen'))
    assert all(b['text'] in later for b in beds) and now not in later


def test_a_debt_with_two_entries_in_the_record_is_named_once_when_it_closes(inst):
    """A reworded debt whose notice the cap held back at a resume has its old entry in the record beside the present
    one. The owner closes it: one line names it, once."""
    for i in range(10):
        cards.add_debt(inst, 'garden', 'Weed bed %02d.' % i)
    start(inst, 'garden')
    for d in cards.open_debts(cards.load_card(inst, 'garden')):
        reword(inst, 'garden', ' %s\n' % d['text'], ' %s Again.\n' % d['text'])
    first = start(inst, 'garden')
    assert '\n- (1 more will follow with the next message)\n' in first
    shown = {int(n) for n in re.findall(r'^- debt \[(\d+)\] was reworded', first, re.M)}
    held = [d for d in cards.open_debts(cards.load_card(inst, 'garden')) if d['num'] not in shown]
    assert len(shown) == 10 and len(held) == 1
    held = held[0]
    rec = json.load(open(context.delivered_path(inst, 'garden')))['o']['d']
    assert len([e for e in rec if context._dkey(e) == held['key']]) == 2
    cards.set_debt_status(inst, 'garden', held['num'], 'done', by='owner', why='weeded')
    assert delta(inst, 'garden') == own_changes('- debt [%d] is done, by owner: weeded: %s' % (held['num'],
                                                                                               held['text']))
    assert delta(inst, 'garden') == ''


def test_a_seen_debt_with_two_entries_in_the_record_is_named_once_when_it_closes(inst):
    """A record holds two entries of one debt of a topic the session sees while the notice that it was reworded waits
    (here an older wording written directly): its closure is one line."""
    start(inst, 'kitchen')                          # it sees everything in garden
    rec = json.load(open(context.delivered_path(inst, 'kitchen')))
    entry = context.debt_entry(cards.load_card(inst, 'garden').debt(1))
    rec['d']['garden'] = [context._dkey(entry) + '~0000', entry]
    context.save_delivered(inst, 'kitchen', rec)
    cards.set_debt_status(inst, 'garden', 1, 'done', by='owner', why='bought')
    assert delta(inst, 'kitchen') == ('# Konvolut: new since the previous message\n\nNo longer open in "Garden" '
                                      '(garden):\n- [1] Buy seeds for carrots. (done, by owner: bought)\n')
    assert delta(inst, 'kitchen') == ''


def test_a_debt_with_two_entries_in_the_record_deleted_by_hand_is_counted_once(inst):
    """A debt with an old and a present entry in the record whose line is deleted by hand is one item in the line that
    counts what is no longer on the card, on the own card and in a topic the session sees."""
    start(inst, 'kitchen')                          # it sees everything in garden
    rec = json.load(open(context.delivered_path(inst, 'kitchen')))
    for part, sub, tid in (('o', 'd', 'kitchen'), ('d', 'garden', 'garden')):
        entry = context.debt_entry(cards.load_card(inst, tid).debt(1))
        rec[part][sub] = [context._dkey(entry) + '~0000', entry]
    context.save_delivered(inst, 'kitchen', rec)
    reword(inst, 'kitchen', '- [1] open · 2026-03-02 · Order a new tap.\n', '')
    reword(inst, 'garden', '- [1] open · 2026-03-01 · Buy seeds for carrots.\n', '')
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n%s\n- (1 received earlier is no longer on that card: removed or '
        'reworded by hand)\n\n%s\n- (1 item is no longer on the card: removed or reworded by hand)\n'
        % (gone_head('Garden', 'garden'), OWN_HEAD))
    assert delta(inst, 'kitchen') == ''


def test_a_resumed_session_is_told_which_topics_it_no_longer_sees(inst, monkeypatch, built):
    """A link removed while the session was away is named in its start text, with what stopped holding, and leaves the
    record then; when the size cut leaves that line out, the next message names it."""
    head = ('## No longer holds since this session was last told: stop relying on these (they may still be in your '
            'memory or in a summary), and check anything of this topic that rests on them')
    start(inst, 'kitchen')
    set_link(inst, 'kitchen', 'attic', None)
    lines = start(inst, 'kitchen').split('\n')
    i = lines.index(head)
    assert lines[i + 1:i + 4] == ['This topic no longer sees "Attic" (attic).', '',
                                  context.OWN_CONCL.format(inst.executable)]
    rec = json.load(open(context.delivered_path(inst, 'kitchen')))
    assert 'attic' not in rec['links'] and 'attic' not in rec['c']
    assert delta(inst, 'kitchen') == '' and head not in start(inst, 'kitchen')        # told once
    set_link(inst, 'kitchen', 'garden', None)
    cut = cut_after(inst, monkeypatch, built, context.session_start_text, start, head)
    assert 'cut to fit' in cut and head in cut and 'no longer sees' not in cut
    assert delta(inst, 'kitchen') == ('# Konvolut: new since the previous message\n\nThis topic no longer sees '
                                      '"Garden" (garden).\n')
    assert delta(inst, 'kitchen') == ''


def test_a_hook_that_cannot_get_the_record_lock_says_nothing_and_changes_nothing(home, inst):
    assert hook(home, 'hook-start', 'kitchen')[0] == 0
    cards.add_conclusion(inst, 'garden', 'Plant beans')
    before = open(context.delivered_path(inst, 'kitchen')).read()
    with context.record_lock(inst):                 # a session command acknowledges a change, say
        assert hook(home, 'hook-prompt', 'kitchen') == (0, '', '')
    assert open(context.delivered_path(inst, 'kitchen')).read() == before
    assert open(inst.hook_log).read().count(' hook-prompt kitchen: ') == 1
    code, out, _ = hook(home, 'hook-prompt', 'kitchen')
    assert code == 0 and 'Plant beans' in out


def test_a_changed_link_says_no_conclusions_yet_only_when_none_holds(inst):
    """A link that changes between "everything" and "only conclusions" for a topic whose conclusions the session has
    already: nothing in place of new conclusions. "No conclusions yet." only when none holds there."""
    exe = inst.executable
    start(inst, 'kitchen')
    set_link(inst, 'kitchen', 'attic', 'full_history')
    assert delta(inst, 'kitchen') == (
        '# Konvolut: new since the previous message\n\n### "Attic" (attic): this topic now sees everything in it\nRead '
        'its current conversation and its helpers: `%s read attic`, `--agents`.\n' % exe)
    set_link(inst, 'kitchen', 'attic', 'conclusions_only')
    assert delta(inst, 'kitchen') == ('# Konvolut: new since the previous message\n\n### "Attic" (attic): this topic '
                                      'now sees only conclusions in it\n')
    cards.set_conclusion_state(inst, 'attic', 'archived', 'owner', 'the attic stays cold', num=1)
    assert 'Insulate before winter.' in delta(inst, 'kitchen')
    set_link(inst, 'kitchen', 'attic', 'full_history')
    assert delta(inst, 'kitchen').endswith('### "Attic" (attic): this topic now sees everything in it\nRead its current '
                                           'conversation and its helpers: `%s read attic`, `--agents`.\nNo conclusions '
                                           'yet.\n' % exe)


def test_the_pointers_to_the_rest_name_the_read_command(home, inst):
    """A list longer than its cap points to the rest with `read --card`, not to a card file (which holds archived,
    closed and decided items too, whatever the link shows), and so does the note of the size cut; the hooks still
    never fail."""
    exe = inst.executable
    start(inst, 'kitchen')
    for i in range(12):
        cards.add_conclusion(inst, 'attic', 'Beam %d is sound.' % i)
        cards.add_note(inst, 'kitchen', 'garden', 'Garden', 'Herb %d wants sun.' % i)
    text = delta(inst, 'kitchen')
    assert '\n- (2 more earlier; all that holds: %s read attic --card)\n- 2026' % exe in text
    assert '\n- (2 more earlier; all of them: %s read --card)\n- [' % exe in text
    assert 'in the file' not in text
    seen_rooms(inst)
    code, out, err = hook(home, 'hook-start', 'kitchen')
    assert (code, err) == (0, '') and out.endswith(
        "\n… (cut to fit; `%s read --card` shows this topic's card and what it sees in full)\n" % exe)



# ---------- the rule itself, on random sequences ----------

WHY = ('shaded', 'too dry', 'the plan changed')
SECTION = {'c': 'conclusions', 'd': 'debts', 'n': 'inbox'}


def hand_edit(inst, tid, line, new=None):
    """The item line `line` of topic tid's card replaced by `new`, or deleted, as by hand."""
    p = inst.card_path(tid)
    lines = open(p, encoding='utf-8').read().split('\n')
    assert lines.count(line) == 1
    lines[lines.index(line):lines.index(line) + 1] = [] if new is None else [new]
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))


def holds(it):
    """An item of a card holds: a conclusion not archived, an open debt, an undecided note."""
    if it['t'] == 'c':
        return it['state'] == 'active'
    return cards.debt_state(it) == 'open' if it['t'] == 'd' else cards.note_fate(it) == 'undecided'


def choices(inst, tid):
    """What a random change of topic tid's card can take: {change: True, or the items it can take}."""
    card = cards.load_card(inst, tid)
    c, d, n = card.items('conclusions'), card.items('debts'), card.items('inbox')
    return {'conclude': True, 'debt': True, 'archive': [x for x in c if holds(x)],
            'restore': [x for x in c if not holds(x)], 'close': [x for x in d if holds(x)],
            'reopen': [x for x in d if not holds(x)], 'reword': d, 'delete': c + d + n,
            'decide': [x for x in n if holds(x)], 'undecide': [x for x in n if x['fate'] in ('noted', 'obsolete')]}


def someone_changes(inst, rng, tid, text, touched):
    """One random change of topic tid's card that is not a command of kitchen's session: in a topic kitchen sees, by
    that topic's owner, session or a check; on kitchen's own card, by the owner on the page or a note from another
    topic; or a line reworded or deleted by hand. touched gets (topic, kind, ident) of each item it changed: topic
    'own' for kitchen's card, ident the item's number, or the text of a conclusion of another topic; and
    (topic, '#', None) after a hand edit."""
    topic = 'own' if tid == 'kitchen' else tid
    can = choices(inst, tid)
    if topic != 'own':
        del can['decide'], can['undecide']
    names = sorted(k for k, v in can.items() if v) + ['note'] * (topic == 'own')
    op = rng.choices(names, [{'archive': 3, 'close': 3, 'conclude': 2, 'debt': 2, 'note': 2}.get(k, 1)
                             for k in names])[0]                # many withdrawals and new items
    x = rng.choice(can[op]) if isinstance(can.get(op), list) else None
    by = 'owner' if topic == 'own' else rng.choice(('owner', 'session', 'check'))
    changed = [x]
    if op == 'conclude':
        old = [rng.choice(can['archive'])] if can['archive'] and rng.random() < 0.3 else []
        changed = old + [cards.add_conclusion(inst, tid, text, replaces=[o['num'] for o in old])]
    elif op in ('debt', 'note'):
        changed = [cards.add_debt(inst, tid, text) if op == 'debt' else
                   cards.add_note(inst, tid, 'garden', 'Garden', text)]
    elif op in ('archive', 'restore'):
        cards.set_conclusion_state(inst, tid, 'archived' if op == 'archive' else 'active', by, rng.choice(WHY),
                                   num=x['num'])
    elif op in ('close', 'reopen'):
        status = rng.choice(('done', 'dropped', 'deferred')) if op == 'close' else 'open'
        cards.set_debt_status(inst, tid, x['num'], status, '2099-06-01', rng.choice((by, '')), rng.choice(WHY))
    elif op in ('decide', 'undecide'):
        fate = rng.choice(('noted', 'obsolete', 'debt')) if op == 'decide' else 'undecided'
        r = cards.set_note_fate(inst, tid, fate, by, rng.choice(WHY), num=x['num'])
        changed += [r[1]] if fate == 'debt' else []
    else:
        hand_edit(inst, tid, x['raw'], x['raw'].replace(x['text'], text) if op == 'reword' else None)
        touched.add((topic, '#', None))
    touched.update((topic, it['t'], it['text'] if it['t'] == 'c' and topic != 'own' else it['num'])
                   for it in changed)


def session_command(inst, rng, text):
    """One random command of kitchen's session on its own card, through the commands' entry point; the (kind,
    number) of each item it changed, which the session knows from its command."""
    can = choices(inst, 'kitchen')
    can = {'conclude': True, 'debt': True, 'archive': can['archive'], 'restore': can['restore'],
           'done': can['close'], 'drop': can['close'], 'defer': can['close'], 'reopen': can['reopen'],
           'inbox': can['decide'] + can['undecide']}
    op = rng.choice(sorted(k for k, v in can.items() if v))
    x = rng.choice(can[op]) if op not in ('conclude', 'debt') else None
    argv, old = [op, text if x is None else str(x['num'])], None
    if op == 'conclude' and can['archive'] and rng.random() < 0.3:
        old = rng.choice(can['archive'])
        argv += ['--replaces', str(old['num'])]
    argv += {'defer': ['2099-06-01'], 'inbox': [rng.choice(('noted', 'obsolete', 'debt'))]}.get(op, [])
    if op in ('archive', 'done', 'drop') or op == 'inbox' and argv[-1] != 'debt':
        argv += ['--why', rng.choice(WHY)]
    said = commands.run_command(inst, argv, {'TOPIC_ID': 'kitchen'})
    assert '\n' not in said, said           # the record noted the change
    nums = [int(v) for v in re.findall(r'\[(\d+)\]', said)]
    if op in ('conclude', 'debt'):
        return [(op[0], nums[0])] + ([('c', old['num'])] if old else [])
    return [('n', x['num'])] + [('d', v) for v in nums[1:]] if op == 'inbox' else [(x['t'], x['num'])]


HEAD_KIND = {'No longer holds in': (None, 'gone'), 'In': (None, 'gone'), 'No longer open in': ('d', 'gone'),
             'New conclusions in': ('c', 'new'), 'New open debts in': ('d', 'new')}


def told_lines(lines, at_start):
    """(topic, kind, line, how) of each item line among the whole lines of a hook text for kitchen: topic 'own' or a
    topic kitchen sees; kind 'c', 'd', 'n', or '#' for a line that counts items no longer on a card; how 'gone' (what
    stopped holding, or changed on the own card), 'new' (a list of new items), 'fresh' (a start text's lists), or
    'pointer' for a list's line that points to the items its cap left out."""
    out, topic, kind, how, seen = [], None, None, None, None
    fresh = 'fresh' if at_start else 'new'
    for line in lines:
        m = re.match(r'(No longer holds in|No longer open in|New conclusions in|New open debts in|In|###) "[^"]*" '
                     r'\((\w+)\)', line)
        if m and m[1] == '###':
            topic, seen = None, m[2]
        elif m:
            topic, (kind, how) = m[2], HEAD_KIND[m[1]]
        elif line in (OWN_HEAD, "On this topic's own card:"):
            topic, kind, how = 'own', None, 'gone'
        elif line in ('Conclusions:', 'Open debts:') and seen:
            topic, kind, how = seen, 'c' if line == 'Conclusions:' else 'd', fresh
        elif line.startswith(('## Conclusions of', '## Open debts of', '## Undecided notes', 'New notes for')):
            topic, kind, how = 'own', 'c' if 'Conclusions' in line else 'd' if 'Open debts' in line else 'n', fresh
        elif not line.startswith('- ') or topic is None:
            topic = None
        elif line.startswith('- ('):
            if 'no longer on' in line:
                out.append((topic, '#', line, how))
            elif ' more earlier; ' in line:
                out.append((topic, kind, line, 'pointer'))
        elif kind is None and topic == 'own':
            out.append((topic, re.match(r'- (conclusion|debt|note) \[', line)[1][0], line, how))
        else:
            out.append((topic, kind or ('d' if line.startswith(('- [', '- no longer open: [')) else 'c'), line, how))
    return out


def what_it_tells(inst, topic, kind, line, how):
    """[(item, what the session now takes it to be, checked)] of an item line: item (topic, kind, number, or the text
    of another topic's conclusion), what: the item's text while it holds, None once it stopped; checked False for a
    replacement quoted in a withdrawal line, which is not a line of its own."""
    if topic != 'own' and kind == 'c':
        body = line[2:].split(' · ', 1)[-1]
        if ' (archived ' not in body:
            return [((topic, 'c', body), body, True)]
        text, rest = body.split(' (archived ', 1)
        return [((topic, 'c', text), None, True)] + [((topic, 'c', q), q, False)
                                                     for q in re.findall(r'; replaced by: "([^"]*)"', rest)]
    if topic == 'own' and how == 'gone':
        m = re.match(r'- \w+ \[(\d+)\] (.*)', line)
        stopped = m[2].startswith(('archived', 'is done', 'is dropped', 'is deferred')) or ' was decided: ' in m[2]
    else:
        m = re.match(r'- (?:no longer open: )?\[(\d+)\]', line)
        stopped = how == 'gone' and 'was reworded' not in line
    if stopped:
        return [((topic, kind, int(m[1])), None, True)]
    card = cards.load_card(inst, 'kitchen' if topic == 'own' else topic)
    return [((topic, kind, int(m[1])), card.numbered(SECTION[kind], int(m[1]))['text'], True)]


def as_now(inst, item, held=True):
    """What an item (see what_it_tells) is on the cards now: its text while it holds, else None. held=False: its text
    while its line is on the card, whatever its state."""
    topic, kind, ident = item
    card = cards.load_card(inst, 'kitchen' if topic == 'own' else topic)
    if topic != 'own' and kind == 'c':
        on = any(c['text'] == ident and (holds(c) or not held) for c in card.items('conclusions'))
        return ident if on else None
    it = card.numbered(SECTION[kind], ident)
    return it['text'] if it is not None and (holds(it) or not held) else None


def holding(inst, topic, kind):
    """The items (see what_it_tells) of a card's list of this kind that hold now."""
    card = cards.load_card(inst, 'kitchen' if topic == 'own' else topic)
    return [(topic, kind, it['text'] if kind == 'c' and topic != 'own' else it['num'])
            for it in card.items(SECTION[kind]) if holds(it)]


def comparable(rec):
    """A delivery record without its list of all incoming notes, lists sorted: a note decided or deleted before the
    session was shown it leaves that list without a word (by design); the undecided ones are compared in "o"."""
    return {'v': rec['v'], 'links': rec['links'], 'o': {k: sorted(v) for k, v in rec['o'].items()},
            **{k: {to: sorted(v) for to, v in rec[k].items() if v} for k in 'cd'}}


def play(inst, rng, built, stats):
    """One random sequence for kitchen's session (see the test below)."""
    known, last, touched, counts, tags = {}, {}, set(), set(), iter(range(1, 10 ** 6))

    def text():
        return 'T%d %s' % (next(tags), rng.choice(('waters the beds', 'fixes the gate', 'moves the oven')))

    def tell(item, what, how):
        if not (how == 'fresh' and known.get(item) == what):
            last[item] = how                # a start text's list does not hide that a debt was reworded before
        known[item] = what

    def hook(at_start):
        nonlocal counts
        before = context.load_delivered(inst, 'kitchen')
        context.LIMIT = 9000                # measured on the text as it would be uncut, not delivered
        full = len((context.session_start_text if at_start else context.prompt_delta_text)(inst, 'kitchen')[0])
        context.LIMIT = 500 + int(rng.random() * max(0, full - 300))      # the caps and the cut fall anywhere in it
        out = start(inst, 'kitchen') if at_start else delta(inst, 'kitchen')
        assert len(out) <= context.LIMIT
        if not out:                         # nothing to tell: the record already held what holds
            st = MapState(inst).load()
            assert comparable(before) == comparable(context.delivered_now(inst, st, 'kitchen', topics_by_id(st)))
        stats['cut'] += 'cut to fit' in out
        stats['follow'] += 'will follow with the next message' in out
        missing, told, now, behind = [], [], set(), []
        for topic, kind, line, how in told_lines(whole_lines(out, built), at_start):
            if how == 'pointer':
                # the items a cap left out of a list that the cut did not end count as told behind its pointer, so a
                # restored one may never be named: the test makes no claim about those it did not show
                behind += holding(inst, topic, kind)
                stats['capped'] += 1
                continue
            if kind == '#':
                # the same count in the same place twice in a row, while no line there was edited by hand
                assert (topic, line) not in counts or (topic, '#', None) in touched, line
                now.add((topic, line))
                stats['count'] += 1
                # it tells each item of that card whose line is gone (a debt whose number is taken again is not gone:
                # it is named as reworded)
                missing += [item for item, what in known.items() if item[0] == topic and what is not None and
                            (as_now(inst, item, held=False) is None if item[1] == 'd'
                             else as_now(inst, item, held=False) != what)]
                continue
            for item, what, checked in what_it_tells(inst, topic, kind, line, how):
                h = 'reworded' if 'was reworded' in line else how
                stats['reworded'] += h == 'reworded'
                # the same news of an item that nothing changed since the session last learned it (a reworded
                # debt is named after a start text listed it while its old wording was not told yet)
                assert not (checked and h != 'fresh' and item in known and known[item] == what and
                            item not in touched and not (h == 'reworded' and last[item] == 'fresh')), line
                told.append((item, what, h))
        for item in missing:                # a line of the same text that names the item says what it is now
            tell(item, None, 'gone')
        for item, what, h in told:
            tell(item, what, h)
        for item in set(behind) - {item for item, _, _ in told}:
            known.pop(item, None)
        counts = now
        touched.clear()
        return out

    for tid in ('garden', 'attic', 'kitchen'):      # more items than the caps show, written directly
        card = cards.load_card(inst, tid)
        for _ in range(rng.randint(2, 6)):
            card.add('conclusions', {'t': 'c', 'date': cards.now_stamp(), 'text': text()})
            card.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '', 'date': cards.now_stamp(),
                               'text': text()})
            if tid == 'kitchen':
                card.add('inbox', {'t': 'n', 'date': cards.now_stamp(), 'status': 'new', 'from': 'attic',
                                   'from_label': 'Attic', 'text': text()})
        with open(inst.card_path(tid), 'w', encoding='utf-8') as f:
            f.write(card.render())
    hook(True)                              # the session starts: no record yet
    for _ in range(8):                      # bursts of changes, mostly on one card, each told by a text
        tid = rng.choice(('garden', 'attic', 'kitchen'))
        for _ in range(rng.randint(1, 10)):
            if rng.random() < 0.2:
                for kind, num in session_command(inst, rng, text()):
                    tell(('own', kind, num), as_now(inst, ('own', kind, num)), 'cmd')
                    touched.discard(('own', kind, num))
            else:
                someone_changes(inst, rng, tid if rng.random() < 0.8 else 'kitchen', text(), touched)
        hook(rng.random() < 0.3)
    quiet = 0
    for n in range(30):                     # no more changes: the texts become empty
        quiet = quiet + 1 if not hook(False) else 0
        if quiet == 2:
            break
    assert quiet == 2
    stats['hooks'] += n
    for item, what in known.items():        # what the session was told last of each item is what holds
        assert as_now(inst, item) == what, item


def test_an_item_counts_as_told_exactly_when_its_whole_line_is_printed(tmp_path, monkeypatch, built):
    """The rule under every list of the hook texts, on random sequences of changes on the invented map: in the topics
    kitchen sees, on its own card by the owner, by hand, and by its session's own commands, with the texts before a
    message and sometimes a start text in between, under a small size limit, so that caps and cuts happen. Then,
    without more changes, the texts become empty within a few messages. Checked: an empty text means the record
    already held what holds (nothing pending, nothing extra); no line tells the session again what it was told and
    nothing changed since (a withdrawal, a change of its own card, a new item, a count of lines deleted by hand); and
    at the end, what the session was told last of each item is what the cards hold."""
    clock = iter(range(10 ** 6))
    monkeypatch.setattr(cards, 'now_stamp', lambda: (datetime.datetime(2026, 12, 1) + datetime.timedelta(
        seconds=next(clock))).strftime('%Y-%m-%d %H:%M:%S'))
    monkeypatch.setattr(cards, 'today', lambda: datetime.date(2026, 12, 1))
    monkeypatch.setattr(cards, 'read_settled', lambda path: open(path, encoding='utf-8').read())   # no editor here
    monkeypatch.setattr(os, 'fsync', lambda fd: None)          # the files are thrown away
    monkeypatch.setattr(context, 'LIMIT', context.LIMIT)
    stats = dict.fromkeys(('cut', 'follow', 'capped', 'count', 'reworded', 'hooks'), 0)
    for seed in range(40):
        home = write_home(str(tmp_path / str(seed)))
        inst = Instance(home, env=clean_env(home))
        inst.executable = 'konvolut'        # the same texts wherever the checkout is
        play(inst, random.Random(seed), built, stats)
    assert all(stats.values()), stats       # the caps and the cuts happened, and so did what is checked
