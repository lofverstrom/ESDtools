"""Reading with the real xarray: a file, a layer's slice, a time mean, the
significance test, and reading in pieces with dask."""
from __future__ import annotations

import numpy as np
import pytest

from real_helpers import YEARS, NLAT, NLON

xr = pytest.importorskip("xarray")


def test_open_and_read_a_step(sample, store):
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    info = store.open(sample)
    assert {"tas", "u", "v"} <= set(info.variables)
    var = info.variables["tas"]
    assert var.time_dim == "time" and var.size_of("time") == YEARS * 12
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", time_index=5)
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.z.shape == (NLAT, NLON)
    want = xr.open_dataset(sample)["tas"].isel(time=5).values
    np.testing.assert_allclose(d.z, want, rtol=1e-6)


def test_time_mean_and_anomaly(sample, store):
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    store.open(sample)                          # (Load Data opens it first)
    raw = xr.open_dataset(sample)["tas"].values.astype(float)
    layer = dm.LayerSpec(name="T", path=sample, variable="tas",
                         processing={"time_mean": "all", "time_weights": "equal"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    np.testing.assert_allclose(d.z, raw.mean(axis=0), rtol=1e-5)
    layer = dm.LayerSpec(name="A", path=sample, variable="tas", time_index=30,
                         processing={"anomaly": "monthly", "anom_weights": "equal"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    np.testing.assert_allclose(d.z, raw[30] - raw[6::12].mean(axis=0), atol=1e-4)


def test_significance_as_scipy(sample, store):
    stats = pytest.importorskip("scipy.stats")
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    store.open(sample)
    half = YEARS * 6
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", processing={
        "time_mean": "range", "time_mean_start": half, "time_weights": "equal",
        "anomaly": "time", "anom_start": 0, "anom_stop": half - 1, "anom_weights": "equal",
        "sig_level": "95"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    raw = xr.open_dataset(sample)["tas"].values.astype(float)
    yearly = raw.reshape(YEARS, 12, NLAT, NLON).mean(axis=1)
    want = stats.ttest_ind(yearly[YEARS // 2:], yearly[:YEARS // 2], equal_var=False).pvalue
    np.testing.assert_allclose(d.pvalue, want, rtol=1e-5, atol=1e-6)
    lat = np.linspace(-88.0, 88.0, NLAT)
    hit = d.sig.significant()
    assert hit[np.abs(lat) < 20].mean() > 0.9          # the warmed tropics


def test_read_in_pieces(sample, monkeypatch):
    pytest.importorskip("dask")
    from esdtools.core import data_model as dm
    from esdtools.core import opening
    from esdtools.render import map_render as mr
    monkeypatch.setattr(opening, "BIG_FILE_BYTES", 0)
    monkeypatch.setattr(opening, "IN_PIECES", True)
    chunked = dm.DatasetStore()
    info = chunked.open(sample)
    assert dm.in_pieces(info.dataset)
    monkeypatch.setattr(opening, "IN_PIECES", False)
    plain = dm.DatasetStore()
    assert not dm.in_pieces(plain.open(sample).dataset)
    out = []
    for s in (chunked, plain):
        s.open(sample)
        layer = dm.LayerSpec(name="T", path=sample, variable="tas",
                             processing={"time_mean": "all"})          # weighted by length
        (d,), problems = mr.prepare_layers([layer], s)
        assert not problems, problems
        out.append(d.z)
        layer = dm.LayerSpec(name="T", path=sample, variable="tas", time_index=40)
        (d,), _p = mr.prepare_layers([layer], s)
        out.append(d.z)
    np.testing.assert_allclose(out[0], out[2], rtol=1e-6)
    np.testing.assert_allclose(out[1], out[3], rtol=1e-6)


def test_year_by_year(sample, store):
    """Averages, Year by year: each winter's DJF mean, the bar stepping through
    the winters."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    from esdtools.render import map_render as mr
    info = store.open(sample)
    layer = dm.LayerSpec(name="W", path=sample, variable="tas", time_index=13, processing={
        "time_mean": "yearly", "time_mean_months": [12, 1, 2], "time_weights": "equal"})
    steps, labels, _dated = slicing.shown_steps(layer, info.variables["tas"], info)
    assert len(steps) == YEARS - 1 and labels[0] == "DJF 1990/91", labels[:2]
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    raw = xr.open_dataset(sample)["tas"].values.astype(float)
    np.testing.assert_allclose(d.z, raw[11:14].mean(axis=0), rtol=1e-5)


@pytest.mark.parametrize("processing", [
    {"anomaly": "monthly"},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2]},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2], "anomaly": "seasonal"},
])
def test_point_series_is_what_the_map_shows(sample, store, processing):
    """Time series at a point: its value at the step on the map is the map's."""
    from esdtools.core import data_model as dm
    from esdtools.core import point_series as PS
    from esdtools.render import map_render as mr
    from esdtools.render.layer_data import probe
    store.open(sample)
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", time_index=25,
                         processing=dict(processing))
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    value, index = probe(d, -30.0, 10.0)
    s = PS.point_series(layer, store, index, -30.0, 10.0, value)
    assert np.isclose(s.shown(), value, rtol=1e-5), (s.shown(), value)
    assert s.note == "", s.note


def test_region_series_with_worker_processes(sample, store, monkeypatch):
    """A region's series read by several processes (as for a long record of a
    big region) is the one read here; and the step on the map is the map's
    own area mean."""
    from esdtools.core import data_model as dm
    from esdtools.core import region_series as RS
    from esdtools.render import map_render as mr
    store.open(sample)
    layer = dm.LayerSpec(name="T", path=sample, variable="tas", time_index=20,
                         processing={"anomaly": "monthly"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    box = (150.0, 250.0, -30.0, 40.0)                  # across the date line
    here = RS.region_series(layer, store, box, map_layer=d)
    assert np.isclose(here.shown(), here.map_value), (here.shown(), here.map_value)
    monkeypatch.setattr(RS, "PARALLEL_MIN_VALUES", 0)
    monkeypatch.setattr(RS, "CHUNK_VALUES", 2000)      # several pieces of the record
    monkeypatch.setattr(RS, "_parallel_ok", lambda path, n, points: 2)
    used = []
    real = RS._read_parallel

    def spy(workers, ranges, init_args):
        got = real(workers, ranges, init_args)
        used.append(got is not None)
        return got
    monkeypatch.setattr(RS, "_read_parallel", spy)
    there = RS.region_series(layer, store, box, map_layer=d)
    assert used == [True], "read by the worker processes"
    np.testing.assert_allclose(there.values, here.values, rtol=1e-6)
