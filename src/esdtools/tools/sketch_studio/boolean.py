"""
boolean.py

Combining shapes (no Qt): the union (merge), intersection, difference
(subtract) and exclusive-or of regions, each region one or more rings of
points (filled even–odd, so a ring inside another is a hole).

How: every ring's edges are split where any two edges cross or touch; a piece
of edge is kept when the result is filled on one side of it and empty on the
other (tested just to its left and right), turned so the filled side is on
its left, and the kept pieces are joined end to end into the result's rings.
The same test serves every operation, and edges two shapes share (side by
side, or on top of each other) come out right without special cases: a
shared edge with filling on both sides, or on neither, isn't kept.

Written for Plot Studio (the method is the usual "boundary evaluation" of
polygon Boolean operations); no code is borrowed.
"""
from __future__ import annotations

from itertools import pairwise
import math
from typing import Callable, Dict, List, Sequence, Tuple

import numpy as np

Point = Tuple[float, float]
Ring = List[Point]
Region = List[Ring]


def ring_area(ring: Sequence[Point]) -> float:
    """Signed area (shoelace)."""
    a = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2


def region_area(region: Region) -> float:
    """The area filled even–odd (rings may be holes), by sampling-free sums:
    the absolute areas of the rings, holes subtracted by their nesting."""
    total = 0.0
    for k, ring in enumerate(region):
        depth = sum(1 for j, other in enumerate(region)
                    if j != k and _inside_ring(np.array([_centroid_in(ring)]), other)[0])
        total += abs(ring_area(ring)) * (1 if depth % 2 == 0 else -1)
    return total


def _centroid_in(ring: Sequence[Point]) -> Point:
    """A point just inside a ring (beside its first edge)."""
    (x0, y0), (x1, y1) = ring[0], ring[1 % len(ring)]
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1.0
    s = 1e-4 * max(1.0, n)
    side = 1.0 if ring_area(ring) > 0 else -1.0
    # Left of the edge is inside for a ring of positive area (x right, y down: "left"
    # here is the (−dy, dx) side).
    return (mx - dy / n * s * side, my + dx / n * s * side)


def _inside_ring(pts: np.ndarray, ring: Sequence[Point]) -> np.ndarray:
    """Even–odd point-in-ring for many points (numpy, crossing count)."""
    r = np.asarray(ring, dtype=float)
    x0, y0 = r[:, 0], r[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    px, py = pts[:, 0:1], pts[:, 1:2]
    crosses = (y0 > py) != (y1 > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        xi = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
    return (crosses & (px < xi)).sum(axis=1) % 2 == 1


def inside(pts: np.ndarray, region: Region) -> np.ndarray:
    out = np.zeros(len(pts), dtype=bool)
    for ring in region:
        if len(ring) >= 3:
            out ^= _inside_ring(pts, ring)
    return out


def _rule(op: str, n: int) -> Callable[[np.ndarray], np.ndarray]:
    """Whether the result is filled, from each region's in/out (regions × points)."""
    if op == "union":
        return lambda m: m.any(axis=0)
    if op == "intersect":
        return lambda m: m.all(axis=0)
    if op == "subtract":
        return lambda m: m[0] & ~m[1:].any(axis=0) if n > 1 else m[0]
    if op == "xor":
        return lambda m: m.sum(axis=0) % 2 == 1
    raise ValueError(f"unknown operation {op!r}")


def _edges(regions: Sequence[Region]) -> np.ndarray:
    segs = []
    for region in regions:
        for ring in region:
            n = len(ring)
            if n < 3:
                continue
            for i in range(n):
                (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % n]
                if (x0, y0) != (x1, y1):
                    segs.append((x0, y0, x1, y1))
    return np.asarray(segs, dtype=float).reshape(-1, 4)


def _split_params(E: np.ndarray, tol: float) -> List[List[float]]:
    """For every edge, where (0..1 along it) it must be split: where another
    edge crosses it, or another edge's end lies on it."""
    n = len(E)
    out: List[List[float]] = [[0.0, 1.0] for _ in range(n)]
    p = E[:, :2]
    d = E[:, 2:] - E[:, :2]
    length2 = (d * d).sum(axis=1)
    chunk = max(1, 2_000_000 // max(n, 1))
    ends = np.concatenate([E[:, :2], E[:, 2:]])
    for a in range(0, n, chunk):
        b = min(n, a + chunk)
        pa, da = p[a:b, None, :], d[a:b, None, :]
        pb, db = p[None, :, :], d[None, :, :]
        den = da[..., 0] * db[..., 1] - da[..., 1] * db[..., 0]
        w = pb - pa
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (w[..., 0] * db[..., 1] - w[..., 1] * db[..., 0]) / den
            u = (w[..., 0] * da[..., 1] - w[..., 1] * da[..., 0]) / den
        hit = (np.abs(den) > 1e-12) & (t > 1e-9) & (t < 1 - 1e-9) & (u >= -1e-9) & \
            (u <= 1 + 1e-9)
        rows, cols = np.nonzero(hit)
        for r, c in zip(rows, cols, strict=True):
            out[a + r].append(float(t[r, c]))
        # Ends of other edges lying on this one (touching, or overlapping
        # along the same line).
        q = ends[None, :, :] - pa                                     # (k, 2n, 2)
        L2 = length2[a:b, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            s = (q[..., 0] * da[..., 0] + q[..., 1] * da[..., 1]) / L2
        cx = pa[..., 0] + s * da[..., 0]
        cy = pa[..., 1] + s * da[..., 1]
        dist = np.hypot(ends[None, :, 0] - cx, ends[None, :, 1] - cy)
        on = (s > 1e-9) & (s < 1 - 1e-9) & (dist < tol)
        rows, cols = np.nonzero(on)
        for r, c in zip(rows, cols, strict=True):
            out[a + r].append(float(s[r, c]))
    return out


def combine(regions: Sequence[Region], op: str = "union") -> Region:
    """The rings of `op` applied to `regions` (in order: subtract takes the
    rest from the first). Outer rings come first, largest first."""
    regions = [[list(map(tuple, ring)) for ring in reg if len(ring) >= 3] for reg in regions]
    regions = [r for r in regions if r]
    if not regions:
        return []
    E = _edges(regions)
    if not len(E):
        return []
    span = float(max(np.ptp(E[:, [0, 2]]), np.ptp(E[:, [1, 3]]), 1.0))
    tol = 1e-7 * span
    params = _split_params(E, tol)
    pieces = []
    for (x0, y0, x1, y1), ts in zip(E, params, strict=True):
        ts = sorted(set(round(t, 12) for t in ts))
        for t0, t1 in pairwise(ts):
            if t1 - t0 < 1e-12:
                continue
            a = (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0)
            b = (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)
            if math.hypot(b[0] - a[0], b[1] - a[1]) > tol:
                pieces.append((a, b))
    if not pieces:
        return []
    P = np.asarray(pieces, dtype=float)                                # (m, 2, 2)
    mid = P.mean(axis=1)
    d = P[:, 1] - P[:, 0]
    n = np.hypot(d[:, 0], d[:, 1])[:, None]
    normal = np.column_stack([-d[:, 1], d[:, 0]]) / n
    eps = max(1e-5 * span, 10 * tol)
    left, right = mid + normal * eps, mid - normal * eps
    rule = _rule(op, len(regions))
    in_left = rule(np.array([inside(left, reg) for reg in regions]))
    in_right = rule(np.array([inside(right, reg) for reg in regions]))
    keep = in_left != in_right
    # Turned so the filled side is on the left.
    kept = []
    seen = set()
    q = lambda p: (round(p[0] / tol), round(p[1] / tol))  # noqa: E731
    for k in np.flatnonzero(keep):
        a, b = tuple(P[k, 0]), tuple(P[k, 1])
        if not in_left[k]:
            a, b = b, a
        key = (q(a), q(b))
        if key in seen:                       # the same edge from two shapes: once
            continue
        seen.add(key)
        kept.append((a, b))
    return _chain(kept, q)


def _chain(segments: List[Tuple[Point, Point]], q) -> Region:
    """Directed segments joined end to start into closed rings."""
    out_from: Dict[tuple, List[int]] = {}
    for i, (a, _b) in enumerate(segments):
        out_from.setdefault(q(a), []).append(i)
    used = [False] * len(segments)
    rings: Region = []
    for start in range(len(segments)):
        if used[start]:
            continue
        ring = []
        i = start
        while True:
            used[i] = True
            a, b = segments[i]
            ring.append(a)
            nxt = [j for j in out_from.get(q(b), []) if not used[j]]
            if not nxt:
                break
            if len(nxt) > 1:
                # Several ways on (shapes touching at a point): the sharpest
                # turn to the left keeps each ring simple.
                dx, dy = b[0] - a[0], b[1] - a[1]
                heading = math.atan2(dy, dx)

                def turn(j):
                    c, e = segments[j]
                    ang = math.atan2(e[1] - c[1], e[0] - c[0]) - heading
                    return (ang + math.pi) % (2 * math.pi)
                nxt.sort(key=turn)
            i = nxt[0]
        ring = _tidy(ring)
        if len(ring) >= 3 and abs(ring_area(ring)) > 1e-9:
            rings.append(ring)
    # Outer rings (positive area, the filled side left) first, largest first.
    rings.sort(key=lambda r: (ring_area(r) < 0, -abs(ring_area(r))))
    return rings


def _tidy(ring: Ring) -> Ring:
    """Points in a straight line along an edge dropped."""
    pts = list(ring)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        out = []
        n = len(pts)
        for i in range(n):
            (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[(i + 1) % n]
            cross = (x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)
            scale = math.hypot(x1 - x0, y1 - y0) * math.hypot(x2 - x1, y2 - y1)
            if scale > 0 and abs(cross) < 1e-9 * scale and \
                    (x1 - x0) * (x2 - x1) + (y1 - y0) * (y2 - y1) > 0:
                changed = True
                continue
            out.append(pts[i])
        pts = out
    return pts
