import datetime
import json
import os
import shutil

from konvolut import history, sessions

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


def test_panel_messages_of_the_own_session():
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


def test_an_image_only_message_is_a_turn_in_the_conversation_panel(tmp_path):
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
