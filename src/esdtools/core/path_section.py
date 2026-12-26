"""
path_section.py

A Section along any path: the field sampled along a line of points on the
map (across the Andes, along a ship track, through a hurricane), so the
Section's horizontal axis is the distance along it and its vertical axis a
level (or time, or nothing: a line). No Qt.

    PATH_DIM                       the Section's x "dimension" for a path
    parse_path(text) -> (points, why)   "75W 10S; 60W 15S" or "-75, -10; -60, -15"
    path_text(points) -> str       the points as typed back: "75°W 10°S; 60°W 15°S"
    densify(points, step_km)       (lon, lat, distance km, the corners' distances)
    along(da, ds, var, points)     the DataArray sampled along the path, its
                                   horizontal dimensions replaced by PATH_DIM,
                                   with the distance as that coordinate

Between the points the path follows the great circle (the shortest way on
the globe), sampled about as finely as the grid (at least MIN_SAMPLES,
at most MAX_SAMPLES points). On a regular latitude/longitude grid each sample
is interpolated from the four grid points around it (bilinear, longitude
round the globe when the grid is global; missing neighbours left out); on a
curvilinear grid or a mesh it takes the nearest grid point (by distance on
the sphere: scipy's cKDTree on unit vectors when scipy is there).

Borrowed: the great circle between two points by spherical linear
interpolation of their unit vectors (Shoemake's slerp, as in "Aviation
Formulary", intermediate points on a great circle:
https://edwilliams.org/avform147.htm#Intermediate); the haversine distance.
"""
from __future__ import annotations

import math
import re
from typing import List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core.geo import EARTH_KM, haversine_km  # noqa: F401  (PS.EARTH_KM)
from esdtools.core.geo import lonlat as _lonlat, xyz as _unit

PATH_DIM = "path"
MIN_SAMPLES = 40
MAX_SAMPLES = 800

_NUM = r"[-+]?\d+(?:\.\d+)?"


# ---------------------------------------------------------------------------
# Typing a path
# ---------------------------------------------------------------------------
def _coord(text: str) -> Tuple[Optional[float], str]:
    """(value, "lat"/"lon"/"") from '10S', '75W', '-30'."""
    m = re.fullmatch(rf"\s*({_NUM})\s*°?\s*([NSEWnsew]?)\s*", text)
    if not m:
        return None, ""
    value, hemi = float(m.group(1)), m.group(2).upper()
    if hemi in ("S", "W"):
        value = -value
    return value, ("lat" if hemi in ("N", "S") else "lon" if hemi in ("E", "W") else "")


def parse_path(text: str) -> Tuple[List[List[float]], str]:
    """Points [[lon, lat], ...] from what was typed: points separated by ";"
    (or new lines), each "lon, lat" or "lon lat", or with hemispheres in
    either order ("75W 10S", "10S 75W"). Returns (points, "") or ([], why)."""
    raw = (text or "").strip()
    if not raw:
        return [], "Type two points or more: 75W 10S; 60W 15S"
    out: List[List[float]] = []
    for part in [p for p in re.split(r"[;\n]", raw) if p.strip()]:
        bits = [b for b in re.split(r"[,\s]+", part.strip()) if b]
        if len(bits) != 2:
            return [], f"“{part.strip()}”: a point is a longitude and a latitude"
        (a, ka), (b, kb) = _coord(bits[0]), _coord(bits[1])
        if a is None or b is None:
            return [], f"“{part.strip()}”: not a longitude and a latitude"
        lon, lat = (b, a) if (ka == "lat" or kb == "lon") else (a, b)
        if not -90.0 <= lat <= 90.0:
            return [], f"“{part.strip()}”: latitude {lat:g} is beyond ±90"
        out.append([float(lon), float(lat)])
    if len(out) < 2:
        return [], "A path needs two points or more"
    return out, ""


def _deg_text(v: float, pos: str, neg: str) -> str:
    a = abs(float(v))
    text = f"{a:.0f}" if a == round(a) else f"{a:.1f}".rstrip("0").rstrip(".")
    return f"{text}°{pos if v > 0 else neg if v < 0 else ''}"


def point_text(lon: float, lat: float) -> str:
    """'75°W 10°S'."""
    lon = (float(lon) + 180.0) % 360.0 - 180.0
    return f"{_deg_text(lon, 'E', 'W')} {_deg_text(lat, 'N', 'S')}"


def path_text(points: Sequence[Sequence[float]]) -> str:
    return "; ".join(point_text(p[0], p[1]) for p in points or [])


# ---------------------------------------------------------------------------
# Along the great circles
# ---------------------------------------------------------------------------
def densify(points: Sequence[Sequence[float]], step_km: float
            ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(lon, lat, distance from the start in km, each corner's distance):
    samples along the great circles between the points, about `step_km`
    apart (between MIN_SAMPLES and MAX_SAMPLES in all), every corner one."""
    pts = np.asarray(points, float)
    seg = np.array([float(haversine_km(pts[i, 0], pts[i, 1], pts[i + 1, 0], pts[i + 1, 1]))
                    for i in range(len(pts) - 1)])
    total = float(seg.sum())
    if total <= 0:
        raise ValueError("the path's points are all in one place")
    n_total = int(np.clip(round(total / max(step_km, 1e-6)), MIN_SAMPLES, MAX_SAMPLES))
    lons, lats, dists = [], [], []
    start = 0.0
    corners = [0.0]
    for i, d in enumerate(seg):
        n = max(2, int(round(n_total * d / total)) + 1)
        a, b = _unit(pts[i, 0], pts[i, 1]), _unit(pts[i + 1, 0], pts[i + 1, 1])
        omega = math.acos(float(np.clip(np.dot(a, b), -1.0, 1.0)))
        t = np.linspace(0.0, 1.0, n)
        if i > 0:
            t = t[1:]                          # (the corner is the last segment's end)
        if omega < 1e-12:
            v = np.repeat(a[None, :], t.size, axis=0)
        else:
            s = math.sin(omega)
            v = (np.sin((1 - t) * omega)[:, None] * a + np.sin(t * omega)[:, None] * b) / s
        lo, la = _lonlat(v)
        lons.append(lo)
        lats.append(la)
        dists.append(start + t * d)
        start += d
        corners.append(start)
    return (np.concatenate(lons), np.concatenate(lats), np.concatenate(dists),
            np.asarray(corners))


# ---------------------------------------------------------------------------
# Sampling a field
# ---------------------------------------------------------------------------
def _grid_step_km(var, ds) -> float:
    """About how far apart the grid points are (for the sampling)."""
    try:
        lat = np.asarray(ds[var.lat_name].values, float)
        if lat.ndim == 1 and lat.size > 1:
            return float(np.nanmedian(np.abs(np.diff(lat)))) * 111.2
        flat = lat.ravel()
        return max(20000.0 / math.sqrt(max(flat.size, 1) / 2.0), 5.0)
    except Exception:                          # noqa: BLE001
        return 100.0


def _frac_index(coords: np.ndarray, targets: np.ndarray, periodic: bool
                ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(i0, i1, weight of i1, inside) for each target along a 1-D coordinate
    (sorted either way; longitude round the globe when `periodic`)."""
    c = np.asarray(coords, float)
    n = c.size
    order = np.argsort(c)
    cs = c[order]
    t = np.asarray(targets, float)
    if periodic:
        t = cs[0] + (t - cs[0]) % 360.0
        ext = np.concatenate([cs, [cs[0] + 360.0]])
        k = np.clip(np.searchsorted(ext, t, side="right") - 1, 0, n - 1)
        lo, hi = ext[k], ext[k + 1]
        w = np.where(hi > lo, (t - lo) / np.where(hi > lo, hi - lo, 1.0), 0.0)
        i0 = order[k]
        i1 = order[(k + 1) % n]
        return i0, i1, w, np.ones(t.shape, bool)
    inside = (t >= cs[0] - 1e-9) & (t <= cs[-1] + 1e-9)
    k = np.clip(np.searchsorted(cs, t, side="right") - 1, 0, max(n - 2, 0))
    lo, hi = cs[k], cs[np.minimum(k + 1, n - 1)]
    w = np.where(hi > lo, (t - lo) / np.where(hi > lo, hi - lo, 1.0), 0.0)
    return order[k], order[np.minimum(k + 1, n - 1)], np.clip(w, 0.0, 1.0), inside


def _nearest(lon2d, lat2d, lons, lats) -> np.ndarray:
    """The flat index of the grid point nearest each sample (on the sphere)."""
    grid = _unit(np.ravel(lon2d), np.ravel(lat2d))
    ok = np.all(np.isfinite(grid), axis=1)
    where = np.flatnonzero(ok)
    from scipy.spatial import cKDTree
    _d, k = cKDTree(grid[ok]).query(_unit(lons, lats))
    return where[k]


def _pick(da, dims: Sequence[str], indices: Sequence[np.ndarray]):
    """(values with `dims` replaced by one sample axis at the end, the other
    dims): the points (indices[0][k], indices[1][k], ...) of `dims`, read as
    the smallest block holding them (outer indexing, which every backend
    reads lazily), then picked out here."""
    uniq = [np.unique(ix) for ix in indices]
    # The bare values (xarray's Variable: no coordinates to index alongside).
    bare = getattr(da, "variable", None)
    if bare is None:
        bare = type(da)(np.asarray(da.values), da.dims)
    block = bare.isel({d: u for d, u in zip(dims, uniq, strict=True)})
    others = [d for d in block.dims if d not in dims]
    vals = np.asarray(block.transpose(*others, *dims).values, float)
    local = tuple(np.searchsorted(u, ix) for u, ix in zip(uniq, indices, strict=True))
    return vals[(Ellipsis,) + local], others


def along(da, ds, var, points: Sequence[Sequence[float]]):
    """`da` (with the variable's horizontal dimensions, and any others)
    sampled along the path: (a DataArray with the other dimensions and
    PATH_DIM last, the distance in km as its coordinate, the corners'
    distances and names in that coordinate's attributes; a note in words)."""
    import xarray as xr
    pts = [[float(p[0]), float(p[1])] for p in points or []]
    if len(pts) < 2:
        raise ValueError("a path needs two points or more (draw a Line on the map, or type "
                         "them)")
    if not var.lat_name or not var.lon_name:
        raise ValueError("the variable has no latitude and longitude to follow a path on")
    lons, lats, dist, corners = densify(pts, _grid_step_km(var, ds))
    lat = np.asarray(ds[var.lat_name].values, float)
    lon = np.asarray(ds[var.lon_name].values, float)
    u = str(getattr(ds[var.lat_name], "attrs", {}).get("units", "")).lower()
    if u.startswith("rad"):
        lat, lon = np.rad2deg(lat), np.rad2deg(lon)
    if var.grid == "regular" and lat.ndim == 1 and lon.ndim == 1:
        step = float(np.nanmedian(np.abs(np.diff(np.sort(lon))))) if lon.size > 1 else 360.0
        # Global in longitude: round the globe; else the samples in the grid's
        # own longitudes (0..360 or -180..180), off the grid where it isn't.
        periodic = lon.size > 2 and (np.nanmax(lon) - np.nanmin(lon)) + 1.5 * step >= 360.0
        j0, j1, wj, in_y = _frac_index(lat, lats, False)
        targets = lons if periodic else np.nanmin(lon) + (lons - np.nanmin(lon)) % 360.0
        i0, i1, wi, in_x = _frac_index(lon, targets, periodic)
        inside = in_y & in_x
        total = weight = None
        others: List[str] = []
        for jj, ii, w in ((j0, i0, (1 - wj) * (1 - wi)), (j0, i1, (1 - wj) * wi),
                          (j1, i0, wj * (1 - wi)), (j1, i1, wj * wi)):
            vals, others = _pick(da, (var.y_dim, var.x_dim), (jj, ii))
            ok = np.isfinite(vals)
            wb = np.broadcast_to(w, vals.shape) * ok
            part = np.where(ok, vals, 0.0) * wb
            total = part if total is None else total + part
            weight = wb if weight is None else weight + wb
        with np.errstate(invalid="ignore", divide="ignore"):
            values = np.where(weight > 1e-9, total / weight, np.nan)
        values = np.where(np.broadcast_to(inside, values.shape), values, np.nan)
        how = "interpolated from the four grid points around each"
    else:
        lon2d, lat2d = (np.meshgrid(lon, lat) if lat.shape != lon.shape else (lon, lat))
        k = _nearest(lon2d, lat2d, lons, lats)
        if var.grid == "unstructured":
            values, others = _pick(da, (var.x_dim,), (k,))
        else:
            dims = tuple(str(d) for d in ds[var.lat_name].dims)
            j, i = np.unravel_index(k, lat2d.shape)
            values, others = _pick(da, dims, (j, i))
        how = "the nearest grid point to each"
    coord = xr.DataArray(dist, dims=(PATH_DIM,))
    coords = {PATH_DIM: coord}
    # The other dimensions keep their own values (a level cropped on the
    # Pre-process page stays cropped on the Section's axis).
    for dim in others:
        if dim in da.coords and da.coords[dim].dims == (dim,):
            coords[dim] = da.coords[dim]
    out = xr.DataArray(values, dims=tuple(others) + (PATH_DIM,), coords=coords)
    out[PATH_DIM].attrs.update({
        "corner_km": [float(c) for c in corners],
        "corner_labels": [point_text(p[0], p[1]) for p in pts],
        "sample_lon": [float(v) for v in lons], "sample_lat": [float(v) for v in lats]})
    note = (f"along a path of {len(pts)} points, {dist[-1]:,.0f} km "
            f"({len(dist)} samples, {how})")
    return out, note
