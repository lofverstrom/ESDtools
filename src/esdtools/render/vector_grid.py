"""
vector_grid.py

Arrows, barbs and streamlines regridded onto the map's own grid quickly.

Cartopy thins a vector field to `regrid_shape` arrows by interpolating it at
the arrows' places (cartopy.vector_transform.vector_scalar_to_grid). It does
that with scipy's griddata, which triangulates every point of the field
(Delaunay), once for u and again for v. A 0.25-degree global field is a
million points: about 2 s on screen and 14 s for a full-resolution save,
nearly all of it in those two triangulations, for a few hundred arrows.

    to_grid(src_crs, target, (nx, ny), lon, lat, u, v, target_extent)
        -> (x, y, u, v) on an nx-by-ny grid over target_extent, in the
           target projection: the same as Cartopy's vector_scalar_to_grid.

The steps are Cartopy's own (where the arrows go, turning them back into
the data's coordinates, turning the vectors into the map's frame). Only the
interpolation is faster:

* data on a regular longitude/latitude grid (1-D lon and lat, the usual
  case): bilinear interpolation straight from the grid, a few milliseconds
  for any size of field. A global grid also wraps across the dateline,
  where the triangulation left a column of arrows out;
* a curvilinear grid (2-D longitudes and latitudes, as CARRA's polar-
  stereographic square): each arrow's cell found straight from the grid's
  rows and columns, the value linear in one of the cell's two triangles
  (_from_cells). The triangulation's numbers within a hair, a view change in
  hundredths of a second (no Delaunay triangulation), no arrows outside the
  grid, and arrows along the dateline and at the pole, where the
  triangulation of longitudes and latitudes had none;
* anything else (meshes): Cartopy's own interpolation,
  but with only the points near the arrows triangulated (see _near_arrows),
  once for u and v together (scipy's LinearNDInterpolator with two columns
  of values): griddata's numbers, from thousands of points, not millions.

    quiver_shape(ax, n)  the grid of arrows GeoAxes.quiver/barbs make of
                         regrid_shape=n (Cartopy's _regrid_shape_aspect)

Borrowed: to_grid and _cartopy_linear follow Cartopy's
vector_transform.vector_scalar_to_grid and _interpolate_to_grid, and
quiver_shape GeoAxes._regrid_shape_aspect (Cartopy, BSD 3-clause license,
Copyright Crown and Cartopy Contributors),
https://github.com/SciTools/cartopy/blob/main/lib/cartopy/vector_transform.py
https://github.com/SciTools/cartopy/blob/main/lib/cartopy/mpl/geoaxes.py
The two-column LinearNDInterpolator is what scipy.interpolate.griddata does
for method="linear" (scipy, BSD 3-clause license),
https://github.com/scipy/scipy/blob/main/scipy/interpolate/_ndgriddata.py
"""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np

from esdtools.core import perf


def _floats(a, filled: bool = False) -> np.ndarray:
    """a as a floating-point array, in its own precision (no copy when it is
    one already); masked values NaN when filled."""
    if filled:
        a = np.ma.asarray(a)
        if not np.issubdtype(a.dtype, np.floating):
            a = a.astype(float)
        return np.asarray(np.ma.filled(a, np.nan))
    a = np.asarray(a)
    return a if np.issubdtype(a.dtype, np.floating) else a.astype(float)


def quiver_shape(ax, n: int, extent=None) -> Tuple[int, int]:
    """(nx, ny) for regrid_shape=n on this map, as Cartopy's quiver and barbs
    pick it: n along the map's shorter side, more along the longer one."""
    # Borrowed from Cartopy, GeoAxes._regrid_shape_aspect (see the module).
    if extent is None:
        extent = ax.get_extent(ax.projection)
    x0, x1, y0, y1 = extent
    x_range, y_range = x1 - x0, y1 - y0
    size = int(n)
    aspect = x_range / y_range
    if x_range >= y_range:
        return int(size * aspect), size
    return size, int(size / aspect)


def to_grid(src_crs, target, shape: Tuple[int, int], lon, lat, u, v,
            target_extent: Tuple[float, float, float, float]):
    """(x, y, u, v) on the target grid: Cartopy's vector_scalar_to_grid for
    u and v (see the module), with NaN where there is no arrow."""
    # The steps are borrowed from Cartopy's vector_scalar_to_grid.
    nx, ny = int(shape[0]), int(shape[1])
    # Float32 stays float32 (a 2869x2869 grid: no 66 MB copies per step).
    lon, lat = _floats(lon), _floats(lat)
    u, v = _floats(u, filled=True), _floats(v, filled=True)
    if u.shape != v.shape:
        raise ValueError("u and v must be the same shape")
    regular = _regular(lon, lat, u)

    x0, x1, y0, y1 = target_extent
    xr, yr = x1 - x0, y1 - y0
    unit_x, unit_y = np.meshgrid(np.linspace(0, 1, nx), np.linspace(0, 1, ny))
    gridx, gridy = unit_x * xr + x0, unit_y * yr + y0

    same = _equal(target, src_crs)
    if same:
        # Cartopy interpolates in the map's coordinates (the data's own).
        qx, qy = gridx, gridy
    else:
        src = src_crs.transform_points(target, gridx, gridy)
        qx, qy = src[..., 0].astype(float), src[..., 1].astype(float)
        bad = ~(np.isfinite(qx) & np.isfinite(qy))
        qx, qy = np.where(bad, np.nan, qx), np.where(bad, np.nan, qy)

    if regular is not None:
        with perf.step(f"vectors: bilinear from {lat.size}x{lon.size} grid"):
            ug, vg = _bilinear(regular, lon, lat, (u, v), qx, qy)
    elif _curvilinear(lon, lat, u):
        ug, vg = _from_cells(src_crs, lon, lat, (u, v), qx, qy)
    else:
        # Says in the timing log (Settings) why the quick way wasn't taken.
        perf.note(f"arrows from a {'x'.join(map(str, u.shape))} field on "
                  f"{lon.ndim}-D coordinates, not a regular lon/lat grid")
        ug, vg = _cartopy_linear(src_crs, same, target_extent, lon, lat, u, v, qx, qy)

    if not same:
        ug, vg = _to_map_frame(target, src_crs, qx, qy, ug, vg)
    return gridx, gridy, ug, vg


# ---------------------------------------------------------------------------
# A regular longitude/latitude grid: bilinear
# ---------------------------------------------------------------------------
def _regular(lon, lat, u) -> Optional[bool]:
    """None when the field isn't on a regular lon/lat grid; else whether it
    goes all the way round (wraps at the dateline).

    Regular: 1-D longitudes and latitudes, both increasing (_lon_pm180 sorts
    them), the field (lat, lon), and the longitudes evenly spaced: a regional
    grid that crosses the dateline comes out of _lon_pm180 in two pieces
    with a gap between, which isn't, and goes the triangulating way."""
    if lon.ndim != 1 or lat.ndim != 1 or u.ndim != 2 or u.shape != (lat.size, lon.size):
        return None
    if lon.size < 2 or lat.size < 2:
        return None
    dlon, dlat = np.diff(lon), np.diff(lat)
    if not (np.all(dlon > 0) and np.all(dlat > 0)):
        return None
    step = float(np.median(dlon))
    if float(dlon.max()) > 1.5 * step or float(dlon.min()) < step / 1.5:
        return None
    span = float(lon[-1] - lon[0]) + step
    return abs(span - 360.0) <= 0.5 * step


def _axis_weights(coords, q):
    """(index of the cell's lower edge, weight of its upper edge, valid) for
    each query along one increasing axis."""
    n = coords.size
    i = np.searchsorted(coords, q, side="right") - 1
    i = np.clip(i, 0, n - 2)
    lo, hi = coords[i], coords[i + 1]
    with np.errstate(invalid="ignore", divide="ignore"):
        t = (q - lo) / (hi - lo)
    ok = np.isfinite(t) & (t >= 0.0) & (t <= 1.0)
    return i, np.where(ok, t, 0.0), ok


def _bilinear(wraps: bool, lon, lat, fields, qx, qy):
    """The fields at (qx, qy) (longitude, latitude), bilinear between the
    four grid points around each; NaN outside the grid or where one of
    those four is missing."""
    if wraps:
        # The first column again, one turn on: the cell across the dateline.
        lon = np.append(lon, lon[0] + 360.0)
        fields = [np.concatenate([f, f[:, :1]], axis=1) for f in fields]
        qx = lon[0] + np.mod(qx - lon[0], 360.0)
    i, t, ok_x = _axis_weights(lon, qx)
    j, s, ok_y = _axis_weights(lat, qy)
    ok = ok_x & ok_y
    out = []
    for f in fields:
        val = ((1 - t) * (1 - s) * f[j, i] + t * (1 - s) * f[j, i + 1]
               + (1 - t) * s * f[j + 1, i] + t * s * f[j + 1, i + 1])
        out.append(np.where(ok, val, np.nan))
    return out


# ---------------------------------------------------------------------------
# A curvilinear grid (2-D longitudes and latitudes): from the grid's own cells
# ---------------------------------------------------------------------------
# Each arrow's cell is found straight from the grid's rows and columns (a
# walk from cell to cell towards it, below), and its value is linear in one
# of the cell's two triangles (split along the same diagonal everywhere): the
# grid's own triangulation, with no Delaunay triangulation of the points. On
# a longitude/latitude grid the cells are taken on the sphere (3-D points),
# so there is no seam at the dateline and none at the pole; arrows only land
# in the grid's cells, so none are drawn outside the grid.
#
# This is the usual "locate the cell, then interpolate within it" scheme of
# structured-grid regridding (inverse bilinear mapping by Newton's method,
# walking to the neighbouring cell when the point lies outside); written for
# Plot Studio, no code borrowed.

def _curvilinear(lon, lat, u) -> bool:
    """2-D coordinates the field's own shape, at least two rows and columns."""
    return (lon.ndim == 2 and lat.shape == lon.shape and u.shape == lon.shape
            and min(lon.shape) >= 2)


def _geographic(crs, lat) -> bool:
    """Whether the data's coordinates are longitudes and latitudes in degrees
    (Plate Carrée, Geodetic, a rotated pole): the cells are then found on
    the sphere."""
    p = getattr(crs, "proj4_params", None) or {}
    kind = p.get("proj")
    if kind == "eqc":                        # Cartopy's PlateCarree: degrees
        try:
            geo = float(p.get("to_meter", 1.0)) > 1000.0
        except (TypeError, ValueError):
            geo = False
    else:
        geo = kind in ("lonlat", "longlat", "latlong", "latlon", "ob_tran")
    if not geo:
        return False
    with np.errstate(invalid="ignore"):
        return bool(np.nanmax(np.abs(lat)) <= 90.5)


def _sphere(lon, lat):
    """Points on the unit sphere (..., 3) from longitudes and latitudes."""
    lo, la = np.deg2rad(lon), np.deg2rad(lat)
    c = np.cos(la)
    return np.stack([c * np.cos(lo), c * np.sin(lo), np.sin(la)], -1)


class _Cells:
    """A curvilinear grid's cells: the coordinates of any of its points, and
    a coarse search tree of every few rows and columns for the first guess.
    Made once per grid and kind of coordinates (cached)."""

    #: The coarse grid's size (rows and columns) at most.
    COARSE = 128

    def __init__(self, x, y, geo: bool):
        self.x, self.y, self.geo = x, y, geo
        self.ny, self.nx = x.shape
        # A grid all the way round (first and last columns side by side):
        # the cell between them is a cell too.
        self.periodic = self._wraps()
        self.ncx = self.nx if self.periodic else self.nx - 1
        from scipy.spatial import cKDTree
        k = max(1, max(self.ny, self.nx) // self.COARSE)
        rows = np.unique(np.r_[np.arange(0, self.ny, k), self.ny - 1])
        cols = np.unique(np.r_[np.arange(0, self.nx, k), self.nx - 1])
        r, c = np.meshgrid(rows, cols, indexing="ij")
        p = self.at(r.ravel(), c.ravel())
        ok = np.isfinite(p).all(axis=1)
        self.rows, self.cols = r.ravel()[ok], c.ravel()[ok]
        self.tree = cKDTree(p[ok]) if ok.any() else None
        self.step = k

    def at(self, r, c):
        """The points (n, 2 or 3) at rows r and columns c (wrapped)."""
        c = np.mod(c, self.nx)
        x, y = self.x[r, c].astype(float), self.y[r, c].astype(float)
        return _sphere(x, y) if self.geo else np.stack([x, y], -1)

    def _wraps(self) -> bool:
        if not self.geo or self.nx < 3:
            return False
        rows = np.arange(self.ny)
        first, last = self.at(rows, np.zeros_like(rows)), self.at(rows, np.full_like(rows, self.nx - 1))
        inner = self.at(rows, np.full_like(rows, self.nx - 2))
        with np.errstate(invalid="ignore"):
            gap = np.linalg.norm(first - last, axis=1)
            step = np.linalg.norm(last - inner, axis=1)
        ok = np.isfinite(gap) & np.isfinite(step) & (step > 0)
        return bool(ok.any() and np.all(gap[ok] <= 1.5 * step[ok]))

    def corners(self, i, j):
        """The flat indices of cell (i, j)'s corners A (i, j), B (i, j+1),
        C (i+1, j), D (i+1, j+1)."""
        j1 = np.mod(j + 1, self.nx)
        return i * self.nx + j, i * self.nx + j1, (i + 1) * self.nx + j, (i + 1) * self.nx + j1

    def point(self, flat):
        return self.at(*np.divmod(flat, self.nx))


#: How close to a cell's edge (in the cell's own 0..1 units) still counts as
#: inside it; how close when the walk would go straight back to the cell it
#: came from (a point on the shared edge: on the sphere each cell sees it a
#: little differently, slightly beyond its own edge); and how many steps the
#: walk may take.
_EDGE = 1e-7
_EDGE_BACK = 0.02
_MAX_WALK = 80


def _inverse_bilinear(A, B, C, D, Q, steps: int = 5):
    """(s, t) with A + s (B - A) + t (C - A) + s t (A - B - C + D) nearest Q:
    Newton's method (least squares, so 3-D points off the cell's surface,
    as on the sphere, are fine). s runs along the row, t along the column."""
    e1, e2, e3 = B - A, C - A, A - B - C + D
    s = np.full(len(Q), 0.5)
    t = np.full(len(Q), 0.5)
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        for _ in range(steps):
            r = Q - (A + s[:, None] * e1 + t[:, None] * e2 + (s * t)[:, None] * e3)
            js, jt = e1 + t[:, None] * e3, e2 + s[:, None] * e3
            a, b, c = (js * js).sum(1), (js * jt).sum(1), (jt * jt).sum(1)
            p, q = (js * r).sum(1), (jt * r).sum(1)
            det = a * c - b * b
            s = s + (c * p - b * q) / det
            t = t + (a * q - b * p) / det
        X = A + s[:, None] * e1 + t[:, None] * e2 + (s * t)[:, None] * e3
        off = np.linalg.norm(Q - X, axis=1)
        size = np.maximum(np.linalg.norm(D - A, axis=1), np.linalg.norm(C - B, axis=1))
    # On the sphere a point can lie "over" a cell far away (the other side of
    # the globe): only a point on the cell's own surface is in it.
    return s, t, off <= 0.25 * size


def _locate(cells: _Cells, Q):
    """Each point's cell (i, j), or found False (outside the grid)."""
    m = len(Q)
    i = np.zeros(m, int)
    j = np.zeros(m, int)
    found = np.zeros(m, bool)
    if cells.tree is None or not m:
        return i, j, found
    _d, near = cells.tree.query(Q)
    i[:] = np.clip(cells.rows[near], 0, cells.ny - 2)
    j[:] = np.clip(cells.cols[near], 0, cells.ncx - 1)
    jump = 2 * cells.step + 2
    pi, pj = np.full(m, -1), np.full(m, -1)        # the cell before
    active = np.arange(m)
    for walk in range(_MAX_WALK):
        if not active.size:
            break
        ii, jj = i[active], j[active]
        a, b, c, d = cells.corners(ii, jj)
        s, t, near = _inverse_bilinear(cells.point(a), cells.point(b), cells.point(c),
                                       cells.point(d), Q[active])
        bad = ~(np.isfinite(s) & np.isfinite(t))
        inside = ~bad & (s >= -_EDGE) & (s <= 1 + _EDGE) & (t >= -_EDGE) & (t <= 1 + _EDGE)
        # Late in the walk, one cell at a time (no going round in circles).
        lim = jump if walk < _MAX_WALK // 2 else 1
        with np.errstate(invalid="ignore"):
            dj = np.clip(np.floor(np.where(bad, 0, s)), -lim, lim).astype(int)
            di = np.clip(np.floor(np.where(bad, 0, t)), -lim, lim).astype(int)
        ni = np.clip(ii + di, 0, cells.ny - 2)
        nj = np.mod(jj + dj, cells.ncx) if cells.periodic else np.clip(jj + dj, 0, cells.ncx - 1)
        back = ~inside & ~bad & (ni == pi[active]) & (nj == pj[active])
        inside |= back & (s >= -_EDGE_BACK) & (s <= 1 + _EDGE_BACK) & \
            (t >= -_EDGE_BACK) & (t <= 1 + _EDGE_BACK)
        stuck = ~inside & (ni == ii) & (nj == jj)        # at the grid's edge
        found[active[inside & near]] = True
        pi[active], pj[active] = ii, jj
        i[active], j[active] = np.where(inside, ii, ni), np.where(inside, jj, nj)
        active = active[~(inside | stuck | bad)]
    return i, j, found


def _barycentric(P0, P1, P2, Q):
    """Q's weights in the triangle P0 P1 P2 (least squares on its plane);
    NaN for a triangle with no area (two corners at the pole, say)."""
    e1, e2, r = P1 - P0, P2 - P0, Q - P0
    a, b, c = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1)
    p, q = (e1 * r).sum(1), (e2 * r).sum(1)
    det = a * c - b * b
    with np.errstate(invalid="ignore", divide="ignore"):
        ok = det > 1e-12 * np.maximum(a * c, 1e-300)
        w1 = np.where(ok, (c * p - b * q) / det, np.nan)
        w2 = np.where(ok, (a * q - b * p) / det, np.nan)
    return np.stack([1 - w1 - w2, w1, w2], -1)


def _cell_weights(cells: _Cells, Q):
    """(corner flat indices (m, 3), weights (m, 3), found (m,)): each point's
    triangle (one of its cell's two, A B C or D C B) and its weights there."""
    i, j, found = _locate(cells, Q)
    a, b, c, d = cells.corners(i, j)
    pa, pb, pc, pd = (cells.point(k) for k in (a, b, c, d))
    w_abc = _barycentric(pa, pb, pc, Q)
    w_dcb = _barycentric(pd, pc, pb, Q)
    with np.errstate(invalid="ignore"):
        low_abc = np.where(np.isnan(w_abc).any(1), -np.inf, w_abc.min(1))
        low_dcb = np.where(np.isnan(w_dcb).any(1), -np.inf, w_dcb.min(1))
    first = low_abc >= low_dcb
    idx = np.where(first[:, None], np.stack([a, b, c], -1), np.stack([d, c, b], -1))
    w = np.where(first[:, None], w_abc, w_dcb)
    found &= np.isfinite(w).all(1)
    w = np.where(found[:, None], w, 0.0)
    idx = np.where(found[:, None], idx, 0)
    return idx, w, found


def _from_cells(src_crs, lon, lat, fields, qx, qy):
    """The fields at (qx, qy) (the data's coordinates), linear in the grid's
    own cells (see above); NaN outside the grid or where one of the three
    points around an arrow is missing."""
    crs = str(getattr(src_crs, "proj4_init", "") or type(src_crs).__name__)
    grid_key = ("cells", _digest(lon), _digest(lat), crs)
    key = grid_key + (_digest(qx), _digest(qy))
    hit = _geometry_get(key)
    if hit is None:
        cells = _cells_get(grid_key)
        if cells is None:
            with perf.step(f"vectors: the {lon.shape[0]}x{lon.shape[1]} grid's cells"):
                cells = _cells_put(grid_key, _Cells(lon, lat, _geographic(src_crs, lat)))
        q = np.isfinite(qx) & np.isfinite(qy)
        Q = _sphere(qx[q], qy[q]) if cells.geo else np.stack([qx[q], qy[q]], -1)
        with perf.step(f"vectors: find {int(q.sum()):,} arrows' cells"):
            idx, w, found = _cell_weights(cells, Q)
        hit = _geometry_put(key, (q, idx, w, found))
    q, idx, w, found = hit
    out = []
    for f in fields:
        flat = np.ravel(f)
        val = np.full(np.shape(qx), np.nan)
        val[q] = np.where(found, (w * flat[idx]).sum(1), np.nan)
        out.append(val)
    return out


#: The last few grids' cells (_Cells), by grid.
_CELLS_KEEP = 2
_cells: "dict" = {}


def _cells_get(key):
    _geometry_get(None)                     # (makes the lock)
    with _geometry_lock:
        hit = _cells.pop(key, None)
        if hit is not None:
            _cells[key] = hit
        return hit


def _cells_put(key, value):
    with _geometry_lock:
        _cells[key] = value
        while len(_cells) > _CELLS_KEEP:
            _cells.pop(next(iter(_cells)))
    return value


# ---------------------------------------------------------------------------
# Anything else: Cartopy's own interpolation, triangulated once
# ---------------------------------------------------------------------------
def _cartopy_linear(src_crs, same, target_extent, x, y, u, v, qx, qy):
    """Cartopy's linear interpolation (griddata) of u and v at (qx, qy),
    the field triangulated once for both."""
    from scipy.interpolate import LinearNDInterpolator

    if x.shape != u.shape:
        x, y = np.meshgrid(x, y)
    # The points kept and their triangulation depend only on where the data
    # points and the arrows are, not on the values: made once per grid, map
    # and arrow layout, and used for every time step's u and v.
    key = (_digest(x), _digest(y), _digest(qx), _digest(qy), bool(same), NEAR_CELLS,
           tuple(np.round(np.asarray(target_extent, float), 6)) if same else None,
           str(getattr(src_crs, "proj4_init", "") or type(src_crs).__name__))
    hit = _geometry_get(key)
    if same:
        # Borrowed from Cartopy's _interpolate_to_grid: scaled by the extent.
        x0, x1, y0, y1 = target_extent
    else:
        # Borrowed from Cartopy's vector_scalar_to_grid: scaled by where the
        # arrows fall in the data's coordinates, the data points first
        # wrapped into the data's own domain.
        if not np.isfinite(qx).any():
            nan = np.full(qx.shape, np.nan)
            return nan, nan.copy()
        x0, x1 = float(np.nanmin(qx)), float(np.nanmax(qx))
        y0, y1 = float(np.nanmin(qy)), float(np.nanmax(qy))
        xyz = src_crs.transform_points(src_crs, x, y)
        x, y = xyz[..., 0], xyz[..., 1]
    xr, yr = x1 - x0, y1 - y0
    qxn, qyn = (qx - x0) / xr, (qy - y0) / yr
    if hit is None:
        from scipy.spatial import Delaunay
        px, py = (x - x0) / xr, (y - y0) / yr
        keep = _near_arrows(px, py, qxn, qyn)
        points = np.column_stack([px.ravel()[keep], py.ravel()[keep]])
        with perf.step(f"vectors: triangulate {points.shape[0]:,} of {px.size:,} points"):
            tri = Delaunay(points)
        hit = _geometry_put(key, (keep, tri, _on_the_grid(px.shape, keep, tri, qxn, qyn)))
    keep, tri, on_grid = hit
    values = np.column_stack([u.ravel()[keep], v.ravel()[keep]])
    # griddata(points, values, xi, method="linear") is this interpolator; scipy
    # takes the triangulation made before in place of the points.
    ip = LinearNDInterpolator(tri, values)
    res = ip((qxn, qyn))
    res[~on_grid] = np.nan
    return res[..., 0], res[..., 1]


#: How many rows or columns apart a triangle's corners may be and still be a
#: piece of the grid (_on_the_grid); a triangle bridging a gap outside it
#: joins points far apart in the grid.
GRID_NEIGHBOURS = 2


def _on_the_grid(shape, keep, tri, qx, qy) -> np.ndarray:
    """Which arrows lie on the data's grid: in a triangle whose corners are
    neighbours in the grid (rows and columns at most GRID_NEIGHBOURS apart).
    The triangulation covers the points' convex hull, so a grid that isn't
    convex in the data's coordinates (a polar-stereographic square such as
    CARRA's, whose edge is a wavy line in longitude and latitude) would
    otherwise have arrows interpolated across the gaps outside it, far from
    any data (Cartopy's own interpolation does that). Scattered points (a
    mesh, 1-D) have no rows and columns: every arrow stays."""
    out = np.ones(np.shape(qx), bool)
    q = np.isfinite(qx) & np.isfinite(qy)
    if len(shape) != 2 or not q.any():
        return out
    with perf.step("vectors: find the arrows on the grid"):
        where = tri.find_simplex(np.column_stack([qx[q], qy[q]]))
        # Only the triangles holding an arrow (a few hundred, not the whole
        # triangulation): their corners' rows and columns in the grid.
        inside = where >= 0
        corners = tri.simplices[where[inside]]
        rows, cols = np.divmod(np.flatnonzero(np.ravel(keep))[corners], shape[1])
        on = np.zeros(where.shape, bool)
        on[inside] = (np.ptp(rows, axis=1) <= GRID_NEIGHBOURS) & \
            (np.ptp(cols, axis=1) <= GRID_NEIGHBOURS)
    out[q] = on
    return out


#: The last few (points kept, their Delaunay triangulation), by grid, map and
#: arrows (_cartopy_linear): a step on the same grid and view reuses them.
_GEOMETRY_KEEP = 4
_geometry: "dict" = {}
_geometry_lock = None


#: Arrays larger than this are told apart by a sample (_digest): hashing all of a 2869x2869 grid's coordinates took ~0.15 s a
#: step.
_DIGEST_FULL = 1 << 20


def _digest(a) -> str:
    """A key telling arrays apart (cache keys): all of a small array; a
    large one's shape, type and a sample of a quarter million values."""
    import hashlib
    a = np.asarray(a)
    h = hashlib.blake2b(digest_size=16)
    h.update(f"{a.shape}{a.dtype}".encode())
    if a.size <= _DIGEST_FULL:
        h.update(np.ascontiguousarray(a).tobytes())
    else:
        flat = a.reshape(-1)
        # Every few-dozenth value (a step not a divisor of the rows' length,
        # so every column is sampled) and the last few thousand.
        h.update(np.ascontiguousarray(flat[::(a.size // 262144) | 1]).tobytes())
        h.update(np.ascontiguousarray(flat[-4096:]).tobytes())
    return f"{a.shape}:" + h.hexdigest()


def _geometry_get(key):
    global _geometry_lock
    if _geometry_lock is None:
        import threading
        _geometry_lock = threading.Lock()
    with _geometry_lock:
        hit = _geometry.pop(key, None)
        if hit is not None:
            _geometry[key] = hit            # (newest last)
        return hit


def _geometry_put(key, value):
    with _geometry_lock:
        _geometry[key] = value
        while len(_geometry) > _GEOMETRY_KEEP:
            _geometry.pop(next(iter(_geometry)))
    return value


#: Points kept around each arrow, in grid cells (see _near_arrows).
NEAR_CELLS = 2.5


def _near_arrows(px, py, qx, qy) -> np.ndarray:
    """Which data points (a flat index mask) are near enough an arrow to
    matter to it: within NEAR_CELLS grid cells of one.

    A linear interpolation only uses the triangle around the arrow, and a
    triangle of the whole field's (Delaunay) triangulation, with nothing
    inside its circle, is one of any part of the field that holds its three
    corners too. So triangulating only the points near the arrows gives the
    same numbers as the whole field (a few hundred arrows need some
    thousands of points, not a million), unless the arrow sits in a gap in
    the data wider than NEAR_CELLS cells, which is left empty."""
    n = px.size
    ok = np.isfinite(px.ravel()) & np.isfinite(py.ravel())
    q = np.isfinite(qx) & np.isfinite(qy)
    cell = _cell_size(px, py)
    if cell is None or not q.any() or n < 20000:
        return ok
    from scipy.spatial import cKDTree
    with perf.step("vectors: find the points near the arrows"):
        tree = cKDTree(np.column_stack([qx[q], qy[q]]))
        pts = np.column_stack([np.where(ok, px.ravel(), 0.0), np.where(ok, py.ravel(), 0.0)])
        dist, _i = tree.query(pts, k=1, distance_upper_bound=NEAR_CELLS * cell)
    return ok & np.isfinite(dist)


def _cell_size(px, py) -> Optional[float]:
    """A large grid cell's size (the 99th percentile), in the scaled
    coordinates: from neighbours along each axis of a 2-D grid, or from
    nearest neighbours for scattered points (an unstructured mesh)."""
    with np.errstate(invalid="ignore"):
        if px.ndim == 2 and min(px.shape) >= 2:
            dx = np.hypot(np.diff(px, axis=1), np.diff(py, axis=1))
            dy = np.hypot(np.diff(px, axis=0), np.diff(py, axis=0))
            sizes = np.concatenate([dx[np.isfinite(dx)], dy[np.isfinite(dy)]])
        else:
            from scipy.spatial import cKDTree
            pts = np.column_stack([px.ravel(), py.ravel()])
            pts = pts[np.isfinite(pts).all(axis=1)]
            if len(pts) < 3:
                return None
            sample = pts[np.random.default_rng(0).choice(len(pts), min(len(pts), 5000),
                                                         replace=False)]
            dist, _i = cKDTree(pts).query(sample, k=4)
            sizes = dist[:, -1]
    sizes = sizes[sizes > 0]
    if not sizes.size:
        return None
    return float(np.percentile(sizes, 99))


def _to_map_frame(target, src_crs, qx, qy, ug, vg):
    """Cartopy's last step: the vectors turned into the map's frame, only
    where there is an arrow (no NaN handed to the projection)."""
    ok = np.isfinite(qx) & np.isfinite(qy) & np.isfinite(ug) & np.isfinite(vg)
    uo = np.full(ug.shape, np.nan)
    vo = np.full(vg.shape, np.nan)
    if ok.any():
        tu, tv = target.transform_vectors(src_crs, qx[ok], qy[ok], ug[ok], vg[ok])
        uo[ok], vo[ok] = np.asarray(tu, float), np.asarray(tv, float)
    return uo, vo


def _equal(a, b) -> bool:
    try:
        return bool(a == b)
    except Exception:                          # noqa: BLE001
        return False
