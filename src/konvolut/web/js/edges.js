// The routes of the current topic's links on the map. Only the current topic's links are drawn, so every line
// joins that topic (the "hub") and one other dot T, and one line serves both directions: it has an arrowhead at T
// when the hub looks at T, at the hub when T looks at the hub, and one at each end for a pair, whose two halves
// then take the colour and stroke of their own direction. Pure geometry on plain numbers, with no imports, so
// node can test it (tests/js/edges_test.mjs); components/MapCanvas.js draws what routeLinks returns.
//
// The shapes. A line leaves the side of the hub its dominant axis points to: left or right when T is further away
// across than up or down, else top or bottom. In that side's frame ("along" the dominant axis away from the hub,
// "across" it) the hub is at (0, 0) and T at (L, b), and every part of a line runs along, across or at 45 degrees:
//   a bend runs from its port (0, o) to (R + q, o), crosses B = b - o in one 45-degree diagonal (|B| along) and
//     runs on to (L, b), so it meets T in the middle of T's side. R is the hub's arrow stop on that side, R_T is
//     T's; q may be anything from 0 to q_max = L - R - R_T - |B|, and q_max / 2 gives equal runs (the usual look);
//   an elbow runs from its port to (L - d, o), crosses d along and d across in its diagonal and runs across into
//     T, meeting T on the side that faces the hub's axis. It serves a T near the hub's diagonal, where a bend has
//     no room. An elbow may also leave the hub by the side its smaller axis points to, from a port beyond that
//     side's others towards T (the other way, otherWay());
//   a detour is a bend that steps aside to a middle run at c, beyond both o and b, and back, round a dot that
//     lies in the way of every bend (two more corners);
//   a straight line runs from the hub's centre to T's. Within SLOPE_FREE degrees of a run or a diagonal it is the
//     calmest shape of all; further off it is the fallback where every other shape would run over a dot, along
//     another line or through a label, since an odd slope is ugly but true.
// A run that ends in an arrowhead keeps ARROW_L beyond the stop, so the arrowhead lies on the run and points at
// its dot.
//
// The ports. The lines of one side lie SPREAD apart along it, centred, in the order of their neighbours' bearings
// as seen from the hub (ties by id), so they do not cross where they leave it; with many lines the spacing shrinks
// so that all of them stay within the hub's selection ring (r + SIDE_ROOM). A line that can only be straight near
// the side's axis keeps a place among them, so they do not lie on it where they leave the hub. A neighbour on the
// side's axis (the owner put the two dots in one row or column of the grid) gets the port on that axis and the
// others move aside, so its line runs straight from centre to centre instead of stepping across at the end, which
// made two aligned dots look as if they were not.
//
// The search. Each line gets candidates (the bends' q every STEP over its range, the elbows' d likewise, a few
// detours, the straight line), and each candidate a cost. What would make the picture lie costs most: COST.cross
// for every crossing with another line, and for lying on one; COST.dot for every other dot whose circle
// (r + DOT_CLEAR) it passes; COST.mislead for every other label it would read as a link of (mapCost()), since a
// label right under a dot names that dot just as the dot does. Then come COST.label for every other label it
// crosses at all, COST.parallel when it runs along another line closer than PARALLEL_GAP for more than
// PARALLEL_RUN, and last what its shape costs: COST.corner for every corner, COST.shift for every unit away from
// the preferred q or d, COST.elbow or COST.detour, or for a straight line its slope's cost (straightCost()). The
// search starts twice: from the lines placed one by one, those with the fewest candidates first, each taking its
// cheapest candidate against the lines placed so far, and from every line straight (straight lines never cross
// each other). Each time every line is then placed again against all the others, PASSES - 1 more times, and the
// cheaper result is kept. Then a line that still costs more than UNHAPPY is moved together with each other line
// that blocks one of its cheaper candidates, all pairs of their candidates, since one line alone cannot leave a
// place where each blocks the other's better way. The same map always gives the same lines. Nothing is
// guaranteed: a map can be arranged so that a crossing, a line over a dot or a line through a label remains.

export const ARROW_L = 10, ARROW_SINK = 6;   // the arrowhead's length; the line ends ARROW_SINK before its tip
const HALO = 13;            // a line out of the hub starts at the edge of its halo, which hides what lies under it
const HUB_STOP = 16;        // an arrow into the hub stops this far beyond its circle, outside the halo,
const UNDER_LABEL = 8;      // or, coming from below, this far under its label's last baseline
const DOT_STOP = 6;         // an arrow into T stops this far beyond T's circle
const LINE_OFF = 3;         // a line out of T starts this far beyond T's circle
const SIDE_ROOM = 6, SPREAD = 10;
const STEP = 8, MAX_CANDIDATES = 40, PASSES = 3;
const COST = { cross: 2000, dot: 2000, mislead: 600, label: 250, parallel: 100,
  corner: 1, shift: 0.5, elbow: 30, detour: 120, straight: 150 };
const DOT_CLEAR = 5;        // a line keeps this far from another dot's circle
const NEAR_DOT = 12;        // a corner or a colour change keeps this far from it
const LABEL_RUN = 20;       // a line inside another label for longer than this strikes its text through
const PARALLEL_GAP = 8, PARALLEL_RUN = 10;    // closer and longer than this, two lines run along each other,
const PARALLEL_SIN = Math.sin(6 * Math.PI / 180);   // within 6 degrees of parallel (a straight line may be off),
const ON_LINE = 1.5;                          // and closer than this they lie on each other
const SLOPE_FREE = 5;       // a straight line within this many degrees of a multiple of 45 reads as a run or diagonal
const SPLIT_CORNER = 6;     // a pair's colour change keeps this far from a corner (the corner's rounding)
const DETOURS = [20, 40, 60, 80];   // how far a detour's middle run lies beyond o and b
const UNHAPPY = 60;                 // a line that costs more is moved together with the lines in its way
const EPS = 1e-9;

/* ---------- small helpers on points [x, y] ---------- */
function dist(a, b) { return Math.hypot(b[0] - a[0], b[1] - a[1]); }

function lengthOf(pts) {
  let s = 0;
  for (let i = 1; i < pts.length; i++) s += dist(pts[i - 1], pts[i]);
  return s;
}

// The same points without the ones that repeat the point before them
function dedupe(pts) {
  return pts.filter(function (p, i) { return !i || dist(pts[i - 1], p) > 0.01; });
}

// The same polyline without repeated points and without corners where it goes on straight (a diagonal of
// length 0 leaves one), so every point but the ends is a real corner
function corners(pts) {
  const out = [];
  dedupe(pts).forEach(function (p) {
    const n = out.length;
    if (n >= 2) {
      const a = out[n - 2], b = out[n - 1];
      const cross = (b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0]);
      const ahead = (b[0] - a[0]) * (p[0] - b[0]) + (b[1] - a[1]) * (p[1] - b[1]);
      if (Math.abs(cross) < 1e-6 * dist(a, b) * dist(b, p) && ahead > 0) out.pop();
    }
    out.push(p);
  });
  return out;
}

// A place on a polyline is {i, t}: the point a fraction t of the way along its segment i.
function pointAt(pts, p) {
  const a = pts[p.i], b = pts[p.i + 1];
  return [a[0] + (b[0] - a[0]) * p.t, a[1] + (b[1] - a[1]) * p.t];
}

function before(p, q) { return p.i < q.i || (p.i === q.i && p.t < q.t); }

// The place s units along the polyline
function placeAt(pts, s) {
  for (let i = 0; i < pts.length - 1; i++) {
    const l = dist(pts[i], pts[i + 1]);
    if (s <= l || i === pts.length - 2) return { i: i, t: l ? Math.min(1, Math.max(0, s / l)) : 0 };
    s -= l;
  }
  return { i: 0, t: 0 };
}

// The part of the polyline between the places p and q
function slice(pts, p, q) {
  const out = [pointAt(pts, p)];
  for (let i = p.i + 1; i <= q.i; i++) out.push(pts[i]);
  out.push(pointAt(pts, q));
  return dedupe(out);
}

/* ---------- where a line is cut back to its dots ---------- */
// The two fractions of segment ab where it meets the circle round c of radius m, smaller first; null: it does not
function roots(a, b, c, m) {
  const dx = b[0] - a[0], dy = b[1] - a[1], wx = a[0] - c[0], wy = a[1] - c[1];
  const A = dx * dx + dy * dy, B = wx * dx + wy * dy, D = B * B - A * (wx * wx + wy * wy - m * m);
  if (A < EPS || D < 0) return null;
  return [(-B - Math.sqrt(D)) / A, (-B + Math.sqrt(D)) / A];
}

// Where the polyline last leaves the circle (c, m); its start when it starts outside and never enters; null when
// it ends inside
function lastExit(pts, c, m) {
  for (let i = pts.length - 2; i >= 0; i--) {
    const r = roots(pts[i], pts[i + 1], c, m);
    if (r && r[1] >= 0 && r[1] <= 1) return { i: i, t: r[1] };
  }
  return dist(pts[0], c) >= m ? { i: 0, t: 0 } : null;
}

// Where the polyline first meets the circle (c, m), walking from its start; null when it never does
function firstEntry(pts, c, m) {
  if (dist(pts[0], c) <= m) return { i: 0, t: 0 };
  for (let i = 0; i < pts.length - 1; i++) {
    const r = roots(pts[i], pts[i + 1], c, m);
    if (r && r[0] >= 0 && r[0] <= 1) return { i: i, t: r[0] };
  }
  return null;
}

// Where the polyline last gets down to the level y (it goes down from the hub to a dot below it); null: never
function lastDownTo(pts, y) {
  for (let i = pts.length - 2; i >= 0; i--) {
    const a = pts[i], b = pts[i + 1];
    if (a[1] < y && b[1] >= y) return { i: i, t: (y - a[1]) / (b[1] - a[1]) };
  }
  return null;
}

// The polyline pts (from the hub to T) cut back to the two dots: from where it last leaves the hub's boundary to
// where it first meets T's circle of radius mT. The hub's boundary is its circle of radius mHub or, for a line
// that comes into the hub from below (flat), the level mHub below its centre, under its label; a dot up against
// the label leaves no room there, and the cut falls back to the circle outside the halo. null: nothing is left
// between the two cuts (the dots almost touch).
function cutLine(pts, hub, mHub, flat, t, mT) {
  const end = firstEntry(pts, [t.x, t.y], mT);
  if (!end) return null;
  let start = flat ? lastDownTo(pts, hub.y + mHub) : lastExit(pts, [hub.x, hub.y], mHub);
  if (flat && (!start || !before(start, end))) start = lastExit(pts, [hub.x, hub.y], hub.r + HUB_STOP);
  if (!start || !before(start, end)) return null;
  const out = corners(slice(pts, start, end));
  return out.length > 1 ? out : null;
}

/* ---------- what is drawn of a line ---------- */
// One drawn part, its points running towards its arrowhead: look 'out' (the hub looks at T) or 'in' (T looks at
// the hub), the link's mode, the points of the line and the arrowhead's tip. The line ends ARROW_SINK before the
// tip, inside the arrowhead, so its width never blunts the point. A last piece shorter than the arrowhead (close
// dots) starts ARROW_L before the tip, so the arrowhead is whole and points at its dot; its base then lies under
// the other dot or the hub's halo, which are painted over the links.
function part(pts, look, mode) {
  pts = pts.slice();
  const n = pts.length, tip = pts[n - 1], le = dist(pts[n - 2], tip);
  const u = [(tip[0] - pts[n - 2][0]) / le, (tip[1] - pts[n - 2][1]) / le];
  if (le < ARROW_L) pts[n - 2] = [tip[0] - u[0] * ARROW_L, tip[1] - u[1] * ARROW_L];
  pts[n - 1] = [tip[0] - u[0] * ARROW_SINK, tip[1] - u[1] * ARROW_SINK];
  return { look: look, mode: mode, pts: pts, tip: tip };
}

// Where along the polyline its colour may not change: the stretches inside another label or within NEAR_DOT of
// another dot's circle (the change would read as a link of that topic) and SPLIT_CORNER either side of a corner,
// as [from, to] in units along it
function splitBans(line, obstacles) {
  const bans = [];
  let s = 0;
  for (let i = 0; i < line.length - 1; i++) {
    const a = line[i], b = line[i + 1], l = dist(a, b);
    if (i) bans.push([s - SPLIT_CORNER, s + SPLIT_CORNER]);
    obstacles.forEach(function (o) {
      const r = roots(a, b, [o.x, o.y], o.r + NEAR_DOT), c = clipBox(a, b, o.box);
      if (r && r[1] > 0 && r[0] < 1) bans.push([s + l * Math.max(0, r[0]), s + l * Math.min(1, r[1])]);
      if (c) bans.push([s + l * c[0], s + l * c[1]]);
    });
    s += l;
  }
  return bans;
}

// The two halves of a pair's line (hub end first), each from the split to its own tip, and whether the split is
// clean. The split lies in the middle of the segment that holds the line's midpoint, so no corner lies at it, yet
// ARROW_L + 2 from either end, so each half holds its arrowhead; where that place is banned (splitBans()), at the
// nearest place along the line that is not. With none, it stays in the middle and is not clean.
function halves(line, n, obstacles) {
  const total = lengthOf(line), lo = ARROW_L + 2, hi = total - ARROW_L - 2, bans = splitBans(line, obstacles);
  let s = 0, at = total / 2, best = null;
  for (let i = 0; i < line.length - 1; i++) {
    const l = dist(line[i], line[i + 1]);
    if (s + l >= total / 2) { at = s + l / 2; break; }
    s += l;
  }
  at = Math.min(Math.max(at, lo), hi);
  // the nearest free place is the middle itself or lies a unit beyond the end of a ban, clearly outside it
  const free = function (v) {
    return v >= lo - EPS && v <= hi + EPS && bans.every(function (b) { return v <= b[0] + EPS || v >= b[1] - EPS; });
  };
  const tries = [at];
  bans.forEach(function (b) { tries.push(b[0] - 1, b[1] + 1); });
  tries.forEach(function (v) { if (free(v) && (best === null || Math.abs(v - at) < Math.abs(best - at) - EPS)) best = v; });
  const p = placeAt(line, best === null ? at : best), mid = pointAt(line, p);
  const toT = dedupe([mid].concat(line.slice(p.i + 1)));
  const toHub = dedupe([mid].concat(line.slice(0, p.i + 1).reverse()));
  return { parts: [part(toT, 'out', n.out), part(toHub, 'in', n.in)], clean: best !== null };
}

// What is drawn of the polyline pts (from the hub to T) of the line l leaving the hub by the way w (its frame f
// and stop R): {line, parts, clean}, where line is everything drawn as one polyline from the hub's end to T's (the
// search measures it), parts are the drawn pieces and clean says whether a pair's colour change found a place
// clear of the obstacles (the other dots and labels, halves()); null when nothing is left. A pair's line runs from
// arrow stop to arrow stop; when it is too short for two arrowheads, only "the hub looks at T" is drawn, as a
// single link.
function drawn(pts, l, hub, w, obstacles) {
  const n = l.n;
  if (n.out && n.in) {
    const line = cutLine(pts, hub, w.R, w.f.below, n, n.r + DOT_STOP);
    if (line && lengthOf(line) >= 2 * ARROW_L + 4) {
      const h = halves(line, n, obstacles);
      return { line: line, parts: h.parts, clean: h.clean };
    }
  }
  if (n.out) {
    const line = cutLine(pts, hub, hub.r + HALO, false, n, n.r + DOT_STOP);
    return line && { line: line, parts: [part(line, 'out', n.out)], clean: true };
  }
  const line = cutLine(pts, hub, w.R, w.f.below, n, n.r + LINE_OFF);
  return line && { line: line, parts: [part(line.slice().reverse(), 'in', n.in)], clean: true };
}

/* ---------- the shape of a line ---------- */
// The side's frame of T as seen from the hub: across (the dominant axis is x), g (the direction along it), L (how
// far along), b (how far across, signed as the axis across is), below (T lies below the hub); null: T on the hub
function frameOf(hub, t) {
  const dx = t.x - hub.x, dy = t.y - hub.y;
  if (!dx && !dy) return null;
  const across = Math.abs(dx) >= Math.abs(dy), g = Math.sign(across ? dx : dy);
  return { across: across, g: g, L: Math.abs(across ? dx : dy), b: across ? dy : dx, below: !across && g > 0 };
}

function toWorld(hub, f, a, c) {
  return f.across ? [hub.x + f.g * a, hub.y + c] : [hub.x + c, hub.y + f.g * a];
}

// The hub's arrow stop on the side of frame f: outside the halo, or from below under its label, whose bold letters
// would hide the arrowhead
function hubStop(hub, f, k) {
  return f.below ? hub.r + k.labelY + (hub.lines.length - 1) * k.lineH + UNDER_LABEL : hub.r + HUB_STOP;
}

// q's range for the line l with its port: an arrowhead at the hub needs ARROW_L of the first run beyond the stop,
// one at T as much of the last run; empty (lo > hi): no bend. With no elbow either, the line can only be straight.
function setRange(l) {
  l.qmax = l.f.L - l.R - l.RT - Math.abs(l.f.b - l.o);
  l.lo = l.n.in ? ARROW_L : 0;
  l.hi = l.qmax - (l.n.out ? ARROW_L : 0);
  l.straight = l.hi < l.lo && elbowMax(l, l) < 0;
}

// The largest d of an elbow of the line l leaving by the way w ({f, o, R}: a frame, a port, the hub's stop; l
// itself is its usual way), under the same rule for its runs; below 0: no elbow
function elbowMax(l, w) {
  return Math.min(w.f.L - w.R - l.lo, Math.abs(w.f.b - w.o) - l.RT - (l.n.out ? ARROW_L : 0));
}

// The other way out of the hub for T in frame f: by the side its smaller axis points to, SPREAD beyond that side's
// last port towards T (where its bearing would put it among them anyway), within r + SIDE_ROOM; reach holds how
// far each side's ports go either way (portReach()). null: T on an axis of the hub.
function otherWay(hub, f, k, reach) {
  if (!f.b) return null;
  const g = { across: !f.across, g: Math.sign(f.b), L: Math.abs(f.b), b: f.g * f.L }, s = Math.sign(g.b);
  const r = reach[(g.across ? 'x' : 'y') + g.g] || [0, 0];
  g.below = !g.across && g.g > 0;
  return { f: g, o: s * Math.min(hub.r + SIDE_ROOM, (s > 0 ? r[1] : -r[0]) + SPREAD), R: hubStop(hub, g, k) };
}

// How far the ports of each side reach: {side: [lowest o, highest o]}
function portReach(lines) {
  const reach = Object.create(null);
  lines.forEach(function (l) {
    const k = (l.f.across ? 'x' : 'y') + l.f.g, r = reach[k] = reach[k] || [0, 0];
    r[0] = Math.min(r[0], l.o);
    r[1] = Math.max(r[1], l.o);
  });
  return reach;
}

// The ports of a side, handed out in the order of the lines' bearings. A line that can only be straight is drawn
// from the hub's centre and needs no port, but one that leaves the halo within the ports' reach (near the side's
// axis) keeps a place among them, so the routed lines beside it leave room for it instead of lying on it. A line
// whose port leaves it no bend and no elbow can only be straight, and the ports of its side are handed out again.
// A straight line from the hub's centre that leaves its halo beyond the reach of the side's ports (well off the
// side's axis): it does not need a port
function offAxis(l, hub) { return Math.abs(l.f.b / l.f.L) * (hub.r + HALO) > hub.r + SIDE_ROOM; }

function setPorts(lines, hub) {
  for (let again = true; again;) {
    const sides = Object.create(null);
    lines.forEach(function (l) {
      if (l.straight && offAxis(l, hub)) { l.o = 0; return; }   // no port: none of the side's reach (portReach)
      const k = (l.f.across ? 'x' : 'y') + l.f.g;
      (sides[k] = sides[k] || []).push(l);
    });
    Object.keys(sides).forEach(function (k) {
      const list = sides[k].sort(function (p, q) {
        return p.f.b / p.f.L - q.f.b / q.f.L || (p.n.id < q.n.id ? -1 : p.n.id > q.n.id ? 1 : 0);
      });
      const room = hub.r + SIDE_ROOM, n = list.length;
      // the neighbour on the axis, if any (the nearest one when several are), whose port is to be the axis
      let a = -1;
      list.forEach(function (l, i) { if (Math.abs(l.f.b) < 0.5 && (a < 0 || l.f.L < list[a].f.L)) a = i; });
      list.forEach(function (l) { l.shifted = a >= 0; });
      if (a < 0) {
        const gap = n > 1 ? Math.min(SPREAD, 2 * room / (n - 1)) : 0;
        list.forEach(function (l, i) { l.o = (i - (n - 1) / 2) * gap; });
      } else {
        // the same order and spacing, shifted so that line a leaves on the axis; the spacing shrinks when the
        // lines on its longer side would otherwise leave the ring
        const far = Math.max(a, n - 1 - a), gap = far ? Math.min(SPREAD, room / far) : 0;
        list.forEach(function (l, i) { l.o = (i - a) * gap; });
      }
    });
    again = false;
    lines.forEach(function (l) {
      if (l.straight) return;
      setRange(l);
      if (l.straight) again = true;
    });
  }
}

// The uncut polyline of the line l for the candidate c: {kind: 'bend', v: q}, {kind: 'elbow', v: d, way}, {kind:
// 'detour', v: the across of its middle run} or {kind: 'straight'}
function shapeOf(l, hub, c) {
  const f = l.f, o = l.o, at = function (a, x) { return toWorld(hub, f, a, x); };
  if (c.kind === 'straight') return [[hub.x, hub.y], at(f.L, f.b)];
  if (c.kind === 'elbow') {
    const w = c.way, s = Math.sign(w.f.b - w.o), on = function (a, x) { return toWorld(hub, w.f, a, x); };
    return dedupe([on(0, w.o), on(w.f.L - c.v, w.o), on(w.f.L, w.o + s * c.v), on(w.f.L, w.f.b)]);
  }
  if (c.kind === 'detour') {
    const a1 = l.R + l.lo, a2 = f.L - l.RT - ARROW_L;
    return dedupe([at(0, o), at(a1, o), at(a1 + Math.abs(c.v - o), c.v), at(a2 - Math.abs(f.b - c.v), c.v), at(a2, f.b), at(f.L, f.b)]);
  }
  const a = l.R + c.v, B = Math.abs(f.b - o);
  return dedupe([at(0, o), at(a, o), at(a + B, f.b), at(f.L, f.b)]);
}

/* ---------- costs ---------- */
// The label's box of a dot: the same rule as layout.py shapes() (its first baseline LABEL_Y below the circle,
// CHAR_W per letter of the longer line, 2 more on each side), without the tag line under it, which is empty
// most of the time
function labelBox(d, k) {
  const half = Math.max.apply(null, d.lines.map(function (s) { return s.length; })) * k.charW / 2 + 2;
  const base = d.y + d.r + k.labelY;
  return [d.x - half, base - k.font * 0.8, d.x + half, base + (d.lines.length - 1) * k.lineH + 4];
}

// The point where segments ab and cd cross (not merely touch at a's end), or null
function crossing(a, b, c, d) {
  const rx = b[0] - a[0], ry = b[1] - a[1], sx = d[0] - c[0], sy = d[1] - c[1], den = rx * sy - ry * sx;
  if (Math.abs(den) < EPS) return null;
  const qx = c[0] - a[0], qy = c[1] - a[1], t = (qx * sy - qy * sx) / den, u = (qx * ry - qy * rx) / den;
  return t > EPS && t <= 1 && u > EPS && u <= 1 ? [a[0] + rx * t, a[1] + ry * t] : null;
}

// Segments ab and cd run (nearly) parallel, closer than gap, side by side for more than PARALLEL_RUN. Nearly: a
// straight line may be a few degrees off.
function alongside(a, b, c, d, gap) {
  const l = dist(a, b), m = dist(c, d);
  if (l < EPS || m < EPS) return false;
  const ux = (b[0] - a[0]) / l, uy = (b[1] - a[1]) / l;
  if (Math.abs(ux * (d[1] - c[1]) - uy * (d[0] - c[0])) / m > PARALLEL_SIN) return false;
  // where cd lies along ab (s) and beside it (h), at its two ends; between them h changes evenly
  const s0 = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy, s1 = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy;
  const h0 = (c[0] - a[0]) * uy - (c[1] - a[1]) * ux, h1 = (d[0] - a[0]) * uy - (d[1] - a[1]) * ux;
  let from = Math.max(0, Math.min(s0, s1)), to = Math.min(l, Math.max(s0, s1));
  if (Math.abs(h1 - h0) > EPS) {
    const k = (h1 - h0) / (s1 - s0), e0 = s0 + (-gap - h0) / k, e1 = s0 + (gap - h0) / k;
    from = Math.max(from, Math.min(e0, e1));
    to = Math.min(to, Math.max(e0, e1));
  } else if (Math.abs(h0) >= gap) return false;
  return to - from > PARALLEL_RUN;
}

// The first runs of two lines that leave the hub by the same side lie side by side at their ports' spacing by
// design (setPorts()): that is not lying along each other
function sameSide(p, q) {
  const u = [p[1][0] - p[0][0], p[1][1] - p[0][1]], v = [q[1][0] - q[0][0], q[1][1] - q[0][1]];
  const sign = function (x) { return x > EPS ? 1 : x < -EPS ? -1 : 0; };
  return (!sign(u[0]) || !sign(u[1])) && sign(u[0]) === sign(v[0]) && sign(u[1]) === sign(v[1]);
}

// How close segment ab comes to the point c
function segDist(a, b, c) {
  const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
  const t = l2 ? Math.max(0, Math.min(1, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / l2)) : 0;
  return Math.hypot(a[0] + dx * t - c[0], a[1] + dy * t - c[1]);
}

// The fractions [t0, t1] of segment ab that lie in the box [x0, y0, x1, y1] (Liang-Barsky clipping); null: none
function clipBox(a, b, box) {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const p = [-dx, dx, -dy, dy], q = [a[0] - box[0], box[2] - a[0], a[1] - box[1], box[3] - a[1]];
  let t0 = 0, t1 = 1;
  for (let i = 0; i < 4; i++) {
    if (!p[i]) { if (q[i] < 0) return null; continue; }
    const r = q[i] / p[i];
    if (p[i] < 0) { if (r > t1) return null; t0 = Math.max(t0, r); } else { if (r < t0) return null; t1 = Math.min(t1, r); }
  }
  return [t0, t1];
}

function inBox(p, box) { return p[0] > box[0] && p[0] < box[2] && p[1] > box[1] && p[1] < box[3]; }

// What a candidate (its drawn geo) costs against the map, whatever the other lines do. Running over another dot,
// closer than DOT_CLEAR to its circle, reads as a link to it: COST.dot. A label right under a dot names that dot
// just as the dot does, so a corner in another label or within NEAR_DOT of its dot's circle, a run of more than
// LABEL_RUN through its text, or a pair's colour change that finds no place clear of them (halves()) reads as a
// link of that topic: COST.mislead. Merely crossing a label costs COST.label, more than any two shapes differ.
function mapCost(geo, obstacles) {
  const line = geo.line, turns = line.slice(1, -1);
  let cost = geo.clean ? 0 : COST.mislead;
  obstacles.forEach(function (o) {
    let over = false, hit = false, inside = 0;
    for (let i = 1; i < line.length; i++) {
      const a = line[i - 1], b = line[i], c = clipBox(a, b, o.box);
      over = over || segDist(a, b, [o.x, o.y]) < o.r + DOT_CLEAR;
      if (c) { hit = true; inside += (c[1] - c[0]) * dist(a, b); }
    }
    const near = turns.some(function (p) { return inBox(p, o.box) || dist(p, [o.x, o.y]) < o.r + NEAR_DOT; });
    if (over) cost += COST.dot;
    if (near || inside > LABEL_RUN) cost += COST.mislead;
    if (hit) cost += COST.label;
  });
  return cost;
}

// What two candidates (of different lines) cost each other: every crossing outside the hub's halo; lying on each
// other (closer than ON_LINE), as much, since the two then read as one; else running along each other closer than
// PARALLEL_GAP, where at a glance one seems to go where the other goes, except two lines routed from the ports of
// one side on their first runs
function pairCost(c, d, hub) {
  const p = c.geo.line, q = d.geo.line, ports = c.kind !== 'straight' && d.kind !== 'straight' && sameSide(p, q);
  let cost = 0, along = false, on = false;
  for (let i = 1; i < p.length; i++) {
    for (let j = 1; j < q.length; j++) {
      const a = p[i - 1], b = p[i], e = q[j - 1], f = q[j], x = crossing(a, b, e, f);
      if (x && dist(x, [hub.x, hub.y]) >= hub.r + HALO) cost += COST.cross;
      if (!on && alongside(a, b, e, f, PARALLEL_GAP)) {
        on = alongside(a, b, e, f, ON_LINE);
        along = along || !(i === 1 && j === 1 && ports);
      }
    }
  }
  return cost + (on ? COST.cross : along ? COST.parallel : 0);
}

// What a straight line to T (frame f) costs by how far its slope lies from the nearest multiple of 45 degrees:
// a tenth per degree, so within SLOPE_FREE degrees, where it reads as a run or a diagonal, less than one corner
// (an exact run or diagonal costs nothing); beyond that it rises steeply, so a degree more already costs more
// than a clean elbow, and then ever more slowly, to COST.straight more at 22.5 degrees, the furthest it can be
function straightCost(f) {
  const deg = Math.atan2(Math.abs(f.b), f.L) * 180 / Math.PI, off = Math.min(deg, 45 - deg);
  return off / 10 + COST.straight * Math.sqrt(Math.max(0, (off - SLOPE_FREE) / (22.5 - SLOPE_FREE)));
}

/* ---------- the search ---------- */
// pref and the values every STEP over [lo, hi] (at most about MAX_CANDIDATES of them), hi included
function spread(lo, hi, pref) {
  const step = Math.max(STEP, (hi - lo) / MAX_CANDIDATES), vs = [pref];
  for (let v = lo; v < hi; v += step) vs.push(v);
  vs.push(hi);
  return vs.filter(function (v, i) { return vs.indexOf(v) === i; });
}

// The candidates of the line l, each {kind, v, geo, base}: geo is what is drawn (drawn()), base its cost against
// the map and the cost of its shape. The straight line comes first.
function candidatesOf(l, hub, obstacles) {
  const main = { f: l.f, o: l.o, R: l.R }, cs = [{ kind: 'straight', v: null, way: main, own: straightCost(l.f) }];
  if (l.hi >= l.lo) {
    const pref = Math.min(Math.max(l.qmax / 2, l.lo), l.hi);
    spread(l.lo, l.hi, pref).forEach(function (q) { cs.push({ kind: 'bend', v: q, way: main, own: COST.shift * Math.abs(q - pref) }); });
    // a detour's diagonals cross |c - o| and |b - c| between the first run's ARROW_L-room and a run of ARROW_L at T
    const room = l.f.L - l.R - l.lo - l.RT - ARROW_L, lo = Math.min(l.o, l.f.b), hi = Math.max(l.o, l.f.b);
    DETOURS.forEach(function (e) {
      if (hi - lo + 2 * e > room) return;
      cs.push({ kind: 'detour', v: hi + e, way: main, own: COST.detour + COST.shift * e });
      cs.push({ kind: 'detour', v: lo - e, way: main, own: COST.detour + COST.shift * e });
    });
  }
  [main, l.other].forEach(function (way) {
    const dmax = way ? elbowMax(l, way) : -1;
    if (dmax < 0) return;
    spread(0, dmax, dmax / 2).forEach(function (d) {
      cs.push({ kind: 'elbow', v: d, way: way, own: COST.elbow + COST.shift * Math.abs(d - dmax / 2) });
    });
  });
  const out = [];
  (l.kept ? cs.slice(0, 1) : cs).forEach(function (c) {
    const geo = drawn(shapeOf(l, hub, c), l, hub, c.way, obstacles);
    if (!geo) return;
    const turns = geo.line.length - 2;   // cutLine() leaves only real corners between the ends
    out.push({ kind: c.kind, v: c.v, geo: geo, base: mapCost(geo, obstacles) + COST.corner * turns + c.own });
  });
  return out;
}

// What the candidate c of the line l costs against the map and the picks of the lines ls, other than l and skip
function costOf(l, c, ls, hub, skip) {
  let cost = c.base;
  ls.forEach(function (o) { if (o !== l && o !== skip && o.pick) cost += pairCost(c, o.pick, hub); });
  return cost;
}

// The cheapest candidate of l against the chosen lines of the others (ties: the first in its list)
function choose(l, others, hub) {
  let best = null, bestCost = 0;
  l.cands.forEach(function (c) {
    const cost = costOf(l, c, others, hub, null);
    if (!best || cost < bestCost - EPS) { best = c; bestCost = cost; }
  });
  l.pick = best;
}

// One start of the search: the lines placed in their order, each against those placed before it, or all straight
// (each its straight line, else its cheapest candidate); then every line placed again against all the others,
// PASSES - 1 times. Returns the total cost of the picks.
function settle(order, hub, straight) {
  const done = [];
  order.forEach(function (l) {
    l.pick = null;
    if (straight) l.pick = l.cands[0].kind === 'straight' ? l.cands[0] : null;
  });
  order.forEach(function (l) { if (!l.pick) choose(l, done, hub); done.push(l); });
  for (let pass = 1; pass < PASSES; pass++) order.forEach(function (l) { if (l.cands.length > 1) choose(l, order, hub); });
  let total = 0;
  order.forEach(function (l, i) {
    total += l.pick.base;
    for (let j = i + 1; j < order.length; j++) total += pairCost(l.pick, order[j].pick, hub);
  });
  return total;
}

// Each line that costs more than UNHAPPY is moved together with each other line that is in the way of one of its
// cheaper candidates (which alone costs less than the line now does, and that line's pick costs it something):
// the cheapest pair of their candidates against the picks of the rest (sums that cannot beat the present pair
// skip the pair's own cost). The lines in the way of none are left out: moving them along seldom helps, and on a
// crowded hub it takes most of the time.
function pairMoves(ls, hub) {
  ls.forEach(function (a) {
    const now = costOf(a, a.pick, ls, hub, null);
    if (now <= UNHAPPY) return;
    const better = a.cands.filter(function (c) { return c.base < now - EPS; });
    ls.forEach(function (b) {
      if (b === a || !better.some(function (c) { return pairCost(c, b.pick, hub) > 0; })) return;
      const ca = a.cands.map(function (c) { return costOf(a, c, ls, hub, b); });
      const cb = b.cands.map(function (c) { return costOf(b, c, ls, hub, a); });
      let best = ca[a.cands.indexOf(a.pick)] + cb[b.cands.indexOf(b.pick)] + pairCost(a.pick, b.pick, hub);
      let pa = a.pick, pb = b.pick;
      a.cands.forEach(function (x, i) {
        b.cands.forEach(function (y, j) {
          if (ca[i] + cb[j] >= best - EPS) return;
          const cost = ca[i] + cb[j] + pairCost(x, y, hub);
          if (cost < best - EPS) { best = cost; pa = x; pb = y; }
        });
      });
      a.pick = pa; b.pick = pb;
    });
  });
}

// One search over the lines: their ports, their candidates, the two starts, the pair moves; leaves each line's pick
function search(live, hub, boxes, k) {
  live.forEach(function (l) { l.pick = null; });
  setPorts(live, hub);
  const reach = portReach(live);
  live.forEach(function (l) {
    l.other = otherWay(hub, l.f, k, reach);
    l.cands = candidatesOf(l, hub, boxes.filter(function (o) { return o.id !== hub.id && o.id !== l.n.id; }));
  });
  const placed = live.filter(function (l) { return l.cands.length; }).sort(function (p, q) {
    return p.cands.length - q.cands.length || (p.n.id < q.n.id ? -1 : p.n.id > q.n.id ? 1 : 0);
  });
  const first = settle(placed, hub, false), picks = placed.map(function (l) { return l.pick; });
  if (settle(placed, hub, true) > first - EPS) placed.forEach(function (l, i) { l.pick = picks[i]; });
  pairMoves(placed, hub);
}

// The routes of the hub's links, one for each neighbour, in their order: {id, kind, straight, line, parts} (kind:
// 'bend', 'elbow', 'detour' or 'straight'; line and parts: see drawn()), or null where no line is drawn (T on the
// hub or almost touching its halo).
//   hub:  {id, x, y, r, lines}, lines being its label's lines (MapCanvas.js wrapLabel)
//   nbrs: [{id, x, y, r, lines, out, in}], out the mode of the hub's link to T, in that of T's link to the hub
//         (null: none)
//   dots: every dot of the map, {id, x, y, r, lines}; their circles and labels are what lines should not cross
//   k:    the sizes of constants.js the label boxes need: {labelY, lineH, font, charW}
export function routeLinks(hub, nbrs, dots, k) {
  const boxes = dots.map(function (d) { return { id: d.id, x: d.x, y: d.y, r: d.r, box: labelBox(d, k) }; });
  const lines = nbrs.map(function (n) {
    const f = frameOf(hub, n);
    if (!f || (!n.out && !n.in)) return null;
    const l = { n: n, f: f, R: hubStop(hub, f, k), RT: n.r + DOT_STOP, o: 0, pick: null };
    setRange(l);
    return l;
  });
  const live = lines.filter(Boolean);
  search(live, hub, boxes, k);
  // On a side whose ports were shifted for an aligned neighbour (setPorts), the others crowd on one side of the
  // axis. A line the search drew straight from the hub's centre, well off the axis, never used its port: it keeps
  // its straight line and gives the port back, and the lines are placed once more with more room between them.
  const freed = live.filter(function (l) { return l.shifted && !l.straight && l.pick && l.pick.kind === 'straight' && offAxis(l, hub); });
  if (freed.length) {
    freed.forEach(function (l) { l.straight = l.kept = true; });
    search(live, hub, boxes, k);
  }
  return lines.map(function (l) {
    return l && l.pick ? { id: l.n.id, kind: l.pick.kind, straight: l.pick.kind === 'straight', line: l.pick.geo.line, parts: l.pick.geo.parts } : null;
  });
}
