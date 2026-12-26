"""A regional (curvilinear) field with missing values, drawn with the real
Cartopy and matplotlib as filled contours, contour lines and cells: a newer
matplotlib stopped on it ("z array must not contain non-finite values within
the triangulation"); the mesh now hands over only the triangles drawn."""
from __future__ import annotations

import numpy as np
import pytest

ccrs = pytest.importorskip("cartopy.crs")


def _regional():
    from esdtools.render import map_render as mr
    j, i = np.mgrid[0:40, 0:50]
    lat = 58.0 + 0.4 * j + 0.05 * i            # a tilted regional grid, like Greenland's
    lon = -60.0 + 0.6 * i - 0.15 * j
    z = np.sin(i / 5.0) + np.cos(j / 7.0)
    z[10:20, 10:25] = np.nan                   # missing over part of it
    z[0, :] = np.nan
    out = []
    for n, kind in enumerate(("filled", "contour", "gridded")):
        d = mr.LayerData(n, kind, kind, lon, lat, z=z.copy(),
                         settings=mr.settings_for(kind, {}))
        d.grid = "curvilinear"
        out.append(d)
    return out


@pytest.mark.parametrize("projection", ["PlateCarree", "LambertConformal", "Orthographic"])
def test_regional_field_with_missing_values_draws(projection):
    from esdtools.core import map_bridge as mb
    from esdtools.render import map_render as mr
    state = mb.with_projection(mb.default_state(), projection)
    rgba = mr.render(state, _regional(), 500, 400, 100.0, mr.options_for({}))
    assert rgba.shape[2] == 4


def test_on_top_draws_with_real_matplotlib():
    from esdtools.core import map_bridge as mb
    from esdtools.render import map_render as mr
    filled, contour, _cells = _regional()
    filled.settings = dict(filled.settings, draw_order="top")
    state = mb.with_projection(mb.default_state(), "PlateCarree")
    fig = mr.build_figure(state, [filled, contour], 500, 400, 100.0, mr.options_for({}))
    zs = sorted({round(a.get_zorder(), 3) for a in fig.axes[0].get_children()})
    assert 2.62 in zs, zs


def test_grid_route_draws_the_same_with_real_cartopy():
    """A regional curvilinear grid contoured on the grid itself (quicker)
    gives the picture the triangle mesh gives."""
    from esdtools.core import map_bridge as mb
    from esdtools.render import fields, grids
    from esdtools.render import map_render as mr
    state = mb.with_projection(mb.default_state(), "LambertConformal")
    filled = _regional()[0]
    images = []
    for route in (grids.as_projected_grid, lambda *a: None):
        fields.as_projected_grid = route
        try:
            images.append(mr.render(state, [filled], 500, 400, 100.0,
                                    mr.options_for({})).astype(int))
        finally:
            fields.as_projected_grid = grids.as_projected_grid
    diff = np.abs(images[0] - images[1]).max(axis=2)
    assert (diff > 40).mean() < 1e-3


def test_arctic_grid_on_a_polar_map_with_real_cartopy():
    """An Arctic grid around the pole (as CARRA's: its cells cross 180°) on a
    north polar map is contoured on the grid itself, with the triangle
    mesh's picture; on Plate Carrée it keeps the mesh."""
    from esdtools.core import map_bridge as mb
    from esdtools.core import perf
    from esdtools.render import fields, grids
    from esdtools.render import map_render as mr
    y, x = np.mgrid[-60:61, -60:61].astype(float) * 5.0e4
    r = np.hypot(x, y)
    lat = 90 - np.rad2deg(2 * np.arctan(r / (2 * 6.371e6)))
    lon = np.rad2deg(np.arctan2(x, -y))
    z = np.cos(np.deg2rad(lon)) * (90 - lat) / 20
    d = mr.LayerData(0, "filled", "ws", lon, lat, z=z, settings=mr.settings_for("filled", {}))
    d.grid = "curvilinear"
    polar = mb.with_projection(mb.default_state(), "NorthPolarStereo")
    notes = []
    real_note = perf.note
    perf.note = notes.append
    try:
        fig = mr.build_figure(polar, [d], 500, 500, 100.0, mr.options_for({}))
    finally:
        perf.note = real_note
    assert "shading on the grid" in notes, notes
    images = []
    for route in (grids.as_projected_grid, lambda *a: None):
        fields.as_projected_grid = route
        try:
            images.append(mr.render(polar, [d], 500, 500, 100.0,
                                    mr.options_for({})).astype(int))
        finally:
            fields.as_projected_grid = grids.as_projected_grid
    diff = np.abs(images[0] - images[1]).max(axis=2)
    assert (diff > 40).mean() < 1e-3
    flat = mb.with_projection(mb.default_state(), "PlateCarree")
    fig = mr.build_figure(flat, [d], 500, 300, 100.0, mr.options_for({}))
    assert grids.as_projected_grid(fig.axes[0], d, False) is None
