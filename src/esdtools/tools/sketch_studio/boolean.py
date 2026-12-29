"""
boolean.py

Combining shapes (no Qt): the union (merge), intersection, difference
(subtract) and exclusive-or of regions, each region one or more rings of
points (filled even–odd, so a ring inside another is a hole, and a ring that
crosses itself is filled where an odd number of its loops are).

Borrowed: shapely (GEOS) does the work: each region is the exclusive-or of
its rings' polygons (shapely.make_valid for a ring that crosses itself), the
operation is shapely's union_all, intersection, difference or
symmetric_difference, and the result's rings are read back (points along a
straight edge dropped: shapely.simplify with no tolerance to speak of).
"""
from __future__ import annotations

from functools import reduce
from typing import List, Sequence, Tuple

import numpy as np

Point = Tuple[float, float]
Ring = List[Point]
Region = List[Ring]


def ring_area(ring: Sequence[Point]) -> float:
    """Signed area (the shoelace formula; positive anticlockwise in x-right,
    y-up coordinates)."""
    r = np.asarray(ring, dtype=float)
    if len(r) < 3:
        return 0.0
    x, y = r[:, 0], r[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2


def _polygon(ring: Sequence[Point]):
    """One ring as a valid shapely geometry (the parts of a ring that crosses
    itself, even–odd)."""
    import shapely
    poly = shapely.Polygon(ring)
    return poly if poly.is_valid else shapely.make_valid(poly)


def geometry(region: Region):
    """A region as one shapely geometry: its rings filled even–odd."""
    import shapely
    parts = [_polygon(r) for r in region if len(r) >= 3]
    if not parts:
        return shapely.Polygon()
    return reduce(shapely.symmetric_difference, parts)


def region_area(region: Region) -> float:
    """The area filled even–odd (rings may be holes)."""
    return float(geometry(region).area)


def inside(pts: np.ndarray, region: Region) -> np.ndarray:
    """Whether each point (n × 2) is in the region (filled even–odd).
    Borrowed: shapely.contains_xy."""
    import shapely
    pts = np.asarray(pts, dtype=float).reshape(-1, 2)
    if not region:
        return np.zeros(len(pts), dtype=bool)
    return np.asarray(shapely.contains_xy(geometry(region), pts[:, 0], pts[:, 1]), bool)


def combine(regions: Sequence[Region], op: str = "union") -> Region:
    """The rings of `op` applied to `regions` (in order: subtract takes the
    rest from the first; xor: where an odd number of them are). Outer rings
    come first, largest first, then the holes."""
    import shapely
    regions = [[list(map(tuple, ring)) for ring in reg if len(ring) >= 3] for reg in regions]
    shapes = [geometry(r) for r in regions if r]
    if not shapes:
        return []
    if op == "union":
        result = shapely.union_all(shapes)
    elif op == "intersect":
        result = reduce(shapely.intersection, shapes)
    elif op == "subtract":
        result = shapely.difference(shapes[0], shapely.union_all(shapes[1:])) \
            if len(shapes) > 1 else shapes[0]
    elif op == "xor":
        result = reduce(shapely.symmetric_difference, shapes)
    else:
        raise ValueError(f"unknown operation {op!r}")
    bounds = np.asarray(shapely.bounds(result), dtype=float)
    span = float(np.nanmax(bounds[2:] - bounds[:2])) if np.all(np.isfinite(bounds)) else 1.0
    result = shapely.simplify(result, 1e-9 * max(span, 1.0))    # (straight edges' extra points)
    polys = [g for g in shapely.get_parts(result) if g.geom_type == "Polygon" and g.area > 0]
    polys.sort(key=lambda g: -g.area)
    outer = [_ring(g.exterior) for g in polys]
    holes = [_ring(h) for g in polys for h in g.interiors]
    return [r for r in outer + holes if len(r) >= 3]


def _ring(ring) -> Ring:
    """A shapely ring's points, without the closing repeat of the first."""
    return [(float(x), float(y)) for x, y in list(ring.coords)[:-1]]
