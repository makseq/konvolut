// The words of a search and their marks (src/konvolut/web/js/search.js): the query the page sends, the same rule for
// the words as the server's (search.py), and the text cut at every occurrence of a word in any letter case. Run by
// tests/test_search.py, or by hand: node tests/js/search_test.mjs. Prints every failed check and exits with 1. The
// repository is ASCII only, so the Russian texts are written with \u escapes (a gloss follows).
import { readFileSync } from 'node:fs';

const SRC = new URL('../../src/konvolut/web/js/search.js', import.meta.url);
// search.js has no imports, so it loads from its text whatever node makes of a .js file outside a package
const { queryText, queryWords, pieces, QUERY_MAX } = await import('data:text/javascript,' + encodeURIComponent(readFileSync(SRC, 'utf8')));

const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
function expect(got, want, what) { check(same(got, want), what + ': expected ' + JSON.stringify(want) + ', got ' + JSON.stringify(got)); }

const GRYADKA = '\u0433\u0440\u044f\u0434\u043a\u0430', GRYADKA_UP = '\u0413\u0440\u044f\u0434\u041a\u0430';   // "bed"

// the query sent: trimmed, at most QUERY_MAX characters, an emoji (two UTF-16 units) never cut in half
const TOMATO = '\ud83c\udf45';
expect(queryText('  Beds  SOIL \n'), 'Beds  SOIL', 'the query sent is trimmed');
expect(queryText(null), '', 'no query: nothing sent');
expect(queryText('x'.repeat(100000)), 'x'.repeat(QUERY_MAX), 'a long pasted text: its first characters only');
const cut = queryText('a' + TOMATO.repeat(300));
expect(Array.from(cut).length, QUERY_MAX, 'characters are counted, not UTF-16 units');
expect(cut, 'a' + TOMATO.repeat(QUERY_MAX - 1), 'no emoji cut in half');

// the words: as sent, split on whitespace, lowercased, the words of one character left out
expect(queryWords('  Beds   SOIL\tclay\n'), ['beds', 'soil', 'clay'], 'words of a query');
expect(queryWords(GRYADKA_UP), [GRYADKA], 'Cyrillic is lowercased');
expect(queryWords(''), [], 'an empty query');
expect(queryWords(null), [], 'no query');
expect(queryWords('   '), [], 'blanks only');
expect(queryWords('ab '.repeat(100)), new Array(67).fill('ab'), 'the first 200 characters');
expect(queryWords('x'.repeat(500)).join('').length, QUERY_MAX, 'a long word is cut');
expect(queryWords('a Bed I \u0432 beds'), ['bed', 'beds'], 'a word of one character is left out (\u0432: "in")');
expect(queryWords('a b \u0432'), [], 'no word of two characters: nothing to search');

// the marks
function marks(text, words) { return pieces(text, words).map(function (p) { return p.hit ? '[' + p.text + ']' : p.text; }).join(''); }
expect(marks('The Clay beds and clay pots', ['clay']), 'The [Clay] beds and [clay] pots', 'every occurrence, any case');
expect(marks('carrots and beds', ['beds', 'carrots']), '[carrots] and [beds]', 'several words, in any order');
expect(marks('the sunflower', ['sun', 'sunflower']), 'the [sunflower]', 'the longer word where two start together');
expect(marks('arrots', ['carrots']), 'arrots', 'no occurrence: no mark');
expect(marks('a+b (c) [d]', ['a+b', '(c)', '[d]']), '[a+b] [(c)] [[d]]', 'a word is text, not a pattern');
expect(marks(GRYADKA_UP + ' ' + GRYADKA, [GRYADKA]), '[' + GRYADKA_UP + '] [' + GRYADKA + ']', 'Cyrillic in any case');
expect(pieces('plain', []), [{ text: 'plain', hit: false }], 'no words: the text as it is');
expect(pieces('', ['x']), [], 'no text: nothing');
expect(pieces(null, ['x']), [], 'null text: nothing');
expect(pieces('xx', ['x']), [{ text: 'x', hit: true }, { text: 'x', hit: true }], 'marks next to each other');
expect(pieces('beds', ['beds']).map(function (p) { return p.text; }).join(''), 'beds', 'the pieces give the text back');

if (failures.length) {
  console.log(failures.join('\n'));
  process.exit(1);
}
console.log('all checks passed');
