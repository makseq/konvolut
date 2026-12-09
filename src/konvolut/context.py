"""The texts a topic session receives.

  startup_text        short static text for --append-system-prompt-file: what the topic is,
                      how the map works, the card commands and when to use them
  session_start_text  SessionStart hook (start, resume, after compaction): the topic's fresh
                      card and what it sees in other topics
  prompt_delta_text   UserPromptSubmit hook: only what changed since the last delivery,
                      nothing at all when nothing changed
  refs_text           UserPromptSubmit hook, before the delta: the topics the owner's message refers to
                      (#id, #id:all, #id:conclusions, #id:sometimes), for that message only
  card_view           konvolut read [TOPIC_ID] --card (reader.py pages it): all that holds now on
                      a topic's card, as the asking session may see it

What a session has already been told is kept in run/delivered/<topic id>.json: {v, links, c, d, n, o}, see
delivered_now. A record older than DELIVERED_V gets what changed since its version once (update_lines),
with its next message or in its next SessionStart text (a compaction of a running session runs it too),
whichever comes first. Archived conclusions are never sent; decided notes are not listed. The own card is
read with cards.ready_card, so a number a session is shown is the one in the file. Every read-change-write
of a record holds record_lock (the hooks, the session commands' acknowledge, and `read --card` from before it
reads the cards until register has noted what it printed), taken before the cards' lock and never inside it.

A conclusion or a debt of a linked topic that the session was told of and that no longer holds there
(archived or replaced, closed or deferred, a debt reworded) is named once, with the next message or in a
SessionStart text that has a previous record (see _gone); so is a change of the topic's own card made by
someone else than the session's commands (see _own), and a link that was removed (see _unlinked). A key
leaves the record, or one that entered the own card goes into it, only when the whole line that names it is
in the printed text (_untold).

A reference changes no link and nothing in the delivery records. It leaves a grant in run/refs/<topic id>.json
(grants_path), which `read` honours until the session's next message (the hook removes it before anything else),
unless that message comes while the agent still works on the previous one (agent_busy): then they are joined.

The hooks also leave time marks for the map in run/activity/: <topic id>.prompt and .stop (epoch
seconds): when the owner last sent the session a message (UserPromptSubmit) and when the agent last
finished answering (Stop, or StopFailure when the turn ended on an API error). The message mark is left
only when the hook is called with MARK_ARG, which only settings that also have the Stop hooks pass: a
session started by an older version reads its hooks once, at its start, and would never clear it. A
session that starts or is resumed drops its message mark (SessionStart), so one closed in the middle
of an answer, or resumed after Esc, does not show as working.
<topic id>.ask (JSON {time, tool_use_id, tool_name, subagent, offset, session}): the agent asks the owner
something (PreToolUse of AskUserQuestion and ExitPlanMode, PermissionRequest of any tool); the session file, read
on from its size then (offset), tells when he has answered. <topic id>.start (JSON {time, offset, session}): when
the session's Claude Code process started or was resumed or cleared, or its conversation was forked (/bg: sent to a
background session), and the size of its session file then; background work of an earlier process is gone.
session: the id of the session file Claude Code was writing (after /clear or a fork it goes on in a new file under a
new id, not the topic's), or null. A spare process of the background service leaves no mark (foreign_start). Both
are made or dropped by the hooks only.
"""
import datetime
import json
import os
import re
import sys
import time

from . import cards, sessions
from .cards import DOT, ELLIPSIS, active_conclusions, load_card, open_debts, ready_card, undecided_notes
from .state import MODE_HOW, MODE_ORDER, MODES, MapState, topics_by_id
from .storage import WriteLock, atomic_write

# Claude Code cuts plain hook output at 10 000 characters, so a hook text stays under LIMIT:
# lists show their latest items, long items are cut, and the rest is pointed to with `read --card` (a list of
# what stopped holding shows its first items, and the rest follows with the next message).
LIMIT = 9000
CAPS = {'own': (10, 420), 'debts': (15, 300), 'notes': (10, 300), 'link': (5, 260), 'link_debts': (6, 200),
        'gone': (8, 240), 'changed': (10, 240)}
SEP = ' ' + DOT + ' '
# The version of the delivery records: a record without "v" was written before the cards had numbers, fates and
# the commands that use them; one of version 2 before a session was told what stops holding, and it has no
# "o". Its session is told what changed since once (update_lines) with its next message or SessionStart text.
DELIVERED_V = 3


def _caps(scale):
    return {k: (max(2, int(n * scale)), max(80, int(c * scale))) for k, (n, c) in CAPS.items()}


def _cut(s, n):
    """s cut to n characters; n None: whole."""
    return s if n is None or len(s) <= n else s[:n - 1].rstrip() + ELLIPSIS


def _list(items, fmt, more, cap):
    """The latest cap[0] items, each cut to cap[1] characters, after a line that says how many more there are and
    where (more: '; all ...: COMMAND'); cap None: all of them, whole."""
    shown = items[-cap[0]:] if cap else items
    out = [fmt(it, cap[1] if cap else None) for it in shown]
    if len(items) > len(shown):
        out.insert(0, '- (%d more earlier%s)' % (len(items) - len(shown), more))
    return out


def _read_card(T, to=None):
    """The command that shows all that holds now: on this topic's card, or in topic `to`."""
    return '%s read %s--card' % (T, to + ' ' if to else '')


def _all_own(T):
    return '; all of them: ' + _read_card(T)


def _all_there(T, to):
    return '; all that holds: ' + _read_card(T, to)


def _concl(it, n):
    return '- ' + (it['date'] + SEP if it['date'] else '') + _cut(it['text'], n)


def _own_concl(it, n):
    """A conclusion of the session's own topic, with the number its commands take. Another topic's conclusions
    are shown without one, so a session never archives its own [N] thinking of another topic's."""
    return '- [%d] ' % it['num'] + (it['date'] + SEP if it['date'] else '') + _cut(it['text'], n)


def _debt(it, n):
    extra = ' (was deferred until %s, the date has passed)' % it['until'] if it['status'] == 'deferred' else ''
    return '- [%d] %s%s' % (it['num'], _cut(it['text'], n), extra)


def _label(by_id, tid):
    return by_id[tid]['label'] if tid in by_id else tid


def _note(by_id):
    def fmt(it, n):
        sender = it['from_label'] or _label(by_id, it['from']) or '?'
        return '- [%d] %sfrom "%s" (%s): %s' % (it['num'], it['date'] + SEP if it['date'] else '', sender,
                                                it['from'] or '?', _cut(it['text'], n))
    return fmt


def _fit(build, T, limit=None):
    """build(caps) -> list of lines; tightens the caps until the text fits under limit, LIMIT when None (T: the
    executable, for the note of a cut). (text, how many of the lines of the last build are in the text whole)."""
    limit = LIMIT if limit is None else limit
    for scale in (1, 0.75, 0.55, 0.4, 0.3):
        lines = build(_caps(scale))
        text = '\n'.join(lines) + '\n'
        if len(text) <= limit:
            return text, len(lines)
    head = text[:max(0, limit - 120)].rstrip()
    # line i is whole when its end (without its newline) is in head: the last one may end exactly at the cut
    kept, end = 0, -1
    for line in lines:
        end += len(line) + 1
        if end > len(head):
            break
        kept += 1
    return head + '\n' + ELLIPSIS + (' (cut to fit; `%s` shows this topic\'s card and what it sees in full)\n'
                                     % _read_card(T)), kept


# ---------- what stopped holding in the topics a session sees ----------

REPLACED = re.compile(r'replaced by \[(\d+)\]')      # the reason `conclude --replaces` writes
FOLLOW = '- (%d more will follow with the next message)'
UNLINKED = 'This topic no longer sees "%s" (%s).'


def debt_entry(it):
    """A debt as a delivery record keeps it: its key (its number) and a hash of its wording, so a debt reworded
    under the same number, or a number used again, is told apart. An entry of an older version is the key alone
    and matches the debt by its number."""
    return '%s~%s' % (it['key'], cards.short_hash(it['text']))


def _dkey(entry):
    return entry.split('~')[0]


def _holds(key, keys, nums):
    """A key of a record is among keys (nums: the keys of the debts among them, else empty): the same, or a debt's
    entry of an older version, by its number."""
    return key in keys or '~' not in key and key in nums


def _gone(prev, now, to, card):
    """What the session was told of linked topic `to` (prev: its delivery record) that no longer holds there
    (now: what holds): (archived conclusions, closed or reworded debts, keys no longer on the card); an item as
    (refs, item), a ref being (record list 'c' or 'd', topic id, key): the item's own, then that of the
    conclusion that holds and replaced it, since its line quotes it. A debt open now in another wording has
    "reworded" set, and its last ref is its present entry, which its line quotes too: the record has it already
    (delivered_now) and keeps it when the line is not printed; a printed line puts it in also where the size cut
    put the topic back as it was (_pending). The entries of one debt number that no longer hold (older wordings
    whose line was not printed yet) are one item, whose line tells all of them. Asked whatever the link was
    before, since a session start whose size cut left the topic's section out keeps there only the keys it could
    not tell; a link that no longer sees everything names no debt."""
    concl, debts, missing = [], [], []
    for k in {'full_history': 'cd', 'conclusions_only': 'c'}.get(now['links'][to], ''):
        holds = set(now[k][to])
        nums = {_dkey(e) for e in holds} if k == 'd' else set()
        gone = {}
        for key in prev.get(k, {}).get(to, []):
            if not _holds(key, holds, nums):
                gone.setdefault(_dkey(key), []).append((k, to, key))
        for num, refs in gone.items():
            it = card.find(num) if card else None
            if it is None:
                missing += refs
            elif it['key'] in nums:
                debts.append((refs + [(k, to, debt_entry(it))], dict(it, reworded=True)))
            elif k == 'd':
                debts.append((refs, it))
            else:
                new = _replacement(card, it)
                concl.append((refs + ([('c', to, new['key'])] if new else []), it))
    return concl, debts, missing


def _refs(g):
    """The refs of everything _gone returned that stopped holding: a conclusion's own (the first), a debt's
    entries but the present one of a reworded debt."""
    return [ts[0] for ts, _ in g[0]] + [t for ts, it in g[1] for t in (ts[:-1] if it.get('reworded') else ts)] + g[2]


def _replacement(card, it):
    """The conclusion that holds and replaced archived conclusion `it` on its card, or None."""
    m = REPLACED.match(it['why'])
    new = card.numbered('conclusions', int(m[1])) if m else None
    return new if new is not None and new['state'] == 'active' else None


def _archived(it):
    return 'archived' + (' ' + it['at'] if it['at'] else '') + (' by ' + it['by'] if it['by'] else '')


def _gone_concl(card):
    """The line of an archived conclusion of another topic: who archived it, when and why. When a conclusion
    that holds replaced it, its text, since a session is shown another topic's conclusions without numbers."""
    def fmt(it, n):
        how = _archived(it)
        m, new = REPLACED.match(it['why']), _replacement(card, it)
        if new is not None:
            how += '; replaced by: "%s"%s' % (_cut(new['text'], n), _cut(it['why'][m.end():], n))
        elif it['why']:
            how += ': ' + _cut(it['why'], n)
        return '%s (%s)' % (_concl(it, n), how)
    return fmt


def _by(it, n):
    """', by WHO[: why]' of an item's tail, or ''."""
    return ', by ' + it['by'] + (': ' + _cut(it['why'], n) if it['why'] else '') if it['by'] else ''


def _status(it):
    return cards.STATUS_WORD[it['status']] + (' ' + it['until'] if it['status'] == 'deferred' else '')


def _gone_debt(it, n):
    """The line of a debt of another topic that is no longer open: what it is now, by whom and why; or, open in
    another wording under its number, how it reads now."""
    if it.get('reworded'):
        return '- [%d] was reworded, it now reads: %s' % (it['num'], _cut(it['text'], n))
    return '- [%d] %s (%s%s)' % (it['num'], _cut(it['text'], n), _status(it), _by(it, n))


def _gone_list(L, told, items, fmt, cap):
    """The first cap[0] items, each cut to cap[1], with the refs each line tells in told; returns how many the cap
    left out. Those stay in the delivery record and follow with the next message: never a pointer to the card
    file, which would not tell the session that they stopped holding."""
    for ts, it in items[:cap[0]]:
        L.append(fmt(it, cap[1]))
        told.append((len(L), ts))
    return max(0, len(items) - cap[0])


def _count(refs):
    """How many items refs name: the entries of one debt number are one item."""
    return len({(a, b, _dkey(key)) for a, b, key in refs})


def _missing(L, told, missing, more):
    """One line for the refs of keys no longer on the card: it tells all of them. more: lines above it in the
    topic's list name others."""
    if missing:
        n = _count(missing)
        L.append('- (%d%s received earlier %s no longer on that card: removed or reworded by hand)'
                 % (n, ' more' if more else '', 'is' if n == 1 else 'are'))
        told.append((len(L), missing))


def _unlinked(prev, now, by_id):
    """The topics still on the map that the delivery record prev has a link to and that this topic no longer sees
    (now: what holds). Each is named in one line (UNLINKED), and it leaves the record when that line is printed."""
    return [to for to in prev.get('links', {}) if to not in now['links'] and to in by_id]


# ---------- what changed on the topic's own card, not by the session's own commands ----------

LEFT = {'c': 'archived', 'd': 'closed', 'n': 'decided'}       # what happened to an item that left the record's o
CAME = {'c': 'holds', 'd': 'open', 'n': 'undecided'}          # to one that entered it


def _own(prev, now, card, by_id, entered=True):
    """What changed on the topic's own card since the session was last told (prev['o'] and now['o'], see
    delivered_now) other than what its own commands acknowledged (acknowledge): ([(refs, (what, item))], refs
    no longer on the card, refs that left o, refs that entered it); a ref is ('o', 'c', 'd' or 'n', key), what a
    word of LEFT, CAME or 'reworded' (a debt open in another wording, its number in o: its line tells its older
    entries; the present one is in the record at once, as delivered_now has it, and has not entered). The entries
    of one debt number that left o are one item, whose line tells all of them.
    entered=False (a session start, which shows the fresh card): only what left is listed; what entered is
    returned all the same, told by its line in the fresh lists. A note that is simply new (not in prev['n']) is
    listed with the new notes, not here. Nothing when prev has no "o" (an older version wrote it)."""
    po = prev.get('o')
    items, missing, left, came = [], [], [], []
    if not isinstance(po, dict):
        return items, missing, left, came
    seen = set(prev.get('n', []))
    for kind in 'cdn':
        was, keys = po.get(kind, []), now['o'][kind]
        nums = {_dkey(e) for e in keys} if kind == 'd' else set()
        gone = {}
        for key in was:
            if not _holds(key, keys, nums):
                gone.setdefault(_dkey(key), []).append(('o', kind, key))
        for num, refs in gone.items():
            left += refs
            it = card.find(num) if card else None
            if it is None:
                missing += refs
            else:
                items.append((refs, ('reworded' if it['key'] in nums else LEFT[kind], it)))
        had = {_dkey(e) for e in was}       # a debt by its number: reworded, or an entry of an older version
        for key in keys:
            ref = ('o', kind, key)
            if _dkey(key) in had or kind == 'n' and key not in seen:
                continue
            came.append(ref)
            if entered:
                items.append(([ref], (CAME[kind], card.find(_dkey(key)))))
    return items, missing, left, came


def _own_line(by_id):
    """fmt((what, item), n): the line of a change on the topic's own card (see _own)."""
    def fmt(change, n):
        what, it = change
        text = _cut(it['text'], n)
        if what == 'archived':
            return '- conclusion [%d] %s%s: %s' % (it['num'], _archived(it), ': ' + _cut(it['why'], n) if it['why']
                                                   else '', text)
        if what == 'holds':
            return '- conclusion [%d] is on the card (added or restored): %s' % (it['num'], text)
        if what == 'closed':
            return '- debt [%d] is %s%s: %s' % (it['num'], _status(it), _by(it, n), text)
        if what == 'reworded':
            return '- debt [%d] was reworded: %s' % (it['num'], text)
        if what == 'open' and it['status'] == 'deferred':
            return '- debt [%d] is open again: its deferral date %s has passed: %s' % (it['num'], it['until'], text)
        if what == 'open':
            return '- debt [%d] is open (added or reopened%s): %s' % (it['num'], _by(it, n), text)
        sender = it['from_label'] or _label(by_id, it['from']) or '?'
        if what == 'decided':
            fate = 'became debt [%d]' % it['fnum'] if it['fate'] == 'debt' else cards.note_fate(it)
            return '- note [%d] from "%s" was decided: %s%s' % (it['num'], sender, fate, _by(it, n))
        return '- note [%d] from "%s" is undecided again: %s' % (it['num'], sender, text)
    return fmt


def _own_list(L, told, own, by_id, cap):
    """The lines of what changed on the own card (own: what _own returned), what the cap left out following
    with the next message, and one line for the items no longer on the card, which tells all of them."""
    items, missing = own[0], own[1]
    left = _gone_list(L, told, items, _own_line(by_id), cap)
    if left:
        L.append(FOLLOW % left)
    if missing:
        n = _count(missing)
        L.append('- (%d %s no longer on the card: removed or reworded by hand)'
                 % (n, 'item is' if n == 1 else 'items are'))
        told.append((len(L), missing))


def _shown(told, kept):
    """The refs whose line is whole in the text (told, kept: see _untold)."""
    return {t for end, ts in told if end <= kept for t in ts}


def _untold(now, told, kept, gone, entered=()):
    """The delivery record `now` with each key of what stopped holding (gone: its refs) told exactly when its
    line is whole in the text: one left out (by a cap or by the final cut) is put back, so it is gone again
    next time and named then; one printed is taken out, also of a topic that _pending put back as it was
    because the cut split its section, so it is not named twice and a restore that follows is news. A key
    that entered the own card (entered: its refs) is in the record exactly when its line was printed too. A key
    that holds and whose line was printed is put in as well (an item of a topic whose section the cut ended,
    which _pending put back as it was; a conclusion quoted as the replacement in a printed line): the session
    was told of it, so it is named when it stops holding and not sent again as new.
    told: [(end line, [ref])] of the last build, kept: the number of whole lines in the text."""
    shown = _shown(told, kept)
    for k, to, key in gone:
        keys = now[k].get(to, [])
        if (k, to, key) in shown:
            if key in keys:
                now[k][to] = [x for x in keys if x != key]
        elif key not in keys:
            now[k][to] = keys + [key]
    for k, to, key in entered:
        if (k, to, key) not in shown:
            now[k][to] = [x for x in now[k].get(to, []) if x != key]
    for k, to, key in shown.difference(gone):
        if key not in now[k].get(to, []):
            now[k][to] = now[k].get(to, []) + [key]
    return now


def _pending(now, prev, sections, kept, told, new_notes):
    """Takes out of the delivery record `now` what the final cut of the text left out, so it is shown
    next time: sections is [(end line, linked topic id, or None for the notes)], told and kept as for _untold
    (a note's line tells ('o', 'n', key)), new_notes the listed notes the session had not received; a linked
    topic cut away (or one no longer seen, whose line was cut away) goes back to how prev had it, and _untold
    then puts in each of its items whose line is whole. When the cut ends the text inside the notes, each of
    new_notes whose line is not whole is taken out, one the cap left out too; one whose line is whole stays, so
    the owner's decision on it is named. (The own card's changes need no section: _untold keeps each one that
    was not printed.)"""
    for end, to in sections:
        if end <= kept:
            continue
        if to is None:
            shown = _shown(told, kept)
            cut = {it['key'] for it in new_notes if ('o', 'n', it['key']) not in shown}
            now['n'] = [k for k in now['n'] if k not in cut]
            now['o']['n'] = [k for k in now['o']['n'] if k not in cut]     # never "decided" if never seen
            continue
        for k in ('links', 'c', 'd'):
            if to in prev.get(k, {}):
                now[k][to] = prev[k][to]
            else:
                now[k].pop(to, None)
    return now


def history_file(inst, tid):
    p = os.path.join(inst.history_dir, tid + '.md')
    return p if os.path.exists(p) else None


def _size_kb(p):
    try:
        return max(1, round(os.path.getsize(p) / 1024))
    except OSError:
        return 0


def _read_own(inst, tid):
    return ('Read this topic\'s own conversation, including what was said before a compaction, and its helpers: '
            '`%s read %s`, `--agents`, `--agent ID`, `--grep TEXT`, `--page N`.' % (inst.executable, tid))


def _read_link(inst, to):
    return 'Read its current conversation and its helpers: `%s read %s`, `--agents`.' % (inst.executable, to)


def out_links(st, tid, by_id):
    ls = [l for l in st['links'] if l['from'] == tid and l['to'] in by_id and l['mode'] in MODES]
    ls.sort(key=lambda l: (MODE_ORDER[l['mode']], by_id[l['to']]['label']))
    return ls


# ---------- what a topic sees in other topics: the session start text and `read --card` ----------

OWN_CONCL = ('## Conclusions of this topic (the number in brackets is for {0} archive N --why "..."; a new conclusion '
             'that replaces some names them: {0} conclude "text" --replaces N,M)')
OWN_DEBTS = ('## Open debts of this topic (the number in brackets is for the done, drop, defer and reopen commands; add '
             '--why "one line" to say why)')
OWN_NOTES = ('## Undecided notes for this topic from other topics (decide the fate of each one now: {0} inbox N debt, {0} '
             'inbox N noted --why "what you did with it" or {0} inbox N obsolete --why "the reason")')


def _about(o, path):
    return 'What it is about: %s. Card: %s' % (o['name'], path)


def _items(L, refs, items, fmt, more, cap, k, to, none):
    """_list of the items of topic `to`, or the line `none` when there are none; refs gets (line index, ref) of each
    item line, a ref being (record list k, to, key or debt_entry). The own card's items: k 'o', to 'c', 'd' or
    'n'."""
    if not items:
        L.append(none)
        return
    shown = items[-cap[0]:] if cap else items
    L += _list(items, fmt, more, cap)
    for i, it in enumerate(shown):
        refs.append((len(L) - len(shown) + i, (k, to, debt_entry(it) if it['t'] == 'd' else it['key'])))


def _sees(inst, L, refs, mode, to, oc, cap):
    """The lines of what a topic sees in topic `to` (oc: its card) under a link of this mode, "occasionally looks in"
    aside: its conclusions that hold, and under "sees everything" its open debts and how to read its conversation.
    cap: the caps of a hook text (the latest items, cut), or None: all of them, whole. refs: see _items."""
    more = _all_there(inst.executable, to)
    L.append('Conclusions:')
    _items(L, refs, active_conclusions(oc), _concl, more, cap and cap['link'], 'c', to, '- (none yet)')
    if mode == 'full_history':
        L.append('Open debts:')
        _items(L, refs, open_debts(oc), _debt, more, cap and cap['link_debts'], 'd', to, '- (none)')
        h = history_file(inst, to)
        if h:
            L.append('Archive of its conversation from before the map: %s (about %d KB, not loaded into the session; '
                     'search in it or read it in parts).' % (h, _size_kb(h)))
        L.append(_read_link(inst, to))


def seen_block(inst, L, links, by_id, lcards, cap, sections, refs):
    """Appends to L what a topic sees in other topics (links: out_links, lcards: their cards by id), as the session
    start text and `read --card` show it: the latest items, cut to cap. sections gets (end line, topic id) of each
    topic; refs: see _items."""
    T = inst.executable
    if links:
        L += ['', '## What this topic sees in other topics']
    for l in links:
        o = by_id[l['to']]
        L.append('')
        if l['mode'] == 'occasional_reference':
            L.append('### "%s" (%s): this topic occasionally looks into its data. %s'
                     % (o['label'], o['id'], _about(o, inst.card_path(o['id']))))
        else:
            L.append('### "%s" (%s): this topic sees %s in it' % (o['label'], o['id'], MODE_HOW[l['mode']]))
            _sees(inst, L, refs, l['mode'], o['id'], lcards[o['id']], cap)
            L.append('All that holds there: ' + _read_card(T, o['id']))
        sections.append((len(L), o['id']))


def _who(t):
    return '"%s" (%s)' % (t['label'], t['id'])


def card_view(inst, st, tid, asker, mode, granted=False):
    """konvolut read [TOPIC_ID] --card: (title, lines, refs) of the card of topic tid as it is now. mode None: the
    asking session's own topic, all that holds numbered and whole, what is not listed counted, and what it sees in
    other topics as its session start text shows it. Else the topic as a link of that mode from topic asker shows
    it, in full ('full_history' and no asker: the owner's shell); granted: that mode is the one the owner's latest
    message refers to it in, wider than any link (reader.grant). refs: of the other topics' item lines (_items),
    for register; the own topic's items have none."""
    by_id = topics_by_id(st)
    t, T = by_id[tid], inst.executable
    title = 'Card of topic %s as of %s' % (_who(t), datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))
    L, refs = [], []
    if mode is None:
        card = ready_card(inst, tid)        # the numbers it shows are in the file
        concl, debts, notes = active_conclusions(card), open_debts(card), undecided_notes(card)
        L += ['Card file: %s.' % inst.card_path(tid), '', OWN_CONCL.format(T)]
        L += [_own_concl(it, None) for it in concl] or ['- (none yet)']
        L += ['', OWN_DEBTS] + ([_debt(it, None) for it in debts] or ['- (none)'])
        if notes:
            L += ['', OWN_NOTES.format(T)] + [_note(by_id)(it, None) for it in notes]
        rest = [(len(card.items(k)) - len(shown), word) for k, shown, word in (
            ('conclusions', concl, 'archived conclusion'), ('debts', debts, 'closed or deferred debt'),
            ('inbox', notes, 'decided note'))] if card else []
        rest = ['%d %s%s' % (n, word, '' if n == 1 else 's') for n, word in rest if n]
        if rest:
            L += ['', 'Not listed: %s; they are in the card file.' % ', '.join(rest)]
        links = out_links(st, tid, by_id)
        seen_block(inst, L, links, by_id, {l['to']: load_card(inst, l['to']) for l in links}, _caps(1), [], refs)
        return title, L, refs
    if granted:
        how = 'which the owner\'s latest message refers to: shown as a link that %s would show it' % MODES[mode]
    elif mode == 'occasional_reference':
        how = 'which occasionally looks into its data'
    else:
        how = 'which sees %s in it' % MODE_HOW[mode]
    title += ', for topic %s, %s' % (_who(by_id[asker]), how) if asker else ', as a topic that sees everything in it'
    under = 'this reference' if granted else 'this link'
    if mode == 'occasional_reference':
        return title, [_about(t, inst.card_path(tid)), 'Only what it is about is shown under %s.' % under], refs
    _sees(inst, L, refs, mode, tid, load_card(inst, tid), None)
    if mode == 'conclusions_only':
        L.append('Its debts are not shown: %s shows only conclusions.' % under)
    return title, L, refs


# ---------- session start ----------

def session_start_text(inst, tid):
    """(text, what was delivered)."""
    st = MapState(inst).load()
    by_id = topics_by_id(st)
    t = by_id[tid]
    card = ready_card(inst, tid)        # the numbers it shows are in the file
    path = inst.card_path(tid)
    now = datetime.datetime.now()
    T = inst.executable
    concl = active_conclusions(card)
    debts = open_debts(card)
    other = [d for d in (card.items('debts') if card else []) if cards.debt_state(d) != 'open']
    notes = undecided_notes(card)
    links = out_links(st, tid, by_id)
    lcards = {l['to']: load_card(inst, l['to']) for l in links}
    own_hist = history_file(inst, tid)
    prev = load_delivered(inst, tid)
    record = delivered_now(inst, st, tid, by_id, card, dict(lcards))
    # what stopped holding since the last delivery: a resumed or compacted session may still have it in mind
    gone = [(l['to'], _gone(prev, record, l['to'], lcards[l['to']])) for l in links] if prev else []
    gone = [(to, g) for to, g in gone if any(g)]
    unlinked = _unlinked(prev, record, by_id) if prev else []
    own = _own(prev or {}, record, card, by_id, entered=False)     # what entered is told by the fresh lists
    sections, told = [], []

    def build(cap):
        del sections[:]
        del told[:]
        L = ['# Konvolut: fresh card of topic "%s" (id %s) as of %s' % (t['label'], tid, now.strftime('%Y-%m-%d %H:%M')),
             'Card file: %s. This is the current state; changes will arrive together with the owner\'s messages.'
             % path]
        if own_hist:
            # here too, not only in the start-up text: Claude Code (2.1.332) records the start-up text with the first
            # request of a session and sends that record again on every resume, so a session that began before an
            # import made this file would never hear of it
            L.append('Earlier conversation of this topic: %s (about %d KB, not loaded into the session apart from '
                     'the messages an import put at its start; search in it or read it in parts).'
                     % (own_hist, _size_kb(own_hist)))
        L.append(_read_own(inst, tid))
        update = update_lines(inst, tid, prev, start=True)
        if update:
            L += [''] + update
        if gone or own[2] or unlinked:
            L += ['', '## No longer holds since this session was last told: stop relying on these (they may still be '
                  'in your memory or in a summary), and check anything of this topic that rests on them']
        if own[2]:
            L.append('On this topic\'s own card:')
            _own_list(L, told, own, by_id, cap['changed'])
        for to, (gc, gd, gm) in gone:
            L.append('In "%s" (%s):' % (_label(by_id, to), to))
            left = _gone_list(L, told, gc, _gone_concl(lcards[to]), cap['gone'])
            left += _gone_list(L, told, gd, lambda it, n: _gone_debt(it, n) if it.get('reworded')
                               else '- no longer open: ' + _gone_debt(it, n)[2:], cap['gone'])
            if left:
                L.append(FOLLOW % left)
            _missing(L, told, gm, gc or gd)
        for to in unlinked:         # one the cut leaves out keeps its entries, so the next message names it
            L.append(UNLINKED % (by_id[to]['label'], to))
            sections.append((len(L), to))
        # an item line of the fresh lists tells its key: an own item that entered the card since the session was
        # last told, and an item of another topic also where the cut ends that topic's section
        fresh = []
        L += ['', OWN_CONCL.format(T)]
        _items(L, fresh, concl, _own_concl, _all_own(T), cap['own'], 'o', 'c', '- (none yet)')
        L += ['', OWN_DEBTS]
        _items(L, fresh, debts, _debt, _all_own(T), cap['debts'], 'o', 'd', '- (none)')
        if other:
            L.append('%d more debts are closed or deferred: they are in the card file.' % len(other))
        if notes:
            L += ['', OWN_NOTES.format(T)]
            _items(L, fresh, notes, _note(by_id), _all_own(T), cap['notes'], 'o', 'n', None)
            sections.append((len(L), None))
        seen_block(inst, L, links, by_id, lcards, cap, sections, fresh)
        told.extend((i + 1, [ref]) for i, ref in fresh)
        L += ['', '## Topics on the map (id: short name), the id is needed for the note command']
        L.append('; '.join('%s: %s' % (o['id'], o['label']) for o in st['topics']))
        return L
    text, kept = _fit(build, T)
    # a topic whose section the cut left out goes back to how the previous record had it, so what the session
    # was told of it before stays known (on a first start it is dropped and arrives as newly seen); it keeps
    # the keys it was not told, and gets those whose lines were printed (_untold). Of the notes, only those it
    # had not received are taken out, when their lines are not printed.
    seen = set((prev or {}).get('n', []))
    record = _pending(record, prev or {}, sections, kept, told, [it for it in notes if it['key'] not in seen])
    return text, _untold(record, told, kept, [t for _, g in gone for t in _refs(g)] + own[2], own[3])


def delivered_now(inst, st, tid, by_id, card=None, lcards=None):
    """What this topic's session has seen: conclusions that hold (and for "sees everything" open debts) of
    the topics it sees, by key (a debt by debt_entry), the keys of its incoming notes, decided or not, and in
    "o" the own card's conclusions that hold, open debts and undecided notes. An archived conclusion is left
    out, so it is never sent, and one restored is sent again."""
    lcards = {} if lcards is None else lcards
    card = card if card is not None else load_card(inst, tid)
    links, c, d = {}, {}, {}
    for l in out_links(st, tid, by_id):
        to = l['to']
        links[to] = l['mode']
        if l['mode'] == 'occasional_reference':
            continue
        oc = lcards[to] if to in lcards else load_card(inst, to)
        lcards[to] = oc
        c[to] = [it['key'] for it in active_conclusions(oc)]
        if l['mode'] == 'full_history':
            d[to] = [debt_entry(it) for it in open_debts(oc)]
    n = [it['key'] for it in (card.items('inbox') if card else [])]
    o = {'c': [it['key'] for it in active_conclusions(card)], 'd': [debt_entry(it) for it in open_debts(card)],
         'n': [it['key'] for it in undecided_notes(card)]}
    return {'v': DELIVERED_V, 'links': links, 'c': c, 'd': d, 'n': n, 'o': o}


def delivered_path(inst, tid):
    return os.path.join(inst.delivered_dir, tid + '.json')


def save_delivered(inst, tid, data):
    atomic_write(delivered_path(inst, tid), json.dumps(data, ensure_ascii=False))


def load_delivered(inst, tid):
    """The topic's delivery record, or None when there is none (or it cannot be read)."""
    try:
        with open(delivered_path(inst, tid), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def record_lock(inst):
    """Held around every read-change-write of a delivery record, so a hook and a session command never save over
    each other. Taken before the cards' lock (a hook text may write the own card's numbers), never inside it."""
    return WriteLock(os.path.join(inst.delivered_dir, 'write.lock'), timeout=3)


def acknowledge(inst, tid, items):
    """The session's own command changed these items of its own card: each one's entry goes into the record's "o"
    when the item now holds (is open, is undecided) and out of it otherwise (for a debt, every entry with its
    number), so that it is not named as changed by someone else. Only these items: a change the owner made
    meanwhile must still be named. Nothing when the topic has no record with "o"."""
    with record_lock(inst):
        rec = load_delivered(inst, tid)
        if not isinstance(rec, dict) or not isinstance(rec.get('o'), dict):
            return
        for it in items:
            kind = it['t']
            holds = (it['state'] == 'active' if kind == 'c' else cards.debt_state(it) == 'open' if kind == 'd'
                     else cards.note_fate(it) == 'undecided')
            keys = [x for x in rec['o'].get(kind, []) if _dkey(x) != it['key']]
            rec['o'][kind] = keys + ([debt_entry(it) if kind == 'd' else it['key']] if holds else [])
        save_delivered(inst, tid, rec)


def register(inst, tid, refs, whole=True):
    """`read --card` printed these items of other topics to the session of topic tid (refs: (record list 'c' or 'd',
    topic id, key or debt_entry)): each goes into the session's delivery record, so it is not sent again as new and
    is named when it stops holding. Only added, but when the view showed the items whole (whole), a debt's entry
    replaces every entry with its number: the session was shown how it reads now. A view that cuts them (the own
    topic's) leaves a debt the record has in another wording as it is, since a reword past the cut looks the same
    there: the next message names it. Nothing when the topic has no record yet."""
    if not refs:
        return
    with record_lock(inst):
        rec = load_delivered(inst, tid)
        if not isinstance(rec, dict):
            return
        new = False
        for k, to, key in refs:
            keys = rec.setdefault(k, {}).setdefault(to, [])
            old = [x for x in keys if k == 'd' and x != key and _dkey(x) == _dkey(key)]
            if old and not whole:
                continue
            if old or key not in keys:
                rec[k][to] = [x for x in keys if x not in old and x != key] + [key]
                new = True
        if new:
            save_delivered(inst, tid, rec)


# ---------- before each prompt ----------

def _version(rec):
    v = rec.get('v') if isinstance(rec, dict) else None
    return v if isinstance(v, int) else 0


def update_lines(inst, tid, prev, start=False):
    """Told once to a running session whose delivery record prev is older than DELIVERED_V, since its start-up text
    and its last SessionStart text did not say it: a record without "v" was written before the cards had numbers
    and fates (the commands that use them), one of version 2 before a session was told what stops holding.
    start: for a SessionStart text, which shows the fresh card anyway. [] for a record of this version or none."""
    v, T = _version(prev), inst.executable
    if prev is None or v >= DELIVERED_V:
        return []
    L = [] if v >= 2 else [
        'Konvolut update: the cards have new commands (run them as %s COMMAND).' % T,
        '- conclude "text" --replaces N,M: a conclusion that replaces conclusions N and M (they are archived).',
        '- archive N --why "reason": conclusion N no longer holds; confirm N --why "reason": it still holds; '
        'restore N: it holds again.',
        '- keep N --why "reason": debt N is still needed.',
        '- done N and drop N take --why "the evidence, or the reason".',
        '- inbox N debt | noted --why "what you did" | obsolete --why "the reason": the fate of note N; decide '
        'it for every new note.',
        'The numbers of this topic\'s conclusions, debts and notes are in its card: %s.' % inst.card_path(tid)]
    L += ['Konvolut update: a session is now told what stops holding.',
          '- Before each message, and after a resume or a compaction, Konvolut now also lists what stopped holding: '
          'conclusions archived or replaced and debts closed in the topics this topic sees, and what was changed on '
          'this topic\'s own card by someone else (the owner on the map page). Stop relying on a listed item; if a '
          'conclusion of this topic rests on it, check it and archive or replace it; tell the owner when work was '
          'based on it.',
          '- `%s read --card`: this topic\'s card as it is now with what it sees in other topics; `%s read TOPIC_ID '
          '--card`: all that holds now in a topic this one sees.' % (T, T)]
    if not start:
        L.append('- Changes the owner made on this topic\'s card before now were never reported: run `%s read --card` '
                 'once.' % T)
    return L


def prompt_delta_text(inst, tid, limit=None):
    """Only what is new for the session since the last delivery: (text or '', what is delivered now); the text
    under limit (see _fit; less than LIMIT when the references of the message come before it)."""
    st = MapState(inst).load()
    by_id = topics_by_id(st)
    if tid not in by_id:
        return '', None
    prev = load_delivered(inst, tid)
    card = ready_card(inst, tid)        # the numbers it shows are in the file
    lcards = {}
    now = delivered_now(inst, st, tid, by_id, card, lcards)
    if prev is None:
        return '', now          # nothing delivered yet (no SessionStart): start counting from here
    update = update_lines(inst, tid, prev)
    T = inst.executable
    plan = []
    for to, mode in now['links'].items():
        oc = lcards.get(to)
        was = prev.get('links', {}).get(to)
        new_c = new_d = []
        if mode != 'occasional_reference':
            pc = set(prev.get('c', {}).get(to, []))
            new_c = [it for it in active_conclusions(oc) if it['key'] not in pc]
        if mode == 'full_history':      # a debt whose number the record has is not new: _gone names it if reworded
            pd = {_dkey(e) for e in prev.get('d', {}).get(to, [])}
            new_d = [it for it in open_debts(oc) if it['key'] not in pd]
        g = _gone(prev, now, to, oc)
        if was != mode or new_c or new_d or any(g):
            plan.append((to, mode, was, new_c, new_d, g))
    gone = _unlinked(prev, now, by_id)
    pn = set(prev.get('n', []))
    # a note decided before the session saw it (by the owner) counts as delivered and is not shown
    new_n = [it for it in undecided_notes(card) if it['key'] not in pn]
    own = _own(prev, now, card, by_id)
    if not plan and not gone and not new_n and not own[2] and not own[3] and not update:
        return '', now

    sections, told = [], []

    def build(cap):
        del sections[:]
        del told[:]
        L = list(update)
        if not plan and not gone and not new_n and not own[2] and not own[3]:
            return L
        L += [''] if L else []
        L.append('# Konvolut: new since the previous message')
        listed = []         # a new item whose line is printed is known, also when the cut ends its section
        for to, mode, was, new_c, new_d, (gc, gd, gm) in plan:
            o = by_id[to]
            L.append('')
            if was != mode:
                if mode == 'occasional_reference':
                    L.append('### "%s" (%s): this topic now occasionally looks into its data. %s'
                             % (o['label'], to, _about(o, inst.card_path(to))))
                else:
                    L.append('### "%s" (%s): this topic now sees %s in it' % (o['label'], to, MODE_HOW[mode]))
                if mode == 'full_history':
                    L.append(_read_link(inst, to))
            if gc or gm:
                L.append('No longer holds in "%s" (%s): stop relying on these, and check anything of this topic that '
                         'rests on them:' % (o['label'], to))
                left = _gone_list(L, told, gc, _gone_concl(lcards.get(to)), cap['gone'])
                if left:
                    L.append(FOLLOW % left)
                _missing(L, told, gm, gc)
            if gd:
                L.append('No longer open in "%s" (%s):' % (o['label'], to))
                left = _gone_list(L, told, gd, _gone_debt, cap['gone'])
                if left:
                    L.append(FOLLOW % left)
            if new_c:
                L.append('New conclusions in "%s" (%s):' % (o['label'], to) if was == mode else 'Conclusions:')
                _items(L, listed, new_c, _concl, _all_there(T, to), cap['own'], 'c', to, None)
            elif was != mode and mode != 'occasional_reference' and not active_conclusions(lcards.get(to)):
                L.append('No conclusions yet.')         # not when the session has all of them already
            if new_d:
                L.append('New open debts in "%s" (%s):' % (o['label'], to))
                _items(L, listed, new_d, _debt, _all_there(T, to), cap['link_debts'], 'd', to, None)
            sections.append((len(L), to))
        for to in gone:
            L += ['', UNLINKED % (by_id[to]['label'], to)]
            sections.append((len(L), to))
        if own[2] or own[3]:
            L += ['', 'Changed on this topic\'s own card, not by this session\'s commands:']
            _own_list(L, told, own, by_id, cap['changed'])
        if new_n:
            L += ['', 'New notes for this topic (decide the fate of each one now: %s inbox N debt, %s inbox N noted '
                  '--why "..." or %s inbox N obsolete --why "..."):' % (T, T, T)]
            _items(L, listed, new_n, _note(by_id), _all_own(T), cap['notes'], 'o', 'n', None)
            sections.append((len(L), None))
        told.extend((i + 1, [ref]) for i, ref in listed)
        return L
    text, kept = _fit(build, T, limit)
    now = _pending(now, prev, sections, kept, told, new_n)
    return text, _untold(now, told, kept, [t for p in plan for t in _refs(p[5])] + own[2], own[3])


# ---------- the topics the owner's message refers to ----------

# A reference: "#" and a whole topic id, not right after a letter, a digit or one of _ / # = ? & \ (a word, a
# URL's fragment or query, a heading's "##", an escaped "\#"), with a type word after ":" that may follow; an id
# that runs on into more letters or digits is none (#gardens), a type word that does leaves a plain one
# (#garden:all2). The type word is read in any case; another word leaves a plain one too. The prompt box's list
# (claude_mod) writes the same forms.
REF = re.compile(r'(?<![\w/#=?&\\])#([a-z0-9_]+)(?![A-Za-z0-9_])(?::([A-Za-z]+)(?![A-Za-z0-9_]))?')
REF_TYPES = {'all': 'full_history', 'conclusions': 'conclusions_only', 'sometimes': 'occasional_reference'}
# What the references of one message take of the hook's text at most; the delta gets the rest of LIMIT.
REFS_LIMIT = 4500


def parse_refs(prompt, st, me):
    """The topics the owner's message refers to: [(topic id, mode, how)] in the order of the first reference to
    each, the map's topics other than me only. how: 'type' (the type word gave the mode), 'link' (a plain #id of a
    topic this one has a link to: the link's mode) or 'mention' (a plain #id of one it has none to: its
    conclusions). Several references to one topic: the most seeing mode (MODE_ORDER)."""
    by_id = topics_by_id(st)
    links = {l['to']: l['mode'] for l in out_links(st, me, by_id)}
    found = {}
    for m in REF.finditer(prompt or ''):
        to, word = m.group(1), (m.group(2) or '').lower()
        if to == me or to not in by_id:
            continue
        ref = ((REF_TYPES[word], 'type') if word in REF_TYPES else (links[to], 'link') if to in links
               else ('conclusions_only', 'mention'))
        if to not in found or MODE_ORDER[ref[0]] < MODE_ORDER[found[to][0]]:
            found[to] = ref
    return [(to, mode, how) for to, (mode, how) in found.items()]


def _ref_head(o, mode, how):
    head = '### "%s" (%s): ' % (o['label'], o['id'])
    if how == 'link':
        return head + 'as this topic\'s link to it shows it (%s)' % MODES[mode]
    if how == 'mention':
        return head + 'its conclusions (this topic has no link to it)'
    return head + 'as a link that %s shows it' % MODES[mode]


def refs_text(inst, st, me, refs):
    """The text of the topics the owner's message refers to (refs: parse_refs), for this message only: each as a
    link of its mode shows it, under REFS_LIMIT. Every topic keeps its heading, what it is about and the commands
    that show the rest (its grant lets the session run them until the owner's next message, see reader.grant); the
    lists (conclusions, open debts) share what is left, the caps tightened as _fit does, and are left out when even
    the smallest do not fit. Nothing goes into the delivery record: a reference is no link, and the items of a
    topic this one sees keep arriving as its link has them."""
    by_id, T = topics_by_id(st), inst.executable
    rcards = {to: load_card(inst, to) for to, mode, _ in refs if mode != 'occasional_reference'}

    def build(cap, name):
        L = ['# Konvolut: topics this message refers to',
             'The owner\'s message names these topics with #id. Each is shown for this message only, as the link '
             'named below would show it: the map\'s links are not changed, later changes in a topic this one has no '
             'link to are not reported, and the commands below work from this session at least until the owner\'s '
             'next message.']
        for to, mode, how in refs:
            o = by_id[to]
            L += ['', _ref_head(o, mode, how)]
            if mode == 'occasional_reference':      # its card path is all its view has: kept, the name cut
                L.append(_about(dict(o, name=_cut(o['name'], name)), inst.card_path(to)))
            elif cap:
                L.append(_about(o, inst.card_path(to)))
                _sees(inst, L, [], mode, to, rcards[to], cap)
                L.append('All that holds there: `%s`.' % _read_card(T, to))
            else:
                L.append('What it is about: %s.' % _cut(o['name'], name))
                more = '; its conversation: `%s read %s`' % (T, to) if mode == 'full_history' else ''
                L.append('Its lists are left out to fit. All that holds there: `%s`%s.' % (_read_card(T, to), more))
        return L
    for cap, name in [(_caps(scale), None) for scale in (1, 0.75, 0.55, 0.4, 0.3)] + [(None, 160), (None, 40)]:
        lines = build(cap, name)
        text = '\n'.join(lines) + '\n'
        if len(text) <= REFS_LIMIT:
            return text
    # more topics than even their short blocks fit for: whole blocks while they fit (each starts with a blank line,
    # after the two lines of the head), then the ids of the rest and the command that shows each
    def note(ids):
        return ('\n' + ELLIPSIS + ' (cut to fit: %d more topic%s this message names, each shown by `%s read ID --card`: '
                '%s)\n' % (len(ids), '' if len(ids) == 1 else 's', T, _cut(', '.join(ids), 1000))) if ids else ''
    blocks = []
    for line in lines[2:]:
        if line == '':
            blocks.append([])
        else:
            blocks[-1].append(line)
    text, left = '\n'.join(lines[:2]) + '\n', [to for to, _, _ in refs]
    for block in blocks:
        piece = '\n' + '\n'.join(block) + '\n'
        if len(text) + len(piece) + len(note(left[1:])) > REFS_LIMIT:
            break
        text, left = text + piece, left[1:]
    return text + note(left)


def grants_path(inst, tid):
    """run/refs/<topic id>.json: {topic id: mode} of the topics the owner's latest message to that topic's session
    refers to; `read` shows each as a link of that mode would (reader.grant), until the next message replaces it."""
    return os.path.join(inst.refs_dir, tid + '.json')


def drop_grants(home, tid):
    """Removes the grants of topic tid in the map folder home (the path grants_path gives, Instance.refs_dir): it
    takes the folder, not the Instance, so that it runs before the map's configuration is read."""
    if _topic_id(tid):
        try:
            os.remove(os.path.join(os.path.abspath(os.path.expanduser(home)), 'run', 'refs', tid + '.json'))
        except FileNotFoundError:
            pass


def agent_busy(home, tid, transcript=None):
    """The session's agent is still on the owner's previous message: that message's time mark (run/activity/<id>
    .prompt, activity_path; home: the map folder, read before its configuration) is newer than the end of the last
    answer (.stop), and the session file (transcript: its path from the hook's input) has no interrupt (Esc) after
    it, the same rule as the map's "working" (server.agent): Esc ends a turn with no hook. A message the owner sends
    meanwhile is queued by Claude Code and its prompt hook runs at once, while the turn of the previous message
    still runs and may still need that message's grants. A mark that is there but cannot be read counts as not
    busy: then the grants go, as they should when in doubt; a missing end mark is the first message's turn."""
    if not _topic_id(tid):
        return False
    times = []
    for kind in ('prompt', 'stop'):
        try:
            with open(os.path.join(os.path.abspath(os.path.expanduser(home)), 'run', 'activity',
                                   '%s.%s' % (tid, kind)), encoding='utf-8') as f:
                times.append(float(f.read().strip()))
        except FileNotFoundError:
            times.append(None)
        except (OSError, ValueError):
            return False
    p, s = times
    if p is None or s is not None and s >= p:
        return False
    esc = sessions.last_interrupt_at(transcript) if isinstance(transcript, str) else None
    return esc is None or esc <= p


def _grants(inst, tid):
    """The grants file of topic tid as {topic id: mode}, {} when there is none or it cannot be read."""
    try:
        with open(grants_path(inst, tid), encoding='utf-8') as f:
            g = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in g.items() if isinstance(k, str) and v in MODE_ORDER} if isinstance(g, dict) else {}


def message_refs(inst, tid, data, keep=False):
    """hook-prompt: the text of the topics the owner's message refers to (data: the hook's input, whose "prompt" is
    the message), or ''; their grants are written before it is printed, so `read` lets the session take what the
    text cut. keep:
    the agent is still on the previous message (agent_busy), whose grants are kept and joined, the most seeing
    mode of each topic."""
    prompt = (data or {}).get('prompt')
    if not isinstance(prompt, str) or '#' not in prompt or not _topic_id(tid):
        return ''
    st = MapState(inst).load()
    if tid not in topics_by_id(st):
        return ''
    refs = parse_refs(prompt, st, tid)
    if not refs:
        return ''
    text = refs_text(inst, st, tid, refs)     # first: one that fails adds no grant to those a running turn keeps
    g = _grants(inst, tid) if keep else {}
    for to, mode, _ in refs:
        if to not in g or MODE_ORDER[mode] < MODE_ORDER[g[to]]:
            g[to] = mode
    atomic_write(grants_path(inst, tid), json.dumps(g))
    return text


# ---------- the static start-up text ----------

def startup_text(inst, t):
    """The short static text for --append-system-prompt-file."""
    card = load_card(inst, t['id'])
    about = (card.about() if card else '') or t.get('name', '')
    if len(about) > 900:
        about = about[:899].rstrip() + ELLIPSIS
    T = inst.executable
    h = history_file(inst, t['id'])
    if h:
        hist = ('The earlier conversation of this topic is in the file %s (about %d KB): the owner\'s messages and the '
                'replies in time order. It is not loaded into the session, apart from the messages an import copied '
                'from it to the start of this session (between Konvolut\'s opening note and its marker where the '
                'imported messages end). If the owner refers to an earlier discussion or details beyond the '
                'conclusions are needed, find the place with search (Grep) or read the file in parts, not as a '
                'whole.' % (h, _size_kb(h)))
    else:
        hist = 'This topic has no earlier conversation: it is a new topic.'
    return '\n'.join([
        '# This session is about one topic: "%s" (id %s)' % (t['label'], t['id']),
        '',
        'Full name: %s' % t['name'],
        'What the topic is about: %s' % about,
        'Answer the owner in the owner\'s language: the language the owner writes to you in.',
        '',
        '## How the topic map works',
        'The owner has split a big conversation into topics (ideas): each topic has its own Claude Code session and '
        'its own card with conclusions, debts (what is left open) and incoming notes from other topics. '
        'A link between topics says how much one topic sees of another: everything, only conclusions, or it '
        'occasionally looks into the data. The owner watches the map and the card of the current topic in the window '
        'on the right and marks debts there.',
        '',
        '## What you receive and when',
        'At the start of the session (and after the conversation is compacted) you receive the fresh card of this '
        'topic and what it sees in other topics. Before each message of the owner you receive only the changes: new '
        'conclusions in the topics this topic sees, what stopped holding there (archived or replaced conclusions, '
        'closed debts), what the owner changed on this topic\'s own card on the map page (your own commands are not '
        'repeated to you), and new notes for it. If nothing changed, nothing arrives. When an item stops holding, stop '
        'relying on it; if a conclusion of this topic rests on it, check that conclusion and archive or replace it; '
        'tell the owner when work was based on it.',
        'Requests from the map start with "Konvolut request:": the owner sent them with a button on the card. Do '
        'what they say, run the commands they name, and answer in one line.',
        '',
        '## Card commands (run them through Bash exactly in this form, the topic is detected automatically)',
        '- %s conclude "text": record a conclusion of this topic. If it replaces earlier conclusions of this topic, '
        'name them: %s conclude "text" --replaces 4,7 (they are archived as replaced).' % (T, T),
        '- %s debt "text": add a debt.' % T,
        '- %s done N: debt number N is done; %s drop N: dropped; %s defer N YYYY-MM-DD: deferred until that date; '
        '%s reopen N: open again. Add --why "one line" to say why (for done: the evidence, such as a commit, a file '
        'or a command\'s result).' % (T, T, T, T),
        '- %s keep N --why "reason": a check found debt number N still needed.' % T,
        '- %s archive N --why "reason": conclusion number N no longer holds (sessions stop receiving it); %s confirm '
        'N --why "reason": a check found it still holds; %s restore N: it holds again.' % (T, T, T),
        '- %s inbox N debt | noted --why "what you did with it" | obsolete --why "the reason": the fate of note '
        'number N in this topic\'s inbox; debt turns it into an open debt (--text "..." words it yourself).' % T,
        '- %s note topic_id "text": send a note to another topic.' % T,
        '- %s new "name" "first thought" --mode conclusions: create a new topic next to this one. '
        '--mode says how the new topic sees this one: all (everything), conclusions (only conclusions), sometimes '
        '(occasionally looks in), none (no link). The owner\'s screen does not switch to it; its session starts '
        'when the owner opens it.' % T,
        'Each command answers with one line. Each item is one line of text, short and to the point. The numbers are '
        'in square brackets in the card and in the texts Konvolut sends.',
        '',
        '## When to use them',
        '- As soon as a decision is made or a result is obtained, record a conclusion in one or two sentences right '
        'away. Do not wait for the end of the conversation.',
        '- If something is left unfinished or postponed, add a debt. When a debt is closed, mark it.',
        '- If a finding concerns another topic, send that topic a note.',
        '- Give every new note from another topic its fate as soon as you receive it.',
        '- If the owner starts talking about another idea, say so in one line and offer to create a new topic for it '
        '(the new command) or to switch to an existing topic on the map. Do not create a topic without the owner\'s '
        'consent.',
        '',
        '## Conversation and card',
        hist,
        'The original conversation of this topic (also what was said before a compaction) or of a topic it sees '
        'everything in, and the helpers (subagents) of that conversation, can be read page by page with %s read '
        '[TOPIC_ID]; the text at the start of the session lists the exact commands.' % T,
        '%s read --card shows this topic\'s card as it is now (what holds, numbered) with what it sees in other '
        'topics; %s read TOPIC_ID --card shows all that holds now in a topic this one sees.' % (T, T),
        'Card of the topic: %s. You may read it; change it with the commands above.' % inst.card_path(t['id']),
        '',
    ])


# ---------- time marks for the map ----------

MARK_ARG = 'mark'                       # hook-prompt TOPIC_ID mark: leave the message mark
FRESH_SOURCES = ('startup', 'resume', 'clear')   # not 'compact': an automatic one comes in the middle of a turn
FORK_SOURCE = 'fork'        # the conversation goes on in a new file under a new id (/bg, or after /login)
ASK_TOOLS = ('AskUserQuestion', 'ExitPlanMode')  # their PreToolUse hook already left the mark, with the call's id


def activity_path(inst, tid, kind):
    return os.path.join(inst.activity_dir, '%s.%s' % (tid, kind))


def _topic_id(tid):
    """The id becomes a file name, so anything that is not a topic id touches no file."""
    return bool(re.fullmatch(r'[a-z0-9_]+', tid or ''))


def record_activity(inst, tid, kind, data=None):
    """kind 'prompt': the owner has sent a message; 'stop': the agent has finished its answer (the time alone);
    'ask' and 'start': the time and `data`, as JSON."""
    if _topic_id(tid):
        now = time.time()
        atomic_write(activity_path(inst, tid, kind), repr(now) if data is None else json.dumps(dict(data, time=now)))


def clear_activity(inst, tid, kind):
    if _topic_id(tid):
        try:
            os.remove(activity_path(inst, tid, kind))
        except FileNotFoundError:
            pass


def hook_input():
    """The hook's input on stdin (a JSON object), or None when it cannot be read."""
    try:
        v = json.loads(sys.stdin.buffer.read().decode('utf-8') or 'null')
    except (OSError, ValueError):
        return None
    return v if isinstance(v, dict) else None


def _text(v):
    return v if isinstance(v, str) and v else None


def _session_id(data):
    """The id of the session in the hook's input (it names the session file), or None."""
    v = data.get('session_id')
    return v if isinstance(v, str) and re.fullmatch(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}', v) else None


def _session_size(data):
    """The size of the session file named in the hook's input now, or None."""
    try:
        return os.path.getsize(data.get('transcript_path'))
    except (OSError, TypeError, ValueError):
        return None


def foreign_start(inst, tid, data):
    """Whether this SessionStart starts no conversation of the topic: a new session (source 'startup') under another
    id than the topic's own, which the map gives every new session of a topic (--session-id). It comes from a process
    that only has the topic's hooks: a spare of Claude Code's background service, started ahead of the next
    background session with the settings of the session that last sent one there (/bg), and kept idle; when a
    conversation is sent there, the same process starts again with source 'fork'. (The service's variable
    CLAUDE_CODE_SESSION_KIND=bg does not reach the processes it starts, so it cannot tell.)"""
    sid = _session_id(data or {})
    if (data or {}).get('source') != 'startup' or sid is None:
        return False
    try:
        t = topics_by_id(MapState(inst).load()).get(tid)
    except Exception:   # noqa: BLE001 - a map that cannot be read: the start is taken as the topic's, as before
        return False
    return t is not None and sid != t.get('session')


def record_start(inst, tid, data):
    """SessionStart: a session that starts, is resumed or cleared answers nothing and asks nothing yet; its
    process starts now. One forked goes on in a new file under a new id (/bg sends it to a background session,
    a new process; a fork in the same process was seen after /login): the start mark names it, the marks of its
    message and question stay, as its turn may go on there. Tasks started before a fork in the same process are
    no longer counted. (data: the hook's input; source 'compact' or unknown changes nothing.)"""
    source = (data or {}).get('source')
    if source not in FRESH_SOURCES + (FORK_SOURCE,):
        return
    if source != FORK_SOURCE:
        clear_activity(inst, tid, 'prompt')
        clear_activity(inst, tid, 'ask')
    record_activity(inst, tid, 'start', {'offset': _session_size(data) or 0, 'session': _session_id(data)})


def record_ask(inst, tid, data):
    """PreToolUse of a question, or PermissionRequest: the agent waits for the owner (data: the hook's input).
    A question's dialog runs both hooks; the second has no id and leaves the first mark as it is."""
    if data is None or data.get('hook_event_name') == 'PermissionRequest' and data.get('tool_name') in ASK_TOOLS:
        return
    record_activity(inst, tid, 'ask', {'tool_use_id': _text(data.get('tool_use_id')),
                                       'tool_name': _text(data.get('tool_name')),
                                       'subagent': bool(data.get('agent_id')), 'offset': _session_size(data),
                                       'session': _session_id(data)})


def activity_time(inst, tid, kind):
    """Epoch seconds of the last such mark, or None."""
    try:
        with open(activity_path(inst, tid, kind), encoding='utf-8') as f:
            return float(f.read().strip())
    except (OSError, ValueError):
        return None


def activity_mark(inst, tid, kind):
    """The last 'ask' or 'start' mark as a dict with a number "time", or None."""
    try:
        with open(activity_path(inst, tid, kind), encoding='utf-8') as f:
            v = json.load(f)
    except (OSError, ValueError):
        return None
    return v if isinstance(v, dict) and type(v.get('time')) in (int, float) else None


# ---------- hooks ----------

def _log_hook_error(inst, kind, tid, e):
    try:
        if inst is not None:
            os.makedirs(inst.run_dir, exist_ok=True)
            with open(inst.hook_log, 'a', encoding='utf-8') as f:
                f.write('%s %s %s: %r\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), kind, tid, e))
    except BaseException:   # noqa: BLE001
        pass


def _marks(inst, kind, tid, mark, data=None):
    """The map's time marks of this hook call (data: the input of hook-start, read before)."""
    if kind == 'hook-start':
        record_start(inst, tid, data)
    elif kind == 'hook-ask':
        record_ask(inst, tid, hook_input())
    elif kind == 'hook-stop' or mark:
        record_activity(inst, tid, 'prompt' if kind == 'hook-prompt' else 'stop')


def _busy(home, tid, transcript):
    """agent_busy; one that fails counts as not busy (the grants go)."""
    try:
        return agent_busy(home, tid, transcript)
    except Exception:   # noqa: BLE001
        return False


def _drop_grants(home, inst, kind, tid):
    """drop_grants; a failure is logged (when inst is known) and stops nothing else."""
    try:
        drop_grants(home, tid)
    except Exception as e:   # noqa: BLE001
        _log_hook_error(inst, kind, tid, e)


def run_hook(make_instance, kind, tid, mark=False, home=None):
    """Never fails the session: any problem means no output and exit code 0. hook-stop and hook-ask print
    nothing at all: output or exit code 2 of a Stop hook would keep the agent working, of a PreToolUse hook
    could refuse or change the tool call, of a PermissionRequest hook could answer the dialog. mark:
    hook-prompt leaves the message mark (MARK_ARG was given). hook-prompt prints the text of the topics the
    message refers to (message_refs) before the delta, and the delta fits in what is left of LIMIT. home: the map
    folder (--home), so that hook-prompt removes the previous message's grants before anything that can fail,
    reading the map's configuration included; unless the agent is still on that message (agent_busy: the owner
    sent this one while it worked, and Claude Code queued it), whose grants then stay for its turn."""
    inst = None
    try:
        keep = data = None
        if kind == 'hook-prompt':
            data = hook_input()
            transcript = (data or {}).get('transcript_path')
            if home:
                keep = _busy(home, tid, transcript)
                if not keep:
                    _drop_grants(home, None, kind, tid)
        elif kind == 'hook-start':
            data = hook_input()
        inst = make_instance()
        if kind == 'hook-start' and foreign_start(inst, tid, data):
            os._exit(0)         # no conversation of the topic: nothing to mark, to tell or to count as delivered
        refs = ''
        if kind == 'hook-prompt':
            # the grants of the previous message never outlive it (again with the folder the map has, as home may
            # be missing or name the same folder another way); read before this message leaves its own time mark
            if keep is None:
                keep = _busy(inst.home, tid, transcript)
            if not keep:
                _drop_grants(inst.home, inst, kind, tid)
        # first and on its own: the map's marks and the session's text must not take each other down
        try:
            _marks(inst, kind, tid, mark, data)
        except Exception as e:   # noqa: BLE001
            _log_hook_error(inst, kind, tid, e)
        if kind == 'hook-prompt':
            # on its own too, and printed at once: neither a failure here nor a busy record lock takes the other down
            try:
                refs = message_refs(inst, tid, data, keep)
            except Exception as e:   # noqa: BLE001
                _log_hook_error(inst, kind, tid, e)
                if not keep:
                    _drop_grants(inst.home, inst, kind, tid)
                refs = ''
            if refs:
                sys.stdout.buffer.write(refs.encode('utf-8'))
                sys.stdout.flush()
        if kind in ('hook-start', 'hook-prompt'):
            # one that cannot get the lock says nothing this time and changes nothing
            with record_lock(inst):
                if kind == 'hook-start':
                    text, now = session_start_text(inst, tid)
                else:       # a blank line between the two texts
                    text, now = prompt_delta_text(inst, tid, LIMIT - len(refs) - 1 if refs else None)
                    text = '\n' + text if refs and text else text
                if text:
                    sys.stdout.buffer.write(text.encode('utf-8'))
                    sys.stdout.flush()
                if now is not None:     # saved after the output, so a failed write is delivered again next time
                    save_delivered(inst, tid, now)
    except BaseException as e:   # noqa: BLE001 - a hook must never break the prompt
        _log_hook_error(inst, kind, tid, e)
    os._exit(0)
