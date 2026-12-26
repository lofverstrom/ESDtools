"""
cells.py

An unstructured mesh's cells drawn as themselves: each cell the polygon of
its corners (core/grid_file.py), filled with its value, as a gridded layer
on a regular or curvilinear grid is. Without corners the cells are
triangles between their centres (grids._triangles), which hides the mesh's
real shape (a cubed sphere's quadrilaterals, MPAS's hexagons).

How a cell becomes a polygon on the map:
  * its sides follow great circles: a side longer than STEP_DEG gets points
    along it (enough for the map to bend it, as Cartopy would);
  * its longitudes are made continuous (no jump of 360° between corners);
  * a cell round a pole (its corners go all the way round) is closed over
    the pole;
  * a cell across the map's seam (the meridian opposite the middle one) is
    cut there into two, one each side, so neither stretches across the map;
    only on maps that have such a seam: a globe or a polar map
    (orthographic, stereographic, azimuthal ...) has none, and a cut there
    showed as a line from the pole along that meridian;
  * corners the map can't show (behind an orthographic globe) are left
    out of their cell (the cell kept while three or more are in front).
All are projected at once (Cartopy's transform_points) and drawn as one
PolyCollection. The polygons are kept per grid and map (grids.remembered):
stepping through time only changes the colors.

Speed (a large mesh: MPAS's 650 000 cells, a cubed sphere's 780 000): the
polygons are one array (cells, corners, x/y), not a Python list of them.
A cell that needed fewer points (or more: cut at the seam, closed over a
pole) has its last point repeated up to the longest, which draws the same
shape; matplotlib then takes the array as it is (its quick way for polygons
all of one length). And when the cells in view are smaller than a few
pixels each, they are drawn without edges or smoothing (_Cells): each pixel
then shows one cell's color, as a gridded layer's do, instead of a blend
lightened by the gaps between them; and it draws in half the time.

Borrowed: matplotlib's PolyCollection
(https://matplotlib.org/stable/api/collections_api.html); the
Sutherland-Hodgman polygon clipping (Sutherland & Hodgman 1974) for the cut
at the seam, against one line.
"""
from __future__ import annotations

import hashlib
from typing import List, Optional, Tuple

import numpy as np

from esdtools.core.geo import xyz as _unit

#: The longest side drawn straight, in degrees along the great circle.
STEP_DEG = 2.0
#: At most this many pieces per side (a coarse mesh's big cells).
MAX_PIECES = 12
#: How many cells the longest side is looked for in (spread over the mesh):
#: enough to know whether sides need points along them, quick on a big mesh.
SIDE_SAMPLE = 20_000
#: Cells in view at most this small (pixels each, on average): drawn plain.
TINY_PX = 4.0


def densify(lon: np.ndarray, lat: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Points along each side of each cell, on the great circle: (n, k*m)."""
    n, k = lon.shape
    # The sides' lengths, of some cells spread over the mesh (a big mesh's
    # sides are short: then nothing more is worked out).
    some = np.unique(np.linspace(0, n - 1, min(n, SIDE_SAMPLE)).astype(np.int64)) if n else []
    a = _unit(lon[some], lat[some])
    b = np.roll(a, -1, axis=1)
    ang = np.rad2deg(np.arccos(np.clip((a * b).sum(-1), -1.0, 1.0)))
    finite = ang[np.isfinite(ang)]
    longest = float(np.percentile(finite, 99)) if finite.size else 0.0
    m = int(min(MAX_PIECES, max(1, np.ceil(longest / STEP_DEG))))
    if m == 1:
        return lon, lat
    a = _unit(lon, lat)
    b = np.roll(a, -1, axis=1)
    t = np.linspace(0.0, 1.0, m, endpoint=False)[None, None, :, None]
    pts = a[:, :, None, :] + (b - a)[:, :, None, :] * t          # (n, k, m, 3)
    pts = pts.reshape(n, k * m, 3)
    r = np.linalg.norm(pts, axis=-1)
    r[r == 0] = 1.0
    pts = pts / r[..., None]
    out_lon = np.rad2deg(np.arctan2(pts[..., 1], pts[..., 0]))
    out_lat = np.rad2deg(np.arcsin(np.clip(pts[..., 2], -1.0, 1.0)))
    return out_lon, out_lat


def _continuous(lon: np.ndarray) -> np.ndarray:
    """Each cell's longitudes without jumps of 360° (from its first)."""
    d = np.diff(lon, axis=1)
    d = (d + 180.0) % 360.0 - 180.0
    return np.concatenate([lon[:, :1], lon[:, :1] + np.cumsum(d, axis=1)], axis=1)


def _clip(poly: np.ndarray, keep_below: bool, line: float) -> np.ndarray:
    """The part of polygon `poly` (m, 2: u, lat) with u <= line (or >=)."""
    out = []
    m = len(poly)
    for i in range(m):
        p, q = poly[i], poly[(i + 1) % m]
        pin = p[0] <= line if keep_below else p[0] >= line
        qin = q[0] <= line if keep_below else q[0] >= line
        if pin:
            out.append(p)
        if pin != qin and q[0] != p[0]:
            t = (line - p[0]) / (q[0] - p[0])
            out.append(p + (q - p) * t)
    return np.asarray(out) if len(out) >= 3 else np.zeros((0, 2))


#: Maps whose edge isn't a meridian (a globe, a polar or azimuthal map): no
#: seam to cut the cells at; each cell is projected corner by corner.
SEAMLESS = ("Orthographic", "NearsidePerspective", "Geostationary", "Stereographic",
            "NorthPolarStereo", "SouthPolarStereo", "LambertAzimuthalEqualArea",
            "AzimuthalEquidistant", "Gnomonic")


def has_seam(projection) -> bool:
    """Whether the map is cut along a meridian (the one opposite its middle)."""
    return type(projection).__name__ not in SEAMLESS


def _pack(dense: np.ndarray, extra: List[np.ndarray]) -> np.ndarray:
    """One (polygons, points, 2) array: the cells all of one length
    (`dense`) and the others (`extra`), each padded with its last point."""
    k = dense.shape[1] if dense.ndim == 3 and len(dense) else 0
    m = max([k] + [len(p) for p in extra])
    if m == 0:
        return np.zeros((0, 0, 2))
    out = np.empty((len(dense) + len(extra), m, 2), dtype=float)
    if len(dense):
        out[:len(dense), :k] = dense
        out[:len(dense), k:] = dense[:, -1:, :]
    for j, poly in enumerate(extra, start=len(dense)):
        n = len(poly)
        out[j, :n] = poly
        out[j, n:] = poly[-1]
    return out


def _seamless(projection, lon, lat) -> Tuple[np.ndarray, np.ndarray]:
    """Every cell projected as its corners are, on a map with no seam: a
    cell round a pole or across the meridian opposite the middle needs no
    cutting there (the pole is one point, every meridian goes on)."""
    import cartopy.crs as ccrs
    n, k = lon.shape
    pts = projection.transform_points(ccrs.PlateCarree(), lon.ravel(), lat.ravel())[:, :2]
    pts = pts.reshape(n, k, 2)
    good = np.isfinite(pts).all(axis=2)
    ok = good.all(axis=1)
    extra: List[np.ndarray] = []
    owner: List[int] = []
    # Partly behind the globe: the part in front (see the module).
    for i in np.flatnonzero(~ok & (good.sum(axis=1) >= 3)):
        extra.append(pts[i][good[i]])
        owner.append(int(i))
    return _pack(pts[ok], extra), np.concatenate(
        [np.flatnonzero(ok), np.asarray(owner, dtype=np.int64)]).astype(np.int64)


def polygons(projection, lon_c: np.ndarray, lat_c: np.ndarray, center: float = 0.0
             ) -> Tuple[np.ndarray, np.ndarray]:
    """(polygons in the map's coordinates, as one array (polygons, points,
    2), the cell each is of): see the module. A cell cut at the seam gives
    two."""
    import cartopy.crs as ccrs
    lon, lat = densify(np.asarray(lon_c, float), np.asarray(lat_c, float))
    if not has_seam(projection):
        return _seamless(projection, lon, lat)
    # A corner on a pole has no longitude of its own: such cells are made
    # one by one (_with_pole), the pole a stretch of the map's top or bottom.
    touch = (np.abs(lat) > 90.0 - 1e-6).any(axis=1)
    lon_raw = lon
    lon = _continuous(lon)
    n, k = lon.shape
    # Relative to the map's middle: u in about -180..180 for a cell near it.
    first = (lon[:, :1] - center + 180.0) % 360.0 - 180.0
    u = first + (lon - lon[:, :1])
    span = u.max(axis=1) - u.min(axis=1)
    polar = ~touch & (span > 300.0)                        # round a pole
    # (a corner on the seam itself counts as across it: either side may take it)
    seam = ~polar & ~touch & ((u.max(axis=1) > 180.0 - 1e-7) | (u.min(axis=1) < -180.0 + 1e-7))
    plain = ~polar & ~seam & ~touch
    geo = ccrs.PlateCarree()
    dense = np.zeros((0, k, 2))
    dense_owner = np.zeros(0, dtype=np.int64)
    out: List[np.ndarray] = []                 # (the others, of their own lengths)
    owner: List[int] = []
    # The ordinary cells, all at once.
    idx = np.flatnonzero(plain)
    if idx.size:
        uu, la = u[idx], lat[idx]
        pts = projection.transform_points(geo, (uu + center).ravel(), la.ravel())[:, :2]
        pts = pts.reshape(idx.size, k, 2)
        good = np.isfinite(pts).all(axis=2)
        ok = good.all(axis=1)
        dense, dense_owner = pts[ok], idx[ok]
        # Partly behind the globe (an orthographic map's edge): the part in
        # front, when there is enough of it, so the edge isn't ragged.
        for j in np.flatnonzero(~ok & (good.sum(axis=1) >= 3)):
            out.append(pts[j][good[j]])
            owner.append(idx[j])
    # Round a pole: the corners in order of longitude, closed over the pole.
    for i in np.flatnonzero(polar):
        uu = (u[i] + 180.0) % 360.0 - 180.0
        order = np.argsort(uu)
        uu, la = uu[order], lat[i][order]
        pole = 90.0 if np.nanmean(la) > 0 else -90.0
        # Where its outline meets the seam (between its last and first corner).
        gap = uu[0] + 360.0 - uu[-1]
        t = (180.0 - uu[-1]) / gap if gap > 0 else 0.5
        la_e = la[-1] + (la[0] - la[-1]) * t
        e = 1e-6
        part = np.column_stack([np.concatenate([uu, [180 - e, 180 - e, -180 + e, -180 + e]]),
                                np.concatenate([la, [la_e, pole, pole, la_e]])])
        pts = projection.transform_points(geo, part[:, 0] + center, part[:, 1])[:, :2]
        if np.isfinite(pts).all():
            out.append(pts)
            owner.append(i)
    # Across the seam (or touching a pole): cut there, a piece each side.
    polys = {int(i): np.column_stack([u[i], lat[i]]) for i in np.flatnonzero(seam)}
    for i in np.flatnonzero(touch):
        poly = _with_pole(lon_raw[i], lat[i], center)
        if poly is not None:
            polys[int(i)] = poly
    for i, poly in polys.items():
        if poly[:, 0].max() <= 180.0 - 1e-7 and poly[:, 0].min() >= -180.0 + 1e-7:
            pts = projection.transform_points(geo, poly[:, 0] + center, poly[:, 1])[:, :2]
            if np.isfinite(pts).all():
                out.append(pts)
                owner.append(i)
            continue
        shift = -360.0 if poly[:, 0].max() > 180.0 - 1e-7 else 360.0
        line = 180.0 if shift < 0 else -180.0
        e = 1e-6
        here = _clip(poly, shift < 0, line - e if shift < 0 else line + e)
        there = _clip(poly + [shift, 0.0], shift > 0, -line + e if shift < 0 else -line - e)
        for part in (here, there):
            if len(part):
                pts = projection.transform_points(geo, part[:, 0] + center, part[:, 1])[:, :2]
                if np.isfinite(pts).all():
                    out.append(pts)
                    owner.append(i)
    return _pack(dense, out), np.concatenate(
        [dense_owner, np.asarray(owner, dtype=np.int64)]).astype(np.int64)


def _with_pole(lon: np.ndarray, lat: np.ndarray, center: float) -> Optional[np.ndarray]:
    """A cell with a corner on a pole as (u, lat) points (u: longitude from
    the map's middle, continuous): the pole twice, at its neighbours'
    longitudes, so its sides run up their meridians and along the map's
    top (or bottom) between them."""
    on = np.abs(lat) > 90.0 - 1e-6
    m = len(lon)
    pts = []
    for j in range(m):
        if not on[j]:
            pts.append((lon[j], lat[j]))
            continue
        before, after = lon[(j - 1) % m], lon[(j + 1) % m]
        if not on[(j - 1) % m]:
            pts.append((before, lat[j]))
        if not on[(j + 1) % m]:
            pts.append((after, lat[j]))
    if len(pts) < 3:
        return None
    poly = np.asarray(pts, float)
    # Continuous longitudes (no 360° jumps), from the map's middle.
    d = (np.diff(poly[:, 0]) + 180.0) % 360.0 - 180.0
    u0 = (poly[0, 0] - center + 180.0) % 360.0 - 180.0
    poly[:, 0] = np.concatenate([[u0], u0 + np.cumsum(d)])
    return poly


def _digest(a: np.ndarray) -> str:
    a = np.ascontiguousarray(np.asarray(a, dtype=np.float32))
    return hashlib.blake2b(a.tobytes(), digest_size=16).hexdigest() + str(a.shape)


def projected(ax, corners: Tuple[np.ndarray, np.ndarray]):
    """polygons() on this map, remembered per grid and map."""
    from esdtools.render.grids import _map_center, crs_key, remembered
    crs = ax.projection
    key = ("cells", _digest(corners[0]), _digest(corners[1]), crs_key(crs))
    return remembered(key, lambda: polygons(crs, corners[0], corners[1], _map_center(crs)))


def has_corners(d) -> bool:
    c = getattr(d, "corners", None)
    return c is not None and np.shape(c[0])[0] == np.size(d.lon) and d.z is not None \
        and np.size(d.z) == np.size(d.lon)


def draw(ax, d, cmap, norm, alpha: float, z: float, every: bool = False):
    """The layer's cells, each its polygon in its value's color (cells with
    no value left out, unless `every`: then empty). The PolyCollection, or
    None."""
    polys, owner = projected(ax, d.corners)
    if not len(polys):
        return None
    values = np.ma.filled(np.ma.asarray(np.asarray(d.z, float).ravel()), np.nan)[owner]
    keep = np.isfinite(values)
    shown = polys[keep]                        # (one array: matplotlib's quick way)
    coll = _cells_class()(shown, array=np.ma.masked_invalid(values[keep]), cmap=cmap,
                          norm=norm, alpha=alpha, zorder=z,
                          # (the fill's own color round each: no hairline gaps)
                          edgecolors="face", linewidths=0.15)
    _add(ax, coll, shown)
    return coll


_CELLS = None


def _cells_class():
    """A PolyCollection that, each time it is drawn, looks how big the cells
    in view are: smaller than TINY_PX pixels each, they are drawn without
    edges or smoothing (see the module)."""
    global _CELLS
    if _CELLS is not None:
        return _CELLS
    from matplotlib.collections import PolyCollection

    class _Cells(PolyCollection):
        def __init__(self, verts, **kwargs):
            super().__init__(verts, **kwargs)
            v = np.asarray(verts)
            self._first = v[:, 0, :] if v.ndim == 3 and len(v) else np.zeros((0, 2))
            self._plain = None

        def _tiny(self) -> bool:
            ax = self.axes
            if ax is None or not len(self._first):
                return False
            (x0, x1), (y0, y1) = sorted(ax.get_xlim()), sorted(ax.get_ylim())
            x, y = self._first[:, 0], self._first[:, 1]
            seen = int(np.count_nonzero((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)))
            pixels = float(ax.bbox.width * ax.bbox.height)
            return seen > 0 and pixels / seen < TINY_PX

        def draw(self, renderer):
            try:
                plain = self._tiny()
            except Exception:                  # noqa: BLE001 - drawn as it was made
                plain = False
            if plain != self._plain:
                self._plain = plain
                if plain:
                    self._kept = ("face" if getattr(self, "_edge_is_face", False)
                                  else self.get_edgecolor(), self.get_linewidth(),
                                  self.get_antialiased())
                    self.set_edgecolor("none")
                    self.set_linewidth(0.0)
                    self.set_antialiased(False)
                elif getattr(self, "_kept", None) is not None:
                    edge, width, smooth = self._kept
                    self.set_edgecolor(edge)
                    self.set_linewidth(width)
                    self.set_antialiased(smooth)
            super().draw(renderer)

        def set_edgecolor(self, c):
            self._edge_is_face = isinstance(c, str) and c == "face"
            super().set_edgecolor(c)

    _CELLS = _Cells
    return _CELLS


def _add(ax, coll, verts: np.ndarray) -> None:
    """The collection on the map, its extent taken from the points' box
    (matplotlib's own way goes through every polygon: a second on a big mesh)."""
    ax.add_collection(coll, autolim=False)
    xy = verts.reshape(-1, 2) if verts.size else verts
    if not len(xy):
        return
    lo, hi = np.nanmin(xy, axis=0), np.nanmax(xy, axis=0)
    if np.isfinite(lo).all() and np.isfinite(hi).all():
        ax.update_datalim([lo, hi])
        ask = getattr(ax, "_request_autoscale_view", None)
        (ask or ax.autoscale_view)()


def draw_edges(ax, d, color: str, width: float, z: float, every: bool = False):
    """Each cell's outline (Grid cells › With edges, Edges only)."""
    from matplotlib.collections import PolyCollection
    polys, owner = projected(ax, d.corners)
    if not len(polys):
        return None
    if not every and d.z is not None:
        values = np.ma.filled(np.ma.asarray(np.asarray(d.z, float).ravel()), np.nan)[owner]
        polys = polys[np.isfinite(values)]
    coll = PolyCollection(polys, facecolors="none", edgecolors=color, linewidths=width,
                          zorder=z)
    _add(ax, coll, polys)
    return coll
