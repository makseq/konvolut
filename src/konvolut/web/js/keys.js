// Keyboard. Letter and digit shortcuts match the physical key (event.code), so they work in any layout.
import { store } from './store.js';
import { inField, toast } from './dom.js';
import { layoutView, resetView, setSpace, spaceForMap } from './view.js';
import { render } from './canvas.js';
import { loadCard } from './card.js';
import { closeHistory } from './history.js';
import { openNew, closeNew } from './new-topic.js';
import { post } from './api.js';

const DIRS = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };
const svg = document.getElementById('map');

function isShift(e) { return e.code === 'ShiftLeft' || e.code === 'ShiftRight'; }
// the arrow-key caps at the neighbours show while Shift is held (render() keeps drawing them)
function showHints(on) { svg.classList.toggle('show-hints', on); }

document.addEventListener('keydown', function (e) {
  if (store.newOpen) {
    if (e.key === 'Escape') { e.preventDefault(); closeNew(); }
    else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); document.getElementById('nd-form').requestSubmit(); }
    return;
  }
  if (store.histOpen) {
    // while the panel is open the arrows scroll it and never switch topics
    if (e.key === 'Escape') { e.preventDefault(); closeHistory(); }
    return;
  }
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
  const dir = DIRS[e.key];
  if (!dir || !store.state) return;       // with Shift too: Shift shows the caps of these keys
  e.preventDefault();
  const t = store.byId[store.cur];
  const next = t && t.neighbours && t.neighbours[dir];
  if (!next) { toast('No topic in that direction'); return; }
  if (store.pending > 2) return;      // key held down: do not pile up requests
  store.cur = next;
  render();
  layoutView(true, true);
  loadCard();
  post('/api/move', { dir: dir, source: 'canvas' });
});

document.addEventListener('keyup', function (e) {
  if ((e.code === 'Space' || e.key === ' ') && store.spaceDown) { e.preventDefault(); setSpace(false); }
  if (isShift(e)) showHints(false);
});
// a Shift released in another window or tab never comes back as a keyup here
window.addEventListener('blur', function () { showHints(false); });
document.addEventListener('visibilitychange', function () { showHints(false); });
