// The link routing of the map (src/konvolut/web/js/edges.js) on scenes with fixed coordinates. Run by
// tests/test_edges.py, or by hand: node tests/js/edges_test.mjs. Prints every failed check and exits with 1.
// The checks measure the returned polylines with their own geometry (a crossing counter, a parallel test), not
// with the module's cost function.
import { readFileSync } from 'node:fs';

const SRC = new URL('../../src/konvolut/web/js/edges.js', import.meta.url);
// edges.js has no imports, so it loads from its text whatever node makes of a .js file outside a package
const { routeLinks, ARROW_L, ARROW_SINK } = await import('data:text/javascript,' + encodeURIComponent(readFileSync(SRC, 'utf8')));

// the sizes of web/js/constants.js the routing needs (layout.py holds the same numbers)
const K = { labelY: 25, lineH: 14, font: 13, charW: 0.62 * 13 };
const HALO = 13, HUB_STOP = 16, DOT_STOP = 6, LINE_OFF = 3, SMALL = 6 * Math.sqrt(3);   // the smallest circle

const failures = [];
function check(ok, what) { if (!ok) failures.push(what); }

function dot(id, x, y, r, label) { return { id: id, x: x, y: y, r: r || SMALL, lines: [label || id] }; }

// Routes of the hub's links to ns; each neighbour links both ways unless it says otherwise (out / in: a mode or null)
function route(hub, ns, others) {
  const nbrs = ns.map(function (n) {
    return Object.assign({}, n, { out: n.out === undefined ? 'full_history' : n.out, in: n.in === undefined ? 'conclusions_only' : n.in });
  });
  return { hub: hub, nbrs: nbrs, routes: routeLinks(hub, nbrs, [hub].concat(nbrs, others || []), K) };
}

// The segments a route draws: each part's line and the piece from its end to its arrowhead's tip
function segments(rt) {
  const out = [];
  rt.parts.forEach(function (p) {
    const pts = p.pts.concat([p.tip]);
    for (let i = 1; i < pts.length; i++) out.push([pts[i - 1], pts[i]]);
  });
  return out;
}

function properCross(a, b, c, d) {
  const rx = b[0] - a[0], ry = b[1] - a[1], sx = d[0] - c[0], sy = d[1] - c[1], den = rx * sy - ry * sx;
  if (Math.abs(den) < 1e-12) return null;
  const qx = c[0] - a[0], qy = c[1] - a[1], t = (qx * sy - qy * sx) / den, u = (qx * ry - qy * rx) / den;
  return t > 1e-9 && t < 1 - 1e-9 && u > 1e-9 && u < 1 - 1e-9 ? [a[0] + rx * t, a[1] + ry * t] : null;
}

// Crossings between the drawn lines of different neighbours, leaving out what lies inside the hub's start circle
function crossings(sc) {
  const rs = sc.routes.filter(Boolean), hub = sc.hub, found = [];
  for (let i = 0; i < rs.length; i++) {
    for (let j = i + 1; j < rs.length; j++) {
      segments(rs[i]).forEach(function (s) {
        segments(rs[j]).forEach(function (q) {
          const x = properCross(s[0], s[1], q[0], q[1]);
          if (x && Math.hypot(x[0] - hub.x, x[1] - hub.y) > hub.r + HALO) found.push(rs[i].id + ' x ' + rs[j].id);
        });
      });
    }
  }
  return found;
}

// Two segments run side by side: parallel, closer than gap, along each other for more than run units
function sideBySide(a, b, c, d, gap, run) {
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]), ux = (b[0] - a[0]) / l, uy = (b[1] - a[1]) / l;
  const m = Math.hypot(d[0] - c[0], d[1] - c[1]);
  if (Math.abs(ux * (d[1] - c[1]) - uy * (d[0] - c[0])) > 1e-6 * m) return false;
  if (Math.abs((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) >= gap) return false;
  const s = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy, e = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy;
  return Math.min(l, Math.max(s, e)) - Math.max(0, Math.min(s, e)) > run;
}

// Two segments lie on each other: closer than 5, side by side for more than 1 unit
function onEachOther(a, b, c, d) { return sideBySide(a, b, c, d, 5, 1); }

// The label box of a dot, the rule of layout.py shapes(): CHAR_W per letter of its longer line and 2 more on each
// side, from its first baseline's tallest letters to 4 under its last line (the tag line under it left out)
function labelBox(d) {
  const half = Math.max.apply(null, d.lines.map(function (s) { return s.length; })) * K.charW / 2 + 2;
  const base = d.y + d.r + K.labelY;
  return [d.x - half, base - K.font * 0.8, d.x + half, base + (d.lines.length - 1) * K.lineH + 4];
}

function inBox(p, box) { return p[0] > box[0] && p[0] < box[2] && p[1] > box[1] && p[1] < box[3]; }

// How much of segment ab lies inside the box (Liang-Barsky clipping)
function lengthInside(a, b, box) {
  const dx = b[0] - a[0], dy = b[1] - a[1], p = [-dx, dx, -dy, dy], q = [a[0] - box[0], box[2] - a[0], a[1] - box[1], box[3] - a[1]];
  let t0 = 0, t1 = 1;
  for (let i = 0; i < 4; i++) {
    if (!p[i]) { if (q[i] < 0) return 0; continue; }
    if (p[i] < 0) t0 = Math.max(t0, q[i] / p[i]); else t1 = Math.min(t1, q[i] / p[i]);
  }
  return t1 > t0 ? (t1 - t0) * Math.hypot(dx, dy) : 0;
}

// The points where a route's drawn parts turn
function turns(rt) {
  const out = [];
  rt.parts.forEach(function (p) {
    const pts = p.pts.concat([p.tip]);
    for (let i = 1; i < pts.length - 1; i++) {
      const a = pts[i - 1], c = pts[i], b = pts[i + 1];
      if (Math.abs((c[0] - a[0]) * (b[1] - c[1]) - (c[1] - a[1]) * (b[0] - c[0])) > 1e-6) out.push(c);
    }
  });
  return out;
}

const near = function (a, b) { return Math.abs(a - b) < 0.01; };

// The checks every route must pass
function checkRoutes(name, sc) {
  const hub = sc.hub;
  sc.routes.forEach(function (rt, i) {
    const n = sc.nbrs[i], tag = name + ' ' + n.id;
    if (!rt) { failures.push(tag + ': no line'); return; }
    const all = [rt.line].concat(rt.parts.map(function (p) { return p.pts.concat([p.tip]); }));
    check(all.every(function (pts) { return pts.every(function (p) { return isFinite(p[0]) && isFinite(p[1]); }); }), tag + ': NaN');
    if (!rt.straight) {
      all.forEach(function (pts) {
        for (let k = 1; k < pts.length; k++) {
          const dx = Math.abs(pts[k][0] - pts[k - 1][0]), dy = Math.abs(pts[k][1] - pts[k - 1][1]);
          check(dx < 1e-6 || dy < 1e-6 || Math.abs(dx - dy) < 1e-6, tag + ': a part neither straight across, up nor at 45 degrees');
        }
      });
    }
    // the parts: "out" ends at T, "in" at the hub; the line ends ARROW_SINK before the tip
    const outs = rt.parts.filter(function (p) { return p.look === 'out'; }), ins = rt.parts.filter(function (p) { return p.look === 'in'; });
    check(outs.length === (n.out ? 1 : 0), tag + ': ' + outs.length + ' parts towards T');
    const pair = n.out && n.in && rt.parts.length === 2;
    check(ins.length === (n.in && (pair || !n.out) ? 1 : 0), tag + ': ' + ins.length + ' parts towards the hub');
    rt.parts.forEach(function (p) {
      const end = p.pts[p.pts.length - 1], u = [(p.tip[0] - end[0]) / ARROW_SINK, (p.tip[1] - end[1]) / ARROW_SINK];
      check(near(Math.hypot(u[0], u[1]), 1), tag + ': the line does not end ' + ARROW_SINK + ' before its tip');
      check(p.mode === (p.look === 'out' ? n.out : n.in), tag + ': a part with the mode of the other direction');
      const at = p.look === 'out' ? n : hub;
      const toC = [at.x - p.tip[0], at.y - p.tip[1]], ahead = toC[0] * u[0] + toC[1] * u[1];
      const beside = Math.abs(toC[0] * u[1] - toC[1] * u[0]);
      check(ahead > 0, tag + ': arrow ' + p.look + ' points away from its dot');
      check(beside <= (p.look === 'out' ? n.r : hub.r + 6) + 1e-6, tag + ': arrow ' + p.look + ' passes ' + beside.toFixed(1) + ' beside its dot');
      const d = Math.hypot(toC[0], toC[1]);
      if (p.look === 'out') check(near(d, n.r + DOT_STOP), tag + ': tip at ' + d.toFixed(2) + ' from T, not on its stop circle');
      else {
        const under = hub.r + K.labelY + (hub.lines.length - 1) * K.lineH + 8;
        check(near(d, hub.r + HUB_STOP) || (n.y > hub.y && near(p.tip[1] - hub.y, under)),
          tag + ': tip at ' + d.toFixed(2) + ' from the hub, neither outside its halo nor under its label');
      }
    });
    if (pair) {
      check(near(rt.parts[0].pts[0][0], rt.parts[1].pts[0][0]) && near(rt.parts[0].pts[0][1], rt.parts[1].pts[0][1]),
        tag + ': the halves of a pair do not meet');
    }
  });
  const x = crossings(sc);
  check(!x.length, name + ': lines cross: ' + x.join(', '));
}

const hub = dot('hub', 0, 0, 14);

// (a) four neighbours, two of them where no routed line fits (near the hub's diagonal, or close)
const a = [dot('n1', 50, 40), dot('n2', 200, 90), dot('n3', 0, 200), dot('n4', 150, 155)];
checkRoutes('(a)', route(hub, a));
checkRoutes('(a) one way out', route(hub, a.map(function (n) { return Object.assign({}, n, { in: null }); })));
checkRoutes('(a) one way in', route(hub, a.map(function (n) { return Object.assign({}, n, { out: null }); })));

// (b) two neighbours with the same coordinate across: their lines must not lie on each other
const b = route(hub, [dot('n1', 160, 60), dot('n2', 300, 60)]);
checkRoutes('(b)', b);
segments(b.routes[0]).forEach(function (s) {
  segments(b.routes[1]).forEach(function (q) { check(!onEachOther(s[0], s[1], q[0], q[1]), '(b): the lines lie on each other'); });
});

// (c) fourteen neighbours on a ring, pairs and single links of each direction
const ring = [];
for (let i = 0; i < 14; i++) {
  const t = i * 2 * Math.PI / 14;
  ring.push(dot('r' + (i < 10 ? '0' : '') + i, Math.round(220 * Math.cos(t)), Math.round(220 * Math.sin(t)), SMALL, 'Ring topic ' + i));
}
checkRoutes('(c)', route(hub, ring));
checkRoutes('(c) mixed', route(hub, ring.map(function (n, i) {
  return Object.assign({}, n, i % 3 === 1 ? { in: null } : i % 3 === 2 ? { out: null, in: 'occasional_reference' } : {});
})));
check(JSON.stringify(route(hub, ring).routes) === JSON.stringify(route(hub, ring).routes), '(c): two runs give different lines');

// (d) a pair 60 apart: too short for two arrowheads, so only "the hub looks at T" is drawn, as a single link
const d = route(hub, [dot('n1', 60, 0)]);
checkRoutes('(d)', d);
const dp = d.routes[0] && d.routes[0].parts;
check(dp && dp.length === 1 && dp[0].look === 'out', '(d): not a single line towards T');
if (dp && dp.length === 1) {
  const s = dp[0].pts[0], dist = Math.hypot(s[0], s[1]);
  check(near(dist, hub.r + HALO) || near(Math.hypot(dp[0].tip[0] - s[0], dp[0].tip[1] - s[1]), ARROW_L),
    '(d): the line starts ' + dist.toFixed(2) + ' from the hub, neither at its halo nor an arrowhead before its tip');
}

// a pair far apart: two halves, of the two colours and strokes, that meet in the middle
const far = route(hub, [dot('n1', 300, 0)]);
checkRoutes('(far)', far);
check(far.routes[0] && far.routes[0].parts.length === 2, '(far): a pair is not drawn in two halves');

// a single link out of the hub starts at its halo; one out of T starts LINE_OFF beyond T's circle
const single = route(hub, [Object.assign(dot('n1', 200, 30), { in: null }), Object.assign(dot('n2', -200, 30), { out: null })]);
checkRoutes('(single)', single);
if (single.routes[0]) {
  const s = single.routes[0].parts[0].pts[0];
  check(near(Math.hypot(s[0], s[1]), hub.r + HALO), '(single): a line out of the hub does not start at its halo');
}
if (single.routes[1]) {
  const s = single.routes[1].parts[0].pts[0];
  check(near(Math.hypot(s[0] + 200, s[1] - 30), SMALL + LINE_OFF), '(single): a line out of T does not start beside T');
}

// below the hub: the arrow into the hub stops under its label; right under the label it stops outside the halo
const below = route(hub, [dot('n1', 10, 200), dot('n2', -40, 50, SMALL)]);
checkRoutes('(below)', below);

// on the hub's axis, on its diagonal, and a dot in the way of a straight run
checkRoutes('(axis and diagonal)', route(hub, [dot('n1', 240, 0), dot('n2', 0, -240), dot('n3', 170, 170), dot('n4', -170, -170)]));
// a dot on the way the preferred shape would take: the line goes round it
const blocked = route(hub, [dot('n1', 300, 60)], [dot('x', 156, 30)]);
checkRoutes('(blocked)', blocked);
if (blocked.routes[0]) {
  segments(blocked.routes[0]).forEach(function (s) {
    const dx = s[1][0] - s[0][0], dy = s[1][1] - s[0][1];
    const t = Math.max(0, Math.min(1, ((156 - s[0][0]) * dx + (30 - s[0][1]) * dy) / (dx * dx + dy * dy)));
    check(Math.hypot(s[0][0] + dx * t - 156, s[0][1] + dy * t - 30) > SMALL + 5, '(blocked): the line runs over the dot in its way');
  });
}

// (e) three neighbours whose preferred shapes cross: the search finds lines that do not
checkRoutes('(e)', route(hub, [dot('n0', 300, -120), dot('n1', 160, -60), dot('n2', 160, -180)]));

// (f) a dot right in the way of a line along the hub's axis, with its label: the line steps round it (a detour)
const hub2 = Object.assign(dot('hub', 0, 0, SMALL), { lines: ['Hub with', 'two lines'] });
const inWay = Object.assign(dot('n1', -5, 175, SMALL), { lines: ['A topic in', 'the way'], in: null });
const behind = route(hub2, [inWay, Object.assign(dot('n2', -6, 318, SMALL), { out: null })]);
checkRoutes('(f)', behind);
if (behind.routes[1]) {
  check(behind.routes[1].kind === 'detour', '(f): the line behind the dot is a ' + behind.routes[1].kind + ', not a detour');
  segments(behind.routes[1]).forEach(function (s) {
    const dx = s[1][0] - s[0][0], dy = s[1][1] - s[0][1];
    const t = Math.max(0, Math.min(1, ((-5 - s[0][0]) * dx + (175 - s[0][1]) * dy) / (dx * dx + dy * dy)));
    check(Math.hypot(s[0][0] + dx * t + 5, s[0][1] + dy * t - 175) > SMALL + 5, '(f): the line runs over the dot in its way');
  });
}

// (g) neighbours 7 to 8 degrees off the hub's diagonal, where a bend has no room: elbows, at 0, 45 or 90 degrees,
// not straight
const diag = route(hub2, [dot('n1', 169, 132), dot('n2', 160, 210, SMALL, 'x'), dot('n3', -150, -190)]);
checkRoutes('(g)', diag);
diag.routes.forEach(function (rt, i) {
  check(!rt || rt.kind === 'elbow', '(g) ' + diag.nbrs[i].id + ': a ' + (rt && rt.kind) + ', not an elbow');
});

// (h) a pair whose elbow would run under a third dot, through its label: a label right under a dot names that dot
// as the dot does, so the pair's line has no corner and no change of colour in that label and does not run along
// its text
const archive = Object.assign(dot('x', 120, -22, SMALL), { lines: ['Archive', 'old notes'], in: null });
const below3 = Object.assign(dot('t', 170, 130, SMALL), { lines: ['A topic name', 'below it'] });
const under = route(hub2, [below3, archive, dot('v', 100, 196, SMALL, 'Short'),
  Object.assign(dot('z', 176, 252, SMALL, 'Another topic'), { in: null })]);
checkRoutes('(h)', under);
if (under.routes[0]) {
  const box = labelBox(archive), rt = under.routes[0];
  check(!turns(rt).some(function (p) { return inBox(p, box); }), '(h): the line to t turns in the label under x');
  check(!(rt.parts.length === 2 && inBox(rt.parts[0].pts[0], box)), '(h): the line to t changes colour in the label under x');
  const run = segments(rt).reduce(function (s, q) { return s + lengthInside(q[0], q[1], box); }, 0);
  check(run <= 20, '(h): the line to t runs ' + run.toFixed(0) + ' along the text of the label under x');
}

// (i) a neighbour exactly on the hub's diagonal and one 4 degrees off it, with nothing in the way: one straight
// line each, the calmest line there is
const straight = route(hub, [dot('n1', 200, 200), dot('n2', -170, 196)]);
checkRoutes('(i)', straight);
straight.routes.forEach(function (rt, i) {
  check(rt && rt.straight && rt.line.length === 2, '(i) ' + straight.nbrs[i].id + ': a ' + (rt && rt.kind) + ', not one straight line');
});

// (j) two neighbours below the hub whose lines' diagonals could lie 5 apart: no parts of the two lines run side by
// side closer than 8 for more than 10 (their first runs out of the hub lie 10 apart, at their ports)
const twoBelow = route(hub2, [Object.assign(dot('p1', 20, 170, SMALL), { lines: ['Some topic', 'lower'] }),
  Object.assign(dot('p2', 40, 240, SMALL, 'Another topic'), { in: null })]);
checkRoutes('(j)', twoBelow);
if (twoBelow.routes[0] && twoBelow.routes[1]) {
  segments(twoBelow.routes[0]).forEach(function (s) {
    segments(twoBelow.routes[1]).forEach(function (q) {
      check(!sideBySide(s[0], s[1], q[0], q[1], 8, 10), '(j): the two lines run side by side closer than 8');
    });
  });
}

// (k) a neighbour in the hub's row (or column) of the grid, with another line leaving the same side: the aligned
// line runs straight from centre to centre, every point of it on the hub's axis, so two aligned dots look aligned
// (the labels have the lengths of a real case where the line used to step: they decide what a straight run passes)
const rowHub = Object.assign(dot('hub', 0, 0), { lines: ['Topic ab', 'its name'] });
const rowT = Object.assign(dot('t', 200, 0), { lines: ['Neighbor', 'in rows'] });
const rowU = Object.assign(dot('u', 480, -260), { lines: ['Some t', 'another'], out: null });
const rowW = Object.assign(dot('w', 0, -180), { lines: ['A long name1', 'of it'], in: null });
const rowScenes = {
  '(k) row': [route(rowHub, [Object.assign({}, rowT, { in: null }), rowU, rowW]), 1],
  '(k) row, a pair': [route(rowHub, [Object.assign({}, rowT, { x: 260 }), rowU]), 1],
  '(k) row, other side first': [route(hub2, [Object.assign(dot('u', 300, 120), { in: null }), dot('t', 260, 0)]), 1],
  '(k) column': [route(hub2, [dot('t', 0, 220), Object.assign(dot('u', 160, 300), { out: null })]), 0],
};
// a crowded side: besides the aligned dot, one above and three below on the hub's right side, one of them on its
// diagonal (drawn straight from the centre, so it gives its port back): the lines below do not squeeze together
const crowdHub = Object.assign(dot('hub', 0, 0), { lines: ['A long name1', 'of it'] });
rowScenes['(k) crowded side'] = [route(crowdHub, [Object.assign(dot('t', 200, 0), { lines: ['Neighbor', 'in rows'] }),
  Object.assign(dot('d', 200, 200), { lines: ['Diagonal', 'one'] }),
  Object.assign(dot('r1', 480, 80), { lines: ['Name, lots of', 'words here'], out: null }),
  Object.assign(dot('r2', 480, 240), { lines: ['Further'], out: null }),
  Object.assign(dot('u', 480, -160), { lines: ['Some t', 'another'] })]), 1];
Object.keys(rowScenes).forEach(function (name) {
  const sc = rowScenes[name][0], axis = rowScenes[name][1];   // 1: the row (y), 0: the column (x)
  checkRoutes(name, sc);
  const i = sc.nbrs.findIndex(function (n) { return n.id === 't'; }), rt = sc.routes[i];
  const off = rt ? Math.max.apply(null, segments(rt).flat().map(function (p) { return Math.abs(p[axis]); })) : NaN;
  check(rt && off < 0.01, name + ': the line to the aligned dot strays ' + (rt ? off.toFixed(1) : '?') + ' off the axis');
  sc.routes.forEach(function (p, i) {
    sc.routes.forEach(function (q, j) {
      if (j <= i || !p || !q) return;
      segments(p).forEach(function (s1) {
        segments(q).forEach(function (s2) {
          check(!sideBySide(s1[0], s1[1], s2[0], s2[1], 7, 30), name + ': the lines to ' + sc.nbrs[i].id + ' and ' + sc.nbrs[j].id + ' run closer than 7 for more than 30');
        });
      });
    });
  });
});

// (l) a port given back counts no more: the elbow that leaves by the right side lies SPREAD (10) beyond the one
// port left there (the aligned line's, on the axis), not beyond the port the diagonal line gave back
const back = route(Object.assign(dot('hub', 0, 0), { lines: ['h'] }), [Object.assign(dot('a', 200, 0, SMALL, 'a'), { in: null }),
  Object.assign(dot('b', 300, 400, SMALL, 'b'), { in: null }), dot('dg', 200, 200, SMALL, 'Diagonal')], [dot('x', 20, 100, SMALL, 'Unlinked')]);
checkRoutes('(l)', back);
const bl = back.routes[1] && back.routes[1].line;
check(bl && Math.abs(bl[0][1] - bl[1][1]) < 0.01 && bl[0][1] < 10.01, '(l): the line to b leaves ' + (bl ? bl[0][1].toFixed(1) : '?') + ' off the axis, not 10');

// no line where T lies on the hub
check(route(hub, [dot('n1', 0, 0)]).routes[0] === null, '(same place): a line where T lies on the hub');

if (failures.length) {
  console.log(failures.join('\n'));
  process.exit(1);
}
console.log('edges.js: all checks passed');
