import datetime
import json
import os
import shutil

from konvolut import history, sessions

from conftest import (agent_launch, agent_woken, at, bash_launch, jsonl, mcp_launch, monitor_launch, notice,
                      task_stopped, tool_result, tool_use, workflow_launch)

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'session.jsonl')


def local(ts):
    return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone().strftime('%Y-%m-%dT%H:%M:%S')


def test_turns_of_a_session_file():
    turns = sessions.read_turns(FIXTURE)
    assert [t['user'][:24] for t in turns] == ['How deep should the beds', 'This session is being co', 'Line one\nLine two',
                                              'Please compare the clay ', 'This session is being co']
    first = turns[0]
    assert first['ts'] == local('2026-03-01T10:00:00.000Z')
    # text before the last tool call is dropped; text after it is the reply
    assert first['reply'] == 'About 30 cm.\n\nThirty centimetres is enough.'
    assert not first['summary']
    assert turns[1]['summary'] and turns[1]['reply'] == 'Continuing.'
    assert turns[2]['user'] == 'Line one\nLine two' and turns[2]['reply'] == ''
    assert turns[3]['ts'] == 'not a time'
    assert turns[4]['summary']          # the summary prefix alone marks a summary


def test_conversation_tab_messages_of_the_own_session():
    msgs = history.own_session_messages(sessions.read_turns(FIXTURE))
    assert [m['msg'] for m in msgs] == ['new1', 'new2', 'new3', 'new4', 'new5']
    assert msgs[0]['gist'] == 'How deep should the beds be?'
    assert msgs[1]['gist'] == history.SUMMARY_GIST and msgs[1]['summary']
    assert msgs[2]['gist'] == 'Line one'
    assert len(msgs[3]['gist']) == 140 and msgs[3]['gist'].endswith('…')
    assert set(msgs[0]) == {'msg', 'session', 'num', 'ts', 'gist', 'unsure', 'own', 'other', 'user', 'asst', 'summary'}
    assert (msgs[0]['session'], msgs[0]['own'], msgs[0]['asst']) == ('new', True, 'About 30 cm.\n\nThirty centimetres is enough.')


def test_missing_file_and_cache(tmp_path):
    assert sessions.read_turns(str(tmp_path / 'none.jsonl')) == []
    p = str(tmp_path / 's.jsonl')
    shutil.copy(FIXTURE, p)
    cache = {}
    a = sessions.read_turns(p, cache)
    assert sessions.read_turns(p, cache) is a           # unchanged file: parsed once
    with open(p, 'a', encoding='utf-8') as f:
        f.write('{"type": "user", "message": {"content": "One more question"}}\n')
    b = sessions.read_turns(p, cache)
    assert len(b) == len(a) + 1 and b[-1]['user'] == 'One more question'


def test_project_folder_and_session_path():
    assert sessions.project_dir('/r', '/work/my project.v2') == '/r/-work-my-project-v2'
    assert sessions.session_path('/r/p', 'abc') == '/r/p/abc.jsonl'
    assert sessions.session_exists(os.path.dirname(FIXTURE), 'session')
    assert not sessions.session_exists(os.path.dirname(FIXTURE), 'nope')


def write_session(p, entries, pad=0):
    with open(p, 'w', encoding='utf-8') as f:
        for e in entries:
            f.write(json.dumps(e) + '\n')
        for _ in range(pad):
            f.write(json.dumps({'type': 'file-history-snapshot', 'snapshot': 'x' * 1000}) + '\n')
    return p


def epoch(ts):
    return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp()


def interrupt(ts, text='[Request interrupted by user]', **extra):
    return dict({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}},
                **extra)


def test_interrupted_at(tmp_path):
    p = str(tmp_path / 's.jsonl')
    ask = {'type': 'user', 'timestamp': '2026-03-01T11:38:00.000Z', 'origin': {'kind': 'human'},
           'message': {'content': 'Measure the beds'}}
    answer = {'type': 'assistant', 'timestamp': '2026-03-01T11:39:30.000Z',
              'message': {'content': [{'type': 'text', 'text': 'Done.'}]}}
    tool_result = {'type': 'user', 'timestamp': '2026-03-01T11:39:14.050Z',
                   'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't1', 'is_error': True,
                                            'content': '[Request interrupted by user for tool use]'}]}}
    snapshot = {'type': 'file-history-snapshot', 'snapshot': {}}
    meta = {'type': 'user', 'isMeta': True, 'timestamp': '2026-03-01T11:39:15.000Z',
            'message': {'content': '<local-command-caveat>Caveat: ...</local-command-caveat>'}}
    esc = interrupt('2026-03-01T11:39:14.053Z')
    assert sessions.interrupted_at(write_session(p, [ask, esc, snapshot, meta])) == epoch(esc['timestamp'])
    tool_esc = interrupt('2026-03-01T11:39:14.053Z', '[Request interrupted by user for tool use]')
    assert sessions.interrupted_at(write_session(p, [ask, tool_result, tool_esc])) == epoch(esc['timestamp'])
    # the owner's next message (as in a real file: 152 ms later) or a reply: the agent works again
    after = dict(ask, timestamp='2026-03-01T11:39:14.205Z', message={'content': 'Go on'})
    assert sessions.interrupted_at(write_session(p, [ask, esc, snapshot, after])) is None
    assert sessions.interrupted_at(write_session(p, [ask, esc, answer])) is None
    # no interrupt: a tool result that quotes the words is not one, nor is one of a side chain
    assert sessions.interrupted_at(write_session(p, [ask, tool_result, answer])) is None
    assert sessions.interrupted_at(write_session(p, [ask, tool_result])) is None
    assert sessions.interrupted_at(write_session(p, [ask, interrupt(esc['timestamp'], isSidechain=True)])) is None
    assert sessions.interrupted_at(write_session(p, [ask, answer])) is None
    assert sessions.interrupted_at(str(tmp_path / 'none.jsonl')) is None
    # /compact after Esc: its summary is not the owner's message, the agent is still stopped
    summary = {'type': 'user', 'isCompactSummary': True, 'timestamp': '2026-03-01T11:40:00.000Z',
               'message': {'content': sessions.SUMMARY_PREFIX + ' that ran out of context.'}}
    boundary = {'type': 'system', 'subtype': 'compact_boundary', 'content': 'Conversation compacted'}
    command = dict(meta, isMeta=False, message={'content': '<command-name>/compact</command-name>'})
    assert sessions.interrupted_at(write_session(p, [ask, esc, command, boundary, summary])) == epoch(esc['timestamp'])
    # the last interrupt counts
    esc2 = interrupt('2026-03-01T11:45:00.000Z')
    assert sessions.interrupted_at(write_session(p, [ask, esc, after, answer, esc2])) == epoch(esc2['timestamp'])
    # only the end of the file is read
    write_session(p, [ask, esc], pad=300)
    assert sessions.interrupted_at(p) is None
    assert sessions.interrupted_at(p, tail_bytes=10 ** 6) == epoch(esc['timestamp'])


def test_an_image_only_message_is_a_turn_in_the_conversation_tab(tmp_path):
    p = str(tmp_path / 's.jsonl')
    img = {'type': 'image', 'source': {}}
    entries = [
        {'type': 'user', 'uuid': 'a', 'message': {'content': 'Look at the beds'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Fine beds.'}]}},
        {'type': 'user', 'uuid': 'b', 'origin': {'kind': 'human'}, 'message': {'content': [img, img]}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Two photos of weeds.'}]}},
    ]
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(json.dumps(e) for e in entries) + '\n')
    turns = sessions.read_turns(p)
    assert [(t['uuid'], t['images']) for t in turns] == [('a', 0), ('b', 2)]
    msgs = history.own_session_messages(turns)
    # the reply to the photos is not given to the message before them
    assert [(m['gist'], m['asst']) for m in msgs] == [('Look at the beds', 'Fine beds.'),
                                                       ('[2 images]', 'Two photos of weeds.')]


# ---------- background tasks and questions to the owner ----------

B0 = 1780000000.0       # the start of the session's Claude Code process in these tests


def put(p, entries, mode='w'):
    with open(p, mode, encoding='utf-8') as f:
        f.write(jsonl(entries))
    return p


def test_background_tasks_launched_and_ended(tmp_path):
    p = str(tmp_path / 's.jsonl')
    quoted = notice(B0 + 30, ['kmcp00001'])['message']['content']
    assert quoted.startswith('<task-notification>\n<task-id>kmcp00001</task-id>') and '<status>' in quoted
    put(p, [
        bash_launch(B0 - 50, 'bold00001'),                      # launched by the previous process: gone
        bash_launch(B0 + 10, 'bash00001'), notice(B0 + 20, ['bash00001']),
        monitor_launch(B0 + 11, 'bmon00001'),
        notice(B0 + 21, ['bmon00001'], status=None, event='line 1'),      # an event of the Monitor: not its end
        agent_launch(B0 + 12, 'a1234567890abcdef'), notice(B0 + 22, ['a1234567890abcdef'], via='attachment'),
        workflow_launch(B0 + 13, 'wflow0001'), notice(B0 + 23, ['wflow0001'], 'killed', via='queue'),  # never delivered
        mcp_launch(B0 + 14, 'kmcp00001'),
        bash_launch(B0 + 15, 'bstop0001'), task_stopped(B0 + 16, 'bstop0001'),          # TaskStop writes no notice
        notice(B0 + 17, ['bnever001']),                         # an id this file never launched (a forked session)
        bash_launch(B0 + 18, 'bkeep0001'),
        tool_result(B0 + 18, {'backgroundTaskId': 'berr00001'}, 'Error: no such file', is_error=True),
        # copies of a notice, and a search that quotes a launch, change nothing
        {'type': 'attachment', 'timestamp': at(B0 + 24), 'attachment': {'type': 'prompt_snapshot', 'text': quoted}},
        {'type': 'api-request-blob', 'timestamp': at(B0 + 24), 'sessionId': 's', 'message': quoted},
        tool_result(B0 + 25, {'type': 'text', 'file': {'content': quoted}}, quoted, tuid='toolu_read'),
        tool_result(B0 + 26, [{'type': 'text', 'text': 'x.jsonl:1: It was moved to the background as task kfake0001'}],
                    [{'type': 'text', 'text': 'x.jsonl:1: It was moved to the background as task kfake0001'}]),
    ])
    cache = {}
    # running: the Monitor, the MCP call and the last bash command
    assert sessions.background_tasks(p, B0, 0, cache) == 3
    assert sessions.background_tasks(p, B0 - 100, 0) == 4                # the earlier process's command too
    put(p, [notice(B0 + 30, ['bkeep0001']),
            notice(B0 + 40, ['bmon00001'], status=None, event='[Monitor expired after 30m with no events.]')], 'a')
    assert sessions.background_tasks(p, B0, 0, cache) == 1
    # SendMessage wakes the finished agent: it runs again until its next notice
    put(p, [agent_woken(B0 + 50, 'a1234567890abcdef')], 'a')
    assert sessions.background_tasks(p, B0, 0, cache) == 2
    put(p, [notice(B0 + 60, ['a1234567890abcdef'])], 'a')
    assert sessions.background_tasks(p, B0, 0, cache) == 1
    # a notice written before its launch result (as seen for MCP calls): the times count, not the places
    put(p, [notice(B0 + 71, ['klate0001']), mcp_launch(B0 + 70, 'klate0001')], 'a')
    assert sessions.background_tasks(p, B0, 0, cache) == 1
    # a resumed session's notice for the tasks of the previous process, with its summary id
    put(p, [notice(B0 + 80, ['__orphan_summary__:shell', 'kmcp00001'], 'stopped')], 'a')
    assert sessions.background_tasks(p, B0, 0, cache) == 0
    assert sessions.background_tasks(p, B0, 0) == 0                     # the same in one read


def test_background_tasks_read_on_from_where_they_stopped(tmp_path):
    p = str(tmp_path / 's.jsonl')
    assert sessions.background_tasks(p, B0) == 0                         # no file
    put(p, [bash_launch(B0 + 1, 'bfirst001'), bash_launch(B0 + 1, 'bfirst002')])
    start = os.path.getsize(p)
    cache = {}
    assert sessions.background_tasks(p, B0, start, cache) == 0           # before the process's start offset
    assert sessions.background_tasks(p, B0, 0, cache) == 2
    line = jsonl([monitor_launch(B0 + 2, 'bpersist1', ms=0)])            # a persistent Monitor
    with open(p, 'a', encoding='utf-8') as f:
        f.write(line[:40])                                               # being written
    assert sessions.background_tasks(p, B0, 0, cache) == 2
    with open(p, 'a', encoding='utf-8') as f:
        f.write(line[40:])
    assert sessions.background_tasks(p, B0, 0, cache) == 3
    assert sessions.background_tasks(p, B0, start, cache) == 1
    put(str(tmp_path / 'new.jsonl'), [mcp_launch(B0 + 3, 'kmcp00002')])
    os.replace(str(tmp_path / 'new.jsonl'), p)                          # replaced, and smaller than the offset
    assert sessions.background_tasks(p, B0, start, cache) == 1
    os.remove(p)
    assert sessions.background_tasks(p, B0, 0, cache) == 0 and p not in cache


def test_question_answered(tmp_path):
    p = str(tmp_path / 's.jsonl')
    ask = tool_use(B0 + 10, 'toolu_ask', 'AskUserQuestion', questions=[{'question': 'Clay or sand?'}])
    since = B0 + 10.05                                                   # the hook runs right after the call
    meta = [{'type': 'queue-operation', 'operation': 'enqueue', 'timestamp': at(B0 + 11), 'content': 'Go on'},
            {'type': 'custom-title', 'customTitle': 'Garden', 'sessionId': 's'}]
    later_block = tool_use(B0 + 10, 'toolu_par', 'Read', file_path='/x')     # written after the hook ran
    answer = tool_result(B0 + 300, {'questions': [], 'answers': {'Clay or sand?': 'Sand'}},
                         'User has answered your questions: "Clay or sand?"="Sand".', tuid='toolu_ask')
    refused = tool_result(B0 + 300, 'User rejected tool use', "The user doesn't want to proceed with this tool use.",
                          tuid='toolu_ask', is_error=True)
    other = tool_result(B0 + 300, 'ok', 'done', tuid='toolu_par')

    def answered(entries, *args, **kw):
        put(p, entries)
        return sessions.question_answered(p, since, *args, **kw)
    assert not answered([ask] + meta + [later_block, other], 'toolu_ask', 'AskUserQuestion')
    assert answered([ask] + meta + [answer], 'toolu_ask', 'AskUserQuestion')
    assert answered([ask, refused, interrupt(at(B0 + 300), '[Request interrupted by user for tool use]')], 'toolu_ask')
    assert answered(meta + [answer], 'toolu_ask')                      # the call itself is not on disk yet
    assert not answered([ask, answer], 'toolu_ask', subagent=True)     # a subagent's result is in its own file
    assert not answered([ask, answer])                                   # nothing to look for
    assert not sessions.question_answered(str(tmp_path / 'none.jsonl'), since, 'toolu_ask')
    # read from where the file ended when the question was asked: an answer larger than the margin is seen
    put(p, [ask])
    size = os.path.getsize(p)
    put(p, [dict(answer, padding='x' * 5000)] + meta * 50, 'a')
    assert sessions.question_answered(p, since, 'toolu_ask', offset=size, margin=100)
    assert not sessions.question_answered(p, since, 'toolu_ask', margin=100)        # only the end of the file
    # a permission dialog has no id: the result of a call of that tool made before it, after it began
    bash_done = [tool_use(B0 + 1, 'toolu_b1', 'Bash', command='ls'), tool_result(B0 + 2, {}, 'x', tuid='toolu_b1')]
    bash_ask = tool_use(B0 + 10, 'toolu_b2', 'Bash', command='rm -rf build')
    bash_result = tool_result(B0 + 40, {'stdout': ''}, '', tuid='toolu_b2')
    assert not answered(bash_done + [bash_ask] + meta, None, 'Bash')
    assert not answered(bash_done + [bash_ask, later_block, other], None, 'Bash')     # another tool's result
    assert answered(bash_done + [bash_ask] + meta + [bash_result], None, 'Bash')


def test_delete_session(tmp_path):
    """Claude Code's files of one session go: its conversation and its folder of helpers; nothing else, and nothing at
    all for what is not a session id."""
    sid, other = '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000002'
    for s in (sid, other):
        (tmp_path / (s + '.jsonl')).write_text('{}\n')
        (tmp_path / s / 'subagents').mkdir(parents=True)
    assert sessions.delete_session(str(tmp_path), sid) is True
    assert sorted(os.listdir(tmp_path)) == [other, other + '.jsonl']
    assert sessions.delete_session(str(tmp_path), sid) is False      # gone already
    for bad in ('..', '../x', 'ABCDEF00-0000-4000-8000-000000000002', other + '/..', '', None, 7):
        assert sessions.delete_session(str(tmp_path), bad) is False
    assert sorted(os.listdir(tmp_path)) == [other, other + '.jsonl']
