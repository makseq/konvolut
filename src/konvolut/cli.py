"""The konvolut command line.

  konvolut install                         (a link in ~/.local/bin, so that konvolut runs in any folder)
  konvolut [--home PATH | --project PATH] init [--workdir PATH]
  konvolut [--home PATH | --project PATH] start | stop | status
  konvolut [--home PATH | --project PATH] move left|right|up|down | focus TOPIC_ID | new-form | focus-map
  konvolut [--home PATH | --project PATH] serve | session-file PATH [TOPIC_ID] | print-command TOPIC_ID
  konvolut term-attach TOPIC_ID TOKEN      (run by ttyd for a frame of the page; home from $KONVOLUT_HOME)
  konvolut --home PATH hook-start TOPIC_ID | hook-prompt TOPIC_ID [mark] | hook-stop TOPIC_ID | hook-ask TOPIC_ID
  konvolut [--home PATH | --project PATH] conclude|debt|done|drop|defer|reopen|keep|archive|confirm|restore|inbox|
                                          note|new ...   (topic sessions)
  konvolut [--home PATH | --project PATH] read [TOPIC_ID] ...   (a topic's own Claude Code conversation, or its card)
  konvolut [--home PATH | --project PATH] migrate extract|check|apply|install-skill ...   (bring an old session in)

Which map a command uses is in config.py (choose_home, open_map); topic sessions, their hooks and the
terminal always get the map's own folder ($KONVOLUT_HOME or --home).
"""
import os
import re
import shlex
import sys
import urllib.error

from .config import REPO_EXECUTABLE, Instance, choose_home, open_map, write_default_config
from .errors import KonvolutError

USAGE = '''Usage: konvolut [--home PATH | --project PATH] COMMAND
  install                        make the konvolut command work in any folder (a link in ~/.local/bin)
  init [--workdir PATH]          create the map of this folder or of PATH (start does it too)
  start | stop | status          the map server, the terminal and the map window; status names the map folder
  move left|right|up|down        move to the neighbouring topic
  focus TOPIC_ID                 make a topic current, for example: konvolut focus garden
  new-form                       open the new-topic form on the canvas
  focus-map                      give the keyboard to the map (terminal in the map window)
  print-command TOPIC_ID         the claude command a tab of this topic runs
Bringing an old Claude Code session into the map (the konvolut-migrate skill runs these):
  migrate extract SESSION [--out DIR]   turns and readable chunks of a session file or session id
  migrate check DIR                     validate DIR/plan.json against the turns and the map, show the changes
  migrate apply DIR [--workdir PATH]    write the plan into the map (--home or --project may also follow)
  migrate install-skill                 copy the skill into your Claude Code skills folder
For a topic session (the topic comes from $TOPIC_ID):
  conclude "text" [--replaces N,M] | debt "text" | note TOPIC_ID "text"
  done N [--by check|build] | drop N [--by check] | defer N YYYY-MM-DD | reopen N   each with [--why "one line"]
  keep N --why "..." | archive N --why "..." [--by check] | confirm N --why "..." | restore N
  inbox N debt [--text "..."] | inbox N noted --why "..." | inbox N obsolete --why "..."
  new "name" ["first thought"] [--mode all|conclusions|sometimes|none]
  read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]   a topic's own conversation
  read [TOPIC_ID] --agents | --agent AGENT_ID [--grep TEXT] [--page N]            the helpers of that conversation
  read [TOPIC_ID] --card [--page N]                                               what holds now on a topic's card
The map: the folder given with --home; else the map of the project folder given with --project; else
$KONVOLUT_HOME (set in topic sessions); else the map of the current folder. The map of a project folder
lies in ~/.local/share/konvolut, in a folder named after the project's path (/p/myproject: p-myproject).'''

SESSION_COMMANDS = ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'keep', 'archive', 'confirm', 'restore',
                    'inbox', 'note', 'new')
# the commands main opens a map for; any other word (help, --help, nothing) prints the usage and opens none
MAP_COMMANDS = SESSION_COMMANDS + ('read', 'init', 'start', 'stop', 'status', 'move', 'focus', 'new-form',
                                   'focus-map', 'serve', 'session-file', 'print-command', 'term-attach')


def split_options(argv):
    """({"home": ..., "project": ...}, the rest of argv); --home and --project may come before the command."""
    opts = {'home': None, 'project': None}
    rest = list(argv)
    while rest and rest[0].split('=', 1)[0] in ('--home', '--project'):
        name, eq, value = rest.pop(0)[2:].partition('=')
        if not eq:
            if not rest:
                raise KonvolutError('--%s needs a folder.' % name)
            value = rest.pop(0)
        opts[name] = value
    if opts['home'] and opts['project']:
        raise KonvolutError('Give either --home or --project, not both.')
    return opts, rest


def init_workdir(args):
    """The folder of `init --workdir PATH`, or None."""
    if args[:1] == ['--workdir'] and len(args) > 1:
        return args[1]
    if args:
        raise KonvolutError('Usage: konvolut init [--workdir PATH]')
    return None


def install(env=None):
    """konvolut install: ~/.local/bin/konvolut becomes a link to bin/konvolut of this checkout. Returns the
    exit code."""
    env = os.environ if env is None else env
    bin_dir = os.path.expanduser(os.path.join('~', '.local', 'bin'))
    link = os.path.join(bin_dir, 'konvolut')
    if not os.path.isfile(REPO_EXECUTABLE):
        raise KonvolutError('konvolut install links the command of a checkout of the repository, and there is no '
                            '%s.' % REPO_EXECUTABLE)
    if os.path.islink(link) and os.path.realpath(link) == os.path.realpath(REPO_EXECUTABLE):
        print('Already installed: %s is a link to %s.' % (link, REPO_EXECUTABLE))
    elif os.path.lexists(link):
        raise KonvolutError('There is already %s, and it is not a link to %s: nothing was changed. If it is an '
                            'older konvolut, remove it (rm %s) and run konvolut install again.'
                            % (link, REPO_EXECUTABLE, link))
    else:
        os.makedirs(bin_dir, exist_ok=True)
        os.symlink(REPO_EXECUTABLE, link)
        print('Installed: %s is a link to %s, so the konvolut command works in any folder and git pull in the '
              'checkout updates it. To remove it: rm %s' % (link, REPO_EXECUTABLE, link))
    on_path = any(os.path.realpath(os.path.expanduser(d)) == os.path.realpath(bin_dir)
                  for d in env.get('PATH', '').split(os.pathsep) if d)
    if not on_path:
        print('%s is not on your PATH. Add this line to your shell profile (~/.bashrc, ~/.zshrc or ~/.profile) '
              'and open a new terminal:\n  export PATH="$HOME/.local/bin:$PATH"' % bin_dir)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        opts, argv = split_options(argv)
    except KonvolutError as e:
        sys.stderr.write(str(e) + '\n')
        return 2
    cmd = argv[0] if argv else ''
    args = argv[1:]

    def open_this(home=None, project=None):
        """The map this command uses: open_map, with --home or --project given after the command (migrate
        takes them there too) in place of the same one given before it."""
        return open_map(home or opts['home'], project or opts['project'])

    if cmd in ('hook-start', 'hook-prompt', 'hook-stop', 'hook-ask'):
        from .context import MARK_ARG, run_hook
        tid = args[0] if args else os.environ.get('TOPIC_ID', '')
        # the folder of --home too: hook-prompt removes the last message's grants before the map is opened
        run_hook(open_this, cmd, tid, MARK_ARG in args[1:], opts['home'])    # never returns

    try:
        if cmd == 'install' and not args:
            return install()
        if cmd == 'migrate':
            from .migrate import run
            # the map is opened inside, once its own --home or --project is known
            return run(None, args, open_this)
        if cmd not in MAP_COMMANDS:
            print(USAGE)
            return 2
        if cmd == 'init':
            workdir = init_workdir(args)
            if workdir and choose_home(opts['home'], opts['project'])[1]:
                # the map comes from a project folder: `init --workdir X` is the map of X
                if opts['project'] and os.path.abspath(opts['project']) != os.path.abspath(workdir):
                    raise KonvolutError('--project %s and --workdir %s name different folders: give one of them.'
                                        % (opts['project'], workdir))
                return dispatch(open_this(project=workdir), cmd, args)
        inst = open_this()
        if inst.project and cmd not in ('init', 'start') and not os.path.exists(inst.config_path):
            # no map for this project folder yet: nothing to act on, and its default port may be another map's
            if cmd == 'status':
                print('  map folder: %s (there is no map for the project %s yet: konvolut start creates it)'
                      % (inst.home, inst.project))
                return 0
            raise KonvolutError('There is no map for the project %s yet: konvolut start creates it.' % inst.project)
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
        # a map found from a project folder always belongs to that folder
        if write_default_config(inst.home, inst.project or init_workdir(args) or os.getcwd()):
            inst = Instance(inst.home, project=inst.project)
        made = init_home(inst)
        print(('Created a new map in %s (sessions run in %s).' if made else
               'There is a map in %s already (sessions run in %s).') % (inst.home, inst.workdir))
        return 0
    if cmd in ('start', 'stop', 'status', 'new-form', 'focus-map'):
        from . import desktop
        if cmd == 'start':
            if write_default_config(inst.home, inst.project or os.getcwd()):
                inst = Instance(inst.home, project=inst.project)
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
