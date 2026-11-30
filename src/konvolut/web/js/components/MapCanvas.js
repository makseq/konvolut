// The map: topic points, the links of the current topic, arrow-key caps; dragging a point, and the
// mouse side of zoom and pan (the maths is in view.js, which sets the SVG viewBox directly).
import { html, useState, useRef, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { MARK_GAP, BADGE_R, BADGE_AT, REPLY_R, REPLY_AT, ASK_R, ASK_AT, SPIN_AT, SPIN_AT_CUR, GRID, LABEL_Y, LINE_H, HINT_H, HINT_W1, HINT_WN, HINT_LINE, HINT_DROP, MODE_CLS, MODE_LONG, ARROWS, FAMILY_COLORS } from '../constants.js';
import { answerTime } from '../dates.js';
import { attachView, flushView, layoutView, resetView, wheelZoom, panBy, hasView, sliding } from '../view.js';
import { call, focusTopic } from '../api.js';
import { icon } from '../icons.js';
import { spinRing, waveRings } from '../marks.js';
import { toast } from './Toast.js';
import { Legend } from './Legend.js';
import { pressOnMap } from './TerminalPane.js';

// A topic's colour, as the class of style.css that gives it: the colour the owner chose for the topic (its number
// in the palette, "color", null for none), else its family's, by the family's place in the map's list of families
// (the first FAMILY_COLORS of the palette, repeating; an unknown family gets the last of them). t is a topic of the
// map or an entry of a card's link lists: both carry "family" and "color". Everything coloured by topic uses it.
export function colorClass(t) {
  if (t.color != null) return 'col-' + t.color;
  const i = Object.keys((store.live && store.live.families) || {}).indexOf(t.family);
  return 'col-' + (i < 0 ? FAMILY_COLORS - 1 : i % FAMILY_COLORS);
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

/* ---------- the links of the current topic: straight runs and a diagonal, with rounded corners ---------- */
// A link leaves its source at the side that faces the target and enters the target at the side that faces the
// source: left or right when the two are further apart across than up or down, else top or bottom (a line under a
// dot passes behind its label, which keeps its outline). It runs straight out, crosses the whole difference the
// other way in one 45-degree diagonal and runs straight in; the two runs are equal, so the diagonal sits in the
// middle. Without room for two runs of MIN_RUN and that diagonal, the runs keep MIN_RUN and the middle part takes
// the slope it needs; without room even for that (dots very close), a straight line joins the two circles. The
// line starts LINE_OFF outside an ordinary source and at the edge of the current topic's halo (r + 13), which hides
// what lies under it; the arrow's tip stops 6 beyond an ordinary target and outside the halo of the current topic,
// or from below under its label, where there is room. A line beside the centre line starts and stops where it
// really meets those circles, so its arrow's tip lies on them too. Dots are not avoided: another dot may lie on
// the way.
// When two topics link to each other, both lines take one way, each PAIR to its own right: side by side, 2 * PAIR
// apart, and they do not swap places when the current topic changes. Links that meet a dot at the same side (the
// current topic often has several there) do not meet in one point: they lie SPREAD apart along that side (a pair
// counts as one, 2 * PAIR wide), in the order of the dots at their other ends, so they do not cross at the dot. The
// spread stays within the dot: its outermost lines lie at most the circle's radius from the centre line, the
// selection ring's (r + 6) at the current topic. With more links than fit, the spacing and the pairs' width shrink
// together, so every arrow still points at its dot; their arrowheads (8 wide) then overlap.
const LINE_OFF = 3, MIN_RUN = 16, PAIR = 4, SPREAD = 10, CORNER_R = 6;
// The arrowhead is ARROW_L long and 8 wide; the line ends ARROW_SINK before the tip, inside the arrowhead, so its
// width never blunts the point, and the marker's reference point is that end (refX = ARROW_L - ARROW_SINK).
const ARROW_L = 10, ARROW_SINK = 6;

// How far from a dot's centre an arrow into it stops; below: it comes from below. Into the current topic it
// stops outside the halo, and from below under the label, whose bold letters would hide the arrowhead.
function stopAt(t, below) {
  if (t.id !== store.cur) return t.r + 6;
  return below ? t.r + LABEL_Y + (wrapLabel(t.label).length - 1) * LINE_H + 8 : t.r + 16;
}

// How far from a dot's centre a line out of it starts (see above)
function startAt(s) {
  return s.id === store.cur ? s.r + 13 : s.r + LINE_OFF;
}

// How far from the centre line the links at one side of a dot may lie
function sideRoom(t) {
  return t.id === store.cur ? t.r + 6 : t.r;
}

// "along" is the axis of the runs (x when the dots are further apart across), "side" the other one; g is the
// direction along it from s to t
function axes(s, t) {
  const dx = t.x - s.x, dy = t.y - s.y, across = Math.abs(dx) >= Math.abs(dy);
  return { across: across, da: across ? dx : dy, db: across ? dy : dx, g: Math.sign(across ? dx : dy) };
}

// The way from s to t as points, from the level of s's centre to the level of t's, at the line's places os and ot
// along their sides; its ends are cut back to the dots once a pair's line has moved to its side (edgePath). The
// corners are measured from the arrow stops of both dots, whichever way the line goes, so the two lines of a pair
// share them. null: one dot on the other.
function edgeRoute(s, t, os, ot) {
  const x = axes(s, t), g = x.g, ms = stopAt(s, !x.across && g > 0), mt = stopAt(t, !x.across && g < 0);
  if (!x.da && !x.db) return null;
  const at = function (a, b) { return x.across ? [s.x + a, s.y + b] : [s.x + b, s.y + a]; };
  const room = Math.abs(x.da) - ms - mt, v = Math.abs(x.db + ot - os);   // along the runs, between the arrow stops
  const run = room - v >= 2 * MIN_RUN ? (room - v) / 2 : (room >= 2 * MIN_RUN ? MIN_RUN : 0);
  if (run) return [at(0, os), at(g * (ms + run), os), at(x.da - g * (mt + run), x.db + ot), at(x.da, x.db + ot)];
  // straight, along the line between the two places (so both lines of a pair lie on it before they move apart)
  return [at(0, os), at(x.da, x.db + ot)];
}

// Where the line from a towards b first meets the boundary round dot t: a circle of radius m or, flat, the level m
// below its centre (under the current topic's label); null when it does not meet it ahead of a.
function meet(a, b, t, m, flat) {
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]), ux = (b[0] - a[0]) / l, uy = (b[1] - a[1]) / l;
  const wx = a[0] - t.x, wy = a[1] - t.y, p = wx * ux + wy * uy;
  const k = flat ? (t.y + m - a[1]) / uy : -p - Math.sqrt(p * p - wx * wx - wy * wy + m * m);
  return k >= 0 ? [a[0] + ux * k, a[1] + uy * k] : null;
}

// The same way moved d to its right; the corners move along so that every part stays parallel to its original.
function shiftRight(pts, d) {
  const n = [];
  for (let i = 1; i < pts.length; i++) {
    const ux = pts[i][0] - pts[i - 1][0], uy = pts[i][1] - pts[i - 1][1], l = Math.hypot(ux, uy);
    n.push([-uy / l, ux / l]);
  }
  return pts.map(function (p, i) {
    const a = n[Math.max(i - 1, 0)], b = n[Math.min(i, n.length - 1)], k = d / (1 + a[0] * b[0] + a[1] * b[1]);
    return [p[0] + (a[0] + b[0]) * k, p[1] + (a[1] + b[1]) * k];
  });
}

// The drawn line of a link, or null; h: how far it lies to its own right, as one of a pair (0 for a link alone).
function edgePath(s, t, os, ot, h) {
  let pts = edgeRoute(s, t, os, ot);
  if (!pts) return null;
  pts = pts.filter(function (p, i) { return !i || Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) > 0.01; });
  if (h) pts = shiftRight(pts, h);
  // Its ends are cut back to where it meets the dots: the start on the source's circle, the arrow's tip on the
  // target's. A dot below the current topic and up against its label leaves no room for the tip under the label:
  // the arrow then stops outside the halo, as from the other sides, and passes behind the label. With the tip still
  // not beyond the start (the other dot almost touching the current topic's halo), no line.
  const x = axes(s, t), flat = !x.across && x.g < 0 && t.id === store.cur, n = pts.length, a = pts[n - 2], b = pts[n - 1];
  const start = meet(pts[1], pts[0], s, startAt(s));
  if (!start) return null;
  pts[0] = start;
  const f = pts[n - 2];
  const beyond = function (p) { return !!p && (p[0] - f[0]) * (b[0] - a[0]) + (p[1] - f[1]) * (b[1] - a[1]) > 0; };
  let tip = meet(a, b, t, stopAt(t, flat), flat);
  if (flat && !beyond(tip)) tip = meet(a, b, t, stopAt(t, false), false);
  if (!beyond(tip)) return null;
  const le = Math.hypot(tip[0] - f[0], tip[1] - f[1]), u = [(tip[0] - f[0]) / le, (tip[1] - f[1]) / le];
  // Close dots leave the straight line between them shorter than its arrowhead (a run is longer): the line then
  // starts ARROW_L before the tip, so the arrowhead is whole and points at its dot, and its base lies under the
  // source dot or the current topic's halo, which are painted over the links.
  if (le < ARROW_L) pts[n - 2] = [tip[0] - u[0] * ARROW_L, tip[1] - u[1] * ARROW_L];
  pts[n - 1] = [tip[0] - u[0] * ARROW_SINK, tip[1] - u[1] * ARROW_SINK];
  const xy = function (p) { return p[0].toFixed(1) + ',' + p[1].toFixed(1); };
  let d = 'M' + xy(pts[0]);
  for (let i = 1; i < pts.length - 1; i++) {
    // a corner: an arc of radius CORNER_R, smaller where a part is short (it takes at most a third of either part)
    const a = pts[i - 1], p = pts[i], b = pts[i + 1];
    const la = Math.hypot(p[0] - a[0], p[1] - a[1]), lb = Math.hypot(b[0] - p[0], b[1] - p[1]);
    const u = [(p[0] - a[0]) / la, (p[1] - a[1]) / la], w = [(b[0] - p[0]) / lb, (b[1] - p[1]) / lb];
    const half = Math.tan(Math.acos(Math.max(-1, Math.min(1, u[0] * w[0] + u[1] * w[1]))) / 2);
    const c = Math.min(CORNER_R * half, la / 3, lb / 3);
    if (c < 0.05) { d += ' L' + xy(p); continue; }
    d += ' L' + xy([p[0] - u[0] * c, p[1] - u[1] * c]) + ' A' + (c / half).toFixed(1) + ',' + (c / half).toFixed(1) +
      ' 0 0 ' + (u[0] * w[1] - u[1] * w[0] > 0 ? 1 : 0) + ' ' + xy([p[0] + w[0] * c, p[1] + w[1] * c]);
  }
  return d + ' L' + xy(pts[pts.length - 1]);
}

// The drawn links' paths, in their order (null: no room for the line). The links between the same two dots (one,
// or a pair) take one place at each dot; the places at one side of a dot are spread over that side.
function edgePaths(links, byId) {
  const ways = Object.create(null), sides = Object.create(null), fit = Object.create(null);
  links.forEach(function (l) {
    const s = byId[l.from], t = byId[l.to], key = l.from < l.to ? l.from + ' ' + l.to : l.to + ' ' + l.from;
    if (ways[key]) { ways[key].n++; return; }
    const x = axes(s, t), w = ways[key] = { n: 1, at: Object.create(null), fit: 1 };
    [[s, t, x.g], [t, s, -x.g]].forEach(function (e) {
      const side = e[0].id + ' ' + (x.across ? 'x' : 'y') + e[2];
      (sides[side] = sides[side] || []).push({ w: w, dot: e[0].id, other: e[1], key: x.across ? e[1].y : e[1].x });
    });
  });
  // How much a side's spread shrinks to stay within its dot (1: not at all). A pair's two lines are side by side
  // all the way, so a pair takes the narrower width of its two ends.
  Object.keys(sides).forEach(function (k) {
    const list = sides[k];
    let span = (list.length - 1) * SPREAD;
    list.forEach(function (p) { span += (p.w.n - 1) * 2 * PAIR; });
    fit[k] = span > 0 ? Math.min(1, 2 * sideRoom(byId[list[0].dot]) / span) : 1;
    list.forEach(function (p) { p.w.fit = Math.min(p.w.fit, fit[k]); });
  });
  Object.keys(sides).forEach(function (k) {
    const list = sides[k].sort(function (p, q) { return p.key - q.key || (p.other.id < q.other.id ? -1 : 1); });
    const gap = SPREAD * fit[k];
    let c = 0;                    // from one end of the side: a pair is 2 * PAIR wide, then SPREAD, both shrunk to fit
    list.forEach(function (p) { const h = (p.w.n - 1) * PAIR * p.w.fit; p.w.at[p.dot] = c + h; c += 2 * h + gap; });
    list.forEach(function (p) { p.w.at[p.dot] -= (c - gap) / 2; });
  });
  return links.map(function (l) {
    const w = ways[l.from < l.to ? l.from + ' ' + l.to : l.to + ' ' + l.from];
    return edgePath(byId[l.from], byId[l.to], w.at[l.from], w.at[l.to], w.n > 1 ? PAIR * w.fit : 0);
  });
}

/* ---------- the pointer over the map (one map per page) ---------- */
let overMap = false, panning = null, panned = false;
let downOnTopic = [false, false];          // were the last two presses on a point or an arrow key cap
const HOLD_PX = 4;                         // a press on an empty spot moves the map only after this many px: a click stays a click
const nodeEls = new Map(), nodeRefs = new Map();   // topic id -> its drawn <g> (followCur needs its box)

function nodeRef(id) {
  let f = nodeRefs.get(id);
  if (!f) {
    f = function (el) { if (el) nodeEls.set(id, el); else nodeEls.delete(id); };
    nodeRefs.set(id, f);
  }
  return f;
}

// Space belongs to the map: the pointer is over it, or a move of the map is going on
export function spaceForMap() {
  return overMap || !!panning || store.spaceDown;
}

export function setSpace(on) {
  setState({ spaceDown: on });
}

function endPan(e) {
  if (!panning || (e && e.pointerId !== panning.id)) return;
  panning = null;
  if (store.panning) setState({ panning: false });
}

function Hints({ t }) {          // a key cap at each neighbour: which arrow key leads there
  const byId = store.byId, glyphs = Object.create(null), order = [];   // no inherited names: a topic may be "constructor"
  ARROWS.forEach(function (a) {
    const n = t.neighbours && t.neighbours[a[0]];
    if (!n || !byId[n]) return;
    if (!glyphs[n]) { glyphs[n] = ''; order.push(n); }
    glyphs[n] += a[1];
  });
  return order.map(function (id) {
    const n = byId[id], k = glyphs[id].length;
    const w = HINT_W1 + HINT_WN * (k - 1);
    // the cap's painted lower right corner (outline and shadow included) on the -135 degree diagonal, MARK_GAP
    // from the circle; a cap of several keys grows to the left
    const c = (n.r + MARK_GAP) * Math.SQRT1_2;
    const x = n.x - c - HINT_LINE / 2 - w, y = n.y - c - HINT_DROP - HINT_H;
    const title = (k > 1 ? 'Keys ' : 'Key ') + glyphs[id].split('').join(' ') + (k > 1 ? ' lead here: ' : ' leads here: ') + n.label;
    return html`<g key=${id} className="hint" transform=${'translate(' + x.toFixed(1) + ',' + y.toFixed(1) + ')'}
        onClick=${function () { focusTopic(id); }}>
      <title>${title}</title>
      <rect className="cap-shadow" x="0" y=${HINT_DROP} width=${w} height=${HINT_H} rx="5" />
      <rect className="cap" x="0" y="0" width=${w} height=${HINT_H} rx="5" />
      <text x=${(w / 2).toFixed(1)} y=${(HINT_H / 2).toFixed(1)}>${glyphs[id]}</text>
    </g>`;
  });
}

function TopicNode({ n, related, onDown }) {
  const live = store.live, cur = store.cur, d = store.dragging;
  const q = live.queue || [], open = live.open || [];
  const openDebts = n.open !== undefined ? n.open : (n.open_count || 0);
  // the question is not marked on the current topic: its terminal shows it; it is marked again when the owner leaves
  const asks = !!n.waiting && n.id !== cur, bg = n.background || 0, working = !!n.working || bg > 0;
  const replied = !!n.replied && !asks;
  const cls = 'node ' + colorClass(n) + (n.id === cur ? ' is-cur' : '') +
    (!related || related[n.id] ? '' : ' is-dim') + (asks ? ' has-ask' : '') + (replied ? ' has-reply' : '') +
    (working ? ' is-working' : '') + (bg > 0 ? ' has-bg' : '') + (d && d.t === n && d.moved ? ' is-drag' : '');
  const at = n.replied ? answerTime(n.replied_at) : '';
  const where = store.embedded ? 'session' : 'tab';     // a kitty terminal has a tab per topic
  const about = [open.indexOf(n.id) >= 0 ? where + ' open' : 'no open ' + where, 'open debts: ' + openDebts];
  if (n.unread) about.push('unread notes: ' + n.unread);
  if (asks) about.push('the agent asks you something');
  if (n.working) about.push('the agent is working');
  if (bg) about.push(bg + (bg === 1 ? ' background task running' : ' background tasks running'));
  if (n.replied) about.push('the agent answered' + (at ? ' ' + at : '') + ', not read yet');
  const title = n.name + ' (' + about.join(', ') + ')';
  const r = n.r.toFixed(1);
  // the marks outside the circle, on its diagonals (constants.js): their centres, as offsets along x and y
  const badge = ((n.r + BADGE_AT) * Math.SQRT1_2).toFixed(1);
  const reply = ((n.r + REPLY_AT) * Math.SQRT1_2).toFixed(1), ask = ((n.r + ASK_AT) * Math.SQRT1_2).toFixed(1);
  // The moving marks (marks.js) lie under the dot and its marks, above the halo. The "?" or the reply dot sends out
  // its wave: something here needs the owner. While the agent works, or background tasks run, a ring turns round the
  // dot; on the current topic outside its selection ring.
  const wave = asks ? waveRings('-' + ask, ask, ASK_R) : (replied ? waveRings('-' + reply, reply, REPLY_R) : null);
  const spin = working ? spinRing(n.r + (n.id === cur ? SPIN_AT_CUR : SPIN_AT)) : null;
  // The number of running background tasks is in the middle of the dot, which no mark covers. It is as big as the
  // badge's digits, so it reads as well, and grows with the circle
  const bgSize = { fontSize: Math.max(10.5, Math.min(14, n.r * 0.8)).toFixed(1) + 'px' };
  const lines = wrapLabel(n.label);
  return html`<g className=${cls} transform=${'translate(' + n.x + ',' + n.y + ')'} ref=${nodeRef(n.id)}
      onPointerDown=${function (e) { onDown(e, n); }}>
    <title>${title}</title>
    <circle className="halo" r=${(n.r + 13).toFixed(1)} />
    ${wave}
    ${spin}
    <circle className="sel-ring" r=${(n.r + 6).toFixed(1)} />
    <circle className="back" r=${r} />
    <circle className="dot" r=${r} />
    <circle className="reply" r=${String(REPLY_R)} cx=${'-' + reply} cy=${reply} />
    <g className="ask" transform=${'translate(-' + ask + ',' + ask + ')'}>
      <circle r=${String(ASK_R)} />
      <text y="0.5">?</text>
    </g>
    <g className=${openDebts ? 'badge' : 'badge is-zero'} transform=${'translate(' + badge + ',-' + badge + ')'}>
      <circle r=${BADGE_R} />
      <text>${String(openDebts)}</text>
    </g>
    <text className="bg" style=${bgSize}>${bg > 9 ? '9+' : String(bg)}</text>
    <text className="label" y=${(n.r + LABEL_Y).toFixed(1)}>${lines.map(function (line, k) { return html`<tspan x="0" dy=${k ? String(LINE_H) : '0'}>${line}</tspan>`; })}</text>
    <text className="tag" y=${(n.r + LABEL_Y + lines.length * LINE_H).toFixed(1)}>${n.id === live.launching ? 'starting…' : (q.indexOf(n.id) >= 0 ? 'queued' : '')}</text>
  </g>`;
}

// A dragged point's place: the grid point (GRID, constants.js) nearest to v, kept between lo and hi, whose bounds go
// to the grid points inside them, so a point dragged against the canvas edge is on the grid too
function snap(v, lo, hi) {
  return Math.min(Math.max(Math.round(v / GRID) * GRID, Math.ceil(lo / GRID) * GRID), Math.floor(hi / GRID) * GRID);
}

export function MapCanvas() {
  const svgRef = useRef(null);
  const [, redraw] = useState(0);
  const repaint = function () { redraw(function (k) { return k + 1; }); };

  useLayoutEffect(function () {
    const svg = svgRef.current;
    attachView({
      size: function () { return [svg.clientWidth || 1, svg.clientHeight || 1]; },
      rect: function () { return svg.getBoundingClientRect(); },
      bbox: function (id) { const g = nodeEls.get(id); return g ? g.getBBox() : null; },
      setViewBox: function (v) { svg.setAttribute('viewBox', v); },
    });
    // the map's size also changes without a window resize (the message bar above it comes and goes);
    // a slide under way (switching topics) goes on to the new size instead of jumping to its end
    const ro = new ResizeObserver(function () { layoutView(sliding()); });
    ro.observe(svg);
    const onBlur = function () { if (store.spaceDown) setSpace(false); endPan(); };
    window.addEventListener('blur', onBlur);
    return function () { ro.disconnect(); window.removeEventListener('blur', onBlur); };
  }, []);
  useLayoutEffect(flushView);              // after every render: a layout asked for with the new state (view.js)

  function svgPoint(e) {
    const svg = svgRef.current, p = svg.createSVGPoint();
    p.x = e.clientX; p.y = e.clientY;
    return p.matrixTransform(svg.getScreenCTM().inverse());
  }

  /* ---------- drag from an empty spot, or Space + drag from anywhere: move the map ---------- */
  function onPointerDownCapture(e) {
    panned = false;
    const onTopic = !!e.target.closest('.node, .hint');
    downOnTopic = [downOnTopic[1], onTopic];
    if (e.button !== 0 || !hasView() || store.dragging || store.newOpen) return;
    if (onTopic && !store.spaceDown) return;   // a point keeps its press: dragged, or opened by a click
    if (store.spaceDown) {
      e.preventDefault();
      e.stopPropagation();                     // capture phase: the point under the cursor never sees it
    }
    // without Space the map waits for a real move, so a click and a double click on an empty spot stay what they
    // are (and the click still takes the focus out of a card field, so the keys work on the map again)
    panning = { id: e.pointerId, x: e.clientX, y: e.clientY, wait: !store.spaceDown };
    svgRef.current.setPointerCapture(e.pointerId);
    if (!panning.wait) setState({ panning: true });
  }

  function panMove(e) {
    if (!panning || e.pointerId !== panning.id) return;
    if (panning.wait) {
      if (Math.hypot(e.clientX - panning.x, e.clientY - panning.y) < HOLD_PX) return;
      panning.wait = false;                    // from now on the map follows the cursor from where it was pressed
      setState({ panning: true });
    }
    const ddx = e.clientX - panning.x, ddy = e.clientY - panning.y;
    if (!ddx && !ddy) return;
    panning.x = e.clientX; panning.y = e.clientY;
    panned = true;
    panBy(ddx, ddy);
  }

  /* ---------- dragging a point: saves its place, never switches the topic ---------- */
  // the position is worked out here, in the handler; the point is drawn by the next render
  function startDrag(e, t) {
    if (e.button !== 0) return;
    const p0 = svgPoint(e);
    store.dragging = { t: t, sx: e.clientX, sy: e.clientY, dx: t.x - p0.x, dy: t.y - p0.y, x0: t.x, y0: t.y, moved: false, id: e.pointerId };
    e.currentTarget.setPointerCapture(e.pointerId);
    e.preventDefault();
  }

  function dragMove(e) {
    const d = store.dragging;
    if (!d || e.pointerId !== d.id) return;
    // no button held: the press ended where the page did not see its release (another window, a menu, a
    // terminal frame); the drag is cancelled instead of the point sticking to the cursor
    if (!e.buttons) { endDrag(e); return; }
    if (!d.moved && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 5) return;
    d.moved = true;
    // the centre snaps to the grid, within the bounds the server keeps (server.py), so the release saves exactly
    // the place shown
    const t = d.t, p = svgPoint(e), c = store.live.canvas;
    t.x = snap(p.x + d.dx, 24, c.width - 24);
    t.y = snap(p.y + d.dy, 24, c.height - 48);
    repaint();
  }

  function endDrag(e) {
    const d = store.dragging;
    if (!d || e.pointerId !== d.id) return;
    store.dragging = null;
    if (!d.moved) { if (e.type === 'pointerup' && !store.spaceDown) focusTopic(d.t.id); return; }
    repaint();                                 // the point loses its "dragged" look
    if (e.type !== 'pointerup') { d.t.x = d.x0; d.t.y = d.y0; return; }   // cancelled: back to where it was
    call('/api/topic/place', { id: d.t.id, x: d.t.x, y: d.t.y }).then(function (res) {
      if (res.ok) toast('Position of “' + d.t.label + '” saved');
    });
  }

  function onPointerMove(e) { panMove(e); dragMove(e); }
  // a release ends a drag; a cancel, or the browser no longer sending the press to the point (its release was
  // lost: Chrome notices on the next move over the page), cancels it
  function onPointerEnd(e) { endPan(e); endDrag(e); }

  function onClickCapture(e) {                 // no topic switch from a click while Space is held or after a pan
    if (store.spaceDown || panned) { e.stopPropagation(); e.preventDefault(); }
  }

  function onDblClick(e) {
    // both clicks on empty space: a double click on a point that slid away after the first click is not one
    if (store.spaceDown || panned || downOnTopic[0] || downOnTopic[1] || e.target.closest('.node, .hint')) return;
    resetView();
  }

  function onWheel(e) {
    e.preventDefault();                        // neither the page scrolls nor the browser zooms
    wheelZoom(e);
  }

  const byId = store.byId, cur = store.cur, t = byId[cur];
  const related = t ? {} : null, edges = [];   // without a current topic nothing is dimmed
  if (t) {
    related[cur] = true;
    const links = (store.live.links || []).filter(function (l) {
      return (l.from === cur || l.to === cur) && byId[l.from] && byId[l.to] && MODE_CLS[l.mode];
    });
    const paths = edgePaths(links, byId);
    links.forEach(function (l, i) {
      related[l.from] = related[l.to] = true;
      if (!paths[i]) return;
      edges.push(html`<g key=${l.from + ' ' + l.to} className=${'edge ' + MODE_CLS[l.mode][0] + (l.from === cur ? ' is-out' : ' is-in')}>
        <title>${byId[l.from].label + ' → ' + byId[l.to].label + ': ' + MODE_LONG[l.mode]}</title>
        <path className="edge-line" d=${paths[i]} />
      </g>`);
    });
  }
  const svgCls = [store.spaceDown ? 'is-space' : '', store.panning ? 'is-pan' : '', store.hints ? 'show-hints' : ''].filter(Boolean).join(' ');

  // with the terminal in the window the map can take the keyboard (Ctrl+Alt+Space), and a press on it takes it
  return html`<main className="stage" id="stage" tabIndex=${store.embedded ? -1 : undefined} onWheel=${onWheel}
      onPointerDownCapture=${pressOnMap} onPointerOver=${function () { overMap = true; }} onPointerLeave=${function () { overMap = false; }}>
    <svg id="map" role="group" aria-label="Topic map" className=${svgCls || undefined} ref=${svgRef}
        onPointerDownCapture=${onPointerDownCapture} onPointerMove=${onPointerMove} onPointerUp=${onPointerEnd}
        onPointerCancel=${onPointerEnd} onLostPointerCapture=${onPointerEnd} onClickCapture=${onClickCapture} onDblClick=${onDblClick}>
      <defs>
        <marker id="arr-out" viewBox="0 0 10 10" refX=${ARROW_L - ARROW_SINK} refY="5" markerWidth=${ARROW_L} markerHeight=${ARROW_L} markerUnits="userSpaceOnUse" orient="auto"><path className="arr-out" d="M0,1 L10,5 L0,9 Z" /></marker>
        <marker id="arr-in" viewBox="0 0 10 10" refX=${ARROW_L - ARROW_SINK} refY="5" markerWidth=${ARROW_L} markerHeight=${ARROW_L} markerUnits="userSpaceOnUse" orient="auto"><path className="arr-in" d="M0,1 L10,5 L0,9 Z" /></marker>
      </defs>
      <g id="edges">${edges}</g>
      <g id="nodes">${store.topics.map(function (n) { return html`<${TopicNode} key=${n.id} n=${n} related=${related} onDown=${startDrag} />`; })}</g>
      <g id="hints">${t ? html`<${Hints} t=${t} />` : null}</g>
    </svg>
    <div className="map-ctl">
      <${Legend} />
      <button type="button" className="vbtn" id="view-reset" hidden=${!store.manualView} onClick=${resetView}
        title="Back to the automatic view: the map fits the window and follows the current topic again (key 0, or double-click an empty spot of the map)">${icon('back')}Reset view</button>
    </div>
  </main>`;
}
