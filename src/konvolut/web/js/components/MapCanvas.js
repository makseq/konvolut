// The map: topic points, the links of the current topic, arrow-key caps; dragging a point, and the
// mouse side of zoom and pan (the maths is in view.js, which sets the SVG viewBox directly).
import { html, useState, useRef, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { MARK_GAP, BADGE_R, BADGE_AT, REPLY_R, REPLY_AT, ASK_R, ASK_AT, SPIN_AT, SPIN_AT_CUR, GRID, LABEL_Y, LINE_H, LABEL_FONT, CHAR_W, HINT_H, HINT_W1, HINT_WN, HINT_LINE, HINT_DROP, MODE_CLS, MODE_LONG, ARROWS, FAMILY_COLORS } from '../constants.js';
import { routeLinks, ARROW_L, ARROW_SINK } from '../edges.js';
import { answerTime } from '../dates.js';
import { attachView, flushView, layoutView, resetView, wheelZoom, panBy, hasView, sliding } from '../view.js';
import { call } from '../api.js';
import { icon } from '../icons.js';
import { spinRing, waveRings } from '../marks.js';
import { toast } from './Toast.js';
import { Legend } from './Legend.js';
import { pressOnMap, pickTopic } from './TerminalPane.js';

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

/* ---------- the links of the current topic: edges.js routes them, this draws them ---------- */
// Each drawn part is a path that runs towards its arrowhead, the SVG marker arr-out or arr-in (MapCanvas below):
// ARROW_L long and 8 wide, its reference point ARROW_SINK before the tip, where the part's line ends, so the
// line's width never blunts the point. Corners are rounded with a radius of CORNER_R, smaller where a part is
// short (an arc takes at most a third of either part, so a short part never gets a loop).
const CORNER_R = 6;

// The SVG path of a drawn part (a polyline that ends where its arrowhead's marker goes)
function pathOf(pts) {
  const xy = function (p) { return p[0].toFixed(1) + ',' + p[1].toFixed(1); };
  let d = 'M' + xy(pts[0]);
  for (let i = 1; i < pts.length - 1; i++) {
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

// The current topic's neighbours on the map, each {id, out, in}: the mode of the current topic's link to it and of
// its link to the current topic (null: none), and their routes (edges.js), in the same order. The map renders at
// every poll (each second) and at every move of a dragged dot; the routes are worked out again only when what they
// depend on changed: the current topic, its links, and the places, sizes and labels of the dots.
let routed = { key: '', nbrs: [], routes: [] };
function linkRoutes(cur, links, byId, topics) {
  const nb = Object.create(null), nbrs = [];
  links.forEach(function (l) {
    const id = l.from === cur ? l.to : l.from;
    if (!nb[id]) nbrs.push(nb[id] = { id: id, out: null, in: null });
    nb[id][l.from === cur ? 'out' : 'in'] = l.mode;
  });
  const key = JSON.stringify([cur, nbrs, topics.map(function (t) { return [t.id, t.x, t.y, t.r, t.label]; })]);
  if (key === routed.key) return routed;
  const dot = function (t) { return { id: t.id, x: t.x, y: t.y, r: t.r, lines: wrapLabel(t.label) }; };
  const routes = routeLinks(dot(byId[cur]), nbrs.map(function (n) { return Object.assign(dot(byId[n.id]), n); }),
    topics.map(dot), { labelY: LABEL_Y, lineH: LINE_H, font: LABEL_FONT, charW: CHAR_W });
  return (routed = { key: key, nbrs: nbrs, routes: routes });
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
        onClick=${function () { pickTopic(id); }}>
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
  if (n.unread) about.push('undecided notes: ' + n.unread);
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

  /* ---------- dragging a point: saves its place, never switches the topic; a click picks it ---------- */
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
    if (!d.moved) { if (e.type === 'pointerup' && !store.spaceDown) pickTopic(d.t.id); return; }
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
    const ways = linkRoutes(cur, links, byId, store.topics);
    ways.nbrs.forEach(function (n, i) {
      related[n.id] = true;
      if (!ways.routes[i]) return;
      // one line per neighbour; a pair's two halves are its two directions, and its tooltip names both
      const label = byId[n.id].label, about = [];
      if (n.out) about.push(t.label + ' → ' + label + ': ' + MODE_LONG[n.out]);
      if (n.in) about.push(label + ' → ' + t.label + ': ' + MODE_LONG[n.in]);
      edges.push(html`<g key=${n.id} className="edge">
        <title>${about.join('\n')}</title>
        ${ways.routes[i].parts.map(function (p) {
          return html`<path className=${'edge-line ' + MODE_CLS[p.mode][0] + ' is-' + p.look} d=${pathOf(p.pts)} />`;
        })}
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
