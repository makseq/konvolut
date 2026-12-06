"""How a topic session is started: the claude command line, and the per-topic settings file
that adds this map's hooks and permission rules to the owner's own Claude Code settings."""
import json
import os
import re
import shlex
import subprocess
import sys

from . import context, sessions
from .storage import atomic_write

SESSION_COMMANDS = ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'keep', 'archive', 'confirm', 'restore',
                    'inbox', 'note', 'new', 'read')

# The Claude Code mod that lists the map's topics when "#" is typed in the prompt box (claude_mod/hooks/register.ts);
# the files a session loads, its test stays in the repository.
MOD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'claude_mod')
MOD_FILES = ('.claude-plugin/plugin.json', 'hooks/hooks.json', 'hooks/register.ts', 'hooks/times.ts')

# Keeps a failed claude start visible instead of closing the session at once.
PAUSE_ON_ERROR = ('"$@"; s=$?; if [ "$s" -ne 0 ]; then '
                  'printf "\\nThe command exited with code %s. Press Enter to close this session.\\n" "$s"; '
                  'read -r _; fi')


def installed_version(program):
    """The version of the claude program ("2.1.332"), or None when it cannot be read."""
    try:
        r = subprocess.run([program, '--version'], capture_output=True, text=True, timeout=15,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r'\s*(\d+\.\d+\.\d+)', r.stdout or '')
    return m.group(1) if m and r.returncode == 0 else None


def first_prompt_arg(text):
    text = (text or '').strip()
    # claude would read a prompt starting with "-" as an option, one starting with "/" or "!" as
    # a slash command or a shell command, and a lone word such as "update" as a sub-command
    if text.startswith(('-', '/', '!')) or not re.search(r'\s', text):
        return 'First thought on this topic:\n' + text
    return text


def claude_command(inst, t, startup, settings, with_prompt=True):
    if sessions.session_exists(inst.session_dir(), t['session']):
        cmd = [inst.claude, '--resume', t['session']]
        new = False
    else:
        cmd = [inst.claude, '-n', t['label'], '--session-id', t['session']]
        new = True
    # --add-dir: the session may read the history files without permission prompts; --plugin-dir: the mod of the
    # topic list (install_mod), for this process only; --settings adds this topic's hooks and permission rules to
    # the owner's own settings
    cmd += ['--add-dir', inst.history_dir, '--append-system-prompt-file', startup, '--plugin-dir', inst.claude_mod_dir,
            '--settings', settings]
    if new and with_prompt and (t.get('first_prompt') or '').strip():
        cmd.append(first_prompt_arg(t['first_prompt']))
    return cmd


def topic_command(inst, t, with_prompt=True):
    """argv and extra environment for a topic tab (writes its start-up text and settings file)."""
    env = {'TOPIC_ID': t['id'], 'TOPIC_TITLE': t['label'], 'KONVOLUT_HOME': inst.home}
    startup, settings = write_session_files(inst, t)
    real = claude_command(inst, t, startup, settings, with_prompt)
    if inst.test_cmd:
        # test mode: the would-be claude command goes along as "$@", so a test can see it in the tab
        return ['bash', '-c', inst.test_cmd, 'topic'] + real, env
    return ['bash', '-c', PAUSE_ON_ERROR, 'topic'] + real, env


def hook_command(inst, kind, tid, *extra):
    """A hook's shell command; it always exits 0 (run_hook does so for the program's own errors). Python itself
    exits 2 when the program file is gone (the checkout was moved), and exit code 2 refuses the tool call
    (PreToolUse), drops the owner's message (UserPromptSubmit) or keeps the agent working (Stop)."""
    return ' '.join(shlex.quote(p) for p in (sys.executable or 'python3', inst.executable, '--home', inst.home,
                                             kind, tid) + extra) + ' || true'


def settings_obj(inst, tid):
    allow = ['Bash(%s %s:*)' % (inst.executable, c) for c in SESSION_COMMANDS]
    allow += ['Read(/%s/**)' % inst.cards_dir, 'Read(/%s/**)' % inst.history_dir]
    return {
        'hooks': {
            'SessionStart': [{'hooks': [{'type': 'command', 'command': hook_command(inst, 'hook-start', tid),
                                         'timeout': 10}]}],
            # MARK_ARG: the message leaves its mark for the map, as these settings also have the Stop hooks
            'UserPromptSubmit': [{'hooks': [{'type': 'command', 'timeout': 5,
                                             'command': hook_command(inst, 'hook-prompt', tid, context.MARK_ARG)}]}],
            # the end of the agent's answer, for the map; StopFailure: the turn ended on an API error
            'Stop': [{'hooks': [{'type': 'command', 'command': hook_command(inst, 'hook-stop', tid), 'timeout': 5}]}],
            'StopFailure': [{'hooks': [{'type': 'command', 'command': hook_command(inst, 'hook-stop', tid),
                                        'timeout': 5}]}],
            # the agent asks the owner something: a question, a plan to approve, a permission dialog of any tool
            'PreToolUse': [{'matcher': '|'.join(context.ASK_TOOLS),
                            'hooks': [{'type': 'command', 'command': hook_command(inst, 'hook-ask', tid),
                                       'timeout': 5}]}],
            'PermissionRequest': [{'hooks': [{'type': 'command', 'command': hook_command(inst, 'hook-ask', tid),
                                              'timeout': 5}]}],
        },
        'permissions': {'allow': allow},
    }


def install_mod(inst):
    """run/claude-mod/ holds the mod's files as this checkout has them. A file is written only when its content
    differs: every session started with --plugin-dir watches the folder and reloads the mod at a change, and they
    all share it. What a session writes there itself (.claude-plugin/types/) is left alone."""
    for rel in MOD_FILES:
        with open(os.path.join(MOD_DIR, *rel.split('/')), encoding='utf-8') as f:
            text = f.read()
        dst = os.path.join(inst.claude_mod_dir, *rel.split('/'))
        try:
            with open(dst, encoding='utf-8') as f:
                if f.read() == text:
                    continue
        except (OSError, ValueError):
            pass
        atomic_write(dst, text)


def write_session_files(inst, t):
    """run/startup/<id>.md and run/settings/<id>.json for a topic tab, and the mod; returns both paths."""
    sp = os.path.join(inst.startup_dir, t['id'] + '.md')
    gp = os.path.join(inst.settings_dir, t['id'] + '.json')
    atomic_write(sp, context.startup_text(inst, t))
    atomic_write(gp, json.dumps(settings_obj(inst, t['id']), ensure_ascii=False, indent=1) + '\n')
    install_mod(inst)
    return sp, gp
