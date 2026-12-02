// Who changed a card item last, when and why, and the state of a request to the topic's session, in the short
// words the card shows (Card.js). The card file keeps them in the tail of an item's line (cards.py): who is the
// owner on the page, the session by itself, a check or a build it was asked for; the reason is one line. These are
// pure functions and this module has no imports, so node checks it as it is (tests/js/fates_test.mjs, run by
// tests/test_fates.py).
//
// A chip is {text, why, title, meta}: text is what the item's head line shows ("dropped · by check · 2 Dec"); why
// the reason ('' when none: then there is nothing to click); title the full stamp, for the tooltip; meta who and
// the full stamp, for the second line under the reason ("by check, 2026-12-02 10:06:00"). null: nothing to show.
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// the owner's own changes come from the page: "manually"
export const WHO = { owner: 'manually', session: 'by session', check: 'by check', build: 'by build' };

// '2 Dec' of a stamp ("2026-12-02" or "2026-12-02 10:06:00"), with the year when it is not today's year
// ("2 Dec 2025"); '' without a date
export function shortDay(stamp, today) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(stamp || '').trim());
  const name = m && MONTHS[Number(m[2]) - 1];
  if (!name) return '';
  return Number(m[3]) + ' ' + name + (String(today || '').slice(0, 4) === m[1] ? '' : ' ' + m[1]);
}

// head words, who and the day, joined by the card's dot; an item without who or stamp (a note marked read before
// notes had fates) shows its head words alone
function chip(head, it, stamp, today) {
  const who = WHO[it.by] || '';
  return {
    text: [head, who, shortDay(stamp, today)].filter(Boolean).join(' · '),
    why: it.why || '', title: stamp || '', meta: [who, stamp].filter(Boolean).join(', '),
  };
}

// an item a check confirmed (an open or deferred debt kept, a conclusion that holds): "checked 2 Dec", after the
// head words if there are some
function checked(head, it, today) {
  const day = shortDay(it.at, today);
  return {
    text: [head, 'checked' + (day ? ' ' + day : '')].filter(Boolean).join(' · '),
    why: it.why || '', title: 'Checked ' + it.at, meta: 'by check, ' + it.at,
  };
}

// A debt (state as the server gives it: open, deferred, done, dropped). An open one shows only that a check kept
// it; a deferred one its date, and that a check kept it or who deferred it; a done or dropped one its status, who
// and the day of the change ("done · 2 Mar" for one closed before who was recorded).
export function debtChip(d, today) {
  if (d.state === 'open' || d.state === 'deferred') {
    const until = d.state === 'deferred' ? 'deferred until ' + d.until : '';
    if (d.at) return checked(until, d, today);
    if (!until) return null;
    const who = WHO[d.by] || '';
    return { text: until + (who ? ' · ' + who : ''), why: d.why || '', title: d.date || '',
      meta: [who, d.date].filter(Boolean).join(', ') };
  }
  return chip(d.state, d, d.date, today);
}

// A conclusion: archived, or confirmed by a check; an active one no check has looked at shows nothing
export function conclChip(x, today) {
  if (x.state === 'archived') return chip('archived', x, x.at, today);
  if (x.verb === 'checked' && x.at) return checked('', x, today);
  return null;
}

// a note's fate; a server older than this page sends only its status (new: undecided, read: noted)
export function fateOf(n) {
  return n.fate || (n.status === 'new' ? 'undecided' : 'noted');
}

// A decided note: noted, obsolete or "became debt [12]", who and the day; an undecided one shows nothing
export function noteChip(n, today) {
  const fate = fateOf(n);
  if (fate === 'undecided') return null;
  return chip(fate === 'debt' ? 'became debt' + (n.debt != null ? ' [' + n.debt + ']' : '') : fate, n, n.at, today);
}

// A request to the topic's session as its chip says it: what was asked, then where it is (delivery.py: held for a
// reason, being typed, or sent and waiting for the card to show the session's verdict)
const VERB = { check_debt: 'check', build_debt: 'build', check_debts: 'check all', check_conclusion: 'check',
  check_conclusions: 'check all', process_inbox: 'process' };
const HOLD = {
  queued: 'waiting to be sent',
  opening: 'opening the session…',
  asking: 'held: the session is asking you something',
  no_box: 'held: the session is starting, or shows a menu or a dialog',
  draft: 'held: you have unsent text in the session\'s input',
};

export function requestWords(r) {
  const where = r.state === 'sent' ? 'sent to the session' : r.state === 'sending' ? 'sending…' : HOLD[r.reason] || 'waiting to be sent';
  return (VERB[r.kind] || r.label || 'request') + ' · ' + where;
}
