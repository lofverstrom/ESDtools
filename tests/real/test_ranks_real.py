"""The rank map (core/ranks.py) on a real NetCDF file: the map's ranks, its
record colours, and the exported reader working out the same ranks."""
from __future__ import annotations

import numpy as np


def test_rank_map_and_its_script(sample, store):
    from esdtools.core import data_model as dm
    from esdtools.export import export_code
    from esdtools.render import map_render as mr
    import xarray as xr
    store.open(sample)                          # (Load Data opens it first)
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", time_index=12 * 6 + 6,
                         processing={"time_mean": "yearly", "time_mean_months": [6, 7, 8],
                                     "rank": True})
    data, problems = mr.prepare_layers([layer], store)
    assert not problems and len(data) == 1, (problems, dm.layer_problems(layer, store))
    d = data[0]
    z = np.asarray(d.z, float)
    assert np.nanmin(z) >= 1 and np.nanmax(z) <= 8 and d.settings["range"] == "manual"
    text = "\n".join(export_code.layer_loader(1, layer, store, set()))
    ns = {"np": np, "xr": xr}
    exec(text, ns)  # noqa: S102
    _lon, _lat, zs = ns["load_layer_1"]()
    assert np.array_equal(np.isnan(zs), np.isnan(z)) and np.nanmax(np.abs(zs - z)) == 0
