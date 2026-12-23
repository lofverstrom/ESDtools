"""
outline.py

A line along a gridded or filled contour layer's outer edge: between the
parts that have data and those that don't, not round every cell. With a model's land-sea mask
shown as land only (sea hidden), it is the model's own coastline, which
need not follow Natural Earth's. No Qt.

    outline_corners(lon, lat)           the corners of the cells, from their centres
                                        (not named cell_corners: exported scripts
                                        also carry core/mesh.py's, which differs)
    edge_segments(lon, lat, z, cyclic)  the cell sides between data and no data
                                        (centers=True: a filled contour's quads)
    draw_outline(ax, lon, lat, z, ...)  those sides drawn on a map (or a Section's axes)
    cell_segments(lon, lat, z, cyclic)  every side of every cell with data (the grid)
    draw_cells(ax, lon, lat, z, ...)    those drawn on a map: the grid's cells outlined

How: a cell "has data" when its value is a number (not NaN: missing, or
hidden by the Pre-process page's rules). Each pair of neighbouring cells
where one has data and the other hasn't shares a side; those sides, taken
from the cells' corners, make the outline. The corners of a regular grid are
halfway between the centres (and half a step beyond the first and last); on
a curvilinear grid each inner corner is the mean of the four centres round
it, the outer ones extrapolated, as matplotlib's pcolormesh(shading="auto")
places a grid's cells around their centres
(https://matplotlib.org/stable/gallery/images_contours_and_fields/pcolormesh_grids.html).
The sides are drawn as one matplotlib LineCollection
(https://matplotlib.org/stable/api/collections_api.html#matplotlib.collections.LineCollection)
in the map's coordinates, longitudes first brought to -180..180 (Plate
Carree's own range; past it, a point can't be moved to another projection).
A side that would cross the map's seam (very long once projected) is left
out, as Plot Studio's triangle meshes leave out their long edges; so is
a side from a corner extrapolated past a pole (a grid ending near a pole),
which would run to the pole.

A filled contour layer (contourf) fills the quadrilaterals between four
neighbouring grid points only when all four have data: a masked point takes
out the quads round it (matplotlib's contour generator, contourpy, works on
that quad grid: https://contourpy.readthedocs.io/en/stable/). Its outline
(centers=True) is the sides between those quads, through the grid points
themselves rather than between them.

The functions use numpy (and Cartopy for the map) only: exported scripts
carry a copy of them (export/export_code.py, export/simple_code.py).
"""
from __future__ import annotations

import numpy as np


def outline_corners(lon, lat):
    """(lon, lat) of the cells' corners, each (ny + 1, nx + 1), for cells
    centred at lon, lat (1-D: a regular grid; 2-D: a curvilinear one)."""
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    if lon.ndim == 1 and lat.ndim == 1:
        def edges(c):
            if c.size < 2:
                return np.array([c[0] - 0.5, c[0] + 0.5])
            mid = (c[:-1] + c[1:]) / 2.0
            return np.concatenate([[c[0] - (mid[0] - c[0])], mid, [c[-1] + (c[-1] - mid[-1])]])
        lon_c, lat_c = np.meshgrid(edges(lon), edges(lat))
        return lon_c, lat_c
    # Curvilinear: longitudes unwrapped first, so a cell across 180° isn't
    # averaged to 0°.
    lon = np.rad2deg(np.unwrap(np.unwrap(np.deg2rad(lon), axis=1), axis=0))

    def corners(p):
        # Extend by one row/column on each side (straight on), then average
        # each 2 x 2 block of centres.
        q = np.empty((p.shape[0] + 2, p.shape[1] + 2))
        q[1:-1, 1:-1] = p
        q[0, 1:-1] = 2 * p[0] - p[1] if p.shape[0] > 1 else p[0]
        q[-1, 1:-1] = 2 * p[-1] - p[-2] if p.shape[0] > 1 else p[-1]
        q[:, 0] = 2 * q[:, 1] - q[:, 2] if p.shape[1] > 1 else q[:, 1]
        q[:, -1] = 2 * q[:, -2] - q[:, -3] if p.shape[1] > 1 else q[:, -2]
        return (q[:-1, :-1] + q[1:, :-1] + q[:-1, 1:] + q[1:, 1:]) / 4.0
    return corners(lon), corners(lat)


def data_ring(lon, lat, grid: str = "", max_points: int = 1440) -> list:
    """The outer edge of a grid, [[lon, lat], ...] round it once (its
    cells' outer corners: outline_corners), for View › Shape › As the data:
    the map cut to the data (maps/codegen.wedge_lines). Longitudes made
    continuous along the edge (no jump of 360°). [] for a grid that covers
    the whole globe, for an unstructured mesh, or too few points."""
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    if grid == "unstructured" or lon.size < 4 or lat.size < 2:
        return []
    if lon.ndim == 1 and lat.ndim == 1:
        if np.ptp(lon[np.isfinite(lon)]) >= 355.0 and np.ptp(lat[np.isfinite(lat)]) >= 170.0:
            return []
    elif lon.ndim != 2 or lon.shape != lat.shape:
        return []
    lon_c, lat_c = outline_corners(lon, lat)
    lat_c = np.clip(lat_c, -90.0, 90.0)
    ny, nx = lon_c.shape
    rows = [(np.zeros(nx, int), np.arange(nx)),                       # bottom, left to right
            (np.arange(1, ny), np.full(ny - 1, nx - 1)),             # right, up
            (np.full(nx - 1, ny - 1), np.arange(nx - 2, -1, -1)),    # top, right to left
            (np.arange(ny - 2, 0, -1), np.zeros(ny - 2, int))]       # left, down
    jj = np.concatenate([r[0] for r in rows])
    ii = np.concatenate([r[1] for r in rows])
    elon, elat = lon_c[jj, ii], lat_c[jj, ii]
    keep = np.isfinite(elon) & np.isfinite(elat)
    elon, elat = elon[keep], elat[keep]
    if elon.size < 3:
        return []
    elon = np.rad2deg(np.unwrap(np.deg2rad(elon)))
    if elon.size > max_points:
        pick = np.linspace(0, elon.size - 1, max_points).round().astype(int)
        elon, elat = elon[pick], elat[pick]
    return [[round(float(a), 4), round(float(b), 4)] for a, b in zip(elon, elat, strict=True)]


def edge_segments(lon, lat, z, cyclic=False, centers=False, geographic=True):
    """The sides between the parts with data and those without, as an
    (n, 2, 2) array of [[lon0, lat0], [lon1, lat1]]. `cyclic`: the grid goes
    round the Earth, so its last column touches its first.

    `centers` False (a gridded layer): the cells round each grid point, as
    pcolormesh draws them. True (a filled contour layer): what contourf
    fills between the grid points (a quad with data at all four corners, a
    triangle with three: _filled_edges), so the line follows the filled
    area's edge, through the grid points and across the cut corners.
    `geographic` False: a Section's or Hovmöller's axes (depths, times), not
    longitudes and latitudes, so no side is left out as past a pole."""
    z = np.ma.filled(np.ma.asarray(z, dtype=float), np.nan)
    has = np.isfinite(z)
    if has.ndim != 2:
        return np.zeros((0, 2, 2))
    if centers:
        segs = _filled_edges(lon, lat, has, cyclic)
        return _plausible(segs) if geographic else segs
    else:
        lon_c, lat_c = outline_corners(lon, lat)
    out = []
    # Between left and right neighbours: the side at corner column i + 1.
    j, i = np.nonzero(has[:, :-1] != has[:, 1:])
    out.append(np.stack([np.stack([lon_c[j, i + 1], lat_c[j, i + 1]], -1),
                         np.stack([lon_c[j + 1, i + 1], lat_c[j + 1, i + 1]], -1)], 1))
    # Between lower and upper neighbours: the side at corner row j + 1.
    j, i = np.nonzero(has[:-1, :] != has[1:, :])
    out.append(np.stack([np.stack([lon_c[j + 1, i], lat_c[j + 1, i]], -1),
                         np.stack([lon_c[j + 1, i + 1], lat_c[j + 1, i + 1]], -1)], 1))
    if cyclic:
        # The last column against the first: the side at the last corner column.
        j = np.nonzero(has[:, -1] != has[:, 0])[0]
        n = has.shape[1]
        out.append(np.stack([np.stack([lon_c[j, n], lat_c[j, n]], -1),
                             np.stack([lon_c[j + 1, n], lat_c[j + 1, n]], -1)], 1))
    segs = np.concatenate(out) if out else np.zeros((0, 2, 2))
    return _plausible(segs) if geographic else segs


def _quads(lon, lat, has, cyclic):
    """For a filled contour layer: the grid points as the corners, and which
    quadrilaterals between them have data at all four (see edge_segments).
    A grid round the Earth gets its first column again at the end (as the
    filled layer is drawn, with a cyclic point), so the quads across the
    seam count too; then there is no seam left to close."""
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    if lon.ndim == 1 and lat.ndim == 1:
        lon, lat = np.meshgrid(lon, lat)
    if cyclic:
        step = 360.0 if np.nanmax(lon[:, 0]) < np.nanmax(lon[:, -1]) else -360.0
        lon = np.concatenate([lon, lon[:, :1] + step], axis=1)
        lat = np.concatenate([lat, lat[:, :1]], axis=1)
        has = np.concatenate([has, has[:, :1]], axis=1)
    quad = has[:-1, :-1] & has[1:, :-1] & has[:-1, 1:] & has[1:, 1:]
    return lon, lat, quad, False


def _filled_edges(lon, lat, has, cyclic):
    """A filled contour layer's outline: the edge of what contourf fills.
    matplotlib fills a quadrilateral between four grid points that all have
    data, and, with one of them missing, the triangle of the other three
    (its default corner_mask: rcParams["contour.corner_mask"], contourpy's
    corner masking: https://contourpy.readthedocs.io/en/stable/user_guide/
    calculate/masked_data.html). The outline is every side that belongs to
    one filled piece only: the quads' and triangles' outer sides, the
    triangles' diagonals across the missing corner included."""
    lon_c, lat_c, _quad, _cyc = _quads(lon, lat, has, cyclic)
    if cyclic:
        has = np.concatenate([has, has[:, :1]], axis=1)
    ny, nx = has.shape
    if ny < 2 or nx < 2:
        return np.zeros((0, 2, 2))
    jj, ii = np.meshgrid(np.arange(ny - 1), np.arange(nx - 1), indexing="ij")
    a = jj * nx + ii                     # (j, i), (j, i+1), (j+1, i+1), (j+1, i)
    b, c, d = a + 1, a + nx + 1, a + nx
    ha, hb = has[:-1, :-1], has[:-1, 1:]
    hc, hd = has[1:, 1:], has[1:, :-1]
    count = ha.astype(int) + hb + hc + hd
    full = count == 4
    three = count == 3
    pieces = [
        # every side of a full quad
        (full, ((a, b), (b, c), (c, d), (d, a))),
        # a triangle where one corner is missing: its three sides
        (three & ~ha, ((b, c), (c, d), (d, b))),
        (three & ~hb, ((c, d), (d, a), (a, c))),
        (three & ~hc, ((a, b), (d, a), (b, d))),
        (three & ~hd, ((a, b), (b, c), (c, a))),
    ]
    edges = [np.stack([p[m], q[m]], -1) for m, sides in pieces for p, q in sides if m.any()]
    if not edges:
        return np.zeros((0, 2, 2))
    edges = np.concatenate(edges)
    if cyclic:
        # Round the Earth: the added last column is the first one again, so a
        # side along the seam is shared by the pieces on either side of it.
        col = edges % nx
        edges = np.where(col == nx - 1, edges - (nx - 1), edges)
    edges = np.sort(edges, axis=1)
    uniq, n = np.unique(edges, axis=0, return_counts=True)
    outer = uniq[n == 1]                  # a side of one piece only ...
    # ... but not along the grid's own border (where the data simply ends):
    # only between data and no data, as a gridded layer's outline.
    r, q = outer // nx, outer % nx
    border = (r[:, 0] == r[:, 1]) & ((r[:, 0] == 0) | (r[:, 0] == ny - 1))
    if not cyclic:
        border |= (q[:, 0] == q[:, 1]) & ((q[:, 0] == 0) | (q[:, 0] == nx - 1))
    outer = outer[~border]
    flat_lon, flat_lat = lon_c.ravel(), lat_c.ravel()
    return np.stack([np.stack([flat_lon[outer[:, 0]], flat_lat[outer[:, 0]]], -1),
                     np.stack([flat_lon[outer[:, 1]], flat_lat[outer[:, 1]]], -1)], 1)


def _plausible(segs):
    """The sides worth drawing. A corner past a pole (|latitude| > 90) is
    one extrapolated beyond the grid's last row, near the pole of a grid
    that ends there (round a displaced pole, say): a side from it would run
    to the pole, so it goes. So does a side much longer than the others
    (more than 8 times the median), a corner gone astray where a grid's
    cells change shape abruptly."""
    if not len(segs):
        return segs
    lat = segs[..., 1]
    ok = (np.abs(lat) <= 90.0 + 1e-9).all(axis=1)
    segs = segs[ok]
    if len(segs) > 4:
        a = np.deg2rad(segs[:, 0])
        b = np.deg2rad(segs[:, 1])
        xyz_a = np.stack([np.cos(a[:, 1]) * np.cos(a[:, 0]), np.cos(a[:, 1]) * np.sin(a[:, 0]),
                          np.sin(a[:, 1])], -1)
        xyz_b = np.stack([np.cos(b[:, 1]) * np.cos(b[:, 0]), np.cos(b[:, 1]) * np.sin(b[:, 0]),
                          np.sin(b[:, 1])], -1)
        length = np.linalg.norm(xyz_a - xyz_b, axis=1)
        typical = np.median(length[length > 0]) if (length > 0).any() else 0.0
        if typical > 0:
            segs = segs[length <= 8.0 * typical]
    return segs


def _xyz(lon, lat):
    lo, la = np.deg2rad(lon), np.deg2rad(lat)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)


def _lonlat(v):
    with np.errstate(invalid="ignore", divide="ignore"):
        v = v / np.linalg.norm(v, axis=-1, keepdims=True)
    lon = np.rad2deg(np.arctan2(v[..., 1], v[..., 0]))
    lat = np.rad2deg(np.arcsin(np.clip(v[..., 2], -1.0, 1.0)))
    return lon, lat


def sphere_corners(lon, lat, cyclic=False):
    """(lon, lat) of a curvilinear grid's cell corners, each (ny + 1, nx + 1),
    each inner corner the mean of the four centres round it taken on the
    sphere (as 3-D unit vectors), so a corner near a pole, or across a
    longitude's jump from 180 to -180 (the line a displaced pole's grid
    carries from its pole to the Earth's), is where it should be. The outer
    corners are extrapolated straight on, except across a grid that goes
    round the Earth (`cyclic`): there the last column meets the first."""
    p = _xyz(np.asarray(lon, float), np.asarray(lat, float))
    ny, nx = p.shape[:2]
    if cyclic and nx > 1:
        left, right = p[:, -1:], p[:, :1]
    elif nx > 1:
        left, right = 2 * p[:, :1] - p[:, 1:2], 2 * p[:, -1:] - p[:, -2:-1]
    else:
        left = right = p
    q = np.concatenate([left, p, right], axis=1)
    top = 2 * q[:1] - q[1:2] if ny > 1 else q[:1]
    bottom = 2 * q[-1:] - q[-2:-1] if ny > 1 else q[-1:]
    q = np.concatenate([top, q, bottom], axis=0)
    c = (q[:-1, :-1] + q[1:, :-1] + q[:-1, 1:] + q[1:, 1:]) / 4.0
    return _lonlat(c)


def cell_segments(lon, lat, z, cyclic=False, every=False):
    """Every side of the cells that have data (both of two neighbours' shared
    side once), as an (n, 2, 2) array of [[lon0, lat0], [lon1, lat1]]: the
    grid itself, drawn as lines. `every`: the cells without data too. A
    curvilinear grid's corners are found on the sphere (sphere_corners)."""
    z = np.ma.filled(np.ma.asarray(z, dtype=float), np.nan)
    if z.ndim != 2:
        return np.zeros((0, 2, 2))
    has = np.ones(z.shape, bool) if every else np.isfinite(z)
    if np.ndim(lon) == 2:
        lon_c, lat_c = sphere_corners(lon, lat, cyclic)
    else:
        lon_c, lat_c = outline_corners(lon, lat)
    ny, nx = has.shape
    out = []
    # Upright sides at corner column c (0..nx): a cell on either side has data.
    left = np.zeros((ny, nx + 1), bool)
    left[:, :nx] |= has
    left[:, 1:] |= has
    if cyclic:
        # (The last column's right side is the first column's left one.)
        left[:, nx] = False
        left[:, 0] |= has[:, -1]
    j, c = np.nonzero(left)
    out.append(np.stack([np.stack([lon_c[j, c], lat_c[j, c]], -1),
                         np.stack([lon_c[j + 1, c], lat_c[j + 1, c]], -1)], 1))
    # Level sides at corner row r (0..ny).
    below = np.zeros((ny + 1, nx), bool)
    below[:ny, :] |= has
    below[1:, :] |= has
    r, i = np.nonzero(below)
    out.append(np.stack([np.stack([lon_c[r, i], lat_c[r, i]], -1),
                         np.stack([lon_c[r, i + 1], lat_c[r, i + 1]], -1)], 1))
    segs = np.concatenate(out) if out else np.zeros((0, 2, 2))
    segs = segs[np.isfinite(segs).all(axis=(1, 2))]
    return _plausible(segs)


#: A cell side longer than this (degrees) is drawn as a curve of several
#: pieces, so a wide cell's sides follow the map (a parallel on a polar map).
CURVE_STEP_DEG = 2.0


def _bent(segs, step=CURVE_STEP_DEG, sphere=False):
    """Each side as a polyline of (k + 1) points, k enough for `step` degrees:
    straight in longitude and latitude (a regular grid's sides are meridians
    and parallels), or along the great circle (`sphere`: a curvilinear
    grid's, which may pass near a pole). Longitudes may run past 180."""
    segs = np.asarray(segs, float).reshape(-1, 2, 2)
    if not len(segs):
        return segs
    a, b = segs[:, 0].copy(), segs[:, 1].copy()
    b[:, 0] = a[:, 0] + (b[:, 0] - a[:, 0] + 180.0) % 360.0 - 180.0   # (the short way)
    if sphere:
        va, vb = _xyz(a[:, 0], a[:, 1]), _xyz(b[:, 0], b[:, 1])
        ang = np.rad2deg(np.arccos(np.clip((va * vb).sum(-1), -1.0, 1.0)))
    else:
        ang = np.hypot(b[:, 0] - a[:, 0], b[:, 1] - a[:, 1])
    ang = ang[np.isfinite(ang)]
    longest = float(np.percentile(ang, 99)) if ang.size else 0.0
    k = int(min(16, max(1, np.ceil(longest / step))))
    if k == 1:
        return np.stack([a, b], 1)
    t = np.linspace(0.0, 1.0, k + 1)[None, :, None]
    if not sphere:
        return a[:, None] + (b - a)[:, None] * t
    # (Normalised linear interpolation in 3-D: along the great circle.)
    lon, lat = _lonlat(va[:, None] + (vb - va)[:, None] * t)
    lon = a[:, None, 0] + (lon - a[:, None, 0] + 180.0) % 360.0 - 180.0
    return np.stack([lon, lat], -1)


def _central_lon(projection) -> float:
    try:
        return float(getattr(projection, "proj4_params", {}).get("lon_0", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _map_lines(projection, lines, geo):
    """Polylines given in longitude and latitude (n, k, 2), in the map's
    coordinates: each cut where it crosses the map's seam (the meridian
    opposite the middle one, of a world map), with a point on each side of
    it, so the cells there close against the map's edge rather than leave a
    gap; a stretch the map can't show (behind the globe) is left out."""
    if not len(lines):
        return []
    n, k = lines.shape[:2]
    lon, lat = lines[..., 0], lines[..., 1]
    wrapped = (lon + 180.0) % 360.0 - 180.0
    pts = projection.transform_points(geo, wrapped.ravel(), lat.ravel())[:, :2].reshape(n, k, 2)
    finite = np.isfinite(pts).all(axis=2)
    c = _central_lon(projection)
    u = (lon - c + 180.0) % 360.0 - 180.0            # (east of the middle, -180..180)
    cross = (np.abs(np.diff(u, axis=1)) > 180.0)      # a step across the seam
    x0, x1 = getattr(projection, "x_limits", (-np.inf, np.inf))
    width = abs(x1 - x0)
    jump = np.hypot(*np.diff(pts, axis=1).transpose(2, 0, 1)) > width / 4 \
        if np.isfinite(width) else np.zeros(cross.shape, bool)
    clean = finite.all(axis=1) & ~cross.any(axis=1) & ~jump.any(axis=1)
    out = list(pts[clean])
    for s in np.nonzero(~clean)[0]:
        part = []
        for i in range(k):
            if finite[s, i]:
                part.append(pts[s, i])
            if i == k - 1:
                break
            if cross[s, i] and finite[s, i] and finite[s, i + 1]:
                # Where it meets the seam: one point just short of it on
                # this side, the next part starts just past it on the other.
                side = 1.0 if u[s, i] > 0 else -1.0
                u1 = u[s, i + 1] + 360.0 * side
                t = (180.0 * side - u[s, i]) / (u1 - u[s, i]) if u1 != u[s, i] else 0.5
                la = lat[s, i] + t * (lat[s, i + 1] - lat[s, i])
                e = 1e-6
                here = projection.transform_points(geo, np.array([c + side * (180.0 - e)]),
                                                   np.array([la]))[0, :2]
                there = projection.transform_points(geo, np.array([c - side * (180.0 - e)]),
                                                    np.array([la]))[0, :2]
                if np.isfinite(here).all():
                    part.append(here)
                if len(part) > 1:
                    out.append(np.asarray(part))
                part = [there] if np.isfinite(there).all() else []
            elif not finite[s, i + 1] or jump[s, i] or cross[s, i]:
                if len(part) > 1:
                    out.append(np.asarray(part))
                part = []
        if len(part) > 1:
            out.append(np.asarray(part))
    return out


def draw_cells(ax, lon, lat, z, color="#333333", linewidth=0.4, zorder=3.0, cyclic=False,
               every=False):
    """Every cell with data (`every`: every cell) outlined on the map `ax`
    (cell_segments), as one
    LineCollection (returned; None when there are no cells). Each side
    follows the map (bent: _bent), and is cut where it crosses the map's
    edge rather than left out (_map_lines)."""
    from matplotlib.collections import LineCollection
    import cartopy.crs as ccrs
    sphere = np.ndim(lon) == 2
    lines = _bent(cell_segments(lon, lat, z, cyclic, every), sphere=sphere)
    parts = _map_lines(ax.projection, lines, ccrs.PlateCarree())
    if not parts:
        return None
    coll = LineCollection(parts, colors=color, linewidths=linewidth, zorder=zorder,
                          capstyle="butt", joinstyle="miter")
    ax.add_collection(coll)
    return coll


def draw_outline(ax, lon, lat, z, color="#000000", linewidth=1.0, zorder=3.0, cyclic=False,
                 centers=False):
    """The data's outer edge (edge_segments) drawn on the map `ax`. Returns
    the LineCollection (None when there is no edge). `centers`: a filled
    contour layer's edge, through the grid points (see edge_segments)."""
    from matplotlib.collections import LineCollection
    if not hasattr(getattr(ax, "projection", None), "transform_points"):
        # A Section or Hovmöller: plain axes, the sides in the axes' own values.
        segs = edge_segments(lon, lat, z, False, centers, geographic=False)
        if not len(segs):
            return None
        lines = LineCollection(segs, colors=color, linewidths=linewidth, zorder=zorder,
                               capstyle="round", joinstyle="round")
        ax.add_collection(lines)
        return lines
    import cartopy.crs as ccrs
    segs = edge_segments(lon, lat, z, cyclic, centers)
    if not len(segs):
        return None
    # Longitudes from -180 to 180: Plate Carree's own range. A longitude past
    # it (a grid stored 0..360, say) can't be turned into map coordinates on
    # another projection, and its side would be lost (the Americas, there).
    lons = (segs[..., 0].ravel() + 180.0) % 360.0 - 180.0
    pts = ax.projection.transform_points(ccrs.PlateCarree(), lons,
                                         segs[..., 1].ravel())[:, :2].reshape(-1, 2, 2)
    length = np.hypot(*(pts[:, 1] - pts[:, 0]).T)
    x0, x1 = getattr(ax.projection, "x_limits", (-np.inf, np.inf))
    ok = np.isfinite(pts).all(axis=(1, 2)) & (length < abs(x1 - x0) / 4)
    lines = LineCollection(pts[ok], colors=color, linewidths=linewidth, zorder=zorder,
                           capstyle="round", joinstyle="round")
    ax.add_collection(lines)
    return lines
