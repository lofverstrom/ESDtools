"""
geometry.py

The shapes, block arrows, connectors and arrowheads of Sketch Studio as
paths (no Qt): the screen (painter.py), the SVG export (svg.py) and the
clicks (controller.py) all draw on these, so what is drawn, saved and picked
is the same thing.

A Path is a list of commands, ("M", x, y), ("L", x, y),
("C", x1, y1, x2, y2, x, y) and ("Z",). A shape is drawn in its own box,
(0, 0)–(w, h), then flipped, turned about its centre and moved into place
(Transform). Ellipse arcs are cubic Béziers (four per turn,
κ = 4/3·tan(θ/4)). Block arrows that bend (curved, circular, U-turn) and the
tapered connectors are bands drawn along a centre line, widened to each side.

Written for Plot Studio; no code is borrowed.
"""
from __future__ import annotations

from itertools import pairwise
import math
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.tools.sketch_studio import model as M

Point = Tuple[float, float]
#: Line segments per cubic when a path is turned into points.
CURVE_STEPS = 16


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
class Path:
    def __init__(self, cmds: Optional[list] = None):
        self.cmds: list = list(cmds or [])

    def move(self, x, y):
        self.cmds.append(("M", float(x), float(y)))
        return self

    def line(self, x, y):
        self.cmds.append(("L", float(x), float(y)))
        return self

    def cubic(self, x1, y1, x2, y2, x, y):
        self.cmds.append(("C", float(x1), float(y1), float(x2), float(y2), float(x), float(y)))
        return self

    def close(self):
        self.cmds.append(("Z",))
        return self

    def extend(self, other: "Path"):
        self.cmds.extend(other.cmds)
        return self

    def __bool__(self):
        return bool(self.cmds)

    def polygon(self, pts: Sequence[Point], closed: bool = True):
        for k, (x, y) in enumerate(pts):
            (self.move if k == 0 else self.line)(x, y)
        if closed and pts:
            self.close()
        return self

    def arc(self, cx, cy, rx, ry, a0, a1, connect: bool = True):
        """An elliptic arc from angle a0 to a1 (degrees; 0 east, 90 south,
        as y points down), as cubics; joined to the path with a line
        (`connect`) or started with a move."""
        t0, t1 = math.radians(a0), math.radians(a1)
        n = max(1, int(math.ceil(abs(t1 - t0) / (math.pi / 2) - 1e-9)))
        dt = (t1 - t0) / n
        k = 4 / 3 * math.tan(dt / 4)
        x0, y0 = cx + rx * math.cos(t0), cy + ry * math.sin(t0)
        if connect and self.cmds and self.cmds[-1][0] != "Z":
            self.line(x0, y0)
        else:
            self.move(x0, y0)
        for i in range(n):
            a, b = t0 + i * dt, t0 + (i + 1) * dt
            ax, ay = cx + rx * math.cos(a), cy + ry * math.sin(a)
            bx, by = cx + rx * math.cos(b), cy + ry * math.sin(b)
            self.cubic(ax - k * rx * math.sin(a), ay + k * ry * math.cos(a),
                       bx + k * rx * math.sin(b), by - k * ry * math.cos(b), bx, by)
        return self

    def transformed(self, fn) -> "Path":
        out = []
        for c in self.cmds:
            if c[0] in ("M", "L"):
                out.append((c[0],) + tuple(fn(c[1], c[2])))
            elif c[0] == "C":
                p1, p2, p3 = fn(c[1], c[2]), fn(c[3], c[4]), fn(c[5], c[6])
                out.append(("C",) + tuple(p1) + tuple(p2) + tuple(p3))
            else:
                out.append(c)
        return Path(out)

    def subpaths(self, tol: Optional[float] = None) -> List[Tuple[List[Point], bool]]:
        """Each sub-path as points, and whether it is closed. Cubics go in
        CURVE_STEPS pieces, or (`tol`) in as many as keep the points within
        `tol` of the curve: n ≥ √(3·m / (4·tol)), m the larger second
        difference of the control points (the usual bound for flattening a
        Bézier curve, "Wang's formula"; see e.g. R. Goldman, *Pyramid
        Algorithms*, Morgan Kaufmann 2003, §5.6). Written for Plot Studio."""
        out: List[Tuple[List[Point], bool]] = []
        pts: List[Point] = []
        for c in self.cmds:
            if c[0] == "M":
                if len(pts) > 1:
                    out.append((pts, False))
                pts = [(c[1], c[2])]
            elif c[0] == "L":
                pts.append((c[1], c[2]))
            elif c[0] == "C":
                x0, y0 = pts[-1] if pts else (c[5], c[6])
                steps = CURVE_STEPS
                if tol:
                    m = max(math.hypot(x0 - 2 * c[1] + c[3], y0 - 2 * c[2] + c[4]),
                            math.hypot(c[1] - 2 * c[3] + c[5], c[2] - 2 * c[4] + c[6]))
                    steps = max(CURVE_STEPS, min(512, math.ceil(math.sqrt(0.75 * m / tol))))
                for i in range(1, steps + 1):
                    t = i / steps
                    u = 1 - t
                    pts.append((u ** 3 * x0 + 3 * u * u * t * c[1] + 3 * u * t * t * c[3]
                                + t ** 3 * c[5],
                                u ** 3 * y0 + 3 * u * u * t * c[2] + 3 * u * t * t * c[4]
                                + t ** 3 * c[6]))
            elif c[0] == "Z":
                if pts:
                    out.append((pts, True))
                pts = []
        if len(pts) > 1:
            out.append((pts, False))
        return out

    def points(self) -> List[Point]:
        return [p for pts, _c in self.subpaths() for p in pts]

    def bounds(self) -> Tuple[float, float, float, float]:
        pts = self.points()
        if not pts:
            return (0.0, 0.0, 0.0, 0.0)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def svg_d(self, digits: int = 2) -> str:
        f = lambda v: f"{v:.{digits}f}".rstrip("0").rstrip(".") if "." in f"{v:.{digits}f}" \
            else f"{v:.{digits}f}"  # noqa: E731
        parts = []
        for c in self.cmds:
            if c[0] == "Z":
                parts.append("Z")
            else:
                parts.append(c[0] + " ".join(f(v) for v in c[1:]))
        return " ".join(parts)


# ---------------------------------------------------------------------------
# A shape's place
# ---------------------------------------------------------------------------
@dataclass
class Transform:
    """Its own box (0..w, 0..h) to the page: flip, turn about the centre, move."""
    x: float
    y: float
    w: float
    h: float
    rotation: float = 0.0
    flip_x: bool = False
    flip_y: bool = False

    @classmethod
    def of(cls, s: "M.Shape") -> "Transform":
        return cls(s.x, s.y, s.w, s.h, s.rotation, s.flip_x, s.flip_y)

    def __call__(self, u: float, v: float) -> Point:
        if self.flip_x:
            u = self.w - u
        if self.flip_y:
            v = self.h - v
        cx, cy = self.w / 2, self.h / 2
        a = math.radians(self.rotation)
        ca, sa = math.cos(a), math.sin(a)
        du, dv = u - cx, v - cy
        return (self.x + cx + du * ca - dv * sa, self.y + cy + du * sa + dv * ca)

    def inverse(self, px: float, py: float) -> Point:
        cx, cy = self.w / 2, self.h / 2
        a = -math.radians(self.rotation)
        ca, sa = math.cos(a), math.sin(a)
        du, dv = px - self.x - cx, py - self.y - cy
        u, v = cx + du * ca - dv * sa, cy + du * sa + dv * ca
        if self.flip_x:
            u = self.w - u
        if self.flip_y:
            v = self.h - v
        return u, v

    def direction(self, du: float, dv: float) -> Point:
        """A direction in the box, on the page."""
        if self.flip_x:
            du = -du
        if self.flip_y:
            dv = -dv
        a = math.radians(self.rotation)
        return (du * math.cos(a) - dv * math.sin(a), du * math.sin(a) + dv * math.cos(a))


# ---------------------------------------------------------------------------
# Bands: thick lines with an arrowhead, along a centre line
# ---------------------------------------------------------------------------
def _unit(dx, dy) -> Point:
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-12 else (1.0, 0.0)


def band(points: Sequence[Point], width, head_len: float = 0.0, head_w: float = 0.0,
         start_w=None, tip: Optional[Point] = None) -> List[Point]:
    """A polygon: the centre line `points` widened to `width` (or from
    `start_w` to `width` along its length: a taper), with an arrowhead
    (`head_len` long, `head_w` wide) past its last point when head_len > 0,
    or pointing at `tip` when given."""
    pts = [p for k, p in enumerate(points) if k == 0 or math.hypot(
        p[0] - points[k - 1][0], p[1] - points[k - 1][1]) > 1e-9]
    if len(pts) < 2:
        return []
    lengths = [0.0]
    for a, b in pairwise(pts):
        lengths.append(lengths[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = lengths[-1] or 1.0
    left, right = [], []
    for k, (x, y) in enumerate(pts):
        if k == 0:
            dx, dy = _unit(pts[1][0] - x, pts[1][1] - y)
        elif k == len(pts) - 1:
            dx, dy = _unit(x - pts[k - 1][0], y - pts[k - 1][1])
        else:
            a = _unit(x - pts[k - 1][0], y - pts[k - 1][1])
            b = _unit(pts[k + 1][0] - x, pts[k + 1][1] - y)
            dx, dy = _unit(a[0] + b[0], a[1] + b[1])
        nx, ny = -dy, dx
        w = width if start_w is None else start_w + (width - start_w) * lengths[k] / total
        left.append((x + nx * w / 2, y + ny * w / 2))
        right.append((x - nx * w / 2, y - ny * w / 2))
    out = left[:]
    if head_len > 0 or tip is not None:
        x, y = pts[-1]
        if tip is not None:
            dx, dy = _unit(tip[0] - x, tip[1] - y)
            head_len = math.hypot(tip[0] - x, tip[1] - y)
        else:
            dx, dy = _unit(x - pts[-2][0], y - pts[-2][1])
        nx, ny = -dy, dx
        out += [(x + nx * head_w / 2, y + ny * head_w / 2), (x + dx * head_len, y + dy * head_len),
                (x - nx * head_w / 2, y - ny * head_w / 2)]
    return out + right[::-1]


def _ellipse_points(cx, cy, rx, ry, a0, a1, n: int = 48) -> List[Point]:
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# ---------------------------------------------------------------------------
# Shapes in their own box
# ---------------------------------------------------------------------------
def local_paths(kind: str, w: float, h: float, p=None) -> Tuple[Path, Path]:
    """(the outline, filled; lines drawn over it, not filled) of a shape of
    `kind` in the box (0, 0)–(w, h). `p(name)`: its settings."""
    p = p or (lambda name: float(M.PARAMS.get(kind, {}).get(name, 0.0)))
    out, extra = Path(), Path()
    w, h = max(float(w), 1e-6), max(float(h), 1e-6)
    if kind in ("rect", "text"):
        out.polygon([(0, 0), (w, 0), (w, h), (0, h)])
    elif kind == "rounded":
        r = max(0.0, min(p("corner"), w / 2, h / 2))
        out.move(r, 0).line(w - r, 0)
        out.arc(w - r, r, r, r, -90, 0).line(w, h - r)
        out.arc(w - r, h - r, r, r, 0, 90).line(r, h)
        out.arc(r, h - r, r, r, 90, 180).line(0, r)
        out.arc(r, r, r, r, 180, 270).close()
    elif kind == "ellipse":
        out.arc(w / 2, h / 2, w / 2, h / 2, 0, 360, connect=False).close()
    elif kind == "diamond":
        out.polygon([(w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2)])
    elif kind == "triangle":
        out.polygon([(w / 2, 0), (w, h), (0, h)])
    elif kind == "parallelogram":
        s = min(max(p("slant"), 0.0), 0.45) * w
        out.polygon([(s, 0), (w, 0), (w - s, h), (0, h)])
    elif kind == "trapezoid":
        s = min(max(p("slant"), 0.0), 0.45) * w
        out.polygon([(s, 0), (w - s, 0), (w, h), (0, h)])
    elif kind == "hexagon":
        s = min(0.25 * w, 0.5 * h)
        out.polygon([(s, 0), (w - s, 0), (w, h / 2), (w - s, h), (s, h), (0, h / 2)])
    elif kind == "octagon":
        c = 0.29 * min(w, h)
        out.polygon([(c, 0), (w - c, 0), (w, c), (w, h - c), (w - c, h), (c, h), (0, h - c),
                     (0, c)])
    elif kind == "star":
        n = max(3, int(round(p("points"))))
        inner = min(max(p("inner"), 0.1), 0.95)
        pts = []
        for i in range(2 * n):
            a = -math.pi / 2 + i * math.pi / n
            r = 1.0 if i % 2 == 0 else inner
            pts.append((w / 2 + r * w / 2 * math.cos(a), h / 2 + r * h / 2 * math.sin(a)))
        out.polygon(pts)
    elif kind == "cylinder":
        e = min(0.14 * h, 0.25 * w)
        out.move(0, e).line(0, h - e)
        out.arc(w / 2, h - e, w / 2, e, 180, 0).line(w, e)
        out.arc(w / 2, e, w / 2, e, 0, -180).close()
        extra.arc(w / 2, e, w / 2, e, 180, 0, connect=False)     # the top's front lip
    elif kind == "document":
        d = 0.1 * h
        out.move(0, 0).line(w, 0).line(w, h - d)
        out.cubic(w * 0.75, h - 3.2 * d, w * 0.45, h + 0.6 * d, 0, h - 1.2 * d)
        out.close()
    elif kind == "cloud":
        n = 9 if w >= h else 8
        cx, cy, rx, ry = w / 2, h / 2, w * 0.40, h * 0.34
        angles = [-90 + 360 * i / n + (8 if i % 2 else 0) for i in range(n)]
        pts = [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))
               for a in angles]
        bulge = 0.62
        out.move(*pts[0])
        for i in range(n):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
            mid = math.radians((angles[i] + angles[(i + 1) % n] + (360 if i == n - 1 else 0))
                               / 2)
            ox, oy = math.cos(mid) * w * 0.5, math.sin(mid) * h * 0.5
            span = math.hypot(x1 - x0, y1 - y0)
            k = bulge * span / max(math.hypot(ox, oy), 1e-9)
            out.cubic(x0 + ox * k, y0 + oy * k, x1 + ox * k, y1 + oy * k, x1, y1)
        out.close()
    elif kind == "callout":
        bh = 0.78 * h
        r = min(14.0, w / 4, bh / 3)
        tx = min(max(p("tail_x"), 0.05), 0.8) * w
        tw = min(0.16 * w, 40.0)
        out.move(r, 0).line(w - r, 0)
        out.arc(w - r, r, r, r, -90, 0).line(w, bh - r)
        out.arc(w - r, bh - r, r, r, 0, 90).line(tx + tw, bh).line(tx - 0.02 * w, h)
        out.line(tx, bh).line(r, bh)
        out.arc(r, bh - r, r, r, 90, 180).line(0, r)
        out.arc(r, r, r, r, 180, 270).close()
    elif kind == "arrow":
        t = min(max(p("shaft"), 0.05), 1.0) * h
        L = min(max(p("head"), 0.05) * w, 0.95 * w, 1.2 * h)
        out.polygon([(0, h / 2 - t / 2), (w - L, h / 2 - t / 2), (w - L, 0), (w, h / 2),
                     (w - L, h), (w - L, h / 2 + t / 2), (0, h / 2 + t / 2)])
    elif kind == "double_arrow":
        t = min(max(p("shaft"), 0.05), 1.0) * h
        L = min(max(p("head"), 0.05) * w, 0.45 * w, 1.2 * h)
        out.polygon([(0, h / 2), (L, 0), (L, h / 2 - t / 2), (w - L, h / 2 - t / 2), (w - L, 0),
                     (w, h / 2), (w - L, h), (w - L, h / 2 + t / 2), (L, h / 2 + t / 2), (L, h)])
    elif kind == "chevron":
        n = min(max(p("notch"), 0.0), 0.9) * min(w, h)
        out.polygon([(0, 0), (w - n, 0), (w, h / 2), (w - n, h), (0, h), (n, h / 2)])
    elif kind == "notched_arrow":
        t = min(max(p("shaft"), 0.05), 1.0) * h
        L = min(max(p("head"), 0.05) * w, 0.9 * w, 1.2 * h)
        nn = min(max(p("notch"), 0.0) * w, (w - L) * 0.9)
        out.polygon([(0, h / 2 - t / 2), (w - L, h / 2 - t / 2), (w - L, 0), (w, h / 2),
                     (w - L, h), (w - L, h / 2 + t / 2), (0, h / 2 + t / 2), (nn, h / 2)])
    elif kind == "curved_arrow":
        # An arch from the bottom left over to the right, the head pointing down.
        t = min(max(p("shaft"), 0.05), 0.6) * h
        hw = 2.3 * t
        hl = min(max(p("head"), 0.05) * h, 0.6 * h)
        xl, xr = t / 2, w - hw / 2
        cx, rx = (xl + xr) / 2, (xr - xl) / 2
        cy, ry = h, h - t / 2
        end = 360 - math.degrees(math.asin(min(hl / ry, 0.95)))
        line = _ellipse_points(cx, cy, rx, ry, 180, end)
        out.polygon(band(line, t, hl * 0.95, hw))
    elif kind == "circular_arrow":
        t = min(max(p("thickness"), 0.03), 0.4) * min(w, h)
        hw = 2.3 * t
        hl = 1.6 * t
        rx, ry = w / 2 - hw / 2, h / 2 - hw / 2
        sweep = min(max(p("sweep"), 30.0), 340.0)
        # The head's base short of the full sweep by its length (as an angle);
        # its tip on the circle at the end of the sweep.
        head_deg = math.degrees(hl / max(min(rx, ry), 1e-6))
        end = -90 + sweep
        line = _ellipse_points(w / 2, h / 2, rx, ry, -90, end - head_deg, 64)
        tip = (w / 2 + rx * math.cos(math.radians(end)), h / 2 + ry * math.sin(math.radians(end)))
        out.polygon(band(line, t, hl, hw, tip=tip))
    elif kind == "u_arrow":
        t = min(max(p("shaft"), 0.05), 0.45) * w
        hw = 2.3 * t
        hl = min(max(p("head"), 0.05) * h, 0.5 * h)
        xl, xr = t / 2, w - hw / 2
        r = (xr - xl) / 2
        top = min(r, h * 0.45) + t / 2
        line = [(xl, h)] + _ellipse_points((xl + xr) / 2, top, r, top - t / 2, 180, 360) + \
            [(xr, h - hl)]
        out.polygon(band(line, t, hl * 0.98, hw))
    elif kind == "freeform":
        out = drawn_path(SAMPLE_SQUIGGLE, w, h, closed=False, smooth=True)
    elif kind == "custom":
        out = drawn_path([[[0, 0.3], [0.6, 0.3], [0.6, 0], [1, 0.5], [0.6, 1], [0.6, 0.7],
                           [0, 0.7]]], w, h)
    else:
        out.polygon([(0, 0), (w, 0), (w, h), (0, h)])
    if kind in ("cloud", "curved_arrow", "circular_arrow"):
        out = _fit(out, w, h)                  # drawn freely: made to fill the box
    return out, extra


def _fit(path: Path, w: float, h: float) -> Path:
    """`path` scaled and moved to fill the box (0, 0)–(w, h) exactly."""
    x0, y0, x1, y1 = path.bounds()
    sx = w / (x1 - x0) if x1 > x0 else 1.0
    sy = h / (y1 - y0) if y1 > y0 else 1.0
    return path.transformed(lambda x, y: ((x - x0) * sx, (y - y0) * sy))


def drawn_path(paths: Sequence[Sequence[Sequence[float]]], w: float, h: float,
               closed: bool = True, smooth: bool = False) -> Path:
    """A freeform or combined shape's outline in its box: `paths` in
    fractions of it; `smooth` through the points as curves (Catmull–Rom,
    as cubics: each segment's controls a sixth of the neighbours' span along)."""
    out = Path()
    for sub in paths:
        pts = [(float(u) * w, float(v) * h) for u, v in sub]
        n = len(pts)
        if n < 2:
            continue
        if not smooth or n < 3:
            out.polygon(pts, closed=closed and n >= 3)
            continue
        out.move(*pts[0])
        last = n if closed else n - 1
        for i in range(last):
            p0 = pts[i - 1] if (i > 0 or closed) else pts[i]
            p1, p2 = pts[i], pts[(i + 1) % n]
            p3 = pts[(i + 2) % n] if (i + 2 < n or closed) else p2
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            out.cubic(c1[0], c1[1], c2[0], c2[1], p2[0], p2[1])
        if closed:
            out.close()
    return out


#: The palette's picture of a freeform shape (fractions of the box).
SAMPLE_SQUIGGLE = [[[0.05, 0.75], [0.25, 0.25], [0.5, 0.6], [0.75, 0.2], [0.95, 0.45]]]


def shape_paths(s: "M.Shape") -> Tuple[Path, Path]:
    """The shape's paths on the page."""
    tf = Transform.of(s)
    if s.kind in M.DRAWN:
        return drawn_path(s.paths, s.w, s.h, s.closed, s.smooth).transformed(tf), Path()
    fill, extra = local_paths(s.kind, s.w, s.h, s.param)
    return fill.transformed(tf), extra.transformed(tf)


def shape_rings(s: "M.Shape", tol: Optional[float] = None) -> List[Tuple[List[Point], bool]]:
    """Every outline of the shape on the page, as points, and whether closed
    (`tol`: curves to within that of the true ones)."""
    fill, _e = shape_paths(s)
    return fill.subpaths(tol)


def shape_polygon(s: "M.Shape") -> List[Point]:
    """The outline on the page as points (for clicks and the connectors' ends)."""
    subs = shape_rings(s)
    return subs[0][0] if subs else []


def text_box(s: "M.Shape") -> Tuple[float, float, float, float]:
    """(u, v, width, height) in the shape's own box where its text goes."""
    w, h = s.w, s.h
    pad = 8.0
    k = s.kind
    if k == "text":
        return (2, 2, w - 4, h - 4)
    if k in ("ellipse", "cloud"):
        return (0.15 * w, 0.15 * h, 0.7 * w, 0.7 * h)
    if k == "diamond":
        return (0.22 * w, 0.22 * h, 0.56 * w, 0.56 * h)
    if k == "triangle":
        return (0.25 * w, 0.45 * h, 0.5 * w, 0.5 * h)
    if k in ("parallelogram", "trapezoid"):
        s_ = min(max(s.param("slant"), 0), 0.45) * w
        return (s_ + pad / 2, pad, w - 2 * s_ - pad, h - 2 * pad)
    if k == "cylinder":
        e = min(0.14 * h, 0.25 * w)
        return (pad, 2 * e + 2, w - 2 * pad, h - 3 * e - 4)
    if k == "document":
        return (pad, pad, w - 2 * pad, 0.8 * h - pad)
    if k == "callout":
        return (pad, pad, w - 2 * pad, 0.78 * h - 2 * pad)
    if k in ("arrow", "notched_arrow", "double_arrow", "chevron"):
        return (0.08 * w, 0.2 * h, 0.72 * w, 0.6 * h)
    if k in M.DRAWN:
        return (0.15 * w, 0.15 * h, 0.7 * w, 0.7 * h)
    if k in ("star", "hexagon", "octagon"):
        return (0.2 * w, 0.25 * h, 0.6 * w, 0.5 * h)
    if k == "circular_arrow":
        return (0.25 * w, 0.25 * h, 0.5 * w, 0.5 * h)
    if k in ("curved_arrow", "u_arrow"):
        return (0.2 * w, 0.45 * h, 0.6 * w, 0.5 * h)
    return (pad, pad, w - 2 * pad, h - 2 * pad)


def shape_bounds(s: "M.Shape") -> Tuple[float, float, float, float]:
    """(x0, y0, x1, y1) on the page, turned and all."""
    tf = Transform.of(s)
    pts = [tf(u, v) for u, v in ((0, 0), (s.w, 0), (s.w, s.h), (0, s.h))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------------------
# Picking
# ---------------------------------------------------------------------------
def point_in_polygon(pt: Point, poly: Sequence[Point]) -> bool:
    """Whether `pt` is inside the ring `poly` (filled even–odd, so a ring that
    crosses itself counts where an odd number of its loops are). Borrowed:
    shapely.contains_xy on the ring made valid (boolean.py)."""
    if len(poly) < 3:
        return False
    import shapely
    from esdtools.tools.sketch_studio.boolean import _polygon
    return bool(shapely.contains_xy(_polygon(poly), float(pt[0]), float(pt[1])))


def dist_to_segment(pt: Point, a: Point, b: Point) -> float:
    """The distance from `pt` to the segment a–b. Borrowed: shapely's distance."""
    return dist_to_polyline(pt, [a, b])


def dist_to_polyline(pt: Point, pts: Sequence[Point], closed: bool = False) -> float:
    """The distance from `pt` to the line through `pts` (and back to the first
    when `closed`). Borrowed: shapely's distance (GEOS)."""
    if not pts:
        return float("inf")
    import shapely
    line = list(pts) + ([pts[0]] if closed and len(pts) > 2 else [])
    geom = shapely.Point(pts[0]) if len(line) == 1 else shapely.LineString(line)
    return float(shapely.distance(geom, shapely.Point(pt)))


def shape_hit(s: "M.Shape", pt: Point, tol: float = 4.0) -> bool:
    rings = shape_rings(s)
    filled = s.kind == "text" or (s.style.fill not in ("none", "")
                                  and s.style.fill_opacity > 0.02)
    if filled:
        inside = False                       # even–odd: a hole isn't inside
        for poly, closed in rings:
            if closed and point_in_polygon(pt, poly):
                inside = not inside
        if inside:
            return True
    if s.kind == "text":
        u, v = Transform.of(s).inverse(*pt)
        return -tol <= u <= s.w + tol and -tol <= v <= s.h + tol
    reach = tol + s.style.stroke_width / 2
    return any(dist_to_polyline(pt, poly, closed) <= reach for poly, closed in rings)


# ---------------------------------------------------------------------------
# Connectors
# ---------------------------------------------------------------------------
ANCHORS = {"n": (0.5, 0.0), "e": (1.0, 0.5), "s": (0.5, 1.0), "w": (0.0, 0.5),
           "c": (0.5, 0.5)}
NORMALS = {"n": (0.0, -1.0), "e": (1.0, 0.0), "s": (0.0, 1.0), "w": (-1.0, 0.0),
           "c": (0.0, 0.0)}


def ray_exit(poly: Sequence[Point], origin: Point, toward: Point) -> Optional[Point]:
    """Where the ray from `origin` towards `toward` last crosses `poly`.
    Borrowed: shapely's intersection of the ray (long enough to leave the
    ring's box) with the ring."""
    import shapely
    ox, oy = origin
    dx, dy = toward[0] - ox, toward[1] - oy
    d = math.hypot(dx, dy)
    if d < 1e-9 or len(poly) < 2:
        return None
    xs, ys = [p[0] for p in poly] + [ox], [p[1] for p in poly] + [oy]
    reach = 2.0 * (max(xs) - min(xs) + max(ys) - min(ys)) + 1.0
    ray = shapely.LineString([(ox, oy), (ox + dx / d * reach, oy + dy / d * reach)])
    hit = shapely.intersection(ray, shapely.LinearRing(poly) if len(poly) > 2
                               else shapely.LineString(poly))
    pts = shapely.get_coordinates(hit)
    if not len(pts):
        return None
    t = (pts[:, 0] - ox) * dx + (pts[:, 1] - oy) * dy
    k = int(np.argmax(t))
    return (float(pts[k, 0]), float(pts[k, 1])) if t[k] > 1e-12 else None


def anchor_point(s: "M.Shape", anchor: str) -> Tuple[Point, Point]:
    """(point, outward direction) of a named anchor of shape `s`, on the
    outline (a side's middle may be inside a diamond: the ray finds the edge)."""
    tf = Transform.of(s)
    u, v = ANCHORS.get(anchor, (0.5, 0.5))
    nx, ny = tf.direction(*NORMALS.get(anchor, (0.0, 0.0)))
    if anchor == "c":
        return tf(s.w / 2, s.h / 2), (0.0, 0.0)
    centre = tf(s.w / 2, s.h / 2)
    target = tf(u * s.w, v * s.h)
    edge = ray_exit(shape_polygon(s), centre, target) or target
    return edge, _unit(nx, ny)


def end_point(doc: "M.Sketch", end: "M.End", toward: Point, routing: str
              ) -> Tuple[Point, Point]:
    """(point, outward direction) of a connector's end, aiming at `toward`."""
    s = doc.get(end.item) if end.item else None
    if s is None or s.is_connector:
        d = _unit(toward[0] - end.x, toward[1] - end.y)
        if routing == "elbow":
            d = (math.copysign(1.0, d[0]), 0.0) if abs(d[0]) >= abs(d[1]) else \
                (0.0, math.copysign(1.0, d[1]))
        return (end.x, end.y), d
    if end.anchor in ANCHORS:
        return anchor_point(s, end.anchor)
    centre = s.center
    poly = shape_polygon(s)
    if routing in ("elbow", "curved"):
        # Out of the side that faces the other end (a curve then leaves and
        # arrives square to the sides, as flow charts draw them).
        dx, dy = toward[0] - centre[0], toward[1] - centre[1]
        d = (math.copysign(1.0, dx), 0.0) if abs(dx) >= abs(dy) else \
            (0.0, math.copysign(1.0, dy))
        p = ray_exit(poly, centre, (centre[0] + d[0], centre[1] + d[1])) or centre
        return p, d
    p = ray_exit(poly, centre, toward) or centre
    return p, _unit(p[0] - centre[0], p[1] - centre[1])


def _rounded_polyline(pts: List[Point], radius: float) -> List[Point]:
    """Corners of an orthogonal route rounded (as points)."""
    if len(pts) < 3 or radius <= 0:
        return pts
    out = [pts[0]]
    for k in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[k - 1], pts[k], pts[k + 1]
        a = math.hypot(x1 - x0, y1 - y0)
        b = math.hypot(x2 - x1, y2 - y1)
        r = min(radius, a / 2, b / 2)
        if r < 0.5:
            out.append(pts[k])
            continue
        p0 = (x1 + (x0 - x1) * r / a, y1 + (y0 - y1) * r / a)
        p2 = (x1 + (x2 - x1) * r / b, y1 + (y2 - y1) * r / b)
        for i in range(9):                    # a quadratic through the corner
            t = i / 8
            u = 1 - t
            out.append((u * u * p0[0] + 2 * u * t * x1 + t * t * p2[0],
                        u * u * p0[1] + 2 * u * t * y1 + t * t * p2[1]))
    out.append(pts[-1])
    return out


def _cubic_points(p0, c1, c2, p1, n: int = 40) -> List[Point]:
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p1[0],
                    u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p1[1]))
    return out


def route(doc: "M.Sketch", c: "M.Connector") -> List[Point]:
    """The connector's centre line, end to end, as points."""
    other_a = _end_target(doc, c.b)
    other_b = _end_target(doc, c.a)
    (p0, d0) = end_point(doc, c.a, other_a, c.routing)
    (p1, d1) = end_point(doc, c.b, p0 if not c.a.item else other_b, c.routing)
    if c.a.item and c.b.item and c.routing == "straight" and c.a.anchor not in ANCHORS:
        # Aim each end at the other's actual end.
        p0, d0 = end_point(doc, c.a, p1, c.routing)
    if c.routing == "elbow":
        pts = _elbow(p0, d0, p1, d1, c.bend)
        return _rounded_polyline(pts, 10.0)
    if c.routing == "curved":
        dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        k = max(30.0, 0.45 * dist)
        if d0 == (0.0, 0.0):
            d0 = _unit(p1[0] - p0[0], p1[1] - p0[1])
        if d1 == (0.0, 0.0):
            d1 = _unit(p0[0] - p1[0], p0[1] - p1[1])
        nx, ny = _unit(-(p1[1] - p0[1]), p1[0] - p0[0])
        c1 = (p0[0] + d0[0] * k + nx * c.bend, p0[1] + d0[1] * k + ny * c.bend)
        c2 = (p1[0] + d1[0] * k + nx * c.bend, p1[1] + d1[1] * k + ny * c.bend)
        return _cubic_points(p0, c1, c2, p1)
    if abs(c.bend) > 0.5:
        nx, ny = _unit(-(p1[1] - p0[1]), p1[0] - p0[0])
        mx, my = (p0[0] + p1[0]) / 2 + nx * c.bend * 4 / 3, (p0[1] + p1[1]) / 2 + ny * c.bend * 4 / 3
        return _cubic_points(p0, (mx, my), (mx, my), p1)
    return [p0, p1]


def _end_target(doc, end) -> Point:
    s = doc.get(end.item) if end.item else None
    if s is None or s.is_connector:
        return (end.x, end.y)
    if end.anchor in ANCHORS:
        return anchor_point(s, end.anchor)[0]
    return s.center


def _elbow(p0, d0, p1, d1, bend: float = 0.0) -> List[Point]:
    """An orthogonal route from p0 (leaving along d0) to p1 (arriving
    against d1), with one or two turns; `bend` moves the middle leg."""
    horiz0 = abs(d0[0]) >= abs(d0[1])
    horiz1 = abs(d1[0]) >= abs(d1[1])
    if d1 == (0.0, 0.0):
        horiz1 = horiz0
    if horiz0 and horiz1:
        mx = (p0[0] + p1[0]) / 2 + bend
        if abs(p0[1] - p1[1]) < 0.5:
            return [p0, p1]
        return [p0, (mx, p0[1]), (mx, p1[1]), p1]
    if not horiz0 and not horiz1:
        my = (p0[1] + p1[1]) / 2 + bend
        if abs(p0[0] - p1[0]) < 0.5:
            return [p0, p1]
        return [p0, (p0[0], my), (p1[0], my), p1]
    if horiz0:
        return [p0, (p1[0], p0[1]), p1]
    return [p0, (p0[0], p1[1]), p1]


def trim(pts: List[Point], start: float, end: float) -> List[Point]:
    """The polyline with `start` cut from its beginning and `end` from its
    end (lengths along it)."""
    def cut(points, d):
        if d <= 0:
            return list(points)
        acc = 0.0
        for k in range(1, len(points)):
            (x0, y0), (x1, y1) = points[k - 1], points[k]
            seg = math.hypot(x1 - x0, y1 - y0)
            if acc + seg >= d and seg > 0:
                t = (d - acc) / seg
                return [(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)] + list(points[k:])
            acc += seg
        return [points[-1], points[-1]]
    pts = cut(pts, start)
    pts = cut(pts[::-1], end)[::-1]
    return pts


def length(pts: Sequence[Point]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(pts))


def point_along(pts: Sequence[Point], frac: float) -> Tuple[Point, Point]:
    """(point, direction) at `frac` of the length of the polyline."""
    total = length(pts)
    target = total * frac
    acc = 0.0
    for a, b in pairwise(pts):
        seg = math.hypot(b[0] - a[0], b[1] - a[1])
        if acc + seg >= target and seg > 0:
            t = (target - acc) / seg
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), _unit(b[0] - a[0],
                                                                          b[1] - a[1])
        acc += seg
    if len(pts) >= 2:
        return pts[-1], _unit(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
    return (pts[0] if pts else (0.0, 0.0)), (1.0, 0.0)


@dataclass
class Head:
    path: Path
    filled: bool
    back: float                    # how far before the tip the line stops


def head_length(kind: str, size: float, line_w: float) -> float:
    return max(1.0, size) * (7.0 + 2.6 * line_w) if kind != "none" else 0.0


def arrowhead(kind: str, tip: Point, direction: Point, size: float, line_w: float) -> Head:
    """An arrowhead at `tip`, pointing along `direction`."""
    if kind == "none":
        return Head(Path(), False, 0.0)
    L = max(0.2, size) * (7.0 + 2.6 * line_w)
    dx, dy = _unit(*direction)
    nx, ny = -dy, dx
    tx, ty = tip
    pt = lambda back, side: (tx - dx * back + nx * side, ty - dy * back + ny * side)  # noqa: E731
    if kind == "arrow":
        return Head(Path().polygon([tip, pt(L, 0.42 * L), pt(L, -0.42 * L)]), True, 0.85 * L)
    if kind == "stealth":
        return Head(Path().polygon([tip, pt(L * 1.1, 0.45 * L), pt(0.72 * L, 0),
                                    pt(L * 1.1, -0.45 * L)]), True, 0.7 * L)
    if kind == "open":
        return Head(Path().polygon([pt(L, 0.45 * L), tip, pt(L, -0.45 * L)], closed=False),
                    False, line_w * 0.5)
    if kind == "circle":
        r = 0.32 * L
        cx, cy = pt(r, 0)
        return Head(Path().arc(cx, cy, r, r, 0, 360, connect=False).close(), True, 2 * r)
    if kind == "diamond":
        return Head(Path().polygon([tip, pt(0.6 * L, 0.32 * L), pt(1.2 * L, 0),
                                    pt(0.6 * L, -0.32 * L)]), True, 1.2 * L)
    if kind == "bar":
        return Head(Path().polygon([pt(0, 0.45 * L), pt(0, -0.45 * L)], closed=False), False, 0.0)
    return Head(Path(), False, 0.0)


@dataclass
class ConnectorGeometry:
    line: Path                      # stroked (empty when tapered)
    body: Path                      # filled (a tapered body)
    heads: List[Head]
    points: List[Point]             # the whole centre line, for clicks and the label
    label_at: Point


def connector_geometry(doc: "M.Sketch", c: "M.Connector") -> ConnectorGeometry:
    pts = route(doc, c)
    if len(pts) < 2 or length(pts) < 1e-6:
        pts = (pts or [(0.0, 0.0)]) * 2
    lw = max(0.5, float(c.style.stroke_width))
    heads: List[Head] = []
    start_cut = end_cut = 0.0
    if c.tapered:
        # A filled body from thin to wide, the head (if any) built in.
        w1 = max(lw * 3.0, 4.0)
        w0 = max(lw * 0.6, 1.0)
        hl = head_length("arrow", c.head_size, lw) * 1.15 if c.end_head != "none" else 0.0
        line = trim(pts, 0.0, hl)
        body = Path().polygon(band(line, w1, hl, w1 * 2.2 if hl else 0.0, start_w=w0))
        label_at = point_along(pts, 0.5)[0]
        return ConnectorGeometry(Path(), body, [], pts, label_at)
    if c.end_head != "none":
        tip_dir = point_along(pts, 1.0)[1]
        h = arrowhead(c.end_head, pts[-1], tip_dir, c.head_size, lw)
        heads.append(h)
        end_cut = h.back
    if c.start_head != "none":
        p, d = pts[0], _unit(pts[0][0] - pts[1][0], pts[0][1] - pts[1][1])
        h = arrowhead(c.start_head, p, d, c.head_size, lw)
        heads.append(h)
        start_cut = h.back
    total = length(pts)
    if start_cut + end_cut >= total * 0.95:
        scale = total * 0.95 / max(start_cut + end_cut, 1e-9)
        start_cut, end_cut = start_cut * scale, end_cut * scale
    line_pts = trim(pts, start_cut, end_cut)
    line = Path().polygon(line_pts, closed=False)
    return ConnectorGeometry(line, Path(), heads, pts, point_along(pts, 0.5)[0])


def connector_hit(doc: "M.Sketch", c: "M.Connector", pt: Point, tol: float = 5.0) -> bool:
    pts = route(doc, c)
    return dist_to_polyline(pt, pts) <= tol + c.style.stroke_width / 2


# ---------------------------------------------------------------------------
# Bounds of anything
# ---------------------------------------------------------------------------
def item_bounds(doc: "M.Sketch", item) -> Tuple[float, float, float, float]:
    if item.is_connector:
        pts = route(doc, item)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        pad = item.style.stroke_width + head_length(item.end_head, item.head_size,
                                                    item.style.stroke_width) * 0.5
        return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
    x0, y0, x1, y1 = shape_bounds(item)
    pad = item.style.stroke_width / 2 + (6 if item.style.shadow else 0)
    return x0 - pad, y0 - pad, x1 + pad, y1 + pad


def union_bounds(boxes: Iterable[Tuple[float, float, float, float]]):
    boxes = list(boxes)
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))
