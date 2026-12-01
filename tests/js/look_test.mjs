// The pure parts of the settings panel (src/konvolut/web/js/look.js): what a terminal frame is sent, the values
// the panel marks, the steppers' steps, and the saves (one at a time, only the latest, a poll answer that may be
// older than an edit never replacing it). Run by tests/test_settings.py, or by hand: node tests/js/look_test.mjs.
// Prints every failed check and exits with 1.
import { readFileSync } from 'node:fs';

const SRC = new URL('../../src/konvolut/web/js/look.js', import.meta.url);
const THEMES = JSON.parse(readFileSync(new URL('../../src/konvolut/web/terminal-themes.json', import.meta.url), 'utf8'));
// look.js has no imports, so it loads from its text whatever node makes of a .js file outside a package
const L = await import('data:text/javascript,' + encodeURIComponent(readFileSync(SRC, 'utf8')));

const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

const DEFAULTS = { theme: 'ttyd', fontFamily: 'JetBrains Mono, DejaVu Sans Mono, Menlo, Consolas, monospace', fontSize: 15, lineHeight: 1 };
const ttyd = THEMES.themes.find(function (t) { return t.id === 'ttyd'; });
const dracula = THEMES.themes.find(function (t) { return t.id === 'dracula'; });

// nothing kept: the defaults, every key given (Reset must take every key back in the terminals)
let s = { terminal: {}, defaults: DEFAULTS };
check(same(L.lookOf(s, THEMES), { theme: ttyd.colors, fontFamily: DEFAULTS.fontFamily, fontSize: 15, lineHeight: 1 }),
  'no settings: the defaults, got ' + JSON.stringify(L.lookOf(s, THEMES)));
// kept ones
s = { terminal: { theme: 'dracula', fontFamily: 'Fira Code', fontSize: 18, lineHeight: 1.2 }, defaults: DEFAULTS };
check(same(L.lookOf(s, THEMES), { theme: dracula.colors, fontFamily: '"Fira Code", monospace', fontSize: 18, lineHeight: 1.2 }),
  'kept settings: their values');
check(L.fontCss('monospace') === 'monospace', 'the system monospace is not quoted');
// a theme the palettes do not have (a newer server's): the default
s = { terminal: { theme: 'nope' }, defaults: DEFAULTS };
check(L.lookOf(s, THEMES).theme === ttyd.colors, 'an unknown theme falls back to the default one');
// a default without a size or a line height (an older config): 15 and 1
check(L.sizeIn({ terminal: {}, defaults: {} }) === 15 && L.lineIn({ terminal: {}, defaults: {} }) === 1, 'the defaults of the defaults');
// a default written as text in a map's config.json (ttyd takes "17"): a number, so the stepper and toFixed work
check(L.sizeIn({ terminal: {}, defaults: { fontSize: '17' } }) === 17 && L.lineIn({ terminal: {}, defaults: { lineHeight: '1.2' } }) === 1.2,
  'a default given as text is a number');
// the map's own palette (config.json's theme): the terminal's colours while no theme is chosen, a chosen one over it
const own = { background: '#101010', foreground: '#eeeeee' };
s = { terminal: {}, defaults: Object.assign({}, DEFAULTS, { palette: own }) };
check(same(L.lookOf(s, THEMES).theme, own) && L.themeIn(s, THEMES).id === null, 'no theme chosen: the map\'s own palette, no card marked');
s = { terminal: { theme: 'dracula' }, defaults: Object.assign({}, DEFAULTS, { palette: own }) };
check(L.lookOf(s, THEMES).theme === dracula.colors, 'a chosen theme over the map\'s own palette');
// a background of its own: over the chosen theme's, the rest of the theme as it is
s = { terminal: { theme: 'dracula', background: '#000000' }, defaults: DEFAULTS };
check(same(L.lookOf(s, THEMES).theme, Object.assign({}, dracula.colors, { background: '#000000' })) &&
  dracula.colors.background !== '#000000', 'a background over the theme\'s');

// the family the panel marks
s = { terminal: {}, defaults: DEFAULTS };
check(L.familyIn(s, ['DejaVu Sans Mono', 'monospace']) === 'DejaVu Sans Mono', 'the first family of the default list the browser has');
check(L.familyIn({ terminal: {}, defaults: { fontFamily: '"Nope", monospace' } }, ['monospace']) === 'monospace', 'none of them: monospace');
check(L.familyIn({ terminal: { fontFamily: 'Menlo' }, defaults: DEFAULTS }, []) === 'Menlo', 'a kept family is marked');

// steps
check(L.step(15, 1, L.SIZES, 1) === 16 && L.step(24, 1, L.SIZES, 1) === 24 && L.step(11, -1, L.SIZES, 1) === 11, 'size steps stay within 11..24');
check(L.step(30, -1, L.SIZES, 1) === 24, 'a size beyond the bounds (config.json) comes into them');
check(L.step(1.2, 1, L.LINES, 0.1) === 1.3 && L.step(1.2, -1, L.LINES, 0.1) === 1.1, 'line height steps of 0.1, without float noise');
check(L.step(1.6, 1, L.LINES, 0.1) === 1.6 && L.step(1, -1, L.LINES, 0.1) === 1, 'line height stays within 1.0..1.6');
let v = 1;
for (let i = 0; i < 6; i++) v = L.step(v, 1, L.LINES, 0.1);
check(v === 1.6, 'six steps up from 1.0 end at 1.6, got ' + v);

// the saves
function deferred() {
  let res;
  const p = new Promise(function (r) { res = r; });
  return { p: p, res: res };
}
const flush = function () { return new Promise(function (r) { setTimeout(r, 0); }); };
const sent = [], adopted = [];
const saver = L.makeSaver(function (value) { const d = deferred(); sent.push({ value: value, d: d }); return d.p; },
  function (res) { adopted.push(res); });

const poll0 = saver.mark();
check(saver.fresh(poll0), 'before any edit a poll answer is fresh');
saver.edit({ fontSize: 16 });
await flush();
check(sent.length === 1 && sent[0].value.fontSize === 16, 'the first edit is sent at once');
check(!saver.fresh(poll0), 'a poll sent before an edit is not taken');
const poll1 = saver.mark();
check(!saver.fresh(poll1), 'nor one sent while a save is on its way');
saver.edit({ fontSize: 17 });
saver.edit({ fontSize: 18 });
await flush();
check(sent.length === 1, 'edits made while a save is on its way wait');
sent[0].d.res({ terminal: { fontSize: 16 } });
await flush(); await flush();
check(adopted.length === 0, 'the answer of a save that newer edits follow is not taken');
check(sent.length === 2 && sent[1].value.fontSize === 18, 'then only the latest edit is sent');
check(!saver.fresh(poll1), 'a poll sent before a save answered is not taken');
sent[1].d.res({ terminal: { fontSize: 18 } });
await flush(); await flush();
check(sent.length === 2, 'nothing more is sent');
check(adopted.length === 1 && adopted[0].terminal.fontSize === 18, 'the last save\'s answer is taken');
const poll2 = saver.mark();
check(saver.fresh(poll2), 'a poll sent after the last save answered is taken');
// a save that fails: the next edit is still sent
saver.edit({ fontSize: 12 });
await flush();
sent[2].d.p.catch(function () {});
sent[2].d.res(Promise.reject(new Error('no server')));
await flush(); await flush();
saver.edit({ fontSize: 13 });
await flush();
check(sent.length === 4 && sent[3].value.fontSize === 13, 'after a failed save the next edit is sent');

if (failures.length) {
  console.log(failures.join('\n'));
  process.exit(1);
}
console.log('ok');
