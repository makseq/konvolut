// The words of a search and their marks in a text (SearchDialog; plain functions, tested with node). The server
// searches by the same rule (search.py): a query is its words, lowercased, and is searched only when one of them
// has two or more characters.
export const QUERY_MAX = 200;   // characters of a query that are searched

export function queryWords(q) {
  return String(q || '').trim().slice(0, QUERY_MAX).toLowerCase().split(/\s+/).filter(Boolean);
}

export function searchable(words) {
  return words.some(function (w) { return w.length >= 2; });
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
