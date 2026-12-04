import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import threading

import pytest

from konvolut import cards, context, reader, sessions
from konvolut.errors import KonvolutError
from konvolut.storage import WriteLock

from conftest import EXE, clean_env

GARDEN = '00000000-0000-4000-8000-%012d' % 0
KITCHEN = '00000000-0000-4000-8000-%012d' % 1
SHED = '00000000-0000-4000-8000-%012d' % 3
# Russian text (written with escapes: the repository holds ASCII letters only)
CARROTS_Q = '\u0413\u0434\u0435 \u043b\u0443\u0447\u0448\u0435 \u0441\u0430\u0436\u0430\u0442\u044c \u043c\u043e\u0440\u043a\u043e\u0432\u044c?'   # where is it best to plant carrots?
CARROTS_A = '\u041d\u0430 \u0441\u043e\u043b\u043d\u0435\u0447\u043d\u043e\u0439 \u0433\u0440\u044f\u0434\u043a\u0435.'   # in a sunny bed
FOUR_BEDS = '\u0427\u0435\u0442\u044b\u0440\u0435 \u0433\u0440\u044f\u0434\u043a\u0438'   # four beds
CARROTS_UPPER = '\u041c\u041e\u0420\u041a\u041e\u0412\u042c'   # CARROTS
BED, LINE, END = '\u0433\u0440\u044f\u0434\u043a\u0430', '\u0421\u0442\u0440\u043e\u043a\u0430', '\u041a\u043e\u043d\u0435\u0446'   # bed, line, end
LINE_TEXT = '\u043c\u043e\u0440\u043a\u043e\u0432\u044c, \u0441\u0432\u0451\u043a\u043b\u0430 🥕 \u0438 \u043b\u0443\u043a'   # carrots, beetroot and onion


def write_jsonl(path, records):
    """Records are dicts, or strings written as they are (broken lines)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        for r in records:
            f.write((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + '\n')


def user(text, ts, **extra):
    return dict({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': text}}, **extra)


def said(*blocks, ts='2026-03-01T12:00:30.000Z', **extra):
    content = [{'type': 'text', 'text': b} if isinstance(b, str) else b for b in blocks]
    return dict({'type': 'assistant', 'timestamp': ts, 'message': {'role': 'assistant', 'content': content}}, **extra)


def tool(name, inp, tid='t1'):
    return {'type': 'tool_use', 'id': tid, 'name': name, 'input': inp}


def result(tid='t1', text='tool output, never shown', **extra):
    return dict({'type': 'user', 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': tid, 'content': text}]}}, **extra)


SIDE = {'isSidechain': True}


@pytest.fixture
def garden(inst):
    """Garden's session: an imported turn, a turn with tool calls, a broken line and a side-chain record, a
    summary turn with a queued owner message, a turn in Russian; and four helper files of that session."""
    sdir = inst.session_dir()
    write_jsonl(sessions.session_path(sdir, GARDEN), [
        user('Which seeds did we pick?', '2026-02-01T12:00:00.000Z', konvolutImport={'n': 1}),
        said('Carrots and beans.', ts='2026-02-01T12:00:01.000Z', konvolutImport={'n': 1}),
        user('How deep should the beds be?', '2026-03-01T12:00:00.000Z'),
        said('Let me check.', tool('Read', {'file_path': '/garden/beds.txt'})),
        result(),
        '{"type": "user", "message": {"content": "broken',
        user('side chain prompt', '2026-03-01T12:00:10.000Z', isSidechain=True),
        said('side chain reply', isSidechain=True),
        said('About 30 cm.'),
        {'type': 'api-request', 'timestamp': '2026-03-01T12:00:40.000Z'},
        user('This session is being continued from a previous conversation. The beds are 30 cm deep.',
             '2026-03-02T12:00:00.000Z', isCompactSummary=True),
        {'type': 'attachment', 'timestamp': '2026-03-02T12:05:00.000Z',
         'attachment': {'type': 'queued_command', 'prompt': 'Also check the fence',
                        'timestamp': '2026-03-02T12:05:00.000Z'}},
        said('The fence is fine.', ts='2026-03-02T12:06:00.000Z'),
        user(CARROTS_Q, '2026-03-03T12:00:00.000Z'),
        said(CARROTS_A, ts='2026-03-03T12:00:05.000Z'),
    ])
    sub = os.path.join(sdir, GARDEN, 'subagents')
    # an ordinary helper that gets two messages from the agent that runs it, in the two shapes Claude Code
    # writes: one delivered between its tool calls, one that continues it after it had finished
    write_jsonl(os.path.join(sub, 'agent-a1111aaaa0001.jsonl'), [
        user('Measure the beds and report.', '2026-03-01T12:01:00.000Z', **SIDE),
        {'type': 'data-flow-records', 'records': []},
        said(tool('Bash', {'command': 'ls -la\n  /garden', 'description': 'list the garden'}),
             ts='2026-03-01T12:01:10.000Z', **SIDE),
        result(**SIDE),
        '{"broken',
        said('Intermediate note.', tool('Read', {'file_path': '/garden/beds.txt'}, 't2'),
             ts='2026-03-01T12:01:20.000Z', **SIDE),
        result('t2', **SIDE),
        {'type': 'attachment', 'timestamp': '2026-03-01T12:01:25.000Z', 'isSidechain': True,
         'attachment': {'type': 'queued_command', 'prompt': 'Also count the paths.',
                        'origin': {'kind': 'coordinator'}, 'isMeta': True}},
        said('The beds are 4 m long.', ts='2026-03-01T12:01:30.000Z', **SIDE),
        user('The coordinator sent a message while you were working:\nAnd the width?', '2026-03-01T12:10:00.000Z',
             isMeta=True, origin={'kind': 'coordinator'}, **SIDE),
        said('Width 1 m.', ts='2026-03-01T12:10:05.000Z', **SIDE),
    ])
    with open(os.path.join(sub, 'agent-a1111aaaa0001.meta.json'), 'w', encoding='utf-8') as f:
        json.dump({'agentType': 'general-purpose', 'description': 'Measure the beds', 'toolUseId': 'x'}, f)
    # a helper without meta.json and with a long report
    write_jsonl(os.path.join(sub, 'agent-a1112bbbb0002.jsonl'), [
        user('Find the best soil\nfor carrots.', '2026-03-01T11:00:00.000Z', **SIDE),
        said('Sandy loam.' + ' Mix in compost.' * 60, ts='2026-03-01T11:00:09.000Z', **SIDE),
    ])
    # a workflow helper: the harness preamble, an output schema, a meta.json without description
    wf = os.path.join(sub, 'workflows', 'wf_x')
    write_jsonl(os.path.join(wf, 'agent-b2220cccc0003.jsonl'), [
        user('[Workflow harness — user request] The harness relays the request:\n  Plan the garden',
             '2026-03-02T12:00:00.000Z', **SIDE),
        user('[Workflow harness — computed task] The task text below was computed at runtime. The computed task '
             'text follows:\n  Count the beds.\n    Then report.\n\n  Done.', '2026-03-02T12:00:00.000Z', **SIDE),
        said(tool('Grep', {'pattern': 'bed', 'path': '/garden'}), ts='2026-03-02T12:00:10.000Z', **SIDE),
        result(**SIDE),
        said(tool('StructuredOutput', {'beds': 4, 'note': FOUR_BEDS}, 't3'), ts='2026-03-02T12:00:20.000Z', **SIDE),
        result('t3', 'Structured output provided successfully', **SIDE),
    ])
    with open(os.path.join(wf, 'agent-b2220cccc0003.meta.json'), 'w', encoding='utf-8') as f:
        json.dump({'agentType': 'workflow-subagent', 'workflowPhase': 'Research', 'model': 'opus'}, f)
    write_jsonl(os.path.join(wf, 'journal.jsonl'), [{'type': 'launched'}])
    write_jsonl(sessions.session_path(sdir, KITCHEN), [
        user('Where does the oven go?', '2026-03-01T12:00:00.000Z'), said('By the window.')])
    return inst


def read(inst, *args, topic='kitchen'):
    """As a topic tab runs it ($TOPIC_ID and $KONVOLUT_HOME set), or the owner's shell with topic=None."""
    env = {'KONVOLUT_HOME': inst.home}
    if topic:
        env['TOPIC_ID'] = topic
    return reader.run(inst, list(args), env)


def when(ts):
    return sessions.local_ts(ts)[:16].replace('T', ' ')


def body(page):
    return page.split('\n', 1)[1]


def test_conversation(garden):
    out = read(garden, 'garden')
    lines = out.split('\n')
    assert lines[0] == '# Conversation of topic "Garden" (garden), 4 of 4 turns: page 1 of 1.'
    assert '## Turn 1 · %s · imported from an earlier conversation' % when('2026-02-01T12:00:00Z') in lines
    assert '## Turn 2 · %s' % when('2026-03-01T12:00:00Z') in lines
    assert '**Owner:** How deep should the beds be?\n\n**Answer:** About 30 cm.\n' in out
    assert '**Owner:** ' + CARROTS_Q + '\n\n**Answer:** ' + CARROTS_A + '\n' in out
    for hidden in ('Let me check', 'tool output', 'side chain', 'broken'):
        assert hidden not in out
    assert out.endswith('**Answer:** ' + CARROTS_A + '\n')


def test_a_summary_turn_shows_its_queued_message_and_answer_but_not_the_summary(garden):
    out = read(garden, 'garden', '--turns', '3')
    queued = sessions.QUEUED_MARK % (', ' + sessions.local_ts('2026-03-02T12:05:00Z')[11:16])
    assert ('## Turn 3 · %s\n\n**Owner:** %s\n\n%s Also check the fence\n\n**Answer:** The fence is fine.\n'
            % (when('2026-03-02T12:00:00Z'), reader.SUMMARY_MARK, queued)) in out
    assert '30 cm deep' not in out


def test_turns_since_and_grep(garden):
    out = read(garden, 'garden', '--turns', '2-3')
    assert out.startswith('# Conversation of topic "Garden" (garden), 2 of 4 turns: page 1 of 1.\n')
    assert [l for l in out.split('\n') if l.startswith('## Turn')] == [
        '## Turn 2 · %s' % when('2026-03-01T12:00:00Z'), '## Turn 3 · %s' % when('2026-03-02T12:00:00Z')]
    day = sessions.local_ts('2026-03-02T12:00:00Z')[:10]
    assert [l[:9] for l in read(garden, 'garden', '--since', day).split('\n') if l.startswith('## Turn')] == \
        ['## Turn 3', '## Turn 4']
    # case-insensitive, also in Cyrillic; in the owner's text or in the answer; turn numbers stay
    assert '## Turn 4 ·' in read(garden, 'garden', '--grep', CARROTS_UPPER) and \
        '## Turn 2' not in read(garden, 'garden', '--grep', CARROTS_UPPER)
    assert [l[:9] for l in read(garden, 'garden', '--grep=FENCE').split('\n') if l.startswith('## Turn')] == \
        ['## Turn 3']
    assert read(garden, 'garden', '--grep', 'cm.', '--turns', '1-3').count('## Turn') == 1
    assert read(garden, 'garden', '--grep', 'no such words') == \
        'No turn of the conversation of topic "Garden" (garden) matches (it has 4 turns).\n'
    assert read(garden, 'garden', '--turns', '9').startswith('No turn of the conversation')
    for bad, msg in ((('--turns', 'x'), '--turns takes'), (('--turns', '3-2'), '--turns takes'),
                     (('--turns', '0'), '--turns takes'), (('--since', '2026-3-1'), '--since takes'),
                     (('--since', '2026-02-30'), '--since takes'), (('--since', '2026-99-99'), '--since takes'),
                     (('--page', 'x'), '--page takes a number from 1 to 1'), (('--page', '2'), 'There is 1 page'),
                     (('--turns',), 'Usage'), (('--agents', '--turns', '1'), 'Usage'), (('kitchen',), 'Usage'),
                     (('--colour',), 'Usage')):
        with pytest.raises(KonvolutError, match=msg):
            read(garden, 'garden', *bad)


@pytest.fixture
def shed(inst):
    """Shed's session: one turn far longer than a page, in Cyrillic with emoji, and a line longer than a page."""
    words = ' '.join('%s %d \U0001f331' % (BED, i) for i in range(3000))          # a seedling emoji
    owner = '\n'.join('%s %d: %s' % (LINE, i, LINE_TEXT) for i in range(1500))
    write_jsonl(sessions.session_path(inst.session_dir(), SHED), [
        user(owner, '2026-03-05T12:00:00.000Z'),
        said(words + '\n' + END + ", it's done.", ts='2026-03-05T12:30:00.000Z')])
    return inst, owner, words


def head_of(page):
    return page.split('\n', 1)[0]


def page_count(page):
    return int(re.search(r': page \d+ of (\d+)\.', head_of(page)).group(1))


def test_pages_of_one_oversized_turn(shed, monkeypatch):
    inst, owner, words = shed
    last = read(inst, topic='shed')
    n = page_count(last)
    assert n >= 4
    pages = [read(inst, 'shed', '--page', str(k), topic='shed') for k in range(1, n + 1)]
    assert pages[-1] == last                                    # the default is the last page
    assert all(len(p.encode('utf-8')) <= reader.PAGE_BYTES for p in pages)
    assert max(len(p.encode('utf-8')) for p in pages) > reader.PAGE_BYTES - 200
    # the header gives the exact commands for the previous and the next page
    exe = inst.executable
    assert head_of(pages[1]) == ('# Conversation of topic "Shed" (shed), 1 of 1 turn: page 2 of %d. Previous page: '
                                 '`%s read shed --page 1`. Next page: `%s read shed --page 3`.' % (n, exe, exe))
    assert 'Previous page' not in head_of(pages[0]) and 'Next page' not in head_of(last)
    with pytest.raises(KonvolutError, match='There are %d pages: --page takes a number from 1 to %d.' % (n, n)):
        read(inst, 'shed', '--page', str(n + 1), topic='shed')
    with pytest.raises(KonvolutError, match='--page takes a number'):
        read(inst, 'shed', '--page', '0', topic='shed')
    # nothing lost or repeated: the bodies of the pages join back to the whole text
    monkeypatch.setattr(reader, 'PAGE_BYTES', 10 ** 9)
    whole = body(read(inst, 'shed', topic='shed'))
    assert ''.join(body(p) for p in pages) == whole and words in whole and owner in whole


def test_pages_start_at_the_head_of_a_turn(inst):
    """Turns that fit on a page are not split: every page, the default last one too, starts with a turn."""
    turns = []
    for i in range(40):
        turns += [user('%s %d: %s' % (LINE, i, LINE_TEXT * 40), '2026-03-05T12:%02d:00.000Z' % i),
                  said('%s %d. ' % (END, i) + BED * 300, ts='2026-03-05T12:%02d:30.000Z' % i)]
    write_jsonl(sessions.session_path(inst.session_dir(), SHED), turns)
    n = page_count(read(inst, topic='shed'))
    assert n >= 3
    pages = [read(inst, '--page', str(k), topic='shed') for k in range(1, n + 1)]
    assert all(body(p).startswith('## Turn ') for p in pages)
    assert all(len(p.encode('utf-8')) <= reader.PAGE_BYTES for p in pages)
    assert body(pages[-1]).count('## Turn ') >= 2 or len(body(pages[-1]).encode('utf-8')) > reader.PAGE_BYTES // 3
    whole = reader.conversation(sessions.session_path(inst.session_dir(), SHED), {})[0]
    assert ''.join(body(p) for p in pages) == ''.join(whole)


def test_page_commands_keep_the_filters(shed):
    inst = shed[0]
    day = sessions.local_ts('2026-03-05T12:00:00Z')[:10]
    first = read(inst, '--turns', '1', '--since', day, '--grep', "it's", '--page', '1', topic='shed')
    cmd = head_of(first).split('Next page: `', 1)[1].split('`', 1)[0]
    assert cmd == shlex.join([inst.executable, 'read', 'shed', '--turns', '1', '--since', day, '--grep', "it's",
                              '--page', '2'])
    argv = shlex.split(cmd)
    second = read(inst, *argv[2:], topic='shed')
    assert head_of(second).startswith('# Conversation of topic "Shed" (shed), 1 of 1 turn: page 2 of %d.'
                                      % page_count(first))
    n = page_count(read(inst, topic='shed'))
    whole = ''.join(body(read(inst, '--page', str(k), topic='shed')) for k in range(1, n + 1))
    assert whole.startswith(body(first) + body(second))


def test_agents(garden):
    out = read(garden, 'garden', '--agents')
    lines = out.split('\n')
    assert lines[0] == '# Helpers of the conversation of topic "Garden" (garden), 3 of 3: page 1 of 1.'
    heads = [l for l in lines if l.startswith('## ')]
    assert heads == [
        '## a1112bbbb0002 · %s · helper' % when('2026-03-01T11:00:00Z'),
        '## a1111aaaa0001 · %s–%s · general-purpose'
        % (when('2026-03-01T12:01:00Z'), when('2026-03-01T12:10:05Z')[11:]),
        '## b2220cccc0003 · %s · workflow wf_x, phase Research' % when('2026-03-02T12:00:00Z')]     # within a minute
    i = lines.index(heads[1])
    assert lines[i + 1:i + 4] == ['Description: Measure the beds', 'Tool calls: 2', 'Report: Width 1 m.']
    i = lines.index(heads[0])
    assert lines[i + 1:i + 3] == ['Description: Find the best soil', 'Tool calls: 0']
    assert lines[i + 3].startswith('Report: Sandy loam. Mix in compost.') and lines[i + 3].endswith('…')
    assert len(lines[i + 3]) == len('Report: ') + reader.REPORT_CHARS
    i = lines.index(heads[2])
    assert lines[i + 1:i + 4] == ['Description: Count the beds.', 'Tool calls: 2',
                                  'Report: { "beds": 4, "note": "' + FOUR_BEDS + '" }']
    assert 'journal' not in out
    got = read(garden, 'garden', '--agents', '--grep', 'SOIL')
    assert got.split('\n')[0].endswith('1 of 3: page 1 of 1.') and '## a1112bbbb0002' in got and '## a1111' not in got
    assert read(garden, 'garden', '--agents', '--grep', FOUR_BEDS.upper()).count('\n## ') == 1      # in the report
    assert read(garden, 'garden', '--agents', '--grep', 'nothing') == 'No helper of topic "Garden" (garden) matches.\n'
    assert read(garden, 'kitchen', '--agents') == 'The conversation of topic "Kitchen" (kitchen) has no helpers.\n'


def test_one_agent_by_prefix(garden):
    out = read(garden, 'garden', '--agent', 'a1111')
    assert out.split('\n', 1)[0] == ('# Helper a1111aaaa0001 of the conversation of topic "Garden" (garden): '
                                     'page 1 of 1.')
    assert body(out) == (
        'general-purpose · Measure the beds · %s–%s · 2 tool calls\n\n'
        '## Task\n\nMeasure the beds and report.\n\n'
        '## Steps\n\n'
        '→ Bash: ls -la /garden\n\n'
        'Intermediate note.\n\n'
        '→ Read: /garden/beds.txt\n\n'
        '**Message (%s):** Also count the paths.\n\n'
        'The beds are 4 m long.\n\n'
        '**Message (%s):** The coordinator sent a message while you were working:\nAnd the width?\n\n'
        'Width 1 m.\n\n'
        '## Report\n\nWidth 1 m.\n'
        % (when('2026-03-01T12:01:00Z'), when('2026-03-01T12:10:05Z')[11:], when('2026-03-01T12:01:25Z'),
           when('2026-03-01T12:10:00Z')))
    assert read(garden, 'garden', '--agent', 'a1111aaaa0001') == out
    # a workflow helper: only the computed task, de-indented; the StructuredOutput input is the report
    wf = body(read(garden, 'garden', '--agent', 'b222'))
    assert wf.startswith('workflow wf_x, phase Research · Count the beds. · ')
    assert '## Task\n\nCount the beds.\n  Then report.\n\nDone.\n\n## Steps\n\n→ Grep: bed\n→ StructuredOutput: ' \
        '{"beds":4,"note":"' + FOUR_BEDS + '"}\n\n## Report\n\n{\n "beds": 4,\n "note": "' + FOUR_BEDS + '"\n}\n' in wf
    assert 'harness' not in wf and 'Plan the garden' not in wf
    # --grep keeps the matching steps
    got = body(read(garden, 'garden', '--agent', 'a1111', '--grep', 'read:'))
    assert '## Steps\n\n→ Read: /garden/beds.txt\n\n## Report\n\nWidth 1 m.\n' in got and 'Bash' not in got
    assert '## Steps\n\n(no step matches)\n' in read(garden, 'garden', '--agent', 'a1111', '--grep', 'zzz')


def test_helper_messages_in_real_shapes(tmp_path):
    """Messages from the agent that runs a helper, or from another session, are steps; other meta records are not."""
    path = str(tmp_path / 'agent-a5555.jsonl')
    write_jsonl(path, [
        user('Fix the gate.', '2026-03-01T12:00:00.000Z', **SIDE),
        said(tool('Read', {'file_path': '/gate'}), ts='2026-03-01T12:00:10.000Z', **SIDE),
        result(**SIDE),
        user('[Image: source: /tmp/x.png]', '2026-03-01T12:00:11.000Z', isMeta=True, **SIDE),
        {'type': 'attachment', 'timestamp': '2026-03-01T12:00:12.000Z', 'isSidechain': True,
         'attachment': {'type': 'queued_command', 'prompt': 'Use the blue paint.',
                        'origin': {'kind': 'coordinator'}, 'isMeta': True}},
        {'type': 'attachment', 'timestamp': '2026-03-01T12:00:13.000Z', 'isSidechain': True,
         'attachment': {'type': 'queued_command', 'prompt': '<task-notification>done</task-notification>',
                        'origin': {'kind': 'task-notification'}, 'commandMode': 'task-notification'}},
        said('Painted blue.', ts='2026-03-01T12:00:20.000Z', **SIDE),
        user('[SYSTEM NOTIFICATION - NOT USER INPUT] a background task finished', '2026-03-01T12:00:21.000Z',
             isMeta=True, origin={'kind': 'task-notification'}, **SIDE),
        user('Another Claude session sent a message while you were working:\nThe hinge is loose.',
             '2026-03-01T12:00:30.000Z', isMeta=True, origin={'kind': 'peer'}, **SIDE),
        said('Hinge fixed.', ts='2026-03-01T12:00:40.000Z', **SIDE),
    ])
    d = sessions.read_helper(path)
    assert d['steps'] == [
        ('tool', sessions.local_ts('2026-03-01T12:00:10.000Z'), '→ Read: /gate'),
        ('message', sessions.local_ts('2026-03-01T12:00:12.000Z'), 'Use the blue paint.'),
        ('text', sessions.local_ts('2026-03-01T12:00:20.000Z'), 'Painted blue.'),
        ('message', sessions.local_ts('2026-03-01T12:00:30.000Z'),
         'Another Claude session sent a message while you were working:\nThe hinge is loose.'),
        ('text', sessions.local_ts('2026-03-01T12:00:40.000Z'), 'Hinge fixed.')]
    assert d['report'] == 'Hinge fixed.' and d['task'] == 'Fix the gate.'


def test_helper_ids(garden):
    with pytest.raises(KonvolutError, match='2 helpers of topic "Garden" \\(garden\\) start with a111: '
                                            'a1111aaaa0001, a1112bbbb0002. Give more characters.'):
        read(garden, 'garden', '--agent', 'a111')
    with pytest.raises(KonvolutError, match='at least its first 4 characters'):
        read(garden, 'garden', '--agent', 'a1')
    with pytest.raises(KonvolutError, match='has no helper zzzz; --agents lists its helpers'):
        read(garden, 'garden', '--agent', 'zzzz')
    with pytest.raises(KonvolutError, match='Usage'):
        read(garden, 'garden', '--agents', '--agent', 'a1111')


def test_tool_lines():
    assert sessions.tool_line('Bash', {'description': 'd', 'command': 'a\n b'}) == '→ Bash: a b'
    assert sessions.tool_line('Agent', {'subagent_type': 'x', 'description': 'Find it', 'prompt': 'long'}) == \
        '→ Agent: Find it'
    assert sessions.tool_line('TaskList', {}) == '→ TaskList'
    assert sessions.tool_line('Edit', {'old': 1}) == '→ Edit: {"old":1}'
    long = sessions.tool_line('Write', {'file_path': 'x' * 500})
    assert len(long) == sessions.TOOL_LINE and long.endswith('…')


def test_access_rule(garden):
    assert read(garden, topic='kitchen').startswith('# Conversation of topic "Kitchen" (kitchen), 1 of 1 turn')
    assert read(garden, 'kitchen').startswith('# Conversation of topic "Kitchen"')        # its own topic
    assert read(garden, 'garden').startswith('# Conversation of topic "Garden"')          # sees everything
    with pytest.raises(KonvolutError, match='^Topic "Attic" \\(attic\\) cannot be read from here: the link from '
                                            '"Kitchen" \\(kitchen\\) to it is "sees only conclusions"; only this '
                                            'topic, the topics it sees everything in, and a topic the owner\'s latest '
                                            'message refers to with #attic:all can be read.$'):
        read(garden, 'attic')
    with pytest.raises(KonvolutError, match='is "occasionally looks into the data"'):
        read(garden, 'shed', '--agents')
    with pytest.raises(KonvolutError, match='"Garden" \\(garden\\) has no link to it'):
        read(garden, 'attic', topic='garden')
    with pytest.raises(KonvolutError, match='"Garden" \\(garden\\) to it is "sees only conclusions"'):
        read(garden, 'kitchen', topic='garden')
    # the owner's shell, without TOPIC_ID, reads every topic
    assert read(garden, 'garden', topic=None).startswith('# Conversation of topic "Garden"')
    with pytest.raises(KonvolutError, match='^Topic "Attic" \\(attic\\) has no conversation of its own yet.$'):
        read(garden, 'attic', topic=None)
    with pytest.raises(KonvolutError, match='Topic pond is not on the map'):
        read(garden, 'garden', topic='pond')
    with pytest.raises(KonvolutError, match='There is no topic with id "pond"'):
        read(garden, 'pond')
    with pytest.raises(KonvolutError, match='^Usage:'):
        read(garden, topic=None)


def test_no_session_yet(inst):
    with pytest.raises(KonvolutError, match='^Topic "Garden" \\(garden\\) has no conversation of its own yet; its '
                                            'earlier conversation is in %s.$'
                                            % re.escape(os.path.join(inst.history_dir, 'garden.md'))):
        read(inst, 'garden')
    with pytest.raises(KonvolutError, match='has no conversation of its own yet'):
        read(inst, '--agents', topic='kitchen')


def test_command_line(garden, home):
    def cli(*argv, **env):
        p = subprocess.run([sys.executable, EXE] + list(argv), capture_output=True, env=clean_env(home, **env),
                           timeout=30)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')
    # UTF-8 bytes even when the output encoding of Python is ASCII
    code, out, err = cli('read', 'garden', '--turns', '4', TOPIC_ID='kitchen', PYTHONIOENCODING='ascii')
    assert (code, err) == (0, '') and CARROTS_Q in out
    code, out, err = cli('read', 'attic', TOPIC_ID='kitchen')
    assert (code, out) == (1, '') and err.startswith('Topic "Attic" (attic) cannot be read from here') \
        and err.count('\n') == 1
    code, out, err = cli('read')
    assert code == 1 and err.startswith('Usage:') and 'Traceback' not in err


def test_page_commands_name_the_map_given_with_home(shed, home):
    """In the owner's shell a map chosen with --home stays chosen in the page commands; in a topic tab
    ($KONVOLUT_HOME is that map) the commands stay in the form the session is allowed to run."""
    inst = shed[0]
    env = clean_env(home)
    del env['KONVOLUT_HOME']
    p = subprocess.run([sys.executable, EXE, '--home', home, 'read', 'shed', '--page', '1'], capture_output=True,
                       env=env, timeout=30)
    assert p.returncode == 0
    cmd = head_of(p.stdout.decode('utf-8')).split('Next page: `', 1)[1].split('`', 1)[0]
    assert shlex.split(cmd)[:5] == [inst.executable, '--home', home, 'read', 'shed']
    p2 = subprocess.run(shlex.split(cmd), capture_output=True, env=env, timeout=30)
    assert p2.returncode == 0 and ': page 2 of ' in head_of(p2.stdout.decode('utf-8'))
    tab = reader.run(inst, ['--page', '1'], {'TOPIC_ID': 'shed', 'KONVOLUT_HOME': home})
    assert head_of(tab).split('Next page: `', 1)[1].startswith(shlex.join([inst.executable, 'read', 'shed']))


def test_a_helpers_own_compaction_is_one_note(tmp_path):
    path = str(tmp_path / 'agent-a6666.jsonl')
    write_jsonl(path, [
        user('Weed the beds.', '2026-03-01T12:00:00.000Z', **SIDE),
        said('Weeded the first bed.', tool('Read', {'file_path': '/beds'}), ts='2026-03-01T12:00:10.000Z', **SIDE),
        result(**SIDE),
        user('This session is being continued from a previous conversation that ran out of context. ' * 50,
             '2026-03-01T12:30:00.000Z', isCompactSummary=True, **SIDE),
        said('All beds weeded.', ts='2026-03-01T12:40:00.000Z', **SIDE),
    ])
    d = sessions.read_helper(path)
    assert [k for k, _, _ in d['steps']] == ['text', 'tool', 'note', 'text']
    assert d['steps'][2][2] == sessions.HELPER_SUMMARY_NOTE
    assert d['report'] == 'All beds weeded.'


# ---------- konvolut read --card ----------

def start(inst, tid):
    """A session of topic tid starts: its delivery record is written."""
    context.save_delivered(inst, tid, context.session_start_text(inst, tid)[1])


def delta(inst, tid):
    """The text before the session's next message, delivered."""
    text, now = context.prompt_delta_text(inst, tid)
    context.save_delivered(inst, tid, now)
    return text


def test_read_card_shows_the_own_card_in_full(inst):
    """A session's own card: all that holds, numbered and whole, what is not listed counted, and what it sees in other
    topics exactly as its session start text shows it."""
    exe = inst.executable
    long = 'The oven stays by the window, ' + 'facing the garden, ' * 30 + 'for the light.'
    c = cards.add_conclusion(inst, 'kitchen', long)
    cards.set_conclusion_state(inst, 'kitchen', 'archived', 'owner', 'moved', num=1)
    cards.add_debt(inst, 'kitchen', 'Paint the walls')
    cards.set_debt_status(inst, 'kitchen', 1, 'done', by='owner', why='fitted')
    n = cards.add_note(inst, 'kitchen', 'attic', 'Attic', 'Mind the stairs')
    cards.set_note_fate(inst, 'kitchen', 'noted', 'owner', 'ok', num=1)
    raised = cards.add_conclusion(inst, 'garden', 'Beds are raised, ' + 'one foot high, ' * 30 + 'with paths between.')
    out = read(inst, '--card')
    lines = out.split('\n')
    assert re.fullmatch(r'# Card of topic "Kitchen" \(kitchen\) as of \d{4}-\d\d-\d\d \d\d:\d\d: page 1 of 1\.',
                        lines[0])
    assert lines[1:4] == ['Card file: %s.' % inst.card_path('kitchen'), '', context.OWN_CONCL.format(exe)]
    assert lines[4:8] == ['- [2] %s · %s' % (c['date'], long), '', context.OWN_DEBTS, '- [2] Paint the walls']
    assert lines[8:11] == ['', context.OWN_NOTES.format(exe), '- [2] %s · from "Attic" (attic): Mind the stairs'
                           % n['date']]
    assert lines[11:13] == ['', 'Not listed: 1 archived conclusion, 1 closed or deferred debt, 1 decided note; they '
                                'are in the card file.']
    assert 'The oven stays by the window.' not in out and 'Order a new tap' not in out and 'Herbs' not in out
    # what it sees: as at a session start (the latest items, cut), with the command for all that holds there
    first = context.session_start_text(inst, 'kitchen')[0]
    seen = first[first.index('\n## What this topic sees in other topics\n'):first.index('\n\n## Topics on the map')]
    assert out.endswith(seen + '\n') and 'All that holds there: %s read garden --card' % exe in seen
    assert raised['text'] not in seen and raised['text'][:200] in seen
    assert body(read(inst, 'kitchen', '--card')) == body(out)          # its own id given


def test_read_card_shows_a_linked_topic_as_its_link_shows_it(inst):
    exe = inst.executable
    long = 'Beds are raised, ' + 'one foot high, ' * 30 + 'with paths between.'
    cards.add_conclusion(inst, 'garden', long)
    cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=1)
    cards.add_debt(inst, 'attic', 'Fix the hatch')
    head = r'# Card of topic %s as of \d{4}-\d\d-\d\d \d\d:\d\d, %s: page 1 of 1\.'
    # sees everything: in full, the conclusions without numbers, the open debts with theirs, the conversation
    lines = read(inst, 'garden', '--card').split('\n')
    assert re.fullmatch(head % (r'"Garden" \(garden\)', r'for topic "Kitchen" \(kitchen\), which sees everything in '
                                                         r'it'), lines[0])
    assert lines[1:6] == ['Conclusions:', '- 2026-03-04 · The soil is clay: add sand.',
                          '- %s · %s' % (cards.load_card(inst, 'garden').numbered('conclusions', 3)['date'], long),
                          'Open debts:', '- [1] Buy seeds for carrots.']
    assert lines[6].startswith('Archive of its conversation from before the map: ')
    assert lines[7:] == ['Read its current conversation and its helpers: `%s read garden`, `--agents`.' % exe, '']
    # sees only conclusions: says that the debts are not shown
    assert read(inst, 'attic', '--card').split('\n')[1:] == [
        'Conclusions:', '- 2026-03-03 · Insulate before winter.',
        'Its debts are not shown: this link shows only conclusions.', '']
    assert re.fullmatch(head % (r'"Attic" \(attic\)', r'for topic "Kitchen" \(kitchen\), which sees only conclusions '
                                                       r'in it'), read(inst, 'attic', '--card').split('\n')[0])
    # occasionally looks in: what it is about and the card file only
    lines = read(inst, 'shed', '--card').split('\n')
    assert re.fullmatch(head % (r'"Shed" \(shed\)', r'for topic "Kitchen" \(kitchen\), which occasionally looks into '
                                                     r'its data'), lines[0])
    assert lines[1:] == ['What it is about: Shed. Card: %s' % inst.card_path('shed'),
                         'Only what it is about is shown under this link.', '']
    # any link will do; none is refused
    assert read(inst, 'kitchen', '--card', topic='garden').split('\n')[1:3] == [
        'Conclusions:', '- 2026-03-02 · The oven stays by the window.']
    with pytest.raises(KonvolutError, match='^Topic "Attic" \\(attic\\) cannot be read from here: "Garden" \\(garden\\) '
                                            'has no link to it; only this topic, the topics it has a link to, and a '
                                            'topic the owner\'s latest message refers to \\(#attic\\) can be read '
                                            'with --card.$'):
        read(inst, 'attic', '--card', topic='garden')
    # the owner's shell: any topic, as under "sees everything"
    lines = read(inst, 'attic', '--card', topic=None).split('\n')
    assert re.fullmatch(head % (r'"Attic" \(attic\)', 'as a topic that sees everything in it'), lines[0])
    assert lines[1:5] == ['Conclusions:', '- 2026-03-03 · Insulate before winter.', 'Open debts:', '- [1] Fix the hatch']
    with pytest.raises(KonvolutError, match='^Usage:'):
        read(inst, '--card', topic=None)
    for bad in (('--turns', '1'), ('--agents',), ('--agent', 'a111'), ('--grep', 'x'), ('--since', '2026-03-01')):
        with pytest.raises(KonvolutError, match='^Usage:'):
            read(inst, 'garden', '--card', *bad)
    with pytest.raises(KonvolutError, match='There is 1 page: --page takes a number from 1 to 1.'):
        read(inst, 'garden', '--card', '--page', '2')


def test_read_card_pages_start_at_the_first(inst, monkeypatch):
    monkeypatch.setattr(reader, 'PAGE_BYTES', 3000)
    for i in range(20):
        cards.add_conclusion(inst, 'attic', 'Beam %02d is sound; ' % i + 'checked end to end, ' * 12 + 'no rot.')
    first = read(inst, 'attic', '--card')
    n = page_count(first)
    assert n >= 3 and first == read(inst, 'attic', '--card', '--page', '1')
    pages = [read(inst, 'attic', '--card', '--page', str(k)) for k in range(1, n + 1)]
    exe = inst.executable
    assert head_of(pages[1]).endswith(': page 2 of %d. Previous page: `%s`. Next page: `%s`.' % (
        n, shlex.join([exe, 'read', 'attic', '--card', '--page', '1']),
        shlex.join([exe, 'read', 'attic', '--card', '--page', '3'])))
    assert all(len(p.encode('utf-8')) <= reader.PAGE_BYTES for p in pages)
    assert all(body(p).startswith(('- ', 'Conclusions:')) for p in pages)       # a page starts at a line
    whole = ''.join(body(p) for p in pages)
    assert all(whole.count('Beam %02d is sound' % i) == 1 for i in range(20))


def test_read_card_registers_what_it_printed_of_other_topics(inst, monkeypatch):
    """A conclusion or a debt a session first saw through read --card is not sent again as new, and is named when it
    stops holding; only what was on the printed page counts. The own topic's items are not registered, so the owner's
    change to them is still named, and the owner's shell registers nothing."""
    start(inst, 'kitchen')
    boards = cards.add_conclusion(inst, 'attic', 'Lay new boards')
    water = cards.add_debt(inst, 'garden', 'Water the beds')
    assert 'Lay new boards' in read(inst, 'attic', '--card') and 'Water the beds' in read(inst, 'garden', '--card')
    assert delta(inst, 'kitchen') == ''                     # not sent again as new
    # first seen through read --card, then archived before the next message: named
    beams = cards.add_conclusion(inst, 'attic', 'Check the beams')
    paint = cards.add_debt(inst, 'garden', 'Paint the fence')
    assert 'Check the beams' in read(inst, '--card') and 'Paint the fence' in read(inst, 'garden', '--card')
    a = cards.set_conclusion_state(inst, 'attic', 'archived', 'owner', 'they are sound', num=beams['num'])
    cards.set_debt_status(inst, 'garden', paint['num'], 'dropped', by='owner', why='no fence')
    text = delta(inst, 'kitchen')
    assert '- %s · Check the beams (archived %s by owner: they are sound)\n' % (beams['date'], a['at']) in text
    assert '- [%d] Paint the fence (dropped, by owner: no fence)\n' % paint['num'] in text
    assert 'New ' not in text and delta(inst, 'kitchen') == ''
    # the own topic's items are not registered: the owner's change seen only through read --card is still named
    tap = cards.add_debt(inst, 'kitchen', 'Fit the tap')
    assert '- [%d] Fit the tap' % tap['num'] in read(inst, '--card')
    assert delta(inst, 'kitchen') == ('# Konvolut: new since the previous message\n\nChanged on this topic\'s own card, '
                                      'not by this session\'s commands:\n- debt [%d] is open (added or reopened): Fit '
                                      'the tap\n' % tap['num'])
    # only the lines on the printed page; the owner's shell and a session without a record register nothing
    monkeypatch.setattr(reader, 'PAGE_BYTES', 3000)
    beds = [cards.add_conclusion(inst, 'garden', 'Bed %02d gets ' % i + 'compost and mulch, ' * 12 + 'in spring.')
            for i in range(12)]
    page1 = read(inst, 'garden', '--card')
    assert page_count(page1) >= 2 and beds[0]['text'] in page1 and beds[-1]['text'] not in page1
    before = open(context.delivered_path(inst, 'kitchen')).read()
    read(inst, 'garden', '--card', '--page', '2', topic=None)
    read(inst, 'kitchen', '--card', topic='garden')
    assert open(context.delivered_path(inst, 'kitchen')).read() == before
    assert not os.path.exists(context.delivered_path(inst, 'garden'))
    for b in beds:
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'moved', num=b['num'])
    text = ''.join(iter(lambda: delta(inst, 'kitchen'), ''))
    assert ['Bed %02d gets' % i in text for i in range(12)] == [b['text'] in page1 for b in beds]
    assert 'New conclusions' not in text


def test_read_card_counts_a_line_that_exactly_fills_a_page_as_printed(inst, monkeypatch):
    """A line whose text fills its page to the last byte, with only its line break on the next page, was printed
    whole: the session's record gets it. On a page one byte smaller its text is cut, and it does not."""
    start(inst, 'kitchen')                          # it sees only conclusions in attic
    boards = cards.add_conclusion(inst, 'attic', 'Lay new boards, ' + 'plank by plank, ' * 120 + 'in oak.')
    line = '- %s · %s' % (boards['date'], boards['text'])
    size = len(line.encode('utf-8'))
    with monkeypatch.context() as m:                # measured: how much of the line a page of that size holds
        m.setattr(context, 'register', lambda *a, **k: None)
        m.setattr(reader, 'PAGE_BYTES', size)
        room = len(body(read(inst, 'attic', '--card', '--page', '2')).encode('utf-8'))
    assert room < size
    record = context.load_delivered(inst, 'kitchen')
    for less, printed in ((1, False), (0, True)):
        context.save_delivered(inst, 'kitchen', record)
        monkeypatch.setattr(reader, 'PAGE_BYTES', 2 * size - room - less)
        assert body(read(inst, 'attic', '--card', '--page', '2')) == line[:len(line) - less]
        assert body(read(inst, 'attic', '--card', '--page', '3')).startswith(line[len(line) - less:] + '\n')
        assert ('Lay new boards' in delta(inst, 'kitchen')) != printed


def test_read_card_replaces_an_older_wording_of_a_debt(inst):
    """A debt shown by read --card in its present wording replaces the entry of its older wording, so the next message
    does not name it as reworded; the session has just been shown how it reads."""
    start(inst, 'kitchen')                          # it sees everything in garden: debt [1] in its first wording
    p = inst.card_path('garden')
    with open(p, encoding='utf-8') as f:
        text = f.read()
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text.replace('Buy seeds for carrots.', 'Buy seeds for beets.'))
    assert '- [1] Buy seeds for beets.' in read(inst, 'garden', '--card')
    entry = context.debt_entry(cards.load_card(inst, 'garden').debt(1))
    assert json.load(open(context.delivered_path(inst, 'kitchen')))['d']['garden'] == [entry]
    assert delta(inst, 'kitchen') == ''


def test_read_card_shows_the_page_when_the_record_cannot_be_written(inst, monkeypatch):
    start(inst, 'kitchen')
    page = read(inst, 'garden', '--card')

    def busy(*a):
        raise KonvolutError('The cards have been busy with another program for more than 3 seconds, try again.')
    monkeypatch.setattr(context, 'register', busy)
    assert body(read(inst, 'garden', '--card')) == body(page) + reader.NOT_NOTED + '\n'
    assert reader.NOT_NOTED == 'Konvolut could not note what was shown, so these items may be sent again as new.'
    assert reader.NOT_NOTED not in read(inst, 'garden', '--card', topic=None)        # the owner's shell notes nothing


def reword(inst, tid, old, new):
    """The owner edits topic tid's card file by hand."""
    p = inst.card_path(tid)
    with open(p, encoding='utf-8') as f:
        text = f.read()
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text.replace(old, new))


def test_read_card_reads_the_cards_under_the_record_lock(inst, monkeypatch):
    """A hook that comes while read --card makes its page waits until the page's items are noted, so what stopped
    holding meanwhile is named once: a conclusion archived, and a debt reworded under its number."""
    start(inst, 'kitchen')
    made, said = context.card_view, []

    def hook():
        with context.record_lock(inst):
            said.append(delta(inst, 'kitchen'))

    def card_view(*a):
        out = made(*a)                                  # the page shows them as they were
        cards.set_conclusion_state(inst, 'garden', 'archived', 'owner', 'shaded', num=1)
        reword(inst, 'garden', 'Buy seeds for carrots.', 'Buy seeds for beets.')
        th.start()
        th.join(1)
        assert not said                                 # it waits
        return out
    th = threading.Thread(target=hook)
    monkeypatch.setattr(context, 'card_view', card_view)
    page = read(inst, 'garden', '--card')
    th.join(10)
    assert 'Beds go to the south side.' in page and '- [1] Buy seeds for carrots.' in page
    assert len(said) == 1 and 'Beds go to the south side. (archived ' in said[0]
    assert '- [1] was reworded, it now reads: Buy seeds for beets.\n' in said[0]
    assert delta(inst, 'kitchen') == ''


def test_read_card_shows_the_page_when_the_record_lock_stays_busy(inst, monkeypatch):
    start(inst, 'kitchen')
    boards = cards.add_conclusion(inst, 'attic', 'Lay new boards')
    path = context.record_lock(inst).path
    monkeypatch.setattr(context, 'record_lock', lambda inst: WriteLock(path, timeout=0.2))
    before = open(context.delivered_path(inst, 'kitchen')).read()
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)                  # another program holds the record
        out = read(inst, 'attic', '--card')
    finally:
        os.close(fd)
    assert '- %s · Lay new boards\n' % boards['date'] in out
    assert out.endswith('\n' + reader.NOT_NOTED + '\n')
    assert open(context.delivered_path(inst, 'kitchen')).read() == before
    assert 'Lay new boards' in delta(inst, 'kitchen')   # sent as new


def test_read_card_of_its_own_topic_leaves_a_reword_past_the_cut_to_the_next_message(inst):
    """The own topic's view shows a linked topic's debts cut, as a start text does: a debt reworded past the cut looks
    the same there, so it does not replace the wording the session had, and the next message names the reword.
    read TOPIC --card shows it whole and replaces it."""
    long = 'Mend the fence, ' + 'post by post, ' * 20 + 'before spring.'
    num = cards.add_debt(inst, 'garden', long)['num']
    start(inst, 'kitchen')
    before = read(inst, '--card')
    reword(inst, 'garden', 'before spring.', 'before summer.')
    assert body(read(inst, '--card')) == body(before) and long[:150] in before and long not in before
    text = delta(inst, 'kitchen')
    assert 'No longer open in "Garden" (garden):\n- [%d] was reworded, it now reads: Mend the fence, ' % num in text
    assert delta(inst, 'kitchen') == ''
    reword(inst, 'garden', 'before summer.', 'before autumn.')
    assert '- [%d] %s\n' % (num, long.replace('spring', 'autumn')) in read(inst, 'garden', '--card')
    assert delta(inst, 'kitchen') == ''


def test_read_card_through_the_command_line(home, inst):
    def cli(*argv, **env):
        p = subprocess.run([sys.executable, EXE] + list(argv), capture_output=True, env=clean_env(home, **env),
                           timeout=30)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')
    code, out, err = cli('read', '--card', TOPIC_ID='kitchen')
    assert (code, err) == (0, '') and out.startswith('# Card of topic "Kitchen" (kitchen) as of ')
    code, out, err = cli('read', 'attic', '--card', TOPIC_ID='garden')
    assert (code, out) == (1, '') and err.startswith('Topic "Attic" (attic) cannot be read from here') \
        and err.count('\n') == 1
