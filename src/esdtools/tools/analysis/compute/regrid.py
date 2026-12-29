"""
regrid.py

Horizontal regridding: a field onto a regular latitude–longitude grid, or onto
another dataset's grid (no Qt).

Backends, each with the methods it does well:

    numpy   (built in, with scipy: nothing more to install)
        bilinear       a regular source grid (1-D latitude and longitude):
                       scipy's RegularGridInterpolator, the missing values'
                       weights left out (the same as scipy's bilinear here)
        conservative   regular source and target: the exact area overlap of
                       latitude–longitude cells on the sphere (separable: the
                       longitude overlap times the overlap in sin(latitude))
        nearest        any source grid (regular, curvilinear, a mesh)
        conservative_normed
                       as conservative, the target cell the mean of the parts
                       of it that have data however small (xESMF's
                       "conservative_normed" with a mask)
        patch          a regular source: at each target point, a quadratic
                       surface fitted by weighted least squares to the 4 × 4
                       source points around it (a simple stand-in for ESMF's
                       patch recovery, Zienkiewicz & Zhu 1992, Int. J. Numer.
                       Methods Eng. 33, 1331–1364: smooth, and its gradients
                       too)
        nearest_d2s    any source grid: each source point goes to its nearest
                       target point, which takes the mean of those it gets
                       (missing where it gets none): ESMF's "nearest
                       destination to source"
    scipy
        bilinear       any source grid: RegularGridInterpolator on a regular
                       one (as numpy's), linear triangulation (griddata) on
                       the others
        cubic          a regular source grid
        nearest        any source grid (a k-d tree on the unit sphere)
    xesmf   (ESMF; conda install -c conda-forge xesmf)
        bilinear, conservative, conservative_normed, patch, nearest_s2d,
        nearest_d2s: any grid, curvilinear included (conservative needs
        cell corners: worked out here for regular grids)

    auto    xESMF when it is installed, else scipy, else numpy, for the
            method asked.

Missing values: the bilinear and conservative results are worked out from the
neighbours that have data, where they make up at least half the weight
(MISSING_SHARE; xESMF's na_thres), else missing. Past the edges of a regional
source grid the result is missing, unless Extrapolate (the nearest value).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.core.geo import chord_to_km, xyz
from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET, read_values

BACKENDS = ("auto", "numpy", "scipy", "xesmf")
METHODS = {
    "numpy": ("bilinear", "conservative", "conservative_normed", "patch", "nearest",
              "nearest_d2s"),
    "scipy": ("bilinear", "cubic", "nearest"),
    "xesmf": ("bilinear", "conservative", "conservative_normed", "patch", "nearest",
              "nearest_d2s"),
}
#: A target cell needs at least this share of its weight from cells with data.
MISSING_SHARE = 0.5
EARTH_R_KM = 6371.0


def available(backend: str) -> bool:
    if backend == "numpy":
        return True
    try:
        __import__({"scipy": "scipy.interpolate", "xesmf": "xesmf"}[backend])
        return True
    except Exception:                          # noqa: BLE001 - not installed (or broken)
        return False


def pick_backend(backend: str, method: str) -> Tuple[str, str]:
    """(the backend to use, a note) for `method`: as asked, or for "auto" the
    first of xESMF, scipy, numpy that is installed and has the method."""
    if backend != "auto":
        if not available(backend):
            how = ("conda install -c conda-forge xesmf" if backend == "xesmf"
                   else "pip install scipy")
            raise ValueError(f"{backend} isn't installed ({how}), or choose another backend")
        if method not in METHODS[backend]:
            others = [b for b in ("xesmf", "scipy", "numpy") if method in METHODS[b]]
            raise ValueError(f"{backend} has no {method} regridding; "
                             + (f"{' or '.join(others)} has" if others else "none has"))
        return backend, ""
    for b in ("xesmf", "scipy", "numpy"):
        if method in METHODS[b] and available(b):
            return b, f"backend: {b} (auto)"
    raise ValueError(f"no installed backend does {method} regridding "
                     "(xESMF: conda install -c conda-forge xesmf)")


# ---------------------------------------------------------------------------
# Grids
# ---------------------------------------------------------------------------
@dataclass
class Grid:
    """Cell centres: 1-D `lat`, `lon` (a regular grid) or 2-D / mesh arrays of
    one shape. `kind`: "regular", "curvilinear" or "mesh"."""
    lat: np.ndarray
    lon: np.ndarray
    kind: str = "regular"
    dims: Tuple[str, ...] = ("lat", "lon")

    @property
    def shape(self) -> Tuple[int, ...]:
        if self.kind == "regular":
            return (self.lat.size, self.lon.size)
        return self.lat.shape

    def points(self) -> Tuple[np.ndarray, np.ndarray]:
        """(lat, lon) of every cell, flat."""
        if self.kind == "regular":
            lon, lat = np.meshgrid(self.lon, self.lat)
            return lat.ravel(), lon.ravel()
        return self.lat.ravel(), self.lon.ravel()


def regular_grid(res: float, lat_res: Optional[float] = None,
                 bounds: Optional[Tuple[float, float, float, float]] = None) -> Grid:
    """Cell centres every `res` degrees (latitude every `lat_res`), over
    `bounds` (lon0, lon1, lat0, lat1) or the globe."""
    dlon = float(res)
    dlat = float(lat_res or res)
    lon0, lon1, lat0, lat1 = bounds if bounds is not None else (0.0, 360.0, -90.0, 90.0)
    nlon = max(1, int(round((lon1 - lon0) / dlon)))
    nlat = max(1, int(round((lat1 - lat0) / dlat)))
    lon = lon0 + dlon * (np.arange(nlon) + 0.5)
    lat = lat0 + dlat * (np.arange(nlat) + 0.5)
    return Grid(lat, lon, "regular")


def edges(centres: np.ndarray, lo: Optional[float] = None, hi: Optional[float] = None
          ) -> np.ndarray:
    """Cell edges halfway between centres (and half a cell past the ends)."""
    c = np.asarray(centres, dtype=float)
    if c.size == 1:
        return np.array([c[0] - 0.5, c[0] + 0.5])
    mid = (c[:-1] + c[1:]) / 2
    e = np.r_[c[0] - (mid[0] - c[0]), mid, c[-1] + (c[-1] - mid[-1])]
    if lo is not None:
        e = np.clip(e, lo, hi)
    return e


def is_periodic(lon: np.ndarray) -> bool:
    lon = np.asarray(lon, dtype=float)
    if lon.size < 3:
        return False
    step = float(np.median(np.abs(np.diff(lon))))
    span = (float(lon.max()) - float(lon.min())) % 360.0
    return abs(360.0 - (span + step)) < 0.5 * step or span + step >= 359.5


def _sorted_regular(lat, lon, values):
    """Latitude increasing, longitude increasing from its first value (on one
    turn): the order the interpolation needs; `values` (… × lat × lon) to match."""
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    if lat.size > 1 and lat[0] > lat[-1]:
        lat = lat[::-1]
        values = values[..., ::-1, :]
    lon = lon[0] + (lon - lon[0]) % 360.0 if lon.size > 1 else lon
    order = np.argsort(lon, kind="stable")
    return lat, lon[order], values[..., order]


# ---------------------------------------------------------------------------
# Bilinear (scipy), conservative and patch (numpy), nearest (scipy's k-d tree)
# ---------------------------------------------------------------------------
def _on_source_turn(lon: np.ndarray, x: np.ndarray, periodic: bool) -> np.ndarray:
    """Target longitudes `x` on the source's own turn: from its first
    longitude for a global grid; for a regional one, either side of it,
    whichever is nearer (so a region across the date line is met)."""
    x = lon[0] + (np.asarray(x, dtype=float) - lon[0]) % 360.0
    if not periodic and lon.size > 1:
        x = np.where(x > lon[-1] + (360 - (lon[-1] - lon[0])) / 2, x - 360.0, x)
    return x


def bilinear(values: np.ndarray, lat, lon, target: Grid, extrapolate: bool = False,
             progress=QUIET) -> np.ndarray:
    """`values` (steps × lat × lon, a regular source) bilinear at the target's
    points (steps × the target's shape). A point takes the source values
    around it that have data, where they make up at least MISSING_SHARE of
    the weight (xESMF's na_thres), else it is missing; past a regional
    source's edges it is missing, or with `extrapolate` the edge's value.
    Borrowed: scipy.interpolate.interp1d (linear): along each axis, the
    weights of the source points for each target (interpolating the identity
    matrix), then for a regular target rows × values × columns; for other
    targets each point's four weights. Done on the values with missing ones
    as 0 and on where there are values, then one over the other (the missing
    values' weights left out)."""
    from scipy.interpolate import interp1d
    lat, lon, values = _sorted_regular(lat, lon, values)
    periodic = is_periodic(lon)
    nlon = lon.size
    if periodic:                                   # the first column again, a turn on
        lon = np.r_[lon, lon[0] + 360.0]
    if lat.size < 2 or lon.size < 2:
        raise ValueError("bilinear regridding needs at least 2 latitudes and longitudes")

    def axis_weights(src, at, size):
        """(targets × size): each target's weights on the source points, held
        at the edges; and whether it is within them."""
        w = interp1d(src, np.eye(src.size), axis=0)(np.clip(at, src[0], src[-1]))
        if w.shape[1] > size:                      # the wrap column is column 0
            w[:, 0] += w[:, size]
            w = w[:, :size]
        return w, (at >= src[0]) & (at <= src[-1])

    regular = target.kind == "regular"
    tlat, tlon = (target.lat, target.lon) if regular else target.points()
    wy, in_y = axis_weights(lat, np.asarray(tlat, float), lat.size)
    wx, in_x = axis_weights(lon, _on_source_turn(lon, tlon, periodic), nlon)
    ok = np.isfinite(values)
    filled = np.where(ok, values, 0.0)
    progress.set(0.2, "Bilinear")
    if regular:
        num = wy @ filled @ wx.T
        den = wy @ ok.astype(float) @ wx.T
        inside = in_y[:, None] & in_x[None, :]
    else:
        # Each point between its two rows and two columns: bilinear at its
        # fractional row and column (scipy.ndimage.map_coordinates, order 1).
        from scipy.ndimage import map_coordinates
        at = np.vstack([np.interp(tlat, lat, np.arange(lat.size)),
                        np.interp(_on_source_turn(lon, tlon, periodic), lon,
                                  np.arange(lon.size))])
        if periodic:                               # the first column again, a turn on
            filled = np.concatenate([filled, filled[..., :1]], axis=-1)
            ok = np.concatenate([ok, ok[..., :1]], axis=-1)
        num = np.stack([map_coordinates(f, at, order=1, mode="nearest") for f in filled])
        den = np.stack([map_coordinates(m, at, order=1, mode="nearest")
                        for m in ok.astype(float)])
        inside = in_y & in_x
    if extrapolate:
        inside = np.ones_like(inside)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where((den >= MISSING_SHARE) & inside, num / den, np.nan)
    return out.reshape((values.shape[0],) + target.shape)


def _lon_overlap(t_edges: np.ndarray, s_edges: np.ndarray) -> np.ndarray:
    """Longitude overlap (degrees) of every target cell with every source cell,
    either a whole turn apart."""
    a, b = t_edges[:-1, None], t_edges[1:, None]
    out = np.zeros((a.size, s_edges.size - 1))
    for k in (-720.0, -360.0, 0.0, 360.0, 720.0):
        c, d = s_edges[None, :-1] + k, s_edges[None, 1:] + k
        out += np.clip(np.minimum(b, d) - np.maximum(a, c), 0.0, None)
    return out


def _lat_overlap(t_edges: np.ndarray, s_edges: np.ndarray) -> np.ndarray:
    """Overlap in sin(latitude) (∝ area) of every target band with every source band."""
    a = np.radians(np.clip(t_edges[:-1], -90, 90))[:, None]
    b = np.radians(np.clip(t_edges[1:], -90, 90))[:, None]
    c = np.radians(np.clip(s_edges[:-1], -90, 90))[None, :]
    d = np.radians(np.clip(s_edges[1:], -90, 90))[None, :]
    return np.clip(np.sin(np.minimum(b, d)) - np.sin(np.maximum(a, c)), 0.0, None)


def conservative_numpy(values: np.ndarray, lat, lon, target: Grid, progress=QUIET,
                       min_share: float = MISSING_SHARE) -> np.ndarray:
    """First-order conservative remapping between regular grids: each target
    cell the area-weighted mean of the source cells it overlaps (missing
    where less than `min_share` of it has data; 0: any)."""
    if target.kind != "regular":
        raise ValueError("numpy's conservative remapping needs a regular target grid "
                         "(xESMF does curvilinear ones)")
    lat, lon, values = _sorted_regular(lat, lon, values)
    s_lat_e = edges(lat, -90, 90)
    s_lon_e = edges(lon)
    t_lat_e = edges(target.lat, -90, 90)
    t_lon_e = edges(target.lon)
    Wy = _lat_overlap(t_lat_e, s_lat_e)              # (ty, sy)
    Wx = _lon_overlap(t_lon_e, s_lon_e)              # (tx, sx)
    cover = (Wy.sum(1)[:, None] * Wx.sum(1)[None, :])
    full = np.abs(np.sin(np.radians(t_lat_e[1:])) - np.sin(np.radians(t_lat_e[:-1])))[:, None] \
        * np.diff(t_lon_e)[None, :]
    out = np.empty((values.shape[0], target.lat.size, target.lon.size))
    for k in range(values.shape[0]):
        x = values[k]
        ok = np.isfinite(x)
        num = Wy @ np.where(ok, x, 0.0) @ Wx.T
        den = Wy @ ok.astype(float) @ Wx.T
        with np.errstate(invalid="ignore", divide="ignore"):
            share = den / np.where(full > 0, full, np.nan)
            enough = share > 0 if min_share <= 0 else share >= min_share
            out[k] = np.where(enough & (cover > 0) & (den > 0), num / den, np.nan)
        if k % 20 == 0:
            progress.set(k / values.shape[0], f"Conservative: step {k + 1} of "
                                              f"{values.shape[0]}")
    return out


def patch_numpy(values: np.ndarray, lat, lon, target: Grid, extrapolate: bool = False,
                progress=QUIET) -> np.ndarray:
    """A quadratic fitted by weighted least squares to the 4 × 4 regular-grid
    source points around each target point, its value there; where any of
    them is missing, or past the source's edges, the bilinear value (so
    missing beyond the edges unless `extrapolate`)."""
    lat, lon, values = _sorted_regular(lat, lon, values)
    periodic = is_periodic(lon)
    lin = bilinear(values, lat, lon, target, extrapolate, progress.part(0.0, 0.3))
    tlat, tlon = target.points()
    ny, nx = lat.size, lon.size
    if ny < 4 or nx < 4:
        return lin
    iy = np.clip(np.searchsorted(lat, tlat, side="right") - 1, 1, ny - 3)
    rows = iy[:, None] + np.arange(-1, 3)[None, :]                # (P, 4)
    if periodic:
        x = lon[0] + (tlon - lon[0]) % 360.0
        jx = np.searchsorted(np.r_[lon, lon[0] + 360.0], x, side="right") - 1
        cols = (jx[:, None] + np.arange(-1, 3)[None, :]) % nx
    else:
        jx = np.clip(np.searchsorted(lon, tlon, side="right") - 1, 1, nx - 3)
        cols = jx[:, None] + np.arange(-1, 3)[None, :]
        x = tlon
    R = np.repeat(rows, 4, axis=1)                                 # (P, 16)
    C = np.tile(cols, (1, 4))
    dy = lat[R] - tlat[:, None]
    dx = (lon[C] - x[:, None] + 180.0) % 360.0 - 180.0
    dx = dx * np.cos(np.radians(tlat))[:, None]
    h = max(float(np.median(np.diff(lat))), 1e-6)
    dx, dy = dx / h, dy / h
    A = np.stack([np.ones_like(dx), dx, dy, dx * dx, dx * dy, dy * dy], axis=-1)
    w = np.sqrt(np.exp(-(dx * dx + dy * dy) / 4.0))[..., None]   # √ of the weights
    G = np.linalg.pinv(A * w)[:, 0, :] * w[..., 0]                 # (P, 16): the value
    out = lin.reshape(values.shape[0], -1).copy()
    for k in range(values.shape[0]):
        v = values[k][R, C]
        ok = np.isfinite(v).all(axis=1) & np.isfinite(out[k])
        out[k, ok] = (G[ok] * v[ok]).sum(axis=1)
        if k % 20 == 0:
            progress.set(0.3 + 0.7 * k / values.shape[0],
                         f"Patch: step {k + 1} of {values.shape[0]}")
    return out.reshape((values.shape[0],) + target.shape)


def nearest_d2s(values: np.ndarray, src: Grid, target: Grid, progress=QUIET) -> np.ndarray:
    """Each source point to its nearest target point; each target point the
    mean of the source values it gets (missing where none: a target finer
    than the source has gaps, as with ESMF)."""
    slat, slon = src.points()
    tlat, tlon = target.points()
    idx, _dist = nearest_index(tlat, tlon, slat, slon)            # source → target
    flat = values.reshape(values.shape[0], -1)
    out = np.full((values.shape[0], tlat.size), np.nan)
    for k in range(flat.shape[0]):
        v = flat[k]
        ok = np.isfinite(v)
        num = np.bincount(idx[ok], weights=v[ok], minlength=tlat.size)
        cnt = np.bincount(idx[ok], minlength=tlat.size)
        with np.errstate(invalid="ignore", divide="ignore"):
            out[k] = np.where(cnt > 0, num / np.where(cnt > 0, cnt, 1), np.nan)
        if k % 20 == 0:
            progress.set(k / flat.shape[0], f"Nearest (d2s): step {k + 1} of {flat.shape[0]}")
    return out.reshape((values.shape[0],) + target.shape)


def _unit(lat, lon) -> np.ndarray:
    """(N, 3) points on the unit sphere (core/geo.xyz), lat first as here."""
    return xyz(np.ravel(lon), np.ravel(lat))


def nearest_index(src_lat, src_lon, dst_lat, dst_lon) -> Tuple[np.ndarray, np.ndarray]:
    """(index of the nearest source point, its distance in km) for every target
    point, on the sphere: the chord between unit vectors, found with scipy's
    k-d tree (scipy.spatial.cKDTree)."""
    from esdtools.core import geo
    return geo.nearest(src_lon, src_lat, dst_lon, dst_lat, EARTH_R_KM)


def nearest(values: np.ndarray, src: Grid, target: Grid, extrapolate: bool = False,
            progress=QUIET) -> np.ndarray:
    """Each target point takes the nearest source value (missing beyond about
    two source cells from any, unless `extrapolate`)."""
    slat, slon = src.points()
    tlat, tlon = target.points()
    ok_src = np.isfinite(values).any(axis=0).ravel()
    keep = np.flatnonzero(ok_src) if ok_src.any() else np.arange(slat.size)
    idx, dist = nearest_index(slat[keep], slon[keep], tlat, tlon)
    idx = keep[idx]
    flat = values.reshape(values.shape[0], -1)
    out = flat[:, idx]
    if not extrapolate:
        spacing = _spacing_km(src)
        out[:, dist > 2.0 * spacing] = np.nan
    return out.reshape((values.shape[0],) + target.shape)


def _spacing_km(g: Grid) -> float:
    """The typical distance between neighbouring source points (km): the
    larger of the latitude and longitude steps of a regular grid (at the
    equator), else the median distance from a point to its nearest neighbour."""
    if g.kind == "regular":
        steps = [float(np.median(np.abs(np.diff(a)))) for a in (g.lat, g.lon) if a.size > 1]
        return EARTH_R_KM * np.radians(max(steps)) if steps else 1e9
    lat, lon = g.points()
    if lat.size < 2:
        return 1e9
    pick = np.unique(np.linspace(0, lat.size - 1, min(lat.size, 500)).astype(int))
    S = _unit(lat, lon)
    from scipy.spatial import cKDTree
    # Each picked point's nearest other point (k=2: the first is itself), with
    # a k-d tree rather than every pair (500 × all the points).
    chord, _i = cKDTree(S).query(S[pick], k=2)
    return float(np.median(chord_to_km(chord[:, 1], EARTH_R_KM)))


# ---------------------------------------------------------------------------
# scipy
# ---------------------------------------------------------------------------
def scipy_regrid(values: np.ndarray, src: Grid, target: Grid, method: str,
                 extrapolate: bool = False, progress=QUIET) -> np.ndarray:
    from scipy.interpolate import RegularGridInterpolator, griddata
    if method == "nearest":
        return nearest(values, src, target, extrapolate, progress)
    if src.kind == "regular" and method == "bilinear":
        return bilinear(values, src.lat, src.lon, target, extrapolate, progress)
    tlat, tlon = target.points()
    out = np.empty((values.shape[0], tlat.size))
    if src.kind == "regular":
        lat, lon, vals = _sorted_regular(src.lat, src.lon, values)
        periodic = is_periodic(lon)
        if periodic:                              # a column past each end, for the wrap
            lon = np.r_[lon[-1] - 360.0, lon, lon[0] + 360.0]
            vals = np.concatenate([vals[..., -1:], vals, vals[..., :1]], axis=-1)
            x = lon[1] + (tlon - lon[1]) % 360.0
        else:
            x = lon[0] + (tlon - lon[0]) % 360.0
            x = np.where(x > lon[-1] + (360 - (lon[-1] - lon[0])) / 2, x - 360.0, x)
        pts = np.column_stack([tlat, x])
        if method == "cubic" and min(lat.size, lon.size) < 4:
            raise ValueError("cubic needs at least 4 points along each axis")
        for k in range(vals.shape[0]):
            f = RegularGridInterpolator((lat, lon), vals[k],
                                        method={"bilinear": "linear"}.get(method, method),
                                        bounds_error=False, fill_value=np.nan)
            out[k] = f(pts)
            if extrapolate:
                miss = ~np.isfinite(out[k])
                if miss.any():
                    out[k, miss] = nearest(vals[k:k + 1], Grid(lat, lon), Grid(
                        tlat[miss], tlon[miss], "mesh", ("p",)), True).ravel()
            if k % 10 == 0:
                progress.set(k / vals.shape[0], f"{method}: step {k + 1} of {vals.shape[0]}")
        return out.reshape((values.shape[0],) + target.shape)
    if method == "cubic":
        raise ValueError("scipy's cubic regridding needs a regular source grid")
    # Curvilinear or a mesh: linear on the triangles, in longitude/latitude with a
    # copy of the points a turn either side (so the wrap is joined).
    slat, slon = src.points()
    flat = values.reshape(values.shape[0], -1)
    ref = float(np.nanmedian(tlon))
    sx = ref + (slon - ref + 180.0) % 360.0 - 180.0
    P = np.column_stack([np.r_[sx - 360, sx, sx + 360], np.r_[slat, slat, slat]])
    tx = ref + (tlon - ref + 180.0) % 360.0 - 180.0
    for k in range(flat.shape[0]):
        v = np.r_[flat[k], flat[k], flat[k]]
        ok = np.isfinite(v)
        out[k] = griddata(P[ok], v[ok], (tx, tlat), method="linear")
        if extrapolate:
            miss = ~np.isfinite(out[k])
            if miss.any():
                out[k, miss] = griddata(P[ok], v[ok], (tx[miss], tlat[miss]),
                                        method="nearest")
        progress.set(k / flat.shape[0], f"Bilinear (triangles): step {k + 1} of "
                                        f"{flat.shape[0]}")
    return out.reshape((values.shape[0],) + target.shape)


# ---------------------------------------------------------------------------
# xESMF
# ---------------------------------------------------------------------------
def _xesmf_grid(xr, g: Grid):
    if g.kind == "regular":
        ds = xr.Dataset(coords={"lat": ("lat", g.lat), "lon": ("lon", g.lon),
                                "lat_b": ("lat_b", edges(g.lat, -90, 90)),
                                "lon_b": ("lon_b", edges(g.lon))})
        return ds
    if g.kind == "curvilinear":
        return xr.Dataset(coords={"lat": (("y", "x"), g.lat), "lon": (("y", "x"), g.lon)})
    return xr.Dataset(coords={"lat": ("n", g.lat.ravel()), "lon": ("n", g.lon.ravel())})


def xesmf_regrid(values: np.ndarray, src: Grid, target: Grid, method: str,
                 extrapolate: bool = False, xr=None, progress=QUIET) -> np.ndarray:
    import xesmf as xe
    if xr is None:
        import xarray as xr
    xmethod = {"nearest": "nearest_s2d"}.get(method, method)
    if xmethod.startswith("conservative") and (src.kind != "regular" or
                                               target.kind != "regular"):
        raise ValueError("conservative regridding with xESMF needs the cells' corners: "
                         "worked out here for regular grids only")
    gin, gout = _xesmf_grid(xr, src), _xesmf_grid(xr, target)
    kwargs: Dict[str, Any] = {"periodic": src.kind == "regular" and is_periodic(src.lon)}
    if src.kind == "mesh":
        kwargs["locstream_in"] = True
    if target.kind == "mesh":
        kwargs["locstream_out"] = True
    if extrapolate and xmethod in ("bilinear", "patch"):
        kwargs["extrap_method"] = "nearest_s2d"
    progress.set(0.05, "xESMF: the weights")
    regridder = xe.Regridder(gin, gout, xmethod, **kwargs)
    dims = ("lat", "lon") if src.kind == "regular" else (("y", "x") if src.kind ==
                                                          "curvilinear" else ("n",))
    da = xr.DataArray(values.reshape((values.shape[0],) + src.shape), dims=("t",) + dims)
    progress.set(0.4, "xESMF: regridding")
    out = regridder(da, skipna=True, na_thres=MISSING_SHARE)
    return np.asarray(out.values, dtype=float).reshape((values.shape[0],) + target.shape)


# ---------------------------------------------------------------------------
# The whole thing
# ---------------------------------------------------------------------------
@dataclass
class RegridOptions:
    target: str = "regular"          # regular | file
    resolution: float = 1.0
    lat_resolution: float = 0.0      # 0: as `resolution`
    domain: str = "global"           # global | source
    method: str = "bilinear"
    backend: str = "auto"
    extrapolate: bool = False

    @classmethod
    def from_dict(cls, values):
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.target = o.target if o.target in ("regular", "file") else "regular"
        o.backend = o.backend if o.backend in BACKENDS else "auto"
        o.domain = o.domain if o.domain in ("global", "source") else "global"
        o.resolution = float(o.resolution)
        o.lat_resolution = float(o.lat_resolution or 0.0)
        if not o.resolution > 0:
            raise ValueError("the resolution must be more than 0°")
        return o


def regrid(values: np.ndarray, src: Grid, target: Grid, opts: RegridOptions,
           progress=QUIET) -> Tuple[np.ndarray, str, List[str]]:
    """`values` (steps × the source's shape) on the target: (values, the backend
    used, notes)."""
    backend, note = pick_backend(opts.backend, opts.method)
    notes = [note] if note else []
    m = opts.method
    if backend == "numpy":
        if m == "nearest":
            out = nearest(values, src, target, opts.extrapolate, progress)
        elif m == "nearest_d2s":
            out = nearest_d2s(values, src, target, progress)
            if opts.extrapolate:
                notes.append("nearest_d2s: nothing is extrapolated")
        elif src.kind != "regular":
            raise ValueError(f"numpy's {m} regridding needs a regular source grid; try "
                             "nearest, scipy (bilinear) or xESMF")
        elif m in ("conservative", "conservative_normed"):
            out = conservative_numpy(values, src.lat, src.lon, target, progress,
                                     0.0 if m == "conservative_normed" else MISSING_SHARE)
            if opts.extrapolate:
                notes.append("conservative: nothing is extrapolated")
        elif m == "patch":
            out = patch_numpy(values, src.lat, src.lon, target, opts.extrapolate, progress)
            notes.append("patch: numpy's local quadratic fit (xESMF's patch recovery when "
                         "it is installed)")
        else:
            out = bilinear(values, src.lat, src.lon, target, opts.extrapolate, progress)
    elif backend == "scipy":
        out = scipy_regrid(values, src, target, m, opts.extrapolate, progress=progress)
    else:
        out = xesmf_regrid(values, src, target, m, opts.extrapolate, progress=progress)
    return out, backend, notes


def grid_of(da, time_dim: Optional[str], lat_name: str, lon_name: str) -> Grid:
    """The horizontal grid of `da` (every dimension but time is space)."""
    space = [d for d in da.dims if d != time_dim]
    coords = getattr(da, "coords", {})
    if not lat_name or not lon_name or lat_name not in coords or lon_name not in coords:
        raise ValueError("regridding needs latitude and longitude coordinates")
    lat = np.asarray(da[lat_name].values, dtype=float)
    lon = np.asarray(da[lon_name].values, dtype=float)
    lat_dims, lon_dims = tuple(da[lat_name].dims), tuple(da[lon_name].dims)
    if lat.ndim == 1 and lon.ndim == 1 and lat_dims != lon_dims:
        if sorted([lat_dims[0], lon_dims[0]]) != sorted(space):
            raise ValueError("regridding needs a field on latitude and longitude only "
                             "(choose one level or member on the Data page)")
        return Grid(lat, lon, "regular", (lat_dims[0], lon_dims[0]))
    if lat.ndim == 2 and lat.shape == lon.shape:
        if sorted(lat_dims) != sorted(space):
            raise ValueError("regridding needs a field on its horizontal grid only "
                             "(choose one level or member on the Data page)")
        return Grid(lat, lon, "curvilinear", tuple(lat_dims))
    if lat.ndim == 1 and lat_dims == lon_dims and list(lat_dims) == space:
        return Grid(lat, lon, "mesh", tuple(lat_dims))
    raise ValueError("the latitudes and longitudes don't make a grid this can regrid")


def source_bounds(src: Grid) -> Tuple[float, float, float, float]:
    """(lon0, lon1, lat0, lat1) that the source grid covers (its cells' edges
    for a regular grid), longitudes on one turn from the westernmost."""
    if src.kind == "regular":
        lat, lon, _v = _sorted_regular(src.lat, src.lon, np.zeros((1,) + src.shape))
        le = edges(lat, -90, 90)
        if is_periodic(lon):
            x0 = float(edges(lon)[0])
            return x0, x0 + 360.0, float(le[0]), float(le[-1])
        xe = edges(lon)
        return float(xe[0]), float(xe[-1]), float(le[0]), float(le[-1])
    slat, slon = src.points()
    ref = float(np.nanmin(slon))
    x = ref + (slon - ref) % 360.0
    return float(np.nanmin(x)), float(np.nanmax(x)), float(np.nanmin(slat)), \
        float(np.nanmax(slat))


def area_mean(values: np.ndarray, g: Grid) -> float:
    """The cos-latitude weighted mean of a field on grid `g` (all steps)."""
    lat, _lon = g.points()
    w = np.cos(np.radians(lat)).reshape(g.shape)
    v = values.reshape((-1,) + g.shape)
    ok = np.isfinite(v)
    ww = np.broadcast_to(w, v.shape)
    with np.errstate(invalid="ignore", divide="ignore"):
        return float(np.where(ok, v * ww, 0).sum() / np.where(ok, ww, 0).sum())


def run(da, time_dim: Optional[str], opts: RegridOptions, target: Optional[Grid] = None,
        var_name: str = "", lat_name: str = "", lon_name: str = "", units: str = "",
        label: str = "", source: str = "", target_name: str = "", xr=None,
        progress=QUIET):
    """DataArray `da` on another grid: (Dataset, FieldsResult, backend)."""
    if xr is None:
        import xarray as xr
    has_time = bool(time_dim) and time_dim in da.dims
    src = grid_of(da, time_dim if has_time else None, lat_name, lon_name)
    if has_time:
        values = read_values(da, time_dim, list(src.dims), progress.part(0.0, 0.4),
                             "the data")
    else:
        if list(da.dims) != list(src.dims):
            da = da.transpose(*src.dims)
        values = np.asarray(da.values, dtype=float)[None]
    values = values.reshape((values.shape[0],) + src.shape)
    if target is None:
        bounds = None
        if opts.domain == "source":
            bounds = source_bounds(src)
        target = regular_grid(opts.resolution, opts.lat_resolution or None, bounds)
        target_name = target_name or (f"a regular {opts.resolution:g}° grid"
                                      if not opts.lat_resolution else
                                      f"a regular {opts.resolution:g}° × "
                                      f"{opts.lat_resolution:g}° grid")
    out, backend, notes = regrid(values, src, target, opts, progress.part(0.4, 0.95))
    before, after = area_mean(values, src), area_mean(out, target)
    method = opts.method.replace("_", " ")
    summary = (f"{method.capitalize()} onto {target_name} ({' × '.join(map(str, target.shape))}"
               f" cells) with {backend}; area mean {F.fmt(before)} before, "
               f"{F.fmt(after)} after {units}".rstrip())
    if notes:
        summary += "; " + "; ".join(n for n in notes if n)
    name = var_name or "field"
    coords: Dict[str, Any] = {}
    if target.kind == "regular":
        dims = ("lat", "lon")
        coords["lat"] = ("lat", target.lat, {"units": "degrees_north",
                                             "standard_name": "latitude"})
        coords["lon"] = ("lon", target.lon, {"units": "degrees_east",
                                             "standard_name": "longitude"})
    elif target.kind == "curvilinear":
        dims = ("y", "x")
        coords["lat"] = (dims, target.lat, {"units": "degrees_north",
                                            "standard_name": "latitude"})
        coords["lon"] = (dims, target.lon, {"units": "degrees_east",
                                            "standard_name": "longitude"})
    else:
        dims = ("cell",)
        coords["lat"] = (dims, target.lat.ravel(), {"units": "degrees_north"})
        coords["lon"] = (dims, target.lon.ravel(), {"units": "degrees_east"})
    if has_time:
        tc = F.time_coord(da, time_dim)
        if tc is not None:
            coords[time_dim] = tc
        vdims = (time_dim,) + dims
        data = out
    else:
        vdims, data = dims, out[0]
    attrs = dict(getattr(da, "attrs", {}) or {})
    attrs.update({"units": units} if units else {})
    attrs["long_name"] = f"{label or name}, {method} onto {target_name}"
    ds = xr.Dataset({name: (vdims, data, attrs)}, coords=coords,
                    attrs={"title": f"{label or name} on {target_name}", "source": source,
                           "history": f"Climate Analysis (Plot Studio): {method} "
                                      f"regridding with {backend}",
                           "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
                           "summary": summary})
    # The quick look: the first step before and after.
    slat, slon = src.points()
    tlat, tlon = target.points()
    both = np.r_[values[0].ravel(), np.asarray(out[0]).ravel()]
    both = both[np.isfinite(both)]
    lo, hi = (float(both.min()), float(both.max())) if both.size else (0.0, 1.0)
    if hi <= lo:
        hi = lo + 1.0
    plots = [F.Plot("Before (the first step)", "map", values[0], label=units, vmin=lo, vmax=hi,
                    lon=slon.reshape(src.shape) if src.kind != "mesh" else slon,
                    lat=slat.reshape(src.shape) if src.kind != "mesh" else slat),
             F.Plot(f"After: {method}, {backend}", "map", out[0], label=units, vmin=lo, vmax=hi,
                    lon=tlon.reshape(target.shape) if target.kind != "mesh" else tlon,
                    lat=tlat.reshape(target.shape) if target.kind != "mesh" else tlat)]
    progress.set(1.0, "Regridding done")
    return ds, F.FieldsResult(plots, None, None, summary), backend
