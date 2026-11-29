"""The konvolut command line.

  konvolut [--home PATH] init [--workdir PATH]
  konvolut [--home PATH] start | stop | status
  konvolut [--home PATH] move left|right|up|down | focus TOPIC_ID | new-form | focus-map
  konvolut [--home PATH] serve | session-file PATH [TOPIC_ID] | print-command TOPIC_ID
  konvolut term-attach TOPIC_ID TOKEN      (run by ttyd for a frame of the page; home from $KONVOLUT_HOME)
  konvolut [--home PATH] hook-start TOPIC_ID | hook-prompt TOPIC_ID [mark] | hook-stop TOPIC_ID | hook-ask TOPIC_ID
  konvolut [--home PATH] conclude|debt|done|drop|defer|reopen|note|new ...   (for a topic session)
  konvolut [--home PATH] read [TOPIC_ID] ...                                 (a topic's own Claude Code conversation)
  konvolut [--home PATH] migrate extract|check|apply|install-skill ...       (bring an old session in)
"""
import os
import re
import shlex
import sys
import urllib.error

from .config import Instance, resolve_home, write_default_config
from .errors import KonvolutError

USAGE = '''Usage: konvolut [--home PATH] COMMAND
  init [--workdir PATH]          create a map in the home folder (start does it too)
  start | stop | status          the map server, the terminal and the map window
  move left|right|up|down        move to the neighbouring topic
  focus TOPIC_ID                 make a topic current, for example: konvolut focus garden
  new-form                       open the new-topic form on the canvas
  focus-map                      give the keyboard to the map (terminal in the map window)
  print-command TOPIC_ID         the claude command a tab of this topic runs
Bringing an old Claude Code session into the map (the konvolut-migrate skill runs these):
  migrate extract SESSION [--out DIR]   turns and readable chunks of a session file or session id
  migrate check DIR                     validate DIR/plan.json against the turns and the map, show the changes
  migrate apply DIR [--workdir PATH]    write the plan into the map
  migrate install-skill                 copy the skill into your Claude Code skills folder
For a topic session (the topic comes from $TOPIC_ID):
  conclude "text" | debt "text" | done N | drop N | defer N YYYY-MM-DD | reopen N
  note TOPIC_ID "text" | new "name" ["first thought"] [--mode all|conclusions|sometimes|none]
  read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]   a topic's own conversation
  read [TOPIC_ID] --agents | --agent AGENT_ID [--grep TEXT] [--page N]            the helpers of that conversation
The home folder is --home, else $KONVOLUT_HOME, else ~/.local/share/konvolut.'''

SESSION_COMMANDS = ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'note', 'new')


def split_home(argv):
    """(home argument or None, the rest of argv); --home may come before the command."""
    home = None
    rest = list(argv)
    while rest and (rest[0] == '--home' or rest[0].startswith('--home=')):
        if '=' in rest[0]:
            home = rest.pop(0).split('=', 1)[1]
        else:
            rest.pop(0)
            if not rest:
                raise KonvolutError('--home needs a folder.')
            home = rest.pop(0)
    return home, rest


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        home_arg, argv = split_home(argv)
    except KonvolutError as e:
        sys.stderr.write(str(e) + '\n')
        return 2
    cmd = argv[0] if argv else ''
    args = argv[1:]

    if cmd in ('hook-start', 'hook-prompt', 'hook-stop', 'hook-ask'):
        from .context import MARK_ARG, run_hook
        tid = args[0] if args else os.environ.get('TOPIC_ID', '')
        run_hook(lambda: Instance(resolve_home(home_arg)), cmd, tid, MARK_ARG in args[1:])    # never returns

    try:
        inst = Instance(resolve_home(home_arg))
        return dispatch(inst, cmd, args)
    except KonvolutError as e:
        sys.stderr.write(str(e) + '\n')
        return 1
    except (OSError, ValueError) as e:
        sys.stderr.write('Failed: %s\n' % e)
        return 1


def dispatch(inst, cmd, args):
    if cmd in SESSION_COMMANDS:
        from .commands import run_command
        print(run_command(inst, [cmd] + args))
        return 0
    if cmd == 'read':
        from .reader import run
        sys.stdout.buffer.write(run(inst, args).encode('utf-8'))
        sys.stdout.flush()
        return 0
    if cmd == 'init':
        from .state import init_home
        workdir = os.getcwd()
        if args[:1] == ['--workdir'] and len(args) > 1:
            workdir = args[1]
        elif args:
            raise KonvolutError('Usage: konvolut init [--workdir PATH]')
        if write_default_config(inst.home, workdir):
            inst = Instance(inst.home)
        made = init_home(inst)
        print(('Created a new map in %s (sessions run in %s).' if made else
               'There is a map in %s already (sessions run in %s).') % (inst.home, inst.workdir))
        return 0
    if cmd in ('start', 'stop', 'status', 'new-form', 'focus-map'):
        from . import desktop
        if cmd == 'start':
            if write_default_config(inst.home, os.getcwd()):
                inst = Instance(inst.home)
            return desktop.start(inst)
        return {'stop': desktop.stop, 'status': desktop.status, 'new-form': desktop.new_form,
                'focus-map': desktop.focus_map}[cmd](inst)
    if cmd == 'term-attach':
        from .terminal import attach
        return attach(inst, args)
    if cmd in ('move', 'focus'):
        from .desktop import api_post
        if cmd == 'move':
            if args[:1] not in (['left'], ['right'], ['up'], ['down']):
                print('Usage: konvolut move left|right|up|down')
                return 2
            body = {'dir': args[0], 'source': 'terminal'}
        else:
            if not args or not re.fullmatch(r'[a-z0-9_]+', args[0]):
                print('Usage: konvolut focus TOPIC_ID, for example: konvolut focus garden')
                return 2
            body = {'id': args[0], 'source': 'terminal'}
        try:
            print(api_post(inst, '/api/' + cmd, body))
        except (OSError, urllib.error.URLError) as e:
            print('The map server does not answer at %s: %s' % (inst.url, e))
            return 1
        return 0
    if cmd == 'migrate':
        from .migrate import run
        return run(inst, args, lambda home: Instance(resolve_home(home)))
    if cmd == 'serve':
        from .server import serve
        serve(inst)
        return 0
    if cmd == 'session-file' and args:
        from .desktop import first_session_file
        first_session_file(inst, args[0], args[1] if len(args) > 1 else None)
        return 0
    if cmd == 'print-command' and args:
        from . import claude
        from .state import MapState, topics_by_id
        by_id = topics_by_id(MapState(inst).load())
        if args[0] not in by_id:
            raise KonvolutError('No such topic: %s' % args[0])
        t = by_id[args[0]]
        startup, settings = claude.write_session_files(inst, t)
        print(shlex.join(claude.claude_command(inst, t, startup, settings)))
        return 0
    print(USAGE)
    return 2
