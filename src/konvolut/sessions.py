"""Everything this program knows about Claude Code's own session files.

Claude Code keeps each conversation as a JSON-lines file in
<projects dir>/<project folder>/<session id>.jsonl, where the project folder is the working
directory with every character other than a Latin letter or digit replaced by "-". This
format is not documented and may change with any Claude Code update; all knowledge of it
lives in this module, so a change has to be followed here only.

What is read: what the owner typed in each turn and the agent's final text reply of that turn.
Tool calls, tool results, meta entries, reminders, command echoes and side chains are skipped;
an automatic summary of an earlier part of the conversation is marked as such.
"""
import datetime
import json
import os
import re

from .storage import file_sig

SUMMARY_PREFIX = 'This session is being continued from a previous conversation'
SKIP_PREFIXES = ('<command-name>', '<command-message>', '<command-args>', '<local-command-', '<system-reminder>',
                 '<bash-input>', '<bash-stdout>', '<bash-stderr>', '<task-notification>', '[Request interrupted',
                 'Caveat:')


def project_dir(projects_root, workdir):
    """The folder with the session files of the project in `workdir`."""
    return os.path.join(projects_root, re.sub(r'[^A-Za-z0-9]', '-', workdir))


def session_path(session_dir, session_id):
    return os.path.join(session_dir, session_id + '.jsonl')


def session_exists(session_dir, session_id):
    """True when Claude Code has a conversation with this id (then it is resumed, not started)."""
    return os.path.exists(session_path(session_dir, session_id))


def local_ts(ts):
    """A session timestamp (UTC, ISO 8601 with Z) as local time YYYY-MM-DDTHH:MM:SS."""
    try:
        return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone().strftime('%Y-%m-%dT%H:%M:%S')
    except (ValueError, AttributeError):
        return ts or ''


def _user_text(e):
    """The text the owner typed in a user entry, or None if the entry is not one."""
    if e.get('isMeta'):
        return None
    origin = e.get('origin')
    if isinstance(origin, dict) and origin.get('kind') not in (None, 'human'):
        return None
    content = (e.get('message') or {}).get('content')
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in content):
            return None
        text = '\n'.join(b.get('text') or '' for b in content if isinstance(b, dict) and b.get('type') == 'text')
    else:
        return None
    return (text or '').strip() or None


def _read_turns(path):
    turns, cur = [], None
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get('isSidechain'):
                continue
            typ = e.get('type')
            if typ == 'user':
                text = _user_text(e)
                if not text:
                    continue
                summary = bool(e.get('isCompactSummary')) or text.startswith(SUMMARY_PREFIX)
                if not summary and text.startswith(SKIP_PREFIXES):
                    continue
                cur = {'ts': local_ts(e.get('timestamp')), 'user': text, 'parts': [], 'summary': summary}
                turns.append(cur)
            elif typ == 'assistant' and cur is not None:
                content = (e.get('message') or {}).get('content')
                if not isinstance(content, list):
                    continue
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get('type') == 'tool_use':
                        cur['parts'] = []          # only the text after the last tool call is the reply
                    elif b.get('type') == 'text' and (b.get('text') or '').strip():
                        cur['parts'].append(b['text'].strip())
    return [{'ts': r['ts'], 'user': r['user'], 'reply': '\n\n'.join(r['parts']), 'summary': r['summary']}
            for r in turns]


def read_turns(path, cache=None):
    """[{ts, user, reply, summary}] of one session file in time order; [] if there is none.
    With a cache dict the file is parsed again only after it changed."""
    sig = file_sig(path)
    if not sig:
        return []
    if cache is not None:
        c = cache.get(path)
        if c and c[0] == sig:
            return c[1]
    try:
        turns = _read_turns(path)
    except OSError:
        return []
    if cache is not None:
        cache[path] = (sig, turns)
    return turns
