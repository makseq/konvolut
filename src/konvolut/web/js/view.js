// Which part of the canvas is shown.
//
// Automatic view: everything if it fits at MIN_SCALE, otherwise a window around the current topic.
// Once the owner zooms (wheel) or moves the map (a press on an empty spot dragged, or Space + drag, which
// also starts on a point) the view is manual: it stays where it was put and only moves as little as needed
// to show a new current topic, until "Reset view", a double click on an empty spot or the 0 key.
//
// This module only does the maths and the animation. The map component attaches the SVG through
// attachView(): its size, its place on screen, the box of a drawn topic, and where the viewBox goes
// (set directly on the element, frame by frame, without a re-render).
import { store, setState } from './store.js';
import { MIN_SCALE, MAX_SCALE } from './constants.js';

const ZOOM_MAX = 3, VIEW_KEY = 'konvolut.view';
let view = null, viewAnim = null;
let manual = null;         // {s: screen px per canvas unit, x, y: canvas point in the middle of the map}
let saveTimer = null;
let host = null;           // {size() -> [w, h], rect() -> DOMRect, bbox(id) -> box or null, setViewBox(text)}
let asked = null;          // a layout asked for by askView, done after the next render
let held = false;          // the current topic changed while the map was hidden: followed once it shows

export function attachView(h) { host = h; }

function size() { return host ? host.size() : [1, 1]; }

function targetView() {
  const S = store.live, wh = size();
  const W = wh[0], H = wh[1], cw = S.canvas.width, ch = S.canvas.height;
  const s = Math.min(MAX_SCALE, Math.max(MIN_SCALE, Math.min(W / cw, H / ch)));
  const vw = W / s, vh = H / s, t = store.byId[store.cur] || { x: cw / 2, y: ch / 2 };
  const x0 = vw >= cw ? (cw - vw) / 2 : Math.min(Math.max(t.x - vw / 2, 0), cw - vw);
  const y0 = vh >= ch ? (ch - vh) / 2 : Math.min(Math.max(t.y - vh / 2, 0), ch - vh);
  return [x0, y0, vw, vh];
}

function manualView() {
  const wh = size(), vw = wh[0] / manual.s, vh = wh[1] / manual.s;
  return [manual.x - vw / 2, manual.y - vh / 2, vw, vh];
}

function viewNow() {       // the view as it is on screen now (also in the middle of an animation)
  return { s: size()[0] / view[2], x: view[0] + view[2] / 2, y: view[1] + view[3] / 2 };
}

function zoomLimits() {    // from the whole canvas with a margin up to ZOOM_MAX, never excluding the automatic scale
  const S = store.live, wh = size();
  const fit = Math.min(wh[0] / S.canvas.width, wh[1] / S.canvas.height);
  const auto = Math.min(MAX_SCALE, Math.max(MIN_SCALE, fit));
  return [Math.min(fit * 0.9, auto), Math.max(ZOOM_MAX, auto)];
}

function setManual(m) {    // the middle of the map stays on the canvas, so the map can't be lost
  const S = store.live;
  m.x = Math.min(Math.max(m.x, 0), S.canvas.width);
  m.y = Math.min(Math.max(m.y, 0), S.canvas.height);
  manual = m;
  if (!store.manualView) setState({ manualView: true });
  clearTimeout(saveTimer);
  saveTimer = setTimeout(function () { try { localStorage.setItem(VIEW_KEY, JSON.stringify(manual)); } catch (e) {} }, 300);
}

export function resetView() {
  if (!manual) return;
  manual = null;
  setState({ manualView: false });
  clearTimeout(saveTimer);
  try { localStorage.removeItem(VIEW_KEY); } catch (e) {}
  layoutView(true);
}

// the view the owner left before reloading the page; only before the first view is set
function restoreSavedView() {
  if (view) return;
  const S = store.live;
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
  const b = manual && t && host ? host.bbox(t.id) : null;
  if (!b) return;
  const v = manualView(), pad = 24 / manual.s;
  let x0 = t.x + b.x, x1 = x0 + b.width, y0 = t.y + b.y, y1 = y0 + b.height;
  if (x0 >= v[0] && x1 <= v[0] + v[2] && y0 >= v[1] && y1 <= v[1] + v[3]) return;
  x0 -= pad; x1 += pad; y0 -= pad; y1 += pad;
  const dx = x1 - x0 > v[2] ? t.x - manual.x : Math.min(0, x0 - v[0]) + Math.max(0, x1 - v[0] - v[2]);
  const dy = y1 - y0 > v[3] ? t.y - manual.y : Math.min(0, y0 - v[1]) + Math.max(0, y1 - v[1] - v[3]);
  setManual({ s: manual.s, x: manual.x + dx, y: manual.y + dy });
}

function setView(v) {
  view = v;
  if (host) host.setViewBox(v.map(function (n) { return n.toFixed(1); }).join(' '));
}

export function layoutView(animate, follow) {   // follow: the current topic has just changed
  if (!store.live) return;
  // While the card takes the map's place the map has no size: its view (a manual one too) stays as it was,
  // and a topic chosen meanwhile is followed when the map shows again (Card.js asks for a layout then).
  if (store.cardFull) { held = held || !!follow; return; }
  if (follow || held) { held = false; followCur(); }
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

// A layout that needs the new state drawn first (a new current topic is followed by the box of its drawn
// point; a rebuilt map has new points): done by flushView() right after the next render. Several asks
// before one render act as the calls did one after another: the last one says whether it slides, and
// following the current topic or restoring the saved view, once asked, is done.
export function askView(animate, follow, restore) {
  asked = asked ? { animate: animate, follow: asked.follow || follow, restore: asked.restore || restore }
    : { animate: animate, follow: follow, restore: restore };
  setState({});
}

export function flushView() {
  if (!asked) return;
  const a = asked;
  asked = null;
  if (a.restore) restoreSavedView();       // the view the owner left before reloading the page
  layoutView(a.animate, a.follow);
}

export function hasView() { return !!view; }
export function sliding() { return !!viewAnim; }

// wheel: zoom around the cursor
export function wheelZoom(e) {
  if (!store.live || !view) return;
  const dy = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
  if (!dy) return;
  // a pinch on the touchpad comes as Ctrl + small steps: more sensitive; a wheel notch is about 100
  const f = e.ctrlKey ? Math.exp(-Math.max(-30, Math.min(30, dy)) * 0.01) : Math.exp(-Math.max(-150, Math.min(150, dy)) * 0.002);
  // several notches in a row add up: each one starts from where the previous one is going
  const m = manual && viewAnim ? { s: manual.s, x: manual.x, y: manual.y } : viewNow();
  const lim = zoomLimits(), r = host.rect();
  const s2 = Math.min(Math.max(m.s * f, Math.min(lim[0], m.s)), Math.max(lim[1], m.s));
  if (Math.abs(s2 - m.s) < 1e-9) return;
  const px = e.clientX - r.left - r.width / 2, py = e.clientY - r.top - r.height / 2;   // cursor from the middle, screen px
  setManual({ s: s2, x: m.x + px / m.s - px / s2, y: m.y + py / m.s - py / s2 });
  layoutView(Math.abs(dy) >= 40);            // a wheel notch glides, the small touchpad steps follow at once
}

// the mouse moved the map by (ddx, ddy) screen px
export function panBy(ddx, ddy) {
  const m = viewNow();
  m.x -= ddx / m.s; m.y -= ddy / m.s;
  setManual(m);
  layoutView(false);
}
