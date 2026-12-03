// The terminal in the map window: the current topic's session on the left of the map, in a frame
// served by ttyd (another port, so another origin: the page never sees the keys typed inside it;
// the terminal's own keys go through tmux and the server). One frame per topic, made when the topic is
// current and has a session; frames stay loaded, hidden under the current one, so switching is instant.
// With a kitty terminal nothing of this is drawn and the page is the map alone.
//
// Above the frames, a tab per open session, in the order the sessions were opened (the server's "open"), the
// current topic's underlined. A press on a tab makes its topic current and gives the keyboard to its terminal,
// as a click on its dot does (pickTopic). Ctrl+Tab, Ctrl+Shift+Tab and Ctrl+Alt+<n> switch tabs wherever the
// keyboard is: keys.js catches them on the page, the script added to the terminal page (ttyd_page.js) inside a
// frame, which tells the page by a message; Ctrl+F (the search) comes the same way. Neither the bar nor its tabs
// ever take the keyboard: a press anywhere on the bar leaves it where it was, except that a press on a tab then
// moves it into that tab's terminal (see switchTab and pickTopic).
//
// The terminals' look (settings.js): every frame is sent it when it changes, and a frame again whenever its
// terminal says it has connected ({konvolut: 'terminal-ready'}, after ttyd has set its own start options), so a
// frame made, loaded again or reconnected ends with the owner's look. The pane under the frames takes the theme's
// background (--term-bg, style.css).
//
// The keyboard: the page can focus a frame but not the terminal inside it, and the browser takes the
// focus away from that terminal whenever the keyboard leaves its frame. A terminal page takes the
// keyboard by itself when it connects, so a frame the keyboard has to go into is loaded again (tmux keeps
// the screen, nothing is lost). One rule decides whether a frame that took the keyboard may keep it:
// `outside` is the element of the page that has the keyboard (null while the terminal side has it), and
// a frame whose page is loading or has just loaded gives the keyboard back to `outside` when there is
// one. What the page cannot see is a press of the mouse inside a frame: a frame that takes the keyboard
// when it is not connecting was pressed into, and keeps it.
//
// The frames and the re-renders: a frame that is moved in the page, made anew or given its address again
// reloads (its terminal connects again and the keyboard is lost), and the page re-renders on every poll.
// So Preact draws only the fixed parts (the pane, its tabs, its line of text, an empty box for the frames,
// the divider) and never a frame: sync() makes, shows, hides and removes the frames inside that box, which
// Preact draws without children and so never looks into. sync() runs after every render and changes
// nothing while what it reads stays the same: the current topic, the open sessions, the token, where the
// keyboard is, and the wait for a new topic's frame.
import { html, useEffect, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { focusTopic } from '../api.js';
import { currentLook, closeSettings } from '../settings.js';
import { colorClass } from './MapCanvas.js';
import { openSearch } from './SearchDialog.js';

// the key of the hidden side keeps its old name, so a choice saved before the button was renamed still holds
const SPLIT_KEY = 'konvolut.split', HIDDEN_KEY = 'konvolut.mapHidden';
const paneRef = { current: null }, msgRef = { current: null }, boxRef = { current: null }, tabsRef = { current: null };
const frames = new Map();   // topic id -> its frame (a Map: a topic may be called "constructor")
let token = null;           // the access token the frames were made with
let restored = false;       // the saved width and hidden side were applied (with the first embedded state)
const loads = new Map();    // frame -> {at, loaded}: its page started loading at `at` and told it had loaded at
                            // `loaded` (0: not yet); its terminal takes the keyboard by itself when it connects
const LOAD_MAX = 10000;     // a page that has not loaded after this long is not waited for any more
const LOAD_GRACE = 1500;    // a terminal connects well within this after its page has loaded
let outside = null;         // the element of the page (outside the pane) that has the keyboard; null: the terminal
                            // side has it, or nothing was pressed since the page loaded (the first frame keeps it)
let wait = null;            // {from}: a topic was created from the terminal and `from` is still current; the
                            // keyboard waits on the pane's text and no frame shows (the old topic's frame,
                            // loaded again to take the keyboard, would keep it while hidden)
let seen = [];              // an older server lists the open sessions by name: the order this page first saw them in
let tabShown = null;        // the current topic and the tabs when the bar last brought the current tab into view

function load(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
function save(key, value) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch (e) {}
}

// the element of the page that takes the keyboard when no other one has it: the map, or the card while the
// card takes the map's place (a hidden map cannot take it; neither can the map or the card while the settings
// panel takes their place: whatever focuses them closes the panel first)
function stage() { return document.getElementById(store.cardFull ? 'card' : 'stage'); }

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

function loading(f) { loads.set(f, { at: Date.now(), loaded: 0 }); }

// the frame's terminal has not connected yet, or only just: it is about to take the keyboard by itself
function connecting(f) {
  const l = loads.get(f), now = Date.now();
  if (l && (l.loaded ? now - l.loaded < LOAD_GRACE : now - l.at < LOAD_MAX)) return true;
  loads.delete(f);
  return false;
}

function enterFrame(f) {
  outside = null;             // the keyboard goes into the terminal on purpose
  loading(f);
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
  outside = null;             // the keyboard goes to the terminal side on purpose (also onto its text)
  wait = null;
  const f = showFrames();
  if (f) enterFrame(f); else msgRef.current.focus({ preventScroll: true });
}

// after topic `id` was created from the terminal: the keyboard waits on the pane's text until the current
// topic changes (to the new one); then it follows the current topic as usual, into its frame once it is there
export function awaitTerminal(id) {
  if (!store.embedded || !msgRef.current) return;
  if (id === store.cur) { focusTerminal(); return; }    // the server's answer making it current came first
  outside = null;
  wait = { from: store.cur };
  showFrames();
  msgRef.current.focus({ preventScroll: true });
}

export function focusMap() {
  if (!store.embedded || !msgRef.current) return;
  wait = null;
  showFrames();
  closeSettings(false);
  if (store.sideHidden) setSideHidden(false);
  const s = stage();
  if (s) { outside = s; s.focus({ preventScroll: true }); }
}

// the body's classes follow the store (the stylesheet lays out the pane, the divider and the map side by them)
function bodyClasses() {
  const b = document.body.classList;
  b.toggle('is-embedded', store.embedded);
  b.toggle('is-side-hidden', store.embedded && store.sideHidden);
}

// "Hide" (or M): Konvolut, that is the header, the map and the card, gives the whole window to the terminal
function setSideHidden(hide) {
  save(HIDDEN_KEY, hide ? '1' : null);
  setState({ sideHidden: hide });
  bodyClasses();                           // now, not after the render: the focus below needs the new layout
  if (hide) focusTerminal();               // the keys must not act on a map nobody sees
}

export function toggleSide() { if (store.embedded) setSideHidden(!store.sideHidden); }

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
  f.addEventListener('load', function () { const l = loads.get(f); if (l) l.loaded = Date.now(); });
  loading(f);
  f.src = frameUrl(id);
  boxRef.current.appendChild(f);
  return f;
}

function drop(id) {
  loads.delete(frames.get(id));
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
    if (load(HIDDEN_KEY) === '1') setSideHidden(true);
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
    frames.set(cur, makeFrame(cur));
    made = true;
  }
  const f = showFrames();
  if (inTerm && document.activeElement !== (f || msg)) {
    outside = null;                        // on the terminal side the keyboard follows the current topic
    if (!f) msg.focus({ preventScroll: true });
    else if (made) f.focus();              // it takes the keyboard itself once connected
    else enterFrame(f);
  }
}

// the keyboard went to element t of the page, outside the pane
function movedOut(t) {
  const pane = paneRef.current;
  if (!t || !t.closest || (pane && pane.contains(t))) return;
  outside = t;
}

function onFocusIn(e) { movedOut(e.target); }

// a key or a press on the page side: the page has the keyboard, in the element that has the focus, or on the
// map when none has (nothing was focused since the page loaded, or Esc left a field: no event tells of that)
function onPageInput(e) {
  const pane = paneRef.current, t = e.target;
  if (keyboardInTerminal() || (pane && t && t.nodeType === 1 && pane.contains(t))) return;
  const a = document.activeElement;
  outside = a && a !== document.body ? a : stage();
}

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

// A frame has the keyboard: may it keep it? Not while the new-topic dialog or the search is open (they are modal: a
// frame made or loaded again just before one opened connects under it and would take what is typed into it).
// Not when it took the keyboard by itself, on connecting, while an element of the page had it: it goes back
// there. A frame that is not connecting was pressed into by the owner and keeps it.
function giveBack() {
  const a = document.activeElement, pane = paneRef.current;
  if (!a || a.tagName !== 'IFRAME' || !pane || !pane.contains(a)) return;
  if (store.newOpen || store.searchOpen) {
    const box = store.newOpen ? '#nd' : '#sd', field = store.newOpen ? 'nd-name' : 'sd-q';
    focusFirst([outside && outside.closest(box) ? outside : null, document.getElementById(field)]);
    return;
  }
  if (!connecting(a)) { outside = null; return; }
  if (!outside) return;       // the terminal side has the keyboard; sync() moves it into the current topic's frame
  loads.delete(a);            // it has connected
  focusFirst([outside, stage()]);
  if (document.activeElement === a) outside = null;   // nothing on the page took it (the map is hidden)
}

function onBlur() {        // the keyboard went into a frame (or out of the window)
  setTimeout(giveBack, 0);
}

/* ---------- the tabs of the open sessions ---------- */

// the topics whose sessions are open, in the order their sessions were opened. An older server sorts them by
// name ("open_in_order" missing): then each keeps the place it had when this page first saw it, new ones last
export function tabIds() {
  const live = store.live, open = live && live.terminal ? (live.open || []) : [];
  let ids = open;
  if (live && !live.open_in_order) {
    seen = seen.filter(function (id) { return open.indexOf(id) >= 0; })
      .concat(open.filter(function (id) { return seen.indexOf(id) < 0; }));
    ids = seen;
  }
  return ids.filter(function (id) { return !!store.byId[id]; });
}

// Ctrl+Tab, Ctrl+Shift+Tab ({step: 1 or -1}, round at the ends) and Ctrl+Alt+<n> ({index: n}, nothing when there
// is no such tab): the topic becomes current as with an arrow key, and the keyboard stays on its side, on the page
// or in the terminal (sync() then moves it into the new topic's frame)
export function switchTab(move) {
  const ids = tabIds();
  if (!ids.length || store.pending > 2) return;      // a key held down: do not pile up requests
  const at = ids.indexOf(store.cur);
  const i = move.index ? move.index - 1
    : at < 0 ? (move.step > 0 ? 0 : ids.length - 1) : (at + move.step + ids.length) % ids.length;
  if (i < ids.length && ids[i] !== store.cur) focusTopic(ids[i]);
}

// a press on a tab, or a click on a dot of the map (or on a key cap beside one): its topic becomes current and the
// keyboard goes into its terminal. A tab takes no focus (the bar cancels the press, Tabs below), and a press on
// the map has given the keyboard to the map (pressOnMap): it is moved from where it is as Ctrl+Alt+Space moves it,
// unless it is in this topic's frame already. Nothing while the new-topic form is open (a press on a dot held
// while N opened it ends under the form): the form is modal, keeps the keyboard and is about the current topic
export function pickTopic(id) {
  if (store.newOpen) return;
  focusTopic(id);
  if (!(keyboardInTerminal() && document.activeElement === frames.get(id))) focusTerminal();
}

/* ---------- the terminals' look ---------- */

function frameOrigin() {
  return location.protocol + '//' + location.hostname + ':' + store.live.term.port;
}

function sendLook(f, look) {
  // a frame whose page is still loading has another origin for a moment: the browser drops the message, and
  // the frame asks once its terminal has connected
  if (look && f.contentWindow) f.contentWindow.postMessage({ konvolut: 'terminal-options', options: look }, frameOrigin());
}

export function lookToFrames(look) {
  if (store.embedded && store.live) frames.forEach(function (f) { sendLook(f, look); });
}

function frameOf(win) {
  let found = null;
  frames.forEach(function (f) { if (f.contentWindow === win) found = f; });
  return found;
}

// A message of a terminal frame (ttyd_page.js), taken only from one of the frames, in the shapes they send. Its
// terminal has connected: it is sent the look. A tab chord or Ctrl+F (the search): taken only from the frame that
// shows, and not while the new-topic form is open (the form is modal).
function onMessage(e) {
  const d = e.data;
  if (!d || typeof d !== 'object') return;
  if (d.konvolut === 'terminal-ready') {
    const from = frameOf(e.source);
    if (from) sendLook(from, currentLook());
    return;
  }
  const f = wait ? null : frames.get(store.cur);
  if (!f || e.source !== f.contentWindow || store.newOpen) return;
  if (d.konvolut === 'search') { openSearch(); return; }
  if (d.konvolut !== 'tab') return;
  if (d.step === 1 || d.step === -1) switchTab({ step: d.step });
  else if (Number.isInteger(d.index) && d.index >= 1 && d.index <= 9) switchTab({ index: d.index });
}

// the bar has no scrollbar: the mouse wheel moves it sideways when the tabs do not fit
function wheelTabs(e) {
  const bar = e.currentTarget;
  if (bar.scrollWidth <= bar.clientWidth || Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
  e.preventDefault();
  bar.scrollLeft += e.deltaY;
}

// the current topic's tab in view when it or the tabs changed (not on every render: a bar moved by hand stays),
// with the bar's padding (style.css, .term-tabs) beside it, so the first and the last tab show whole
const TAB_AIR = 6;
function showCurrentTab(ids) {
  const bar = tabsRef.current, key = store.cur + ' ' + ids.join(' ');
  if (!bar || key === tabShown) return;
  tabShown = key;
  const a = bar.querySelector('.term-tab.is-current');
  if (!a) return;
  const l = a.offsetLeft - TAB_AIR, r = a.offsetLeft + a.offsetWidth + TAB_AIR;
  if (l < bar.scrollLeft) bar.scrollLeft = l;
  else if (r > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = r - bar.clientWidth;
}

const TAB_KEYS = '\nCtrl+Tab, Ctrl+Shift+Tab: the next, the previous tab (in the map\'s own window: an ordinary ' +
  'browser window keeps Ctrl+Tab for itself)';

// A press anywhere on the bar is cancelled before the browser moves the focus: on a tab, beside the tabs or on
// the bar's padding, the keyboard stays in the terminal or the element of the page that had it (the browser would
// move it to the page's body, where the map's keys act and typed letters reach no terminal). The bar is out of
// the Tab order too: Chrome lets Tab stop at a box that scrolls and holds nothing focusable, as the bar does when
// its tabs do not fit.
function Tabs(props) {
  return html`<div className="term-tabs" role="group" aria-label="Open sessions" tabIndex="-1" ref=${tabsRef}
      onWheel=${wheelTabs} onMouseDown=${function (e) { e.preventDefault(); }}>
    ${props.ids.map(function (id, i) {
      const t = store.byId[id], cur = id === store.cur;
      return html`<button type="button" key=${id} className=${'term-tab ' + colorClass(t) + (cur ? ' is-current' : '')}
          tabIndex="-1" aria-current=${cur ? 'true' : null}
          title=${t.name + (i < 9 ? ' (Ctrl+Alt+' + (i + 1) + ')' : '') + TAB_KEYS}
          onClick=${function () { pickTopic(id); }}>
        <span className="term-tab-dot"></span><span className="term-tab-name">${t.label}</span>
      </button>`;
    })}
  </div>`;
}

/* ---------- the divider: dragged, it sets the width of the terminal ---------- */
function resizing() { return document.body.classList.contains('is-resizing'); }

function splitDown(e) {
  if (e.button !== 0 || store.sideHidden || e.target !== e.currentTarget) return;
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
    document.addEventListener('keydown', onPageInput, true);
    document.addEventListener('pointerdown', onPageInput, true);
    document.addEventListener('focusin', onFocusIn, true);
    window.addEventListener('focus', onWindowFocus);
    window.addEventListener('blur', onBlur);
    window.addEventListener('message', onMessage);
    return function () {
      document.removeEventListener('keydown', onPageInput, true);
      document.removeEventListener('pointerdown', onPageInput, true);
      document.removeEventListener('focusin', onFocusIn, true);
      window.removeEventListener('focus', onWindowFocus);
      window.removeEventListener('blur', onBlur);
      window.removeEventListener('message', onMessage);
    };
  }, []);
  const ids = store.embedded ? tabIds() : [];
  useLayoutEffect(function () { bodyClasses(); sync(); showCurrentTab(ids); });
  if (!store.embedded) return null;
  return html`<div className="term" id="term" ref=${paneRef}>
      <${Tabs} ids=${ids} />
      <div className="term-body">
        <p className="term-msg" id="term-msg" tabIndex="-1" ref=${msgRef}></p>
        <div className="term-frames" ref=${boxRef}></div>
      </div>
    </div>
    <div className="split" id="split" role="separator" aria-orientation="vertical" aria-controls="term"
        title="Drag to change the width of the terminal" onPointerDown=${splitDown} onPointerMove=${splitMove}
        onPointerUp=${endResize} onPointerCancel=${endResize} onLostPointerCapture=${endResize}>
      <button type="button" className="split-show" id="side-show" title="Show Konvolut again: the map and the card (Ctrl+Alt+Space in the terminal, or M)"
        onClick=${function () { setSideHidden(false); }}>Show Konvolut</button>
    </div>`;
}
