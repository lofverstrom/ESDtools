"""Tests that open a real NetCDF file. Need xarray, netCDF4 (and cftime)."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import data_model as dm  # noqa: E402

xr = pytest.importorskip("xarray")


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    pytest.importorskip("netCDF4")
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import make_sample_data
    path = tmp_path_factory.mktemp("data") / "sample.nc"
    make_sample_data.build(n_years=1, nlat=8, nlon=16, nlev=3).to_netcdf(path)
    store = dm.DatasetStore()
    info = store.open(str(path))
    yield store, info
    store.close_all()


def test_roles(sample):
    _store, info = sample
    tas, T = info.variables["tas"], info.variables["T"]
    assert (tas.time_dim, tas.level_dim, tas.y_dim, tas.x_dim) == ("time", None, "lat", "lon")
    assert T.level_dim == "lev" and T.plottable
    assert not info.variables["time_bnds"].plottable
    assert not info.variables["gw"].plottable


def test_file_summary(sample):
    _store, info = sample
    assert info.format == "NetCDF4"
    assert info.dims["lat"] == 8
    assert info.n_vars == len(info.dataset.data_vars)


def test_time_labels_from_file(sample):
    _store, info = sample
    # The time axis from the bounds (the default): the middle of June,
    # 1–30 June in the noleap calendar.
    assert info.time_from_bounds
    labels = info.time_labels("time")
    # (With a time of day: January's middle is the 16th at 12:00.)
    assert labels[5].text.startswith("1995-06-16"), labels[5].text
    # The times as stored: the 15th.
    info.set_time_from_bounds(False)
    try:
        labels = info.time_labels("time")
        assert labels[5].text == "1995-06-15"
        assert labels[5].day_of_year == 166
    finally:
        info.set_time_from_bounds(True)


def test_vector_pairing(sample):
    _store, info = sample
    assert dm.find_vector_partner("u10", info.variables) == "v10"
    assert dm.find_vector_partner("v10", info.variables) == "u10"
    assert dm.find_vector_partner("U", info.variables) == "V"
    assert dm.find_vector_partner("tas", info.variables) is None


def test_validation_and_slice(sample):
    store, info = sample
    spec = dm.LayerSpec(path=info.path, variable="T", time_index=2)
    assert any("level" in p.lower() for p in dm.layer_problems(spec, store))
    spec.level_index = 1
    assert dm.layer_problems(spec, store) == []
    assert dm.select_slice(spec, store).dims == ("lat", "lon")

    vec = dm.LayerSpec(path=info.path, variable="u10", plot_type="vector")
    assert dm.layer_problems(vec, store)
    vec.v_variable = "v10"
    u, v = dm.select_slice(vec, store)
    assert u.shape == v.shape == (8, 16)


def test_missing_file_is_a_data_error():
    with pytest.raises(dm.DataError):
        dm.DatasetStore().open("/no/such/file.nc")
