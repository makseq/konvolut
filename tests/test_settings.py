"""The settings all maps share (src/konvolut/settings.py): the terminal's look chosen in the page's settings panel.
Reading (bad values dropped, a missing or broken file), writing (in one step, only known keys), where the file is
($KONVOLUT_SETTINGS, else BASE/settings.json), the state answer and POST /api/settings, the options a ttyd started
now gets, the palettes' file; and the page's side with node (tests/js/look_test.mjs, tests/js/ttyd_page_test.mjs;
skipped without node). No test reads or writes the owner's settings: BASE is a temporary folder (conftest.py) and
the tests here name their own file."""
import json
import os
import re
import shutil
import subprocess

import pytest

from conftest import Server, clean_env
from konvolut import config, desktop, settings
from konvolut.config import Instance

JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js')
GOOD = {'theme': 'dracula', 'fontFamily': 'Fira Code', 'fontSize': 18, 'lineHeight': 1.2}


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / 'konvolut-settings' / 'settings.json')


@pytest.fixture
def sinst(home, path):
    return Instance(home, env=clean_env(home, KONVOLUT_SETTINGS=path))


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


# ---------- the file ----------

def test_where_the_file_is(home, path, tmp_path):
    assert Instance(home, env=clean_env(home, KONVOLUT_SETTINGS=path)).settings_path == path
    # without the variable: in the folder of all maps (a temporary one in the tests)
    assert config.BASE.startswith(str(tmp_path))
    assert Instance(home, env=clean_env(home)).settings_path == os.path.join(config.BASE, 'settings.json')


def test_reading_drops_what_is_not_good(path):
    assert settings.read(path) == {'terminal': {}}                     # no file
    put(path, '{"terminal": {"fontSize": 1')
    assert settings.read(path) == {'terminal': {}}                     # not JSON
    put(path, '[1, 2]')
    assert settings.read(path) == {'terminal': {}}
    put(path, {'terminal': 'dracula'})
    assert settings.read(path) == {'terminal': {}}
    put(path, {'terminal': dict(GOOD, cursorBlink=True), 'other': 1})
    assert settings.read(path) == {'terminal': GOOD}                    # unknown keys left out
    put(path, {'terminal': {'fontSize': 15.0, 'lineHeight': 1.234}})
    assert settings.read(path) == {'terminal': {'fontSize': 15, 'lineHeight': 1.23}}
    for bad in ({'theme': 'nope'}, {'theme': 3}, {'fontFamily': 'Fira Code", serif'}, {'fontFamily': 'a;b'},
                {'fontFamily': ''}, {'fontSize': 10}, {'fontSize': 25}, {'fontSize': 15.5}, {'fontSize': '15'},
                {'fontSize': True}, {'lineHeight': 0.9}, {'lineHeight': 1.7}, {'lineHeight': float('nan')},
                {'lineHeight': None}, {'background': 'red'}, {'background': '#fff'}, {'background': '#12345g'},
                {'background': None}):
        put(path, {'terminal': bad})
        assert settings.read(path) == {'terminal': {}}, bad


def test_writing_is_one_step_and_only_known_keys(path):
    assert settings.write(path, {'terminal': dict(GOOD, evil='x', fontSize=99)}) == {
        'terminal': {'theme': 'dracula', 'fontFamily': 'Fira Code', 'lineHeight': 1.2}}
    with open(path, encoding='utf-8') as f:
        assert json.load(f) == {'terminal': {'theme': 'dracula', 'fontFamily': 'Fira Code', 'lineHeight': 1.2}}
    assert os.listdir(os.path.dirname(path)) == ['settings.json']        # no temporary file left
    inode = os.stat(path).st_ino
    settings.write(path, {'terminal': {}})
    assert os.stat(path).st_ino != inode                                # replaced, not written in place
    assert settings.read(path) == {'terminal': {}}


def test_the_palettes():
    with open(settings.THEMES_PATH, encoding='utf-8') as f:
        data = json.load(f)
    ids = [t['id'] for t in data['themes']]
    assert len(ids) == len(set(ids)) and data['default'] == 'ttyd' and 'ttyd' in ids
    assert any(not t['dark'] for t in data['themes']) and any(t['dark'] for t in data['themes'])
    ansi = ['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white']
    need = ['background', 'foreground', 'cursor'] + ansi + ['bright' + k.title() for k in ansi]
    for t in data['themes']:
        assert t['source'].startswith('https://') and t['name'], t['id']
        assert set(need) <= set(t['colors']) <= set(need) | {'selectionBackground'}, t['id']
        assert all(re.fullmatch(r'#[0-9a-f]{6}', c) for c in t['colors'].values()), t['id']
    # the look today: ttyd 1.7.7's own theme
    ttyd = settings.themes()[1]['ttyd']
    assert ttyd['background'] == '#2b2b2b' and ttyd['foreground'] == '#d2d2d2' and ttyd['brightWhite'] == '#f1f1f0'


# ---------- the server ----------

def test_state_and_saving(sinst, path, terminal):
    s = Server(sinst, terminal)
    try:
        st = s.get('/api/state')[1]
        assert st['settings'] == {'terminal': {}, 'defaults': {
            'theme': 'ttyd', 'fontFamily': config.TERMINAL_OPTIONS['fontFamily'], 'fontSize': 15, 'lineHeight': 1}}
        assert not os.path.exists(path)                                  # nothing written by reading
        code, res = s.post('/api/settings', {'terminal': dict(GOOD, cursorBlink=True)})
        assert code == 200 and res['ok'] is True and res['settings']['terminal'] == GOOD
        assert settings.read(path) == {'terminal': GOOD}
        assert s.get('/api/state')[1]['settings']['terminal'] == GOOD
        # refused: nothing written
        for body in ({'terminal': {'fontSize': 30}}, {'terminal': {'theme': 'nope'}}, {'terminal': 'dracula'}, {}):
            code, res = s.post('/api/settings', body)
            assert res['ok'] is False and res['message'], body
        assert settings.read(path) == {'terminal': GOOD}
        assert s.post('/api/settings', b'x=1', ctype='application/x-www-form-urlencoded')[0] == 415
        # another map's server wrote the file: the next state answer has it
        put(path, {'terminal': {'fontSize': 12}})
        assert s.get('/api/state')[1]['settings']['terminal'] == {'fontSize': 12}
        # Reset: nothing kept
        assert s.post('/api/settings', {'terminal': {}})[1]['settings']['terminal'] == {}
        assert settings.read(path) == {'terminal': {}}
    finally:
        s.close()


def test_the_defaults_follow_the_maps_options(home, path, terminal):
    with open(os.path.join(home, 'config.json'), encoding='utf-8') as f:
        cfg = json.load(f)
    # ttyd takes numbers written as text too, and a theme of the map's own: the page gets numbers, and the
    # palette's colours (only those) as what the terminal shows while no theme is chosen
    cfg['terminal_options'] = {'fontSize': '17', 'lineHeight': '1.1',
                               'theme': {'background': '#101010', 'foreground': '#eeeeee', 'cursor': 'rgb(1, 2, 3)',
                                         'x': '#123456', 'red': 'url(evil)'}}
    with open(os.path.join(home, 'config.json'), 'w', encoding='utf-8') as f:
        json.dump(cfg, f)
    s = Server(Instance(home, env=clean_env(home, KONVOLUT_SETTINGS=path)), terminal)
    try:
        d = s.get('/api/state')[1]['settings']['defaults']
        assert (d['fontSize'], d['lineHeight']) == (17, 1.1)
        assert d['palette'] == {'background': '#101010', 'foreground': '#eeeeee'}
    finally:
        s.close()


def test_a_palette_is_what_a_terminal_frame_takes():
    # the frames (ttyd_page.js) take only these keys, only #hex colours, and a theme with its background and text
    # colour: a palette the server sends must pass there, or Reset would leave the chosen theme on screen
    with open(os.path.join(os.path.dirname(settings.__file__), 'ttyd_page.js'), encoding='utf-8') as f:
        js = f.read()
    keys = re.search(r'var THEME_KEYS = \[([^\]]*)\]', js).group(1)
    assert tuple(re.findall(r"'([A-Za-z]+)'", keys)) == settings.THEME_KEYS
    assert re.search(r'var COLOR = /\^#\(\?:\[0-9a-fA-F\]\{3\}\|\[0-9a-fA-F\]\{6\}\|\[0-9a-fA-F\]\{8\}\)\$/;', js)
    assert settings.option_palette({'background': '#000', 'foreground': '#fff'}) == {'background': '#000', 'foreground': '#fff'}
    assert settings.option_palette({'background': '#000'}) is None                       # no text colour
    assert settings.option_palette({'background': '#000', 'foreground': 'rgb(1,2,3)'}) is None
    assert settings.option_palette('{"background": "#000000", "foreground": "#ffffff", "red": "#ff0000ff"}') == {
        'background': '#000000', 'foreground': '#ffffff', 'red': '#ff0000ff'}
    assert settings.option_palette('not json') is None and settings.option_palette(['#000']) is None


def test_a_huge_number_is_only_a_bad_value(sinst, path, terminal):
    huge = 10 ** 400                       # valid JSON; as a float it would overflow
    put(path, '{"terminal": {"fontSize": %d, "lineHeight": %d, "theme": "nord"}}' % (huge, huge))
    assert settings.read(path) == {'terminal': {'theme': 'nord'}}
    assert settings.bad_keys({'fontSize': huge, 'lineHeight': -huge}) == ['fontSize', 'lineHeight']
    s = Server(sinst, terminal)
    try:
        assert s.get('/api/state')[1]['settings']['terminal'] == {'theme': 'nord'}
        code, res = s.post('/api/settings', {'terminal': {'fontSize': huge}})
        assert res['ok'] is False and 'fontSize' in res['message']
    finally:
        s.close()


# ---------- a ttyd started now ----------

def options(argv):
    return dict(argv[i + 1].split('=', 1) for i, a in enumerate(argv) if a == '-t')


def test_ttyd_starts_with_the_kept_look(sinst, path):
    plain = options(desktop.ttyd_argv(sinst))
    assert 'theme' not in plain and 'lineHeight' not in plain and plain['fontSize'] == '15'
    settings.write(path, {'terminal': GOOD})
    opts = options(desktop.ttyd_argv(sinst))
    assert json.loads(opts['theme']) == settings.themes()[1]['dracula']
    assert opts['fontFamily'] == '"Fira Code", monospace' and opts['fontSize'] == '18' and opts['lineHeight'] == '1.2'
    assert opts['scrollback'] == '0' and opts['disableLeaveAlert'] == 'true'          # the rest as before
    settings.write(path, {'terminal': {'fontFamily': 'monospace'}})
    assert options(desktop.ttyd_argv(sinst))['fontFamily'] == 'monospace'
    # a background over the chosen theme, over the map's own palette, over the default theme
    settings.write(path, {'terminal': {'theme': 'dracula', 'background': '#000000'}})
    assert json.loads(options(desktop.ttyd_argv(sinst))['theme']) == dict(settings.themes()[1]['dracula'],
                                                                          background='#000000')
    settings.write(path, {'terminal': {'background': '#111111'}})
    assert json.loads(options(desktop.ttyd_argv(sinst))['theme']) == dict(settings.themes()[1]['ttyd'],
                                                                          background='#111111')
    own = {'background': '#202020', 'foreground': '#eeeeee'}
    assert settings.ttyd_options(settings.read(path), json.dumps(own))['theme'] == dict(own, background='#111111')


# ---------- the page's side ----------

@pytest.mark.skipif(shutil.which('node') is None,
                    reason='node is not installed, so the settings panel\'s logic and the terminal page\'s script '
                           'are not checked')
@pytest.mark.parametrize('script', ['look_test.mjs', 'ttyd_page_test.mjs'])
def test_page_side_with_node(script):
    res = subprocess.run(['node', os.path.join(JS, script)], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
