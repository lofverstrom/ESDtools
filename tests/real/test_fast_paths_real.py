"""float32 data stays float32 through Pre-process with the real xarray and
netCDF (units, a mask, the monthly anomaly), and gives the same values as
the float64 arithmetic did."""
from __future__ import annotations

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("netCDF4")


def test_float32_through_preprocess(tmp_path):
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(4) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    rng = np.random.default_rng(5)
    vals = (280.0 + rng.normal(0, 4, (48, 6, 8))).astype(np.float32)
    ds = xr.Dataset({"tas": (("time", "lat", "lon"), vals, {"units": "K"})},
                    coords={"time": t, "lat": np.linspace(-75, 75, 6),
                            "lon": np.linspace(0, 315, 8)})
    path = str(tmp_path / "f32.nc")
    ds.to_netcdf(path)
    store = dm.DatasetStore()
    store.open(path)
    layer = dm.LayerSpec(name="T", path=path, variable="tas", time_index=30,
                         processing={"unit_to": "degC", "anomaly": "monthly",
                                     "anom_weights": "equal", "mask_below": -1e9})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.z.dtype == np.float32, d.z.dtype
    v = vals.astype(np.float64)
    want = v[30] - v[[6, 18, 30, 42]].mean(axis=0)      # July minus the July mean
    assert np.allclose(d.z, want, atol=1e-4)


def test_chunk_cache_raised_when_files_open(tmp_path):
    """Opening a file raises netCDF4's chunk cache (so a compressed chunk
    that holds two steps is decompressed once for both)."""
    netCDF4 = pytest.importorskip("netCDF4")
    from esdtools.core import data_model as dm
    path = str(tmp_path / "c.nc")
    xr.Dataset({"a": (("time", "y", "x"), np.zeros((4, 10, 10), np.float32))}).to_netcdf(
        path, encoding={"a": {"zlib": True, "complevel": 1, "chunksizes": (2, 10, 10)}})
    dm.DatasetStore().open(path)
    assert netCDF4.get_chunk_cache()[0] >= dm.CHUNK_CACHE_MB * 1024 * 1024
