"""
mesh.py

Triangle meshes for fields that are not on a regular latitude-longitude grid,
and the "make it cyclic" step that closes the gap at the edge of the data.

Regular grids (1-D latitude and longitude) are left to Cartopy, whose
add_cyclic_point repeats the first column at the end. The other two kinds
need more work, and both end up as a triangle mesh:

* Curvilinear grids (2-D latitude and longitude arrays: ocean models,
  rotated-pole and tripolar grids). Every grid cell becomes two triangles,
  using the grid's own neighbours, so nothing is interpolated. Cyclic means
  the last column is joined to the first one with one more column of cells.
* Unstructured meshes (1-D lists of cell centres: ICON, MPAS, FESOM, CAM-SE).
  The points are triangulated (Delaunay) in longitude and latitude. Cyclic
  means points near one edge are copied, shifted by 360 degrees, to the other
  edge before triangulating, so triangles form across the seam too.

Either way a map projection has a seam of its own, at the central longitude
+ 180. A triangle that crosses it would be drawn right across the map, so each
one is cut in two at the seam: one copy clipped to the east edge and one to
the west edge. What reaches matplotlib is a triangulation in the map's own
coordinates, drawn with tricontourf, tricontour or tripcolor.

Nothing here imports Cartopy or Qt: the projection is passed in as a function
`project(lon, lat) -> (x, y)`, so the geometry can be tested on its own.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

import numpy as np

#: Degrees of padding copied across the seam before triangulating a mesh.
PAD_DEG = 12.0
#: Triangles with an edge longer than this many times the typical edge are
#: dropped from a Delaunay mesh: they bridge gaps (a regional mesh's concave
#: edge, land in an ocean-only mesh), not real cells.
LONG_EDGE_FACTOR = 6.0
#: Just inside +-180, so a clipped vertex projects to the right edge.
EDGE = 180.0 - 1e-6

Projector = Callable[[np.ndarray, np.ndarray], Tuple[np.ndarray, np.ndarray]]


def wrap180(lon):
    """Longitudes into [-180, 180)."""
    return (np.asarray(lon, dtype=float) + 180.0) % 360.0 - 180.0


# ---------------------------------------------------------------------------
# Is the data global in longitude?
# ---------------------------------------------------------------------------
def regular_is_global(lon: np.ndarray) -> bool:
    """A 1-D longitude axis that goes all the way round (one step short of 360)."""
    lon = np.asarray(lon, dtype=float)
    if lon.ndim != 1 or lon.size < 3:
        return False
    step = float(np.median(np.abs(np.diff(lon))))
    return bool(step > 0 and abs(abs(lon[-1] - lon[0]) + step - 360.0) < 0.5 * step)


def halo_columns(lon2d: np.ndarray, lat2d: Optional[np.ndarray] = None,
                 most: int = 3) -> int:
    """How many columns at the end of each row repeat the first ones.

    Global ocean grids often carry copies of their first columns at the end
    of each row, so the model can wrap round without special cases: NEMO's
    ORCA grids repeat two (the last two columns are the first two again), and
    a file that was made cyclic already repeats one. Those copies have to be
    left out before the grid is joined up, or the join folds back on itself.
    Returns 0 when there are none.
    """
    lon2d = np.asarray(lon2d, dtype=float)
    if lon2d.ndim != 2 or lon2d.shape[1] < 8:
        return 0
    lat2d = None if lat2d is None else np.asarray(lat2d, dtype=float)
    if lat2d is not None and lat2d.shape != lon2d.shape:
        lat2d = None
    rows = slice(None, None, max(1, lon2d.shape[0] // 64))
    for k in range(min(most, lon2d.shape[1] // 4), 0, -1):
        a, b = lon2d[rows, -k:], lon2d[rows, :k]
        with np.errstate(invalid="ignore"):
            same = np.abs(wrap180(a - b)) < 1e-4
            if lat2d is not None:
                same &= np.abs(lat2d[rows, -k:] - lat2d[rows, :k]) < 1e-4
        both = np.isfinite(a) & np.isfinite(b)
        if both.sum() and same[both].mean() > 0.98:
            return k
    return 0


def curvilinear_is_global(lon2d: np.ndarray, lat2d: Optional[np.ndarray] = None) -> bool:
    """A 2-D grid whose rows go all the way round, along the last axis
    (after leaving out any halo columns: see halo_columns)."""
    lon2d = np.asarray(lon2d, dtype=float)
    if lon2d.ndim != 2 or lon2d.shape[1] < 3:
        return False
    k = halo_columns(lon2d, lat2d)
    if k:
        lon2d = lon2d[:, :-k]
    rows = lon2d[:: max(1, lon2d.shape[0] // 8)]
    hits = 0
    for row in rows:
        row = row[np.isfinite(row)]
        if row.size < 3:
            continue
        unwrapped = np.rad2deg(np.unwrap(np.deg2rad(row)))
        step = float(np.median(np.abs(np.diff(unwrapped))))
        if step > 0 and abs(abs(unwrapped[-1] - unwrapped[0]) + step - 360.0) < 1.5 * step:
            hits += 1
    return hits >= max(1, len(rows) // 2)


def continuous_lon(lon2d: np.ndarray) -> np.ndarray:
    """A 2-D grid's longitudes with no jumps of 360 degrees inside it.

    Ocean-model grids often number their longitudes 0..360 (or -180..180)
    with the jump from one end to the other somewhere in the middle of each
    row (POP's grid jumps near 320 E). Cells across that jump look to a
    plotting routine as if they reach all the way round the globe. Here the
    first column is made continuous from row to row, then each row from its
    first point on: the same places, with longitudes like 361 or -5 where
    needed (every map projection takes them as they are).
    """
    lon = np.array(lon2d, dtype=float)
    if lon.ndim != 2 or lon.size == 0:
        return lon
    if np.all(np.isfinite(lon)):
        lon[:, 0] = np.unwrap(lon[:, 0], period=360.0)
        return np.unwrap(lon, period=360.0, axis=1)
    # Missing coordinates (some ocean files blank them over land): each run
    # of known values is unwrapped on its own, carrying on from the last one.
    col = lon[:, 0]
    ok = np.isfinite(col)
    if ok.sum() > 1:
        col[ok] = np.unwrap(col[ok], period=360.0)
    for row in lon:
        ok = np.isfinite(row)
        if ok.sum() > 1:
            row[ok] = np.unwrap(row[ok], period=360.0)
    return lon


def cyclic_curvilinear(lon2d: np.ndarray, *fields: np.ndarray):
    """A global curvilinear grid closed up: like add_cyclic_point, for 2-D
    longitudes (the idea of Matt Long's pop_add_cyclic, for any grid).

    Halo columns are left out (halo_columns), the longitudes made
    continuous (continuous_lon), and the first column repeated after the last
    one, a full turn on, so there's no gap where the grid's rows meet.
    `fields` (the data, and the latitudes) get the same columns. Returns
    (lon, *fields)."""
    lon = np.asarray(lon2d, dtype=float)
    k = halo_columns(lon)
    if k:
        lon = lon[:, :-k]
        fields = tuple(f[..., :-k] for f in fields)
    lon = continuous_lon(lon)
    first, last = lon[:, :1], lon[:, -1:]
    with np.errstate(invalid="ignore"):
        new_col = last + wrap180(first - last)
        new_col = np.where(np.abs(new_col - last) < 1e-9, first, new_col)

    def closed(f):
        f = f if isinstance(f, np.ndarray) else np.asarray(f)
        join = np.ma.concatenate if np.ma.isMaskedArray(f) else np.concatenate
        return join([f, f[..., :1]], axis=-1)

    return (np.concatenate([lon, new_col], axis=1), *(closed(f) for f in fields))


def points_are_global(lon: np.ndarray) -> bool:
    """Scattered points that cover every longitude (no gap wider than 10 degrees)."""
    lon = np.sort(wrap180(np.asarray(lon, dtype=float).ravel()))
    lon = lon[np.isfinite(lon)]
    if lon.size < 8:
        return False
    gaps = np.diff(np.concatenate([lon, [lon[0] + 360.0]]))
    return bool(float(gaps.max()) < 10.0)


def want_cyclic(setting: str, is_global: bool) -> bool:
    """The layer's 'cyclic' setting ('auto', 'on', 'off') for this data."""
    if setting == "on":
        return True
    if setting == "off":
        return False
    return bool(is_global)


# ---------------------------------------------------------------------------
# Building the triangles
# ---------------------------------------------------------------------------
def structured_triangles(ny: int, nx: int, wrap_x: bool = False,
                         row_len: Optional[int] = None) -> np.ndarray:
    """Two triangles per cell of an ny x nx grid (points numbered row by row).

    wrap_x adds the column of cells between the last column and the first.
    `row_len` is the length of the rows the points are numbered by, when it
    is more than nx (a grid whose halo columns are left out).
    """
    cols = nx if wrap_x else nx - 1
    if ny < 2 or cols < 1:
        return np.zeros((0, 3), dtype=np.int64)
    stride = nx if row_len is None else int(row_len)
    j, i = np.meshgrid(np.arange(ny - 1), np.arange(cols), indexing="ij")
    j, i = j.ravel(), i.ravel()
    i1 = (i + 1) % nx
    a = j * stride + i
    b = j * stride + i1
    c = (j + 1) * stride + i
    d = (j + 1) * stride + i1
    return np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)]).astype(np.int64)


def delaunay_triangles(lon: np.ndarray, lat: np.ndarray, center: float, cyclic: bool
                       ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Triangulate scattered points in longitude (relative to `center`) and latitude.

    Returns (lon_rel, lat, source, triangles): the vertices' longitudes
    relative to `center` (padding copies may lie beyond +-180), their
    latitudes, which input point each vertex is a copy of, and the triangles.
    """
    from matplotlib.tri import Triangulation

    lon_r = wrap180(np.asarray(lon, dtype=float).ravel() - center)
    lat = np.asarray(lat, dtype=float).ravel()
    ok = np.isfinite(lon_r) & np.isfinite(lat)
    source = np.flatnonzero(ok)
    lon_r, lat = lon_r[ok], lat[ok]
    if cyclic:
        # A global mesh's poles: points on the pole itself, each taking the
        # value of the nearest point in the ring around it, so the mesh reaches
        # +-90 instead of stopping, ragged, at its outermost points.
        lon_r, lat, source = _pole_caps(lon_r, lat, source)
        east = lon_r > 180.0 - PAD_DEG          # copied to beyond the west edge
        west = lon_r < -180.0 + PAD_DEG         # copied to beyond the east edge
        lon_r = np.concatenate([lon_r, lon_r[east] - 360.0, lon_r[west] + 360.0])
        lat = np.concatenate([lat, lat[east], lat[west]])
        source = np.concatenate([source, source[east], source[west]])
    tri = Triangulation(lon_r, lat)
    triangles = tri.triangles.astype(np.int64)
    triangles = _drop_long_edges(lon_r, lat, triangles)
    if cyclic:
        # Triangles made only of copies duplicate ones inside the range; the
        # rest are pinned to the edge. The padding on the other side already
        # supplies the matching triangles there, so nothing needs cutting.
        outside = (np.abs(lon_r) > 180.0)[triangles].all(axis=1)
        triangles = triangles[~outside]
        lon_r = np.clip(lon_r, -EDGE, EDGE)
    return lon_r, lat, source, triangles


#: A global mesh whose points come this close to a pole gets a cap there.
POLE_REACH_DEG = 12.0
#: Longitude spacing of a cap's points on the pole.
POLE_STEP_DEG = 5.0


def _pole_caps(lon_r: np.ndarray, lat: np.ndarray, source: np.ndarray):
    """Points along +-90 (every POLE_STEP_DEG of longitude) for each pole the
    mesh comes near, each a copy of the nearest point (in longitude) of the
    ring of points closest to that pole."""
    add_lon, add_lat, add_src = [], [], []
    caps = np.arange(-180.0, 180.0, POLE_STEP_DEG)
    for sign in (1.0, -1.0):
        edge = float(np.max(sign * lat)) if lat.size else -90.0
        if edge < 90.0 - POLE_REACH_DEG:
            continue                            # (far from it: a regional mesh)
        # A point on the pole itself (a GLL grid's, ne30np4) is one point in
        # longitude and latitude, where the pole is a whole line: the caps go
        # all along it, with that point's value, so no wedge is left open.
        on_pole = sign * lat >= 90.0 - 1e-9
        ring = np.flatnonzero(on_pole) if on_pole.any() else \
            np.flatnonzero(sign * lat >= edge - 2.0)
        if not ring.size:
            continue
        here = caps
        if on_pole.any():                       # (not on top of the points already there)
            taken = lon_r[on_pole]
            here = caps[np.abs(wrap180(caps[:, None] - taken[None, :])).min(axis=1) > 1e-6]
        gap = np.abs(wrap180(here[:, None] - lon_r[ring][None, :]))
        nearest = ring[np.argmin(gap, axis=1)]
        add_lon.append(here)
        add_lat.append(np.full(here.size, 90.0 * sign))
        add_src.append(source[nearest])
    if not add_lon:
        return lon_r, lat, source
    return (np.concatenate([lon_r] + add_lon), np.concatenate([lat] + add_lat),
            np.concatenate([source] + add_src))


def _drop_long_edges(x: np.ndarray, y: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Triangles with an edge far longer than the typical one left out. Edges
    are measured on the sphere (longitude shrunk by the cosine of latitude),
    so the wide-looking triangles near a pole, small on the globe, stay."""
    if not len(triangles):
        return triangles
    px, py = x[triangles], y[triangles]
    shrink = np.cos(np.radians(np.clip((py + np.roll(py, 1, axis=1)) / 2.0, -90.0, 90.0)))
    edges = np.hypot((px - np.roll(px, 1, axis=1)) * shrink, py - np.roll(py, 1, axis=1))
    longest = edges.max(axis=1)
    typical = float(np.median(edges))
    if typical <= 0:
        return triangles
    # Triangles with a corner on a pole (the caps, _pole_caps) stay: the pole
    # is a line in longitude and latitude, and where a mesh's points near it are
    # few (ne30pg3: none closer than 0.7 degrees), the caps' triangles reach
    # down to the next ring and look long; dropped, they left wedges open.
    on_pole = (np.abs(py) >= 90.0 - 1e-9).any(axis=1)
    return triangles[(longest <= LONG_EDGE_FACTOR * typical) | on_pole]


# ---------------------------------------------------------------------------
# The map's own seam
# ---------------------------------------------------------------------------
def split_at_seam(lon_r: np.ndarray, lat: np.ndarray, values: np.ndarray,
                  triangles: np.ndarray, return_origin: bool = False):
    """Cut triangles that cross +-180 (relative longitude) into an east and a west copy.

    Vertices beyond +-180 (the padding of a cyclic mesh) are moved onto the
    edge. Returns new (lon_r, lat, values, triangles); every longitude lies in
    [-EDGE, EDGE]. With `return_origin`, also which input triangle each
    output triangle comes from.
    """
    lon_r = np.asarray(lon_r, dtype=float)
    L = lon_r[triangles]
    # Each triangle's longitudes made continuous, measured from its first vertex.
    Lu = L[:, :1] + wrap180(L - L[:, :1])
    crosses = (Lu.max(axis=1) > EDGE) | (Lu.min(axis=1) < -EDGE)
    if not crosses.any():
        out = (np.clip(lon_r, -EDGE, EDGE), lat, values, triangles)
        return out + (np.arange(len(triangles)),) if return_origin else out

    keep = triangles[~crosses]
    cut = triangles[crosses]
    Lc = Lu[crosses]
    shift = np.where(Lc.mean(axis=1, keepdims=True) > 0, -360.0, 360.0)
    east = np.clip(Lc, -EDGE, EDGE)
    west = np.clip(Lc + shift, -EDGE, EDGE)
    n0 = len(lon_r)
    m = len(cut)
    new_lon = np.concatenate([np.clip(lon_r, -EDGE, EDGE), east.ravel(), west.ravel()])
    new_lat = np.concatenate([lat, lat[cut].ravel(), lat[cut].ravel()])
    new_val = np.concatenate([values, values[cut].ravel(), values[cut].ravel()])
    ids = np.arange(3 * m).reshape(m, 3)
    new_tris = np.concatenate([keep, n0 + ids, n0 + 3 * m + ids])
    # Copies squeezed flat against the edge have no area; leave them out.
    area = _areas(new_lon, new_lat, new_tris)
    ok = area > 1e-12
    out = (new_lon, new_lat, new_val, new_tris[ok])
    if return_origin:
        where_cut = np.flatnonzero(crosses)
        origin = np.concatenate([np.flatnonzero(~crosses), where_cut, where_cut])
        return out + (origin[ok],)
    return out


def _areas(x, y, tris):
    px, py = x[tris], y[tris]
    return 0.5 * np.abs((px[:, 1] - px[:, 0]) * (py[:, 2] - py[:, 0])
                        - (px[:, 2] - px[:, 0]) * (py[:, 1] - py[:, 0]))


# ---------------------------------------------------------------------------
# All together
# ---------------------------------------------------------------------------
@dataclass
class Mesh:
    """Triangles in lon/lat, before projecting (cached per layer and center)."""
    lon_r: np.ndarray        # relative to `center`, within +-180
    lat: np.ndarray
    source: np.ndarray       # the input point each vertex copies
    triangles: np.ndarray
    center: float


def build_mesh(lon: np.ndarray, lat: np.ndarray, center: float, cyclic: bool,
               triangles: Optional[np.ndarray] = None) -> Mesh:
    """The mesh for a curvilinear (2-D lon/lat) or unstructured (1-D points) field.
    `triangles` (n, 3), numbers of the points from 0: the file's own mesh
    (ISSM's elements: core/grid_file.node_triangles), used instead of a
    Delaunay triangulation of the points."""
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    if triangles is not None and lon.ndim == 1:
        lon_r = wrap180(lon.ravel() - center)
        lat_v = lat.ravel()
        source = np.arange(lon.size)
        tris = np.asarray(triangles, dtype=np.int64)
        ok = np.isfinite(lon_r)[tris].all(axis=1) & np.isfinite(lat_v)[tris].all(axis=1)
        tris = tris[ok]
    elif lon.ndim == 2:
        ny, nx = lon.shape
        # Halo columns (copies of the first ones) get no cells of their own:
        # joined up, the grid wraps from the last real column to the first.
        k = halo_columns(lon, lat) if cyclic else 0
        tris = structured_triangles(ny, nx - k, wrap_x=cyclic, row_len=nx)
        lon_r = wrap180(lon.ravel() - center)
        source = np.arange(lon.size)
        lat_v = lat.ravel()
    else:
        lon_r, lat_v, source, tris = delaunay_triangles(lon, lat, center, cyclic)
    # split_at_seam copies whatever rides along with each vertex; here that is
    # the index of the input point, so values can be looked up per vertex later.
    lon_s, lat_s, src_s, tris_s = split_at_seam(lon_r, lat_v, np.asarray(source, np.int64), tris)
    return Mesh(lon_s, lat_s, np.asarray(src_s, dtype=np.int64), tris_s, float(center))


def triangulation(mesh: Mesh, values: np.ndarray, project: Projector,
                  max_extent: Optional[float] = None):
    """A matplotlib Triangulation in map coordinates, and the vertex values.

    Triangles touching a missing value or a point the projection can't show
    (the far side of an orthographic globe) are left out, and so are those
    wider than `max_extent` in map units, as a last guard against one
    stretching across the map. (None, None) when no triangle is left.
    """
    x, y, tris = geometry(mesh, project, max_extent)
    vals, missing = vertex_values(mesh, values)
    tri, used = drawn(x, y, tris, missing)
    if tri is None:
        return None, None
    return tri, np.where(missing, 0.0, vals)[used]


def geometry(mesh: Mesh, project: Projector, max_extent: Optional[float] = None):
    """(x, y, triangles): the vertices in map coordinates (0 where the
    projection can't show them) and the triangles kept by where they are:
    every corner shown, none wider than `max_extent` in map units. It
    depends on the grid and the map only, not on the values."""
    x, y = project(mesh.lon_r + mesh.center, mesh.lat)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    bad_point = ~(np.isfinite(x) & np.isfinite(y))
    tris = mesh.triangles
    mask = bad_point[tris].any(axis=1)
    x = np.where(bad_point, 0.0, x)
    y = np.where(bad_point, 0.0, y)
    if max_extent:
        px, py = x[tris], y[tris]
        mask |= (np.ptp(px, axis=1) > max_extent) | (np.ptp(py, axis=1) > max_extent)
    return x, y, tris[~mask]


def vertex_values(mesh: Mesh, values: np.ndarray):
    """(each vertex's value, where it is missing)."""
    vals = np.asarray(values, dtype=float).ravel()[mesh.source]
    return vals, ~np.isfinite(vals)


def drawn(x, y, tris, missing):
    """(the Triangulation of `tris` without those touching a missing vertex,
    and the vertices it uses), or (None, None) when no triangle is left.

    Only the triangles drawn, and only their corners, are handed over
    (nothing masked): matplotlib then never meets a missing value, however
    its version treats masked triangles (a newer one stopped tricontourf on a
    regional grid with missing values: "z array must not contain non-finite
    values within the triangulation"), and far-side points don't widen the
    drawing's extent."""
    from matplotlib.tri import Triangulation
    if missing.any():
        tris = tris[~missing[tris].any(axis=1)]
    if not len(tris):
        return None, None
    used, tris = np.unique(tris, return_inverse=True)
    tris = tris.reshape(-1, 3)
    return Triangulation(x[used], y[used], tris, mask=np.zeros(len(tris), bool)), used


def face_values(tri, vals: np.ndarray) -> np.ndarray:
    """One value per triangle (the mean of its corners), for a flat 'gridded' look."""
    return np.asarray(vals)[tri.triangles].mean(axis=1)


def get_mesh(cache: Dict, lon, lat, center: float, cyclic: bool,
             triangles: Optional[np.ndarray] = None) -> Mesh:
    """build_mesh, remembered in `cache` (one per layer): triangulating is the
    slow part. A layer read anew (the next time step, the same grid) finds
    it in the meshes shared by all layers (_shared), by its grid's digest
    (and its own triangles', when it has them)."""
    key = ("points", round(float(center), 6), bool(cyclic))
    if triangles is not None:
        key = key + ("given", _grid_digest(triangles))
    mesh = cache.get(key)
    if mesh is None:
        mesh = _shared(key, lon, lat,
                       lambda: build_mesh(lon, lat, center, cyclic, triangles))
        _remember(cache, key, mesh)
    return mesh


#: Meshes shared by every layer (and every time step) on the same grid:
#: (kind, center, cyclic, digest of lon, digest of lat) -> mesh, the newest
#: SHARED_KEEP. A mesh depends only on the grid, never on the values.
SHARED_KEEP = 4
_shared_meshes: "OrderedDict" = None  # type: ignore[assignment]
_shared_lock = None


def _grid_digest(a) -> str:
    """A short fingerprint of a coordinate array (its shape and bytes)."""
    import hashlib
    a = np.ascontiguousarray(np.asarray(a))
    return f"{a.shape}{a.dtype}:" + hashlib.blake2b(a.tobytes(), digest_size=16).hexdigest()


def _shared(key, lon, lat, make):
    """make(), or the mesh made before for the same grid (see SHARED_KEEP)."""
    global _shared_meshes, _shared_lock
    import threading
    if _shared_meshes is None:
        _shared_meshes, _shared_lock = OrderedDict(), threading.Lock()
    full = key + (_grid_digest(lon), _grid_digest(lat))
    with _shared_lock:
        if full in _shared_meshes:
            _shared_meshes.move_to_end(full)
            return _shared_meshes[full]
    value = make()
    with _shared_lock:
        _shared_meshes[full] = value
        while len(_shared_meshes) > SHARED_KEEP:
            _shared_meshes.popitem(last=False)
    return value


def forget_shared_meshes() -> None:
    """Drop the shared meshes (files closed, memory wanted back)."""
    if _shared_meshes is not None:
        with _shared_lock:
            _shared_meshes.clear()


def _remember(cache: Dict, key, value) -> None:
    # A layer can need a points mesh and a cells mesh (a gridded layer with
    # hatching); keep a few, since the view's center rarely changes.
    if len(cache) >= 4:
        cache.clear()
    cache[key] = value


# ---------------------------------------------------------------------------
# Cells: a curvilinear grid drawn as its cells ("gridded")
# ---------------------------------------------------------------------------
@dataclass
class CellMesh:
    """A curvilinear grid's cells as triangles (two per cell) in lon/lat,
    cut at the map's seam; `cell` is the flat index into the field (ny x nx)
    of the value each triangle is colored with."""
    lon_r: np.ndarray
    lat: np.ndarray
    triangles: np.ndarray
    cell: np.ndarray
    center: float


def _mid(a, b):
    """Halfway between longitudes a and b, the short way round."""
    return a + 0.5 * wrap180(b - a)


def cell_corners(lon2d: np.ndarray, lat2d: np.ndarray, cyclic: bool):
    """The corners of a curvilinear grid's cells, halfway between the points
    (as pcolormesh's shading="auto" makes them, but the short way round in
    longitude, so a row that runs from 359 to 0 doesn't get a corner at 180).

    Returns (lon_c, lat_c, n): (ny+1) x (n+1) arrays, where n is the number
    of columns drawn: the halo columns (halo_columns) are left out. With
    `cyclic`, the cells at the ends meet halfway between the last column and
    the first, so the rows close up.
    """
    lon = np.asarray(lon2d, dtype=float)
    lat = np.asarray(lat2d, dtype=float)
    k = halo_columns(lon, lat) if cyclic else 0
    if k:
        lon, lat = lon[:, :-k], lat[:, :-k]
    ny, n = lon.shape
    # One more point at each end of every row: the neighbour round the globe
    # (cyclic) or a step on, carried on from the last two.
    if cyclic or n < 2:
        west_lon, east_lon = lon[:, -1:], lon[:, :1]
        west_lat, east_lat = lat[:, -1:], lat[:, :1]
    else:
        west_lon = lon[:, :1] - wrap180(lon[:, 1:2] - lon[:, :1])
        east_lon = lon[:, -1:] + wrap180(lon[:, -1:] - lon[:, -2:-1])
        west_lat = 2 * lat[:, :1] - lat[:, 1:2]
        east_lat = 2 * lat[:, -1:] - lat[:, -2:-1]
    xl = np.concatenate([west_lon, lon, east_lon], axis=1)
    xa = np.concatenate([west_lat, lat, east_lat], axis=1)
    cl, ca = _mid(xl[:, :-1], xl[:, 1:]), 0.5 * (xa[:, :-1] + xa[:, 1:])     # ny x (n+1)
    if ny >= 2:
        sl = cl[:1] - wrap180(cl[1:2] - cl[:1])
        nl = cl[-1:] + wrap180(cl[-1:] - cl[-2:-1])
        sa, na = 2 * ca[:1] - ca[1:2], 2 * ca[-1:] - ca[-2:-1]
    else:
        sl, nl, sa, na = cl, cl, ca - 0.5, ca + 0.5
    yl = np.concatenate([sl, cl, nl], axis=0)
    ya = np.concatenate([sa, ca, na], axis=0)
    lon_c, lat_c = _mid(yl[:-1], yl[1:]), 0.5 * (ya[:-1] + ya[1:])          # (ny+1) x (n+1)
    return lon_c, np.clip(lat_c, -90.0, 90.0), n


def build_cell_mesh(lon2d: np.ndarray, lat2d: np.ndarray, center: float,
                    cyclic: bool) -> CellMesh:
    """Triangles for drawing a curvilinear grid cell by cell (see CellMesh)."""
    lon2d = np.asarray(lon2d, dtype=float)
    ny, nx = lon2d.shape
    lon_c, lat_c, n = cell_corners(lon2d, lat2d, cyclic)
    tris = structured_triangles(ny + 1, n + 1)
    j, i = np.meshgrid(np.arange(ny), np.arange(n), indexing="ij")
    cell = np.tile((j * nx + i).ravel(), 2)            # both triangles of each cell
    lon_r = wrap180(lon_c.ravel() - center)
    ids = np.arange(lon_r.size, dtype=np.int64)
    lon_s, lat_s, _ids, tris_s, origin = split_at_seam(lon_r, lat_c.ravel(), ids, tris,
                                                        return_origin=True)
    return CellMesh(lon_s, lat_s, tris_s, cell[origin].astype(np.int64), float(center))


def get_cell_mesh(cache: Dict, lon, lat, center: float, cyclic: bool) -> CellMesh:
    """build_cell_mesh, remembered in `cache` like get_mesh."""
    key = ("cells", round(float(center), 6), bool(cyclic))
    cm = cache.get(key)
    if cm is None:
        cm = _shared(key, lon, lat, lambda: build_cell_mesh(lon, lat, center, cyclic))
        _remember(cache, key, cm)
    return cm


def cell_triangulation(cm: CellMesh, values: np.ndarray, project: Projector,
                       max_extent: Optional[float] = None):
    """A Triangulation in map coordinates and one value per triangle (its
    cell's), for tripcolor(tri, facecolors=...). Missing values stay in, as
    NaN, so they take the colormap's "bad" color (the layer's missing-data
    color); triangles with a corner the projection can't show are masked."""
    from matplotlib.tri import Triangulation

    x, y = project(cm.lon_r + cm.center, cm.lat)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    bad = ~(np.isfinite(x) & np.isfinite(y))
    tris = cm.triangles
    mask = bad[tris].any(axis=1)
    x, y = np.where(bad, 0.0, x), np.where(bad, 0.0, y)
    if max_extent:
        px, py = x[tris], y[tris]
        mask |= (np.ptp(px, axis=1) > max_extent) | (np.ptp(py, axis=1) > max_extent)
    faces = np.asarray(values, dtype=float).ravel()[cm.cell]
    return Triangulation(x, y, tris, mask=mask), np.ma.masked_invalid(faces)


# ---------------------------------------------------------------------------
# What is under the cursor
# ---------------------------------------------------------------------------
def nearest_index(lon, lat, at_lon: float, at_lat: float, regular: Optional[bool] = None):
    """Index of the grid point nearest (at_lon, at_lat): (j, i) for a 2-D or
    regular grid, (k,) for scattered points. None if nothing is near."""
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    if regular is None:
        regular = lon.shape != lat.shape       # (a square regular grid needs saying)
    if lon.ndim == 1 and lat.ndim == 1 and regular:
        i = int(np.argmin(np.abs(wrap180(lon - at_lon))))
        j = int(np.argmin(np.abs(lat - at_lat)))
        return (j, i)
    pts = _unit(lon.ravel(), lat.ravel())
    target = _unit(np.array([at_lon]), np.array([at_lat]))[0]
    k = int(np.nanargmax(pts @ target))
    if lon.ndim == 2:
        return tuple(int(v) for v in np.unravel_index(k, lon.shape))
    return (k,)


def _unit(lon, lat):
    # (core/geo.xyz; a copy, as exported scripts carry this module whole)
    lo, la = np.deg2rad(lon), np.deg2rad(lat)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)
