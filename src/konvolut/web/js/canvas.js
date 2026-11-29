// The map: topic points, the links of the current topic, arrow-key caps, dragging a point.
import { store } from './store.js';
import { R_K, MIN_MSGS, BADGE_R, NOTE_R, REPLY_R, REPLY_OUT, PULSE_GROW, LINE_H, HINT_H, HINT_W1, HINT_WN, HINT_MIN_R, MODE_CLS, MODE_LONG, ARROWS } from './constants.js';
import { el, toast } from './dom.js';
import { answerTime } from './dates.js';
import { fillLinkTargets, renderCardHead } from './card.js';
import { renderNotice } from './header.js';
import { refreshHistory } from './history.js';
import { renderTerm } from './term.js';
import { call, focusTopic } from './api.js';

const svg = document.getElementById('map');
const edgeLayer = document.getElementById('edges');
const nodeLayer = document.getElementById('nodes');
const hintLayer = document.getElementById('hints');

// colour by the family's place in the map's list of families (5 colours, repeating)
export function famClass(f) {
  const i = Object.keys((store.state && store.state.families) || {}).indexOf(f);
  return 'fam-' + (i < 0 ? 4 : i % 5);
}

function wrapLabel(s) {          // the same rule as layout.py: long names with a space go on two lines
  if (s.length <= 13 || s.indexOf(' ') < 0) return [s];
  const mid = s.length / 2;
  let best = -1, bestD = Infinity;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === ' ' && Math.abs(i - mid) < bestD) { bestD = Math.abs(i - mid); best = i; }
  }
  return [s.slice(0, best), s.slice(best + 1)];
}

/* ---------- rebuilt when state.json changed (new topic, moved point, links) ---------- */
export function build() {
  nodeLayer.textContent = '';
  store.byId = {};
  store.state.topics.forEach(function (t) {
    store.byId[t.id] = t;
    t.r = R_K * Math.sqrt(Math.max(MIN_MSGS, t.msg_count || 0));
    const g = el('g', { 'class': 'node ' + famClass(t.family), transform: 'translate(' + t.x + ',' + t.y + ')' }, nodeLayer);
    el('title', null, g).textContent = t.name;
    el('circle', { 'class': 'halo', r: (t.r + 13).toFixed(1) }, g);
    // the agent is working: a ring comes out from under the dot and grows to PULSE_GROW beyond its edge;
    // above the halo, below the current-topic ring, so it never hides that ring
    el('circle', { 'class': 'pulse', r: t.r.toFixed(1), style: '--pulse-scale: ' + ((t.r + PULSE_GROW) / t.r).toFixed(3) }, g);
    el('circle', { 'class': 'sel-ring', r: (t.r + 6).toFixed(1) }, g);
    el('circle', { 'class': 'back', r: t.r.toFixed(1) }, g);
    el('circle', { 'class': 'dot', r: t.r.toFixed(1) }, g);
    const a = Math.PI * 0.75;
    el('circle', { 'class': 'live', r: '4.5', cx: (Math.cos(a) * (t.r + 1)).toFixed(1), cy: (Math.sin(a) * (t.r + 1)).toFixed(1) }, g);
    // after "live", so it covers it; a little further out, so most of it lies off the circle
    el('circle', { 'class': 'reply', r: String(REPLY_R), cx: (Math.cos(a) * (t.r + REPLY_OUT)).toFixed(1), cy: (Math.sin(a) * (t.r + REPLY_OUT)).toFixed(1) }, g);
    const mx = t.r * 0.72, my = t.r * 0.72;
    el('rect', { 'class': 'mail', x: (mx - NOTE_R * 0.7).toFixed(1), y: (my - NOTE_R * 0.7).toFixed(1), width: (NOTE_R * 1.4).toFixed(1), height: (NOTE_R * 1.4).toFixed(1),
      transform: 'rotate(45 ' + mx.toFixed(1) + ' ' + my.toFixed(1) + ')' }, g);
    const badge = el('g', { 'class': 'badge', transform: 'translate(' + (t.r * 0.72).toFixed(1) + ',' + (-t.r * 0.72).toFixed(1) + ')' }, g);
    el('circle', { r: BADGE_R }, badge);
    t.badgeText = el('text', null, badge);
    t.badge = badge;
    const text = el('text', { 'class': 'label', y: (t.r + 17).toFixed(1) }, g);
    const lines = wrapLabel(t.label);
    lines.forEach(function (line, k) { el('tspan', { x: '0', dy: k ? String(LINE_H) : '0' }, text).textContent = line; });
    t.tag = el('text', { 'class': 'tag', y: (t.r + 17 + lines.length * LINE_H).toFixed(1) }, g);
    g.addEventListener('pointerdown', function (e) { startDrag(e, t); });
    t.g = g;
  });
  fillLinkTargets();
}

function edgePath(s, t) {
  const dx = t.x - s.x, dy = t.y - s.y, dist = Math.hypot(dx, dy) || 1;
  const nx = -dy / dist, ny = dx / dist, bend = Math.min(110, dist * 0.28);
  const cx = (s.x + t.x) / 2 + nx * bend, cy = (s.y + t.y) / 2 + ny * bend;
  const a = Math.atan2(cy - s.y, cx - s.x), b = Math.atan2(cy - t.y, cx - t.x);
  const tEnd = t.r + (t.id === store.cur ? 16 : 6);   // arrows into the current topic stop outside its halo
  const sx = s.x + Math.cos(a) * (s.r + 3), sy = s.y + Math.sin(a) * (s.r + 3);
  const ex = t.x + Math.cos(b) * tEnd, ey = t.y + Math.sin(b) * tEnd;
  return 'M' + sx.toFixed(1) + ',' + sy.toFixed(1) + ' Q' + cx.toFixed(1) + ',' + cy.toFixed(1) + ' ' + ex.toFixed(1) + ',' + ey.toFixed(1);
}

function renderHints(t) {        // a key cap at each neighbour: which arrow key leads there
  const byId = store.byId;
  hintLayer.textContent = '';
  const glyphs = {}, order = [];
  ARROWS.forEach(function (a) {
    const n = t.neighbours && t.neighbours[a[0]];
    if (!n || !byId[n]) return;
    if (!glyphs[n]) { glyphs[n] = ''; order.push(n); }
    glyphs[n] += a[1];
  });
  order.forEach(function (id) {
    const n = byId[id], k = glyphs[id].length;
    const w = HINT_W1 + HINT_WN * (k - 1);
    const off = Math.max(n.r, HINT_MIN_R) * 0.72;
    const cx = n.x - off - (w / 2 - HINT_W1 / 2), cy = n.y - off;
    const g = el('g', { 'class': 'hint', transform: 'translate(' + (cx - w / 2).toFixed(1) + ',' + (cy - HINT_H / 2).toFixed(1) + ')' }, hintLayer);
    el('title', null, g).textContent = (k > 1 ? 'Keys ' : 'Key ') + glyphs[id].split('').join(' ') + (k > 1 ? ' lead here: ' : ' leads here: ') + n.label;
    el('rect', { 'class': 'cap-shadow', x: '0', y: '1.6', width: w, height: HINT_H, rx: '5' }, g);
    el('rect', { 'class': 'cap', x: '0', y: '0', width: w, height: HINT_H, rx: '5' }, g);
    el('text', { x: (w / 2).toFixed(1), y: (HINT_H / 2).toFixed(1) }, g).textContent = glyphs[id];
    g.addEventListener('click', function () { focusTopic(id); });
  });
}

/* ---------- drawn on every change: current topic, its links, badges, session marks ---------- */
export function render() {
  const S = store.state, byId = store.byId, cur = store.cur, live = store.live;
  const t = byId[cur];
  if (!t) return;
  document.title = 'Konvolut: ' + t.label;
  edgeLayer.textContent = '';
  const related = {};
  related[cur] = true;
  (S.links || []).forEach(function (l) {
    const isOut = l.from === cur, isIn = l.to === cur;
    if ((!isOut && !isIn) || !byId[l.from] || !byId[l.to] || !MODE_CLS[l.mode]) return;
    related[l.from] = related[l.to] = true;
    const g = el('g', { 'class': 'edge ' + MODE_CLS[l.mode][0] + (isOut ? ' is-out' : ' is-in') }, edgeLayer);
    el('title', null, g).textContent = byId[l.from].label + ' → ' + byId[l.to].label + ': ' + MODE_LONG[l.mode];
    el('path', { 'class': 'edge-line', d: edgePath(byId[l.from], byId[l.to]) }, g);
  });
  const q = live.queue || [], open = live.open || [];
  S.topics.forEach(function (n) {
    n.g.classList.toggle('is-cur', n.id === cur);
    n.g.classList.toggle('is-live', open.indexOf(n.id) >= 0);
    n.g.classList.toggle('is-dim', !related[n.id]);
    const openDebts = n.open !== undefined ? n.open : (n.open_count || 0);
    n.badgeText.textContent = String(openDebts);
    n.badge.classList.toggle('is-zero', !openDebts);
    n.g.classList.toggle('has-mail', !!n.unread);
    n.g.classList.toggle('has-reply', !!n.replied);
    n.g.classList.toggle('is-working', !!n.working);
    const mt = n.g.querySelector('title'), at = n.replied ? answerTime(n.replied_at) : '';
    mt.textContent = n.name + ' (open debts: ' + openDebts + (n.unread ? ', unread notes: ' + n.unread : '') +
      (n.working ? ', the agent is working' : '') +
      (n.replied ? ', the agent answered' + (at ? ' ' + at : '') + ', not read yet' : '') + ')';
    n.tag.textContent = n.id === live.launching ? 'starting…' : (q.indexOf(n.id) >= 0 ? 'queued' : '');
  });
  renderHints(t);
  renderNotice();
  renderCardHead();
  refreshHistory();
  renderTerm();
}

/* ---------- dragging a point: saves its place, never switches the topic ---------- */
function svgPoint(e) {
  const p = svg.createSVGPoint();
  p.x = e.clientX; p.y = e.clientY;
  return p.matrixTransform(svg.getScreenCTM().inverse());
}

function startDrag(e, t) {
  if (e.button !== 0) return;
  const p0 = svgPoint(e);
  store.dragging = { t: t, sx: e.clientX, sy: e.clientY, dx: t.x - p0.x, dy: t.y - p0.y, x0: t.x, y0: t.y, moved: false, id: e.pointerId };
  t.g.setPointerCapture(e.pointerId);
  e.preventDefault();
}

function endDrag(e) {
  const d = store.dragging;
  if (!d || e.pointerId !== d.id) return;
  store.dragging = null;
  d.t.g.classList.remove('is-drag');
  if (!d.moved) { if (e.type === 'pointerup' && !store.spaceDown) focusTopic(d.t.id); return; }
  if (e.type !== 'pointerup') {               // cancelled: back to where it was
    d.t.x = d.x0; d.t.y = d.y0;
    d.t.g.setAttribute('transform', 'translate(' + d.t.x + ',' + d.t.y + ')');
    render();
    return;
  }
  call('/api/topic/place', { id: d.t.id, x: d.t.x, y: d.t.y }).then(function (res) {
    if (res.ok) toast('Position of “' + d.t.label + '” saved');
  });
}

svg.addEventListener('pointermove', function (e) {
  const d = store.dragging;
  if (!d || e.pointerId !== d.id) return;
  if (!d.moved && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 5) return;
  d.moved = true;
  const t = d.t, p = svgPoint(e), S = store.state;
  t.x = Math.round(Math.min(Math.max(p.x + d.dx, 24), S.canvas.width - 24));
  t.y = Math.round(Math.min(Math.max(p.y + d.dy, 24), S.canvas.height - 48));
  t.g.classList.add('is-drag');
  t.g.setAttribute('transform', 'translate(' + t.x + ',' + t.y + ')');
  render();
});
svg.addEventListener('pointerup', endDrag);
svg.addEventListener('pointercancel', endDrag);
