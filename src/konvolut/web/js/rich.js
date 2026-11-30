// The text of a card item as pieces, plain or code, so the card can set file paths and `code` apart (Card.js
// draws a code piece as <code class="path">). splitRich is a pure function and this module has no imports, so
// node checks it as it is (tests/js/rich_test.mjs, run by tests/test_rich.py).
//
// Code pieces are text in backticks (shown without them) and file paths. A path is a whole token, a run of
// text without spaces; brackets and quotes before it and punctuation after it stay outside the piece (a
// bracket only when the token does not close or open it itself, as app/[topic]/page.tsx does). Its segments
// are letters of any alphabet, digits and _ . @ % + ~ * { } [ ] < > -, joined by /, and it may end in :line
// or :line-line. Such a token is a path when
//   (a) it starts with /, ~/, ./ or ../ and has a segment after that (/p/konvolut/docs/, ~/.local/share);
//   (b) its last segment ends in a known extension, EXTS (state.json, api.js:82, docs/README.md);
//   (c) all its segments are ASCII, it holds a letter, and it ends with / or has two or more slashes
//       (src/konvolut/web, docs/).
// Never a path: a token of digits, dots and slashes only (2026/11/30, 80/20/0), and anything else the rules
// do not take: HTTP/1.1, TCP/IP, 24/7, a URL (its "://" is no segment).

const EXTS = 'md|py|js|mjs|ts|tsx|jsx|json|jsonl|css|html|sh|toml|yml|yaml|txt|png|jpg|jpeg|svg|gif|conf|cfg|ini|log|lock|csv|sql';
const SEG = '[\\p{L}\\p{M}\\p{N}_.@%+~*{}\\[\\]<>-]+';
// an optional start (/, ~/, ./, ../), segments joined by /, an optional / at the end, an optional :line
const PATH = new RegExp('^(?:~/|\\.\\.?/|/)?(' + SEG + '(?:/' + SEG + ')*)/?(?::\\d+(?:-\\d+)?)?$', 'u');
const LINE = /:\d+(?:-\d+)?$/;
const STARTS = /^(?:\/|~\/|\.\.?\/)/;
const EXT = new RegExp('.\\.(?:' + EXTS + ')$', 'i');
const ASCII = /^[\x21-\x7e]*$/;
const NUMERIC = /^[\d./]+$/;

const QUOTES_BEFORE = '"\'\u00ab\u201c\u2018\u201e';                         // " ' << and the curly ones
const PUNCT_AFTER = '.,;:!?"\'\u00bb\u201d\u2019\u2026';                      // also >> and the ellipsis
const PAIRS = { '(': ')', '[': ']', '{': '}', '<': '>' };
const CLOSERS = { ')': '(', ']': '[', '}': '{', '>': '<' };

function count(s, ch) {
  let n = 0;
  for (let i = 0; i < s.length; i++) if (s[i] === ch) n++;
  return n;
}

export function isPath(core) {
  if (!PATH.test(core)) return false;
  const body = core.replace(LINE, '');
  if (NUMERIC.test(body)) return false;
  const start = STARTS.exec(body);
  if (start) return /[^/]/.test(body.slice(start[0].length));  // (a), with a segment after the start
  const segs = body.split('/');
  if (EXT.test(segs[segs.length - 1])) return true;             // (b)
  return ASCII.test(body) && /[A-Za-z]/.test(body) &&           // (c)
    (body.charAt(body.length - 1) === '/' || segs.length > 2);
}

// a token without spaces -> [what comes before the path, the path, what comes after], or null. Taken off, one at a
// time: a quote before it, punctuation after it, a pair of brackets round all of it, and a bracket at either end
// that the rest of it does not match.
function pathIn(tok) {
  let a = 0, b = tok.length;
  while (a < b) {
    const first = tok[a], last = tok[b - 1], core = tok.slice(a, b);
    if (QUOTES_BEFORE.indexOf(first) >= 0) a++;
    else if (PUNCT_AFTER.indexOf(last) >= 0) b--;
    else if (b - a > 1 && PAIRS[first] === last) { a++; b--; }
    else if (PAIRS[first] && count(core, first) > count(core, PAIRS[first])) a++;
    else if (CLOSERS[last] && count(core, last) > count(core, CLOSERS[last])) b--;
    else break;
  }
  return a < b && isPath(tok.slice(a, b)) ? [tok.slice(0, a), tok.slice(a, b), tok.slice(b)] : null;
}

// pieces of text outside backticks: its paths become code
function paths(text, out) {
  text.split(/(\s+)/).forEach(function (tok) {
    const p = tok && !/^\s/.test(tok) ? pathIn(tok) : null;
    if (p) { add(out, false, p[0]); add(out, true, p[1]); add(out, false, p[2]); } else add(out, false, tok);
  });
}

function add(out, code, text) {
  if (!text) return;
  const last = out[out.length - 1];
  if (last && !last.code && !code) last.text += text;
  else out.push({ code: code, text: text });
}

// text -> [{code: false, text}, {code: true, text}, ...]; joined, the texts give the text without the backticks
// of its code pieces. A run of backticks opens a piece that the next run of as many closes; one space inside
// each end is dropped when both have one (as Markdown does); a run without its pair stays text.
export function splitRich(text) {
  const out = [], s = String(text == null ? '' : text), re = /`+/g;
  let at = 0, m;
  while ((m = re.exec(s))) {
    const open = m[0], from = m.index + open.length;
    let end = -1, n;
    const close = /`+/g;
    close.lastIndex = from;
    while ((n = close.exec(s))) { if (n[0].length === open.length) { end = n.index; break; } }
    if (end < 0 || end === from) continue;
    paths(s.slice(at, m.index), out);
    let inner = s.slice(from, end);
    if (inner.length > 2 && inner[0] === ' ' && inner[inner.length - 1] === ' ') inner = inner.slice(1, -1);
    add(out, true, inner);
    at = end + open.length;
    re.lastIndex = at;
  }
  paths(s.slice(at), out);
  return out;
}
