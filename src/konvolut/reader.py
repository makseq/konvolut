"""konvolut read: the original Claude Code conversation of a topic and the helpers (subagents) of that
conversation, as readable text for a topic session, page by page; and with --card all that holds now on a
topic's card, as the asking session may see it.

  konvolut read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]
  konvolut read [TOPIC_ID] --agents [--grep TEXT] [--page N]
  konvolut read [TOPIC_ID] --agent AGENT_ID [--grep TEXT] [--page N]
  konvolut read [TOPIC_ID] --card [--page N]

TOPIC_ID defaults to $TOPIC_ID. A session (with $TOPIC_ID) may read the conversation of its own topic and of
the topics it sees everything in, and the card of its own topic and of every topic it has a link to (as the
link shows it); the owner's shell (without $TOPIC_ID) every topic, a card as under "sees everything". The
owner's latest message to the session widens that until the next one: a topic it refers to (#id, #id:all, ...)
is read as a link of the reference's mode would show it (grant), the conversation only under #id:all. This
keeps the link modes meaningful; it is not a security boundary. The session file format is known to
sessions.py only; the card's texts are made by context.card_view. The other topics' items a session is shown
with --card are added to its delivery record (context.register), so it is told when one stops holding: only
those its link itself shows, none for a topic only a grant lets it read.
"""
import contextlib
import datetime
import itertools
import json
import os
import re
import shlex

from . import context, sessions
from .config import resolve_home
from .context import history_file
from .errors import KonvolutError
from .state import MODE_ORDER, MODES, MapState, topics_by_id

# Claude Code (2.1.332) shows at most 30 000 bytes of a command's output inline; a page, its header line
# included, stays under PAGE_BYTES of UTF-8 (Cyrillic takes 2 bytes a character)
PAGE_BYTES = 24000
REPORT_CHARS = 600          # of a helper's report in the --agents list
LINE_CHARS = 160            # of a description made from the first line of a task
MIN_PREFIX = 4              # characters of a helper id that --agent needs at least
SUMMARY_MARK = ('(automatic summary of the earlier part, not the owner\'s words; skipped: the earlier turns '
                'are above)')
VALUED = ('--turns', '--grep', '--since', '--page', '--agent')
NOT_NOTED = 'Konvolut could not note what was shown, so these items may be sent again as new.'

USAGE = '''Usage:
  konvolut read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]
  konvolut read [TOPIC_ID] --agents [--grep TEXT] [--page N]
  konvolut read [TOPIC_ID] --agent AGENT_ID [--grep TEXT] [--page N]
  konvolut read [TOPIC_ID] --card [--page N]
TOPIC_ID is this topic ($TOPIC_ID) when left out. The default page is the last (newest) one; with --card the
first one.'''


def _parse(args):
    opts = {'tid': None, 'agents': False, 'card': False}
    i = 0
    while i < len(args):
        a = args[i]
        name, eq, val = a.partition('=')
        if name in VALUED:
            if not eq:
                if i + 1 >= len(args):
                    raise KonvolutError(USAGE)
                i += 1
                val = args[i]
            opts[name[2:]] = val
        elif a in ('--agents', '--card'):
            opts[a[2:]] = True
        elif a.startswith('-') or opts['tid'] is not None:
            raise KonvolutError(USAGE)
        else:
            opts['tid'] = a
        i += 1
    helpers = opts['agents'] or 'agent' in opts
    if (opts['agents'] and 'agent' in opts) or (helpers and ('turns' in opts or 'since' in opts)) or \
            (opts['card'] and (helpers or any(k in opts for k in ('turns', 'since', 'grep')))):
        raise KonvolutError(USAGE)
    return opts


def _who(t):
    return '"%s" (%s)' % (t['label'], t['id'])


def grant(inst, me, tid):
    """The mode in which the owner's latest message to the session of topic me refers to topic tid (#tid,
    #tid:all, ...: context.message_refs), or None (no reference, no grants file, or one that cannot be read)."""
    try:
        with open(context.grants_path(inst, me), encoding='utf-8') as f:
            g = json.load(f)
    except (OSError, ValueError):
        return None
    m = g.get(tid) if isinstance(g, dict) else None
    return m if m in MODES else None


def _check_access(st, by_id, me, tid, granted=None):
    """A session may read its own topic, the topics it sees everything in, and one the owner's latest message
    refers to with #tid:all (granted: grant())."""
    if not me or tid == me or granted == 'full_history':
        return
    link = next((l for l in st['links'] if l['from'] == me and l['to'] == tid), None)
    if link and link['mode'] == 'full_history':
        return
    why = ('the link from %s to it is "%s"' % (_who(by_id[me]), MODES.get(link['mode'], link['mode'])) if link
           else '%s has no link to it' % _who(by_id[me]))
    raise KonvolutError('Topic %s cannot be read from here: %s; only this topic, the topics it sees everything in, '
                        'and a topic the owner\'s latest message refers to with #%s:all can be read.'
                        % (_who(by_id[tid]), why, tid))


def _when(ts):
    return (ts or '')[:16].replace('T', ' ')


def _span(start, end):
    if not end or end[:16] == start[:16]:
        return _when(start)
    return _when(start) + '–' + (end[11:16] if end[:10] == start[:10] else _when(end))


def _one_line(text, n):
    s = ' '.join((text or '').split())
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def _has(needle, *texts):
    return any(needle in (t or '').casefold() for t in texts)


# ---------- the conversation ----------

def _turn(n, r):
    owner = SUMMARY_MARK + r['user'][len(r['base']):] if r['summary'] else r['user']
    head = '## Turn %d' % n + (' · ' + _when(r['ts']) if r['ts'] else '')
    if r['imported']:
        head += ' · imported from an earlier conversation'
    return head, owner, r['reply'] or '(no text)'


def _pieces(blocks):
    """The blocks with the blank line between them, as pieces that pages keep whole when they fit."""
    return [b + '\n' for b in blocks[:-1]] + blocks[-1:]


def _is_date(s):
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', s):
        return False
    try:
        datetime.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def conversation(path, opts):
    """(the selected turns as pieces of the rendered text, one per turn, how many are selected, how many there
    are)."""
    turns = sessions.read_turns(path)
    lo, hi = 1, len(turns)
    if 'turns' in opts:
        m = re.fullmatch(r'(\d+)(?:-(\d+))?', opts['turns'].strip())
        if not m or int(m.group(1)) < 1 or (m.group(2) and int(m.group(2)) < int(m.group(1))):
            raise KonvolutError('--turns takes a turn number or a range, for example --turns 3 or --turns 3-7.')
        lo = int(m.group(1))
        hi = int(m.group(2)) if m.group(2) else lo
    since = opts.get('since')
    if since is not None and not _is_date(since):
        raise KonvolutError('--since takes a date as YYYY-MM-DD, for example --since 2026-03-01.')
    needle = opts['grep'].casefold() if 'grep' in opts else None
    blocks = []
    for n, r in enumerate(turns, 1):
        if not lo <= n <= hi or (since and not (re.match(r'\d{4}-\d\d-\d\d', r['ts']) and r['ts'][:10] >= since)):
            continue
        head, owner, answer = _turn(n, r)
        if needle is not None and not _has(needle, owner, r['reply']):
            continue
        blocks.append('%s\n\n**Owner:** %s\n\n**Answer:** %s\n' % (head, owner, answer))
    return _pieces(blocks), len(blocks), len(turns)


# ---------- the helpers ----------

def _kind(h):
    if h['run']:
        return 'workflow %s' % h['run'] + (', phase %s' % h['phase'] if h['phase'] else '')
    return h['type'] or 'helper'


def _description(h, d):
    first = next((s for s in d['task'].split('\n') if s.strip()), '')
    return h['description'] or _one_line(first, LINE_CHARS) or '(no description)'


def _plural(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else 's')


def helper_list(helpers, opts):
    """(the helpers as pieces of the rendered list, one per helper, how many are selected, how many there are),
    ordered by start time."""
    needle = opts['grep'].casefold() if 'grep' in opts else None
    rows = sorted(((h, sessions.read_helper(h['path'])) for h in helpers), key=lambda x: (x[1]['start'], x[0]['id']))
    blocks = []
    for h, d in rows:
        if needle is not None and not _has(needle, h['description'], d['task'], d['report']):
            continue
        blocks.append('## %s · %s · %s\nDescription: %s\nTool calls: %d\nReport: %s\n'
                      % (h['id'], _span(d['start'], d['end']) or '(no time)', _kind(h), _description(h, d), d['tools'],
                         _one_line(d['report'], REPORT_CHARS) or '(none)'))
    return _pieces(blocks), len(blocks), len(rows)


def find_helper(helpers, key, t):
    exact = [h for h in helpers if h['id'] == key]
    if exact:
        return exact[0]
    if len(key) < MIN_PREFIX:
        raise KonvolutError('Give the helper id or at least its first %d characters.' % MIN_PREFIX)
    hits = [h for h in helpers if h['id'].startswith(key)]
    if not hits:
        raise KonvolutError('The conversation of topic %s has no helper %s; --agents lists its helpers.'
                            % (_who(t), key))
    if len(hits) > 1:
        raise KonvolutError('%d helpers of topic %s start with %s: %s. Give more characters.'
                            % (len(hits), _who(t), key, ', '.join(h['id'] for h in hits)))
    return hits[0]


def helper_transcript(h, opts):
    """The rendered transcript of one helper: task, steps, report."""
    d = sessions.read_helper(h['path'])
    needle = opts['grep'].casefold() if 'grep' in opts else None
    steps = [s for s in d['steps'] if needle is None or _has(needle, s[2])]
    parts, last = [], None
    for kind, ts, text in steps:
        if kind == 'message':
            text = '**Message%s:** %s' % (' (%s)' % _when(ts) if ts else '', text)
        # consecutive tool calls go one per line, everything else is a paragraph of its own
        parts.append(('' if last is None else '\n' if kind == last == 'tool' else '\n\n') + text)
        last = kind
    body = ''.join(parts)
    return ('%s · %s · %s · %s\n\n## Task\n\n%s\n\n## Steps\n\n%s\n\n## Report\n\n%s\n'
            % (_kind(h), _description(h, d), _span(d['start'], d['end']) or '(no time)',
               _plural(d['tools'], 'tool call'),
               d['task'] or '(none)', body or ('(no step matches)' if needle is not None else '(none)'),
               d['report'] or '(none)'))


# ---------- pages ----------

def split_pages(pieces, header):
    """The bodies of the pages of the text ''.join(pieces): header(k, n) is the header line of page k of n;
    every page, its header line and line break included, is at most PAGE_BYTES of UTF-8. A piece (a turn, a
    helper) that fits on a page is not split, so a page starts at the head of a turn; a longer piece is split
    at line breaks, a longer line between characters. The bodies join back to the text exactly."""
    big = 10 ** len(str(max(sum(len(p.encode('utf-8')) for p in pieces), 1))) - 1     # more pages than there can be
    room = PAGE_BYTES - len(header(big - 1, big).encode('utf-8')) - 1
    if room < 1000:
        raise KonvolutError('The search text is too long for the page header; give a shorter one.')
    bodies, cur, size = [], [], 0
    for piece in pieces:
        n = len(piece.encode('utf-8'))
        if size + n > room and cur:
            bodies.append(''.join(cur))
            cur, size = [], 0
        if n <= room:
            cur.append(piece)
            size += n
            continue
        for line in piece.splitlines(keepends=True):
            raw = line.encode('utf-8')
            if size + len(raw) > room and cur:
                bodies.append(''.join(cur))
                cur, size = [], 0
            while len(raw) > room:
                cut = room
                while raw[cut] & 0xC0 == 0x80:      # not inside a character
                    cut -= 1
                bodies.append(raw[:cut].decode('utf-8'))
                raw = raw[cut:]
            cur.append(raw.decode('utf-8'))
            size += len(raw)
    if cur:
        bodies.append(''.join(cur))
    return bodies or ['']


def _header(what, cmd):
    def header(k, n):
        s = '# %s: page %d of %d.' % (what, k, n)
        if k > 1:
            s += ' Previous page: `%s`.' % shlex.join(cmd + ['--page', str(k - 1)])
        if k < n:
            s += ' Next page: `%s`.' % shlex.join(cmd + ['--page', str(k + 1)])
        return s
    return header


def page(text, what, cmd, want, first=False):
    """(page `want` of the text ''.join(text) with its header line, where its body starts and ends in that text).
    Without want the last page, or with first the first one."""
    header = _header(what, cmd)
    bodies = split_pages(text, header)
    n = len(bodies)
    if want is None:
        k = 1 if first else n
    elif not re.fullmatch(r'\d+', want.strip()) or not 1 <= int(want) <= n:
        raise KonvolutError('There %s: --page takes a number from 1 to %d.' % ('is 1 page' if n == 1 else
                                                                               'are %d pages' % n, n))
    else:
        k = int(want)
    start = sum(len(b) for b in bodies[:k - 1])
    return header(k, n) + '\n' + bodies[k - 1], start, start + len(bodies[k - 1])


# ---------- the card ----------

def _card_mode(st, by_id, me, tid, granted=None):
    """(how a --card view shows topic tid to the asker, the mode of its link to the topic or None): None for a
    session's own topic, else the more seeing of its link (any mode will do) and the grant of the owner's latest
    message (granted: grant()); the owner's shell sees every topic as under "sees everything"."""
    if not me:
        return 'full_history', None
    if tid == me:
        return None, None
    link = next((l['mode'] for l in context.out_links(st, me, by_id) if l['to'] == tid), None)
    if link is None and granted is None:
        raise KonvolutError('Topic %s cannot be read from here: %s has no link to it; only this topic, the topics it '
                            'has a link to, and a topic the owner\'s latest message refers to (#%s) can be read with '
                            '--card.' % (_who(by_id[tid]), _who(by_id[me]), tid))
    return min((m for m in (link, granted) if m), key=MODE_ORDER.get), link


def card(inst, st, me, tid, cmd, want, granted=None):
    """The page of the --card view; a session's record gets the other topics' items whose lines are whole on it,
    of the kinds its link itself shows (a wider view that the grant of the owner's latest message gives (granted)
    shows more, which the link would not send and so must not mark as sent). Its lock is held from before the
    cards are read until then, so a hook cannot tell the session meanwhile that one of them stopped holding and see
    it put back. When the lock cannot be taken or the record cannot be written, the page comes all the same, with
    a line that says so. A topic only a grant lets the session read is not noted at all, and has no such line."""
    by_id = topics_by_id(st)
    mode, link = _card_mode(st, by_id, me, tid, granted)
    note = bool(me) and (mode is None or link is not None)
    kinds = None if mode is None else {'full_history': 'cd', 'conclusions_only': 'c'}.get(link, '')
    noted = note
    with contextlib.ExitStack() as held:
        if note:
            try:
                held.enter_context(context.record_lock(inst))
            except Exception:   # noqa: BLE001 - busy: the page is made without it and nothing is noted
                noted = False
        # shown as the grant, not the link, has it: the view says so
        wider = bool(me) and mode is not None and (link is None or MODE_ORDER[mode] < MODE_ORDER[link])
        what, lines, refs = context.card_view(inst, st, tid, me, mode, wider)
        pieces = [line + '\n' for line in lines]
        text, start, end = page(pieces, what, cmd + ['--card'], want, first=True)
        if noted:
            # a line is shown when its text is whole on the page: one that fills the page leaves its line break
            # to the next
            ends = list(itertools.accumulate(len(p) for p in pieces))
            shown = [ref for i, ref in refs if start <= ends[i] - len(pieces[i]) and ends[i] - 1 <= end
                     and (kinds is None or ref[0] in kinds)]
            try:
                # the own topic's view (mode None) shows the linked topics' items cut, as a start text does
                context.register(inst, me, shown, whole=mode is not None)
            except Exception:   # noqa: BLE001 - the page is made: the session gets it
                noted = False
    return text + ('' if noted or not note else NOT_NOTED + '\n')


# ---------- the command ----------

def run(inst, args, env=None):
    """The text konvolut read prints, or KonvolutError with one plain line (the usage for wrong arguments)."""
    env = os.environ if env is None else env
    opts = _parse(args)
    st = MapState(inst).load()
    by_id = topics_by_id(st)
    me = env.get('TOPIC_ID', '')
    if me and me not in by_id:
        raise KonvolutError('Topic %s is not on the map.' % me)
    tid = opts['tid'] or me
    if not tid:
        raise KonvolutError(USAGE)
    if tid not in by_id:
        raise KonvolutError('There is no topic with id "%s". There are: %s.' % (tid, ', '.join(sorted(by_id))))
    # the page commands name this map when the command would not find it by itself (the owner's --home)
    cmd = [inst.executable] + ([] if resolve_home(None, env) == inst.home else ['--home', inst.home]) + ['read', tid]
    granted = grant(inst, me, tid) if me and tid != me else None
    if opts['card']:
        return card(inst, st, me, tid, cmd, opts.get('page'), granted)
    _check_access(st, by_id, me, tid, granted)
    t = by_id[tid]
    sdir = inst.session_dir()
    path = sessions.session_path(sdir, t['session']) if t.get('session') else None
    if not path or not os.path.exists(path):
        h = history_file(inst, tid)
        raise KonvolutError('Topic %s has no conversation of its own yet%s.'
                            % (_who(t), '; its earlier conversation is in %s' % h if h else ''))
    if opts['agents'] or 'agent' in opts:
        helpers = sessions.helper_files(sdir, t['session'])
        if not helpers:
            return 'The conversation of topic %s has no helpers.\n' % _who(t)
        if opts['agents']:
            text, got, total = helper_list(helpers, opts)
            what = 'Helpers of the conversation of topic %s, %d of %d' % (_who(t), got, total)
            cmd.append('--agents')
        else:
            h = find_helper(helpers, opts['agent'], t)
            text, got = [helper_transcript(h, opts)], 1
            what = 'Helper %s of the conversation of topic %s' % (h['id'], _who(t))
            cmd += ['--agent', h['id']]
        if not got:
            return 'No helper of topic %s matches.\n' % _who(t)
    else:
        text, got, total = conversation(path, opts)
        if not got:
            return 'No turn of the conversation of topic %s matches (it has %s).\n' % (_who(t), _plural(total, 'turn'))
        what = 'Conversation of topic %s, %d of %s' % (_who(t), got, _plural(total, 'turn'))
        for k in ('turns', 'since'):
            if k in opts:
                cmd += ['--' + k, opts[k]]
    if 'grep' in opts:
        cmd += ['--grep', opts['grep']]
    return page(text, what, cmd, opts.get('page'))[0]
