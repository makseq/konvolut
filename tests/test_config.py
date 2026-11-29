"""Where a map lives: the map folder of a project, the choice of the map, the guard against two projects
sharing a folder, the port of a new map, `konvolut status` and `konvolut install`."""
import http.server
import json
import os
import socket
import subprocess
import sys
import threading

import pytest

from conftest import EXE, clean_env
from konvolut import config
from konvolut.config import Instance, choose_home, map_name, open_map, project_home, resolve_home
from konvolut.errors import KonvolutError


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def write_config(home, **cfg):
    os.makedirs(home, exist_ok=True)
    with open(os.path.join(home, 'config.json'), 'w', encoding='utf-8') as f:
        json.dump(cfg, f)


def read_config(home):
    with open(os.path.join(home, 'config.json'), encoding='utf-8') as f:
        return json.load(f)


# ---------- the map folder of a project ----------

def test_the_name_of_a_map_folder():
    assert map_name('/p/myproject') == 'p-myproject'
    assert map_name('/srv/u/my.app') == 'srv-u-my-app'
    assert map_name('/p/myproject/') == 'p-myproject'           # the same folder, written differently
    assert map_name('/') == 'root'
    # letters other than Latin ones and spaces: cut, with a hash of the path, so that the names differ
    house, garden = ''.join(map(chr, (0x434, 0x43e, 0x43c))), ''.join(map(chr, (0x441, 0x430, 0x434)))
    a, b = map_name('/p/' + house), map_name('/p/' + garden)        # two Cyrillic words of three letters
    assert a != b and a.startswith('p-') and len(a) == len('p-') + 8
    assert map_name('/p/my project') != map_name('/p/my-project')
    # a long path: at most 40 characters, the same every time, different for another long path
    long_path = '/p/' + 'garden/' * 28 + 'beds'
    name = map_name(long_path)
    assert len(name) <= 40 and name == map_name(long_path) and name != map_name(long_path + 's')
    assert name.startswith('p-garden-garden-') and '--' not in name


def test_the_map_of_a_project_lies_in_the_base_folder(tmp_path):
    assert project_home('/p/myproject') == os.path.join(config.BASE, 'p-myproject')
    assert config.BASE.startswith(str(tmp_path))                 # the tests never touch the real one


def test_which_map_a_command_uses():
    env = {'KONVOLUT_HOME': '/maps/env'}
    derived = project_home('/p/myproject')
    assert resolve_home('/maps/arg', env, cwd='/p/myproject') == '/maps/arg'
    assert resolve_home(None, env, cwd='/p/myproject') == '/maps/env'
    assert resolve_home(None, {}, cwd='/p/myproject') == derived
    # (home, the project folder it was found from): --home > --project > $KONVOLUT_HOME > the current folder
    assert choose_home('/maps/arg', None, env, '/p/myproject') == ('/maps/arg', None)
    assert choose_home(None, '/p/other', env, '/p/myproject') == (project_home('/p/other'), '/p/other')
    assert choose_home(None, None, env, '/p/myproject') == ('/maps/env', None)
    assert choose_home(None, None, {}, '/p/myproject') == (derived, '/p/myproject')
    with pytest.raises(KonvolutError, match='either --home or --project'):
        choose_home('/maps/arg', '/p/other', {})


def test_a_map_folder_of_another_project_is_refused(tmp_path):
    proj = str(tmp_path / 'proj')
    home = project_home(proj)
    assert not os.path.exists(home)
    assert open_map(env={}, cwd=proj).home == home and not os.path.exists(home)     # opening creates nothing
    write_config(home, workdir='/p/elsewhere')
    with pytest.raises(KonvolutError, match='The map folder %s belongs to the project /p/elsewhere, not to %s'
                       % (home, proj)):
        open_map(env={}, cwd=proj)
    with pytest.raises(KonvolutError, match='belongs to the project'):
        open_map(project=proj, env={'KONVOLUT_HOME': '/maps/env'})
    # the same folder given itself is used as it is
    assert open_map(home, env={}, cwd=proj).workdir == '/p/elsewhere'
    assert open_map(env={'KONVOLUT_HOME': home}, cwd=proj).project is None
    write_config(home, workdir=proj)
    assert open_map(env={}, cwd=proj).project == proj


# ---------- the port of a new map ----------

def test_a_new_map_gets_a_port_no_other_map_uses(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'port_free', lambda port: True)
    assert config.new_port() == 8765
    write_config(os.path.join(config.BASE, 'a'), workdir='/p/a', port=8765)
    assert config.new_port() == 8775
    write_config(os.path.join(config.BASE, 'b'), workdir='/p/b', port=8775, terminal_port=8790)
    assert config.new_port() == 8785
    write_config(os.path.join(config.BASE, 'c'), workdir='/p/c', port=8784)      # its terminal: 8785
    assert config.new_port() == 8795
    broken = os.path.join(config.BASE, 'd')
    os.makedirs(broken)
    with open(os.path.join(broken, 'config.json'), 'w') as f:
        f.write('{not json')
    assert config.new_port() == 8795
    home = str(tmp_path / 'new')
    assert config.write_default_config(home, '/p/new')
    assert read_config(home) == {'workdir': '/p/new', 'port': 8795}
    assert not config.write_default_config(home, '/p/other') and read_config(home)['workdir'] == '/p/new'


def test_a_map_without_a_port_holds_the_default_ones(monkeypatch):
    monkeypatch.setattr(config, 'port_free', lambda port: True)
    write_config(os.path.join(config.BASE, 'a'), workdir='/p/a')             # 8765 and 8766
    assert config.new_port() == 8775
    write_config(os.path.join(config.BASE, 'a'), workdir='/p/a', port=8764)  # 8764 and 8765
    assert config.new_port() == 8775
    write_config(os.path.join(config.BASE, 'a'), workdir='/p/a', port=8766)  # 8766: the terminal of 8765
    assert config.new_port() == 8775


def test_a_port_something_listens_on_is_skipped(monkeypatch):
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen(1)
    try:
        held = s.getsockname()[1]
        monkeypatch.setattr(config, 'FIRST_PORT', held)
        got = config.new_port()
        assert got != held and (got - held) % config.PORT_STEP == 0
        monkeypatch.setattr(config, 'FIRST_PORT', held - 1)      # the terminal's port is the held one
        assert config.new_port() != held - 1
    finally:
        s.close()


# ---------- the command line ----------

def konvolut(tmp_path, *argv, cwd=None, **env):
    """The konvolut command with a temporary home folder of the user (so its maps are in a temporary BASE),
    no $KONVOLUT_HOME, and a map server port nothing listens on."""
    e = clean_env('', HOME=str(tmp_path / 'user'), KONVOLUT_PORT=str(free_port()))
    del e['KONVOLUT_HOME']
    e.update(env)
    p = subprocess.run([sys.executable, EXE] + list(argv), capture_output=True, text=True, env=e,
                       cwd=cwd or str(tmp_path), timeout=60)
    return p.returncode, p.stdout, p.stderr


def user_base(tmp_path):
    return str(tmp_path / 'user' / '.local' / 'share' / 'konvolut')


def test_commands_use_the_map_of_the_current_folder(tmp_path):
    proj = tmp_path / 'proj'
    proj.mkdir()
    home = os.path.join(user_base(tmp_path), map_name(str(proj)))
    code, out, err = konvolut(tmp_path, 'init', cwd=str(proj))
    assert code == 0, err
    assert out.strip() == 'Created a new map in %s (sessions run in %s).' % (home, proj)
    assert read_config(home)['workdir'] == str(proj) and isinstance(read_config(home)['port'], int)
    assert not os.listdir(str(proj))                               # nothing in the project folder
    code, out, err = konvolut(tmp_path, 'status', cwd=str(proj))
    assert code == 0 and '  map folder: %s\n  project folder: %s\n' % (home, proj) in out
    # --project names the same map from anywhere; init --workdir X is the map of X
    code, out, err = konvolut(tmp_path, '--project', str(proj), 'status')
    assert code == 0 and '  map folder: %s\n' % home in out
    other = tmp_path / 'other'
    other.mkdir()
    code, out, err = konvolut(tmp_path, 'init', '--workdir', str(other), cwd=str(proj))
    other_home = os.path.join(user_base(tmp_path), map_name(str(other)))
    assert code == 0 and out.startswith('Created a new map in %s' % other_home)
    assert read_config(other_home)['workdir'] == str(other) and read_config(other_home)['port'] != \
        read_config(home)['port']
    code, out, err = konvolut(tmp_path, '--project', str(proj), 'init', '--workdir', str(other))
    assert code == 1 and 'different folders' in err
    code, out, err = konvolut(tmp_path, '--home', str(tmp_path / 'h'), '--project', str(proj), 'status')
    assert code == 2 and 'either --home or --project' in err
    code, out, err = konvolut(tmp_path, '--project', cwd=str(proj))
    assert code == 2 and '--project needs a folder' in err


def test_status_of_a_folder_without_a_map_creates_nothing(tmp_path):
    proj = tmp_path / 'proj'
    proj.mkdir()
    code, out, err = konvolut(tmp_path, 'status', cwd=str(proj))
    home = os.path.join(user_base(tmp_path), map_name(str(proj)))
    assert code == 0 and '  map folder: %s (there is no map for the project %s yet' % (home, proj) in out
    assert not os.path.exists(home)


def test_a_project_folder_without_a_map_never_reaches_another_map(tmp_path):
    """A project folder without a map has only the default port, which another map may be running on:
    status asks nothing, and the commands that act on a map refuse instead of acting on that other map."""
    seen = []

    class OtherMap(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{}')
        do_POST = do_GET

        def log_message(self, *a):
            pass

    other = http.server.ThreadingHTTPServer(('127.0.0.1', 0), OtherMap)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    proj = tmp_path / 'b'
    proj.mkdir()
    home = os.path.join(user_base(tmp_path), map_name(str(proj)))
    port = str(other.server_address[1])
    try:
        for argv in (['focus', 'first'], ['move', 'left'], ['stop'], ['conclude', 'Beds go south.']):
            code, out, err = konvolut(tmp_path, '--project', str(proj), *argv, KONVOLUT_PORT=port, TOPIC_ID='first')
            assert (code, err) == (1, 'There is no map for the project %s yet: konvolut start creates it.\n' % proj)
        code, out, err = konvolut(tmp_path, '--project', str(proj), 'status', KONVOLUT_PORT=port)
        assert (code, out) == (0, '  map folder: %s (there is no map for the project %s yet: konvolut start creates '
                                  'it)\n' % (home, proj))
    finally:
        other.shutdown()
        other.server_close()
    assert seen == [] and not os.path.exists(home)


def test_help_opens_no_map(tmp_path):
    """The usage comes first, even where the map of the current folder would be refused."""
    proj = tmp_path / 'proj'
    proj.mkdir()
    write_config(os.path.join(user_base(tmp_path), map_name(str(proj))), workdir='/p/elsewhere')
    for argv in (['help'], ['--help'], [], ['no-such-command'], ['--project', str(proj), 'help']):
        code, out, err = konvolut(tmp_path, *argv, cwd=str(proj))
        assert (code, err) == (2, '') and out.startswith('Usage: konvolut'), argv


def test_a_command_refuses_the_map_of_another_project_with_the_same_name(tmp_path):
    proj = tmp_path / 'proj'
    proj.mkdir()
    home = os.path.join(user_base(tmp_path), map_name(str(proj)))
    write_config(home, workdir='/p/elsewhere')
    code, out, err = konvolut(tmp_path, 'status', cwd=str(proj))
    assert code == 1 and err.strip() == (
        'The map folder %s belongs to the project /p/elsewhere, not to %s (their names coincide). '
        'Use --home to give this project another folder.' % (home, proj))
    code, out, err = konvolut(tmp_path, '--home', home, 'status', cwd=str(proj))
    assert code == 0 and '  project folder: /p/elsewhere\n' in out
    code, out, err = konvolut(tmp_path, 'status', cwd=str(proj), KONVOLUT_HOME=home)
    assert code == 0


def test_install_links_the_command_into_the_users_bin_folder(tmp_path):
    link = str(tmp_path / 'user' / '.local' / 'bin' / 'konvolut')
    code, out, err = konvolut(tmp_path, 'install', PATH='/usr/bin:/bin')
    assert code == 0, err
    assert os.path.islink(link) and os.path.realpath(link) == os.path.realpath(EXE)
    assert 'rm %s' % link in out
    assert 'export PATH="$HOME/.local/bin:$PATH"' in out             # ~/.local/bin is not on that PATH
    p = subprocess.run([link, 'help'], capture_output=True, text=True, timeout=60,
                       env=clean_env(str(tmp_path / 'h'), HOME=str(tmp_path / 'user')))
    assert p.returncode == 2 and p.stdout.startswith('Usage: konvolut')
    code, out, err = konvolut(tmp_path, 'install', PATH=os.path.dirname(link) + ':/usr/bin:/bin')
    assert code == 0 and out.startswith('Already installed') and 'export PATH' not in out


def test_install_leaves_a_file_of_its_own_alone(tmp_path):
    bin_dir = tmp_path / 'user' / '.local' / 'bin'
    bin_dir.mkdir(parents=True)
    (bin_dir / 'konvolut').write_text('#!/bin/sh\necho mine\n')
    code, out, err = konvolut(tmp_path, 'install')
    assert code == 1 and str(bin_dir / 'konvolut') in err and 'nothing was changed' in err
    assert (bin_dir / 'konvolut').read_text() == '#!/bin/sh\necho mine\n'
    (bin_dir / 'konvolut').unlink()
    os.symlink('/p/elsewhere/bin/konvolut', str(bin_dir / 'konvolut'))      # a link to another checkout
    code, out, err = konvolut(tmp_path, 'install')
    assert code == 1 and os.readlink(str(bin_dir / 'konvolut')) == '/p/elsewhere/bin/konvolut'


def test_an_instance_keeps_the_project_it_was_found_from(tmp_path):
    home = str(tmp_path / 'h')
    assert Instance(home, env={}).project is None
    assert Instance(home, env={}, project='/p/myproject').project == '/p/myproject'
