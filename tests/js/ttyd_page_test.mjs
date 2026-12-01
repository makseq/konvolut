// The script added to ttyd's page (src/konvolut/ttyd_page.js), run in a small stand-in of that page: the terminal's
// look sent by the map page is taken only from the map page and only with known keys and good values, a font
// change fits the terminal again, and the map page is told whenever ttyd's socket brings ttyd's own start options
// (on every connection), so it can send the look again. Run by tests/test_settings.py, or by hand:
// node tests/js/ttyd_page_test.mjs. Prints every failed check and exits with 1.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const SCRIPT = readFileSync(new URL('../../src/konvolut/ttyd_page.js', import.meta.url), 'utf8');
const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }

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
    window: window, win: win, parent: parent, posted: posted, sockets: sockets, style: style, rootStyle: rootStyle,
    run: function () { while (timers.length) timers.shift()(); },
    // a terminal as xterm.js's, as ttyd keeps it in window.term
    term: function () {
      const t = { options: { fontSize: 15, fontFamily: 'x', lineHeight: 1, scrollback: 0, theme: {} }, parser: {
        registerOscHandler: function () {} }, attachCustomKeyEventHandler: function () {} };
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

// a page opened by itself (no map page): no messages taken, sockets left as they are
p = page(false);
term = p.term();
p.win.fire('message', { source: p.window, data: { konvolut: 'terminal-options', options: { fontSize: 20 } } });
check(term.options.fontSize === 15, 'outside a frame no look is taken');
check(p.win.count('message') === 0 && p.window.WebSocket.name === 'NativeWS', 'outside a frame nothing listens for it');

if (failures.length) {
  console.log(failures.join('\n'));
  process.exit(1);
}
console.log('ok');
