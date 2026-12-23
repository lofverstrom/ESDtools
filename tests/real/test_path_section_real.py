"""A Section along a path (core/path_section.py) on a real NetCDF file: a
line of tas along a path, against xarray's own interpolation, and the plot
drawn with the corners named along the top."""
from __future__ import annotations

import numpy as np


def test_line_along_a_path(sample, store):
    import xarray as xr
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    store.open(sample)
    pts = [[-60.0, -30.0], [20.0, 10.0], [100.0, 40.0]]
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", view="section",
                         axes={"x": "path", "y": ""}, time_index=3,
                         where={"mode": "path", "points": pts})
    data, problems = mr.prepare_layers([layer], store)
    assert not problems and len(data) == 1, (problems, dm.layer_problems(layer, store))
    d = data[0]
    assert d.view == "line" and d.xaxis.dim == "path" and len(d.xaxis.ticks) == 3
    # xarray's bilinear interpolation at the same samples (longitudes 0..360 there).
    from esdtools.core import path_section as PS
    lon, lat, dist, _c = PS.densify(pts, PS._grid_step_km(
        store.get(sample).variables["tas"], store.get(sample).dataset))
    raw = xr.open_dataset(sample)["tas"].isel(time=3)
    want = raw.interp(lat=xr.DataArray(lat, dims="p"),
                      lon=xr.DataArray(lon % 360.0, dims="p")).values
    ok = np.isfinite(want)
    assert np.allclose(np.asarray(d.z)[ok], want[ok], atol=1e-3)


def test_section_figure(sample, store, tmp_path):
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    store.open(sample)
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", view="section",
                         axes={"x": "path", "y": "time"}, time_index=0,
                         where={"mode": "path", "points": [[0.0, -60.0], [0.0, 60.0]]})
    data, problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    path = str(tmp_path / "section.png")
    mr.save(path, {"projection": "PlateCarree", "params": {}, "zoom": 1.0, "ox": 0.0,
                   "oy": 0.0, "content": {}}, data, 6.0, 4.0, 60, {"thin": False})
    import os
    assert os.path.getsize(path) > 2000
