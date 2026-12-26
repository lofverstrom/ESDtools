"""
extremes.py

Find the highest or lowest values of a field inside a region drawn on the map
(Plot: Overlays, Find extremes): a rectangle, an oval, a circle or a polygon.

What counts as an extreme (all optional, combined):

    count       how many to find (the strongest first)
    kind        maxima, minima, or both
    local       only local extremes (a peak or a trough: no neighbouring
                grid cell is higher / lower); off: simply the highest values
    height      only values above (maxima) / below (minima) this
    prominence  how far a peak stands above the highest saddle that joins
                it to a higher peak (a trough: below the lowest saddle to a
                deeper one), within the region, in the field's units: small
                bumps on the side of a big peak are left out
    distance    at least this far (km, along the Earth) from an extreme
                already found: one marker per feature; on a Section or
                Hovmöller (no Earth distance there), so many grid cells
                apart instead
    edge        leave out extremes on the region's edge (a value that only
                peaks there because the region cuts the feature)

The prominence is the topographic one, worked out over the region by
flooding from the top (a union-find): exact on a regular or curvilinear
grid (8 neighbours); on a mesh, the local and prominence tests are skipped.

No Qt in here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.core.geo import EARTH_KM, haversine_km  # noqa: F401  (EARTH_KM: callers')

KINDS = {"max": "Maxima", "min": "Minima", "both": "Both"}
#: The most extremes one search gives.
MAX_COUNT = 50


@dataclass
class ExtremeOptions:
    kind: str = "max"                  # max | min | both
    count: int = 1
    local: bool = True
    height: Optional[float] = None     # maxima above / minima below this
    prominence: Optional[float] = None
    distance_km: float = 0.0
    distance_cells: int = 0            # (a Section or Hovmöller) grid cells apart
    edge: bool = False                 # leave out extremes on the region's edge

    @classmethod
    def from_dict(cls, values: Dict[str, Any]) -> "ExtremeOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.kind = o.kind if o.kind in KINDS else "max"
        o.count = max(1, min(MAX_COUNT, int(o.count or 1)))
        o.distance_km = max(0.0, float(o.distance_km or 0.0))
        o.distance_cells = max(0, int(round(float(o.distance_cells or 0))))
        for key in ("height", "prominence"):
            v = getattr(o, key)
            try:
                v = None if v is None or v == "" else float(v)
            except (TypeError, ValueError):
                v = None
            setattr(o, key, v if v is not None and math.isfinite(v) else None)
        return o


@dataclass
class Extreme:
    lon: float
    lat: float
    value: float
    kind: str                          # max | min
    prominence: float = float("nan")
    index: Tuple[int, ...] = ()


# ---------------------------------------------------------------------------
# Regions
# ---------------------------------------------------------------------------
def _wrap(d):
    return (np.asarray(d, dtype=float) + 180.0) % 360.0 - 180.0


def region_mask(item: Dict[str, Any], lon, lat) -> np.ndarray:
    """Which of the points (lon, lat: arrays of one shape) are inside an
    Overlays shape (render/overlays: rect, ellipse, circle, polygon)."""
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    kind = item.get("kind")
    pts = [tuple(map(float, p)) for p in item.get("points") or []]
    size = [float(v) for v in item.get("size") or []]
    if kind == "rect" and len(pts) == 2:
        (lon0, lat0), (lon1, lat1) = pts
        lo, hi = min(lat0, lat1), max(lat0, lat1)
        width = lon1 - lon0
        if width >= 360.0 - 1e-9:
            in_lon = np.ones(lon.shape, bool)
        else:
            in_lon = ((lon - lon0) % 360.0) <= (width % 360.0) + 1e-9
        return in_lon & (lat >= lo) & (lat <= hi)
    if kind == "ellipse" and pts and len(size) >= 2:
        (clon, clat), (a, b) = pts[0], size[:2]
        return (_wrap(lon - clon) / max(a, 1e-9)) ** 2 + ((lat - clat) / max(b, 1e-9)) ** 2 <= 1
    if kind == "circle" and pts and size:
        clon, clat = pts[0]
        return haversine_km(clon, clat, lon, lat) <= size[0]
    if kind == "polygon" and len(pts) >= 3:
        from matplotlib.path import Path
        ring = [pts[0][0]]
        for x, _y in pts[1:]:
            ring.append(ring[-1] + float(_wrap(x - ring[-1])))
        lats = [p[1] for p in pts]
        close = ring[-1] + float(_wrap(ring[0] - ring[-1]))
        if abs(close - ring[0]) > 180.0:
            # The corners go round a pole: close the outline over that pole,
            # and read every longitude within the one turn the outline spans.
            pole = 90.0 if np.mean(lats) > 0 else -90.0
            poly = np.column_stack([ring + [close, close, ring[0]],
                                    lats + [lats[0], pole, pole]])
            lo = min(ring + [close])
            x = lo + (lon - lo) % 360.0
        else:
            ref = float(np.mean(ring))
            poly = np.column_stack([ring, lats])
            x = ref + _wrap(lon - ref)
        inside = Path(poly).contains_points(np.column_stack([x.ravel(), lat.ravel()]))
        return inside.reshape(lon.shape)
    raise ValueError("draw a rectangle, an oval, a circle or a polygon around the region")


# ---------------------------------------------------------------------------
# Peaks and their prominence
# ---------------------------------------------------------------------------
def _neighbours(shape: Tuple[int, int], periodic: bool):
    """Offsets of the 8 neighbours on a 2-D grid (x wraps when periodic)."""
    return [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0)]


def peaks_2d(z: np.ndarray, ok: np.ndarray, periodic: bool = False
             ) -> Tuple[np.ndarray, np.ndarray]:
    """The peaks (local maxima) of `z` (2-D) among the cells `ok`, and each
    one's prominence: (flat indices, prominences). Flooding from the top: each
    cell joins its higher neighbours' groups; where two groups meet (a
    saddle) the one with the lower peak ends, its prominence = its peak − the
    saddle. The highest peak's is its height above the lowest cell."""
    ny, nx = z.shape
    flat = z.ravel()
    good = ok.ravel() & np.isfinite(flat)
    order = np.flatnonzero(good)
    order = order[np.argsort(-flat[order], kind="stable")]
    parent = -np.ones(flat.size, dtype=np.int64)       # -1: not reached yet
    peak_of = np.zeros(flat.size, dtype=np.int64)       # a group's root -> its peak cell
    prom: Dict[int, float] = {}

    def find(i):
        root = i
        while parent[root] != root:
            root = parent[root]
        while parent[i] != root:                         # path compression
            parent[i], i = root, parent[i]
        return root

    offs = _neighbours((ny, nx), periodic)
    for i in order:
        y, x = divmod(int(i), nx)
        roots = set()
        for dy, dx in offs:
            yy, xx = y + dy, x + dx
            if not 0 <= yy < ny:
                continue
            if not 0 <= xx < nx:
                if not periodic:
                    continue
                xx %= nx
            j = yy * nx + xx
            if parent[j] >= 0:
                roots.add(find(j))
        if not roots:
            parent[i] = i                                # a new peak
            peak_of[i] = i
            continue
        roots = sorted(roots, key=lambda r: -flat[peak_of[r]])
        top = roots[0]
        parent[i] = top
        for r in roots[1:]:                              # a saddle: the lower peaks end
            p = int(peak_of[r])
            prom[p] = float(flat[p] - flat[i])
            parent[r] = top
    if order.size:
        lowest = float(flat[order[-1]])
        for i in order:
            if parent[i] == i and int(peak_of[i]) not in prom:
                p = int(peak_of[i])
                prom[p] = float(flat[p] - lowest)
    idx = np.array(sorted(prom, key=lambda p: -flat[p]), dtype=np.int64)
    return idx, np.array([prom[int(p)] for p in idx], dtype=float)


def _edge_cells(inside: np.ndarray) -> np.ndarray:
    """Cells of the region next to a cell outside it (or the grid's edge)."""
    pad = np.pad(inside, 1, constant_values=False)
    core = pad[1:-1, 1:-1].copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            core &= pad[1 + dy:pad.shape[0] - 1 + dy, 1 + dx:pad.shape[1] - 1 + dx]
    return inside & ~core


# ---------------------------------------------------------------------------
# The search
# ---------------------------------------------------------------------------
def find(z, lon, lat, inside: np.ndarray, opts: ExtremeOptions,
         periodic: bool = False) -> List[Extreme]:
    """The extremes of field `z` within `inside` (a mask of z's shape), by
    `opts`. `lon`, `lat`: each point's (z's shape, or 1-D for a regular
    grid). The strongest first; maxima and minima alternate with "both"."""
    z = np.ma.filled(np.ma.asarray(z, dtype=float), np.nan)
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    if z.ndim == 2 and lon.ndim == 1 and lat.ndim == 1 and lon.size == z.shape[1]:
        lon, lat = np.meshgrid(lon, lat)
    inside = np.asarray(inside, bool) & np.isfinite(z)
    if not inside.any():
        raise ValueError("the region has no data in it")
    grid = z.ndim == 2
    kinds = ("max", "min") if opts.kind == "both" else (opts.kind,)
    found: Dict[str, List[Extreme]] = {}
    for kind in kinds:
        sign = 1.0 if kind == "max" else -1.0
        f = sign * z
        if grid and opts.local:
            idx, proms = peaks_2d(f, inside, periodic)
        else:
            idx = np.flatnonzero(inside.ravel())
            idx = idx[np.argsort(-f.ravel()[idx], kind="stable")]
            proms = np.full(idx.size, np.nan)
            if grid and opts.prominence is not None:
                all_idx, all_p = peaks_2d(f, inside, periodic)
                pmap = dict(zip(all_idx.tolist(), all_p.tolist(), strict=True))
                proms = np.array([pmap.get(int(i), 0.0) for i in idx])
        edge = _edge_cells(inside).ravel() if (grid and opts.edge) else None
        chosen: List[Extreme] = []
        for i, p in zip(idx, proms, strict=True):
            v = float(z.ravel()[i])
            if opts.height is not None and sign * v < sign * opts.height:
                continue
            if opts.prominence is not None and not (p >= opts.prominence):
                continue
            if edge is not None and edge[i]:
                continue
            lo, la = float(lon.ravel()[i]), float(lat.ravel()[i])
            if opts.distance_km > 0 and any(
                    haversine_km(c.lon, c.lat, lo, la) < opts.distance_km for c in chosen):
                continue
            where = tuple(int(k) for k in np.unravel_index(i, z.shape))
            if opts.distance_cells > 0 and any(
                    max(abs(a - b) for a, b in zip(c.index, where, strict=True)) < opts.distance_cells
                    for c in chosen):
                continue
            chosen.append(Extreme(lo, la, v, kind, float(p), where))
            if len(chosen) >= opts.count:
                break
        found[kind] = chosen
    if opts.kind != "both":
        return found[opts.kind]
    out: List[Extreme] = []
    for a, b in zip(found["max"] + [None] * opts.count, found["min"] + [None] * opts.count, strict=False):
        out += [e for e in (a, b) if e is not None]
        if len(out) >= 2 * opts.count:
            break
    return out


def search(item: Dict[str, Any], z, lon, lat, opts: ExtremeOptions,
           periodic: bool = False) -> List[Extreme]:
    """The extremes of a layer's field `z` inside an Overlays shape `item`.
    `lon`, `lat`: 1-D axes of a regular grid, or each point's (z's shape)."""
    z = np.asarray(z)
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    if z.ndim == 2 and lon.ndim == 1 and lat.ndim == 1 and lon.size == z.shape[1]:
        lon, lat = np.meshgrid(lon, lat)
    if lon.shape != z.shape:
        raise ValueError("this layer's grid can't be searched")
    inside = region_mask(item, lon, lat)
    return find(z, lon, lat, inside, opts, periodic)


def search_box(z, x, y, box: Optional[Tuple[float, float, float, float]],
               opts: ExtremeOptions) -> List[Extreme]:
    """The extremes of a Section's or Hovmöller's field `z` (y by x) inside
    `box` (x0, x1, y0, y1, in the axes' own values; None: all of it). `x`,
    `y`: the axes (1-D), or each point's (z's shape). The extremes' `lon`
    and `lat` are then their x and y."""
    z = np.asarray(z)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if z.ndim != 2:
        raise ValueError("this layer isn't a field of two dimensions")
    if x.ndim == 1 and y.ndim == 1 and x.size == z.shape[1] and y.size == z.shape[0]:
        x, y = np.meshgrid(x, y)
    if x.shape != z.shape or y.shape != z.shape:
        raise ValueError("this layer's grid can't be searched")
    if box is None:
        inside = np.ones(z.shape, bool)
    else:
        x0, x1, y0, y1 = (float(v) for v in box)
        inside = ((x >= min(x0, x1)) & (x <= max(x0, x1))
                  & (y >= min(y0, y1)) & (y <= max(y0, y1)))
    return find(z, x, y, inside, opts)


def fmt(value: float, units: str = "") -> str:
    """The value as a label: 12.3 K, the units as shown elsewhere (tidied:
    m s-1 as m/s, degC as °C; core/unit_text.py)."""
    if not math.isfinite(value):
        return "–"
    from esdtools.core.unit_text import shown
    text = f"{value:.3g}" if abs(value) < 1e4 else f"{value:.4g}"
    return f"{text} {shown(units)}".strip()
