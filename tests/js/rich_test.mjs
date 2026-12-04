// The code pieces of card texts (src/konvolut/web/js/rich.js): which tokens are paths, what stays outside them,
// backticks. Run by tests/test_rich.py, or by hand: node tests/js/rich_test.mjs. Prints every failed check and
// exits with 1. The repository is ASCII only, so the Russian texts are written with \u escapes (a gloss follows).
import { readFileSync } from 'node:fs';

const SRC = new URL('../../src/konvolut/web/js/rich.js', import.meta.url);
// rich.js has no imports, so it loads from its text whatever node makes of a .js file outside a package
const { splitRich } = await import('data:text/javascript,' + encodeURIComponent(readFileSync(SRC, 'utf8')));

const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }

function codes(text) { return splitRich(text).filter(function (p) { return p.code; }).map(function (p) { return p.text; }); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

// text -> the code pieces it must give, in order
function expect(text, want) {
  const got = codes(text);
  check(same(got, want), JSON.stringify(text) + ': expected ' + JSON.stringify(want) + ', got ' + JSON.stringify(got));
}

const TEMA = '\u0442\u0435\u043c\u0430', RESHENIE = '\u0440\u0435\u0448\u0435\u043d\u0438\u0435';   // "topic", "decision"
const I_ILI = '\u0438/\u0438\u043b\u0438';                                                           // "and/or"

// the plan's list: each one is found whole, alone and inside a sentence
const FOUND = ['/p/konvolut/docs/', 'design/<' + TEMA + '>.md', 'docs/README.md', 'tests/test_repo_hygiene.py',
  'docs/' + RESHENIE + '.md', 'app/[topic]/page.tsx', 'src/worker.py:142', 'api.js:82', '~/.local/share/konvolut',
  'src/konvolut/web', 'state.json'];
FOUND.forEach(function (p) {
  expect(p, [p]);
  expect('see ' + p + ' first', [p]);
});

// never a path
['2026/11/30', '80/20/0', '30.11', 'HTTP/1.1', 'TCP/IP', I_ILI, '24/7', 'https://example.org/a/b.md',
  'http://127.0.0.1:8770/', 'Firefox/Safari', 'onInput/onDblClick', '/', 'w/o', 'A/B', '~8', '14:05', '1.2.3', '.md',
  '~/', './', '../'].forEach(function (t) {
  expect(t, []);
  expect('a ' + t + ' b', []);
});

// brackets, quotes and punctuation round a path stay outside it
expect('(see src/a.py)', ['src/a.py']);
expect('[src/a.py]', ['src/a.py']);
expect('"docs/README.md"', ['docs/README.md']);
expect('\u00abdocs/' + RESHENIE + '.md\u00bb', ['docs/' + RESHENIE + '.md']);
expect('\u201cstate.json\u201d,', ['state.json']);
expect('done: api.js:82, keys.js:10-14; style.css.', ['api.js:82', 'keys.js:10-14', 'style.css']);
expect('(/p/konvolut-embedded, commits 2e5681a and d9694d8)', ['/p/konvolut-embedded']);
expect('the list subagents/workflows/\u2026), later', ['subagents/workflows/']);
expect('app/[topic]/', ['app/[topic]/']);
expect('<docs/a.md>', ['docs/a.md']);

// realistic card lines
// "Result: /p/konvolut-data/notes/findings.json; four serious ones"
expect('\u0420\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442: /p/konvolut-data/notes/findings.json; ' +
  '\u0447\u0435\u0442\u044b\u0440\u0435', ['/p/konvolut-data/notes/findings.json']);
// "new component components/TerminalPane.js and a divider (launcher.py:62)."
expect('\u043d\u043e\u0432\u044b\u0439 components/TerminalPane.js \u0438 (launcher.py:62).',
  ['components/TerminalPane.js', 'launcher.py:62']);
// "tests: 62, one command `python3 -m pytest -q`, ~8 s"
expect('\u0442\u0435\u0441\u0442\u044b: 62, `python3 -m pytest -q`, ~8 \u0441', ['python3 -m pytest -q']);
// "moved on 29.11 at 01:56: merged into main (9cbce03, 143 tests)"
expect('29.11 \u0432 01:56: main (9cbce03, 143 \u0442\u0435\u0441\u0442\u0430)', []);
// "the link ~/.local/bin/konvolut to bin/konvolut of the working copy"
expect('~/.local/bin/konvolut \u043d\u0430 bin/konvolut', ['~/.local/bin/konvolut']);
expect('Merged into main (295fb6f); see docs/design/card-tabs-and-look.md, "Keys".', ['docs/design/card-tabs-and-look.md']);
expect('The server reads web/js/*.js on every request, so a reload shows an edit.', ['web/js/*.js']);
expect('Rule 80/20/0, 24/7 support, HTTP/1.1 and TCP/IP: none of them is a path.', []);

// backticks: the piece is shown without them, a path inside is not cut again, a lone backtick stays text
expect('run `konvolut read core --agents` now', ['konvolut read core --agents']);
expect('`src/x.py`', ['src/x.py']);
expect('`a` and `b`', ['a', 'b']);
expect('``a`b``', ['a`b']);
expect('`` `x` ``', ['`x`']);
expect('a lone ` stays', []);
expect('``', []);

// the pieces put together give the text back, without the backticks of the code pieces
[['plain text only', 'plain text only'], ['see `x` in docs/a.md.', 'see x in docs/a.md.'], ['a ` b', 'a ` b'],
  ['(/p/a, /p/b)', '(/p/a, /p/b)'], ['', '']].forEach(function (c) {
  const got = splitRich(c[0]).map(function (p) { return p.text; }).join('');
  check(got === c[1], JSON.stringify(c[0]) + ' joins to ' + JSON.stringify(got));
});
check(same(splitRich('x docs/a.md y'), [{ code: false, text: 'x ' }, { code: true, text: 'docs/a.md' }, { code: false, text: ' y' }]),
  'the pieces of "x docs/a.md y"');
check(same(splitRich(null), []), 'null gives no pieces');

if (failures.length) {
  console.log(failures.join('\n'));
  process.exit(1);
}
console.log('all checks passed');
