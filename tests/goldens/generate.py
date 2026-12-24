"""Draws the golden PNGs of tests/goldens with a reference writer of its own, independent of Flint (T04): for each
case, NAME.png beside its source. A developer runs it when a golden case is added or changed; golden_test.py reads
only the PNGs, and `generate.py --check` fails unless every PNG is what this file draws.

    generate.py [--check]

It runs on the interpreter deps.lock pins, with its standard library alone, and shares no code with crates/paint.

Each folder of goldens names the kind of source it draws (KINDS):

- flow/NAME.rects: the expected rectangles of flow/NAME.html, worked out by hand from the standards and written
  in the page. Each line is `size WIDTH HEIGHT`, which comes first and once, or `rect X Y WIDTH HEIGHT COLOR
  LABEL...`, an axis-aligned rectangle in CSS pixels filled with an opaque color, `#rrggbb`. The image starts
  white, as a page's canvas does, and the rectangles are filled in order, each over those before it. A line that starts
  with `#` is a comment. What is no rectangle is a line `shape X Y WIDTH HEIGHT ELEMENT`, one SVG element in the image's
  coordinates, clipped to that box and drawn as an svg page's are, over what the lines before it drew.
- text/NAME.rects: the same, for text, bidi and decoration pages set in Ahem, whose glyphs are boxes of known places.
- canvas/NAME.canvas: a Canvas 2D script, one call a line, drawn as HTML's Canvas 2D says and shown over white.
- svg/NAME.html: a page of svg elements, its size in `<meta name=size content="WIDTH HEIGHT">`, drawn as SVG 2 says.

Canvas and SVG are drawn by the reference rasterizer below. Curves and arcs are flattened to chords within
1/1000 px; a stroke is the union of its segments' rectangles, joins and caps (SVG 2 §13.5, HTML's Canvas 2D "trace a
path"). A pixel's coverage is the exact area of it inside the shape under the nonzero or even-odd rule, and inside
every clip: each pixel row is cut into slabs at every edge's ends and every crossing of two edges, and each covered
stretch of a slab is a trapezoid integrated over each pixel column in closed form. Compositing is 8-bit premultiplied
source-over, every product of two 8-bit values divided by 255 and rounded to nearest, a half up: a color's alpha is
round(255·alpha), a coverage round(255·area), and an opacity scales a color, or a group's layer, by
round(255·opacity).
"""

import math
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import png  # noqa: E402

WHITE = (255, 255, 255)


def fail(message):
    sys.stderr.write("generate.py: " + message + "\n")
    sys.exit(1)


def draw_rects(path):
    """The RGB image a .rects file describes: (width, height, rgb)."""
    size, image = None, None
    with open(path, encoding="utf-8") as f:
        for number, text in enumerate(f, 1):
            words = text.split()
            where = "%s:%d" % (os.path.basename(path), number)
            if not words or words[0].startswith("#"):
                continue
            if words[0] == "size":
                if size is not None or len(words) != 3:
                    fail(where + ": `size WIDTH HEIGHT` comes once, first")
                size = (int(words[1]), int(words[2]))
                if size[0] < 1 or size[1] < 1:
                    fail(where + ": the size must be at least 1x1")
                image = bytearray(WHITE * (size[0] * size[1]))
            elif words[0] == "rect":
                if size is None:
                    fail(where + ": a rect before the size")
                if len(words) < 7:
                    fail(where + ": `rect X Y WIDTH HEIGHT COLOR LABEL...` names what the rectangle is")
                x, y, w, h = (int(v) for v in words[1:5])
                m = re.fullmatch(r"#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})", words[5])
                if m is None:
                    fail(where + ": the color %r is not #rrggbb" % words[5])
                if w < 1 or h < 1 or x < 0 or y < 0 or x + w > size[0] or y + h > size[1]:
                    fail(where + ": the rectangle is empty or leaves the %dx%d image" % size)
                pixel = bytes(int(v, 16) for v in m.groups())
                for row in range(y, y + h):
                    start = (row * size[0] + x) * 3
                    image[start:start + w * 3] = pixel * w
            elif words[0] == "shape":
                nodes = parse_svgs("<svg>" + text.split(None, 5)[5] + "</svg>") if len(words) > 5 else []
                if size is None or len(nodes) != 1 or len(nodes[0][2]) != 1:
                    fail(where + ": `shape X Y WIDTH HEIGHT ELEMENT` comes after the size and has one element")
                x, y, w, h = (int(v) for v in words[1:5])
                surface = Surface(size[0], size[1])
                surface.px = [[*image[i:i + 3], 255] for i in range(0, len(image), 3)]
                box = [[(x, y), (x + w, y), (x + w, y + h), (x, y + h)]]
                draw_svg_node(surface, nodes[0][2][0], (1, 0, 0, 1, 0, 0), DEFAULTS, region(box, "nonzero"), size)
                image = bytearray(b for p in surface.px for b in p[:3])
            else:
                fail(where + ": a line is `size ...`, `rect ...` or `shape ...`, not %r" % words[0])
    if size is None:
        fail(os.path.basename(path) + " gives no size")
    return size[0], size[1], bytes(image)


ARC_ERROR = 0.001  # the most a chord of a flattened curve departs from it, in px

NAMED = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
    "yellow": (255, 255, 0), "orange": (255, 165, 0), "purple": (128, 0, 128), "crimson": (220, 20, 60),
    "teal": (0, 128, 128), "navy": (0, 0, 128), "lime": (0, 255, 0), "gray": (128, 128, 128),
}


# --- 8-bit arithmetic ----------------------------------------------------------------------------------------------

def round_half_up(v):
    return int(math.floor(v + 0.5))


def mul255(a, b):
    """a·b/255 rounded to nearest, a half up."""
    return (a * b * 2 + 255) // 510


def color(text):
    """A CSS color as straight (r, g, b, a8)."""
    t = text.strip().lower()
    if t in NAMED:
        return NAMED[t] + (255,)
    if t.startswith("#"):
        h = t[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", t)
    if m:
        parts = [p.strip() for p in m.group(1).replace("/", ",").split(",")]
        r, g, b = (int(round(float(p))) for p in parts[:3])
        a = float(parts[3]) if len(parts) > 3 else 1.0
        return (r, g, b, round_half_up(a * 255))
    fail("a color it does not know: %r" % text)


def premultiplied(c):
    r, g, b, a = c
    return (mul255(r, a), mul255(g, a), mul255(b, a), a)


def scaled(p, k):
    """A premultiplied color scaled by an 8-bit k."""
    return tuple(mul255(v, k) for v in p)


class Surface:
    """Premultiplied RGBA8 pixels."""

    def __init__(self, width, height, fill=(0, 0, 0, 0)):
        self.width, self.height = width, height
        self.px = [list(fill) for _ in range(width * height)]

    def over(self, x, y, src):
        if src[3] == 0:
            return
        d = self.px[y * self.width + x]
        k = 255 - src[3]
        self.px[y * self.width + x] = [min(255, src[i] + mul255(d[i], k)) for i in range(4)]

    def paint(self, cover, src):
        """Draws the premultiplied color `src` through the coverage `cover`."""
        for (x, y), n in cover.items():
            if 0 <= x < self.width and 0 <= y < self.height:
                self.over(x, y, scaled(src, round_half_up(255 * n)))

    def rgb_over_white(self):
        out = bytearray()
        for p in self.px:
            k = 255 - p[3]
            out += bytes(min(255, p[i] + mul255(255, k)) for i in range(3))
        return bytes(out)


# --- coverage ------------------------------------------------------------------------------------------------------

# A region is the intersection of terms, each a set of closed polygons under a fill rule: a shape and the clips it is
# drawn through. Its coverage of a pixel is the exact area of the pixel inside it.

def region(polygons, rule):
    return [(polygons, rule)]


def intersect(a, b):
    return a + b


def holds(winding, rule):
    return winding != 0 if rule == "nonzero" else winding % 2 != 0


def ramp(h, la, lb, x):
    """The integral over a slab of height h of min(x, l), for l running linearly from la to lb."""
    lo, hi = min(la, lb), max(la, lb)
    if x >= hi:
        return h * (la + lb) / 2
    if x <= lo:
        return h * x
    s = (x - lo) / (hi - lo)
    return h * (s * (lo + x) / 2 + (1 - s) * x)


def x_at(e, y):
    """Where the clipped edge e = (ya, xa, yb, xb, ...) is at height y."""
    return e[1] + (y - e[0]) * (e[3] - e[1]) / (e[2] - e[0])


def coverage(terms, width, height):
    """Each touched pixel's area inside the region, in (0, 1]. Each pixel row is cut into slabs at every edge's ends
    and every crossing of two edges, so that inside a slab the edges keep their order and every term's winding is
    constant between neighbours; each stretch between neighbours that is inside every term is a trapezoid, whose area
    over each pixel column is integrated in closed form."""
    out = {}
    edges = []
    for t, (polygons, _) in enumerate(terms):
        for poly in polygons:
            n = len(poly)
            for i in range(n):
                (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
                if y0 != y1:
                    edges.append((x0, y0, x1, y1, 1 if y1 > y0 else -1, t))
    rows = {}
    for e in edges:
        lo, hi = min(e[1], e[3]), max(e[1], e[3])
        for y in range(max(0, math.floor(lo)), min(height, math.ceil(hi))):
            rows.setdefault(y, []).append(e)
    rules = [rule for _, rule in terms]
    for y, row in rows.items():
        band = []
        for x0, y0, x1, y1, d, t in row:
            ya, yb = max(min(y0, y1), y), min(max(y0, y1), y + 1)
            if yb <= ya:
                continue
            k = (x1 - x0) / (y1 - y0)
            band.append((ya, x0 + (ya - y0) * k, yb, x0 + (yb - y0) * k, d, t))
        events = {float(y), float(y + 1)}
        for ya, xa, yb, xb, _, _ in band:
            events.add(ya)
            events.add(yb)
        order = sorted(range(len(band)), key=lambda i: min(band[i][1], band[i][3]))
        for p, i in enumerate(order):
            ia, ixa, ib, ixb = band[i][:4]
            right = max(ixa, ixb)
            for j in order[p + 1:]:
                ja, jxa, jb, jxb = band[j][:4]
                if min(jxa, jxb) > right:
                    break
                lo, hi = max(ia, ja), min(ib, jb)
                if hi <= lo:
                    continue
                d0 = x_at(band[i], lo) - x_at(band[j], lo)
                d1 = x_at(band[i], hi) - x_at(band[j], hi)
                if (d0 < 0 < d1) or (d1 < 0 < d0):
                    events.add(lo + (hi - lo) * d0 / (d0 - d1))
        cuts = sorted(events)
        acc = [0.0] * width
        for a, b in zip(cuts, cuts[1:]):
            h = b - a
            if h <= 1e-12:
                continue
            m = (a + b) / 2
            live = []
            for ya, xa, yb, xb, d, t in band:
                if ya <= m < yb:
                    k = (xb - xa) / (yb - ya)
                    live.append((xa + (m - ya) * k, xa + (a - ya) * k, xa + (b - ya) * k, d, t))
            live.sort()
            winding = [0] * len(terms)
            for k in range(len(live) - 1):
                winding[live[k][4]] += live[k][3]
                if not all(holds(winding[t], rules[t]) for t in range(len(terms))):
                    continue
                _, la, lb, _, _ = live[k]
                _, ra, rb, _, _ = live[k + 1]
                c0 = max(0, math.floor(min(la, lb)))
                c1 = min(width, math.ceil(max(ra, rb)))
                previous = ramp(h, ra, rb, c0) - ramp(h, la, lb, c0)
                for c in range(c0, c1):
                    nxt = ramp(h, ra, rb, c + 1) - ramp(h, la, lb, c + 1)
                    acc[c] += nxt - previous
                    previous = nxt
        for x in range(width):
            if acc[x] > 1e-9:
                out[(x, y)] = min(1.0, acc[x])
    return out


# --- geometry ------------------------------------------------------------------------------------------------------

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def multiply(m, n):
    """m·n: n first."""
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    return (a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * l + e, b * k + d * l + f)


def apply(m, p):
    a, b, c, d, e, f = m
    return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)


def steps_for(length):
    return max(8, int(math.ceil(length * 8)))


def arc_steps(r, sweep):
    if r <= 0:
        return 1
    step = 2 * math.acos(max(-1.0, 1 - ARC_ERROR / r)) if r > ARC_ERROR else math.pi
    return max(4, int(math.ceil(abs(sweep) / max(step, 1e-6))))


class Path:
    """Subpaths of points, each with which of its points are corners (a curve's interior points are not) and whether
    it is closed."""

    def __init__(self):
        self.subpaths = []  # [points, corners, closed]
        self.current = None

    def move(self, p):
        self.subpaths.append([[p], [True], False])
        self.current = p

    def line(self, p):
        if not self.subpaths or self.subpaths[-1][2]:
            self.move(self.current if self.current is not None else p)
        self.subpaths[-1][0].append(p)
        self.subpaths[-1][1].append(True)
        self.current = p

    def smooth(self, points):
        """Points along a curve: corners only where the curve ends."""
        if not self.subpaths or self.subpaths[-1][2]:
            self.move(self.current)
        for i, p in enumerate(points):
            self.subpaths[-1][0].append(p)
            self.subpaths[-1][1].append(i == len(points) - 1)
        if points:
            self.current = points[-1]

    def close(self):
        if self.subpaths and not self.subpaths[-1][2]:
            self.subpaths[-1][2] = True
            self.current = self.subpaths[-1][0][0]

    def quad(self, c, p):
        a = self.current
        length = math.dist(a, c) + math.dist(c, p)
        n = steps_for(length)
        pts = []
        for k in range(1, n + 1):
            t = k / n
            pts.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * p[0],
                        (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * p[1]))
        self.smooth(pts)

    def cubic(self, c1, c2, p):
        a = self.current
        length = math.dist(a, c1) + math.dist(c1, c2) + math.dist(c2, p)
        n = steps_for(length)
        pts = []
        for k in range(1, n + 1):
            t = k / n
            u = 1 - t
            pts.append((u ** 3 * a[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p[0],
                        u ** 3 * a[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p[1]))
        self.smooth(pts)

    def ellipse_arc(self, cx, cy, rx, ry, phi, start, sweep, connect):
        """The arc of the ellipse about (cx, cy), radii rx and ry, rotated by phi, from angle start through sweep."""
        n = arc_steps(max(rx, ry), sweep)
        cp, sp = math.cos(phi), math.sin(phi)

        def at(t):
            x, y = rx * math.cos(t), ry * math.sin(t)
            return (cx + cp * x - sp * y, cy + sp * x + cp * y)
        first = at(start)
        if connect and self.current is not None and self.subpaths and not self.subpaths[-1][2]:
            self.line(first)
        else:
            self.move(first)
        self.smooth([at(start + sweep * k / n) for k in range(1, n + 1)])

    def svg_arc(self, rx, ry, phi_deg, large, sweep_flag, p):
        """SVG 2 Appendix B.2.4: an elliptical arc from the current point to p."""
        a = self.current
        if a == p:
            return
        rx, ry = abs(rx), abs(ry)
        if rx == 0 or ry == 0:
            self.line(p)
            return
        phi = math.radians(phi_deg)
        c, s = math.cos(phi), math.sin(phi)
        dx, dy = (a[0] - p[0]) / 2, (a[1] - p[1]) / 2
        x1, y1 = c * dx + s * dy, -s * dx + c * dy
        lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
        if lam > 1:
            rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
        num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
        den = rx * rx * y1 * y1 + ry * ry * x1 * x1
        k = math.sqrt(max(0.0, num / den))
        if large == sweep_flag:
            k = -k
        cxp, cyp = k * rx * y1 / ry, -k * ry * x1 / rx
        cx = c * cxp - s * cyp + (a[0] + p[0]) / 2
        cy = s * cxp + c * cyp + (a[1] + p[1]) / 2

        def angle(ux, uy, vx, vy):
            t = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
            return t
        t1 = angle(1, 0, (x1 - cxp) / rx, (y1 - cyp) / ry)
        dt = angle((x1 - cxp) / rx, (y1 - cyp) / ry, (-x1 - cxp) / rx, (-y1 - cyp) / ry)
        if not sweep_flag and dt > 0:
            dt -= 2 * math.pi
        elif sweep_flag and dt < 0:
            dt += 2 * math.pi
        n = arc_steps(max(rx, ry), dt)

        def at(t):
            x, y = rx * math.cos(t), ry * math.sin(t)
            return (cx + c * x - s * y, cy + s * x + c * y)
        pts = [at(t1 + dt * k / n) for k in range(1, n)] + [p]
        self.smooth(pts)

    def transformed(self, m):
        out = Path()
        for pts, corners, closed in self.subpaths:
            out.subpaths.append([[apply(m, p) for p in pts], list(corners), closed])
        return out


def fill_polygons(path):
    """Every subpath closed, as polygons."""
    return [pts for pts, _, _ in path.subpaths if len(pts) >= 3]


def oriented(poly):
    area = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        area += x0 * y1 - x1 * y0
    return poly if area >= 0 else list(reversed(poly))


def disc(c, r):
    n = arc_steps(r, 2 * math.pi)
    return [(c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def dedupe(points, corners, closed):
    pts, cor = [], []
    for p, k in zip(points, corners):
        if pts and math.dist(pts[-1], p) < 1e-9:
            cor[-1] = cor[-1] or k
            continue
        pts.append(p)
        cor.append(k)
    if closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-9:
        pts.pop()
        cor[0] = cor[0] or cor.pop()
    return pts, cor


def stroke_polygons(path, width, join, cap, miter_limit):
    """A stroke's outline as polygons of one orientation, whose nonzero union is the stroke (SVG 2 §13.5)."""
    h = width / 2
    out = []
    for points, corners, closed in path.subpaths:
        pts, cor = dedupe(points, corners, closed)
        n = len(pts)
        if n == 0:
            continue
        if n == 1:
            if cap == "round":
                out.append(oriented(disc(pts[0], h)))
            elif cap == "square":
                x, y = pts[0]
                out.append(oriented([(x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h)]))
            continue
        segs = n if closed else n - 1
        normals = []
        for i in range(segs):
            a, b = pts[i], pts[(i + 1) % n]
            length = math.dist(a, b)
            normals.append(((a[1] - b[1]) / length * h, (b[0] - a[0]) / length * h))
        for i in range(segs):
            a, b = pts[i], pts[(i + 1) % n]
            nx, ny = normals[i]
            out.append(oriented([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny),
                                 (a[0] - nx, a[1] - ny)]))
        joins = range(n) if closed else range(1, n - 1)
        for j in joins:
            v = pts[j]
            na, nb = normals[(j - 1) % segs], normals[j % segs]
            cross = na[0] * nb[1] - na[1] * nb[0]
            dot = (na[0] * nb[0] + na[1] * nb[1]) / (h * h)
            if abs(cross) < 1e-12 and dot > 0:
                continue
            kind = join
            if not cor[j]:
                # Inside a flattened curve the exact outline is round; a turn whose round join is within ARC_ERROR
                # of its chord takes the chord.
                turn = math.acos(max(-1.0, min(1.0, dot)))
                kind = "bevel" if h * (1 - math.cos(turn / 2)) < ARC_ERROR else "round"
            if kind == "round":
                out.append(oriented(disc(v, h)))
                continue
            side = -1 if cross > 0 else 1
            a = (v[0] + side * na[0], v[1] + side * na[1])
            b = (v[0] + side * nb[0], v[1] + side * nb[1])
            piece = [v, a]
            if kind == "miter":
                if 1 + dot > 1e-12:
                    # The miter tip: v + (na + nb)·h² / (h² + na·nb).
                    f = 1 / (1 + dot)
                    tip = (v[0] + side * (na[0] + nb[0]) * f, v[1] + side * (na[1] + nb[1]) * f)
                    if math.dist(tip, v) / h <= miter_limit:
                        piece.append(tip)
            piece.append(b)
            out.append(oriented(piece))
        if not closed:
            for end, inner, nrm in ((pts[-1], pts[-2], normals[-1]), (pts[0], pts[1], normals[0])):
                d = (end[0] - inner[0], end[1] - inner[1])
                length = math.hypot(*d)
                ux, uy = d[0] / length * h, d[1] / length * h
                if cap == "round":
                    out.append(oriented(disc(end, h)))
                elif cap == "square":
                    nx, ny = nrm
                    out.append(oriented([(end[0] + nx, end[1] + ny), (end[0] + nx + ux, end[1] + ny + uy),
                                         (end[0] - nx + ux, end[1] - ny + uy), (end[0] - nx, end[1] - ny)]))
    return out


def dashed(path, dashes, offset):
    """The dashes of a path's subpaths (SVG 2 §13.5.7), each an open subpath; the pattern restarts on each."""
    if not dashes or sum(dashes) <= 0:
        return path
    if len(dashes) % 2:
        dashes = dashes * 2
    total = sum(dashes)
    out = Path()
    for points, corners, closed in path.subpaths:
        pts, cor = dedupe(points, corners, closed)
        if closed:
            pts, cor = pts + [pts[0]], cor + [cor[0]]
        # Where the pattern stands at the start: offset into it.
        pos = offset % total
        k = 0
        while pos >= dashes[k]:
            pos -= dashes[k]
            k = (k + 1) % len(dashes)
        on = k % 2 == 0
        left = dashes[k] - pos
        current = [pts[0]] if on else None
        cur_cor = [True] if on else None
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            seg = math.dist(a, b)
            t = 0.0
            while seg - t > left:
                t += left
                p = (a[0] + (b[0] - a[0]) * t / seg, a[1] + (b[1] - a[1]) * t / seg)
                if on:
                    current.append(p)
                    cur_cor.append(True)
                    out.subpaths.append([current, cur_cor, False])
                    current = None
                else:
                    current, cur_cor = [p], [True]
                on = not on
                k = (k + 1) % len(dashes)
                left = dashes[k]
            left -= seg - t
            if on:
                current.append(b)
                cur_cor.append(cor[i + 1])
        if on and current and len(current) > 1:
            out.subpaths.append([current, cur_cor, False])
    return out


# --- SVG -----------------------------------------------------------------------------------------------------------

def numbers(text):
    return [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", text)]


def transform_list(text):
    m = IDENTITY
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = numbers(args)
        if name == "translate":
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale":
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            a = math.radians(v[0])
            t = (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0)
            if len(v) == 3:
                t = multiply(multiply((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "skewX":
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY":
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        elif name == "matrix":
            t = tuple(v)
        else:
            fail("a transform it does not know: %s" % name)
        m = multiply(m, t)
    return m


def path_data(d):
    p = Path()
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    i, cmd = 0, None
    cur, start = (0.0, 0.0), (0.0, 0.0)
    last_c = last_q = None

    def nums(k):
        nonlocal i
        v = [float(x) for x in tokens[i:i + k]]
        i += k
        return v
    while i < len(tokens):
        if re.fullmatch(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]
            i += 1
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = cur if rel else (0.0, 0.0)
        prev_c, prev_q = last_c, last_q
        last_c = last_q = None
        if c == "M":
            x, y = nums(2)
            cur = (ox + x, oy + y)
            start = cur
            p.move(cur)
            cmd = "l" if rel else "L"
        elif c == "L":
            x, y = nums(2)
            cur = (ox + x, oy + y)
            p.line(cur)
        elif c == "H":
            (x,) = nums(1)
            cur = (ox + x, cur[1])
            p.line(cur)
        elif c == "V":
            (y,) = nums(1)
            cur = (cur[0], oy + y)
            p.line(cur)
        elif c == "C":
            v = nums(6)
            c1, c2, e = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3]), (ox + v[4], oy + v[5])
            p.cubic(c1, c2, e)
            cur, last_c = e, c2
        elif c == "S":
            v = nums(4)
            c1 = (2 * cur[0] - prev_c[0], 2 * cur[1] - prev_c[1]) if prev_c else cur
            c2, e = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3])
            p.cubic(c1, c2, e)
            cur, last_c = e, c2
        elif c == "Q":
            v = nums(4)
            q, e = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3])
            p.quad(q, e)
            cur, last_q = e, q
        elif c == "T":
            v = nums(2)
            q = (2 * cur[0] - prev_q[0], 2 * cur[1] - prev_q[1]) if prev_q else cur
            e = (ox + v[0], oy + v[1])
            p.quad(q, e)
            cur, last_q = e, q
        elif c == "A":
            v = nums(7)
            e = (ox + v[5], oy + v[6])
            p.svg_arc(v[0], v[1], v[2], v[3] != 0, v[4] != 0, e)
            cur = e
        elif c == "Z":
            p.close()
            cur = start
    return p


def shape_path(tag, a):
    f = lambda k, d=0.0: float(a.get(k, d))  # noqa: E731
    p = Path()
    if tag == "rect":
        x, y, w, h = f("x"), f("y"), f("width"), f("height")
        rx, ry = a.get("rx"), a.get("ry")
        rx = float(rx if rx is not None else (ry if ry is not None else 0))
        ry = float(ry if ry is not None else rx)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if rx <= 0 or ry <= 0:
            p.move((x, y))
            for q in ((x + w, y), (x + w, y + h), (x, y + h)):
                p.line(q)
            p.close()
            return p
        p.move((x + rx, y))
        p.line((x + w - rx, y))
        p.svg_arc(rx, ry, 0, False, True, (x + w, y + ry))
        p.line((x + w, y + h - ry))
        p.svg_arc(rx, ry, 0, False, True, (x + w - rx, y + h))
        p.line((x + rx, y + h))
        p.svg_arc(rx, ry, 0, False, True, (x, y + h - ry))
        p.line((x, y + ry))
        p.svg_arc(rx, ry, 0, False, True, (x + rx, y))
        p.close()
    elif tag in ("circle", "ellipse"):
        cx, cy = f("cx"), f("cy")
        rx = f("r") if tag == "circle" else f("rx")
        ry = f("r") if tag == "circle" else f("ry")
        p.ellipse_arc(cx, cy, rx, ry, 0, 0, 2 * math.pi, False)
        p.close()
    elif tag == "line":
        p.move((f("x1"), f("y1")))
        p.line((f("x2"), f("y2")))
    elif tag in ("polyline", "polygon"):
        v = numbers(a.get("points", ""))
        pts = list(zip(v[0::2], v[1::2]))
        p.move(pts[0])
        for q in pts[1:]:
            p.line(q)
        if tag == "polygon":
            p.close()
    elif tag == "path":
        p = path_data(a.get("d", ""))
    return p


def attributes(text):
    return {k: v for k, v in re.findall(r'([\w:-]+)\s*=\s*"([^"]*)"', text)}


def parse_svgs(html):
    """The top-level svg elements of a page, as trees of (tag, attributes, children)."""
    root = ("root", {}, [])
    stack = [root]
    for m in re.finditer(r"<(/?)(\w+)([^>]*?)(/?)>", html[html.find("<svg"):]):
        closing, tag, attrs, empty = m.groups()
        if closing:
            if tag == stack[-1][0]:
                stack.pop()
            continue
        node = (tag, attributes(attrs), [])
        stack[-1][2].append(node)
        if not empty:
            stack.append(node)
    return [n for n in root[2] if n[0] == "svg"]


def viewport_transform(a, width, height):
    vb = numbers(a.get("viewBox", ""))
    if len(vb) != 4:
        return IDENTITY
    x, y, w, h = vb
    sx, sy = width / w, height / h
    par = a.get("preserveAspectRatio", "xMidYMid meet").split()
    if par[0] != "none":
        s = max(sx, sy) if len(par) > 1 and par[1] == "slice" else min(sx, sy)
        sx = sy = s
    tx, ty = -x * sx, -y * sy
    if par[0] != "none":
        free_x, free_y = width - w * sx, height - h * sy
        align = par[0]
        tx += {"xMin": 0, "xMid": free_x / 2, "xMax": free_x}[align[:4]]
        ty += {"YMin": 0, "YMid": free_y / 2, "YMax": free_y}[align[4:]]
    return (sx, 0, 0, sy, tx, ty)


INHERITED = ("fill", "stroke", "stroke-width", "fill-rule", "fill-opacity", "stroke-opacity", "stroke-linejoin",
             "stroke-linecap", "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset")
DEFAULTS = {"fill": "black", "stroke": "none", "stroke-width": "1", "fill-rule": "nonzero", "fill-opacity": "1",
            "stroke-opacity": "1", "stroke-linejoin": "miter", "stroke-linecap": "butt", "stroke-miterlimit": "4",
            "stroke-dasharray": "none", "stroke-dashoffset": "0"}


def draw_svg_node(surface, node, m, props, clip, size):
    tag, a, children = node
    props = dict(props)
    for k in INHERITED:
        if k in a:
            props[k] = a[k]
    width, height = size
    if tag in ("g", "svg"):
        local = multiply(m, transform_list(a.get("transform")))
        child_clip = clip
        if tag == "svg":
            x, y = float(a.get("x", 0)), float(a.get("y", 0))
            w, h = float(a.get("width", 0)), float(a.get("height", 0))
            local = multiply(local, (1, 0, 0, 1, x, y))
            # An inner svg element clips to its viewport (SVG 2 Appendix A, overflow: hidden).
            box = Path()
            box.move((0, 0))
            for q in ((w, 0), (w, h), (0, h)):
                box.line(q)
            box.close()
            rows = region(fill_polygons(box.transformed(local)), "nonzero")
            child_clip = rows if clip is None else intersect(clip, rows)
            local = multiply(local, viewport_transform(a, w, h))
        opacity = float(a.get("opacity", 1))
        if opacity < 1:
            layer = Surface(width, height)
            for c in children:
                draw_svg_node(layer, c, local, props, child_clip, size)
            k = round_half_up(255 * opacity)
            for i, p in enumerate(layer.px):
                if p[3]:
                    surface.over(i % width, i // width, scaled(tuple(p), k))
        else:
            for c in children:
                draw_svg_node(surface, c, local, props, child_clip, size)
        return
    if tag not in ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path"):
        return
    local = multiply(m, transform_list(a.get("transform")))
    shape = shape_path(tag, a)
    if props["fill"] != "none":
        rows = region(fill_polygons(shape.transformed(local)), props["fill-rule"])
        if clip is not None:
            rows = intersect(rows, clip)
        src = scaled(premultiplied(color(props["fill"])), round_half_up(255 * float(props["fill-opacity"])))
        surface.paint(coverage(rows, width, height), src)
    if props["stroke"] != "none":
        dashes = [] if props["stroke-dasharray"] == "none" else numbers(props["stroke-dasharray"])
        stroked = dashed(shape, dashes, float(props["stroke-dashoffset"]))
        polys = stroke_polygons(stroked, float(props["stroke-width"]), props["stroke-linejoin"],
                                props["stroke-linecap"], float(props["stroke-miterlimit"]))
        polys = [[apply(local, q) for q in poly] for poly in polys]
        rows = region(polys, "nonzero")
        if clip is not None:
            rows = intersect(rows, clip)
        src = scaled(premultiplied(color(props["stroke"])), round_half_up(255 * float(props["stroke-opacity"])))
        surface.paint(coverage(rows, width, height), src)


def place_floats(boxes, page_width):
    """Left floats placed in order (CSS 2 §9.5.1): each as high, then as far left, as it fits."""
    placed = []
    for w, h in boxes:
        levels = sorted({0.0} | {py + ph for _, py, _, ph in placed})
        for y in levels:
            left = max([px + pw for px, py, pw, ph in placed if py < y + h and y < py + ph], default=0.0)
            if left + w <= page_width:
                placed.append((left, y, w, h))
                break
    return [(x, y) for x, y, _, _ in placed]


def render_svg_page(html, size):
    width, height = size
    surface = Surface(width, height, (255, 255, 255, 255))
    svgs = parse_svgs(html)
    floated = "float: left" in html
    origins = []
    if floated:
        origins = place_floats([(float(s[1]["width"]), float(s[1]["height"])) for s in svgs], width)
    else:
        y = 0.0
        for s in svgs:
            origins.append((0.0, y))
            y += float(s[1]["height"])
    for (ox, oy), s in zip(origins, svgs):
        tag, a, children = s
        w, h = float(a["width"]), float(a["height"])
        box = Path()
        box.move((ox, oy))
        for q in ((ox + w, oy), (ox + w, oy + h), (ox, oy + h)):
            box.line(q)
        box.close()
        clip = region(fill_polygons(box), "nonzero")
        m = multiply((1, 0, 0, 1, ox, oy), viewport_transform(a, w, h))
        for c in children:
            draw_svg_node(surface, c, m, DEFAULTS, clip, size)
    return bytes(b for p in surface.px for b in p[:3])


# --- Canvas 2D -----------------------------------------------------------------------------------------------------

def render_canvas(script):
    lines = [ln.split() for ln in script.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    size = next((int(ln[1]), int(ln[2])) for ln in lines if ln[0] == "size")
    width, height = size
    surface = Surface(width, height)
    state = {"m": IDENTITY, "fill": color("black"), "stroke": color("black"), "width": 1.0, "join": "miter",
             "cap": "butt", "miter": 10.0, "dash": [], "dash_offset": 0.0, "alpha": 1.0, "clip": None}
    saved = []
    path = Path()

    def args_of(ln):
        """The call's numeric arguments; a style's color, a keyword or a flag is read from the raw words."""
        return [float(v) for v in ln[1:] if re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", v)]

    def draw(rows, c):
        if state["clip"] is not None:
            rows = intersect(rows, state["clip"])
        src = scaled(premultiplied(c), round_half_up(255 * state["alpha"]))
        surface.paint(coverage(rows, width, height), src)

    def fill_rows(p, rule):
        return region(fill_polygons(p.transformed(state["m"])), rule)

    def stroke_rows(p):
        stroked = dashed(p, state["dash"], state["dash_offset"])
        polys = stroke_polygons(stroked, state["width"], state["join"], state["cap"], state["miter"])
        return region([[apply(state["m"], q) for q in poly] for poly in polys], "nonzero")

    def rect_path(x, y, w, h):
        p = Path()
        p.move((x, y))
        for q in ((x + w, y), (x + w, y + h), (x, y + h)):
            p.line(q)
        p.close()
        return p

    for ln in lines:
        name, raw = ln[0], ln[1:]
        v = args_of(ln)
        if name == "size":
            continue
        elif name in ("fillStyle", "strokeStyle"):
            state["fill" if name == "fillStyle" else "stroke"] = color(" ".join(raw))
        elif name == "lineWidth":
            state["width"] = v[0]
        elif name == "lineJoin":
            state["join"] = raw[0]
        elif name == "lineCap":
            state["cap"] = raw[0]
        elif name == "miterLimit":
            state["miter"] = v[0]
        elif name == "globalAlpha":
            state["alpha"] = v[0]
        elif name == "setLineDash":
            state["dash"] = v
        elif name == "lineDashOffset":
            state["dash_offset"] = v[0]
        elif name == "save":
            saved.append(dict(state))
        elif name == "restore":
            state = saved.pop()
        elif name == "translate":
            state["m"] = multiply(state["m"], (1, 0, 0, 1, v[0], v[1]))
        elif name == "scale":
            state["m"] = multiply(state["m"], (v[0], 0, 0, v[1], 0, 0))
        elif name == "rotate":
            c, s = math.cos(v[0]), math.sin(v[0])
            state["m"] = multiply(state["m"], (c, s, -s, c, 0, 0))
        elif name == "transform":
            state["m"] = multiply(state["m"], tuple(v))
        elif name == "beginPath":
            path = Path()
        elif name == "moveTo":
            path.move((v[0], v[1]))
        elif name == "lineTo":
            path.line((v[0], v[1]))
        elif name == "closePath":
            path.close()
        elif name == "quadraticCurveTo":
            path.quad((v[0], v[1]), (v[2], v[3]))
        elif name == "bezierCurveTo":
            path.cubic((v[0], v[1]), (v[2], v[3]), (v[4], v[5]))
        elif name in ("arc", "ellipse"):
            ccw = "ccw" in raw
            if name == "arc":
                x, y, r, start, end = v
                rx = ry = r
                rot = 0.0
            else:
                x, y, rx, ry, rot, start, end = v
            sweep = end - start
            # HTML's "ellipse method steps": a full turn or more draws the whole ellipse.
            if not ccw and sweep >= 2 * math.pi:
                sweep = 2 * math.pi
            elif ccw and -sweep >= 2 * math.pi:
                sweep = -2 * math.pi
            else:
                sweep = math.fmod(sweep, 2 * math.pi)
                if not ccw and sweep < 0:
                    sweep += 2 * math.pi
                elif ccw and sweep > 0:
                    sweep -= 2 * math.pi
            path.ellipse_arc(x, y, rx, ry, rot, start, sweep, True)
        elif name == "rect":
            x, y, w, h = v
            path.move((x, y))
            for q in ((x + w, y), (x + w, y + h), (x, y + h)):
                path.line(q)
            path.close()
            path.current = (x, y)
        elif name == "fill":
            draw(fill_rows(path, "evenodd" if "evenodd" in raw else "nonzero"), state["fill"])
        elif name == "stroke":
            draw(stroke_rows(path), state["stroke"])
        elif name == "clip":
            rows = fill_rows(path, "evenodd" if "evenodd" in raw else "nonzero")
            state["clip"] = rows if state["clip"] is None else intersect(state["clip"], rows)
        elif name == "fillRect":
            draw(fill_rows(rect_path(*v), "nonzero"), state["fill"])
        elif name == "strokeRect":
            draw(stroke_rows(rect_path(*v)), state["stroke"])
        elif name == "clearRect":
            cov = coverage(fill_rows(rect_path(*v), "nonzero"), width, height)
            for (x, y), n in cov.items():
                if 0 <= x < width and 0 <= y < height:
                    k = 255 - round_half_up(255 * n)
                    i = y * width + x
                    surface.px[i] = [mul255(c, k) for c in surface.px[i]]
        elif name == "drawImageSelf":
            sx, sy, sw, sh, dx, dy, dw, dh = v
            source = [list(p) for p in surface.px]
            cov = coverage(fill_rows(rect_path(dx, dy, dw, dh), "nonzero"), width, height)
            for (x, y), n in cov.items():
                # Bilinear sampling between the source's pixel centers, clamped to the canvas.
                u = sx + (x + 0.5 - dx) * sw / dw - 0.5
                t = sy + (y + 0.5 - dy) * sh / dh - 0.5
                x0, y0 = math.floor(u), math.floor(t)
                fu, ft = u - x0, t - y0

                def at(px, py):
                    px, py = min(max(px, 0), width - 1), min(max(py, 0), height - 1)
                    return source[py * width + px]
                p = [0.0] * 4
                for (qx, qy, wgt) in ((x0, y0, (1 - fu) * (1 - ft)), (x0 + 1, y0, fu * (1 - ft)),
                                      (x0, y0 + 1, (1 - fu) * ft), (x0 + 1, y0 + 1, fu * ft)):
                    q = at(qx, qy)
                    for i in range(4):
                        p[i] += q[i] * wgt
                src = tuple(round_half_up(c) for c in p)
                src = scaled(src, round_half_up(255 * state["alpha"]))
                surface.over(x, y, scaled(src, round_half_up(255 * n)))
        elif name == "copyImageData":
            sx, sy, w, h, dx, dy = (int(c) for c in v)
            block = [[list(surface.px[(sy + j) * width + sx + i]) for i in range(w)] for j in range(h)]
            for j in range(h):
                for i in range(w):
                    if 0 <= dx + i < width and 0 <= dy + j < height:
                        surface.px[(dy + j) * width + dx + i] = block[j][i]
        else:
            fail("a call it does not know: %s" % name)
    return size, surface.rgb_over_white()


def draw_canvas(path):
    """The RGB image of a .canvas script: (width, height, rgb)."""
    with open(path, encoding="utf-8") as f:
        (width, height), rgb = render_canvas(f.read())
    return width, height, rgb


def draw_svg(path):
    """The RGB image of an svg/NAME.html page at the size its `<meta name=size>` gives: (width, height, rgb)."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r'<meta name=size content="(\d+) (\d+)">', text)
    if m is None:
        fail(os.path.basename(path) + " names no size")
    size = (int(m.group(1)), int(m.group(2)))
    return size[0], size[1], render_svg_page(text, size)


# A folder of goldens, and the extension and drawing function of the sources it holds.
KINDS = {
    "canvas": (".canvas", draw_canvas),
    "flow": (".rects", draw_rects),
    "svg": (".html", draw_svg),
    "text": (".rects", draw_rects),
}


def cases():
    """(folder, name, source path, png path) of every golden case, in order."""
    for folder in sorted(KINDS):
        extension, _ = KINDS[folder]
        directory = os.path.join(HERE, folder)
        for entry in sorted(os.listdir(directory)):
            if entry.endswith(extension):
                name = entry[:-len(extension)]
                yield folder, name, os.path.join(directory, entry), os.path.join(directory, name + ".png")


def draw(folder, source):
    return KINDS[folder][1](source)


def stale():
    """The goldens that are missing or are not what this file draws."""
    wrong = []
    for folder, name, source, golden in cases():
        width, height, rgb = draw(folder, source)
        if not os.path.exists(golden):
            wrong.append("%s/%s.png (missing)" % (folder, name))
            continue
        gw, gh, channels, rows = png.read(golden)
        pixels = b"".join(bytes(b for i, b in enumerate(r) if channels == 3 or i % 4 != 3) for r in rows)
        if (gw, gh) != (width, height) or pixels != rgb:
            wrong.append("%s/%s.png" % (folder, name))
    return wrong


def main(argv):
    if argv == ["--check"]:
        wrong = stale()
        if wrong:
            fail("these goldens are not what it draws: " + ", ".join(wrong))
        return
    if argv:
        fail("usage: generate.py [--check]")
    for folder, name, source, golden in cases():
        width, height, rgb = draw(folder, source)
        png.write(golden, width, height, rgb)


if __name__ == "__main__":
    main(sys.argv[1:])
