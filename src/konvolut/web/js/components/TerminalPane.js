// The terminal in the map window: the current topic's session on the left of the map, in a frame
// served by ttyd (another port, so another origin: the page never sees the keys typed inside it;
// the terminal's own keys go through tmux and the server). One frame per topic, made when the topic is
// current and has a session; frames stay loaded, hidden under the current one, so switching is instant.
// With a kitty terminal nothing of this is drawn and the page is the map alone.
//
// The keyboard: the page can focus a frame but not the terminal inside it, and the browser takes the
// focus away from that terminal whenever the keyboard leaves its frame. A terminal page takes the
// keyboard by itself when it connects, so a frame the keyboard has to go into is loaded again (tmux keeps
// the screen, nothing is lost); a frame that appears while the keyboard is on the map gives it back.
//
// The frames and the re-renders: a frame that is moved in the page, made anew or given its address again
// reloads (its terminal connects again and the keyboard is lost), and the page re-renders on every poll.
// So Preact draws only the fixed parts (the pane, its line of text, an empty box for the frames, the
// divider) and never a frame: sync() makes, shows, hides and removes the frames inside that box, which
// Preact draws without children and so never looks into. sync() runs after every render and changes
// nothing while what it reads stays the same: the current topic, the open sessions, the token, where the
// keyboard is, and the wait for a new topic's frame.
import { html, useEffect, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';

const SPLIT_KEY = 'konvolut.split', HIDDEN_KEY = 'konvolut.mapHidden';
const paneRef = { current: null }, msgRef = { current: null }, boxRef = { current: null };
const frames = new Map();   // topic id -> its frame (a Map: a topic may be called "constructor")
let token = null;           // the access token the frames were made with
let restored = false;       // the saved width and hidden map were applied (with the first embedded state)
let first = true;           // until the first frame or the first key or click: a new frame keeps the keyboard
const guards = new Map();   // a new frame -> {back, until}: it must give the keyboard back to `back` (one entry per
                            // frame: quick moves on the map make several, and each takes the keyboard when it connects)
let entered = null;         // {frame, at}: the frame last loaded to take the keyboard, until the keyboard is taken
                            // out of the terminal again (it takes the keyboard by itself when it connects)
const ENTER_MS = 1500;      // such a frame connects well within this time
let dialogField = null;     // the field of the new-topic dialog that last had the keyboard
let wait = null;            // {from}: a topic was created from the terminal and `from` is still current; the
                            // keyboard waits on the pane's text and no frame shows (the old topic's frame,
                            // loaded again to take the keyboard, would keep it while hidden)

function load(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
function save(key, value) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch (e) {}
}

function stage() { return document.getElementById('stage'); }

export function embedded() { return store.embedded; }

// the keyboard is on the terminal side: in a frame, or on the text shown while the topic has no frame
export function keyboardInTerminal() {
  const a = document.activeElement, pane = paneRef.current;
  return store.embedded && !!pane && !!a && (a === msgRef.current || (a.tagName === 'IFRAME' && pane.contains(a)));
}

function frameUrl(id) {    // the same host name as the page (127.0.0.1 or localhost), the port of ttyd
  return location.protocol + '//' + location.hostname + ':' + store.live.term.port +
    '/?arg=' + encodeURIComponent(id) + '&arg=' + encodeURIComponent(token);
}

function enterFrame(f) {
  guards.clear();             // the keyboard goes into the terminal on purpose: no frame sends it back to the map
  entered = { frame: f, at: Date.now() };
  f.src = frameUrl(f.dataset.topic);
  f.focus();
}

function paneText(id) {
  const live = store.live, t = store.byId[id], label = '“' + (t ? t.label : id) + '”';
  if (!live.terminal || !live.term.token) return 'The terminal is not running. Start it: konvolut start';
  // a topic chosen on the page, before the server has answered, is starting too: making it current starts it
  if (id !== live.current || id === live.launching || (live.queue || []).indexOf(id) >= 0) return 'Starting the session of ' + label + '…';
  return 'Topic ' + label + ' has no open session. Click its dot to start it.';
}

// the current topic's frame shows (none during a wait), the others stay loaded under it; without a frame
// the pane's text says why. Returns the frame that shows, or null.
function showFrames() {
  const msg = msgRef.current, f = wait ? null : frames.get(store.cur) || null;
  frames.forEach(function (fr) { fr.classList.toggle('is-hidden', fr !== f); });
  if (msg.hidden !== !!f) msg.hidden = !!f;
  if (!f) {
    const text = wait ? 'Starting the session of the new topic…' : paneText(store.cur);
    if (msg.textContent !== text) msg.textContent = text;
  }
  return f;
}

export function focusTerminal() {
  if (!store.embedded || !msgRef.current) return;
  guards.clear();             // the keyboard goes to the terminal side on purpose (also onto its text)
  wait = null;
  const f = showFrames();
  if (f) enterFrame(f); else msgRef.current.focus({ preventScroll: true });
}

// after topic `id` was created from the terminal: the keyboard waits on the pane's text until the current
// topic changes (to the new one); then it follows the current topic as usual, into its frame once it is there
export function awaitTerminal(id) {
  if (!store.embedded || !msgRef.current) return;
  if (id === store.cur) { focusTerminal(); return; }    // the server's answer making it current came first
  guards.clear();
  wait = { from: store.cur };
  showFrames();
  msgRef.current.focus({ preventScroll: true });
}

export function focusMap() {
  if (!store.embedded || !msgRef.current) return;
  wait = null;
  showFrames();
  if (store.mapHidden) setMapHidden(false);
  const s = stage();
  if (s) s.focus({ preventScroll: true });
}

// the body's classes follow the store (the stylesheet lays out the pane, the divider and the map side by them)
function bodyClasses() {
  const b = document.body.classList;
  b.toggle('is-embedded', store.embedded);
  b.toggle('is-map-hidden', store.embedded && store.mapHidden);
}

function setMapHidden(hide) {
  save(HIDDEN_KEY, hide ? '1' : null);
  setState({ mapHidden: hide });
  bodyClasses();                           // now, not after the render: the focus below needs the new layout
  if (hide) focusTerminal();               // the keys must not act on a map nobody sees
}

export function toggleMap() { if (store.embedded) setMapHidden(!store.mapHidden); }

// a press on the map gives it the keyboard: a dot or the map being dragged cancels the browser's own
// focus change, and the keyboard would stay in the terminal frame
export function pressOnMap() {
  if (!keyboardInTerminal()) return;
  const s = stage();
  if (s) s.focus({ preventScroll: true });
}

function setWidth(frac) {
  document.body.style.setProperty('--term-w', (Math.min(0.85, Math.max(0.15, frac)) * 100).toFixed(2) + '%');
}

function makeFrame(id) {
  const f = document.createElement('iframe');
  const t = store.byId[id];
  f.className = 'term-frame';
  f.dataset.topic = id;
  f.title = 'Terminal of the topic ' + (t ? t.label : id);
  f.allow = 'clipboard-read; clipboard-write';
  f.src = frameUrl(id);
  boxRef.current.appendChild(f);
  return f;
}

function drop(id) {
  if (entered && entered.frame === frames.get(id)) entered = null;
  guards.delete(frames.get(id));
  frames.get(id).remove();
  frames.delete(id);
}

// after every render: the frame of the current topic, or a line saying why there is none
function sync() {
  const live = store.live, msg = msgRef.current;
  if (!store.embedded || !msg || !boxRef.current) return;
  // the pane is not drawn while the state does not say embedded; drawn again, it has none of its old frames
  Array.from(frames.keys()).forEach(function (id) { if (!frames.get(id).isConnected) drop(id); });
  // a render can come between a frame taking the keyboard and onBlur's check: the keyboard in a hidden
  // frame would look like the terminal side and be moved into the current frame
  giveBack();
  if (!restored) {
    restored = true;
    const w = parseFloat(load(SPLIT_KEY));
    if (isFinite(w)) setWidth(w);
    if (load(HIDDEN_KEY) === '1') setMapHidden(true);
  }
  const inTerm = keyboardInTerminal();     // before the frame that has the keyboard is hidden or removed
  // the wait ends when the current topic changes, or when the keyboard has left the terminal side
  if (wait && (store.cur !== wait.from || !inTerm)) wait = null;
  if (live.term.token !== token) {         // a new run of ttyd: the old frames' addresses are refused
    Array.from(frames.keys()).forEach(drop);
    token = live.term.token;
  }
  const open = live.terminal ? (live.open || []) : [];
  Array.from(frames.keys()).forEach(function (id) { if (open.indexOf(id) < 0) drop(id); });
  const cur = store.cur;
  let made = false;
  if (!frames.has(cur) && token && open.indexOf(cur) >= 0) {
    const f = makeFrame(cur);
    frames.set(cur, f);
    made = true;
    if (!inTerm && !first) guards.set(f, { back: document.activeElement, until: Date.now() + 5000 });
    else entered = { frame: f, at: Date.now() };       // this one keeps the keyboard when it connects
    first = false;
  }
  const f = showFrames();
  if (inTerm && document.activeElement !== (f || msg)) {
    if (!f) msg.focus({ preventScroll: true });
    else if (made) f.focus();              // it takes the keyboard itself once connected
    else enterFrame(f);
  }
}

function noFirst() { first = false; }

// the keyboard went to element t of the page, outside the pane: a frame that has to give the keyboard back
// gives it back there, not to where it was when the frame was made; and a frame loaded a moment ago to take
// the keyboard, if it has not connected yet, must give it back too when it does
function movedOut(t) {
  const pane = paneRef.current;
  if (!t || !t.closest || (pane && pane.contains(t))) return;
  guards.forEach(function (g) { g.back = t; });
  if (entered && frames.get(entered.frame.dataset.topic) === entered.frame && Date.now() - entered.at < ENTER_MS) {
    guards.set(entered.frame, { back: t, until: entered.at + ENTER_MS });
  }
  entered = null;
  if (t.closest('#nd')) dialogField = t;
}

function onFocusIn(e) { movedOut(e.target); }

// the page has the keyboard again after a frame had it: a press on something that takes no focus (plain text
// of the card) leaves it on the body, and no element is told
function onWindowFocus() {
  const a = document.activeElement;
  movedOut(a && a !== document.body ? a : stage());
}

// the keyboard to the first of these elements that takes it (a hidden or disabled one does not)
function focusFirst(els) {
  for (let i = 0; i < els.length; i++) {
    const el = els[i];
    if (!el || el === document.body || !document.contains(el)) continue;
    el.focus({ preventScroll: true });
    if (document.activeElement === el) return;
  }
}

// a frame that took the keyboard by itself when it connected gives it back: a new frame made while the
// keyboard was on the map; and any frame while the new-topic dialog is open (the dialog is modal: a frame
// made or loaded again just before it opened connects under it and would take what is typed into it)
function giveBack() {
  const a = document.activeElement, pane = paneRef.current;
  if (!a || a.tagName !== 'IFRAME' || !pane || !pane.contains(a)) return;
  const g = guards.get(a);
  guards.delete(a);
  if (store.newOpen) focusFirst([dialogField, document.getElementById('nd-name')]);
  else if (g && Date.now() <= g.until) focusFirst([g.back, stage()]);
}

function onBlur() {        // the keyboard went into a frame (or out of the window)
  setTimeout(giveBack, 0);
}

/* ---------- the divider: dragged, it sets the width of the terminal ---------- */
function resizing() { return document.body.classList.contains('is-resizing'); }

function splitDown(e) {
  if (e.button !== 0 || store.mapHidden || e.target !== e.currentTarget) return;
  e.preventDefault();
  e.currentTarget.setPointerCapture(e.pointerId);
  document.body.classList.add('is-resizing');
}

function splitMove(e) {
  if (resizing()) setWidth(e.clientX / window.innerWidth);
}

function endResize() {
  if (!resizing()) return;
  document.body.classList.remove('is-resizing');
  if (paneRef.current) save(SPLIT_KEY, String(paneRef.current.getBoundingClientRect().width / window.innerWidth));
}

export function TerminalPane() {
  useEffect(function () {
    document.addEventListener('keydown', noFirst, true);
    document.addEventListener('pointerdown', noFirst, true);
    document.addEventListener('focusin', onFocusIn, true);
    window.addEventListener('focus', onWindowFocus);
    window.addEventListener('blur', onBlur);
    return function () {
      document.removeEventListener('keydown', noFirst, true);
      document.removeEventListener('pointerdown', noFirst, true);
      document.removeEventListener('focusin', onFocusIn, true);
      window.removeEventListener('focus', onWindowFocus);
      window.removeEventListener('blur', onBlur);
    };
  }, []);
  useLayoutEffect(function () { bodyClasses(); sync(); });
  if (!store.embedded) return null;
  return html`<div className="term" id="term" ref=${paneRef}>
      <p className="term-msg" id="term-msg" tabIndex="-1" ref=${msgRef}></p>
      <div className="term-frames" ref=${boxRef}></div>
    </div>
    <div className="split" id="split" role="separator" aria-orientation="vertical" aria-controls="term"
        title="Drag to change the width of the terminal" onPointerDown=${splitDown} onPointerMove=${splitMove}
        onPointerUp=${endResize} onPointerCancel=${endResize} onLostPointerCapture=${endResize}>
      <button type="button" className="split-show" id="map-show" title="Show the map (Ctrl+Alt+Space in the terminal, or M)"
        onClick=${function () { setMapHidden(false); }}>Show map</button>
    </div>`;
}
