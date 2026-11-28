"""The commands a topic session calls. The topic is taken from $TOPIC_ID (set in each tab).

They change the card files directly, so they work with or without the map server; a running
server notices the change within a second. Each command answers with one line.
"""
import os
import re

from . import cards
from .errors import KonvolutError
from .state import MODE_ARGS, MODE_HOW, MapState, create_topic, topics_by_id

USAGE = '''Commands for a topic session (the topic is taken from the TOPIC_ID variable):
  konvolut conclude "text"             record a conclusion
  konvolut debt "text"                 add a debt
  konvolut done N | drop N             debt N is done | dropped
  konvolut defer N YYYY-MM-DD          defer debt N until that date
  konvolut reopen N                    open debt N again
  konvolut note topic_id "text"        send a note to another topic
  konvolut new "name" ["first thought"] [--mode all|conclusions|sometimes|none]'''

NAMES = ('conclude', 'debt', 'done', 'drop', 'defer', 'reopen', 'note', 'new')


def _own_topic(st, env):
    tid = env.get('TOPIC_ID', '')
    by_id = topics_by_id(st)
    if not tid:
        raise KonvolutError('Do not know which topic this is: there is no TOPIC_ID variable (it is set in the '
                            'topic tab).')
    if tid not in by_id:
        raise KonvolutError('Topic %s is not on the map.' % tid)
    return by_id[tid], by_id


def _num(s):
    m = re.fullmatch(r'\[?(\d+)\]?', (s or '').strip())
    if not m:
        raise KonvolutError('The debt number is the number in square brackets in the card, for example 3.')
    return int(m.group(1))


def run_command(inst, argv, env=None):
    """Runs one session command; returns its one-line answer or raises KonvolutError."""
    env = os.environ if env is None else env
    if not argv:
        raise KonvolutError(USAGE)
    cmd, args = argv[0], argv[1:]
    st = MapState(inst).load()
    if cmd == 'conclude':
        t, _ = _own_topic(st, env)
        it = cards.add_conclusion(inst, t['id'], ' '.join(args), t['name'])
        return 'Conclusion recorded in the card of topic "%s" (%s).' % (t['label'], it['date'])
    if cmd == 'debt':
        t, _ = _own_topic(st, env)
        it = cards.add_debt(inst, t['id'], ' '.join(args), t['name'])
        return 'Debt [%d] added to the card of topic "%s".' % (it['num'], t['label'])
    if cmd in ('done', 'drop', 'defer', 'reopen'):
        t, _ = _own_topic(st, env)
        if not args:
            raise KonvolutError('Give the debt number, for example: konvolut %s 3' % cmd)
        status = {'done': 'done', 'drop': 'dropped', 'defer': 'deferred', 'reopen': 'open'}[cmd]
        if cmd == 'defer' and len(args) < 2:
            raise KonvolutError('Give the date: konvolut defer %s YYYY-MM-DD' % args[0])
        it = cards.set_debt_status(inst, t['id'], _num(args[0]), status, args[1] if len(args) > 1 else None)
        word = {'done': 'is done', 'dropped': 'is dropped', 'deferred': 'is deferred until ' + it['until'],
                'open': 'is open again'}[status]
        return 'Debt [%d] in topic "%s" %s.' % (it['num'], t['label'], word)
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
