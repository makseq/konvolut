"""Topic cards: cards/<topic id>.md, plain text the owner may edit by hand.

Free text before the first "## " header and any unknown line or section are kept as they
are. Known sections and their item lines (one item = one line):

  ## About         free text
  ## Conclusions   - [N] YYYY-MM-DD HH:MM:SS · text[ · VERB STAMP by WHO[: why]]
                   VERB: archived (sessions no longer receive it) | checked (a check confirmed it)
  ## Debts         - [N] open · YYYY-MM-DD HH:MM:SS · text[ · [checked STAMP ]by WHO[: why]]
                   status: open | done | dropped | deferred until YYYY-MM-DD;
                   the stamp is that of the last status change, "checked" is when a check kept it
  ## Inbox         - [N] YYYY-MM-DD HH:MM:SS · new · from <topic id> "label" · text[ · FATE STAMP by WHO[: why]]
                   new: its fate is undecided; read: decided, FATE = noted | obsolete | debt [M]
                   (read without a fate is noted: the owner's "mark read" of older versions)

Each kind has its own numbers [N]. The tail at the end of a line says who changed the item last
(WHO: owner on the page, session by itself, check, build) and why, in one line without "·"; the
tails of conclusions and notes carry a stamp of their own, because the item's stamp is part of its
key. A tail is read only on a line with a number: a line without one (written before items had
numbers, or by hand) reads as it always did, all its rest is text, and it gets its number when the
program next writes the card. Keys (what sessions were sent, see context.py) are made from the
stamp, text and sender (a debt's from its number) and never from a tail, so numbering, archiving
or deciding changes no key. The program never writes a text that would read back as a tail
(safe_text).

An item's stamp is its date and the local time to the second; items written before the program
wrote times have the date alone and keep it. The parser is lenient: a debt line without number
or status, "- [ ] text" and "- [x] text", and dates written as DD.MM.YYYY are understood; such a
line is rewritten in the canonical form when the program changes it, and an item line without a
number whenever the program writes the card (ready_card writes it before a number is shown or
sent); every other line is written back byte for byte. Indented lines are details of the item
above and are kept as text. Every change re-reads the card under the write lock and replaces the
file atomically.
"""
import datetime
import hashlib
import re

from .errors import KonvolutError
from .storage import WriteLock, atomic_write, file_sig, read_settled, read_text

DOT = '·'          # the separator inside an item line
SEP = ' ' + DOT + ' '
ELLIPSIS = '…'
CARD_TRIES = 5     # a change is applied again this many times while someone else keeps saving the card
WHO = ('owner', 'session', 'check', 'build')    # who changed an item: the owner on the page, the session by
WHY_MAX = 300                                   # itself, a check or a build it was asked for; a reason's length

# ---------- dates ----------

# DATE is a calendar date, all that a deferral's "until" ever holds; STAMP is an item's stamp: a date,
# followed by the local time to the second on items written since the program writes times.
DATE = r'\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}'
STAMP = r'(?:' + DATE + r')(?:\s+\d{2}:\d{2}:\d{2})?'


def today():
    return datetime.date.today()


def now_stamp():
    """The stamp of an item written or changed now: the local date and time to the second."""
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def fmt_date(d):
    return d.isoformat()


def parse_date(s):
    s = (s or '').strip()
    for fmt in ('%Y-%m-%d', '%d.%m.%Y'):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def norm_date(s):
    d = parse_date(s)
    return fmt_date(d) if d else (s or '').strip()


def norm_stamp(s):
    """The date of a stamp as YYYY-MM-DD and its time as written: a stamp with a date alone stays so,
    and keys made from it stay what they were."""
    parts = (s or '').split(None, 1)
    return ' '.join([norm_date(parts[0])] + parts[1:]) if parts else ''


def one_line(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def clean_why(s):
    """A reason as a tail holds it: one line, the separator written as a comma (a tail never holds one), at
    most WHY_MAX characters."""
    s = re.sub(r'\s*' + DOT + r'\s*', ', ', one_line(s)).strip(' ,')
    return s if len(s) <= WHY_MAX else s[:WHY_MAX - 1].rstrip() + ELLIPSIS


# ---------- parsing and rendering ----------

SECTIONS = [('about', 'About'), ('conclusions', 'Conclusions'), ('debts', 'Debts'), ('inbox', 'Inbox')]
SECTION_TITLE = dict(SECTIONS)
SECTION_ORDER = [k for k, _ in SECTIONS]
ITEM_KINDS = ('conclusions', 'debts', 'inbox')


def _norm_head(s):
    return re.sub(r'\s+', ' ', s.strip().rstrip(':').strip().lower())


SECTION_KIND = {_norm_head(title): kind for kind, title in SECTIONS}
HEAD_RE = re.compile(r'^#{2,3}\s+(.*?)\s*$')
BULLET = r'^[-*•]\s+'
# A conclusion's or a note's number needs a space after it, so a line that merely starts with "[4]abc"
# stays text (a debt's number is read as it always was).
NUM = r'(?:\[(?P<num>\d+)\]\s+)?'
CONCL_RE = re.compile(BULLET + NUM + r'(?:(?P<date>' + STAMP + r')\s*' + DOT + r'\s*)?(?P<text>\S.*?)\s*$')
CHECK_RE = re.compile(BULLET + r'\[(?P<x>[ xX])\]\s+(?P<text>\S.*?)\s*$')
DEBT_RE = re.compile(
    BULLET + r'(?:\[(?P<num>\d+)\]\s*)?'
    r'(?:(?P<status>open|done|dropped|deferred\s+until\s+(?P<until>' + DATE + r'))'
    r'\s*(?:' + DOT + r'\s*(?P<date>' + STAMP + r')\s*)?' + DOT + r'\s*)?'
    r'(?P<text>\S.*?)\s*$', re.I)
NOTE_RE = re.compile(
    BULLET + NUM + r'(?:(?P<date>' + STAMP + r')\s*' + DOT + r'\s*)?'
    r'(?:(?P<status>new|read)\s*' + DOT + r'\s*)?'
    r'(?:from\s+(?P<from>[A-Za-z0-9_]+)(?:\s*"(?P<flabel>[^"]*)")?\s*' + DOT + r'\s*)?'
    r'(?P<text>\S.*?)\s*$', re.I)
# The tail, taken off the text of a numbered item: the text is lazy and a reason never holds the
# separator, so the tail is the last " · " segment of the line, and only when that whole segment reads
# as one ("by WHO" is in every tail): "· by check: x · more" or "· archived" alone stay text.
BY = r'by\s+(?P<by>' + '|'.join(WHO) + r')(?::\s*(?P<why>[^' + DOT + r']*?))?'


def _tail_re(verb):
    return re.compile(r'\s*(?P<text>\S.*?)\s+' + DOT + r'\s+(?P<tail>' + verb + BY + r')\s*$', re.I)


TAIL_RE = {
    'c': _tail_re(r'(?P<verb>archived|checked)(?:\s+(?P<at>' + STAMP + r'))?\s+'),
    'd': _tail_re(r'(?:checked\s+(?P<at>' + STAMP + r')\s+)?'),
    'n': _tail_re(r'(?P<fate>noted|obsolete|debt\s+\[(?P<fnum>\d+)\])(?:\s+(?P<at>' + STAMP + r'))?\s+'),
}
# the fields that came with numbers and tails, as an item made by code (or by migrate) without them has them
NEW_FIELDS = {'c': {'num': None, 'verb': '', 'at': '', 'by': '', 'why': ''},
              'd': {'at': '', 'by': '', 'why': ''},
              'n': {'num': None, 'fate': '', 'fnum': None, 'at': '', 'by': '', 'why': ''}}
STATUS_WORD = {'open': 'open', 'done': 'done', 'dropped': 'dropped', 'deferred': 'deferred until'}
ABOUT_EMPTY = '(not described yet)'
CARD_HINT = ('<!-- A topic card of the topic map. Item lines: conclusion "- [number] YYYY-MM-DD HH:MM:SS ' + DOT +
             ' text"; debt "- [number] open ' + DOT + ' YYYY-MM-DD HH:MM:SS ' + DOT + ' text" (instead of "open" it '
             'can be: done, dropped, deferred until YYYY-MM-DD; the time is that of the last status change); note '
             'from another topic "- [number] YYYY-MM-DD HH:MM:SS ' + DOT + ' new ' + DOT + ' from topic_id "label" ' +
             DOT + ' text" (new until its fate is decided, then read). Each kind has its own numbers (a line added '
             'without one gets it). A line may end '
             'with who changed the item last and why: debt "' + DOT + ' by session: reason" ("' + DOT + ' checked '
             'YYYY-MM-DD HH:MM:SS by check: reason" when a check kept it), conclusion "' + DOT + ' archived '
             'YYYY-MM-DD HH:MM:SS by owner: reason" (or checked), note "' + DOT + ' noted YYYY-MM-DD HH:MM:SS by '
             'session: reason" (or obsolete, or debt [number]); who is owner, session, check or build, and the reason '
             'holds no "' + DOT + '". The time may be left out. The program leaves other lines and sections alone. -->')


def short_hash(*parts):
    return hashlib.sha1('\x1f'.join(str(p) for p in parts).encode('utf-8')).hexdigest()[:10]


def _split_tail(it):
    """Takes the tail off the text of a numbered item (no number, no tail) into at, by and why; returns the
    match (for the kind's own groups) or None."""
    m = TAIL_RE[it['t']].match(it['text']) if it['num'] else None
    if m:
        it.update(text=m['text'], at=norm_stamp(m['at']), by=m['by'].lower(), why=m['why'] or '')
    return m


def parse_item(kind, line):
    s = line.rstrip('\r')
    if kind == 'conclusions':
        m = CONCL_RE.match(s)
        if m:
            it = dict(NEW_FIELDS['c'], t='c', num=int(m['num']) if m['num'] else None, date=norm_stamp(m['date']),
                      text=m['text'], raw=line)
            tm = _split_tail(it)
            if tm:
                it['verb'] = tm['verb'].lower()
            return it
    elif kind == 'debts':
        m = CHECK_RE.match(s)
        if m:
            return dict(NEW_FIELDS['d'], t='d', num=None, status='open' if m['x'] == ' ' else 'done', until='',
                        date='', text=m['text'], raw=line, dirty=True)
        m = DEBT_RE.match(s)
        if m:
            st = (m['status'] or 'open').lower()
            status = ('open' if st.startswith('open') else 'done' if st.startswith('done')
                      else 'dropped' if st.startswith('dropped') else 'deferred')
            it = dict(NEW_FIELDS['d'], t='d', num=int(m['num']) if m['num'] else None, status=status,
                      until=norm_date(m['until']) if status == 'deferred' else '', date=norm_stamp(m['date']),
                      text=m['text'], raw=line)
            _split_tail(it)
            return it
    elif kind == 'inbox':
        m = NOTE_RE.match(s)
        if m:
            st = (m['status'] or 'new').lower()
            it = dict(NEW_FIELDS['n'], t='n', num=int(m['num']) if m['num'] else None, date=norm_stamp(m['date']),
                      status='read' if st.startswith('read') else 'new', text=m['text'], raw=line,
                      **{'from': m['from'] or '', 'from_label': m['flabel'] or ''})
            tm = _split_tail(it)
            if tm:      # a decided note is "read", whatever its status word says
                it.update(status='read', fate='debt' if tm['fnum'] else tm['fate'].lower(),
                          fnum=int(tm['fnum']) if tm['fnum'] else None)
            return it
    return None


def safe_text(t, text):
    """The text of an item ('c', 'd' or 'n') as the program writes it: a text that itself ends in what would
    read as a tail (typed by a person, or an old line that gets its number) has a comma instead of the
    separator in front of that part, again until nothing reads as a tail, so the line reads back the same."""
    while True:
        m = TAIL_RE[t].match(text)
        if not m:
            return text
        text = m['text'] + ', ' + m['tail']


def _tail(verb, it):
    if not it['by']:
        return ''
    head = verb + ' ' + (it['at'] + ' ' if it['at'] else '') if verb else ''
    return SEP + head + 'by ' + it['by'] + (': ' + it['why'] if it['why'] else '')


def render_item(it):
    if not it.get('dirty') and it.get('raw') is not None:
        return it['raw']
    date = it['date'] + SEP if it['date'] else ''
    if it['t'] == 'c':
        return '- [%d] %s%s%s' % (it['num'], date, it['text'], _tail(it['verb'], it) if it['verb'] else '')
    if it['t'] == 'd':
        st = STATUS_WORD[it['status']] + (' ' + it['until'] if it['status'] == 'deferred' else '')
        return '- [%d] %s%s%s%s%s' % (it['num'], st, SEP, date, it['text'], _tail('checked' if it['at'] else '', it))
    frm = ''
    if it['from']:
        frm = 'from ' + it['from'] + (' "%s"' % it['from_label'].replace('"', "'") if it['from_label'] else '') + SEP
    fate = 'debt [%d]' % it['fnum'] if it['fate'] == 'debt' else it['fate']
    return '- [%d] %s%s%s%s%s' % (it['num'], date, 'read' if it['status'] == 'read' else 'new', SEP + frm, it['text'],
                                  _tail(fate, it) if fate else '')


class Card:
    """A parsed card: lines before the first section, then blocks [kind or None, header line, entries];
    an entry is a raw line (kept verbatim) or an item dict."""

    def __init__(self, head, blocks):
        self.head = head
        self.blocks = blocks
        self.finalize()

    def items(self, kind):
        return [e for b in self.blocks if b[0] == kind for e in b[2] if isinstance(e, dict)]

    def about(self):
        lines = [e for b in self.blocks if b[0] == 'about' for e in b[2] if isinstance(e, str)]
        text = '\n'.join(lines).strip()
        return '' if text == ABOUT_EMPTY else text

    def finalize(self):
        """Numbers for items without one (or with a duplicate number; each kind has its own), the texts of the
        items about to be written made safe, keys and fingerprints. A key never depends on a number (but a
        debt's), a tail or a status, so numbering an old card or archiving, keeping or deciding an item changes
        no key; a fingerprint stays what it was for an item without a tail, so nothing on an old card is "new"
        after an upgrade, and with a tail it changes with every verdict."""
        for kind in ITEM_KINDS:
            items = self.items(kind)
            for it in items:
                for k, v in NEW_FIELDS[it['t']].items():
                    it.setdefault(k, v)
            used = set()
            nxt = max([it['num'] for it in items if it['num']] or [0]) + 1
            for it in items:
                if not it['num'] or it['num'] in used:
                    it['num'] = nxt
                    nxt += 1
                    it['dirty'] = True
                used.add(it['num'])
        seen = {}
        for kind in ITEM_KINDS:
            for it in self.items(kind):
                if it.get('dirty'):
                    it['text'] = safe_text(it['t'], it['text'])
                if it['t'] == 'c':
                    it['state'] = 'archived' if it['verb'] == 'archived' else 'active'
                    base = 'c' + short_hash(it['date'], it['text'])
                    fp = 'c' + short_hash(it['date'], it['text'], it['verb'], it['at']) if it['verb'] else base
                elif it['t'] == 'd':
                    base = 'd%d' % it['num']
                    fp = 'd' + short_hash(*[it[k] for k in ('num', 'status', 'until', 'text')] +
                                          ([it['at'], it['by'], it['why']] if it['by'] else []))
                else:
                    base = 'n' + short_hash(it['date'], it['from'], it['text'])
                    fp = 'n' + short_hash(*[it[k] for k in ('date', 'from', 'text', 'status')] +
                                          ([it['fate'], it['fnum'], it['by'], it['why']] if it['fate'] else []))
                n = seen.get(base, 0) + 1
                seen[base] = n
                it['key'] = base if n == 1 else '%s-%d' % (base, n)
                it['fp'] = fp if n == 1 else '%s-%d' % (fp, n)

    def fingerprints(self):
        return {it['fp'] for k in ITEM_KINDS for it in self.items(k)}

    def block(self, kind):
        """The first block of this kind; created in its usual place if the card has none."""
        for b in self.blocks:
            if b[0] == kind:
                return b
        rank = SECTION_ORDER.index(kind)
        pos = 0
        for i, b in enumerate(self.blocks):
            if b[0] in SECTION_ORDER and SECTION_ORDER.index(b[0]) < rank:
                pos = i + 1
        if pos and self.blocks[pos - 1][2] and self.blocks[pos - 1][2][-1] != '':
            self.blocks[pos - 1][2].append('')
        b = [kind, '## ' + SECTION_TITLE[kind], ['']]
        self.blocks.insert(pos, b)
        return b

    def add(self, kind, item):
        entries = self.block(kind)[2]
        at = 0
        for i, e in enumerate(entries):
            if isinstance(e, dict) or e.strip():
                at = i + 1
        item['dirty'] = True
        entries.insert(at, item)
        if at == len(entries) - 1:
            entries.append('')
        self.finalize()
        return item

    def numbered(self, kind, num):
        for it in self.items(kind):
            if it['num'] == num:
                return it
        return None

    def debt(self, num):
        return self.numbered('debts', num)

    def find(self, key):
        for k in ITEM_KINDS:
            for it in self.items(k):
                if it['key'] == key:
                    return it
        return None

    def render(self):
        out = list(self.head)
        for kind, header, entries in self.blocks:
            out.append(header)
            out.extend(render_item(e) if isinstance(e, dict) else e for e in entries)
        return '\n'.join(out)


def parse_card(text):
    head, blocks, block = [], [], None
    for line in text.split('\n'):
        m = HEAD_RE.match(line.rstrip('\r'))
        if m:
            block = [SECTION_KIND.get(_norm_head(m.group(1))), line, []]
            blocks.append(block)
        elif block is None:
            head.append(line)
        else:
            it = parse_item(block[0], line) if block[0] else None
            block[2].append(it if it is not None else line)
    return Card(head, blocks)


def new_card_text(title, about):
    return '\n'.join(['# ' + one_line(title), '', CARD_HINT, '',
                      '## About', (about or '').strip() or ABOUT_EMPTY, '',
                      '## Conclusions', '', '## Debts', '', '## Inbox', ''])


def set_title(inst, tid, title):
    """The card's title line ("# ..." before its first section) becomes `title` (a renamed topic)."""
    def fn(card):
        line = '# ' + one_line(title)
        i = next((i for i, x in enumerate(card.head) if x.startswith('# ')), None)
        if i is None:
            card.head.insert(0, line)
        else:
            card.head[i] = line
    update_card(inst, tid, fn, title)


def debt_state(it, day=None):
    """open | deferred | done | dropped; a deferral whose date has come counts as open again."""
    if it['status'] != 'deferred':
        return it['status']
    until = parse_date(it['until'])
    return 'deferred' if until and until > (day or today()) else 'open'


def open_debts(card):
    return [d for d in (card.items('debts') if card else []) if debt_state(d) == 'open']


def active_conclusions(card):
    """The conclusions that hold (not archived): the ones sessions receive."""
    return [c for c in (card.items('conclusions') if card else []) if c['state'] == 'active']


def note_fate(it):
    """undecided | noted | obsolete | debt. A note without a fate in its tail is undecided while it is "new";
    a "read" one is noted (the owner's "mark read" of older versions, with no who, when or why)."""
    return it['fate'] or ('undecided' if it['status'] == 'new' else 'noted')


def undecided_notes(card):
    return [n for n in (card.items('inbox') if card else []) if note_fate(n) == 'undecided']


def card_summary(card, day=None):
    """open debts, and as "unread" the undecided notes (the name the page has always read)."""
    if card is None:
        return {'open': 0, 'unread': 0}
    return {'open': sum(1 for d in card.items('debts') if debt_state(d, day) == 'open'),
            'unread': len(undecided_notes(card))}


# ---------- card files of an instance ----------

def load_card(inst, tid):
    text = read_text(inst.card_path(tid))
    return parse_card(text) if text else None


def update_card(inst, tid, fn, title=None):
    """Re-reads the card under the lock, applies fn(card), writes it back atomically if it changed.
    If someone else (the owner's editor) saved the file after it was read, it is read and fn applied
    again, so that save is never overwritten; after CARD_TRIES such saves the change is given up."""
    with WriteLock(inst.lock_path):
        path = inst.card_path(tid)
        for _ in range(CARD_TRIES):
            sig = file_sig(path)
            text = read_settled(path)
            card = parse_card(text or new_card_text(title or tid, ''))
            res = fn(card)
            out = card.render()
            if out == text or atomic_write(path, out, expect_sig=sig):
                return res
        raise KonvolutError('The card %s kept changing while the program was changing it (is it being saved in '
                            'an editor?). Nothing was written: try again.' % path)


def ready_card(inst, tid):
    """The card as load_card reads it, but with every number it shows already in the file: when an item got
    its number only in memory (a line written before items had numbers, or added by hand), the card is
    written first, so a number shown on the page or sent to a session is the one the card keeps. load_card
    stays a pure read. None when the topic has no card."""
    card = load_card(inst, tid)
    if card is None or not any(it.get('dirty') for k in ITEM_KINDS for it in card.items(k)):
        return card
    return update_card(inst, tid, lambda c: c)


# ---------- card actions shared by the server and the session commands ----------

NOUN = {'conclusions': 'conclusion', 'debts': 'debt', 'inbox': 'note'}
LETTER = {'conclusions': 'c', 'debts': 'd', 'inbox': 'n'}
NOTE_GONE = 'Note not found: the card has changed, it will refresh in a second.'
GONE = {'conclusions': 'Conclusion not found: the card has changed, it will refresh in a second.',
        'debts': 'Debt not found: the card has changed, it will refresh in a second.', 'inbox': NOTE_GONE}
CHANGED = 'The card has changed: look at it again.'
FATES = ('undecided', 'noted', 'obsolete', 'debt')


def _item(card, kind, num=None, key=None):
    """The item named by its number (session commands) or its key (the page); with both, the number's item
    must still have that key (the card did not change under the page)."""
    if num is None:
        it = card.find(key)
        if it is None or it['t'] != LETTER[kind]:
            raise KonvolutError(GONE[kind])
        return it
    it = card.numbered(kind, num)
    if it is None:
        nums = ', '.join(str(x['num']) for x in card.items(kind)) or 'no %ss' % NOUN[kind]
        raise KonvolutError('The card has no %s number %s (there are: %s).' % (NOUN[kind], num, nums))
    if key is not None and it['key'] != key:
        raise KonvolutError(CHANGED)
    return it


def _need_who(by):
    if by not in WHO:
        raise KonvolutError('Who made a change is one of: %s (not "%s").' % (', '.join(WHO), by))


def _changed(card, it, **fields):
    it.update(fields, dirty=True)
    card.finalize()
    return it


def add_conclusion(inst, tid, text, title=None, replaces=(), archived=None):
    """A new conclusion; replaces names (by number) active conclusions of the topic that it replaces: they
    are archived in the same write, by the session, as "replaced by [the new number]". When one of them is
    not an active conclusion nothing is written. archived: a list that gets the conclusions archived, as
    the write left them."""
    text = one_line(text)
    if not text:
        raise KonvolutError('Empty conclusion: write some text.')
    nums = list(dict.fromkeys(replaces))

    def fn(card):
        if archived is not None:
            del archived[:]         # update_card may run this again on a card read anew
        old = []
        for n in nums:
            it = card.numbered('conclusions', n)
            if it is None or it['state'] != 'active':
                raise KonvolutError('--replaces names conclusions of this topic that hold, for example --replaces '
                                    '4,7; [%s] is not one.' % n)
            old.append(it)
        new = card.add('conclusions', {'t': 'c', 'date': now_stamp(), 'text': text})
        for it in old:
            _changed(card, it, verb='archived', at=new['date'], by='session', why='replaced by [%d]' % new['num'])
        if archived is not None:
            archived.extend(old)
        return new
    return update_card(inst, tid, fn, title)


def add_debt(inst, tid, text, title=None):
    text = one_line(text)
    if not text:
        raise KonvolutError('Empty debt: write some text.')
    return update_card(inst, tid, lambda c: c.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '',
                                                            'date': now_stamp(), 'text': text}), title)


def set_debt_status(inst, tid, num, status, until=None, by='', why='', key=None):
    """status: open | done | dropped | deferred (needs until, a date in the future). The stamp becomes now and
    the tail is replaced: by one of WHO and why (one line), or no tail when by is ''. key: see _item."""
    if status not in STATUS_WORD:
        raise KonvolutError('Unknown debt status: %s' % status)
    u = ''
    if status == 'deferred':
        d = parse_date(until)
        if not d:
            raise KonvolutError('The deferral date is needed as YYYY-MM-DD, for example %s.'
                                % fmt_date(today() + datetime.timedelta(days=7)))
        if d <= today():
            raise KonvolutError('A debt can only be deferred to a date after today.')
        u = fmt_date(d)
    if by:
        _need_who(by)
    why = clean_why(why) if by else ''
    return update_card(inst, tid, lambda card: _changed(card, _item(card, 'debts', num, key), status=status, until=u,
                                                        date=now_stamp(), at='', by=by, why=why))


def keep_debt(inst, tid, num, why):
    """A check found debt num still needed: its tail says "checked now by check: why". Its status and its stamp
    (the time of its last status change) stay, so a deferred debt stays deferred; a closed one is refused."""
    why = clean_why(why)

    def fn(card):
        it = _item(card, 'debts', num)
        if it['status'] not in ('open', 'deferred'):
            raise KonvolutError('Debt [%d] is %s, not open: reopen it first, or leave it.' % (it['num'], it['status']))
        return _changed(card, it, at=now_stamp(), by='check', why=why)
    return update_card(inst, tid, fn)


def set_conclusion_state(inst, tid, state, by='', why='', num=None, key=None):
    """state 'archived' (by one of WHO, why one line: sessions no longer receive it) or 'active' (restored:
    the tail is removed); the conclusion is named by num or key (see _item)."""
    if state not in ('archived', 'active'):
        raise KonvolutError('Unknown conclusion state: %s' % state)
    if state == 'archived':
        _need_who(by)

    def fn(card):
        it = _item(card, 'conclusions', num, key)
        if state == 'archived':
            if it['state'] == 'archived':
                raise KonvolutError('Conclusion [%d] is already archived.' % it['num'])
            return _changed(card, it, verb='archived', at=now_stamp(), by=by, why=clean_why(why))
        if it['state'] != 'archived':
            raise KonvolutError('Conclusion [%d] is not archived.' % it['num'])
        return _changed(card, it, verb='', at='', by='', why='')
    return update_card(inst, tid, fn)


def confirm_conclusion(inst, tid, num, why):
    """A check found conclusion num still true: its tail says "checked now by check: why" (it leaves a trace,
    as a kept debt does). An archived one is refused."""
    why = clean_why(why)

    def fn(card):
        it = _item(card, 'conclusions', num)
        if it['state'] == 'archived':
            raise KonvolutError('Conclusion [%d] is archived: restore it first.' % it['num'])
        return _changed(card, it, verb='checked', at=now_stamp(), by='check', why=why)
    return update_card(inst, tid, fn)


def add_note(inst, to_tid, from_tid, from_label, text, title=None):
    text = one_line(text)
    if not text:
        raise KonvolutError('Empty note: write some text.')
    return update_card(inst, to_tid, lambda c: c.add('inbox', {
        't': 'n', 'date': now_stamp(), 'status': 'new', 'from': from_tid or '',
        'from_label': from_label or '', 'text': text}), title)


def set_note_fate(inst, tid, fate, by='', why='', num=None, key=None, text=None):
    """The fate of a note, named by num or key (see _item): 'undecided' (back in the inbox: status new, no
    tail), 'noted', 'obsolete' (by one of WHO, why one line) or 'debt': an open debt is added in the same
    write, worded by text or the note's own text, and the note's tail names it. A note that became a debt
    keeps that fate (its debt is closed as a debt), so it is never made a second debt. Returns the note, for
    'debt' (note, debt)."""
    if fate not in FATES:
        raise KonvolutError('The fate of a note is debt, noted or obsolete.')
    if fate != 'undecided':
        _need_who(by)

    def fn(card):
        it = _item(card, 'inbox', num, key)
        if it['fate'] == 'debt':
            raise KonvolutError('Note [%d] already became debt [%d].' % (it['num'], it['fnum']))
        if fate == 'undecided':
            return _changed(card, it, status='new', fate='', fnum=None, at='', by='', why='')
        _changed(card, it, status='read', fate=fate, fnum=None, at=now_stamp(), by=by, why=clean_why(why))
        if fate != 'debt':
            return it
        src = it['from_label'] or it['from']
        d = card.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '', 'date': now_stamp(),
                               'text': (one_line(text) or it['text']) + (' (from a note of topic "%s")' % src
                                                                         if src else '')})
        return _changed(card, it, fnum=d['num']), d
    return update_card(inst, tid, fn)


def mark_note_read(inst, tid, key):
    """The page's "mark read" from before notes had fates: noted, by the owner."""
    return set_note_fate(inst, tid, 'noted', 'owner', key=key)


def note_to_debt(inst, tid, key):
    """The page's "make a debt" from before notes had fates; returns the new debt."""
    return set_note_fate(inst, tid, 'debt', 'owner', key=key)[1]
