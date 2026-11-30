// Keyboard. Letter and digit shortcuts match the physical key (event.code), so they work in any layout.
// installKeys() is called once by App and returns the function that removes the handlers.
// Keys typed inside a terminal frame never reach the page: those go through tmux and the server.
// A control of the card that handles a key itself keeps it from the handler here: the tab strip cancels
// the arrows it uses (Left, Right, Home, End), the Conversation tab stops the arrows that scroll it, and the
// choosers of the link form keep every key while their list is open (Choosers.js).
import { store, setState } from './store.js';
import { resetView } from './view.js';
import { moveTo, moveFromTerminal } from './api.js';
import { toast } from './components/Toast.js';
import { setSpace, spaceForMap } from './components/MapCanvas.js';
import { openNew, closeNew, submitNew } from './components/NewTopicDialog.js';
import { embedded, keyboardInTerminal, focusTerminal, focusMap, toggleSide } from './components/TerminalPane.js';

const DIRS = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };

function isShift(e) { return e.code === 'ShiftLeft' || e.code === 'ShiftRight'; }
// the arrow-key caps at the neighbours show while Shift is held (the map keeps drawing them)
function showHints(on) { if (store.hints !== on) setState({ hints: on }); }

function inField(e) {
  return !!e && (e.tagName === 'INPUT' || e.tagName === 'TEXTAREA' || e.tagName === 'SELECT' || e.isContentEditable);
}

function onKeyDown(e) {
  if (store.newOpen) {
    if (e.key === 'Escape') { e.preventDefault(); closeNew(); }
    else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submitNew(); }
    return;
  }
  const ctrlAlt = e.ctrlKey && e.altKey && !e.metaKey && !e.shiftKey;
  if (keyboardInTerminal()) {
    // the terminal side has the keyboard but the topic has no session to type into: the terminal's keys still work
    if (ctrlAlt && e.code === 'Space') { e.preventDefault(); focusMap(); }
    else if (ctrlAlt && e.code === 'KeyN') { e.preventDefault(); openNew(); }
    else if (ctrlAlt && DIRS[e.key]) { e.preventDefault(); moveFromTerminal(DIRS[e.key]); }
    return;
  }
  if (ctrlAlt && e.code === 'Space' && embedded()) { e.preventDefault(); focusTerminal(); return; }
  if (e.defaultPrevented) return;          // a control of the page has handled the key already
  if (inField(e.target)) {                 // typing: arrows and letters belong to the field
    if (e.key === 'Escape') e.target.blur();
    return;
  }
  if (e.metaKey || e.altKey || e.ctrlKey) { showHints(false); return; }   // a window-manager chord, not a look at the caps
  if (isShift(e)) { showHints(true); return; }
  if (e.code === 'Space' || e.key === ' ') {
    // over the map Space only moves it: no scrolling, no press on a focused button; elsewhere it works as usual
    if (spaceForMap()) { e.preventDefault(); if (!store.spaceDown) setSpace(true); }
    return;
  }
  if ((e.code === 'Digit0' || e.key === '0') && !e.shiftKey) { e.preventDefault(); resetView(); return; }
  if (e.code === 'KeyN' && !e.shiftKey) { e.preventDefault(); openNew(); return; }
  if (e.code === 'KeyM' && !e.shiftKey && embedded()) { e.preventDefault(); toggleSide(); return; }
  const dir = DIRS[e.key];
  if (!dir || !store.live) return;         // with Shift too: Shift shows the caps of these keys
  e.preventDefault();
  const t = store.byId[store.cur];
  const next = t && t.neighbours && t.neighbours[dir];
  if (!next) { toast('No topic in that direction'); return; }
  if (store.pending > 2) return;           // key held down: do not pile up requests
  moveTo(next, dir);
}

function onKeyUp(e) {
  if ((e.code === 'Space' || e.key === ' ') && store.spaceDown) { e.preventDefault(); setSpace(false); }
  if (isShift(e)) showHints(false);
}

// a Shift released in another window or tab never comes back as a keyup here
function hideHints() { showHints(false); }

export function installKeys() {
  document.addEventListener('keydown', onKeyDown);
  document.addEventListener('keyup', onKeyUp);
  window.addEventListener('blur', hideHints);
  document.addEventListener('visibilitychange', hideHints);
  return function () {
    document.removeEventListener('keydown', onKeyDown);
    document.removeEventListener('keyup', onKeyUp);
    window.removeEventListener('blur', hideHints);
    document.removeEventListener('visibilitychange', hideHints);
  };
}
