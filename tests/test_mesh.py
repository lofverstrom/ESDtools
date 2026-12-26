"""Meshes, the cyclic option and the cursor probe (numpy and matplotlib only)."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.render import map_render as mr  # noqa: E402
from esdtools.core import mesh  # noqa: E402


def _plate_carree(center):
    return lambda lon, lat: ((np.asarray(lon) - center + 180) % 360 - 180, np.asarray(lat))


def _curvilinear():
    lon1, lat1 = np.arange(0, 360, 3.0), np.arange(-80, 81, 4.0)
    lon, lat = np.meshgrid(lon1, lat1)
    return lon + 0.5 * np.sin(np.deg2rad(lat)), lat


def test_global_checks():
    assert mesh.regular_is_global(np.arange(0, 360, 2.5))
    assert not mesh.regular_is_global(np.arange(0, 90, 2.5))
    lon, _lat = _curvilinear()
    assert mesh.curvilinear_is_global(lon)
    assert not mesh.curvilinear_is_global(lon[:, :20])
    assert mesh.want_cyclic("auto", True) and not mesh.want_cyclic("off", True)
    assert mesh.want_cyclic("on", False)


def test_structured_triangles():
    assert mesh.structured_triangles(3, 4).shape == (2 * 2 * 3, 3)
    assert mesh.structured_triangles(3, 4, wrap_x=True).shape == (2 * 2 * 4, 3)


def test_curvilinear_mesh_covers_the_globe_only_when_joined():
    lon, lat = _curvilinear()
    z = np.cos(np.deg2rad(lon))
    for center in (0.0, 180.0, -97.3):
        for cyclic, area in ((False, 57120.0), (True, 57600.0)):
            m = mesh.build_mesh(lon, lat, center, cyclic)
            tri, _vals = mesh.triangulation(m, z, _plate_carree(center))
            t = tri.triangles[~tri.mask]
            # Nothing stretches across the map ...
            assert np.ptp(tri.x[t], axis=1).max() < 10
            # ... and joined, the mesh covers every longitude (360 x 160 degrees).
            assert abs(mesh._areas(tri.x, tri.y, t).sum() - area) < 1.0


def test_unstructured_mesh():
    rng = np.random.default_rng(0)
    lon = rng.uniform(0, 360, 3000)
    lat = np.degrees(np.arcsin(rng.uniform(-1, 1, 3000)))
    assert mesh.points_are_global(lon)
    for cyclic in (False, True):
        m = mesh.build_mesh(lon, lat, 30.0, cyclic)
        tri, _ = mesh.triangulation(m, np.sin(np.deg2rad(lon)), _plate_carree(30.0))
        t = tri.triangles[~tri.mask]
        # (Near the poles a triangle may be wide in longitude and still small
        # on the globe: those are kept, so no hole is left round a pole.)
        away = np.abs(tri.y[t]).max(axis=1) < 75
        assert len(t) > 5000 and np.ptp(tri.x[t][away], axis=1).max() < 60
        if cyclic:
            assert tri.y[t].max() == 90.0 and tri.y[t].min() == -90.0, "the poles reached"


def _south_polar_ortho(lon, lat):
    """An orthographic map seen from below the South Pole (radius 1)."""
    lon, lat = np.radians(lon), np.radians(lat)
    p0 = np.radians(-90.0)
    cosc = np.sin(p0) * np.sin(lat) + np.cos(p0) * np.cos(lat) * np.cos(lon)
    x = np.cos(lat) * np.sin(lon)
    y = np.cos(p0) * np.sin(lat) - np.sin(p0) * np.cos(lat) * np.cos(lon)
    return np.where(cosc >= 0, x, np.nan), np.where(cosc >= 0, y, np.nan)


def test_a_point_on_the_pole_leaves_no_wedges():
    """A GLL grid (CAM-SE ne30np4) has a point exactly on each pole: one point
    in longitude and latitude, where the pole is a line. The mesh still covers
    the whole cap round the pole on a polar map (no open wedges)."""
    rng = np.random.default_rng(3)
    lon = rng.uniform(-180, 180, 6000)
    lat = np.degrees(np.arcsin(rng.uniform(-1, 1, 6000)))
    lon, lat = np.append(lon, [0.0, 0.0]), np.append(lat, [90.0, -90.0])
    m = mesh.build_mesh(lon, lat, 0.0, True)
    tri, _ = mesh.triangulation(m, lat, _south_polar_ortho, max_extent=1.0)
    t = tri.triangles[~tri.mask] if tri.mask is not None else tri.triangles
    X, Y = tri.x[t], tri.y[t]
    holes = []
    for r in (0.01, 0.03, 0.06, 0.1):
        # (off the map's own seam, where the two sides stop a hair short of it)
        for a in np.radians(np.arange(2.5, 360, 5)):
            px, py = r * np.cos(a), r * np.sin(a)
            d1 = (px - X[:, 1]) * (Y[:, 0] - Y[:, 1]) - (X[:, 0] - X[:, 1]) * (py - Y[:, 1])
            d2 = (px - X[:, 2]) * (Y[:, 1] - Y[:, 2]) - (X[:, 1] - X[:, 2]) * (py - Y[:, 2])
            d3 = (px - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (py - Y[:, 0])
            inside = ~(((d1 < 0) | (d2 < 0) | (d3 < 0)) & ((d1 > 0) | (d2 > 0) | (d3 > 0)))
            if not inside.any():
                holes.append((r, round(np.degrees(a))))
    assert not holes, holes[:10]


def test_ne30pg3_north_cap_has_no_wedges():
    """CAM-SE's ne30pg3 grid near the North Pole (its points north of 55 N, in
    tests/data): no point closer than 0.7 degrees to the pole, and few near it,
    so the caps' triangles reach down to 82-84 N. They were taken for
    triangles too long to be real and dropped, which opened four wedges round
    the pole on a polar map."""
    data = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data",
                                "ne30pg3_north_cap.npz"))
    lon, lat = data["lon"].astype(float), data["lat"].astype(float)
    m = mesh.build_mesh(lon, lat, -54.9, True)

    def north_ortho(lo, la):
        lo, la = np.radians(np.asarray(lo) + 54.9), np.radians(la)
        p0 = np.radians(83.1)
        cosc = np.sin(p0) * np.sin(la) + np.cos(p0) * np.cos(la) * np.cos(lo)
        x = np.cos(la) * np.sin(lo)
        y = np.cos(p0) * np.sin(la) - np.sin(p0) * np.cos(la) * np.cos(lo)
        return np.where(cosc >= 0, x, np.nan), np.where(cosc >= 0, y, np.nan)

    tri, _ = mesh.triangulation(m, lat, north_ortho, max_extent=1.0)
    t = tri.triangles[~tri.mask] if tri.mask is not None else tri.triangles
    X, Y = tri.x[t], tri.y[t]
    cx, cy = north_ortho(np.array([0.0]), np.array([90.0]))
    holes = []
    for r in (0.005, 0.01, 0.02, 0.04):
        for a in np.radians(np.arange(2.5, 360, 5)):
            px, py = cx[0] + r * np.cos(a), cy[0] + r * np.sin(a)
            d1 = (px - X[:, 1]) * (Y[:, 0] - Y[:, 1]) - (X[:, 0] - X[:, 1]) * (py - Y[:, 1])
            d2 = (px - X[:, 2]) * (Y[:, 1] - Y[:, 2]) - (X[:, 1] - X[:, 2]) * (py - Y[:, 2])
            d3 = (px - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (py - Y[:, 0])
            inside = ~(((d1 < 0) | (d2 < 0) | (d3 < 0)) & ((d1 > 0) | (d2 > 0) | (d3 > 0)))
            if not inside.any():
                holes.append((r, round(np.degrees(a))))
    assert not holes, holes[:10]


def test_global_mesh_has_no_hole_at_the_poles():
    """A global mesh of cell centres (CAM-SE, MPAS ...): covered right up to
    each pole, every longitude, with no ragged gap along the top and bottom."""
    lon, lat = np.meshgrid(np.arange(0.0, 360.0, 3.0), np.arange(-88.5, 89.0, 3.0))
    lon, lat = lon.ravel(), lat.ravel()
    m = mesh.build_mesh(lon, lat, 0.0, True)
    tri, _ = mesh.triangulation(m, lat, _plate_carree(0.0))
    t = tri.triangles[~tri.mask] if tri.mask is not None else tri.triangles
    X, Y = tri.x[t], tri.y[t]

    def covered(px, py):
        # Inside some triangle (barycentric signs all alike, or on an edge).
        d1 = (px - X[:, 1]) * (Y[:, 0] - Y[:, 1]) - (X[:, 0] - X[:, 1]) * (py - Y[:, 1])
        d2 = (px - X[:, 2]) * (Y[:, 1] - Y[:, 2]) - (X[:, 1] - X[:, 2]) * (py - Y[:, 2])
        d3 = (px - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (py - Y[:, 0])
        neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
        pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
        return bool((~(neg & pos)).any())

    for plat in (89.5, -89.5, 87.0, -87.0):
        holes = [plon for plon in np.arange(-179.0, 179.0, 7.0) if not covered(plon, plat)]
        assert not holes, (plat, holes)


def test_missing_values_are_masked():
    lon, lat = _curvilinear()
    z = np.cos(np.deg2rad(lon))
    z[10, 10] = np.nan
    m = mesh.build_mesh(lon, lat, 0.0, True)
    tri, vals = mesh.triangulation(m, z, _plate_carree(0.0))
    full, _ = mesh.triangulation(m, np.cos(np.deg2rad(lon)), _plate_carree(0.0))
    # The triangles round the missing point are left out (not masked), and
    # so is the point itself: matplotlib never sees it, whatever its version.
    assert np.isfinite(vals).all() and not tri.mask.any()
    assert len(full.triangles) - len(tri.triangles) >= 6
    assert len(vals) == len(tri.x) == len(full.x) - 1


def test_regional_grid_with_missing_values_contours():
    """A regional (curvilinear) grid with missing values: tricontourf draws
    it (a newer matplotlib stopped on the masked triangles' corners)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    j, i = np.mgrid[0:30, 0:40]
    lat, lon = 60 + 0.3 * j + 0.05 * i, -40 + 0.5 * i - 0.1 * j
    z = np.sin(i / 5.0) + np.cos(j / 7.0)
    z[5:12, 8:20] = np.nan
    z[:, -1] = np.inf
    m = mesh.build_mesh(lon, lat, 0.0, False)
    tri, vals = mesh.triangulation(m, z, _plate_carree(0.0))
    used = np.unique(tri.triangles)
    assert np.isfinite(vals[used]).all() and used.size == len(vals)
    fig, ax = plt.subplots()
    ax.tricontourf(tri, vals, levels=8)
    ax.tricontour(tri, vals, levels=8)
    plt.close(fig)
    z[:] = np.nan
    assert mesh.triangulation(m, z, _plate_carree(0.0)) == (None, None)


def test_is_cyclic_follows_the_setting():
    lon, lat = np.arange(0, 360, 5.0), np.arange(-80, 81, 5.0)
    d = mr.LayerData(0, "filled", "L", lon, lat, z=np.zeros((lat.size, lon.size)))
    for setting, expected in (("auto", True), ("off", False), ("on", True)):
        d.settings = {"cyclic": setting}
        assert mr.is_cyclic(d) is expected
    d.lon = np.arange(0, 60, 5.0)
    d.settings = {"cyclic": "auto"}
    assert mr.is_cyclic(d) is False


def test_cyclic_column_for_curvilinear():
    lon, lat = _curvilinear()
    new_lon, new_lat = mr._cyclic(lon, lat, force=True)
    assert new_lon.shape[1] == lon.shape[1] + 1
    assert np.allclose(new_lon[:, -1] - new_lon[:, -2], 3.0, atol=0.1)


def test_probe():
    lon, lat = np.arange(0, 360, 10.0), np.arange(-80, 81, 10.0)
    z = np.add.outer(lat, lon)
    d = mr.LayerData(0, "filled", "L", lon, lat, z=z)
    value, index = mr.probe(d, -20.0, 30.0)          # -20 E is 340 on this grid
    assert index == (11, 34) and value == 30 + 340
    rng = np.random.default_rng(1)
    plon, plat = rng.uniform(0, 360, 500), rng.uniform(-60, 60, 500)
    d2 = mr.LayerData(0, "filled", "M", plon, plat, z=plon, grid="unstructured")
    value, (k,) = mr.probe(d2, plon[7], plat[7])
    assert k == 7 and value == plon[7]


def test_options_and_bare_map():
    opts = mr.options_for({"show_map": False, "overlay": {"land": True, "junk": 1}})
    assert opts["show_map"] is False and opts["overlay"]["land"] is True
    assert "junk" not in opts["overlay"]
    state = {"content": {"coastlines": True, "gridlines": True, "background": "fill",
                         "countries": {"mode": "distinct", "colors": {"FRA": "#ff0000"}}}}
    bare = mr.bare_state(state)
    assert not bare["content"]["coastlines"] and bare["content"]["background"] == "none"
    assert bare["content"]["countries"]["colors"] == {}
    assert state["content"]["coastlines"]            # the original is untouched


# ---------------------------------------------------------------------------
# Curvilinear grids joined up (halo columns, a seam inside the rows) and
# zoomed views keeping their cyclic point
# ---------------------------------------------------------------------------
def _pop_like():
    """A global grid whose rows start at 320 E, so 360 -> 0 falls mid-row (POP)."""
    i = np.arange(120)
    lat1 = np.arange(-78, 79, 4.0)
    lon = (320.0 + 3.0 * i[None, :] + 0.8 * np.sin(np.deg2rad(lat1))[:, None]) % 360.0
    lat = np.repeat(lat1[:, None], i.size, axis=1)
    return lon, lat


def _orca_like():
    """Like _pop_like, with ORCA's two halo columns (the first two again)."""
    lon, lat = _pop_like()
    return (np.concatenate([lon, lon[:, :2]], axis=1),
            np.concatenate([lat, lat[:, :2]], axis=1))


def test_halo_columns():
    lon, lat = _pop_like()
    assert mesh.halo_columns(lon, lat) == 0
    olon, olat = _orca_like()
    assert mesh.halo_columns(olon, olat) == 2
    one = np.concatenate([lon, lon[:, :1]], axis=1)
    assert mesh.halo_columns(one) == 1
    # Without the halo left out, ORCA's rows reach past a full turn.
    assert mesh.curvilinear_is_global(olon, olat) and mesh.curvilinear_is_global(lon, lat)


def test_continuous_lon():
    lon, _lat = _pop_like()
    c = mesh.continuous_lon(lon)
    assert np.abs(np.diff(c, axis=1)).max() < 5          # no jump of 360 in a row
    assert np.abs(np.diff(c[:, 0])).max() < 5            # nor down the first column
    assert np.allclose(mesh.wrap180(c - lon), 0)          # the same places
    holes = lon.copy()
    holes[5, 40:50] = np.nan
    ch = mesh.continuous_lon(holes)
    row = ch[5][np.isfinite(ch[5])]
    assert np.abs(np.diff(row)).max() < 40


def test_cyclic_curvilinear_closes_the_rows():
    for lon, lat in (_pop_like(), _orca_like()):
        z = np.cos(np.deg2rad(lon)) + lat / 100
        new_lon, new_z, new_lat = mr._cyclic(lon, z, lat, force=True)
        assert new_lon.shape == new_z.shape == new_lat.shape == (lat.shape[0], 121)
        steps = np.diff(new_lon, axis=1)
        assert np.allclose(steps, 3.0, atol=0.1)           # evenly on, round and back
        assert np.allclose(new_z[:, -1], new_z[:, 0]) and np.allclose(new_lat[:, -1], new_lat[:, 0])
    # Not joined up: the longitudes are still made continuous.
    lon, lat = _pop_like()
    open_lon, _ = mr._cyclic(lon, lat, force=False)
    assert open_lon.shape == lon.shape and np.abs(np.diff(open_lon, axis=1)).max() < 5


def test_orca_mesh_covers_the_globe_once():
    olon, olat = _orca_like()
    z = np.cos(np.deg2rad(olon))
    for center in (0.0, 180.0, -97.3):
        m = mesh.build_mesh(olon, olat, center, True)
        tri, _vals = mesh.triangulation(m, z, _plate_carree(center))
        t = tri.triangles[~tri.mask]
        assert np.ptp(tri.x[t], axis=1).max() < 10
        area = mesh._areas(tri.x, tri.y, t).sum()
        assert abs(area - 360.0 * (olat.max() - olat.min())) < 5.0, area


def test_zoomed_view_keeps_the_cyclic_point_when_every_longitude_is_kept():
    lon, lat = np.arange(0, 360, 1.0), np.arange(-89.5, 90, 1.0)
    z = np.cos(np.deg2rad(lon))[None, :] + 0 * lat[:, None]
    d = mr.LayerData(0, "filled", "L", lon, lat, z=z)
    d.settings = {"cyclic": "auto"}
    # A zoomed-in globe that still shows a pole: every longitude, some latitudes.
    polar = mr.view_subset(d, (-180.0, 180.0, 30.0, 90.0), 2000, 2000)
    assert polar.lat.size < lat.size and polar.lon.size == lon.size
    assert mr.is_cyclic(polar)
    # Only some longitudes: no longer round the globe.
    part = mr.view_subset(d, (-30.0, 40.0, 0.0, 60.0), 2000, 2000)
    assert part.lon.size < lon.size and not mr.is_cyclic(part)
    # Thinned to every 7th column (360 isn't a multiple of 7): the cyclic
    # column is still the first column, a full turn on.
    thin = mr.view_subset(d, None, 55, 2000)
    assert thin.lon[1] - thin.lon[0] == 7.0
    assert mr.is_cyclic(thin)
    new_lon, new_z = mr._cyclic(thin.lon, thin.z, force=True)
    assert new_lon[-1] == thin.lon[0] + 360.0 and np.allclose(new_z[:, -1], thin.z[:, 0])


def _orthographic(lon0, lat0):
    """An orthographic projection (unit sphere), inf on the far side."""
    def project(lon, lat):
        lo, la = np.deg2rad(np.asarray(lon) - lon0), np.deg2rad(np.asarray(lat))
        p0 = np.deg2rad(lat0)
        cosc = np.sin(p0) * np.sin(la) + np.cos(p0) * np.cos(la) * np.cos(lo)
        x = np.cos(la) * np.sin(lo)
        y = np.cos(p0) * np.sin(la) - np.sin(p0) * np.cos(la) * np.cos(lo)
        far = cosc < 0
        return np.where(far, np.inf, x), np.where(far, np.inf, y)
    return project


def test_cells_of_a_curvilinear_grid():
    """Gridded: each cell once, in its own value, across the grid's seam
    (360 -> 0 inside the rows), the halo and the map's own edge."""
    for lon, lat in (_pop_like(), _orca_like()):
        ny = lat.shape[0]
        z = np.arange(lon.size, dtype=float).reshape(lon.shape)
        z[3, 7] = np.nan
        span = 360.0 * (lat.max() - lat.min() + 4.0)       # cells reach half a row past
        for center in (0.0, 180.0, -97.3, 320.0):
            cm = mesh.build_cell_mesh(lon, lat, center, True)
            tri, faces = mesh.cell_triangulation(cm, z, _plate_carree(center))
            t = tri.triangles[~tri.mask]
            assert np.ptp(tri.x[t], axis=1).max() < 10          # nothing across the map
            area = mesh._areas(tri.x, tri.y, t).sum()
            assert abs(area - span) < 0.01 * span, (center, area, span)
            # Every cell of the real grid, halo left out, is drawn.
            assert set(np.unique(cm.cell)) == {j * lon.shape[1] + i
                                               for j in range(ny) for i in range(120)}
            assert np.ma.is_masked(faces) and faces.mask.sum() >= 2   # the missing cell
        # Open (not cyclic): the end cells reach half a step out, so an evenly
        # spaced global grid still meets itself; the halo is drawn as it is.
        cm = mesh.build_cell_mesh(lon, lat, 0.0, False)
        tri, _ = mesh.cell_triangulation(cm, z, _plate_carree(0.0))
        t = tri.triangles[~tri.mask]
        assert np.ptp(tri.x[t], axis=1).max() < 10
        assert mesh._areas(tri.x, tri.y, t).sum() >= 0.99 * span


def test_cells_on_an_orthographic_globe_leave_no_gap():
    lon, lat = _pop_like()
    z = np.cos(np.deg2rad(lon))
    for lon0, lat0 in ((0.0, 0.0), (320.0, 30.0), (140.0, -45.0)):
        cm = mesh.build_cell_mesh(lon, lat, lon0, True)
        tri, _ = mesh.cell_triangulation(cm, z, _orthographic(lon0, lat0), max_extent=1.0)
        t = tri.triangles[~tri.mask]
        area = mesh._areas(tri.x, tri.y, t).sum()
        # The visible disc (pi), less the far-south/north bits the grid doesn't
        # reach and the ragged edge at the horizon.
        assert 0.85 * np.pi < area <= np.pi + 1e-6, (lon0, lat0, area)
