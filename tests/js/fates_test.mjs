// The words of who changed a card item, when and why, and of a request's state (src/konvolut/web/js/fates.js):
// items as the server's card view sends them, items from before who was recorded, and the year rule. Run by
// tests/test_fates.py, or by hand: node tests/js/fates_test.mjs. Prints every failed check and exits with 1.
import { readFileSync } from 'node:fs';

const SRC = new URL('../../src/konvolut/web/js/fates.js', import.meta.url);
// fates.js has no imports, so it loads from its text whatever node makes of a .js file outside a package
const { WHO, shortDay, debtChip, conclChip, noteChip, fateOf, requestWords } =
  await import('data:text/javascript,' + encodeURIComponent(readFileSync(SRC, 'utf8')));

const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }
function same(a, b, what) { check(JSON.stringify(a) === JSON.stringify(b), what + ': expected ' + JSON.stringify(b) + ', got ' + JSON.stringify(a)); }

const TODAY = '2026-12-02';

// the day of a stamp
same(shortDay('2026-12-02 10:06:00', TODAY), '2 Dec', 'a timed stamp of this year');
same(shortDay('2026-03-01', TODAY), '1 Mar', 'a date alone of this year');
same(shortDay('2025-12-31 23:59:59', TODAY), '31 Dec 2025', 'another year is written out');
same(shortDay('2027-01-10', TODAY), '10 Jan 2027', 'a later year too');
same(shortDay('2026-12-02', ''), '2 Dec 2026', 'without today the year is written out');
same(shortDay('', TODAY), '', 'no stamp: nothing');
same(shortDay(undefined, TODAY), '', 'no stamp field: nothing');
same(shortDay('2026-13-01', TODAY), '', 'a month that does not exist: nothing');
same(WHO, { owner: 'manually', session: 'by session', check: 'by check', build: 'by build' }, 'who');

// debts
const kept = { state: 'open', status: 'open', date: '2026-11-20 09:00:00', at: '2026-12-02 10:06:00', by: 'check',
  why: 'still missing in README.md' };
same(debtChip(kept, TODAY), { text: 'checked 2 Dec', why: 'still missing in README.md', title: 'Checked 2026-12-02 10:06:00',
  meta: 'by check, 2026-12-02 10:06:00' }, 'an open debt a check kept');
same(debtChip({ state: 'open', status: 'open', date: '2026-11-20', at: '', by: '', why: '' }, TODAY), null,
  'an open debt nobody checked shows nothing');
same(debtChip({ state: 'open', status: 'open', date: '2026-11-20', at: '', by: 'owner', why: '' }, TODAY), null,
  'an open debt the owner reopened shows nothing either (its stamp is on the line)');
same(debtChip({ state: 'deferred', status: 'deferred', until: '2027-01-10', date: '2026-12-02 10:07:00', at: '', by: 'owner', why: '' }, TODAY),
  { text: 'deferred until 2027-01-10 · manually', why: '', title: '2026-12-02 10:07:00', meta: 'manually, 2026-12-02 10:07:00' },
  'a debt the owner deferred');
same(debtChip({ state: 'deferred', status: 'deferred', until: '2027-01-10', date: '2026-03-03', at: '', by: '', why: '' }, TODAY),
  { text: 'deferred until 2027-01-10', why: '', title: '2026-03-03', meta: '2026-03-03' }, 'a debt deferred before who was recorded');
same(debtChip({ state: 'deferred', status: 'deferred', until: '2027-01-10', date: '2026-03-03', at: '2026-12-01 08:00:00',
  by: 'check', why: 'waits for the spring' }, TODAY).text, 'deferred until 2027-01-10 · checked 1 Dec',
'a deferred debt a check kept stays deferred and says it was checked, not who deferred it');
same(debtChip({ state: 'dropped', status: 'dropped', date: '2026-12-02 10:00:00', at: '', by: 'check',
  why: 'the door was replaced in November' }, TODAY),
{ text: 'dropped · by check · 2 Dec', why: 'the door was replaced in November', title: '2026-12-02 10:00:00',
  meta: 'by check, 2026-12-02 10:00:00' }, 'a debt a check dropped');
same(debtChip({ state: 'done', status: 'done', date: '2026-12-02 10:05:00', at: '', by: 'build', why: 'commit 1a2b3c4' }, TODAY).text,
  'done · by build · 2 Dec', 'a debt a build finished');
same(debtChip({ state: 'done', status: 'done', date: '2026-12-02 10:05:00', at: '', by: 'owner', why: '' }, TODAY).text,
  'done · manually · 2 Dec', 'a debt the owner marked done');
same(debtChip({ state: 'done', status: 'done', date: '2026-03-02', at: '', by: '', why: '' }, TODAY),
  { text: 'done · 2 Mar', why: '', title: '2026-03-02', meta: '2026-03-02' }, 'a debt done before who was recorded');
same(debtChip({ state: 'dropped', status: 'dropped', date: '', by: '', why: '' }, TODAY).text, 'dropped',
  'a dropped debt without a stamp');
same(debtChip({ state: 'done', status: 'done', date: '2025-06-01', by: 'session', why: '' }, TODAY).text,
  'done · by session · 1 Jun 2025', 'a debt closed last year');

// conclusions
same(conclChip({ state: 'active', verb: '', at: '', by: '', why: '' }, TODAY), null, 'an active conclusion shows nothing');
same(conclChip({ state: 'archived', verb: 'archived', at: '2026-12-02 10:00:00', by: 'check', why: 'the soil test showed loam' }, TODAY),
  { text: 'archived · by check · 2 Dec', why: 'the soil test showed loam', title: '2026-12-02 10:00:00',
    meta: 'by check, 2026-12-02 10:00:00' }, 'a conclusion a check archived');
same(conclChip({ state: 'archived', verb: 'archived', at: '2026-12-02 10:00:00', by: 'owner', why: '' }, TODAY).text,
  'archived · manually · 2 Dec', 'a conclusion the owner archived');
same(conclChip({ state: 'archived', verb: 'archived', at: '', by: 'session', why: 'replaced by [9]' }, TODAY).text,
  'archived · by session', 'archived by hand without a stamp');
same(conclChip({ state: 'active', verb: 'checked', at: '2026-12-02 11:00:00', by: 'check', why: 'the beds are there' }, TODAY),
  { text: 'checked 2 Dec', why: 'the beds are there', title: 'Checked 2026-12-02 11:00:00', meta: 'by check, 2026-12-02 11:00:00' },
  'a conclusion a check confirmed');

// notes
same(fateOf({ fate: 'obsolete', status: 'read' }), 'obsolete', 'the fate the server sends');
same(fateOf({ status: 'new' }), 'undecided', 'an older server: new is undecided');
same(fateOf({ status: 'read' }), 'noted', 'an older server: read is noted');
same(noteChip({ fate: 'undecided', status: 'new', at: '', by: '', why: '' }, TODAY), null, 'an undecided note shows nothing');
same(noteChip({ fate: 'noted', status: 'read', at: '2026-12-02 10:00:00', by: 'session', why: 'matches conclusion [4]' }, TODAY),
  { text: 'noted · by session · 2 Dec', why: 'matches conclusion [4]', title: '2026-12-02 10:00:00',
    meta: 'by session, 2026-12-02 10:00:00' }, 'a note the session noted');
same(noteChip({ fate: 'obsolete', status: 'read', at: '2026-12-02 10:03:00', by: 'owner', why: '' }, TODAY).text,
  'obsolete · manually · 2 Dec', 'a note the owner found obsolete');
same(noteChip({ fate: 'debt', debt: 12, status: 'read', at: '2026-12-02 10:02:00', by: 'session', why: '' }, TODAY).text,
  'became debt [12] · by session · 2 Dec', 'a note that became a debt');
same(noteChip({ fate: 'noted', status: 'read', at: '', by: '', why: '' }, TODAY),
  { text: 'noted', why: '', title: '', meta: '' }, 'a note marked read before notes had fates');
same(noteChip({ status: 'read' }, TODAY).text, 'noted', 'an older server: a read note');

// requests
same(requestWords({ kind: 'check_debt', num: 4, state: 'held', reason: 'queued' }), 'check · waiting to be sent', 'queued');
same(requestWords({ kind: 'build_debt', num: 4, state: 'held', reason: 'opening' }), 'build · opening the session…', 'opening');
same(requestWords({ kind: 'check_debts', num: null, state: 'held', reason: 'asking' }),
  'check all · held: the session is asking you something', 'asking');
same(requestWords({ kind: 'check_conclusion', num: 3, state: 'held', reason: 'no_box' }),
  'check · held: the session is starting, or shows a menu or a dialog', 'no input box');
same(requestWords({ kind: 'process_inbox', num: null, state: 'held', reason: 'draft' }),
  'process · held: you have unsent text in the session\'s input', 'a draft');
same(requestWords({ kind: 'check_conclusions', num: null, state: 'sending', reason: '' }), 'check all · sending…', 'sending');
same(requestWords({ kind: 'check_debt', num: 4, state: 'sent', reason: '' }), 'check · sent to the session', 'sent');
same(requestWords({ kind: 'some_new_kind', label: 'do something new', state: 'held', reason: 'later' }),
  'do something new · waiting to be sent', 'a kind or reason this page does not know: the label, and waiting');

if (failures.length) {
  failures.forEach(function (f) { console.log('FAIL ' + f); });
  process.exit(1);
}
console.log('all checks passed');
