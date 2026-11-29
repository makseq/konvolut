// Which part of the canvas is shown.
//
// Automatic view: everything if it fits at MIN_SCALE, otherwise a window around the current topic.
// Once the owner zooms (wheel) or moves the map (a press on an empty spot dragged, or Space + drag, which
// also starts on a point) the view is manual: it stays where it was put and only moves as little as needed
// to show a new current topic, until "Reset view", a double click on an empty spot or the 0 key.
import { store } from './store.js';
import { MIN_SCALE, MAX_SCALE } from './constants.js';

const svg = document.getElementById('map');
const resetBtn = document.getElementById('view-reset');
const ZOOM_MAX = 3, VIEW_KEY = 'konvolut.view';
let view = null, viewAnim = null;
let manual = null;         // {s: screen px per canvas unit, x, y: canvas point in the middle of the map}
let saveTimer = null;

function targetView() {
  const S = store.state;
  const W = svg.clientWidth || 1, H = svg.clientHeight || 1, cw = S.canvas.width, ch = S.canvas.height;
  const s = Math.min(MAX_SCALE, Math.max(MIN_SCALE, Math.min(W / cw, H / ch)));
  const vw = W / s, vh = H / s, t = store.byId[store.cur] || { x: cw / 2, y: ch / 2 };
  const x0 = vw >= cw ? (cw - vw) / 2 : Math.min(Math.max(t.x - vw / 2, 0), cw - vw);
  const y0 = vh >= ch ? (ch - vh) / 2 : Math.min(Math.max(t.y - vh / 2, 0), ch - vh);
  return [x0, y0, vw, vh];
}

function manualView() {
  const vw = (svg.clientWidth || 1) / manual.s, vh = (svg.clientHeight || 1) / manual.s;
  return [manual.x - vw / 2, manual.y - vh / 2, vw, vh];
}

function viewNow() {       // the view as it is on screen now (also in the middle of an animation)
  return { s: (svg.clientWidth || 1) / view[2], x: view[0] + view[2] / 2, y: view[1] + view[3] / 2 };
}

function zoomLimits() {    // from the whole canvas with a margin up to ZOOM_MAX, never excluding the automatic scale
  const S = store.state;
  const fit = Math.min((svg.clientWidth || 1) / S.canvas.width, (svg.clientHeight || 1) / S.canvas.height);
  const auto = Math.min(MAX_SCALE, Math.max(MIN_SCALE, fit));
  return [Math.min(fit * 0.9, auto), Math.max(ZOOM_MAX, auto)];
}

function setManual(m) {    // the middle of the map stays on the canvas, so the map can't be lost
  const S = store.state;
  m.x = Math.min(Math.max(m.x, 0), S.canvas.width);
  m.y = Math.min(Math.max(m.y, 0), S.canvas.height);
  manual = m;
  resetBtn.hidden = false;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(function () { try { localStorage.setItem(VIEW_KEY, JSON.stringify(manual)); } catch (e) {} }, 300);
}

export function resetView() {
  if (!manual) return;
  manual = null;
  resetBtn.hidden = true;
  clearTimeout(saveTimer);
  try { localStorage.removeItem(VIEW_KEY); } catch (e) {}
  layoutView(true);
}

// the view the owner left before reloading the page; only before the first view is set
export function restoreSavedView() {
  if (view) return;
  const S = store.state;
  let m = null;
  try { m = JSON.parse(localStorage.getItem(VIEW_KEY)); } catch (e) {}
  const ok = function (n) { return typeof n === 'number' && isFinite(n); };
  if (!m || !ok(m.s) || !ok(m.x) || !ok(m.y) || m.s <= 0) return;
  if (m.x < 0 || m.y < 0 || m.x > S.canvas.width || m.y > S.canvas.height) return;
  const lim = zoomLimits();
  setManual({ s: Math.min(Math.max(m.s, lim[0]), lim[1]), x: m.x, y: m.y });
}

function followCur() {     // manual view: if the current topic is not fully seen, move the least needed, zoom unchanged
  const t = store.byId[store.cur];
  if (!manual || !t || !t.g) return;
  const v = manualView(), b = t.g.getBBox(), pad = 24 / manual.s;
  let x0 = t.x + b.x, x1 = x0 + b.width, y0 = t.y + b.y, y1 = y0 + b.height;
  if (x0 >= v[0] && x1 <= v[0] + v[2] && y0 >= v[1] && y1 <= v[1] + v[3]) return;
  x0 -= pad; x1 += pad; y0 -= pad; y1 += pad;
  const dx = x1 - x0 > v[2] ? t.x - manual.x : Math.min(0, x0 - v[0]) + Math.max(0, x1 - v[0] - v[2]);
  const dy = y1 - y0 > v[3] ? t.y - manual.y : Math.min(0, y0 - v[1]) + Math.max(0, y1 - v[1] - v[3]);
  setManual({ s: manual.s, x: manual.x + dx, y: manual.y + dy });
}

function setView(v) { view = v; svg.setAttribute('viewBox', v.map(function (n) { return n.toFixed(1); }).join(' ')); }

export function layoutView(animate, follow) {   // follow: the current topic has just changed
  if (!store.state) return;
  if (follow) followCur();
  const to = manual ? manualView() : targetView();
  cancelAnimationFrame(viewAnim);
  viewAnim = 0;                              // 0 only while no slide is under way
  if (!view || !animate || matchMedia('(prefers-reduced-motion: reduce)').matches) { setView(to); return; }
  const from = view.slice(), t0 = performance.now();
  (function step(now) {
    // a frame's time can be a little earlier than t0: without the 0 floor the first frame steps backwards
    const k = Math.max(0, Math.min(1, (now - t0) / 220)), e = k * (2 - k);
    setView(from.map(function (f, i) { return f + (to[i] - f) * e; }));
    viewAnim = k < 1 ? requestAnimationFrame(step) : 0;
  })(t0);
}

// the map's size also changes without a window resize (the message bar above it comes and goes);
// a slide under way (switching topics) goes on to the new size instead of jumping to its end
new ResizeObserver(function () { layoutView(!!viewAnim); }).observe(svg);
resetBtn.addEventListener('click', resetView);

/* ---------- wheel: zoom around the cursor; drag from an empty spot, or Space + drag from anywhere: move the map ---------- */
const stage = document.getElementById('stage');
let overMap = false, panning = null, panned = false;
let downOnTopic = [false, false];          // were the last two presses on a point or an arrow key cap
const HOLD_PX = 4;                         // a press on an empty spot moves the map only after this many px: a click stays a click

// Space belongs to the map: the pointer is over it, or a move of the map is going on
export function spaceForMap() {
  return overMap || panning || store.spaceDown;
}

export function setSpace(on) {
  store.spaceDown = on;
  svg.classList.toggle('is-space', on);
}

function endPan(e) {
  if (!panning || (e && e.pointerId !== panning.id)) return;
  panning = null;
  svg.classList.remove('is-pan');
}

stage.addEventListener('pointerover', function () { overMap = true; });
stage.addEventListener('pointerleave', function () { overMap = false; });
stage.addEventListener('wheel', function (e) {
  e.preventDefault();                        // neither the page scrolls nor the browser zooms
  if (!store.state || !view) return;
  const dy = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
  if (!dy) return;
  // a pinch on the touchpad comes as Ctrl + small steps: more sensitive; a wheel notch is about 100
  const f = e.ctrlKey ? Math.exp(-Math.max(-30, Math.min(30, dy)) * 0.01) : Math.exp(-Math.max(-150, Math.min(150, dy)) * 0.002);
  // several notches in a row add up: each one starts from where the previous one is going
  const m = manual && viewAnim ? { s: manual.s, x: manual.x, y: manual.y } : viewNow();
  const lim = zoomLimits(), r = svg.getBoundingClientRect();
  const s2 = Math.min(Math.max(m.s * f, Math.min(lim[0], m.s)), Math.max(lim[1], m.s));
  if (Math.abs(s2 - m.s) < 1e-9) return;
  const px = e.clientX - r.left - r.width / 2, py = e.clientY - r.top - r.height / 2;   // cursor from the middle, screen px
  setManual({ s: s2, x: m.x + px / m.s - px / s2, y: m.y + py / m.s - py / s2 });
  layoutView(Math.abs(dy) >= 40);            // a wheel notch glides, the small touchpad steps follow at once
}, { passive: false });

svg.addEventListener('pointerdown', function (e) {
  panned = false;
  const onTopic = !!e.target.closest('.node, .hint');
  downOnTopic = [downOnTopic[1], onTopic];
  if (e.button !== 0 || !view || store.dragging || store.newOpen || store.histOpen) return;
  if (onTopic && !store.spaceDown) return;   // a point keeps its press: dragged, or opened by a click
  if (store.spaceDown) {
    e.preventDefault();
    e.stopPropagation();                     // capture phase: the point under the cursor never sees it
  }
  // without Space the map waits for a real move, so a click and a double click on an empty spot stay what they
  // are (and the click still takes the focus out of a card field, so the keys work on the map again)
  panning = { id: e.pointerId, x: e.clientX, y: e.clientY, wait: !store.spaceDown };
  svg.setPointerCapture(e.pointerId);
  if (!panning.wait) svg.classList.add('is-pan');
}, true);
svg.addEventListener('pointermove', function (e) {
  if (!panning || e.pointerId !== panning.id) return;
  if (panning.wait) {
    if (Math.hypot(e.clientX - panning.x, e.clientY - panning.y) < HOLD_PX) return;
    panning.wait = false;                    // from now on the map follows the cursor from where it was pressed
    svg.classList.add('is-pan');
  }
  const ddx = e.clientX - panning.x, ddy = e.clientY - panning.y;
  if (!ddx && !ddy) return;
  panning.x = e.clientX; panning.y = e.clientY;
  panned = true;
  const m = viewNow();
  m.x -= ddx / m.s; m.y -= ddy / m.s;
  setManual(m);
  layoutView(false);
});
svg.addEventListener('pointerup', endPan);
svg.addEventListener('pointercancel', endPan);
svg.addEventListener('lostpointercapture', endPan);
svg.addEventListener('click', function (e) {          // no topic switch from a click while Space is held or after a pan
  if (store.spaceDown || panned) { e.stopPropagation(); e.preventDefault(); }
}, true);
svg.addEventListener('dblclick', function (e) {
  // both clicks on empty space: a double click on a point that slid away after the first click is not one
  if (store.spaceDown || panned || downOnTopic[0] || downOnTopic[1] || e.target.closest('.node, .hint')) return;
  resetView();
});
window.addEventListener('blur', function () { setSpace(false); endPan(); });
