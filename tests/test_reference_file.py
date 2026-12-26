"""A monthly climatology made from a file, then subtracted (needs xarray and a
NetCDF writer): Pre-process > Anomaly > A field, end to end below the UI."""
import os
import sys
import tempfile

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
xr = pytest.importorskip("xarray")

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import reference as R  # noqa: E402


def test_climatology_file_and_matching():
    with tempfile.TemporaryDirectory() as tmp:
        time = np.array([np.datetime64(f"{2000 + i // 12}-{i % 12 + 1:02d}-15")
                         for i in range(36)])
        month = np.array([i % 12 for i in range(36)], float)
        data = month[:, None, None] + np.zeros((36, 2, 3))
        path = os.path.join(tmp, "tas.nc")
        xr.Dataset({"tas": (("time", "lat", "lon"), data, {"units": "K"})},
                   coords={"time": time, "lat": [0.0, 10.0], "lon": [0.0, 10.0, 20.0]}
                   ).to_netcdf(path)
        store = dm.DatasetStore()
        info = store.open(path)
        out = R.write_monthly_climatology(info, "tas", R.climatology_path(path, "tas"))
        assert out.endswith("tas_tas_monthly_clim.nc")
        cinfo = store.open(out)
        cvar = cinfo.variables["tas"]
        assert R.ref_time_dim(cvar) == "month" and cvar.size_of("month") == 12
        layer = dm.LayerSpec(path=path, variable="tas", time_index=19)     # 2001-08
        sel, how = R.selection(layer, info.variables["tas"], info, cinfo, cvar, "auto")
        assert sel == {"month": 7} and "month 8" in how
        field = np.asarray(cinfo.dataset["tas"].isel(sel).values)
        assert np.allclose(field, 7.0)          # August's mean
        store.close_all()
