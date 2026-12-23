"""Coordinates the file doesn't name as such: a staggered grid's points
(ISMIP6/CISM's usfc, vsfc on y0, x0 beside lat, lon on y1, x1) get their
own latitude and longitude, between the file's (data_model.staggered_coords);
and any variable can be drawn against latitudes and longitudes picked from
the file's variables on its grid (core/steps/coords.py)."""
import os
import tempfile

import numpy as np

from esdtools.core import data_model as dm


def test_between_points_on_the_sphere():
    lat = np.array([[10.0, 10.0], [20.0, 20.0]])
    lon = np.array([[179.0, -179.0], [179.0, -179.0]])     # across 180°
    la, lo = dm.stagger_latlon(lat, lon, (0, 1))
    assert la.shape == (1, 1) and abs(la[0, 0] - 15.0) < 0.2
    assert abs(abs(lo[0, 0]) - 180.0) < 1e-6, "the middle across 180° is 180°, not 0°"
    la, lo = dm.stagger_latlon(lat, lon % 360.0, (1,))
    assert la.shape == (2, 1) and np.allclose(lo, 180.0), "0..360 in, 0..360 out"
    # Where the file says (ISMIP6: x0 an 1/16 of the way, not halfway).
    la, _lo = dm.stagger_latlon(np.array([[0.0, 16.0]]), np.array([[0.0, 0.0]]), (1,),
                                {1: (np.array([0.0, 16.0]), np.array([1.0]))})
    assert abs(la[0, 0] - 1.0) < 0.02         # (along the chord: close enough on a grid)
    pole = np.array([[89.0, 89.0], [89.0, 89.0]])
    la, _lo = dm.stagger_latlon(pole, np.array([[0.0, 90.0], [270.0, 180.0]]), (0, 1))
    assert la[0, 0] > 89.9, "round the pole: the pole"


def _ismip(folder):
    import xarray as xr
    ny, nx = 12, 15
    x, y = np.linspace(-3e6, 3e6, nx), np.linspace(-3e6, 3e6, ny)
    X, Y = np.meshgrid(x, y)
    ds = xr.Dataset({
        "lat": (("y1", "x1"), -90 + np.hypot(X, Y) / 111e3,
                {"standard_name": "latitude", "units": "degrees"}),
        "lon": (("y1", "x1"), np.degrees(np.arctan2(X, Y)),
                {"standard_name": "longitude", "units": "degrees"}),
        "thk": (("time", "y1", "x1"), np.ones((1, ny, nx)), {"units": "m"}),
        "usfc": (("time", "y0", "x0"), np.ones((1, ny - 1, nx - 1)), {"units": "m/yr"}),
        "odd": (("j", "i"), np.ones((4, 5))),
        "gy": (("j", "i"), np.linspace(-80, -60, 20).reshape(4, 5)),
        "gx": (("j", "i"), np.linspace(0, 90, 20).reshape(4, 5)),
    }, coords={"x1": ("x1", x, {"units": "meter", "axis": "X"}),
               "y1": ("y1", y, {"units": "meter", "axis": "Y"}),
               # (as ISMIP6's files: between x1's points, not halfway)
               "x0": ("x0", x[:-1] + (x[1] - x[0]) / 16, {"units": "m"}),
               "y0": ("y0", (y[:-1] + y[1:]) / 2, {"units": "m"}),
               "time": ("time", [0.0])})
    path = os.path.join(folder, "ismip.nc")
    ds.to_netcdf(path)
    return path


def test_a_staggered_grid_and_picked_coordinates():
    import pytest
    pytest.importorskip("xarray")
    from esdtools.core.steps import coords as CS
    from esdtools.export import export_code as X
    info = dm.DatasetStore().open(_ismip(tempfile.mkdtemp()))
    u = info.variables["usfc"]
    assert u.plottable and u.grid == "curvilinear", u.reason
    assert (u.lat_name, u.lon_name, u.y_dim, u.x_dim) == ("lat_y0_x0", "lon_y0_x0", "y0", "x0")
    assert u.level_dim is None, "y0 in metres is the grid, not a level"
    lines = X._geo_coords_lines(info, u, needs := set())
    assert "stagger" in needs and any("stagger_latlon(ds['lat']" in ln for ln in lines)
    assert any("(ds['x1'].values, ds['x0'].values)" in ln for ln in lines)
    # Picked by hand: a variable drawn against bare dimensions.
    odd = info.variables["odd"]
    assert CS.unplaced(odd, info.dataset)
    lats, lons = CS.coordinate_choices(info, odd)
    assert "gy" in lats and "gx" in lons
    spec = dm.LayerSpec(path=info.path, variable="odd",
                        processing={CS.COORDS_LAT: "gy", CS.COORDS_LON: "gx"})
    assert CS.match_coords(spec, info)
    picked = info.variables["odd"]
    assert (picked.lat_name, picked.lon_name, picked.grid) == ("gy", "gx", "curvilinear")
    spec.processing = {}
    assert CS.match_coords(spec, info) and info.variables["odd"] is odd, "back as it was"
