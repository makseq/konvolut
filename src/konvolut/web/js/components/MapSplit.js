// The bar between the map and the card: dragged up or down, it shares the height of the map side between
// them. The rows of .main are laid out by the stylesheet with two custom properties as their shares
// (--map-fr, --card-fr); the bar only sets those on .main, so the card taking the map's place
// (.is-card-full, one row) works as before and the share is back when the map shows again. The map follows
// its own size (its ResizeObserver, MapCanvas.js); while the bar is dragged, a view zoomed or moved by hand
// also keeps the current topic in sight (view.js moves it the least needed). The share is remembered by the
// browser; it is kept between limits that leave the map MAP_MIN and the card CARD_MIN when there is room for
// both, worked out again whenever the height of .main changes, so a share chosen in a tall window never hides
// the card in a short one (the share chosen stays saved and comes back in a tall window).
import { html, useLayoutEffect, useRef } from '../lib.js';
import { store } from '../store.js';
import { layoutView } from '../view.js';

const KEY = 'konvolut.mapSplit';
const MAP_MIN = 140;        // the least height of the map's row in style.css
const CARD_MIN = 96;        // the card's title and its tab strip
let chosen = null;          // the share of the map the owner chose (0..1), null: the stylesheet's own

function load() { try { return parseFloat(localStorage.getItem(KEY)); } catch (e) { return NaN; } }
function save(value) { try { localStorage.setItem(KEY, String(value)); } catch (e) {} }

// the map's share of the height `avail` (that of .main less the bar), within the limits
function within(share, avail) {
  const lo = MAP_MIN / avail, hi = (avail - CARD_MIN) / avail;
  return Math.min(1, hi < lo ? lo : Math.min(hi, Math.max(lo, share)));
}

// the chosen share, within the limits of the height .main has now; nothing while the bar is not shown (the
// card takes the map's place) or nothing was chosen
function apply(bar) {
  const main = bar && bar.parentElement;
  if (chosen === null || !main || !bar.offsetHeight) return;
  const avail = main.clientHeight - bar.offsetHeight;
  if (avail <= 0) return;
  const s = within(chosen, avail);
  main.style.setProperty('--map-fr', (s * 100).toFixed(3) + 'fr');
  main.style.setProperty('--card-fr', ((1 - s) * 100).toFixed(3) + 'fr');
}

let drag = null;            // {id, dy}: the pointer that drags the bar, and where on the bar it was pressed

function down(e) {
  if (e.button !== 0 || e.target !== e.currentTarget) return;
  e.preventDefault();
  drag = { id: e.pointerId, dy: e.clientY - e.currentTarget.getBoundingClientRect().top };
  e.currentTarget.setPointerCapture(e.pointerId);
  document.body.classList.add('is-resizing-map');
}

function move(e) {
  if (!drag || e.pointerId !== drag.id) return;
  const bar = e.currentTarget, r = bar.parentElement.getBoundingClientRect();
  const avail = r.height - bar.offsetHeight;
  if (avail <= 0) return;
  chosen = within((e.clientY - drag.dy - r.top) / avail, avail);
  apply(bar);
  layoutView(false, true);    // the map's new size is read at once: the layout is done for it
}

function end() {
  if (!drag) return;
  drag = null;
  document.body.classList.remove('is-resizing-map');
  if (chosen !== null) save(chosen);
}

export function MapSplit() {
  const ref = useRef(null);
  useLayoutEffect(function () {
    const saved = load();
    if (saved >= 0 && saved <= 1) chosen = saved;
    const bar = ref.current, ro = new ResizeObserver(function () { apply(bar); });
    ro.observe(bar.parentElement);
    return function () { ro.disconnect(); };
  }, []);
  // the map shows again: the window may have changed its height meanwhile
  useLayoutEffect(function () { apply(ref.current); }, [store.cardFull]);
  return html`<div className="msplit" id="msplit" role="separator" aria-orientation="horizontal" aria-controls="stage"
    title="Drag to change the heights of the map and the card" ref=${ref}
    onPointerDown=${down} onPointerMove=${move} onPointerUp=${end} onPointerCancel=${end}
    onLostPointerCapture=${end}></div>`;
}
