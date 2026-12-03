// The script added to ttyd's page (src/konvolut/ttyd_page.js), run in a small stand-in of that page: the terminal's
// look sent by the map page is taken only from the map page and only with known keys and good values, a font
// change fits the terminal again, and the map page is told whenever ttyd's socket brings ttyd's own start options
// (on every connection), so it can send the look again. Ctrl+F in a framed page goes to the map page (its search)
// and the terminal gets nothing of it. Run by tests/test_settings.py, or by hand: node tests/js/ttyd_page_test.mjs.
// Prints every failed check and exits with 1.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const SCRIPT = readFileSync(new URL('../../src/konvolut/ttyd_page.js', import.meta.url), 'utf8');
const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

function listeners() {
  const map = {};
  return {
    add: function (type, f) { (map[type] = map[type] || []).push(f); },
    fire: function (type, e) { (map[type] || []).slice().forEach(function (f) { f(e); }); },
    count: function (type) { return (map[type] || []).length; },
  };
}

// a page as ttyd's: a window (in a frame, or not), a document, a WebSocket class, timers run by hand
function page(framed) {
  const win = listeners(), doc = listeners(), timers = [], posted = [], sockets = [];
  const parent = framed ? { postMessage: function (m, o) { posted.push({ m: m, o: o }); } } : null;
  function NativeWS(url, protocols) {
    this.url = url; this.protocols = protocols;
    const l = listeners();
    this.addEventListener = l.add;
    this.fire = l.fire;
    sockets.push(this);
  }
  NativeWS.OPEN = 1;
  const style = {}, rootStyle = {};
  const window = {
    addEventListener: win.add,
    dispatchEvent: function (e) { win.fire(e.type, e); },
    WebSocket: NativeWS,
  };
  window.parent = framed ? parent : window;
  const sandbox = {
    window: window,
    document: {
      createElement: function () { return { style: {} }; },
      head: { appendChild: function () {} },
      body: { style: style, appendChild: function () {} },
      documentElement: { style: rootStyle },
      addEventListener: doc.add,
    },
    Event: function (type) { this.type = type; },
    setTimeout: function (f) { timers.push(f); return timers.length; },
    clearTimeout: function () {},
    Uint8Array: Uint8Array,
    ArrayBuffer: ArrayBuffer,
  };
  vm.createContext(sandbox);
  vm.runInContext(SCRIPT, sandbox);
  return {
    window: window, win: win, doc: doc, parent: parent, posted: posted, sockets: sockets, style: style, rootStyle: rootStyle,
    run: function () { while (timers.length) timers.shift()(); },
    // a terminal as xterm.js's, as ttyd keeps it in window.term: its key handler is kept, what goes to the program
    // side is recorded
    term: function () {
      const t = { options: { fontSize: 15, fontFamily: 'x', lineHeight: 1, scrollback: 0, theme: {} }, parser: {
        registerOscHandler: function () {} }, sent: [], keys: null };
      t.attachCustomKeyEventHandler = function (f) { t.keys = f; };
      t.input = function (data) { t.sent.push(data); };
      window.term = t;
      return t;
    },
  };
}

const LOOK = {
  theme: { background: '#282a36', foreground: '#f8f8f2', cursor: '#f8f8f2', red: '#ff5555', evil: '#000000',
    blue: 'url(javascript:alert(1))' },
  fontFamily: '"Fira Code", monospace', fontSize: 18, lineHeight: 1.2, scrollback: 5000, rendererType: 'dom',
};

// in a frame
let p = page(true);
let term = p.term();
let resizes = 0;
p.win.add('resize', function () { resizes++; });
p.win.fire('message', { source: p.parent, data: { konvolut: 'terminal-options', options: LOOK } });
check(term.options.fontSize === 18 && term.options.lineHeight === 1.2 && term.options.fontFamily === '"Fira Code", monospace',
  'the font options of the map page are set');
check(JSON.stringify(term.options.theme) === JSON.stringify({ foreground: '#f8f8f2', background: '#282a36', cursor: '#f8f8f2', red: '#ff5555' }),
  'the theme keeps only known keys with colours, got ' + JSON.stringify(term.options.theme));
check(term.options.scrollback === 0 && term.options.rendererType === undefined, 'other options are not taken');
check(resizes === 1, 'a font change fits the terminal again (one resize), got ' + resizes);
check(p.style.background === '#282a36' && p.rootStyle.background === '#282a36', 'the page round the terminal takes the background');
p.win.fire('message', { source: p.parent, data: { konvolut: 'terminal-options', options: { theme: LOOK.theme } } });
check(resizes === 1, 'a theme alone does not fit the terminal again');

// not from the map page, or not in the shape
const before = JSON.stringify(term.options);
p.win.fire('message', { source: {}, data: { konvolut: 'terminal-options', options: { fontSize: 12 } } });
p.win.fire('message', { source: p.window, data: { konvolut: 'terminal-options', options: { fontSize: 12 } } });
p.win.fire('message', { source: p.parent, data: { konvolut: 'tab', options: { fontSize: 12 } } });
p.win.fire('message', { source: p.parent, data: 'terminal-options' });
check(JSON.stringify(term.options) === before, 'messages from elsewhere or of another shape change nothing');
for (const bad of [{ fontSize: 2 }, { fontSize: '18' }, { fontSize: 100 }, { lineHeight: 0.5 }, { lineHeight: 5 },
  { fontFamily: 'x; color: red' }, { fontFamily: '' }, { theme: { background: '#000' } }, { theme: 'dracula' }]) {
  p.win.fire('message', { source: p.parent, data: { konvolut: 'terminal-options', options: bad } });
}
check(JSON.stringify(term.options) === before, 'bad values change nothing, got ' + JSON.stringify(term.options));

// ttyd's socket: every message of kind "2" (its start options) tells the map page, once ttyd's listener has run
const ws = new p.window.WebSocket('ws://127.0.0.1:1/ws?arg=a', ['tty']);
check(ws instanceof p.window.WebSocket && ws.url === 'ws://127.0.0.1:1/ws?arg=a' && ws.protocols[0] === 'tty',
  'ttyd still gets a socket of its own');
let ttydSaw = false, toldBefore = null;
ws.addEventListener('message', function () { ttydSaw = true; toldBefore = p.posted.length; });
const prefs = new Uint8Array([0x32, 0x7b, 0x7d]).buffer, output = new Uint8Array([0x30, 0x41]).buffer;
ws.fire('message', { data: output });
p.run();
check(p.posted.length === 0, 'output of the terminal tells nothing');
ws.fire('message', { data: prefs });
check(ttydSaw && toldBefore === 0 && p.posted.length === 0, 'the page is told after ttyd\'s own listener has run');
p.run();
check(p.posted.length === 1 && p.posted[0].m.konvolut === 'terminal-ready', 'the start options tell the map page');
const again = new p.window.WebSocket('ws://127.0.0.1:1/ws', ['tty']);     // a reconnection makes a new socket
again.fire('message', { data: prefs });
p.run();
check(p.posted.length === 2, 'every connection tells the map page again');

// a key as the browser gives it: the page's own listeners (capture, before xterm.js) and xterm.js's custom handler
// see it; returns whether xterm.js would handle it, and whether it was cancelled
function press(pg, t, code, mods) {
  let cancelled = false;
  const e = Object.assign({ type: 'keydown', key: code.slice(3).toLowerCase(), code: code, ctrlKey: false, altKey: false,
    shiftKey: false, metaKey: false, isComposing: false, preventDefault: function () { cancelled = true; } }, mods);
  pg.doc.fire('keydown', e);
  const xterm = t.keys(e);
  return { xterm: xterm, cancelled: cancelled };
}

// Ctrl+F in a frame: to the map page, cancelled, nothing to the terminal (not even the key that leaves copy mode)
p = page(true);
term = p.term();
p.run();
let r = press(p, term, 'KeyF', { ctrlKey: true });
check(r.xterm === false && r.cancelled, 'Ctrl+F is not xterm.js\'s and the browser does nothing with it');
check(p.posted.length === 1 && same(p.posted[0].m, { konvolut: 'search' }), 'Ctrl+F asks the map page for the search, got ' +
  JSON.stringify(p.posted));
check(term.sent.length === 0, 'the terminal gets nothing of Ctrl+F, got ' + JSON.stringify(term.sent));
for (const mods of [{ ctrlKey: true, altKey: true }, { ctrlKey: true, shiftKey: true }, { ctrlKey: true, metaKey: true }, {}]) {
  const sent = term.sent.length;
  r = press(p, term, 'KeyF', mods);
  check(r.xterm === true && !r.cancelled && p.posted.length === 1, 'F with ' + JSON.stringify(mods) + ' stays the terminal\'s');
  check(mods.altKey || term.sent.length === sent + 1, 'F with ' + JSON.stringify(mods) + ' first leaves copy mode');
}
r = press(p, term, 'KeyG', { ctrlKey: true });
check(r.xterm === true && p.posted.length === 1, 'another Ctrl key stays the terminal\'s');

// a page opened by itself (no map page): no messages taken, sockets left as they are
p = page(false);
term = p.term();
p.win.fire('message', { source: p.window, data: { konvolut: 'terminal-options', options: { fontSize: 20 } } });
check(term.options.fontSize === 15, 'outside a frame no look is taken');
check(p.win.count('message') === 0 && p.window.WebSocket.name === 'NativeWS', 'outside a frame nothing listens for it');
p.run();
r = press(p, term, 'KeyF', { ctrlKey: true });
check(r.xterm === true && !r.cancelled && p.posted.length === 0, 'outside a frame Ctrl+F is the terminal\'s');

if (failures.length) {
  console.log(failures.join('\n'));
  process.exit(1);
}
console.log('ok');
