"""
outside.py

"Outside the grid": a color for the parts of the map a layer's grid doesn't
cover. Missing data (NaN, a model's land in an ocean field) are cells of
the grid with no value, and take the Missing data color; but a grid can
also leave parts of the map with no cells at all: the hole round a
displaced pole (an ocean model's grid north pole over Greenland), or
everything beyond a regional model's domain. Those parts are drawn in this
color, under the layer. No Qt.

    coverage(lon, lat)                       the grid's cells, ready to test points against
    outside_mask(cov, lon_px, lat_px)        which points no cell covers
    draw_outside(ax, lon, lat, color, ...)   the color, on a map, where no cell is

How: a point is inside the grid when the nearest cell centre is close
enough to be that cell's: nearer than the cell's own size (the largest
distance to its neighbouring centres) times 0.75, a little more than
half a cell's diagonal. Distances are straight-line ones between points on
a unit sphere (so the date line and the poles need no special care), and
the nearest centre is found with scipy's cKDTree
(https://docs.scipy.org/doc/scipy/reference/generated/scipy.spatial.cKDTree.html).
On the map, the test is made for a grid of points over the view, each
turned back into longitude/latitude (Cartopy's transform_points), and the
result drawn as a picture (imshow) in the map's coordinates, just under
the layer: the layer's own cells cover the picture's edge, which follows
the grid's edge to about a quarter of a cell.

The functions use numpy, scipy and Cartopy only: exported scripts carry a
copy of them (export/export_code.py, export/simple_code.py).
"""
from __future__ import annotations

import numpy as np

from esdtools.core.geo import xyz as _xyz


def coverage(lon, lat):
    """(tree of the cell centres, each centre's cell size) for a grid with
    centres lon, lat: 1-D (regular), 2-D (curvilinear) or 1-D points of an
    unstructured mesh (lon and lat the same length)."""
    from scipy.spatial import cKDTree
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and lon.shape != lat.shape:
        lon, lat = np.meshgrid(lon, lat)
    pts = _xyz(lon, lat)
    if pts.ndim == 3:
        # A grid: a cell's size is the largest distance to the centres next
        # to it (left, right, below, above).
        size = np.zeros(pts.shape[:2])
        for axis in (0, 1):
            if pts.shape[axis] < 2:
                continue
            d = np.linalg.norm(np.diff(pts, axis=axis), axis=-1)
            pad = [(0, 0), (0, 0)]
            pad[axis] = (1, 0)
            size = np.maximum(size, np.pad(d, pad, mode="edge"))
            pad[axis] = (0, 1)
            size = np.maximum(size, np.pad(d, pad, mode="edge"))
        flat, size = pts.reshape(-1, 3), size.ravel()
    else:
        flat = pts
        size = None
    ok = np.isfinite(flat).all(axis=1)
    flat = flat[ok]
    tree = cKDTree(flat)
    if size is None:
        # Scattered points: the largest distance to the nearest few.
        k = min(7, len(flat))
        d, _i = tree.query(flat, k=k)
        size = d[:, -1] if k > 1 else np.full(len(flat), np.inf)
    else:
        size = size[ok]
    return tree, np.where(size > 0, size, np.inf)


def outside_mask(cov, lon_px, lat_px, factor: float = 0.75):
    """True where no cell of the grid (`cov`, from coverage) covers the
    point; False also where the point isn't on the Earth (NaN)."""
    tree, size = cov
    lon_px, lat_px = np.asarray(lon_px, float), np.asarray(lat_px, float)
    pts = _xyz(lon_px, lat_px).reshape(-1, 3)
    ok = np.isfinite(pts).all(axis=1)
    out = np.zeros(len(pts), dtype=bool)
    if ok.any():
        d, i = tree.query(pts[ok], k=1)
        out[ok] = d > factor * size[i]
    return out.reshape(np.shape(lon_px))


def draw_outside(ax, lon, lat, color, zorder=1.0, pixels=600, cov=None):
    """`color` on the map `ax` wherever the grid (cell centres lon, lat)
    has no cells, as a picture `pixels` across, just under the layer."""
    import cartopy.crs as ccrs
    from matplotlib.axes import Axes
    from matplotlib.colors import to_rgba
    if cov is None:
        cov = coverage(lon, lat)
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    nx = int(pixels)
    ny = max(2, int(round(nx * abs(y1 - y0) / max(abs(x1 - x0), 1e-12))))
    xs = np.linspace(x0, x1, nx)
    ys = np.linspace(y0, y1, ny)
    gx, gy = np.meshgrid(xs, ys)
    geo = ccrs.PlateCarree().transform_points(ax.projection, gx.ravel(), gy.ravel())
    lon_px, lat_px = geo[:, 0].reshape(gx.shape), geo[:, 1].reshape(gx.shape)
    lon_px = np.where(np.abs(lon_px) <= 360.0, lon_px, np.nan)   # off the Earth: inf
    mask = outside_mask(cov, lon_px, lat_px)
    rgba = np.zeros(mask.shape + (4,))
    rgba[mask] = to_rgba(color)
    # Matplotlib's own imshow (Cartopy's would reproject the picture):
    # the picture is in the map's coordinates already.
    return Axes.imshow(ax, rgba, extent=(x0, x1, y0, y1), origin="lower",
                       interpolation="nearest", aspect=ax.get_aspect(), zorder=zorder)
