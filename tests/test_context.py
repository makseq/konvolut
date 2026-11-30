import json
import os
import re
import subprocess
import sys
import time

from konvolut import cards, claude, context
from konvolut.state import MapState

from conftest import EXE, clean_env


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
    text = start(inst, 'kitchen')
    lines = text.split('\n')
    assert lines[0].startswith('# Konvolut: fresh card of topic "Kitchen" (id kitchen) as of ')
    assert '- [1] Order a new tap.' in lines
    assert '- 2026-03-05 · from "Garden" (garden): Herbs could grow on the kitchen sill.' in lines
    # sees everything: conclusions, open debts and the conversation file
    i = lines.index('### "Garden" (garden): this topic sees everything in it. Card: %s' % inst.card_path('garden'))
    assert lines[i + 1:i + 6] == ['Conclusions:', '- 2026-03-01 · Beds go to the south side.',
                                  '- 2026-03-04 · The soil is clay: add sand.', 'Open debts:',
                                  '- [1] Buy seeds for carrots.']
    assert lines[i + 6].startswith('Archive of its conversation from before the map: %s (about ' % os.path.join(inst.history_dir, 'garden.md'))
    # sees only conclusions: no debts
    i = lines.index('### "Attic" (attic): this topic sees only conclusions in it. Card: %s' % inst.card_path('attic'))
    assert lines[i + 1:i + 4] == ['Conclusions:', '- 2026-03-03 · Insulate before winter.', '']
    # occasionally looks in: one line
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
    assert 'read attic' not in text and 'read shed' not in text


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
    assert 'New notes for this topic:\n- %s · from "Attic" (attic): Mind the stairs' % note['date'] in text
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
    assert re.search(r'^- \(\d+ more earlier: in the file %s\)$' % re.escape(inst.card_path('kitchen')), text, re.M)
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
    # the text at the start of a session
    first = start(inst, 'kitchen')
    assert 'cut to fit' in first and not all('(%s)' % r in first for r in rooms)
    got = first + '\n'.join(deltas())
    assert all('(%s)' % r in got for r in rooms)


def test_startup_text(inst):
    t = MapState(inst).topics()['garden']
    text = context.startup_text(inst, t)
    assert text.startswith('# This session is about one topic: "Garden" (id garden)\n')
    assert "Answer the owner in the owner's language" in text
    for cmd in ('conclude', 'debt', 'done', 'drop', 'defer', 'note', 'new'):
        assert '%s %s' % (inst.executable, cmd) in text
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
