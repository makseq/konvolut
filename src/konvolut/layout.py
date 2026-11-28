"""Geometry of the canvas: arrow-key neighbours and free spots for new topics.

The sizes are those the web page draws (keep them in sync with web/index.html).
"""
import math

R_K = 6.0            # radius = R_K * sqrt(messages), at least as for MIN_MSGS messages (new topics stay clickable)
MIN_MSGS = 3
HALO = 13.0          # pale halo around the current topic
BADGE_R = 8.5        # badge with the number of open debts, top-right of the circle
NOTE_R = 6.0         # mark for unread notes, bottom-right of the circle
FONT = 13.0
CHAR_W = 0.62 * FONT
LINE_H = 14.0
TAG_H = 14.0         # line under the label: "starting..." / "queued"
HINT_H, HINT_W1, HINT_WN = 18.0, 18.0, 12.0   # arrow-key badge, top-left of the circle
HINT_MIN_R = 18.0    # the badge is placed as if the circle were at least this big
GAP = 4.0            # minimal free space between shapes of different topics
EDGE = 4.0           # minimal free space to the canvas edge

# arrow keys: a direction covers +-45 degrees around its axis (a 90-degree cone);
# inside the cone the candidate with the lowest  distance * (1 + (angle / 45)^2)  wins
CONE = 45.0
DIRS = {'left': (-1, 0), 'right': (1, 0), 'up': (0, -1), 'down': (0, 1)}


def radius(t):
    return R_K * math.sqrt(max(MIN_MSGS, t.get('msg_count') or 0))


def wrap_label(s):
    """Same rule as the web page: long labels break at the space nearest the middle."""
    if len(s) <= 13 or ' ' not in s:
        return [s]
    mid = len(s) / 2
    best = min((i for i, ch in enumerate(s) if ch == ' '), key=lambda i: (abs(i - mid), i))
    return [s[:best], s[best + 1:]]


def cone_choice(a, b, axis):
    dx, dy = b['x'] - a['x'], b['y'] - a['y']
    along = dx * axis[0] + dy * axis[1]
    if along <= 0:
        return None
    perp = abs(dx * axis[1] - dy * axis[0])
    ang = math.degrees(math.atan2(perp, along))
    if ang >= CONE:
        return None
    dist = math.hypot(dx, dy)
    return dist * (1 + (ang / CONE) ** 2), ang, dist


def compute_neighbours(topics):
    """{topic id: {direction: topic id or None}} from the current coordinates."""
    out = {}
    for a in topics:
        nb = {}
        for name, axis in DIRS.items():
            best = None
            for b in topics:
                if b is a:
                    continue
                r = cone_choice(a, b, axis)
                if r and (best is None or r[0] < best[0]):
                    best = (r[0], b['id'])
            nb[name] = best[1] if best else None
        out[a['id']] = nb
    return out


def hint_glyphs(topics, neighbours):
    """The widest arrow-key badge each topic can get (drawn next to neighbours of the current topic)."""
    g = {}
    for a in topics:
        per = {}
        for n in neighbours[a['id']].values():
            if n:
                per[n] = per.get(n, 0) + 1
        for n, k in per.items():
            g[n] = max(g.get(n, 0), k)
    return g


def shapes(t, glyphs):
    """What the page draws for a topic: ('c', x, y, r) circles and ('r', x0, y0, x1, y1) boxes."""
    x, y = t['x'], t['y']
    r = radius(t)
    lines = wrap_label(t['label'])
    half = max(len(s) for s in lines) * CHAR_W / 2 + 2
    top = y + r + 17 - FONT * 0.8
    bottom = y + r + 17 + (len(lines) - 1) * LINE_H + 4 + TAG_H
    out = [('c', x, y, r + HALO), ('r', x - half, top, x + half, bottom),
           ('c', x + r * 0.72, y - r * 0.72, BADGE_R + 1.5), ('c', x + r * 0.72, y + r * 0.72, NOTE_R + 1)]
    if glyphs:
        w = HINT_W1 + HINT_WN * (glyphs - 1)
        off = max(r, HINT_MIN_R) * 0.72
        cx = x - off - (w / 2 - HINT_W1 / 2)
        cy = y - off
        out.append(('r', cx - w / 2, cy - HINT_H / 2, cx + w / 2, cy + HINT_H / 2))
    return out


def gap(s1, s2):
    """Free space between two shapes (negative: they overlap)."""
    if s1[0] == 'c' and s2[0] == 'c':
        return math.hypot(s1[1] - s2[1], s1[2] - s2[2]) - s1[3] - s2[3]
    if s1[0] == 'r' and s2[0] == 'r':
        dx = max(s2[1] - s1[3], s1[1] - s2[3])
        dy = max(s2[2] - s1[4], s1[2] - s2[4])
        return max(dx, dy) if (dx < 0 or dy < 0) else math.hypot(dx, dy)
    c, rc = (s1, s2) if s1[0] == 'c' else (s2, s1)
    nx = min(max(c[1], rc[1]), rc[3])
    ny = min(max(c[2], rc[2]), rc[4])
    if nx == c[1] and ny == c[2]:
        return -c[3]
    return math.hypot(c[1] - nx, c[2] - ny) - c[3]


def bbox(shs):
    xs0, ys0, xs1, ys1 = [], [], [], []
    for s in shs:
        b = (s[1] - s[3], s[2] - s[3], s[1] + s[3], s[2] + s[3]) if s[0] == 'c' else s[1:]
        xs0.append(b[0])
        ys0.append(b[1])
        xs1.append(b[2])
        ys1.append(b[3])
    return min(xs0), min(ys0), max(xs1), max(ys1)


def check_layout(topics, canvas):
    """No overlaps between topics and nothing outside the canvas; a list of problems."""
    nb = compute_neighbours(topics)
    glyphs = hint_glyphs(topics, nb)
    sh = {t['id']: shapes(t, glyphs.get(t['id'], 0)) for t in topics}
    problems = []
    for i, a in enumerate(topics):
        for b in topics[i + 1:]:
            worst = min(gap(p, q) for p in sh[a['id']] for q in sh[b['id']])
            if worst < GAP:
                problems.append('%s and %s are too close (gap %.0f)' % (a['id'], b['id'], worst))
        x0, y0, x1, y1 = bbox(sh[a['id']])
        if x0 < EDGE or y0 < EDGE or x1 > canvas['width'] - EDGE or y1 > canvas['height'] - EDGE:
            problems.append('%s goes beyond the edge of the map' % a['id'])
    return problems


def all_reachable(nb):
    """True when every topic can be reached from every other one with the arrow keys."""
    ids = list(nb)
    fwd = {a: {b for b in m.values() if b} for a, m in nb.items()}
    back = {a: set() for a in ids}
    for a, bs in fwd.items():
        for b in bs:
            back[b].add(a)
    for g in (fwd, back):
        seen, todo = set(ids[:1]), ids[:1]
        while todo:
            for b in g[todo.pop()]:
                if b not in seen:
                    seen.add(b)
                    todo.append(b)
        if len(seen) < len(ids):
            return False
    return True


def find_spot(topics, canvas, near, new):
    """A free place for the topic `new` near the point `near`: nothing overlaps it, it stays on
    the canvas and every topic stays reachable from every other one with the arrow keys (unless
    the map already was not, after points were dragged). If the canvas is full there, the canvas
    grows to the right or down. Returns (x, y, width, height)."""
    others = [t for t in topics if t['id'] != new['id']]
    need_reach = all_reachable(compute_neighbours(others))
    fallback = None

    def fits(x, y, grow):
        cand = dict(new, x=x, y=y)
        allt = others + [cand]
        nb = compute_neighbours(allt)
        glyphs = hint_glyphs(allt, nb)
        mine = shapes(cand, max(glyphs.get(cand['id'], 0), 2))
        x0, y0, x1, y1 = bbox(mine)
        if x0 < EDGE or y0 < EDGE:
            return None
        if not grow and (x1 > canvas['width'] - EDGE or y1 > canvas['height'] - EDGE):
            return None
        for o in others:
            if min(gap(p, q) for p in mine for q in shapes(o, glyphs.get(o['id'], 0))) < GAP:
                return None
        return x1, y1, (not need_reach) or all_reachable(nb)

    for grow in (False, True):
        for ring in range(1, 16):
            dist = 70 + 30 * ring
            for k in range(24):
                ang = math.radians(90 + 15 * k)      # start below the topic, then go round
                x = round(near[0] + dist * math.cos(ang))
                y = round(near[1] + dist * math.sin(ang))
                r = fits(x, y, grow)
                if r:
                    spot = (x, y, max(canvas['width'], math.ceil(r[0] + EDGE + 6)),
                            max(canvas['height'], math.ceil(r[1] + EDGE + 6)))
                    if r[2]:
                        return spot
                    fallback = fallback or spot      # free, but an arrow key would not reach it
    if fallback:
        return fallback
    # nothing near: below everything
    y = max(t['y'] for t in topics) + 140 if topics else canvas['height'] / 2
    x = round(near[0])
    return x, y, canvas['width'], max(canvas['height'], y + 90)
