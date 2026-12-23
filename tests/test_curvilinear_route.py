"""A regional curvilinear grid is contoured on the grid itself (matplotlib's
contourf/contour, about ten times quicker than on triangles) when nothing
needs the triangle mesh (render/grids.as_projected_grid): the same picture.
A grid joined round the globe, or one crossing the map's seam, keeps the
mesh. The mesh's geometry and triangles are made once per grid and map."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_speed as TS  # noqa: E402

mr = TS.mr


def _regional(lon0=-80.0):
    j, i = np.mgrid[0:120, 0:150].astype(float)
    lat = 55 + 30 * j / 119 + 3 * np.sin(i / 25)
    lon = lon0 + 100 * i / 149 - 10 * (j / 119)
    z = np.sin(i / 8.0) + np.cos(j / 9.0)
    z[30:45, 40:70] = np.nan
    return lon, lat, z


def _layer(kind, lon, lat, z):
    d = mr.LayerData(0, kind, "T", lon, lat, z=z, settings=mr.settings_for(kind, {}))
    d.grid = "curvilinear"
    return d


@TS.with_fakes
def test_which_grids_take_the_grid_route():
    from esdtools.render import grids
    lon, lat, z = _regional()
    d = _layer("filled", lon, lat, z)
    ax = mr.build_figure(TS.STATE, [d], 400, 300, 100.0, {}).axes[0]
    X, Y, F = grids.as_projected_grid(ax, d, False)
    assert X.shape == lon.shape and np.ma.is_masked(F)
    assert grids.as_projected_grid(ax, d, True) is None, "joined round the globe: the mesh"
    across = _layer("filled", *_regional(lon0=140.0))        # 140°E .. 240°E: the seam at 180°
    assert grids.as_projected_grid(ax, across, False) is None


def _render(kind, route):
    from esdtools.render import fields, grids
    lon, lat, z = _regional()
    fields.as_projected_grid = grids.as_projected_grid if route == "grid" else \
        (lambda *a: None)
    try:
        return mr.render(TS.STATE, [_layer(kind, lon, lat, z)], 600, 450, 100.0, {}).astype(int)
    finally:
        fields.as_projected_grid = grids.as_projected_grid


@TS.with_fakes
def test_the_same_picture_either_way():
    for kind in ("filled", "contour"):
        diff = np.abs(_render(kind, "grid") - _render(kind, "mesh")).max(axis=2)
        assert (diff > 40).mean() < 1e-4, kind              # (edges: anti-aliasing)


@TS.with_fakes
def test_mesh_made_once_while_stepping():
    from esdtools.core import mesh
    from esdtools.render import fields
    lon = np.linspace(0, 355, 72)
    lon2, lat2 = np.meshgrid(lon, np.linspace(-80, 80, 33))
    made = []
    real = mesh.drawn
    mesh.drawn = lambda *a: made.append(1) or real(*a)
    try:
        for step in range(3):                               # a global grid: the mesh route
            z = np.cos(np.deg2rad(lon2)) + step
            z[5, 5] = np.nan                                # the same gap every step
            d = _layer("filled", lon2, lat2, z)
            assert fields.as_projected_grid is not None
            mr.build_figure(TS.STATE, [d], 400, 300, 100.0, {})
        assert len(made) == 1, made
        z[6, 6] = np.nan                                    # the gap moved: anew
        mr.build_figure(TS.STATE, [_layer("filled", lon2, lat2, z)], 400, 300, 100.0, {})
        assert len(made) == 2
    finally:
        mesh.drawn = real


class _Polar:
    """A stand-in north polar stereographic map (x, y from the pole)."""
    proj4_init = "+proj=stere +lat_0=90"
    x_limits = (-1.2e7, 1.2e7)
    y_limits = (-1.2e7, 1.2e7)

    def transform_points(self, src, lon, lat):
        lon, lat = np.asarray(lon, float), np.asarray(lat, float)
        r = 6.371e6 * 2 * np.tan(np.deg2rad(90 - lat) / 2)
        x, y = r * np.sin(np.deg2rad(lon)), -r * np.cos(np.deg2rad(lon))
        return np.stack([x, y, np.zeros_like(x)], -1)


def _arctic():
    """An Arctic grid around the pole (as CARRA's): its longitudes go all
    the way round, so its cells cross 180°."""
    y, x = np.mgrid[-40:41, -40:41].astype(float) * 1.0e5      # 100 km, ±4000 km
    r = np.hypot(x, y)
    lat = 90 - np.rad2deg(2 * np.arctan(r / (2 * 6.371e6)))
    lon = np.rad2deg(np.arctan2(x, -y))
    z = np.cos(np.deg2rad(lon)) * (90 - lat) / 30
    return lon, lat, z


@TS.with_fakes
def test_an_arctic_grid_on_a_polar_map_takes_the_grid_route():
    import types
    from esdtools.core import perf
    from esdtools.render import grids
    lon, lat, z = _arctic()
    assert lon.max() - lon.min() > 350, "longitudes all the way round"
    d = _layer("filled", lon, lat, z)
    ax = types.SimpleNamespace(projection=_Polar())
    notes = []
    real = perf.note
    perf.note = notes.append
    try:
        X, Y, F = grids.as_projected_grid(ax, d, False)
    finally:
        perf.note = real
    assert X.shape == lon.shape and notes == ["shading on the grid"], notes
    # On Plate Carrée the same grid jumps across the map: the triangles.
    flat = mr.build_figure(TS.STATE, [d], 400, 300, 100.0, {}).axes[0]
    assert grids.as_projected_grid(flat, d, False) is None
