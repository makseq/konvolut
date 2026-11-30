"""Topic cards: cards/<topic id>.md, plain text the owner may edit by hand.

Free text before the first "## " header and any unknown line or section are kept as they
are. Known sections and their item lines (one item = one line):

  ## About         free text
  ## Conclusions   - YYYY-MM-DD HH:MM:SS · text
  ## Debts         - [N] open · YYYY-MM-DD HH:MM:SS · text
                   status: open | done | dropped | deferred until YYYY-MM-DD;
                   the stamp is that of the last status change
  ## Inbox         - YYYY-MM-DD HH:MM:SS · new · from <topic id> "label" · text     (new | read)

An item's stamp is its date and the local time to the second; items written before the program
wrote times have the date alone and keep it. The parser is lenient: a debt line without number
or status, "- [ ] text" and "- [x] text", and dates written as DD.MM.YYYY are understood; such a
line is rewritten in the canonical form only when the program changes it. Indented lines are
details of the item above and are kept as text. Every change re-reads the card under the write
lock and replaces the file atomically.
"""
import datetime
import hashlib
import re

from .errors import KonvolutError
from .storage import WriteLock, atomic_write, file_sig, read_settled, read_text

DOT = '·'          # the separator inside an item line
ELLIPSIS = '…'
CARD_TRIES = 5     # a change is applied again this many times while someone else keeps saving the card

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
CONCL_RE = re.compile(BULLET + r'(?:(?P<date>' + STAMP + r')\s*' + DOT + r'\s*)?(?P<text>\S.*?)\s*$')
CHECK_RE = re.compile(BULLET + r'\[(?P<x>[ xX])\]\s+(?P<text>\S.*?)\s*$')
DEBT_RE = re.compile(
    BULLET + r'(?:\[(?P<num>\d+)\]\s*)?'
    r'(?:(?P<status>open|done|dropped|deferred\s+until\s+(?P<until>' + DATE + r'))'
    r'\s*(?:' + DOT + r'\s*(?P<date>' + STAMP + r')\s*)?' + DOT + r'\s*)?'
    r'(?P<text>\S.*?)\s*$', re.I)
NOTE_RE = re.compile(
    BULLET + r'(?:(?P<date>' + STAMP + r')\s*' + DOT + r'\s*)?'
    r'(?:(?P<status>new|read)\s*' + DOT + r'\s*)?'
    r'(?:from\s+(?P<from>[A-Za-z0-9_]+)(?:\s*"(?P<flabel>[^"]*)")?\s*' + DOT + r'\s*)?'
    r'(?P<text>\S.*?)\s*$', re.I)
STATUS_WORD = {'open': 'open', 'done': 'done', 'dropped': 'dropped', 'deferred': 'deferred until'}
ABOUT_EMPTY = '(not described yet)'
CARD_HINT = ('<!-- A topic card of the topic map. Item lines: conclusion "- YYYY-MM-DD HH:MM:SS ' + DOT + ' text"; '
             'debt "- [number] open ' + DOT + ' YYYY-MM-DD HH:MM:SS ' + DOT + ' text" (instead of "open" it can be: '
             'done, dropped, deferred until YYYY-MM-DD; the time is that of the last status change); note from '
             'another topic "- YYYY-MM-DD HH:MM:SS ' + DOT + ' new ' + DOT + ' from topic_id "label" ' + DOT + ' text" '
             '(new or read). The time may be left out. The program leaves other lines and sections alone. -->')


def short_hash(*parts):
    return hashlib.sha1('\x1f'.join(str(p) for p in parts).encode('utf-8')).hexdigest()[:10]


def parse_item(kind, line):
    s = line.rstrip('\r')
    if kind == 'conclusions':
        m = CONCL_RE.match(s)
        if m:
            return {'t': 'c', 'date': norm_stamp(m['date']), 'text': m['text'], 'raw': line}
    elif kind == 'debts':
        m = CHECK_RE.match(s)
        if m:
            return {'t': 'd', 'num': None, 'status': 'open' if m['x'] == ' ' else 'done', 'until': '',
                    'date': '', 'text': m['text'], 'raw': line, 'dirty': True}
        m = DEBT_RE.match(s)
        if m:
            st = (m['status'] or 'open').lower()
            status = ('open' if st.startswith('open') else 'done' if st.startswith('done')
                      else 'dropped' if st.startswith('dropped') else 'deferred')
            return {'t': 'd', 'num': int(m['num']) if m['num'] else None, 'status': status,
                    'until': norm_date(m['until']) if status == 'deferred' else '',
                    'date': norm_stamp(m['date']), 'text': m['text'], 'raw': line}
    elif kind == 'inbox':
        m = NOTE_RE.match(s)
        if m:
            st = (m['status'] or 'new').lower()
            return {'t': 'n', 'date': norm_stamp(m['date']), 'status': 'read' if st.startswith('read') else 'new',
                    'from': m['from'] or '', 'from_label': m['flabel'] or '', 'text': m['text'], 'raw': line}
    return None


def render_item(it):
    if not it.get('dirty') and it.get('raw') is not None:
        return it['raw']
    sep = ' ' + DOT + ' '
    if it['t'] == 'c':
        return '- ' + (it['date'] + sep if it['date'] else '') + it['text']
    if it['t'] == 'd':
        st = STATUS_WORD[it['status']] + (' ' + it['until'] if it['status'] == 'deferred' else '')
        return '- [%d] %s%s%s%s' % (it['num'], st, sep, it['date'] + sep if it['date'] else '', it['text'])
    frm = ''
    if it['from']:
        frm = 'from ' + it['from'] + (' "%s"' % it['from_label'].replace('"', "'") if it['from_label'] else '') + sep
    return '- %s%s%s%s' % (it['date'] + sep if it['date'] else '', 'new' if it['status'] == 'new' else 'read',
                           sep + frm, it['text'])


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
        """Numbers for debts without one (or with a duplicate number), keys and fingerprints."""
        debts = self.items('debts')
        used = set()
        nxt = max([d['num'] for d in debts if d['num']] or [0]) + 1
        for d in debts:
            if not d['num'] or d['num'] in used:
                d['num'] = nxt
                nxt += 1
                d['dirty'] = True
            used.add(d['num'])
        seen = {}
        for kind in ITEM_KINDS:
            for it in self.items(kind):
                if it['t'] == 'c':
                    base = 'c' + short_hash(it['date'], it['text'])
                    fp = base
                elif it['t'] == 'd':
                    base = 'd%d' % it['num']
                    fp = 'd' + short_hash(it['num'], it['status'], it['until'], it['text'])
                else:
                    base = 'n' + short_hash(it['date'], it['from'], it['text'])
                    fp = 'n' + short_hash(it['date'], it['from'], it['text'], it['status'])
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

    def debt(self, num):
        for d in self.items('debts'):
            if d['num'] == num:
                return d
        return None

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


def debt_state(it, day=None):
    """open | deferred | done | dropped; a deferral whose date has come counts as open again."""
    if it['status'] != 'deferred':
        return it['status']
    until = parse_date(it['until'])
    return 'deferred' if until and until > (day or today()) else 'open'


def open_debts(card):
    return [d for d in (card.items('debts') if card else []) if debt_state(d) == 'open']


def card_summary(card, day=None):
    if card is None:
        return {'open': 0, 'unread': 0}
    return {'open': sum(1 for d in card.items('debts') if debt_state(d, day) == 'open'),
            'unread': sum(1 for n in card.items('inbox') if n['status'] == 'new')}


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


# ---------- card actions shared by the server and the session commands ----------

def add_conclusion(inst, tid, text, title=None):
    text = one_line(text)
    if not text:
        raise KonvolutError('Empty conclusion: write some text.')
    return update_card(inst, tid, lambda c: c.add('conclusions', {'t': 'c', 'date': now_stamp(), 'text': text}),
                       title)


def add_debt(inst, tid, text, title=None):
    text = one_line(text)
    if not text:
        raise KonvolutError('Empty debt: write some text.')
    return update_card(inst, tid, lambda c: c.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '',
                                                            'date': now_stamp(), 'text': text}), title)


def set_debt_status(inst, tid, num, status, until=None):
    """status: open | done | dropped | deferred (needs until, a date in the future)."""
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

    def fn(card):
        it = card.debt(num)
        if it is None:
            nums = ', '.join(str(d['num']) for d in card.items('debts')) or 'no debts'
            raise KonvolutError('The card has no debt number %s (there are: %s).' % (num, nums))
        it.update(status=status, until=u, date=now_stamp(), dirty=True)
        card.finalize()
        return it
    return update_card(inst, tid, fn)


def add_note(inst, to_tid, from_tid, from_label, text, title=None):
    text = one_line(text)
    if not text:
        raise KonvolutError('Empty note: write some text.')
    return update_card(inst, to_tid, lambda c: c.add('inbox', {
        't': 'n', 'date': now_stamp(), 'status': 'new', 'from': from_tid or '',
        'from_label': from_label or '', 'text': text}), title)


NOTE_GONE = 'Note not found: the card has changed, it will refresh in a second.'


def mark_note_read(inst, tid, key):
    def fn(card):
        it = card.find(key)
        if it is None or it['t'] != 'n':
            raise KonvolutError(NOTE_GONE)
        it.update(status='read', dirty=True)
        card.finalize()
        return it
    return update_card(inst, tid, fn)


def note_to_debt(inst, tid, key):
    def fn(card):
        it = card.find(key)
        if it is None or it['t'] != 'n':
            raise KonvolutError(NOTE_GONE)
        it.update(status='read', dirty=True)
        src = it['from_label'] or it['from']
        return card.add('debts', {'t': 'd', 'num': None, 'status': 'open', 'until': '', 'date': now_stamp(),
                                  'text': it['text'] + (' (from a note of topic "%s")' % src if src else '')})
    return update_card(inst, tid, fn)
