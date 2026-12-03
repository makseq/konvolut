// The words of a search and their marks in a text (SearchDialog; plain functions, tested with node). The server
// searches by the same rule (search.py): a query is its words of two or more characters, lowercased (a single
// letter is in nearly every message, so it is left out), and a query without such a word is not searched.
export const QUERY_MAX = 200;   // characters of a query that are searched

// the query the page sends: the trimmed text, at most QUERY_MAX characters, as the server cuts it (a long pasted
// text would make the address longer than the server takes). Characters, not UTF-16 units, so an emoji is not cut
// in half (a lone half cannot be put into an address); the first 2 * QUERY_MAX units hold enough of them.
export function queryText(q) {
  return Array.from(String(q || '').trim().slice(0, 2 * QUERY_MAX)).slice(0, QUERY_MAX).join('');
}

export function queryWords(q) {
  return queryText(q).toLowerCase().split(/\s+/).filter(function (w) { return w.length >= 2; });
}

function escape(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

// the text cut at every occurrence of a word, in any letter case, for drawing the words as marks: [{text, hit}]
// (a longer word first, where two start at the same place)
export function pieces(text, words) {
  text = String(text || '');
  const ws = (words || []).filter(Boolean).slice().sort(function (a, b) { return b.length - a.length; });
  if (!ws.length || !text) return text ? [{ text: text, hit: false }] : [];
  const rx = new RegExp(ws.map(escape).join('|'), 'gi'), out = [];
  let at = 0, m;
  while ((m = rx.exec(text))) {
    if (m.index > at) out.push({ text: text.slice(at, m.index), hit: false });
    out.push({ text: m[0], hit: true });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at), hit: false });
  return out;
}
