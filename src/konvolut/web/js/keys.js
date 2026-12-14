// Keyboard. Letter and digit shortcuts match the physical key (event.code), so they work in any layout.
// installKeys() is called once by App and returns the function that removes the handlers.
// Keys typed inside a terminal frame never reach the page: those go through tmux and the server, except the
// tab keys (Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+Alt+<digit>) and Ctrl+F, which the terminal page sends to the page as
// a message (ttyd_page.js, TerminalPane.js). Here only the new-topic form's keys come before them, wherever the
// keyboard is.
// Ctrl+F opens the search (SearchDialog.js) wherever the keyboard is on the page, in a field and while the
// settings panel shows too; it is taken in the capture phase, before any control of the page can keep it. Not
// while the new-topic form is open, nor before the page has the server's state: the browser keeps it then. While
// the search is open the page's other keys do nothing; Esc closes it, and Tab and Shift+Tab stay inside it. While the
// dialog that deletes a topic is open, Esc closes it (not while it deletes), Tab and Shift+Tab stay inside it and the
// page's own keys do nothing.
// A control of the card that handles a key itself keeps it from the handler here: the tab strip cancels
// the arrows it uses (Left, Right, Home, End), the Conversation tab stops the arrows that scroll it, and the
// choosers of the link form keep every key while their list is open (Choosers.js).
// While the settings panel takes the place of the map and the card, the map's keys do nothing, except N (a new
// topic) and M (hide Konvolut); Esc closes the panel. Its radio buttons keep their arrows.
import { store, setState } from './store.js';
import { resetView } from './view.js';
import { moveTo, moveFromTerminal } from './api.js';
import { toast } from './components/Toast.js';
import { setSpace, spaceForMap } from './components/MapCanvas.js';
import { openNew, closeNew, submitNew } from './components/NewTopicDialog.js';
import { openSearch, closeSearch, tabInside } from './components/SearchDialog.js';
import { closeDelete } from './components/DeleteDialog.js';
import { embedded, keyboardInTerminal, focusTerminal, focusMap, toggleSide, switchTab } from './components/TerminalPane.js';
import { closeSettings } from './settings.js';

const DIRS = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };

function isShift(e) { return e.code === 'ShiftLeft' || e.code === 'ShiftRight'; }
// the arrow-key caps at the neighbours show while Shift is held (the map keeps drawing them)
function showHints(on) { if (store.hints !== on) setState({ hints: on }); }

// the tabs above the terminal: Ctrl+Tab and Ctrl+Shift+Tab the next and the previous one ({step}), Ctrl+Alt+1..9
// the one at that place ({index}); ttyd_page.js knows the same keys
function tabMove(e) {
  if (e.metaKey) return null;
  if (e.key === 'Tab' && e.ctrlKey && !e.altKey) return { step: e.shiftKey ? -1 : 1 };
  if (e.ctrlKey && e.altKey && !e.shiftKey && /^Digit[1-9]$/.test(e.code)) return { index: Number(e.code.slice(5)) };
  return null;
}

function inField(e) {
  return !!e && (e.tagName === 'INPUT' || e.tagName === 'TEXTAREA' || e.tagName === 'SELECT' || e.isContentEditable);
}

// a field that letters are typed into (a radio button or a checkbox takes none)
function typing(e) {
  return inField(e) && !(e.tagName === 'INPUT' && (e.type === 'radio' || e.type === 'checkbox'));
}

function settingsKey(e) {
  const plain = !e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey;
  if (e.key === 'Escape') { e.preventDefault(); closeSettings(true); }
  else if (!plain || typing(e.target)) return;
  else if (e.code === 'KeyN') { e.preventDefault(); openNew(); }
  else if (e.code === 'KeyM' && embedded()) { e.preventDefault(); toggleSide(); }
}

// Ctrl+F without Alt, Shift or Meta, by the physical key
function onSearchKey(e) {
  if (e.code !== 'KeyF' || !e.ctrlKey || e.altKey || e.shiftKey || e.metaKey) return;
  if (openSearch()) { e.preventDefault(); e.stopPropagation(); }
}

function onKeyDown(e) {
  if (store.searchOpen) {                  // its own keys are the dialog's (SearchDialog.js)
    if (e.key === 'Escape') { e.preventDefault(); closeSearch(); }
    else if (e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) tabInside(e);
    return;
  }
  if (store.delOpen) {                     // the dialog that deletes a topic: Esc closes it, Tab stays inside it
    if (e.key === 'Escape') { e.preventDefault(); closeDelete(); }
    else if (e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) tabInside(e, document.getElementById('dd-form'));
    return;
  }
  if (store.newOpen) {
    if (e.key === 'Escape') { e.preventDefault(); closeNew(); }
    else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submitNew(); }
    return;
  }
  const tab = embedded() ? tabMove(e) : null;
  if (tab) { e.preventDefault(); switchTab(tab); return; }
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
  if (store.settingsOpen) { settingsKey(e); return; }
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
  document.addEventListener('keydown', onSearchKey, true);
  document.addEventListener('keydown', onKeyDown);
  document.addEventListener('keyup', onKeyUp);
  window.addEventListener('blur', hideHints);
  document.addEventListener('visibilitychange', hideHints);
  return function () {
    document.removeEventListener('keydown', onSearchKey, true);
    document.removeEventListener('keydown', onKeyDown);
    document.removeEventListener('keyup', onKeyUp);
    window.removeEventListener('blur', hideHints);
    document.removeEventListener('visibilitychange', hideHints);
  };
}
