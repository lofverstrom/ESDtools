"""render/vector_grid.py: arrows regridded as Cartopy's vector_scalar_to_grid
does, quickly. Checked against Cartopy's own steps (griddata, triangulating
u and v) with stand-in projections, so Cartopy needn't be installed.
Curvilinear grids (2-D longitudes and latitudes) take the grid's own cells
instead: the same arrows, values a hair apart, and none missing along the
dateline or at the pole."""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

import esdtools.render.vector_grid as VG  # noqa: E402
from esdtools.render.vector_grid import _regular, quiver_shape, to_grid  # noqa: E402


class PC:
    """Plate Carrée: longitudes wrapped into -180..180."""
    # As Cartopy's PlateCarree: an equirectangular map in degrees.
    proj4_params = {"proj": "eqc", "to_meter": 111319.49}

    def __eq__(self, other):
        return isinstance(other, PC)

    def transform_points(self, src, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        if isinstance(src, PC):
            lon, lat = ((x + 180) % 360) - 180, y
        else:
            lon, lat = src.inverse(x, y)
        return np.stack([lon, lat, np.zeros_like(lon)], -1)


class Stretch:
    """A map that only stretches: x = 2 lon, y = lat (inf off the map)."""
    def __eq__(self, other):
        return isinstance(other, Stretch)

    def inverse(self, x, y):
        return x / 2.0, y

    def transform_points(self, src, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        return np.stack([2 * x, y, np.zeros_like(x)], -1)

    def transform_vectors(self, src, x, y, u, v):
        return 2 * np.asarray(u), np.asarray(v)


def _field(nlon, nlat):
    lon = np.linspace(-180, 180, nlon, endpoint=False)
    lat = np.linspace(-90, 90, nlat)
    L, P = np.meshgrid(lon, lat)
    u = 10 * np.cos(np.deg2rad(P)) * np.sin(np.deg2rad(2 * L)) + 5
    v = 8 * np.sin(np.deg2rad(3 * P)) * np.cos(np.deg2rad(L))
    return lon, lat, L, P, u, v


def _cartopy(src, tgt, shape, x, y, u, v, ext):
    """Cartopy's vector_scalar_to_grid (its steps, u and v only)."""
    from scipy.interpolate import griddata
    nx, ny = shape
    if x.shape != u.shape:
        x, y = np.meshgrid(x, y)
    x0, x1, y0, y1 = ext
    xg, yg = np.meshgrid(np.linspace(0, 1, nx), np.linspace(0, 1, ny))
    gx, gy = xg * (x1 - x0) + x0, yg * (y1 - y0) + y0
    if tgt == src:
        pts = np.column_stack([(x.ravel() - x0) / (x1 - x0), (y.ravel() - y0) / (y1 - y0)])
        return (gx, gy) + tuple(griddata(pts, f.ravel(), (xg, yg), method="linear")
                                for f in (u, v))
    s = src.transform_points(tgt, gx, gy)
    sx, sy = s[..., 0], s[..., 1]
    a0, a1, b0, b1 = np.nanmin(sx), np.nanmax(sx), np.nanmin(sy), np.nanmax(sy)
    pts = np.column_stack([(x.ravel() - a0) / (a1 - a0), (y.ravel() - b0) / (b1 - b0)])
    q = ((sx - a0) / (a1 - a0), (sy - b0) / (b1 - b0))
    ug, vg = (griddata(pts, f.ravel(), q, method="linear") for f in (u, v))
    ug, vg = tgt.transform_vectors(src, sx, sy, ug, vg)
    return gx, gy, ug, vg


def test_regular_grid_detected():
    lon, lat, L, P, u, v = _field(144, 73)
    assert _regular(lon, lat, u) is True               # global: wraps
    assert _regular(lon[:40], lat, u[:, :40]) is False  # regional
    assert _regular(L, P, u) is None                    # 2-D coordinates
    gap = np.r_[lon[:10], lon[-10:]]                    # across the dateline, in two pieces
    assert _regular(gap, lat, u[:, :20]) is None


class _Triangulated:
    """The triangulating way for a curvilinear grid too (as before the
    grid's own cells were used)."""
    def __enter__(self):
        self.real = VG._curvilinear
        VG._curvilinear = lambda *a: False
        VG._geometry.clear()

    def __exit__(self, *exc):
        VG._curvilinear = self.real
        VG._geometry.clear()


def test_curvilinear_close_to_cartopy():
    """A coarse (5-degree) global grid given as 2-D coordinates: the arrows
    Cartopy draws, values within 1% (the cells' diagonals and Delaunay's
    differ), and more: the column at 180 (the grid goes all the way round)
    and the pole, where Cartopy's are anyone's guess (the field is a
    different one along each meridian there)."""
    lon, lat, L, P, u, v = _field(72, 37)
    for tgt, ext in ((Stretch(), (-300, 300, -80, 80)), (PC(), (-180, 180, -90, 90))):
        a = to_grid(PC(), tgt, (20, 10), L, P, u, v, ext)
        b = _cartopy(PC(), tgt, (20, 10), L, P, u, v, ext)
        assert np.allclose(a[0], b[0]) and np.allclose(a[1], b[1])
        pole = np.abs(a[1]) >= 89.999
        ours, theirs = np.isfinite(a[2]), np.isfinite(b[2])
        assert not (theirs & ~ours & ~pole).any()
        assert np.all(np.isclose(np.abs(a[0][ours & ~theirs & ~pole]), 180))
        both = ours & theirs & ~pole
        diff = np.hypot(a[2] - b[2], a[3] - b[3])[both]
        assert diff.max() < 0.01 * np.hypot(b[2], b[3])[both].mean(), type(tgt).__name__


def test_regular_grid_close_to_cartopy():
    lon, lat, L, P, u, v = _field(288, 145)
    ext = (-300, 300, -80, 80)
    a = to_grid(PC(), Stretch(), (25, 12), lon, lat, u, v, ext)
    b = _cartopy(PC(), Stretch(), (25, 12), lon, lat, u, v, ext)
    assert np.allclose(a[0], b[0]) and np.allclose(a[1], b[1])
    both = np.isfinite(a[2]) & np.isfinite(b[2])
    assert both.sum() == np.isfinite(b[2]).sum()       # an arrow wherever Cartopy has one
    diff = np.hypot(a[2] - b[2], a[3] - b[3])[both]
    assert diff.max() < 0.02 * np.hypot(b[2], b[3])[both].mean()


def test_dateline_column_filled():
    lon, lat, L, P, u, v = _field(36, 19)
    x, y, ug, vg = to_grid(PC(), PC(), (40, 20), lon, lat, u, v, (-180, 180, -90, 90))
    assert np.isfinite(ug[:, -1]).all()                 # at +180, between 170 and -180
    assert np.isclose(ug[5, -1], ug[5, 0])              # +180 is -180


def test_missing_and_outside():
    lon, lat, L, P, u, v = _field(36, 19)
    u = u.copy()
    u[9, 18] = np.nan
    x, y, ug, vg = to_grid(PC(), PC(), (37, 19), lon, lat, u, v, (-180, 180, -90, 90))
    assert np.isnan(ug[9, 18])
    x, y, ug, vg = to_grid(PC(), PC(), (5, 5), lon[:10], lat, u[:, :10], v[:, :10],
                           (-180, 180, -90, 90))
    assert np.isnan(ug[:, -1]).all() and np.isfinite(ug[:, 0]).all()


def test_quiver_shape_as_cartopy():
    assert quiver_shape(None, 20, (0, 200, 0, 100)) == (40, 20)
    assert quiver_shape(None, 20, (0, 100, 0, 200)) == (20, 40)


def test_near_arrows_same_as_whole_field():
    """Only the points near the arrows are triangulated: the same numbers
    (a scattered mesh: 1-D coordinates, one per value; and a curvilinear
    grid the triangulating way)."""
    lon, lat, L, P, u, v = _field(240, 121)
    L2 = L + 3 * np.sin(np.deg2rad(2 * P))                 # curvilinear
    u = u.copy()
    u[40:60, 100:130] = np.nan                              # a hole in the data
    ext = (-300, 300, -80, 80)
    for args in ((L2.ravel(), P.ravel(), u.ravel(), v.ravel()), (L2, P, u, v)):
        with _Triangulated():
            a = to_grid(PC(), Stretch(), (25, 12), *args, ext)
            keep = VG.NEAR_CELLS
            try:
                VG.NEAR_CELLS = 1e9
                b = to_grid(PC(), Stretch(), (25, 12), *args, ext)
            finally:
                VG.NEAR_CELLS = keep
        for k in (2, 3):
            assert np.allclose(a[k], b[k], equal_nan=True)


def test_triangulation_made_once_per_grid_and_view():
    """Stepping through time (new u and v, the same grid, map and arrows):
    the points' triangulation (a mesh) or the arrows' cells (a curvilinear
    grid) are found once; the mesh's give griddata's numbers."""
    lon, lat, L, P, u, v = _field(240, 121)
    L2 = L + 3 * np.sin(np.deg2rad(2 * P))
    ext = (-300, 300, -80, 80)
    for mesh in (True, False):
        VG._geometry.clear()
        made = []
        real = VG._geometry_put
        VG._geometry_put = lambda key, value: made.append(1) or real(key, value)
        flat = (lambda a: a.ravel()) if mesh else (lambda a: a)
        try:
            for step in range(3):
                us, vs = u * (1 + 0.3 * step), v - step
                a = to_grid(PC(), Stretch(), (25, 12), flat(L2), flat(P), flat(us), flat(vs), ext)
                b = _cartopy(PC(), Stretch(), (25, 12), L2, P, us, vs, ext)
                for k in (2, 3):
                    if mesh:
                        assert np.allclose(a[k], b[k], equal_nan=True), (step, k)
                    else:
                        assert np.allclose(a[k], b[k], equal_nan=True, rtol=0.01, atol=0.05)
            assert len(made) == 1, made
            to_grid(PC(), Stretch(), (30, 14), flat(L2), flat(P), flat(u), flat(v), ext)
            assert len(made) == 2                                       # other arrows: anew
        finally:
            VG._geometry_put = real


def _polar_square(n=70, step=5.0e4, shift=0.0):
    """A polar-stereographic square (as CARRA's): longitudes, latitudes, and
    the map's x and y of any longitudes and latitudes."""
    y, x = np.mgrid[-n:n + 1, -n:n + 1].astype(float) * step
    x = x + shift
    r = np.hypot(x, y)
    lat = 90 - np.rad2deg(2 * np.arctan(r / (2 * 6.371e6)))
    lon = np.rad2deg(np.arctan2(x, -y))

    def inside(glon, glat):
        rr = 6.371e6 * 2 * np.tan(np.deg2rad(90 - glat) / 2)
        X, Y = rr * np.sin(np.deg2rad(glon)) - shift, -rr * np.cos(np.deg2rad(glon))
        return (np.abs(X) <= n * step) & (np.abs(Y) <= n * step)
    return lon, lat, x, y, inside


def test_no_arrows_outside_a_polar_square_grid():
    """A polar-stereographic square around the pole (as CARRA's) isn't convex
    in longitude and latitude: its edge is a wavy line between ~47° and 59°N.
    Cartopy's interpolation draws arrows in the gaps outside it; here only
    the arrows on the grid are drawn: every one Cartopy draws there, and
    also those along 180° and at the pole, which it can't."""
    lon, lat, x, y, inside = _polar_square()
    u, v = 5 + np.sin(x / 1e6), 3 + np.cos(y / 7e5)
    ext = (-180, 180, 30, 90)
    gx, gy, ug, vg = to_grid(PC(), PC(), (60, 30), lon, lat, u, v, ext)
    cx, cy, cu, cv = _cartopy(PC(), PC(), (60, 30), lon, lat, u, v, ext)
    inside = inside(gx, gy)
    drawn, theirs = np.isfinite(ug), np.isfinite(cu)
    assert (theirs & ~inside).sum() > 100, "(Cartopy's: many outside)"
    assert not (drawn & ~inside).any(), "none outside the grid"
    assert not (theirs & inside & ~drawn).any(), "every one Cartopy draws on the grid"
    assert drawn[gy < 89.9].sum() > (theirs & inside)[gy < 89.9].sum()
    assert np.isfinite(ug[(gx == -180) & inside]).all(), "the column along 180°"
    both = drawn & theirs
    assert np.allclose(ug[both], cu[both], atol=0.01) and np.allclose(vg[both], cv[both], atol=0.01)


def test_cells_same_as_the_triangulation():
    """A fine polar grid (2.5 km cells, as CARRA's, a smaller square) with a
    hole in the data: the grid's own cells give the triangulation's arrows
    (none fewer, also next to the hole) and its numbers, near enough."""
    lon, lat, x, y, inside = _polar_square(n=400, step=2500.0, shift=3.0e5)
    u, v = 5 + np.sin(x / 1e5), 3 + np.cos(y / 7e4)
    u[300:340, 420:500] = np.nan
    ext = (-180, 180, 75, 90)
    a = to_grid(PC(), PC(), (50, 30), lon, lat, u, v, ext)
    with _Triangulated():
        b = to_grid(PC(), PC(), (50, 30), lon, lat, u, v, ext)
    ours, theirs = np.isfinite(a[2]), np.isfinite(b[2])
    assert theirs.sum() > 300
    assert not (theirs & ~ours).any()
    assert not (ours & ~inside(a[0], a[1])).any()
    assert np.allclose(a[2][theirs], b[2][theirs], atol=2e-3)       # of ~5
    assert np.allclose(a[3][theirs], b[3][theirs], atol=2e-3)


def test_arrows_along_the_dateline():
    """A regional grid across the dateline (its longitudes jump from 179.5
    to -179.5): the triangulation of longitudes and latitudes has nothing
    between the two, so no arrows were drawn along 180°; the cells (on the
    sphere) have."""
    lon1 = np.arange(160.5, 200.0, 1.0)
    lat1 = np.arange(50.0, 70.5, 1.0)
    L, P = np.meshgrid(lon1, lat1)
    L = L + 0.3 * np.sin(np.deg2rad(4 * P))                  # curvilinear
    u, v = L - 180.0, P.copy()                              # linear in both
    L = ((L + 180) % 360) - 180
    ext = (-180, 180, 40, 80)
    gx, gy, ug, vg = to_grid(PC(), PC(), (361, 41), L, P, u, v, ext)
    col = np.isclose(np.abs(gx), 180) & (gy >= 51) & (gy <= 69)
    assert col.sum() >= 30
    assert np.isfinite(ug[col]).all() and np.isfinite(vg[col]).all()
    assert np.allclose(vg[col], gy[col], atol=0.05)
    with _Triangulated():
        tx, ty, tu, tv = to_grid(PC(), PC(), (361, 41), L, P, u, v, ext)
    assert not np.isfinite(tu[col]).any(), "(the triangulation's: none)"


def test_float32_grid_and_large_digest():
    """Float32 coordinates and fields (as read) are used as they are, and a
    large array's key still tells a changed grid apart."""
    lon, lat, x, y, inside = _polar_square(n=200, step=1.0e4)
    u, v = 5 + np.sin(x / 1e6), 3 + np.cos(y / 7e5)
    f32 = [a.astype(np.float32) for a in (lon, lat, u, v)]
    ext = (-180, 180, 60, 90)
    a = to_grid(PC(), PC(), (40, 20), *f32, ext)
    b = to_grid(PC(), PC(), (40, 20), lon, lat, u, v, ext)
    assert np.allclose(a[2], b[2], equal_nan=True, atol=1e-4)
    big = np.zeros((1200, 1100), np.float32)
    other = big.copy()
    other[-1, -1] = 1.0
    assert VG._digest(big) != VG._digest(other)
    assert VG._digest(big) != VG._digest(big.reshape(1100, 1200))
    assert VG._digest(big) == VG._digest(big.copy())
