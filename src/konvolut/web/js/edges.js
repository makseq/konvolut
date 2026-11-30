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
//   a straight line runs from the hub's centre to T's: the last resort, where nothing else fits or every other
//     shape runs over a dot or another line.
// A run that ends in an arrowhead keeps ARROW_L beyond the stop, so the arrowhead lies on the run and points at
// its dot.
//
// The ports. The lines of one side lie SPREAD apart along it, centred, in the order of their neighbours' bearings
// as seen from the hub (ties by id), so they do not cross where they leave it; with many lines the spacing shrinks
// so that all of them stay within the hub's selection ring (r + SIDE_ROOM). A line that can only be straight near
// the side's axis keeps a place among them, so they do not lie on it where they leave the hub.
//
// The search. Each line gets candidates (the bends' q every STEP over its range, the elbows' d likewise, a few
// detours, the straight line), and each candidate a cost: COST.cross for every crossing with another line,
// COST.dot for every other dot whose circle (r + DOT_CLEAR) it passes through, COST.label for every other label it
// crosses, COST.parallel when it lies along another line closer than PARALLEL_GAP for more than PARALLEL_RUN, and
// what its shape costs: COST.shift for every unit away from the preferred q or d, COST.elbow, COST.detour or
// COST.straight. A line over a dot costs more than any shape, since it reads as a link to that dot. The search
// starts twice, from the lines placed one by one, those with the fewest candidates first, each taking its cheapest
// candidate against the lines placed so far, and from every line straight (straight lines never cross each other);
// each time every line is placed again against all the others, PASSES - 1 more times, and the cheaper result is
// kept. Then a line that
// still costs more than UNHAPPY is moved together with each other line, all pairs of their candidates, since one
// line alone cannot leave a place where each blocks the other's better way. The same map always gives the same
// lines; nothing is guaranteed: a map can be arranged so that a crossing or a line over a dot remains.

export const ARROW_L = 10, ARROW_SINK = 6;   // the arrowhead's length; the line ends ARROW_SINK before its tip
const HALO = 13;            // a line out of the hub starts at the edge of its halo, which hides what lies under it
const HUB_STOP = 16;        // an arrow into the hub stops this far beyond its circle, outside the halo,
const UNDER_LABEL = 8;      // or, coming from below, this far under its label's last baseline
const DOT_STOP = 6;         // an arrow into T stops this far beyond T's circle
const LINE_OFF = 3;         // a line out of T starts this far beyond T's circle
const SIDE_ROOM = 6, SPREAD = 10;
const STEP = 8, MAX_CANDIDATES = 40, PASSES = 3;
const COST = { cross: 1000, dot: 600, label: 100, parallel: 50, shift: 0.5, elbow: 30, detour: 120, straight: 150 };
const DOT_CLEAR = 5, PARALLEL_GAP = 5, PARALLEL_RUN = 10;
const DETOURS = [20, 40, 60, 80];   // how far a detour's middle run lies beyond o and b
const UNHAPPY = 60;                 // a line that costs more is moved together with each other line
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

// The two halves of a pair's line (hub end first): split at the middle of the segment that holds the line's
// midpoint, so no corner lies at the split, yet ARROW_L + 2 from either end, so each half holds its arrowhead.
// Each half runs from the split to its own tip.
function halves(line, n) {
  const total = lengthOf(line);
  let s = 0, at = total / 2;
  for (let i = 0; i < line.length - 1; i++) {
    const l = dist(line[i], line[i + 1]);
    if (s + l >= total / 2) { at = s + l / 2; break; }
    s += l;
  }
  at = Math.min(Math.max(at, ARROW_L + 2), total - ARROW_L - 2);
  const p = placeAt(line, at), mid = pointAt(line, p);
  const toT = dedupe([mid].concat(line.slice(p.i + 1)));
  const toHub = dedupe([mid].concat(line.slice(0, p.i + 1).reverse()));
  return [part(toT, 'out', n.out), part(toHub, 'in', n.in)];
}

// What is drawn of the polyline pts (from the hub to T) of the line l leaving the hub by the way w (its frame f
// and stop R): {line, parts}, where line is everything drawn as one polyline from the hub's end to T's (the search
// measures it) and parts are the drawn pieces; null when nothing is left. A pair's line runs from arrow stop to
// arrow stop; when it is too short for two arrowheads, only "the hub looks at T" is drawn, as a single link.
function drawn(pts, l, hub, w) {
  const n = l.n;
  if (n.out && n.in) {
    const line = cutLine(pts, hub, w.R, w.f.below, n, n.r + DOT_STOP);
    if (line && lengthOf(line) >= 2 * ARROW_L + 4) return { line: line, parts: halves(line, n) };
  }
  if (n.out) {
    const line = cutLine(pts, hub, hub.r + HALO, false, n, n.r + DOT_STOP);
    return line && { line: line, parts: [part(line, 'out', n.out)] };
  }
  const line = cutLine(pts, hub, w.R, w.f.below, n, n.r + LINE_OFF);
  return line && { line: line, parts: [part(line.slice().reverse(), 'in', n.in)] };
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
function setPorts(lines, hub) {
  for (let again = true; again;) {
    const sides = Object.create(null);
    lines.forEach(function (l) {
      if (l.straight && Math.abs(l.f.b / l.f.L) * (hub.r + HALO) > hub.r + SIDE_ROOM) return;
      const k = (l.f.across ? 'x' : 'y') + l.f.g;
      (sides[k] = sides[k] || []).push(l);
    });
    Object.keys(sides).forEach(function (k) {
      const list = sides[k].sort(function (p, q) {
        return p.f.b / p.f.L - q.f.b / q.f.L || (p.n.id < q.n.id ? -1 : p.n.id > q.n.id ? 1 : 0);
      });
      const gap = list.length > 1 ? Math.min(SPREAD, 2 * (hub.r + SIDE_ROOM) / (list.length - 1)) : 0;
      list.forEach(function (l, i) { l.o = (i - (list.length - 1) / 2) * gap; });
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

// Segments ab and cd run parallel, closer than PARALLEL_GAP, side by side for more than PARALLEL_RUN
function alongside(a, b, c, d) {
  const l = dist(a, b), m = dist(c, d);
  if (l < EPS || m < EPS) return false;
  const ux = (b[0] - a[0]) / l, uy = (b[1] - a[1]) / l;
  if (Math.abs(ux * (d[1] - c[1]) - uy * (d[0] - c[0])) / m > 1e-6) return false;
  if (Math.abs((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) >= PARALLEL_GAP) return false;
  const s = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy, e = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy;
  return Math.min(l, Math.max(s, e)) - Math.max(0, Math.min(s, e)) > PARALLEL_RUN;
}

// How close segment ab comes to the point c
function segDist(a, b, c) {
  const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
  const t = l2 ? Math.max(0, Math.min(1, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / l2)) : 0;
  return Math.hypot(a[0] + dx * t - c[0], a[1] + dy * t - c[1]);
}

// Segment ab meets the box [x0, y0, x1, y1] (Liang-Barsky clipping)
function hitsBox(a, b, box) {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const p = [-dx, dx, -dy, dy], q = [a[0] - box[0], box[2] - a[0], a[1] - box[1], box[3] - a[1]];
  let t0 = 0, t1 = 1;
  for (let i = 0; i < 4; i++) {
    if (!p[i]) { if (q[i] < 0) return false; continue; }
    const r = q[i] / p[i];
    if (p[i] < 0) { if (r > t1) return false; t0 = Math.max(t0, r); } else { if (r < t0) return false; t1 = Math.min(t1, r); }
  }
  return true;
}

function anySegment(pts, test) {
  for (let i = 1; i < pts.length; i++) if (test(pts[i - 1], pts[i])) return true;
  return false;
}

// What a candidate costs against the map, whatever the other lines do: the other dots and labels it runs over
function mapCost(line, obstacles) {
  let cost = 0;
  obstacles.forEach(function (o) {
    if (anySegment(line, function (a, b) { return segDist(a, b, [o.x, o.y]) < o.r + DOT_CLEAR; })) cost += COST.dot;
    if (anySegment(line, function (a, b) { return hitsBox(a, b, o.box); })) cost += COST.label;
  });
  return cost;
}

// What two drawn lines cost each other: their crossings outside the hub's halo, and lying along each other
function pairCost(p, q, hub) {
  let cost = 0, along = false;
  for (let i = 1; i < p.length; i++) {
    for (let j = 1; j < q.length; j++) {
      const x = crossing(p[i - 1], p[i], q[j - 1], q[j]);
      if (x && dist(x, [hub.x, hub.y]) >= hub.r + HALO) cost += COST.cross;
      along = along || alongside(p[i - 1], p[i], q[j - 1], q[j]);
    }
  }
  return cost + (along ? COST.parallel : 0);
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
  const main = { f: l.f, o: l.o, R: l.R }, cs = [{ kind: 'straight', v: null, way: main, own: COST.straight }];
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
  cs.forEach(function (c) {
    const geo = drawn(shapeOf(l, hub, c), l, hub, c.way);
    if (geo) out.push({ kind: c.kind, v: c.v, geo: geo, base: mapCost(geo.line, obstacles) + c.own });
  });
  return out;
}

// What the candidate c of the line l costs against the map and the picks of the lines ls, other than l and skip
function costOf(l, c, ls, hub, skip) {
  let cost = c.base;
  ls.forEach(function (o) { if (o !== l && o !== skip && o.pick) cost += pairCost(c.geo.line, o.pick.geo.line, hub); });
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
    for (let j = i + 1; j < order.length; j++) total += pairCost(l.pick.geo.line, order[j].pick.geo.line, hub);
  });
  return total;
}

// Each line that costs more than UNHAPPY is moved together with each other line: the cheapest pair of their
// candidates against the picks of the rest (sums that cannot beat the present pair skip the pair's own cost)
function pairMoves(ls, hub) {
  ls.forEach(function (a) {
    if (costOf(a, a.pick, ls, hub, null) <= UNHAPPY) return;
    ls.forEach(function (b) {
      if (b === a) return;
      const ca = a.cands.map(function (c) { return costOf(a, c, ls, hub, b); });
      const cb = b.cands.map(function (c) { return costOf(b, c, ls, hub, a); });
      let best = ca[a.cands.indexOf(a.pick)] + cb[b.cands.indexOf(b.pick)] + pairCost(a.pick.geo.line, b.pick.geo.line, hub);
      let pa = a.pick, pb = b.pick;
      a.cands.forEach(function (x, i) {
        b.cands.forEach(function (y, j) {
          if (ca[i] + cb[j] >= best - EPS) return;
          const cost = ca[i] + cb[j] + pairCost(x.geo.line, y.geo.line, hub);
          if (cost < best - EPS) { best = cost; pa = x; pb = y; }
        });
      });
      a.pick = pa; b.pick = pb;
    });
  });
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
  return lines.map(function (l) {
    return l && l.pick ? { id: l.n.id, kind: l.pick.kind, straight: l.pick.kind === 'straight', line: l.pick.geo.line, parts: l.pick.geo.parts } : null;
  });
}
