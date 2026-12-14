"""Everything this program knows about Claude Code's own session files.

Claude Code keeps each conversation as a JSON-lines file in
<projects dir>/<project folder>/<session id>.jsonl, where the project folder is the working
directory with every character other than a Latin letter or digit replaced by "-". This
format is not documented and may change with any Claude Code update; all knowledge of it
lives in this module, so a change has to be followed here only.

What is read: what the owner typed in each turn and the agent's final text reply of that turn.
Tool calls, tool results, meta entries, reminders, command echoes and side chains are skipped;
an automatic summary of an earlier part of the conversation is marked as such. The same parser
serves the Conversation tab, `konvolut migrate extract` and `konvolut read`. The helpers
(subagents) of a session have files of their own, read by a separate parser (see "Helpers" below).

The shapes this relies on (as of Claude Code 2.1):

- an owner message is an entry {"type": "user", "uuid", "timestamp", "message": {"content"}}
  whose "origin" is missing or {"kind": "human"}; content is a string or a list of blocks
  ("text", "image"; a list with a "tool_result" block is a tool result, not the owner). A message
  of images only is a turn too.
- a message the owner typed while the agent was working, and which the agent got in the middle
  of its work, is not a user entry but {"type": "attachment", "attachment": {"type":
  "queued_command", "commandMode": "prompt", "origin": {"kind": "human"} (or missing), "prompt":
  string or blocks, "timestamp"}}. It is added to the turn it arrived in, with its time. (A
  queued message delivered after the agent stopped is an ordinary user entry.)
- the end of each stretch of the agent's work is an entry {"type": "system", "subtype":
  "turn_duration"}. When the agent works again before the owner's next message (woken by
  background work that finished: a user entry of origin {"kind": "task-notification"}, or by a
  message of another session: origin {"kind": "peer"}), what it writes then is a later report of
  the same turn and is appended to the reply under "[later HH:MM]". Files of versions without
  turn_duration: a task notification (or a user entry whose text starts with
  "<task-notification>") after the agent has written something starts the later report.
- an automatic summary after a compaction may begin with a few lines of its own and carry
  <system-reminder> blocks; both are left out.
- when the owner stops the agent with Esc, Claude Code runs no hook (Stop does not fire) but writes a
  user entry (not a side chain, no "origin", stamped with the moment of the interrupt) whose content
  is one text block starting with "[Request interrupted by user": "[Request interrupted by user]" or
  "[Request interrupted by user for tool use]". The map takes it for "the agent has stopped" until an
  owner message or an assistant entry follows it (interrupted_at); the summary a later /compact writes
  is not an owner message there. From a real file: such an entry at 11:39:14.053Z, the owner's next
  message at 11:39:14.205Z.
- a tool call's result is a user entry {"type": "user", "timestamp", "message": {"content": [{"type":
  "tool_result", "tool_use_id", "content", "is_error"?}]}, "toolUseResult": R} (R: what the tool returned,
  a dict, a list or a string); the call itself is a block {"type": "tool_use", "id", "name", "input"} of an
  assistant entry. The id is the "tool_use_id" a PreToolUse hook gets.
- a question to the owner (AskUserQuestion, ExitPlanMode) waits until its tool call has a result: answered,
  refused ("clarify"), stopped with Esc (is_error, followed by an interrupt entry) or, after the tab was closed
  and the session resumed, a placeholder result Claude Code writes on resume. So the result with the id is
  the end of the wait, whatever it says (question_answered). Records are written in batches (every 100 ms)
  and a tool starts before the rest of its message is written, so a later assistant entry proves nothing.
  A permission dialog of another tool has no id in its hook input, and nothing is written when the owner
  allows it: the first result of a call of that tool made before the dialog ends that wait, once the tool
  has run. The result of a call made by a subagent goes to the subagent's own file, not read here. In
  real files (versions 2.1.300 to 2.1.332): 106 such questions, all in the main conversation, each with
  exactly one result; at most 12.9 KB was written while one was open, but one result alone was 633 KB, so
  the file is read from where it ended when the question was asked.
- background work (background_tasks). It is launched by a tool result, R being a dict and the result not
  is_error: R.backgroundTaskId (Bash: run in the background, or moved there by its timeout or otherwise);
  R.taskId with a number R.timeoutMs (Monitor; 0 for a persistent one); R.status "async_launched" with
  R.agentId (an agent) or with R.taskType "local_workflow" and R.taskId (a workflow); R.success true with
  R.resumedAgentId or R.revivedAgentId (SendMessage woke a stopped agent: the id runs again). An MCP tool call
  moved to the background has no field: R is a list of text blocks, and the text starts 'MCP tool "NAME" is
  still running after 120s. It was moved to the background as task ID'.
  It ends with a notice whose text starts with <task-notification>, has one or more <task-id>ID</task-id>
  and a <status> (completed, failed, killed, stopped; a resumed session also writes one "stopped" notice for
  the tasks of the previous process, with ids such as "__orphan_summary__:shell" that are no tasks), or for a
  Monitor an <event>[Monitor expired ...]</event> (older versions: "[Monitor timed out ..."); other Monitor
  events end nothing. A notice counts in three
  entries only: a user entry (origin {"kind": "task-notification"}, or older files: none), an attachment
  {"type": "queued_command", "commandMode": "task-notification", "prompt"}, or {"type": "queue-operation",
  "operation": "enqueue", "content"} (sometimes the only copy, when the turn or the session ended first);
  copies inside API request records, prompt snapshots, hook records and tool results are ignored. TaskStop
  writes no notice for most tasks: its R {task_id, task_type} ends the task. A notice can be written before
  its launch result, so times are compared, not places in the file. Nothing survives the Claude Code
  process: the count takes only tasks launched after the session's last start. In 789 real files 8,438 of
  8,450 launches had such an end.

Writing (`konvolut migrate apply` seeds a topic's session with its imported conversation): Claude
Code resumes a file written by hand (tested with 2.1.332): one user record and one assistant record
per turn, each pointing to the one before by "parentUuid", timestamps strictly increasing. Every
record the import writes carries the extra field IMPORT_FIELD (Claude Code ignores it and only
appends to the file, so it stays), which tells the reader those turns from what the owner wrote later
in the same session; files of older imports, without the field, are recognised by OLD_IMPORT_NOTE at
the start of each imported message. The session's name is a record {"type": "custom-title",
"customTitle", "sessionId"} with one {"type": "agent-name", "agentName", "sessionId"} next to it, as
`claude -n NAME` writes them. A probe with 2.1.332: a seeded file with these two records only at its
start resumed and answered from its imported turns, Claude Code appended both records again with the
same name, and its session picker (claude --resume) listed a 290 KB seeded file under that name.

Helpers (as of Claude Code 2.1.332): every helper the agent starts (the Agent tool, or a workflow) has
its own file <session dir>/<session id>/subagents/agent-<id>.jsonl; the helpers of a workflow run are
in subagents/workflows/<run id>/agent-<id>.jsonl, next to the run's journal.jsonl, which is not a
helper. An optional agent-<id>.meta.json next to the file holds {"agentType", "description",
"workflowPhase", ...}. Every user and assistant record of a helper file has "isSidechain": true. The
first user record is the helper's task; a workflow helper first gets the relayed request of the
owner and then the computed task (WF_TASK), whose text follows WF_TASK_START with every line indented
by two spaces. Tool results are user records with tool_result blocks. A message the agent that runs
the helper sends it (SendMessage) is either a user record with "isMeta": true and origin {"kind":
"coordinator"}, whose text starts "The coordinator sent a message while you were working:", or an
attachment {"type": "queued_command", "origin": {"kind": "coordinator"}, "isMeta": true, "prompt"}
with the time on the record; a message of another session has origin {"kind": "peer"} in either
shape. Other isMeta records (task notifications, notes) are skipped. When a helper's own context is
compacted, the automatic summary (isCompactSummary, as in a session file) becomes one "note" step. The report is the
helper's text after its last tool call, or, when that call is StructuredOutput (a workflow helper with
an output schema), the input of that call. Records of other types (api-request, data-flow-records,
...) are skipped.
"""
import datetime
import json
import os
import re
import shutil
import uuid

from .storage import file_sig

SUMMARY_PREFIX = 'This session is being continued from a previous conversation'
TASK_NOTIFICATION = '<task-notification>'
SKIP_PREFIXES = ('<command-name>', '<command-message>', '<command-args>', '<local-command-', '<system-reminder>',
                 '<bash-input>', '<bash-stdout>', '<bash-stderr>', TASK_NOTIFICATION, '[Request interrupted',
                 'Caveat:')
INTERRUPT_PREFIX = '[Request interrupted by user'
QUEUED_MARK = '[sent while the agent was working%s]'     # %s: ", HH:MM" or nothing
LATER_MARK = '[later%s]'                                  # %s: " HH:MM" or nothing
IMPORT_FIELD = 'konvolutImport'                           # the field on every record an import writes
OLD_IMPORT_NOTE = '[Imported by Konvolut'                 # the start of every message older imports wrote
FALLBACK_VERSION = '2.1.332'                              # "version" of written records if the installed one is unknown
HELPER_FILE = re.compile(r'agent-(.+)\.jsonl')
WF_TASK = '[Workflow harness — computed task]'
WF_TASK_START = 'The computed task text follows:\n'
STRUCTURED_OUTPUT = 'StructuredOutput'
HELPER_MESSAGE_KINDS = ('coordinator', 'peer')          # origins of a message another agent sends a helper
TOOL_FIELDS = ('command', 'file_path', 'pattern', 'url', 'description', 'prompt', 'query')
TOOL_LINE = 160                                           # characters of the one line shown for a tool call
HELPER_SUMMARY_NOTE = '(the helper\'s context was compacted here: its automatic summary of its earlier work is skipped)'


def folder_name(workdir):
    """The name of the folder Claude Code keeps the sessions started in `workdir` in."""
    return re.sub(r'[^A-Za-z0-9]', '-', workdir)


def project_dir(projects_root, workdir):
    """The folder with the session files of the project in `workdir`."""
    return os.path.join(projects_root, folder_name(workdir))


def session_path(session_dir, session_id):
    return os.path.join(session_dir, session_id + '.jsonl')


def session_exists(session_dir, session_id):
    """True when Claude Code has a conversation with this id (then it is resumed, not started)."""
    return os.path.exists(session_path(session_dir, session_id))


SESSION_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def delete_session(session_dir, session_id):
    """Removes Claude Code's files of a session from the project's folder: its conversation (<id>.jsonl) and the folder
    of its helpers and tool results (<id>/), so `claude --resume` no longer offers it. Anything that is not a session
    id touches no file. True when there was a conversation file."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return False
    path = session_path(session_dir, session_id)
    had = os.path.isfile(path)
    if had:
        os.remove(path)
    folder = os.path.join(session_dir, session_id)
    if os.path.isdir(folder) and not os.path.islink(folder):
        shutil.rmtree(folder)
    return had


def local_ts(ts):
    """A session timestamp (UTC, ISO 8601 with Z) as local time YYYY-MM-DDTHH:MM:SS."""
    try:
        return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone().strftime('%Y-%m-%dT%H:%M:%S')
    except (ValueError, AttributeError):
        return ts or ''


def hhmm(ts):
    """HH:MM of a local time as local_ts gives it ('' if there is none)."""
    return ts[11:16] if len(ts) >= 16 and ts[10] == 'T' else ''


def _at(ts, sep):
    h = hhmm(ts)
    return sep + h if h else ''


def images_note(n):
    return '[image]' if n == 1 else '[%d images]' % n


def _blocks_text(content):
    """(text, number of images) of a string or a list of content blocks; None for a tool result."""
    if isinstance(content, str):
        return content.strip(), 0
    if not isinstance(content, list):
        return None
    blocks = [b for b in content if isinstance(b, dict)]
    if any(b.get('type') == 'tool_result' for b in blocks):
        return None
    text = '\n'.join(b.get('text') or '' for b in blocks if b.get('type') == 'text')
    return text.strip(), sum(1 for b in blocks if b.get('type') == 'image')


def _kind(origin):
    return origin.get('kind') if isinstance(origin, dict) else None


def _owner_entry(e):
    """(text, images, is a summary) of a user entry that starts a turn, or None.
    A message of images only gets a placeholder text."""
    if e.get('isMeta') or _kind(e.get('origin')) not in (None, 'human'):
        return None
    got = _blocks_text((e.get('message') or {}).get('content'))
    if got is None:
        return None
    text, images = got
    if not text and not images:
        return None
    summary = bool(e.get('isCompactSummary')) or text.startswith(SUMMARY_PREFIX)
    if summary:
        text = _clean_summary(text)
    elif text.startswith(SKIP_PREFIXES):
        return None
    return (text or images_note(images)), images, summary


def _clean_summary(text):
    i = text.find(SUMMARY_PREFIX)
    text = text[i:] if i > 0 else text
    return re.sub(r'<system-reminder>.*?</system-reminder>\s*', '', text, flags=re.S).strip()


def _is_wake(e):
    """A user entry that wakes the agent after background work finished."""
    if _kind(e.get('origin')) == 'task-notification':
        return True
    got = _blocks_text((e.get('message') or {}).get('content'))
    return bool(got) and not e.get('isMeta') and got[0].startswith(TASK_NOTIFICATION)


def _queued_owner_message(a):
    """(text, images) of a queued_command attachment the owner typed while the agent worked, or None."""
    if not isinstance(a, dict) or a.get('type') != 'queued_command':
        return None
    if a.get('commandMode') not in (None, 'prompt') or _kind(a.get('origin')) not in (None, 'human'):
        return None
    got = _blocks_text(a.get('prompt'))
    if not got or not (got[0] or got[1]) or got[0].startswith(SKIP_PREFIXES):
        return None
    return got[0] or images_note(got[1]), got[1]


def _finish(t):
    user = t['user']
    for ts, text in t['queued']:
        user += '\n\n' + QUEUED_MARK % _at(ts, ', ') + ' ' + text
    out = []
    for i, (wake, parts) in enumerate(t['segs']):
        if not parts:
            continue
        text = '\n\n'.join(parts)
        out.append(text if i == 0 else LATER_MARK % _at(wake, ' ') + '\n\n' + text)
    return {'uuid': t['uuid'], 'ts': t['ts'], 'user': user, 'reply': '\n\n'.join(out), 'summary': t['summary'],
            'images': t['images'], 'queued': len(t['queued']), 'base': t['user'],
            'imported': t['imported'] or t['user'].startswith(OLD_IMPORT_NOTE)}


def iter_turns(lines):
    """The owner's turns of a session file (an iterable of its lines), one at a time, in file order:
    {uuid, ts, user, reply, summary, images, queued, base, imported}. "user" includes the messages queued
    during the turn, "base" is the message that started it, "imported": an import wrote the turn (see
    seeded_session). Reads one line at a time."""
    cur = None
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get('isSidechain'):
            continue
        typ = e.get('type')
        if typ == 'user':
            got = _owner_entry(e)
            if got:
                if cur is not None:
                    yield _finish(cur)
                cur = {'uuid': e.get('uuid') or '', 'ts': local_ts(e.get('timestamp')), 'user': got[0],
                       'images': got[1], 'summary': got[2], 'queued': [], 'segs': [], 'wake': None,
                       'stopped': False, 'imported': IMPORT_FIELD in e}
            elif cur is not None and cur['segs'] and not cur['wake'] and (cur['stopped'] or _is_wake(e)):
                cur['wake'] = local_ts(e.get('timestamp')) or '-'
        elif typ == 'system':
            if cur is not None and cur['segs'] and e.get('subtype') == 'turn_duration':
                cur['stopped'] = True
        elif typ == 'attachment':
            q = _queued_owner_message(e.get('attachment'))
            if q is None:
                continue
            ts = local_ts((e.get('attachment') or {}).get('timestamp') or e.get('timestamp'))
            if cur is None:
                cur = {'uuid': e.get('uuid') or '', 'ts': ts, 'user': q[0], 'images': q[1], 'summary': False,
                       'queued': [], 'segs': [], 'wake': None, 'stopped': False, 'imported': False}
            else:
                cur['queued'].append((ts, q[0]))
                cur['images'] += q[1]
        elif typ == 'assistant' and cur is not None:
            content = (e.get('message') or {}).get('content')
            if not isinstance(content, list):
                continue
            if not cur['segs'] or cur['wake'] or cur['stopped']:
                # the agent works again after it stopped or was woken: a later report starts
                cur['segs'].append((cur['wake'] or local_ts(e.get('timestamp')) or '-', []))
                cur['wake'], cur['stopped'] = None, False
            parts = cur['segs'][-1][1]
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get('type') == 'tool_use':
                    del parts[:]          # only the text after the last tool call is the reply
                elif b.get('type') == 'text' and (b.get('text') or '').strip():
                    parts.append(b['text'].strip())
    if cur is not None:
        yield _finish(cur)


def _read_turns(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return list(iter_turns(f))


def read_turns(path, cache=None):
    """[{uuid, ts, user, reply, summary, images, queued, base, imported}] of one session file in time order; []
    if there is none.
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


# ---------- reading: has the owner just interrupted the agent ----------

def _tail_lines(path, tail_bytes):
    """The whole lines of the last tail_bytes of a file."""
    with open(path, 'rb') as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - tail_bytes))
        lines = f.read().decode('utf-8', errors='replace').split('\n')
    return lines[1:] if size > tail_bytes else lines     # the first line of a tail is cut


def _entry(line):
    try:
        e = json.loads(line)
    except ValueError:
        return None
    return e if isinstance(e, dict) and not e.get('isSidechain') else None


def _is_interrupt(e):
    got = _blocks_text((e.get('message') or {}).get('content')) if e.get('type') == 'user' else None
    return bool(got) and got[0].startswith(INTERRUPT_PREFIX)


def interrupted_at(path, tail_bytes=262144):
    """Epoch seconds of the owner's last interrupt (Esc) of the agent, when neither an owner message (a
    compaction's summary is none) nor an assistant entry came after it; None otherwise and for a missing file.
    Reads only the end of the file and parses only the lines that can be an interrupt, and those after the
    last one."""
    try:
        lines = _tail_lines(path, tail_bytes)
    except OSError:
        return None
    for i in range(len(lines) - 1, -1, -1):
        if INTERRUPT_PREFIX not in lines[i]:
            continue
        e = _entry(lines[i])
        if not e or not _is_interrupt(e):
            continue
        for line in lines[i + 1:]:
            n = _entry(line)
            o = _owner_entry(n) if n and n.get('type') == 'user' else None
            if n and n.get('type') == 'assistant' or o and not o[2]:
                return None
        return _epoch(e.get('timestamp'))
    return None


def last_interrupt_at(path, tail_bytes=262144):
    """Epoch seconds of the owner's last interrupt (Esc) of the agent in the session file, whatever came after it;
    None for none and for a file that cannot be read. Only the end of the file is read."""
    try:
        lines = _tail_lines(path, tail_bytes)
    except (OSError, TypeError, ValueError):
        return None
    for line in reversed(lines):
        e = _entry(line) if INTERRUPT_PREFIX in line else None
        if e and _is_interrupt(e):
            return _epoch(e.get('timestamp'))
    return None


def _epoch(ts):
    try:
        return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp()
    except (ValueError, AttributeError):
        return None


def _tool_results(e):
    """The tool_result blocks of a user entry ([] for any other entry)."""
    content = (e.get('message') or {}).get('content') if e.get('type') == 'user' else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and b.get('type') == 'tool_result']


# ---------- reading: has the owner answered the agent's question ----------

def question_answered(path, since, tool_use_id=None, tool_name=None, subagent=False, offset=None, margin=262144):
    """True when the session file shows the end of a wait for the owner that began at `since` (epoch seconds):
    the result of the tool call `tool_use_id`, or, without an id (a permission dialog), a result after `since`
    of a call of `tool_name` made before it. A subagent's dialog, and a missing file, give False: its result
    is not in this file. The file is read from `margin` bytes before `offset` (its size when the wait began;
    None: the end of the file) on, and only the lines that can matter are parsed."""
    if subagent or not (tool_use_id or tool_name):
        return False
    needle = (tool_use_id or tool_name).encode()
    calls = set()                   # ids of the calls of tool_name made before the dialog
    try:
        with open(path, 'rb') as f:
            size = f.seek(0, os.SEEK_END)
            start = max(0, min(size if offset is None else offset, size) - margin)
            f.seek(start)
            if start:
                f.readline()        # cut
            for raw in f:
                if needle not in raw and (tool_use_id or b'tool_result' not in raw):
                    continue
                e = _entry(raw.decode('utf-8', errors='replace'))
                if not e:
                    continue
                if e.get('type') == 'assistant' and not tool_use_id:
                    ts = _epoch(e.get('timestamp'))
                    content = (e.get('message') or {}).get('content')
                    if ts is not None and ts <= since and isinstance(content, list):
                        calls.update(b.get('id') for b in content if isinstance(b, dict) and
                                     b.get('type') == 'tool_use' and b.get('name') == tool_name)
                    continue
                for b in _tool_results(e):
                    if tool_use_id and b.get('tool_use_id') == tool_use_id:
                        return True
                    if not tool_use_id and b.get('tool_use_id') in calls and (_epoch(e.get('timestamp')) or 0) >= since:
                        return True
    except OSError:
        pass
    return False


# ---------- reading: background work that is still running ----------

TASK_ID_RX = re.compile(r'<task-id>([^<]*)</task-id>')
# at the start of the result's text, so a result that only quotes such a text (a search in a session file) is none
MCP_TASK_RX = re.compile(r'MCP tool "[^"\n]+" [^\n]{0,80}?It was moved to the background as task ([a-z0-9]+)')
MONITOR_ENDS = ('<event>[Monitor expired', '<event>[Monitor timed out')    # the second: older versions (2.1.269)
# a line that can launch or end a task holds one of these (lines are tested before they are parsed: a single
# line can hold megabytes, and the copies of the requests sent to the API are never parsed)
TASK_MARKS = (b'backgroundTaskId', b'timeoutMs', b'async_launched', b'resumedAgentId', b'revivedAgentId', b'task_type',
              b'moved to the background as task', TASK_NOTIFICATION.encode())
API_COPY = b'{"type":"api-request'


def _launched(e, results):
    """[(task id, True)] of the background tasks a tool result launches, [(task id, False)] of those it ends
    (TaskStop)."""
    if any(b.get('is_error') for b in results):
        return []
    r = e.get('toolUseResult')
    if isinstance(r, dict):
        if isinstance(r.get('task_id'), str) and isinstance(r.get('task_type'), str):
            return [(r['task_id'], False)]
        ids = [r.get('backgroundTaskId')]                                                  # Bash
        if type(r.get('timeoutMs')) in (int, float):
            ids.append(r.get('taskId'))                                                    # Monitor
        if r.get('status') == 'async_launched':
            ids.append(r.get('agentId'))                                                   # an agent
            ids.append(r.get('taskId') if r.get('taskType') == 'local_workflow' else None)  # a workflow
        if r.get('success') is True:
            ids += [r.get('resumedAgentId'), r.get('revivedAgentId')]                     # SendMessage woke one
        return [(i, True) for i in dict.fromkeys(ids) if isinstance(i, str) and i]
    if not isinstance(r, list):
        return []
    out = []                                                                               # an MCP tool call
    for b in results:
        got = _blocks_text(b.get('content'))
        m = MCP_TASK_RX.match(got[0]) if got else None
        if m:
            out.append((m.group(1), True))
    return out


def _notice(e):
    """The text of a task notice (one of the three entries that carry one), or None."""
    typ = e.get('type')
    if typ == 'user':
        got = _blocks_text((e.get('message') or {}).get('content'))
        text = got[0] if got else None
    elif typ == 'attachment':
        a = e.get('attachment') or {}
        got = _blocks_text(a.get('prompt')) if a.get('type') == 'queued_command' and \
            a.get('commandMode') == 'task-notification' else None
        text = got[0] if got else None
    elif typ == 'queue-operation' and e.get('operation') == 'enqueue':
        text = e.get('content') if isinstance(e.get('content'), str) else None
    else:
        return None
    return text if text and text.lstrip().startswith(TASK_NOTIFICATION) else None


def task_changes(e):
    """[(task id, True for a launch or False for an end)] of one session entry. (A resumed session's notice also
    names ids such as "__orphan_summary__:shell": never launched, so they change no count.)"""
    results = _tool_results(e)
    if results:
        return _launched(e, results)
    text = _notice(e)
    if text is None or ('<status>' not in text and not any(m in text for m in MONITOR_ENDS)):
        return []
    return [(i, False) for i in TASK_ID_RX.findall(text)]


def background_tasks(path, since, offset=0, cache=None):
    """How many background tasks of the session in `path` are running: launched at or after `since` (epoch
    seconds of the start of the session's Claude Code process; no task outlives its process) and not ended
    since. The file is read from `offset` (its size at that start) on, or from its beginning when it is
    smaller now; with a cache dict only what was appended since the last call is read, whole lines only."""
    cache = {} if cache is None else cache
    try:
        st = os.stat(path)
    except OSError:
        cache.pop(path, None)
        return 0
    size, c = st.st_size, cache.get(path)
    if not c or c['key'] != (st.st_ino, since, offset) or size < c['pos']:
        c = cache[path] = {'key': (st.st_ino, since, offset), 'pos': offset if offset <= size else 0, 'open': {},
                           'end': {}}
    if size > c['pos']:
        try:
            with open(path, 'rb') as f:
                f.seek(c['pos'])
                for raw in f:
                    if not raw.endswith(b'\n'):
                        break                   # still being written: read it when it is whole
                    c['pos'] += len(raw)
                    if raw.startswith(API_COPY) or not any(m in raw for m in TASK_MARKS):
                        continue
                    e = _entry(raw.decode('utf-8', errors='replace'))
                    ts = _epoch(e.get('timestamp')) if e else None
                    if ts is None:
                        continue
                    for tid, launch in task_changes(e):
                        seen = c['open' if launch else 'end']
                        seen[tid] = max(ts, seen.get(tid, ts))
        except OSError:
            pass
    return sum(1 for tid, ts in c['open'].items() if ts >= since and ts > c['end'].get(tid, float('-inf')))


# ---------- reading: the helpers (subagents) of a session ----------

def _read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _str(v):
    return v.strip() if isinstance(v, str) else ''


def helper_files(session_dir, session_id):
    """The helpers of a session, [{id, path, meta, run, type, phase, description}] in file-name order: meta is
    the parsed meta.json or {}, run the workflow run id (the folder name) or None, type, phase and description
    come from meta ('' when missing)."""
    root = os.path.join(session_dir, session_id, 'subagents')
    out = []
    for folder, subs, names in os.walk(root):
        subs.sort()
        run = os.path.basename(folder) if os.path.basename(os.path.dirname(folder)) == 'workflows' else None
        for name in sorted(names):
            m = HELPER_FILE.fullmatch(name)
            if not m:
                continue
            meta = _read_json(os.path.join(folder, 'agent-%s.meta.json' % m.group(1)))
            out.append({'id': m.group(1), 'path': os.path.join(folder, name), 'meta': meta, 'run': run,
                        'type': _str(meta.get('agentType')), 'phase': _str(meta.get('workflowPhase')),
                        'description': _str(meta.get('description'))})
    return out


def tool_line(name, inp):
    """'→ Name: short input' for one tool call: the first meaningful field of the input (TOOL_FIELDS), else the
    input as compact JSON; on one line, cut to about TOOL_LINE characters."""
    short = next((inp[k] for k in TOOL_FIELDS if _str(inp.get(k))), None) if isinstance(inp, dict) else None
    if short is None:
        short = json.dumps(inp, ensure_ascii=False, separators=(',', ':')) if inp else ''
    short = re.sub(r'\s*\n\s*', ' ', short).strip()
    line = '→ %s: %s' % (name or '?', short) if short else '→ %s' % (name or '?')
    return line if len(line) <= TOOL_LINE else line[:TOOL_LINE - 1].rstrip() + '…'


def _dedent(text):
    return '\n'.join(s[2:] if s.startswith('  ') else s for s in text.split('\n')).strip()


def _helper_message(r):
    """A user record or queued_command attachment that carries a message another agent sent the helper."""
    return (isinstance(r, dict) and r.get('type') in ('user', 'queued_command')
            and _kind(r.get('origin')) in HELPER_MESSAGE_KINDS)


def read_helper(path):
    """What one helper did: {task, steps, report, start, end, tools}. steps is [(kind, ts, text)] in file order,
    kind 'text' (the helper's own text), 'tool' (one line per tool call), 'message' (a further message from
    the agent that runs it) or 'note' (HELPER_SUMMARY_NOTE where its context was compacted); start, end and ts are local times, tools the number of tool calls. For a workflow
    helper the task is the computed task only. Reads one line at a time; side-chain records are what it reads."""
    pre, task, steps, after, structured = [], None, [], [], None
    start = end = ''
    tools = 0
    working = False
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            typ = e.get('type') if isinstance(e, dict) else None
            if typ == 'attachment' and _helper_message(e.get('attachment')):
                typ, content, meta = 'user', e['attachment'].get('prompt'), False
            elif typ in ('user', 'assistant'):
                content = (e.get('message') or {}).get('content')
                meta = e.get('isMeta') and not _helper_message(e)
            else:
                continue
            ts = local_ts(e.get('timestamp'))
            if ts:
                start, end = start or ts, ts
            if typ == 'user':
                got = None if meta else _blocks_text(content)
                if not got or not got[0] or got[0].startswith(SKIP_PREFIXES):
                    continue
                if e.get('isCompactSummary') or got[0].startswith(SUMMARY_PREFIX):
                    if working:
                        steps.append(('note', ts, HELPER_SUMMARY_NOTE))
                    continue
                if working:
                    steps.append(('message', ts, got[0]))
                    after, structured = [], None
                elif got[0].startswith(WF_TASK) and WF_TASK_START in got[0]:
                    task = _dedent(got[0].split(WF_TASK_START, 1)[1])
                else:
                    pre.append(got[0])
                continue
            if not isinstance(content, list):
                continue
            working = True
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get('type') == 'tool_use':
                    tools += 1
                    steps.append(('tool', ts, tool_line(b.get('name'), b.get('input'))))
                    after = []
                    structured = b.get('input') if b.get('name') == STRUCTURED_OUTPUT else None
                elif b.get('type') == 'text' and _str(b.get('text')):
                    steps.append(('text', ts, b['text'].strip()))
                    after.append(b['text'].strip())
    if structured is not None:
        report = json.dumps(structured, ensure_ascii=False, indent=1)
    else:
        report = '\n\n'.join(after)
    return {'task': task if task is not None else '\n\n'.join(pre), 'steps': steps, 'report': report,
            'start': start, 'end': end, 'tools': tools}


# ---------- writing: a session that holds turns of an earlier conversation ----------

def seeded_session(session_id, cwd, version, pairs, title=None, now=None):
    """The text of a session file that Claude Code resumes as a conversation of `pairs`, [(owner text, reply,
    mark)] in time order; `mark`, a non-empty dict, goes into IMPORT_FIELD of both records of its pair. Every
    reply must hold some text. Only text is written: no tool calls, no images. With a `title` the file starts
    with the records that name the session, as `claude -n TITLE` would.

    The replies carry no "model". Claude Code 2.1.332 restores the model of a resumed session from its newest
    assistant record that names one (it skips records without a model and those of the "<synthetic>" model),
    unless a model was chosen at the start (--model, ANTHROPIC_MODEL): a probe resumed, without --model, a file
    whose first reply named claude-haiku-4-5-20251001 and whose last reply named no model; the answer came from
    claude-haiku-4-5-20251001 only (modelUsage of --output-format json) and knew both turns. A reply naming a
    model would therefore force that model on every topic opened later; without one, a seeded topic opens on
    the owner's own default model (and from then on Claude Code restores the model the owner used in it)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    start = now - datetime.timedelta(milliseconds=2 * len(pairs) + 1)
    lines, parent = [], None
    if title:
        lines.append(json.dumps({'type': 'custom-title', 'customTitle': title, 'sessionId': session_id},
                                ensure_ascii=False))
        lines.append(json.dumps({'type': 'agent-name', 'agentName': title, 'sessionId': session_id},
                                ensure_ascii=False))
    for i, (user, reply, mark) in enumerate(pairs):
        for k, (role, text) in enumerate((('user', user), ('assistant', reply))):
            ts = start + datetime.timedelta(milliseconds=2 * i + k)
            rid = str(uuid.uuid4())
            e = {'parentUuid': parent, 'isSidechain': False, 'type': role, 'uuid': rid,
                 'timestamp': ts.isoformat(timespec='milliseconds').replace('+00:00', 'Z'), 'userType': 'external',
                 'cwd': cwd, 'sessionId': session_id, 'version': version, IMPORT_FIELD: dict(mark)}
            if role == 'user':
                e['message'] = {'role': 'user', 'content': text.strip()}
            else:
                e['message'] = {'id': 'msg_konvolut_' + uuid.uuid4().hex[:24], 'type': 'message', 'role': 'assistant',
                                'content': [{'type': 'text', 'text': text.strip()}], 'stop_reason': 'end_turn',
                                'stop_sequence': None, 'usage': {'input_tokens': 0, 'output_tokens': 0}}
            lines.append(json.dumps(e, ensure_ascii=False))
            parent = rid
    return '\n'.join(lines) + '\n' if lines else ''
