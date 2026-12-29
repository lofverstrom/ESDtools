"""
grids.py

Putting a grid on the map: cyclic longitudes, the quick paths for
projected and Plate Carree grids, triangle meshes, and keeping only what is
on screen, as fine as the screen shows (view_subset).

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from typing import Any, Callable, Dict, Optional, Tuple

import numpy as np

from esdtools.core import map_bridge as mb
from esdtools.core import mesh
from esdtools.core import perf
from esdtools.render.layer_data import LayerData


# ---------------------------------------------------------------------------
# Worker thread: draw
# ---------------------------------------------------------------------------
def _tkw(tr) -> Dict[str, Any]:
    """transform=tr on a map; nothing on a Section's plain axes."""
    return {} if tr is None else {"transform": tr}


def _is_global_lon(lon: np.ndarray) -> bool:
    return mesh.regular_is_global(lon)


def is_cyclic(d: LayerData) -> bool:
    """Whether this layer's field is joined up across the edge of the data."""
    setting = d.settings.get("cyclic", "auto")
    if d.grid == "section":
        return False
    if d.grid == "unstructured":
        return mesh.want_cyclic(setting, mesh.points_are_global(d.lon))
    if d.grid == "curvilinear" or np.ndim(d.lon) == 2:
        return mesh.want_cyclic(setting, mesh.curvilinear_is_global(d.lon, d.lat))
    return mesh.want_cyclic(setting, _is_global_lon(d.lon))


def _cyclic(lon: np.ndarray, *fields: np.ndarray, force: Optional[bool] = None):
    """Close the seam of a regular grid (repeat the first column at the end),
    so contours don't leave a gap. `force` overrides the global-grid check."""
    wanted = _is_global_lon(lon) if force is None else force
    if not wanted:
        if np.ndim(lon) == 2:
            # Not joined up, but still no jump of 360 degrees inside a row.
            return (mesh.continuous_lon(lon), *fields)
        return (lon, *fields)
    if np.ndim(lon) == 2:
        # A curvilinear grid (see mesh.cyclic_curvilinear): halo columns that
        # repeat the first ones dropped, longitudes made continuous along each
        # row, and the first column repeated after the last one (e.g. 361
        # rather than 1).
        return mesh.cyclic_curvilinear(lon, *fields)
    if np.ndim(lon) != 1 or np.size(lon) < 2:
        return (lon, *fields)
    # A regular grid: the first column again, a full turn on (like Cartopy's
    # add_cyclic_point, but a turn of 360 degrees rather than one more step:
    # the same thing on the file's own grid, and still right on a grid that
    # was thinned to every n-th column, where the last step round to the
    # first column is shorter than the others).
    lon = np.asarray(lon, dtype=float)
    turn = 360.0 if float(np.median(np.diff(lon))) >= 0 else -360.0
    new_lon = np.append(lon, lon[0] + turn)

    def closed(f):
        f = f if isinstance(f, np.ndarray) else np.asarray(f)
        join = np.ma.concatenate if np.ma.isMaskedArray(f) else np.concatenate
        return join([f, f[..., :1]], axis=-1)

    return (new_lon, *(closed(f) for f in fields))


def _lon_pm180(lon, lat, u, v):
    """Vectors on -180..180 longitudes, west to east, south to north.

    Cartopy regrids arrows and barbs by asking, for each point of the target
    grid, where it falls in the data's own coordinates, and it answers in
    -180..180. Data stored on 0..360 has nothing west of 0 in those terms, so
    every arrow in the western half of the map came out empty. Streamlines
    need the same order besides.
    """
    if lon.ndim == 1 and np.shape(u) == lon.shape:
        # Scattered points (an unstructured mesh): only the longitudes change.
        return ((lon + 180.0) % 360.0) - 180.0, lat, u, v
    if lon.ndim == 1:
        lon2 = ((lon + 180.0) % 360.0) - 180.0
        # Sorted, and a grid that repeats its first column at 360 loses the repeat.
        _unique, order = np.unique(lon2, return_index=True)
        lon2, u, v = lon2[order], u[:, order], v[:, order]
        if lat.ndim == 1 and lat.size > 1 and lat[0] > lat[-1]:
            lat, u, v = lat[::-1], u[::-1], v[::-1]
        return lon2, lat, u, v
    return ((lon + 180.0) % 360.0) - 180.0, lat, u, v


# Kept for the tests and for anything that imported the old name.
_regular_for_streamplot = _lon_pm180


def _Axes_methods():
    from matplotlib.axes import Axes
    return Axes


class _AxesProxy:
    """matplotlib's own Axes.tricontourf / tricontour / tripcolor.

    Meshes are handed over already in the map's coordinates, so they are
    drawn with plain matplotlib, whatever Cartopy's GeoAxes does (or doesn't
    do) with those methods in the installed version.
    """

    def __getattr__(self, name):
        return getattr(_Axes_methods(), name)


_Axes = _AxesProxy()


def _map_center(crs) -> float:
    """The map's central longitude: PROJ's lon_0, or, for Plate Carrée from
    Cartopy 0.26 on (a +proj=latlong whose centre is its prime meridian),
    its pm (https://github.com/SciTools/cartopy/issues/2756)."""
    try:
        params = crs.proj4_params
    except AttributeError:
        return 0.0
    for key in ("lon_0", "pm"):
        try:
            value = params.get(key)
            if value not in (None, ""):
                return float(value)
        except (AttributeError, TypeError, ValueError):
            continue                           # a named meridian ("greenwich"): 0
    return 0.0


#: Projections whose map has cuts inside it (lobes): a grid can't be laid
#: out on them without Cartopy's own cutting, so the quick path is skipped.
_CUT_PROJECTIONS = ("Interrupted",)


def _wrapped_columns(lon, f, center: float, closed: bool):
    """A regular grid's columns put in order from the map's left edge
    (center - 180) to its right edge. With `closed` (a global field) the seam
    is filled: a column at each edge with the value between the last and the
    first column. Returns (lon, f), or None when the grid runs across the
    map's edge without going all the way round (it would need cutting)."""
    lon = np.asarray(lon, dtype=float)
    f = np.asarray(f)
    left = center - 180.0
    w = (lon - left) % 360.0 + left
    order = np.argsort(w, kind="stable")
    w, f = w[order], f[:, order]
    if w.size < 2 or np.any(np.diff(w) <= 0):
        return None
    step = float(np.median(np.diff(w)))
    open_seam = None
    if not closed and order.size > 2:
        # "Leave open" on a global grid: the gap goes where the data's own
        # two ends meet (between its last column and its first: the prime
        # meridian for 0..360 data), not at the map's edge. When those two
        # columns sit side by side on this map, the map's edges are filled
        # as a closed field's are, and a missing column is put between them.
        p_last = int(np.flatnonzero(order == order.size - 1)[0])
        p_first = int(np.flatnonzero(order == 0)[0])
        # (Global: from the data's last column round to its first is about a step.)
        ends = (float(lon[0]) - float(lon[-1])) % 360.0
        if p_first == p_last + 1 and 0 < ends <= 3 * step:
            open_seam = 0.5 * (w[p_last] + w[p_first])
            closed = True
    if closed:
        gap = (w[0] + 360.0) - w[-1]           # from the last column round to the first
        if gap <= 0 or gap > 3 * step:
            return None
        eps = 1e-6 * max(step, 1e-9)
        if w[0] - left < 1e-3 * step:
            # A column sits on the edge itself: it is repeated at the other edge.
            w = np.concatenate([[left + eps], w[1:], [left + 360.0 - eps]])
            f = np.concatenate([f, f[:, :1]], axis=1)
        else:
            t = (left + 360.0 - w[-1]) / gap    # where the edge falls in that gap
            edge = f[:, -1] + (f[:, 0] - f[:, -1]) * t
            w = np.concatenate([[left + eps], w, [left + 360.0 - eps]])
            f = np.concatenate([edge[:, None], f, edge[:, None]], axis=1)
    elif np.max(np.diff(w)) > 3 * step:
        return None                            # crosses the map's edge: split in two
    if open_seam is not None:
        # The missing column between the data's last and first columns.
        at = int(np.searchsorted(w, open_seam))
        f = np.ma.masked_invalid(np.insert(np.asarray(f, dtype=float), at, np.nan, axis=1))
        w = np.insert(w, at, open_seam)
    return w, f


# ---------------------------------------------------------------------------
# Speed: projected points remembered between drawings
# ---------------------------------------------------------------------------
#: How many projected grids / meshes are kept (each a few MB at most; a
#: layer on a mesh keeps up to three: its points, its geometry, its triangles).
PROJECTED_KEEP = 16
_projected: "OrderedDict[tuple, Any]" = OrderedDict()
_projected_lock = threading.Lock()


def crs_key(crs) -> tuple:
    """What makes two projections the same, for remembering projected points:
    the kind and its PROJ parameters (a new but equal CRS is built for every
    drawing, so identity won't do)."""
    if crs is None:
        return (None,)
    text = getattr(crs, "proj4_init", None)
    if not text:
        params = getattr(crs, "proj4_params", None)
        text = repr(sorted(params.items())) if isinstance(params, dict) else f"id{id(crs)}"
    return (type(crs).__name__, str(text))


def _digest(a) -> str:
    a = np.ascontiguousarray(np.asarray(a, dtype=float))
    return f"{a.shape}:" + hashlib.blake2b(a.tobytes(), digest_size=16).hexdigest()


def remembered(key: tuple, make: Callable[[], Any]) -> Any:
    """make(), or what it gave before for `key` (the newest PROJECTED_KEEP).

    Projecting every grid point (Cartopy's transform_points) is the same
    work on every redraw as long as the grid and the map's projection stay
    the same: when only the time step, the colors or the levels change, the
    points are taken from here. Arrays handed out are read-only."""
    with _projected_lock:
        if key in _projected:
            _projected.move_to_end(key)
            return _projected[key]
    value = make()
    if isinstance(value, tuple):
        for v in value:
            if isinstance(v, np.ndarray):
                v.setflags(write=False)
    with _projected_lock:
        _projected[key] = value
        while len(_projected) > PROJECTED_KEEP:
            _projected.popitem(last=False)
    return value


def forget_projected() -> None:
    with _projected_lock:
        _projected.clear()


def _projected_grid(ax, tr, lon, lat, f, closed: bool):
    """A regular (1-D lon/lat) grid turned into the map's own coordinates,
    as (X, Y, F) 2-D arrays, ready for plain matplotlib contouring.

    This is Cartopy's `transform_first`: contouring on the projected points
    is much quicker than contouring in longitude/latitude and projecting
    every contour line after. It is only used where it is safe: every point
    lands on the map, and no row or column jumps across it (a seam). Returns
    None otherwise, and the layer is drawn the usual way.
    """
    crs = getattr(ax, "projection", None)
    if crs is None or np.ndim(lon) != 1 or np.ndim(lat) != 1:
        return None
    if any(word in type(crs).__name__ for word in _CUT_PROJECTIONS):
        return None
    f = np.asarray(f)
    if f.shape != (np.size(lat), np.size(lon)):
        return None
    got = _wrapped_columns(lon, f, _map_center(crs), closed)
    if got is None:
        return None
    w, f = got
    lat = np.asarray(lat, dtype=float)

    def project():
        LON, LAT = np.meshgrid(w, lat)
        with np.errstate(all="ignore"):
            pts = crs.transform_points(tr, LON, LAT)
        X, Y = np.ascontiguousarray(pts[..., 0]), np.ascontiguousarray(pts[..., 1])
        if not (np.all(np.isfinite(X)) and np.all(np.isfinite(Y))):
            return (None,)                     # some points are off this projection
        try:
            xspan = abs(float(crs.x_limits[1] - crs.x_limits[0]))
            yspan = abs(float(crs.y_limits[1] - crs.y_limits[0]))
        except (AttributeError, TypeError, ValueError):
            return (None,)
        if X.shape[1] > 1 and float(np.max(np.abs(np.diff(X, axis=1)))) > 0.5 * xspan:
            return (None,)
        if X.shape[0] > 1 and float(np.max(np.abs(np.diff(Y, axis=0)))) > 0.5 * yspan:
            return (None,)
        return X, Y

    got = remembered(("grid", crs_key(crs), crs_key(tr), _digest(w), _digest(lat)), project)
    if got[0] is None:
        return None
    X, Y = got
    return X, Y, f


def _plate_carree_image(ax, lon, lat, f, closed: bool):
    """A regular, evenly spaced grid on a Plate Carrée map as an image:
    (F, extent), rows south to north, or None when that doesn't apply.

    On Plate Carrée the grid's cells are exact rectangles on the map, so an
    image shows them just as pcolormesh does, and draws several times faster.
    """
    crs = getattr(ax, "projection", None)
    if crs is None:
        return None
    import cartopy.crs as ccrs

    if not isinstance(crs, ccrs.PlateCarree) or np.ndim(lon) != 1 or np.ndim(lat) != 1:
        return None
    f = np.ma.asarray(f)
    lat = np.asarray(lat, dtype=float)
    if f.shape != (lat.size, np.size(lon)) or lat.size < 2 or np.size(lon) < 2:
        return None
    center = _map_center(crs)
    left = center - 180.0
    w = (np.asarray(lon, dtype=float) - left) % 360.0 + left
    order = np.argsort(w, kind="stable")
    w, f = w[order], f[:, order]
    if closed:                                 # the first column again, one step on
        w = np.append(w, w[0] + 360.0)
        f = np.ma.concatenate([f, f[:, :1]], axis=1)
    dx, dy = np.diff(w), np.diff(lat)
    if not (np.allclose(dx, dx[0], rtol=1e-3, atol=1e-9) and np.all(dx > 0)
            and np.allclose(dy, dy[0], rtol=1e-3, atol=1e-9) and dy[0] != 0):
        return None
    if dy[0] < 0:
        lat, f = lat[::-1], f[::-1]
        dy = -dy
    x0 = w[0] - center - dx[0] / 2
    x1 = w[-1] - center + dx[0] / 2
    y0, y1 = lat[0] - dy[0] / 2, lat[-1] + dy[0] / 2
    return f, (x0, x1, y0, y1)


def _mesh_projector(m, crs, geo):
    """project(lon, lat) -> (x, y) for a mesh's vertices on this map,
    remembered per mesh and projection (see remembered): the meshes are
    themselves kept per layer (mesh.get_mesh), so restyling a layer or
    stepping through time with the same grid doesn't project them again.
    The mesh itself is part of what is kept, so its id can't be reused."""
    def project(lon, lat):
        def make():
            pts = crs.transform_points(geo, np.asarray(lon, dtype=float),
                                       np.asarray(lat, dtype=float))
            return (np.ascontiguousarray(pts[:, 0]), np.ascontiguousarray(pts[:, 1]), m)
        x, y, _m = remembered(("mesh", id(m), crs_key(crs), crs_key(geo)), make)
        return x, y
    return project


def _mesh_geometry(ax, d: LayerData, cyclic: bool):
    """(mesh, x, y, triangles kept, cache key) of the layer's mesh on this map:
    the points in map coordinates and the triangles kept by where they are,
    worked out once per grid and map (stepping through time keeps them)."""
    import cartopy.crs as ccrs

    crs = ax.projection
    m = mesh.get_mesh(d.mesh_cache, d.lon, d.lat, _map_center(crs), cyclic,
                      getattr(d, "node_triangles", None))
    geo = ccrs.PlateCarree()
    project = _mesh_projector(m, crs, geo)
    x0, x1 = crs.x_limits
    ext = round(abs(x1 - x0) * 0.5, 6)
    where = ("mesh", id(m), crs_key(crs), crs_key(geo), ext)
    x, y, tris, _m = remembered(where + ("geometry",),
                                lambda: mesh.geometry(m, project, ext) + (m,))
    return m, x, y, tris, where


def _triangles(ax, d: LayerData, cyclic: bool):
    """The layer's mesh (see mesh.py) as a Triangulation in map coordinates."""
    m, x, y, tris, where = _mesh_geometry(ax, d, cyclic)
    vals, missing = mesh.vertex_values(m, d.z)
    # The triangles drawn, made again only when the missing values move (a
    # regional grid's edge, land on an ocean field: the same every step).
    pattern = hashlib.blake2b(np.packbits(missing).tobytes(), digest_size=16).hexdigest() \
        if missing.any() else ""
    tri, used, _m = remembered(where + ("drawn", pattern),
                               lambda: mesh.drawn(x, y, tris, missing) + (m,))
    if tri is None:
        return None, None
    return tri, np.where(missing, 0.0, vals)[used]


def as_projected_grid(ax, d: LayerData, cyclic: bool):
    """(X, Y, F): a curvilinear layer in the map's coordinates as 2-D arrays,
    for matplotlib's contourf/contour on the grid itself (about ten times
    quicker than on triangles), when nothing needs the triangle mesh: a grid
    not joined round the globe, every point on the map, and no cell jumping
    across it (wider than half the map: a cell across Plate Carrée's seam).
    Judged on the map, not in longitude: on a polar map a cell across 180°
    is an ordinary small cell. None otherwise (the mesh, _triangles). The
    grid on the map, and the verdict, are kept per grid and map."""
    lon = np.asarray(d.lon)
    if lon.ndim != 2 or np.shape(d.z) != lon.shape:
        return None
    if cyclic:
        perf.note("shading on triangles: the grid is joined round the globe "
                  "(the layer's Edge of the data)")
        return None
    crs = ax.projection
    x0, x1 = crs.x_limits
    ext = round(abs(x1 - x0) * 0.5, 6)
    lat = np.asarray(d.lat)
    X, Y, why = remembered(("grid on the map", _digest(lon), _digest(lat), crs_key(crs), ext),
                           lambda: _grid_on_map(crs, lon, lat, ext))
    if why:
        perf.note(f"shading on triangles: {why}")
        return None
    perf.note("shading on the grid")
    return X, Y, np.ma.masked_invalid(np.asarray(d.z))


def _grid_on_map(crs, lon, lat, ext: float):
    """(X, Y, why not): a 2-D grid's points on the map, and "" when it can be
    contoured as a grid there, else why not, in words."""
    pts = crs.transform_points(_plate_carree(), np.asarray(lon, float), np.asarray(lat, float))
    X, Y = np.ascontiguousarray(pts[..., 0]), np.ascontiguousarray(pts[..., 1])
    off = int((~(np.isfinite(X) & np.isfinite(Y))).sum())
    if off:
        return X, Y, f"{off:,} points the projection can't show"
    wide = 0
    for A in (X, Y):
        corners = np.stack([A[:-1, :-1], A[:-1, 1:], A[1:, :-1], A[1:, 1:]])
        wide = np.maximum(wide, corners.max(axis=0) - corners.min(axis=0))
    n = int((np.asarray(wide) > ext).sum())
    return X, Y, (f"{n:,} cells across the map's seam" if n else "")


def _plate_carree():
    import cartopy.crs as ccrs
    return ccrs.PlateCarree()


def _cells(ax, d: LayerData, cyclic: bool):
    """A curvilinear layer's cells (see mesh.CellMesh) as a Triangulation in
    map coordinates, and each triangle's value, for tripcolor."""
    import cartopy.crs as ccrs

    crs = ax.projection
    cm = mesh.get_cell_mesh(d.mesh_cache, d.lon, d.lat, _map_center(crs), cyclic)
    geo = ccrs.PlateCarree()

    project = _mesh_projector(cm, crs, geo)
    x0, x1 = crs.x_limits
    return mesh.cell_triangulation(cm, d.z, project, max_extent=abs(x1 - x0) * 0.5)


# ---------------------------------------------------------------------------
# Speed: only what is on screen, only as fine as the screen
# ---------------------------------------------------------------------------
def _runs_inside(lon: np.ndarray, lon0: float, lon1: float, margin: float) -> Optional[np.ndarray]:
    """Indices of the longitudes inside [lon0, lon1] (+ margin), ordered west to
    east from lon0, or None when that is (nearly) all of them."""
    span = (lon1 - lon0) + 2 * margin
    if span >= 359.0:
        return None
    rel = np.mod(np.asarray(lon, float) - (lon0 - margin), 360.0)
    idx = np.flatnonzero(rel <= span)
    if idx.size >= 0.95 * np.size(lon) or idx.size < 2:
        return None
    return idx[np.argsort(rel[idx], kind="stable")]


def view_subset(d: LayerData, box: Optional[Tuple[float, float, float, float]],
                max_cols: int, max_rows: int, stride: int = 1) -> LayerData:
    """The part of a layer a view needs: cropped to `box` (lon0, lon1, lat0,
    lat1; None for the whole globe) with a margin, and thinned so that no more
    than `max_cols` x `max_rows` points are left (and at least every
    `stride`-th). Returns the layer itself when nothing needs cutting.

    Like Projection Studio's crop_raster for its relief images. Results are
    remembered per layer, so panning back and forth doesn't redo them, and
    each cut keeps its own triangle meshes.
    """
    import dataclasses

    stride = max(1, int(stride))
    key = (None if box is None else tuple(round(v, 1) for v in box), int(max_cols),
           int(max_rows), stride)
    cache = d.probe_cache.setdefault("views", {})
    hit = cache.get(key)
    if hit is None:
        hit = _cut(d, box, max_cols, max_rows, stride)
        if len(cache) > 6:
            cache.clear()
        cache[key] = hit
    if hit is False:
        return d
    fields, mesh_cache, lon_cut = hit
    settings = dict(d.settings)
    # A cut-out that keeps only some longitudes never wraps round the globe.
    # Anything else (the whole layer thinned, or only some latitudes kept, as
    # when a zoomed-in globe still shows a pole) wraps exactly when the whole
    # layer does: thinning changes the spacing the automatic check looks at,
    # so the answer is taken from the whole layer.
    settings["cyclic"] = "off" if lon_cut else ("on" if is_cyclic(d) else "off")
    return dataclasses.replace(d, settings=settings, mesh_cache=mesh_cache,
                               probe_cache={}, full=d.whole, **fields)


def _cut(d: LayerData, box, max_cols: int, max_rows: int, stride: int):
    if getattr(d, "node_triangles", None) is not None:
        return False                           # (its own triangles: every point kept)
    lon, lat = np.asarray(d.lon), np.asarray(d.lat)
    arrays = {k: getattr(d, k) for k in ("z", "u", "v", "pvalue", "dot_size_values",
                                         "dot_filter_values", "dot_names")
              if getattr(d, k, None) is not None}
    corners = getattr(d, "corners", None)
    if corners is not None and np.shape(corners[0])[0] == np.size(lon):
        # (Cut with the points, never thinned: a cell left out is a hole.)
        arrays["corner_lon"], arrays["corner_lat"] = corners
        stride = 0
    cropped = False
    lon_cut = False          # only some longitudes kept: no longer round the globe
    if lon.ndim == 1 and lat.ndim == 1 and (d.grid == "regular" or lon.shape != lat.shape):
        # Regular grid: index ranges on each axis.
        rows = np.arange(lat.size)
        cols = np.arange(lon.size)
        if box is not None:
            lon0, lon1, lat0, lat1 = box
            dlat = float(np.median(np.abs(np.diff(lat)))) if lat.size > 1 else 1.0
            dlon = float(np.median(np.abs(np.diff(lon)))) if lon.size > 1 else 1.0
            inside = np.flatnonzero((lat >= lat0 - 2 * dlat) & (lat <= lat1 + 2 * dlat))
            if 2 <= inside.size < lat.size:
                rows = np.arange(inside.min(), inside.max() + 1)
                cropped = True
            run = _runs_inside(lon, lon0, lon1, 2 * dlon)
            if run is not None:
                cols = run
                cropped = lon_cut = True
        sy = max(stride, int(np.ceil(rows.size / max(2, max_rows))))
        sx = max(stride, int(np.ceil(cols.size / max(2, max_cols))))
        if not cropped and sx == 1 and sy == 1:
            return False
        rows, cols = rows[::sy], cols[::sx]
        new_lon = lon[cols]
        if lon_cut and cols.size > 1:
            # Keep longitudes increasing across the date line (e.g. 350, 360, 370).
            new_lon = np.asarray(new_lon, float)
            new_lon = new_lon[0] + np.mod(new_lon - new_lon[0], 360.0)
        fields = {"lon": new_lon, "lat": lat[rows]}
        for k, a in arrays.items():
            fields[k] = np.asarray(a)[np.ix_(rows, cols)]
        return fields, {}, lon_cut
    if lon.ndim == 2:
        plan = _curvilinear_plan(d.lon, d.lat, box, max_cols, max_rows, stride)
        if plan is False:
            return False
        r, c, cut_lon, cut_lat, lon_cut = plan
        fields = {"lon": cut_lon, "lat": cut_lat}
        for k, a in arrays.items():
            fields[k] = np.asarray(a)[np.ix_(r, c)]
        return fields, {}, lon_cut
    # Unstructured: the points inside, then every k-th if there are still too many.
    return _cut_points(lon, lat, arrays, box, max_cols, max_rows, stride)


#: The last cuts of curvilinear grids (_curvilinear_plan), by the coordinate
#: arrays themselves (each step's are the same cached arrays, layer_data
#: _coordinates; held here, so their ids can't be reused) and the view.
_PLANS: "OrderedDict[tuple, Any]" = OrderedDict()
_PLANS_KEEP = 6
_plans_lock = threading.Lock()


def _curvilinear_plan(lon, lat, box, max_cols: int, max_rows: int, stride: int):
    """(rows, columns, cut lon, cut lat, longitudes cut) for a curvilinear
    grid in a view, or False when nothing needs cutting. Finding the rows and
    columns in view means testing every point of the grid (8 million on a
    2.5 km Arctic grid): done once per grid and view, not on every step."""
    key = (id(lon), id(lat), None if box is None else tuple(round(v, 1) for v in box),
           int(max_cols), int(max_rows), int(stride))
    with _plans_lock:
        hit = _PLANS.get(key)
        if hit is not None and hit[0] is lon and hit[1] is lat:
            _PLANS.move_to_end(key)
            return hit[2]
    plan = _curvilinear_cut(np.asarray(lon), np.asarray(lat), box, max_cols, max_rows, stride)
    with _plans_lock:
        _PLANS[key] = (lon, lat, plan)
        while len(_PLANS) > _PLANS_KEEP:
            _PLANS.popitem(last=False)
    return plan


def _curvilinear_cut(lon, lat, box, max_cols: int, max_rows: int, stride: int):
    """See _curvilinear_plan: the bounding block of rows and columns with a
    point inside the view (a margin round it), thinned to the screen."""
    cropped = lon_cut = False
    r = np.arange(lon.shape[0])
    c = np.arange(lon.shape[1])
    if box is not None:
        lon0, lon1, lat0, lat1 = box
        m = 3.0
        with np.errstate(invalid="ignore"):
            ok = (lat >= lat0 - m) & (lat <= lat1 + m)
            if (lon1 - lon0) + 2 * m < 359.0:
                ok &= np.mod(lon - (lon0 - m), 360.0) <= (lon1 - lon0) + 2 * m
        rr = np.flatnonzero(ok.any(axis=1))
        cc = np.flatnonzero(ok.any(axis=0))
        if rr.size >= 2 and cc.size >= 2:
            if rr.size < r.size:
                r = np.arange(rr.min(), rr.max() + 1)
                cropped = True
            # Columns only when they form one block (not split by the grid's seam).
            if cc.size < c.size and cc.max() - cc.min() + 1 == cc.size:
                c = np.arange(cc.min(), cc.max() + 1)
                cropped = lon_cut = True
    sy = max(stride, int(np.ceil(r.size / max(2, max_rows))))
    sx = max(stride, int(np.ceil(c.size / max(2, max_cols))))
    if not cropped and sx == 1 and sy == 1:
        return False
    r, c = r[::sy], c[::sx]
    cut_lon, cut_lat = lon[np.ix_(r, c)], lat[np.ix_(r, c)]
    cut_lon.setflags(write=False)
    cut_lat.setflags(write=False)
    return r, c, cut_lon, cut_lat, lon_cut


#: Points of an unstructured mesh this close to a pole are never thinned out.
POLAR_KEEP_LAT = 80.0


def _cut_points(lon, lat, arrays, box, max_cols: int, max_rows: int, stride: int):
    """An unstructured mesh's points in view, then every k-th if too many."""
    cropped = lon_cut = False
    keep = np.arange(lon.size)
    if box is not None:
        lon0, lon1, lat0, lat1 = box
        m = 5.0
        with np.errstate(invalid="ignore"):
            ok = (lat >= lat0 - m) & (lat <= lat1 + m)
            around = (lon1 - lon0) + 2 * m >= 359.0
            if not around:
                ok &= np.mod(lon - (lon0 - m), 360.0) <= (lon1 - lon0) + 2 * m
        if 8 <= ok.sum() < 0.95 * lon.size:
            keep = np.flatnonzero(ok)
            cropped = True
            lon_cut = not around
    k = max(stride, int(np.ceil(keep.size / max(16, 2 * max_cols * max_rows))))
    if "corner_lon" in arrays:
        k = 1                                   # (cells: cropped only)
    if not cropped and k == 1:
        return False
    if k > 1:
        # Every k-th point, but all of them round a pole: thinned there, a
        # mesh's points (in the file's order) can leave whole rows out, and
        # the triangles round the pole then open in wedges (they did, below
        # a zoom of about 4 on a polar view). They are few, so all are kept.
        polar = keep[np.abs(lat[keep]) >= POLAR_KEEP_LAT]
        keep = np.union1d(keep[::k], polar)
    fields = {"lon": lon[keep], "lat": lat[keep]}
    for key, a in arrays.items():
        fields[key] = np.asarray(a)[keep]
    if "corner_lon" in fields:
        fields["corners"] = (fields.pop("corner_lon"), fields.pop("corner_lat"))
    return fields, {}, lon_cut


def view_box(state: Dict[str, Any], crs) -> Optional[Tuple[float, float, float, float]]:
    """The lon/lat box a view shows (Projection Studio's view_lonlat_box), or
    None when it is the whole globe."""
    pj, cg = mb.load()
    if getattr(cg, "is_cut", None) is not None and cg.is_cut(state):
        lon0, lon1, lat0, lat1 = cg.lonlat_box(state, crs)    # (the wedge's own box)
        pad = 2.0
        return (lon0 - pad, lon1 + pad, max(-90.0, lat0 - pad), min(90.0, lat1 + pad))
    if pj.is_default_view(state["zoom"], state["ox"], state["oy"]):
        return None
    try:
        box = pj.view_lonlat_box(crs, state["zoom"], state["ox"], state["oy"])
    except Exception:                          # noqa: BLE001 - then draw everything
        return None
    lon0, lon1, lat0, lat1 = box
    if lon1 - lon0 >= 359.0 and lat1 - lat0 >= 179.0:
        return None
    return box


# ---------------------------------------------------------------------------
# When Cartopy can't project the contours
# ---------------------------------------------------------------------------
def _is_proj_error(exc: BaseException) -> bool:
    """pyproj's ProjError (e.g. "transform error: Invalid coordinate"), which
    Cartopy lets through when PROJ words an out-of-range point in a way it
    doesn't expect."""
    return type(exc).__name__ == "ProjError" or "transform error" in str(exc)


def _masked_grid(ax, tr, lon, lat, f):
    """A regular grid in the map's own coordinates, as (X, Y, F): the points
    that are off the map (no finite position) masked, and the cells across
    the map's seam masked too. A last resort, when Cartopy can't project the
    contour lines themselves: the field ends one cell short of the map's
    edge there, rather than not being drawn at all. None when it can't help."""
    crs = getattr(ax, "projection", None)
    if crs is None or tr is None or np.ndim(lon) != 1 or np.ndim(lat) != 1:
        return None
    f = np.ma.masked_invalid(np.ma.asarray(f, dtype=float))
    if f.shape != (np.size(lat), np.size(lon)):
        return None
    lat = np.clip(np.asarray(lat, dtype=float), -90.0, 90.0)
    LON, LAT = np.meshgrid(np.asarray(lon, dtype=float), lat)
    with np.errstate(all="ignore"):
        pts = crs.transform_points(tr, LON, LAT)
    X, Y = np.array(pts[..., 0], dtype=float), np.array(pts[..., 1], dtype=float)
    bad = ~(np.isfinite(X) & np.isfinite(Y))
    try:
        xspan = abs(float(crs.x_limits[1] - crs.x_limits[0]))
    except (AttributeError, TypeError, ValueError):
        xspan = np.inf
    if X.shape[1] > 1 and np.isfinite(xspan):
        with np.errstate(invalid="ignore"):
            jump = np.abs(np.diff(X, axis=1)) > 0.5 * xspan
        bad[:, 1:] |= jump
        bad[:, :-1] |= jump
    if bad.all():
        return None
    X[bad] = np.nanmean(np.where(bad, np.nan, X))
    Y[bad] = np.nanmean(np.where(bad, np.nan, Y))
    mask = np.ma.getmaskarray(f) | bad
    return X, Y, np.ma.array(f.filled(np.nan) if np.ma.isMaskedArray(f) else f, mask=mask)


def drop_new_collections(ax, before) -> None:
    """Take away what a failed drawing call left on `ax` (collections not in
    `before`)."""
    for c in list(getattr(ax, "collections", [])):
        if c not in before:
            try:
                c.remove()
            except (ValueError, NotImplementedError):
                pass


def contour_on_map(ax, tr, method: str, lon, lat, f, **kw):
    """ax.contour / ax.contourf (method) of a regular grid through Cartopy;
    when PROJ refuses one of the points Cartopy projects (pyproj ProjError,
    seen with newer PROJ and Cartopy), the half-drawn result is taken away
    and the field is contoured on the map's own coordinates instead
    (_masked_grid). Off a map (tr None): plain matplotlib.

    Borrowed: Cartopy's own transform_first idea, contouring on projected
    points (https://scitools.org.uk/cartopy/docs/latest/reference/generated/cartopy.mpl.geoaxes.GeoAxes.html#cartopy.mpl.geoaxes.GeoAxes.contourf).
    """
    if tr is None:
        return getattr(ax, method)(lon, lat, f, **kw)
    before = list(getattr(ax, "collections", []))
    try:
        return getattr(ax, method)(lon, lat, f, transform=tr, **kw)
    except Exception as exc:                   # noqa: BLE001 - only PROJ's refusal is handled
        if not _is_proj_error(exc):
            raise
        drop_new_collections(ax, before)
        grid = _masked_grid(ax, tr, lon, lat, f)
        if grid is None:
            raise
        return getattr(_Axes, method)(ax, *grid, **kw)
