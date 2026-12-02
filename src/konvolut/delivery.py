"""Requests from the buttons of a card to the topic's own session: the map types a ready-made request into
the session and presses Enter, as if the owner had (Terminal.send_request; only the embedded terminal).

POST /api/request makes one. It waits in its topic's queue, in memory only: a server restart loses the held
ones (the owner clicks again), the sent ones are already inside Claude Code. The delivery thread visits the
topics with requests every half second. A request is

  held     reason queued (not tried yet), opening (the map opened the session for it), asking (the session
           waits for the owner's answer to a question, a plan or a permission: typed text would answer it),
           no_box (no input box on screen: the session is starting, or shows a menu or a dialog) or draft (the
           owner has unsent text in the input box); a held request can be withdrawn
  sending  being typed now; it can be neither withdrawn nor dismissed
  sent     typed and submitted (Claude Code queues it while the session is busy). It stays, and the same
           request is refused, until every item it names carries a verdict written after it was typed (the
           item's fingerprint differs from the one taken then, or the item is gone), the session closes, or
           the owner dismisses it. Turn marks are never used: a request queued behind other work would look
           answered early.

A held request is made again from the card right before it is typed, so it names the items as they are then;
one that has nothing left to do (the owner decided its note, its number names another item) fails. A busy
session gets the request at once: Claude Code shows queued messages to the model at its next tool result or
after the turn, together. A topic without an open session has it opened (no dwell: the owner
asked) and gets the request once the input box is on screen. A failure removes the request and says why in
the page's message bar (the launcher's notice). Any error of a topic's step is logged and shown there too;
the thread goes on.

Lock order: launcher.cond before Delivery.cond, as the snapshot takes them. The terminal is never called and
launcher.cond is never taken with Delivery.cond held.
"""
import re
import secrets
import sys
import threading
import time

from . import cards
from .errors import KonvolutError

TICK = 0.5           # seconds between the visits of the thread
OPEN_WAIT = 30.0     # a session the map opened for a request must be open within this many seconds
DOWN_WAIT = 30.0     # the held requests fail when the terminal has not answered for this many seconds
TEXT_MAX = 120       # an item's text in a request is cut to this many characters (the session reads the card)

# kind: (label as the page and the answer show it, the request). One line each, so a paste stays one message;
# all start with the same word (never "!", "/", "#", "?" or "@": Claude Code reads those as commands).
# {n} item number, {text} its text (cut), {nums} the numbers of the items, {count} how many, {card} the card
# file, {exe} the konvolut command. The backticks are characters of the text.
KINDS = {
    'check_debt': ('check debt [{n}]',
                   'Konvolut request: check debt [{n}] of this topic ("{text}"; read its full text in {card} first). '
                   'Is it still needed? If it is already done and you can show evidence (a commit, a file, a '
                   'command\'s result), run `{exe} done {n} --by check --why "<the evidence>"`. If it has lost its '
                   'meaning, run `{exe} drop {n} --by check --why "<the reason>"`. Otherwise, and whenever there is no '
                   'evidence, run `{exe} keep {n} --why "<why it is still needed>"`. Then give your verdict in one '
                   'line.'),
    'build_debt': ('implement debt [{n}]',
                   'Konvolut request: implement debt [{n}] of this topic ("{text}"; read its full text in {card} '
                   'first). When it is finished, run `{exe} done {n} --by build --why "<what was done: commits, '
                   'files>"`. If you cannot finish it, leave it open and say in one line what is missing.'),
    'check_debts': ('check its open debts',
                    'Konvolut request: check every open debt of this topic ({count}: numbers {nums}; their text is in '
                    '{card}). For each one: if it is already done and you can show evidence (a commit, a file, a '
                    'command\'s result), run `{exe} done N --by check --why "<the evidence>"`; if it has lost its '
                    'meaning, `{exe} drop N --by check --why "<the reason>"`; otherwise, and whenever there is no '
                    'evidence, `{exe} keep N --why "<why it is still needed>"`. At the end report one line: "checked '
                    '{count}: D done, R dropped, K kept".'),
    'check_conclusion': ('check conclusion [{n}]',
                         'Konvolut request: check conclusion [{n}] of this topic ("{text}"; read its full text in '
                         '{card} first). Does it still hold? If it does, run `{exe} confirm {n} --why "<why it still '
                         'holds>"`. If not, run `{exe} archive {n} --by check --why "<why it no longer holds>"` (if a '
                         'newer conclusion replaces it: --why "replaced by [M]"). Then give your verdict in one line.'),
    'check_conclusions': ('check its conclusions',
                          'Konvolut request: check every conclusion of this topic ({count}: numbers {nums}; their text '
                          'is in {card}). For each one that still holds run `{exe} confirm N --why "<why it still '
                          'holds>"`; archive each one that no longer holds with `{exe} archive N --by check --why '
                          '"<why it no longer holds>"` (if a newer conclusion replaces it: --why "replaced by [M]"). At '
                          'the end report one line: "checked {count}: A archived, K kept".'),
    'process_inbox': ('sort out its inbox',
                      'Konvolut request: decide the fate of every undecided note in this topic\'s inbox ({count}: '
                      'numbers {nums}; their text is in {card}). For each one run `{exe} inbox N debt` (it becomes an '
                      'open debt; add --text "<debt text>" to word it yourself), `{exe} inbox N noted --why "<what you '
                      'did with it, or why it needs nothing>"` or `{exe} inbox N obsolete --why "<the reason>"`. At '
                      'the end report one line: "sorted {count}: D debts, N noted, O obsolete".'),
}
ONE_ITEM = {'check_debt': 'debts', 'build_debt': 'debts', 'check_conclusion': 'conclusions'}
# a request for one item that a request for all of them already covers is refused while that one is there
COVERED_BY = {'check_debt': 'check_debts'}
# control characters of an item's text would be read as keys inside the paste (ESC [201~ ends it)
CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f]')


def log(msg):
    sys.stderr.write(time.strftime('%H:%M:%S ') + msg + '\n')
    sys.stderr.flush()


def _cut(s):
    s = cards.one_line(CONTROL.sub(' ', s or ''))
    return s if len(s) <= TEXT_MAX else s[:TEXT_MAX - 1].rstrip() + cards.ELLIPSIS


def compose(inst, tid, card, kind, num=None, key=None, topic='this topic'):
    """(label, text, targets) of a request of this kind for the topic's card, num naming the item of a
    one-item kind; targets: {key: fingerprint} of the items it names, as they are now. Refuses an item that is
    not there in the state the request needs, and (key given) one whose number now names another item."""
    if kind not in KINDS:
        raise KonvolutError('Unknown request.')
    label, template = KINDS[kind]
    fields = {'exe': inst.executable, 'card': inst.card_path(tid), 'n': num}
    if kind in ONE_ITEM:
        noun = cards.NOUN[ONE_ITEM[kind]]
        if num is None:
            raise KonvolutError('The request needs the number of the %s.' % noun)
        it = card.numbered(ONE_ITEM[kind], num) if card else None
        if kind == 'check_debt':
            ok, need = it is not None and cards.debt_state(it) in ('open', 'deferred'), 'an open or deferred debt'
        elif kind == 'build_debt':
            ok, need = it is not None and cards.debt_state(it) == 'open', 'an open debt'
        else:
            ok, need = it is not None and it['state'] == 'active', 'an active conclusion'
        if not ok:
            raise KonvolutError('%s [%d] is not %s of %s.' % (noun.capitalize(), num, need, topic))
        if key is not None and it['key'] != key:
            raise KonvolutError(cards.CHANGED)
        items = [it]
        fields['text'] = _cut(it['text'])
    else:
        if kind == 'check_debts':
            items = cards.open_debts(card)
            empty = 'There are no open debts to check.'
        elif kind == 'check_conclusions':
            items = cards.active_conclusions(card)
            empty = 'There are no conclusions to check.'
        else:
            items = cards.undecided_notes(card)
            empty = 'Nothing to process: every note has its fate.'
        if not items:
            raise KonvolutError(empty)
        fields.update(count=len(items), nums=', '.join(str(it['num']) for it in items))
    return label.format(**fields), template.format(**fields), {it['key']: it['fp'] for it in items}


def _view(r):
    return {k: r[k] for k in ('id', 'kind', 'num', 'state', 'reason', 'label')}


class Delivery:
    """The requests of all topics and the thread that types them in.

    map_state: state.MapState; terminal: terminal.Terminal; launcher: launcher.Launcher (opens sessions, holds
    the notice); card(tid): the topic's parsed card with its numbers written (or None); waiting(topic): its
    agent waits for the owner's answer (App.waiting)."""

    def __init__(self, inst, map_state, terminal, launcher, card, waiting):
        self.inst = inst
        self.map = map_state
        self.terminal = terminal
        self.launcher = launcher
        self.card = card
        self.waiting = waiting
        self.cond = threading.Condition()
        self.items = {}          # topic id -> its requests, in order
        self.down_since = None   # since when the terminal does not answer
        self.errors = {}         # topic id -> the last error of its step, logged once

    # ---------- the endpoint ----------

    def request(self, tid, kind, num=None, key=None):
        label_t = self.launcher.label(tid)
        num = num if kind in ONE_ITEM else None
        label, text, targets = compose(self.inst, tid, self.card(tid), kind, num, key, label_t)
        with self.cond:
            reqs = self.items.setdefault(tid, [])
            if any(r['kind'] == kind and r['num'] == num for r in reqs):
                raise KonvolutError('Already asked: the session of %s has this request.' % label_t)
            if any(r['kind'] == COVERED_BY.get(kind) for r in reqs):
                raise KonvolutError('Already asked: the session of %s has the request to %s.'
                                    % (label_t, KINDS[COVERED_BY[kind]][0]))
            r = {'id': secrets.token_hex(6), 'tid': tid, 'kind': kind, 'num': num, 'label': label, 'text': text,
                 'targets': targets, 'state': 'held', 'reason': 'queued', 'at': time.time(), 'sent_at': None,
                 'opened': None, 'key': next(iter(targets)) if kind in ONE_ITEM else None}
            reqs.append(r)
            self.cond.notify_all()
            view = _view(r)
        log('request %s to %s: %s' % (r['id'], tid, label))
        return {'ok': True, 'message': 'Asked the session of %s to %s.' % (label_t, label), 'request': view}

    def cancel(self, tid, rid):
        """Withdraws a held request, or forgets a sent one (the session keeps it)."""
        with self.cond:
            reqs = self.items.get(tid, [])
            r = next((x for x in reqs if x['id'] == rid), None)
            if r is None:
                raise KonvolutError('No such request.')
            if r['state'] == 'sending':
                raise KonvolutError('The request is being typed into the session right now: try again in a moment.')
            reqs.remove(r)
        log('request %s to %s: %s' % (rid, tid, 'withdrawn' if r['state'] == 'held' else 'forgotten'))
        return {'ok': True, 'message': 'Request withdrawn.' if r['state'] == 'held'
                else 'Request forgotten: the session still has it.'}

    def view(self):
        """{topic id: [{id, kind, num, state, reason, label}]} of the topics that have requests."""
        with self.cond:
            return {tid: [_view(r) for r in reqs] for tid, reqs in self.items.items() if reqs}

    # ---------- the thread ----------

    def run(self):
        while True:
            with self.cond:
                while not any(self.items.values()):
                    self.cond.wait()
            try:
                self.tick()
            except Exception as e:      # noqa: BLE001 - the thread must never die
                log('requests: %r' % e)
            with self.cond:
                self.cond.wait(TICK)    # a new request wakes it at once

    def start_thread(self):
        th = threading.Thread(target=self.run, name='delivery', daemon=True)
        th.start()
        return th

    def tick(self):
        """One visit of every topic that has requests."""
        with self.cond:
            for tid in [k for k, v in self.items.items() if not v]:
                del self.items[tid]
                self.errors.pop(tid, None)
            tids = list(self.items)
        for tid in tids:
            try:
                self.step(tid)
                self.errors.pop(tid, None)
            except Exception as e:      # noqa: BLE001 - logged, shown, tried again next time
                with self.cond:
                    for r in self.items.get(tid, []):
                        if r['state'] == 'sending':
                            r['state'], r['reason'] = 'held', 'queued'
                msg = 'Sending the requests to the session of %s failed: %s. The map tries again.' % (
                    self.launcher.label(tid), e)
                if self.errors.get(tid) != msg:
                    log(msg)
                    self.errors[tid] = msg
                self.notify(msg)

    def step(self, tid):
        t = self.map.topics().get(tid)
        if t is None:
            with self.cond:
                self.items.pop(tid, None)
            return
        tabs = self.terminal.tabs(fresh=True)
        now = time.time()
        if tabs is None:
            # the terminal may be restarting: the sent requests stay, the held ones fail when it stays away
            self.down_since = self.down_since or now
            if now - self.down_since >= DOWN_WAIT:
                self.fail(tid, self.held(tid), 'the map terminal is not running')
            return
        self.down_since = None
        is_open = any(x['topic'] == tid for x in tabs)
        card = self.card(tid) if is_open else None
        with self.cond:
            reqs = self.items.get(tid, [])
            done = [r for r in reqs if r['state'] == 'sent' and (not is_open or self.answered(r, card))]
            for r in done:
                reqs.remove(r)
        for r in done:
            log('request %s to %s: %s' % (r['id'], tid, 'answered' if is_open else 'the session closed'))
        held = self.held(tid)
        if not held:
            return
        if not is_open:
            self.open_for(tid, held, now)
            return
        if self.waiting(t):
            self.set_reason(held, 'asking')
            return
        for r in held:
            with self.cond:
                if r['state'] != 'held' or r not in self.items.get(tid, []):
                    continue            # withdrawn meanwhile
                r.update(state='sending', reason='', sent_at=time.time())
            # made again from the card as it is now: while the request was held the owner may have decided an item
            try:
                _, text, targets = compose(self.inst, tid, self.card(tid), r['kind'], r['num'], r['key'],
                                           self.launcher.label(tid))
            except KonvolutError as e:
                self.fail(tid, [r], str(e))
                continue
            with self.cond:
                r.update(text=text, targets=targets)
            res, why = self.terminal.send_request(tid, r['text'])
            with self.cond:
                if res == 'sent':
                    r['state'] = 'sent'
                elif res == 'hold':
                    r.update(state='held', reason=why)
            if res == 'sent':
                log('request %s to %s: sent' % (r['id'], tid))
                continue
            if res != 'hold':
                self.fail(tid, [r], why)
            return

    def open_for(self, tid, held, now):
        """The topic has held requests and no open session: the map opens it for them, once for each request (a session
        that ends at once is not started over and over), and they fail when it is not open OPEN_WAIT seconds after
        that (or later: the owner closed it while they were held)."""
        if all(r['opened'] for r in held):
            late = [r for r in held if now - r['opened'] >= OPEN_WAIT]
            if late:
                self.fail(tid, late, 'the session did not open, or it closed again')
            return
        with self.launcher.cond:
            ok = self.launcher.start_tab(tid)
            notice = self.launcher.notice
        if not ok and not any(x['topic'] == tid for x in self.terminal.tabs(fresh=True) or []):
            self.fail(tid, held, 'the session did not open (%s)' % (notice or 'no reason given').rstrip('.'))
            return
        with self.cond:
            for r in held:
                r.update(reason='opening', opened=now)

    @staticmethod
    def answered(r, card):
        """Every item the request names carries a verdict written after it was accepted, or is gone."""
        for key, fp in r['targets'].items():
            it = card.find(key) if card else None
            if it is not None and it['fp'] == fp:
                return False
        return True

    def held(self, tid):
        with self.cond:
            return [r for r in self.items.get(tid, []) if r['state'] == 'held']

    def set_reason(self, reqs, reason):
        with self.cond:
            for r in reqs:
                if r['state'] == 'held':
                    r['reason'] = reason

    def fail(self, tid, reqs, why):
        """Removes the requests and says in the page's message bar why they were not sent."""
        if not reqs:
            return
        with self.cond:
            lst = self.items.get(tid, [])
            for r in reqs:
                if r in lst:
                    lst.remove(r)
        why = why if why.endswith('.') else why + '.'
        for r in reqs:
            msg = 'The request to %s was not sent to the session of %s: %s' % (r['label'], self.launcher.label(tid),
                                                                               why)
            log(msg)
        self.notify(msg)

    def notify(self, msg):
        with self.launcher.cond:
            self.launcher.notice = msg
