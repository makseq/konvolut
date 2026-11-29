// The terminal in the map window: the current topic's session on the left of the map, in a frame
// served by ttyd (another port, so another origin: the page never sees the keys typed inside it;
// the terminal's own keys go through tmux and the server). One frame per topic, made when the topic is
// current and has a session; frames stay loaded, hidden under the current one, so switching is instant.
// With a kitty terminal none of this is shown and the page is the map alone.
//
// The keyboard: the page can focus a frame but not the terminal inside it, and the browser takes the
// focus away from that terminal whenever the keyboard leaves its frame. A terminal page takes the
// keyboard by itself when it connects, so a frame the keyboard has to go into is loaded again (tmux keeps
// the screen, nothing is lost); a frame that appears while the keyboard is on the map gives it back.
import { store } from './store.js';

const pane = document.getElementById('term');
const msg = document.getElementById('term-msg');
const split = document.getElementById('split');
const mapBtn = document.getElementById('map-btn');
const stage = document.getElementById('stage');
const SPLIT_KEY = 'konvolut.split', HIDDEN_KEY = 'konvolut.mapHidden';
const frames = Object.create(null);   // topic id -> its frame (no inherited names: a topic may be called "constructor")
let token = null;           // the access token the frames were made with
let on = false;             // the page shows the terminal
let mapHidden = false;
let first = true;           // until the first frame or the first key or click: a new frame keeps the keyboard
let guard = null;           // {frame, back, until}: a new frame that must give the keyboard back to `back`

function load(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
function save(key, value) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch (e) {}
}

export function embedded() { return on; }

// the keyboard is on the terminal side: in a frame, or on the text shown while the topic has no session
export function keyboardInTerminal() {
  const a = document.activeElement;
  return on && !!a && (a === msg || (a.tagName === 'IFRAME' && pane.contains(a)));
}

function enterFrame(f) {
  guard = null;
  f.src = frameUrl(f.dataset.topic);
  f.focus();
}

export function focusTerminal() {
  if (!on) return;
  const f = frames[store.cur];
  if (f) enterFrame(f); else msg.focus({ preventScroll: true });
}

// after a topic was created from the terminal: the keyboard waits on the pane's text until the new topic's
// frame is there (the old topic's frame, loaded again to take it, would keep it while hidden)
export function awaitTerminal() {
  if (!on) return;
  const f = frames[store.cur];
  if (f) f.classList.add('is-hidden');
  msg.textContent = 'Starting the session of the new topic…';
  msg.hidden = false;
  msg.focus({ preventScroll: true });
}

export function focusMap() {
  if (!on) return;
  if (mapHidden) setMapHidden(false);
  stage.focus({ preventScroll: true });
}

function setMapHidden(hide) {
  mapHidden = hide;
  document.body.classList.toggle('is-map-hidden', hide);
  save(HIDDEN_KEY, hide ? '1' : null);
  if (hide) focusTerminal();               // the keys must not act on a map nobody sees
}

export function toggleMap() { if (on) setMapHidden(!mapHidden); }

function setWidth(frac) {
  document.body.style.setProperty('--term-w', (Math.min(0.85, Math.max(0.15, frac)) * 100).toFixed(2) + '%');
}

function setup() {
  on = true;
  document.body.classList.add('is-embedded');
  pane.hidden = split.hidden = mapBtn.hidden = false;
  stage.tabIndex = -1;                     // Ctrl+Alt+Space in the terminal gives the keyboard to the map
  const f = parseFloat(load(SPLIT_KEY));
  if (isFinite(f)) setWidth(f);
  if (load(HIDDEN_KEY) === '1') setMapHidden(true);
}

function frameUrl(id) {    // the same host name as the page (127.0.0.1 or localhost), the port of ttyd
  return location.protocol + '//' + location.hostname + ':' + store.live.term.port +
    '/?arg=' + encodeURIComponent(id) + '&arg=' + encodeURIComponent(token);
}

function makeFrame(id) {
  const f = document.createElement('iframe');
  const t = store.byId[id];
  f.className = 'term-frame';
  f.dataset.topic = id;
  f.title = 'Terminal of the topic ' + (t ? t.label : id);
  f.allow = 'clipboard-read; clipboard-write';
  f.src = frameUrl(id);
  pane.appendChild(f);
  return f;
}

function drop(id) {
  frames[id].remove();
  delete frames[id];
}

function paneText(id) {
  const live = store.live, t = store.byId[id], label = '“' + (t ? t.label : id) + '”';
  if (!live.terminal || !live.term.token) return 'The terminal is not running. Start it: konvolut start';
  // a topic chosen on the page, before the server has answered, is starting too: making it current starts it
  if (id !== live.current || id === live.launching || (live.queue || []).indexOf(id) >= 0) return 'Starting the session of ' + label + '…';
  return 'Topic ' + label + ' has no open session. Click its dot to start it.';
}

// called with every render of the map: the frame of the current topic, or a line saying why there is none
export function renderTerm() {
  const live = store.live, term = live.term;
  if (!term || term.kind !== 'embedded') return;
  if (!on) setup();
  const inTerm = keyboardInTerminal();     // before the frame that has the keyboard is hidden or removed
  if (term.token !== token) {              // a new run of ttyd: the old frames' addresses are refused
    for (const id in frames) drop(id);
    token = term.token;
  }
  const open = live.terminal ? (live.open || []) : [];
  for (const id in frames) if (open.indexOf(id) < 0) drop(id);
  const cur = store.cur;
  let made = false;
  if (!frames[cur] && token && open.indexOf(cur) >= 0) {
    frames[cur] = makeFrame(cur);
    made = true;
    if (!inTerm && !first) guard = { frame: frames[cur], back: document.activeElement, until: Date.now() + 5000 };
    first = false;
  }
  for (const id in frames) frames[id].classList.toggle('is-hidden', id !== cur);
  const f = frames[cur];
  msg.hidden = !!f;
  if (!f) msg.textContent = paneText(cur);
  if (inTerm && document.activeElement !== (f || msg)) {
    if (!f) msg.focus({ preventScroll: true });
    else if (made) f.focus();              // it takes the keyboard itself once connected
    else enterFrame(f);
  }
}

document.addEventListener('keydown', function () { first = false; }, true);
document.addEventListener('pointerdown', function () { first = false; }, true);
window.addEventListener('blur', function () {      // the keyboard went into a frame
  setTimeout(function () {
    const g = guard;
    if (!g || document.activeElement !== g.frame) return;
    guard = null;
    if (Date.now() > g.until) return;
    const back = g.back && g.back !== document.body && document.contains(g.back) ? g.back : stage;
    back.focus({ preventScroll: true });
  }, 0);
});

/* ---------- the divider: dragged, it sets the width of the terminal ---------- */
function endResize() {
  if (!document.body.classList.contains('is-resizing')) return;
  document.body.classList.remove('is-resizing');
  save(SPLIT_KEY, String(pane.getBoundingClientRect().width / window.innerWidth));
}

split.addEventListener('pointerdown', function (e) {
  if (e.button !== 0 || mapHidden || e.target !== split) return;
  e.preventDefault();
  split.setPointerCapture(e.pointerId);
  document.body.classList.add('is-resizing');
});
split.addEventListener('pointermove', function (e) {
  if (document.body.classList.contains('is-resizing')) setWidth(e.clientX / window.innerWidth);
});
split.addEventListener('pointerup', endResize);
split.addEventListener('pointercancel', endResize);
split.addEventListener('lostpointercapture', endResize);
// a press on the map gives it the keyboard: a dot or the map being dragged cancels the browser's own
// focus change, and the keyboard would stay in the terminal frame
stage.addEventListener('pointerdown', function () { if (keyboardInTerminal()) stage.focus({ preventScroll: true }); }, true);
mapBtn.addEventListener('click', toggleMap);
document.getElementById('map-show').addEventListener('click', function () { setMapHidden(false); });
