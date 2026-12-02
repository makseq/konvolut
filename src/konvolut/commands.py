"""The commands a topic session calls. The topic is taken from $TOPIC_ID (set in each tab).

They change the card files directly, so they work with or without the map server; a running
server notices the change within a second. Each command answers with one line.

The commands that change an item take options after their words, each in one word or as --name=value:
--why "one line" (the evidence of a done, the reason of a drop or an archive, why a debt is still needed,
what was done with a note), --by session|check|build (who made the change: the session on its own, or a
check or a build the owner asked for with a button on the map; the owner's own changes come from the
page), --replaces N,M (conclude; it takes every following word made of numbers) and --text (inbox N debt).
`debt` and `note` take all their words as the text, options or not.

The items a command changed on the topic's own card are acknowledged in the session's delivery record
(context.acknowledge), so that the text before the next message names only what someone else changed.
"""
import os
import re

from . import cards, context
from .errors import KonvolutError
from .state import MODE_ARGS, MODE_HOW, MapState, create_topic, topics_by_id

USAGE = '''Commands for a topic session (the topic is taken from the TOPIC_ID variable):
  konvolut conclude "text" [--replaces N,M]    record a conclusion (it replaces conclusions N and M)
  konvolut debt "text"                          add a debt
  konvolut done N | drop N [--by check|build] [--why "..."]   debt N is done | dropped (build: done only)
  konvolut defer N YYYY-MM-DD [--why "..."]     defer debt N until that date
  konvolut reopen N [--why "..."]               open debt N again
  konvolut keep N --why "..."                   a check found debt N still needed
  konvolut archive N --why "..." [--by check]   conclusion N no longer holds
  konvolut confirm N --why "..."                a check found conclusion N still holds
  konvolut restore N                            conclusion N holds again
  konvolut inbox N debt [--text "..."] | noted --why "..." | obsolete --why "..."   the fate of note N
  konvolut note topic_id "text"                 send a note to another topic
  konvolut new "name" ["first thought"] [--mode all|conclusions|sometimes|none]'''

NAMES = ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'keep', 'archive', 'confirm', 'restore', 'inbox',
         'note', 'new')
# the options each command that changes an item takes, and who may be named with --by
OPTIONS = {'conclude': ('replaces',), 'done': ('by', 'why'), 'drop': ('by', 'why'), 'defer': ('why',),
           'reopen': ('why',), 'keep': ('why',), 'archive': ('by', 'why'), 'confirm': ('why',), 'restore': (),
           'inbox': ('why', 'text')}
BY = {'done': ('session', 'check', 'build'), 'drop': ('session', 'check'), 'archive': ('session', 'check')}
NO_VALUE = {'why': '--why needs a text: --why "one line".', 'by': '--by needs who: --by session, check or build.',
            'text': '--text needs a text: --text "the debt in one line".',
            'replaces': '--replaces needs the numbers: --replaces 4,7.'}
OPTION_RE = re.compile(r'--([A-Za-z][\w-]*)(=.*)?', re.S)
NUMBERS_RE = re.compile(r'[\d\[\],\s]+')
NEED_WHY = '--why is needed: say in one line why.'
NEED_EVIDENCE = 'A done from a check or a build needs the evidence: --why "a commit, a file or a command\'s result".'
NOT_NOTED = 'Konvolut could not note this change, so it may mention it again with the next message.'


def _own_topic(st, env):
    tid = env.get('TOPIC_ID', '')
    by_id = topics_by_id(st)
    if not tid:
        raise KonvolutError('Do not know which topic this is: there is no TOPIC_ID variable (it is set in the '
                            'topic tab).')
    if tid not in by_id:
        raise KonvolutError('Topic %s is not on the map.' % tid)
    return by_id[tid], by_id


def _num(s, noun='debt'):
    m = re.fullmatch(r'\[?(\d+)\]?', (s or '').strip())
    if not m:
        raise KonvolutError('The %s number is the number in square brackets in the card, for example 3.' % noun)
    return int(m.group(1))


def _opts(cmd, args):
    """({option: value}, the other words). An option is a word that is exactly --name, its value the next
    word (for --replaces every next word made of digits, brackets and commas), or --name=value; any other
    word is an argument, so a quoted text that merely contains "--why" stays text."""
    opts, words, i = {}, [], 0
    while i < len(args):
        m = OPTION_RE.fullmatch(args[i])
        i += 1
        if not m:
            words.append(args[i - 1])
            continue
        name = m.group(1)
        if name not in OPTIONS[cmd]:
            raise KonvolutError('Unknown option --%s for konvolut %s.' % (name, cmd))
        vals = [m.group(2)[1:]] if m.group(2) is not None else []
        if name == 'replaces':
            while i < len(args) and NUMBERS_RE.fullmatch(args[i]):
                vals.append(args[i])
                i += 1
        elif not vals and i < len(args) and not OPTION_RE.fullmatch(args[i]):
            vals.append(args[i])
            i += 1
        value = ' '.join(vals).strip()
        if not value:
            raise KonvolutError(NO_VALUE[name])
        opts[name] = value
    return opts, words


def _replaces(value):
    """The numbers of --replaces: "4,7", "[4],[7]", "4, 7" or "[4] [7]"."""
    if not NUMBERS_RE.fullmatch(value) or not re.search(r'\d', value):
        raise KonvolutError('--replaces takes the numbers of the conclusions it replaces, for example --replaces 4,7.')
    return list(dict.fromkeys(int(n) for n in re.findall(r'\d+', value)))


def _only(cmd, words, n):
    """A command takes n words besides its options: more would be lost (a reason without --why, say)."""
    if len(words) > n:
        hint = ' Say why with --why "one line".' if 'why' in OPTIONS[cmd] else ''
        raise KonvolutError('konvolut %s does not take "%s".%s' % (cmd, ' '.join(words[n:]), hint))


def _who(cmd, opts):
    by = opts.get('by', 'session').lower()
    if by not in BY.get(cmd, ('session',)):
        if by == 'build':
            raise KonvolutError('--by for konvolut %s is session or check (a build ends with done).' % cmd)
        raise KonvolutError('--by is session, check or build (the owner\'s changes come from the map page).')
    return by


def _why(opts, by, needed=False, missing=NEED_WHY):
    """The reason, as the card keeps it; it is needed for some commands and for every check or build."""
    why = cards.clean_why(opts.get('why', ''))
    if not why and (needed or by in ('check', 'build')):
        raise KonvolutError(missing)
    return why


def _by_word(by):
    return '' if by == 'session' else ' (by %s)' % by


def run_command(inst, argv, env=None):
    """Runs one session command; returns its one-line answer or raises KonvolutError. The items it changed on the
    topic's own card are acknowledged; when that fails the card is changed all the same, and a second line says
    that the change may be mentioned again."""
    env = os.environ if env is None else env
    changed = []
    said = _command(inst, argv, env, changed)
    if changed:
        try:
            context.acknowledge(inst, env['TOPIC_ID'], changed)
        except Exception:   # noqa: BLE001 - the card is written: the command did what it was asked
            said += '\n' + NOT_NOTED
    return said


def _command(inst, argv, env, changed):
    """run_command without the acknowledgement: the items of the own card it changed are added to changed (keep,
    confirm, note and new change none that the session is told of)."""
    if not argv:
        raise KonvolutError(USAGE)
    cmd, args = argv[0], argv[1:]
    st = MapState(inst).load()
    if cmd == 'conclude':
        t, _ = _own_topic(st, env)
        opts, words = _opts(cmd, args)
        nums = _replaces(opts['replaces']) if 'replaces' in opts else []
        it = cards.add_conclusion(inst, t['id'], ' '.join(words), t['name'], nums)
        changed.append(it)
        if nums:        # the conclusions it replaced, archived in the same write
            card = cards.load_card(inst, t['id'])
            changed += [c for c in (card.numbered('conclusions', n) for n in nums) if c is not None]
        said = 'Conclusion [%d] recorded in the card of topic "%s" (%s).' % (it['num'], t['label'], it['date'])
        if nums:
            said += ' Archived as replaced by [%d]: %s.' % (it['num'], ', '.join('[%d]' % n for n in nums))
        return said
    if cmd == 'debt':
        t, _ = _own_topic(st, env)
        it = cards.add_debt(inst, t['id'], ' '.join(args), t['name'])
        changed.append(it)
        return 'Debt [%d] added to the card of topic "%s".' % (it['num'], t['label'])
    if cmd in ('done', 'drop', 'defer', 'reopen', 'keep'):
        t, _ = _own_topic(st, env)
        opts, words = _opts(cmd, args)
        if not words:
            raise KonvolutError('Give the debt number, for example: konvolut %s 3' % cmd)
        if cmd == 'defer' and len(words) < 2:
            raise KonvolutError('Give the date: konvolut defer %s YYYY-MM-DD' % words[0])
        _only(cmd, words, 2 if cmd == 'defer' else 1)
        num = _num(words[0])
        if cmd == 'keep':
            it = cards.keep_debt(inst, t['id'], num, _why(opts, 'check'))
            word = 'stays open' if cards.debt_state(it) == 'open' else 'stays deferred until ' + it['until']
            return 'Debt [%d] in topic "%s" %s (checked).' % (it['num'], t['label'], word)
        by = _who(cmd, opts)
        status = {'done': 'done', 'drop': 'dropped', 'defer': 'deferred', 'reopen': 'open'}[cmd]
        it = cards.set_debt_status(inst, t['id'], num, status, words[1] if cmd == 'defer' else None, by,
                                   _why(opts, by, missing=NEED_EVIDENCE if cmd == 'done' else NEED_WHY))
        changed.append(it)
        word = {'done': 'is done', 'dropped': 'is dropped', 'deferred': 'is deferred until ' + it['until'],
                'open': 'is open again'}[status]
        return 'Debt [%d] in topic "%s" %s%s.' % (it['num'], t['label'], word, _by_word(by))
    if cmd in ('archive', 'confirm', 'restore'):
        t, _ = _own_topic(st, env)
        opts, words = _opts(cmd, args)
        if not words:
            raise KonvolutError('Give the conclusion number, for example: konvolut %s 3' % cmd)
        _only(cmd, words, 1)
        num = _num(words[0], 'conclusion')
        if cmd == 'restore':
            it = cards.set_conclusion_state(inst, t['id'], 'active', num=num)
            changed.append(it)
            return 'Conclusion [%d] in topic "%s" holds again.' % (it['num'], t['label'])
        if cmd == 'confirm':
            it = cards.confirm_conclusion(inst, t['id'], num, _why(opts, 'check'))
            return 'Conclusion [%d] in topic "%s" still holds (checked).' % (it['num'], t['label'])
        by = _who(cmd, opts)
        it = cards.set_conclusion_state(inst, t['id'], 'archived', by, _why(opts, by, True), num=num)
        changed.append(it)
        return 'Conclusion [%d] in topic "%s" is archived%s.' % (it['num'], t['label'], _by_word(by))
    if cmd == 'inbox':
        t, _ = _own_topic(st, env)
        opts, words = _opts(cmd, args)
        if len(words) < 2:
            raise KonvolutError('Give the note number and its fate, for example: konvolut inbox 3 noted --why "..."')
        _only(cmd, words, 2)
        num, fate = _num(words[0], 'note'), words[1].lower()
        if fate not in ('debt', 'noted', 'obsolete'):
            raise KonvolutError('The fate of a note is debt, noted or obsolete.')
        if fate != 'debt' and 'text' in opts:
            raise KonvolutError('--text words the debt a note becomes: konvolut inbox %d debt --text "...".' % num)
        why = _why(opts, 'session', fate != 'debt')
        if fate == 'debt':
            note, debt = cards.set_note_fate(inst, t['id'], 'debt', 'session', why, num=num, text=opts.get('text'))
            changed += [note, debt]
            return 'Note [%d] in topic "%s" became debt [%d].' % (note['num'], t['label'], debt['num'])
        note = cards.set_note_fate(inst, t['id'], fate, 'session', why, num=num)
        changed.append(note)
        return 'Note [%d] in topic "%s" is %s.' % (note['num'], t['label'], fate)
    if cmd == 'note':
        t, by_id = _own_topic(st, env)
        if len(args) < 2:
            raise KonvolutError('Needed: konvolut note topic_id "text"')
        to = args[0]
        if to not in by_id:
            raise KonvolutError('There is no topic with id "%s". There are: %s.' % (to, ', '.join(sorted(by_id))))
        if to == t['id']:
            raise KonvolutError('This is your own topic: record a conclusion or a debt for it.')
        cards.add_note(inst, to, t['id'], t['label'], ' '.join(args[1:]), by_id[to]['name'])
        return 'Note sent to topic "%s".' % by_id[to]['label']
    if cmd == 'new':
        t, _ = _own_topic(st, env)
        mode = 'conclusions_only'
        rest = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == '--mode' or a.startswith('--mode='):
                val = a.split('=', 1)[1] if '=' in a else (args[i + 1] if i + 1 < len(args) else '')
                i += 1 if '=' in a else 2
                if val.lower() not in MODE_ARGS:
                    raise KonvolutError('Mode: all (everything), conclusions (only conclusions), sometimes '
                                        '(occasionally), none (no link).')
                mode = MODE_ARGS[val.lower()]
                continue
            rest.append(a)
            i += 1
        if not rest:
            raise KonvolutError('A name is needed: konvolut new "name" ["first thought"]')
        nt = create_topic(inst, rest[0], '\n'.join(rest[1:]), mode, t['id'])
        how = 'It sees this topic: %s.' % MODE_HOW[mode] if mode else 'It has no link to this topic.'
        return ('Created topic "%s" (id %s). %s Its session starts when the owner opens it on the map.'
                % (nt['label'], nt['id'], how))
    raise KonvolutError(USAGE)
