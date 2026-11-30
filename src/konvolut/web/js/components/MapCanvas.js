// The map: topic points, the links of the current topic, arrow-key caps; dragging a point, and the
// mouse side of zoom and pan (the maths is in view.js, which sets the SVG viewBox directly).
import { html, useState, useRef, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { BADGE_R, NOTE_R, REPLY_R, REPLY_OUT, ASK_R, ASK_OUT, PULSE_GROW, LINE_H, HINT_H, HINT_W1, HINT_WN, HINT_MIN_R, MODE_CLS, MODE_LONG, ARROWS } from '../constants.js';
import { answerTime } from '../dates.js';
import { attachView, flushView, layoutView, resetView, wheelZoom, panBy, hasView, sliding } from '../view.js';
import { call, focusTopic } from '../api.js';
import { icon } from '../icons.js';
import { toast } from './Toast.js';
import { Legend } from './Legend.js';
import { pressOnMap } from './TerminalPane.js';

// colour by the family's place in the map's list of families (5 colours, repeating)
export function famClass(f) {
  const i = Object.keys((store.live && store.live.families) || {}).indexOf(f);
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
    const off = Math.max(n.r, HINT_MIN_R) * 0.72;
    const cx = n.x - off - (w / 2 - HINT_W1 / 2), cy = n.y - off;
    const title = (k > 1 ? 'Keys ' : 'Key ') + glyphs[id].split('').join(' ') + (k > 1 ? ' lead here: ' : ' leads here: ') + n.label;
    return html`<g key=${id} className="hint" transform=${'translate(' + (cx - w / 2).toFixed(1) + ',' + (cy - HINT_H / 2).toFixed(1) + ')'}
        onClick=${function () { focusTopic(id); }}>
      <title>${title}</title>
      <rect className="cap-shadow" x="0" y="1.6" width=${w} height=${HINT_H} rx="5" />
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
  const asks = !!n.waiting && n.id !== cur, bg = n.background || 0;
  const cls = 'node ' + famClass(n.family) + (n.id === cur ? ' is-cur' : '') +
    (!related || related[n.id] ? '' : ' is-dim') + (n.unread ? ' has-mail' : '') + (asks ? ' has-ask' : '') +
    (n.replied && !asks ? ' has-reply' : '') + (n.working || bg > 0 ? ' is-working' : '') + (bg > 0 ? ' has-bg' : '') +
    (d && d.t === n && d.moved ? ' is-drag' : '');
  const at = n.replied ? answerTime(n.replied_at) : '';
  const where = store.embedded ? 'session' : 'tab';     // a kitty terminal has a tab per topic
  const about = [open.indexOf(n.id) >= 0 ? where + ' open' : 'no open ' + where, 'open debts: ' + openDebts];
  if (n.unread) about.push('unread notes: ' + n.unread);
  if (asks) about.push('the agent asks you something');
  if (n.working) about.push('the agent is working');
  if (bg) about.push(bg + (bg === 1 ? ' background task running' : ' background tasks running'));
  if (n.replied) about.push('the agent answered' + (at ? ' ' + at : '') + ', not read yet');
  const title = n.name + ' (' + about.join(', ') + ')';
  const r = n.r.toFixed(1), a = Math.PI * 0.75, mx = n.r * 0.72, my = n.r * 0.72;
  // the agent is working: two rings, half a period apart, come out from under the dot and grow to PULSE_GROW beyond
  // its edge; above the halo, below the current-topic ring, so they never hide that ring
  const grow = { '--pulse-scale': ((n.r + PULSE_GROW) / n.r).toFixed(3) };
  // at the lower left, a little out, so most of it lies off the circle: the reply dot, or the "?" in its place.
  // The number of running background tasks is on the dot, a little to the lower left of its centre: the debts
  // badge (upper right) and the reply or "?" dot (lower left) both scale with the circle, and the free gap between
  // them is always centred about 2 units that way. The number is as big as the badge's digits, so it reads as
  // well; on the smallest circle (r 10.4) that gap is only 6.7 units across, so the number is drawn on top and
  // its dark edge overlaps the two dots' outlines a little. It grows with the circle
  const bgSize = { fontSize: Math.max(10.5, Math.min(14, n.r * 0.8)).toFixed(1) + 'px' };
  const lines = wrapLabel(n.label);
  return html`<g className=${cls} transform=${'translate(' + n.x + ',' + n.y + ')'} ref=${nodeRef(n.id)}
      onPointerDown=${function (e) { onDown(e, n); }}>
    <title>${title}</title>
    <circle className="halo" r=${(n.r + 13).toFixed(1)} />
    <circle className="pulse" r=${r} style=${grow} />
    <circle className="pulse pulse-2" r=${r} style=${grow} />
    <circle className="sel-ring" r=${(n.r + 6).toFixed(1)} />
    <circle className="back" r=${r} />
    <circle className="dot" r=${r} />
    <circle className="reply" r=${String(REPLY_R)} cx=${(Math.cos(a) * (n.r + REPLY_OUT)).toFixed(1)} cy=${(Math.sin(a) * (n.r + REPLY_OUT)).toFixed(1)} />
    <g className="ask" transform=${'translate(' + (Math.cos(a) * (n.r + ASK_OUT)).toFixed(1) + ',' + (Math.sin(a) * (n.r + ASK_OUT)).toFixed(1) + ')'}>
      <circle r=${String(ASK_R)} />
      <text y="0.5">?</text>
    </g>
    <rect className="mail" x=${(mx - NOTE_R * 0.7).toFixed(1)} y=${(my - NOTE_R * 0.7).toFixed(1)} width=${(NOTE_R * 1.4).toFixed(1)} height=${(NOTE_R * 1.4).toFixed(1)}
      transform=${'rotate(45 ' + mx.toFixed(1) + ' ' + my.toFixed(1) + ')'} />
    <g className=${openDebts ? 'badge' : 'badge is-zero'} transform=${'translate(' + (n.r * 0.72).toFixed(1) + ',' + (-n.r * 0.72).toFixed(1) + ')'}>
      <circle r=${BADGE_R} />
      <text>${String(openDebts)}</text>
    </g>
    <text className="bg" x="-1.5" y="2" style=${bgSize}>${bg > 9 ? '9+' : String(bg)}</text>
    <text className="label" y=${(n.r + 17).toFixed(1)}>${lines.map(function (line, k) { return html`<tspan x="0" dy=${k ? String(LINE_H) : '0'}>${line}</tspan>`; })}</text>
    <text className="tag" y=${(n.r + 17 + lines.length * LINE_H).toFixed(1)}>${n.id === live.launching ? 'starting…' : (q.indexOf(n.id) >= 0 ? 'queued' : '')}</text>
  </g>`;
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
    const t = d.t, p = svgPoint(e), c = store.live.canvas;
    t.x = Math.round(Math.min(Math.max(p.x + d.dx, 24), c.width - 24));
    t.y = Math.round(Math.min(Math.max(p.y + d.dy, 24), c.height - 48));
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
    (store.live.links || []).forEach(function (l) {
      const isOut = l.from === cur, isIn = l.to === cur;
      if ((!isOut && !isIn) || !byId[l.from] || !byId[l.to] || !MODE_CLS[l.mode]) return;
      related[l.from] = related[l.to] = true;
      edges.push(html`<g key=${l.from + ' ' + l.to} className=${'edge ' + MODE_CLS[l.mode][0] + (isOut ? ' is-out' : ' is-in')}>
        <title>${byId[l.from].label + ' → ' + byId[l.to].label + ': ' + MODE_LONG[l.mode]}</title>
        <path className="edge-line" d=${edgePath(byId[l.from], byId[l.to])} />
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
        <marker id="arr-out" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto"><path className="arr-out" d="M0,1 L10,5 L0,9 Z" /></marker>
        <marker id="arr-in" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto"><path className="arr-in" d="M0,1 L10,5 L0,9 Z" /></marker>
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
