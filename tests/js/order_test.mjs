// The order of card items on the page (src/konvolut/web/js/order.js): newest first, with timed stamps, dates
// alone, missing stamps and equal stamps mixed. Run by tests/test_order.py, or by hand: node tests/js/order_test.mjs.
// Prints every failed check and exits with 1.
import { readFileSync } from 'node:fs';

const SRC = new URL('../../src/konvolut/web/js/order.js', import.meta.url);
// order.js has no imports, so it loads from its text whatever node makes of a .js file outside a package
const { stampKey, byStampNewestFirst, byNumberNewestFirst } =
  await import('data:text/javascript,' + encodeURIComponent(readFileSync(SRC, 'utf8')));

const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
function keys(list) { return list.map(function (x) { return x.key; }); }

// stamps as the server sends them
check(stampKey('2026-11-29 22:10:14') === '2026-11-29 22:10:14', 'a timed stamp is its own key');
check(stampKey('2026-11-29') === '2026-11-29 00:00:00', 'a date alone counts as 00:00:00');
check(stampKey('  2026-11-29  ') === '2026-11-29 00:00:00', 'spaces round a stamp do not matter');
check(stampKey('') === null && stampKey(undefined) === null && stampKey(null) === null, 'no stamp: null');
check(stampKey('31.02.2026') === null, 'a date the parser left unread counts as undated');

// the file's order: oldest first, as sessions append
const file = [
  { key: 'a', date: '2026-11-28' },             // date alone, the oldest day
  { key: 'b', date: '' },                       // undated, early in the file
  { key: 'c', date: '2026-11-30 09:00:00' },
  { key: 'd', date: '2026-11-30' },             // date alone on the same day as c: 00:00:00, so before c
  { key: 'e', date: '2026-11-30 09:00:00' },    // the same stamp as c, later in the file
  { key: 'f' },                                 // no date field at all, later in the file than b
  { key: 'g', date: '2026-11-30 12:33:01' },
  { key: 'h', date: '2026-11-29 23:59:59' },
];
const input = JSON.stringify(file);
const got = byStampNewestFirst(file);
check(same(keys(got), ['g', 'e', 'c', 'd', 'h', 'a', 'f', 'b']),
  'notes and conclusions: expected g e c d h a f b, got ' + keys(got).join(' '));
check(JSON.stringify(file) === input, 'the input list is left as it was');
check(got[0] === file[6], 'the items themselves are kept, not copied');
check(same(keys(byStampNewestFirst(file)), keys(got)), 'the same list gives the same order every time');
check(byStampNewestFirst([]).length === 0, 'an empty list stays empty');

// equal stamps only: the file's order turned round
check(same(keys(byStampNewestFirst([{ key: 'x', date: '2026-11-30' }, { key: 'y', date: '2026-11-30' }, { key: 'z', date: '2026-11-30' }])),
  ['z', 'y', 'x']), 'equal stamps: the later in the file first');

// debts by number, the highest first, whatever their stamps (a stamp is the last status change)
const debts = [
  { key: 'd1', num: 1, date: '2026-11-30 20:00:00' },
  { key: 'd3', num: 3, date: '2026-11-28' },
  { key: 'd2', num: 2, date: '' },
  { key: 'd10', num: 10, date: '2026-11-29 10:00:00' },
];
const dIn = JSON.stringify(debts);
check(same(keys(byNumberNewestFirst(debts)), ['d10', 'd3', 'd2', 'd1']),
  'debts: expected d10 d3 d2 d1, got ' + keys(byNumberNewestFirst(debts)).join(' '));
check(JSON.stringify(debts) === dIn, 'the debts list is left as it was');
check(same(keys(byNumberNewestFirst([{ key: 'p' }, { key: 'q', num: 1 }, { key: 'r' }])), ['q', 'r', 'p']),
  'debts without a number go last, the later in the file first');

if (failures.length) {
  failures.forEach(function (f) { console.log('FAIL ' + f); });
  process.exit(1);
}
console.log('all checks passed');
