// The order of a card's items on the page: newest first. The card file keeps its own order (oldest first, as
// sessions append); only the lists drawn by Card.js are turned round. These are pure functions and this module
// has no imports, so node checks it as it is (tests/js/order_test.mjs, run by tests/test_order.py). Both return a
// sorted copy and leave the items themselves (and their keys) as they are.

// An item's stamp as the server sends it is a date alone ("2026-11-29", items written before the program wrote
// times) or a date and the local time to the second ("2026-11-29 22:10:14"). For sorting, a date alone counts as
// that day's 00:00:00. Anything else (no stamp, a date the card parser could not read) gives null: undated.
const STAMP = /^(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}:\d{2}))?$/;

export function stampKey(s) {
  const m = STAMP.exec(String(s || '').trim());
  return m ? m[1] + ' ' + (m[2] || '00:00:00') : null;
}

// Notes and conclusions: the dated items first, the latest stamp first; then the undated ones. Equal stamps and
// the undated items keep the file's order turned round: the one written later in the file comes first. One total
// order, so a redraw never swaps two items.
export function byStampNewestFirst(items) {
  return items.map(function (it, i) { return { it: it, i: i, k: stampKey(it.date) }; })
    .sort(function (a, b) {
      if (a.k !== b.k) {
        if (a.k === null) return 1;
        if (b.k === null) return -1;
        return a.k < b.k ? 1 : -1;
      }
      return b.i - a.i;
    })
    .map(function (x) { return x.it; });
}

// Debts: by number, the highest first. Numbers grow as debts are written, while a debt's stamp is that of its last
// status change, so it is the number that tells which debt was written later. The card parser gives every debt a
// number of its own; the file's order (later first) only decides between debts without one.
export function byNumberNewestFirst(debts) {
  return debts.map(function (d, i) { return { d: d, i: i, n: typeof d.num === 'number' ? d.num : -1 }; })
    .sort(function (a, b) { return b.n - a.n || b.i - a.i; })
    .map(function (x) { return x.d; });
}
