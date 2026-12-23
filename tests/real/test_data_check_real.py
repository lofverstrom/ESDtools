"""The data check (core/data_check.py) on real NetCDF files: nothing said
about a clean file; a file with the usual troubles (an unmarked fill value,
radians without units, monthly means stamped at the month's end, a repeated
step) found, and each fix doing what it says when the file is read."""
from __future__ import annotations

import numpy as np
import pytest


def test_clean_sample_has_nothing(sample, store):
    from esdtools.core import data_check as C
    C.forget()
    info = store.open(sample)
    for name in ("tas", "u", "v"):
        found = C.check(info, info.variables[name])
        assert found == [], (name, [f.text for f in found])


def _bad_file(path):
    import xarray as xr
    nt, lat, lon = 36, np.linspace(-80.0, 80.0, 9), np.arange(0.0, 360.0, 30.0)
    # Monthly means stamped at the end: 1 February 2000 ... 1 January 2003; one repeated.
    t = [np.datetime64(f"{2000 + (m // 12)}-{m % 12 + 1:02d}-01") for m in range(1, nt + 1)]
    t[10] = t[9]
    tas = 270.0 + 20.0 * np.cos(np.deg2rad(lat))[None, :, None] + 0 * lon[None, None, :] \
        + np.zeros((nt, 1, 1))
    tas[:, 0, :] = -999.0                       # a fill value no one marked
    ds = xr.Dataset(
        {"tas": (("time", "lat", "lon"), tas.astype("float32"), {"units": "K"})},
        coords={"time": ("time", np.array(t, dtype="datetime64[ns]")),
                "lat": ("lat", np.deg2rad(lat)), "lon": ("lon", np.deg2rad(lon))})
    ds.to_netcdf(path, encoding={"tas": {"_FillValue": None}, "lat": {"_FillValue": None},
                                 "lon": {"_FillValue": None}})


def test_troubles_found_and_fixed(store, tmp_path):
    pytest.importorskip("xarray")
    pytest.importorskip("netCDF4")
    from esdtools.core import data_check as C
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    path = str(tmp_path / "bad.nc")
    _bad_file(path)
    C.forget()
    info = store.open(path)
    var = info.variables["tas"]
    found = {f.key: f for f in C.check(info, var)}
    assert {"fill", "radians", "time_repeat", "time_stamp"} <= set(found), list(found)
    assert found["fill"].fix == {"mask_equal": [-999.0]}
    layer = dm.LayerSpec(name="T", path=path, variable="tas", time_index=5)
    for key in ("fill", "radians"):
        layer.processing = C.apply_fix(layer.processing, found[key], var)
    info.set_time_shift(found["time_stamp"].fix["time_shift_days"])
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert np.isnan(d.z[0]).all() and np.isfinite(d.z[1:]).all(), "the fill value hidden"
    assert abs(np.nanmax(d.lat) - 80.0) < 1e-6, "degrees"
    assert d.when.startswith("2000-06"), d.when       # step 6: June, moved back
