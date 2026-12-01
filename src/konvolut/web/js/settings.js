// Konvolut's settings on the page: the look of the terminal in the map window, kept by the server for every map
// (settings.py, POST /api/settings) and shown in the settings panel (components/SettingsPanel.js).
//
//  - the state answer brings the settings ("settings"); a map server older than this page has none, and the
//    header then draws no gear. The palettes come from web/terminal-themes.json, fetched once.
//  - an edit in the panel shows at once (the store), goes to the terminal frames at once and is saved one at a
//    time (look.js, makeSaver): a save on its way holds back a newer edit, which is sent after it (only the
//    latest), and a poll answer that may have read the file before the latest edit or save never replaces the
//    page's settings. Between two map windows the last save wins.
//  - the terminals get the look (look.js, lookOf) whenever it changes, by an edit here or in another map's window
//    (the poll brings it), and each frame again whenever its terminal says it has (re)connected (TerminalPane.js)
import { store, setState } from './store.js';
import { lookOf, makeSaver } from './look.js';
import { toast } from './components/Toast.js';
import { lookToFrames } from './components/TerminalPane.js';

let themesAsked = false;
let shown = '';           // the look the frames were last sent, as JSON

function send(terminal) {
  return fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ terminal: terminal }) })
    .then(function (r) { return r.json(); })
    .then(function (res) {
      if (!res.ok) { toast(res.message || 'The settings were not saved.'); return null; }
      return res.settings;
    })
    .catch(function () { toast('The map server is not responding: the settings were not saved'); return null; });
}

const saver = makeSaver(send, function (s) { take(s); });

function loadThemes() {
  if (themesAsked) return;
  themesAsked = true;
  fetch('/terminal-themes.json', { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (t) { setState({ themes: t }); pushLook(); })
    .catch(function () { themesAsked = false; });     // asked again with the next poll
}

function take(s) {
  if (JSON.stringify(s) !== JSON.stringify(store.settings)) setState({ settings: s });
  pushLook();
}

// the current look to every terminal frame and to the pane under them, when it changed
function pushLook() {
  const look = currentLook();
  if (!look) return;
  const json = JSON.stringify(look);
  if (json === shown) return;
  shown = json;
  const b = document.body.style;
  if (look.theme) { b.setProperty('--term-bg', look.theme.background); b.setProperty('--term-fg', look.theme.foreground); }
  lookToFrames(look);
}

// the look the terminals should have now; null while it is not known (no settings, the palettes not loaded)
export function currentLook() {
  return store.settings && store.themes ? lookOf(store.settings, store.themes) : null;
}

// a poll's mark, taken when it is sent (api.js)
export function settingsMark() { return saver.mark(); }

// the settings of a poll answer sent at `mark`; none from an older server
export function settingsFromServer(s, mark) {
  if (!s || typeof s !== 'object' || !s.terminal || !s.defaults) return;
  loadThemes();
  if (!store.settings) { take(s); return; }       // the first answer: nothing was edited before it
  if (saver.fresh(mark)) take(s);
}

// an edit in the panel: `patch` changes some keys of the terminal's settings (a key set to null goes back to its
// default), null clears them all (Reset)
export function editTerminal(patch) {
  const terminal = patch ? Object.assign({}, store.settings.terminal, patch) : {};
  Object.keys(terminal).forEach(function (k) { if (terminal[k] === null) delete terminal[k]; });
  setState({ settings: Object.assign({}, store.settings, { terminal: terminal }) });
  pushLook();
  saver.edit(terminal);
}

/* ---------- the panel shows or not ---------- */

let back = null;          // the element that had the keyboard when the panel opened

// The panel takes the place of the map and the card; they stay drawn at their size, out of reach (inert). Set on
// the elements now, not after the render: the focus that follows needs them (Preact draws the same afterwards).
function markDom() {
  const open = store.settingsOpen, side = document.getElementById('side');
  const main = document.getElementById('main'), panel = document.getElementById('settings');
  if (side) side.classList.toggle('is-settings', open);
  if (main) { main.inert = open; if (open) main.setAttribute('aria-hidden', 'true'); else main.removeAttribute('aria-hidden'); }
  if (panel) panel.inert = !open;
}

export function openSettings() {
  if (store.settingsOpen || !store.settings) return;
  const a = document.activeElement;
  back = a && a !== document.body ? a : null;
  setState({ settingsOpen: true });
  markDom();
  const panel = document.getElementById('settings');
  const first = panel && (panel.querySelector('input:checked') || panel.querySelector('button, input'));
  if (first) first.focus({ preventScroll: true });
}

// restore: give the keyboard back to where it was when the panel opened (else the map); not when the caller
// moves it itself (focusMap)
export function closeSettings(restore) {
  if (!store.settingsOpen) return;
  const panel = document.getElementById('settings'), a = document.activeElement;
  const inPanel = !!panel && !!a && panel.contains(a);
  setState({ settingsOpen: false });
  markDom();
  if (!restore) return;
  const to = back && back.isConnected && !(panel && panel.contains(back)) ? back : null;
  back = null;
  if (to) to.focus({ preventScroll: true });
  if ((!to || document.activeElement !== to) && (inPanel || to)) {
    const s = document.getElementById(store.cardFull ? 'card' : 'stage');
    if (s) s.focus({ preventScroll: true });
  }
}

export function toggleSettings() {
  if (store.settingsOpen) closeSettings(true); else openSettings();
}
