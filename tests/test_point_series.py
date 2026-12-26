"""core/point_series.py: what the map shows at one grid point, through time
(the Plot page's "Time series at a point"): its value at the step on the map
always the map's own, whatever the Pre-process steps in time. On the stand-in
xarray when the real one isn't installed."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import point_series as PS  # noqa: E402

# _years3: Jan 2000 .. Dec 2002, value = 10 * year index + month + lat (lat -45, 45).
MONTHS = np.tile(np.arange(1, 13), 3)
YEARS = np.repeat(np.arange(3), 12)


def _map_and_series(processing, time_index=14):
    from esdtools.render import map_render as mr
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=time_index,
                         processing=dict(processing))
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    value = float(d.z[0, 1])
    return value, PS.point_series(layer, store, (0, 1), 90.0, -45.0, value)


CASES = [
    {},
    {"anomaly": "monthly"},
    {"anomaly": "monthly", "anom_weights": "equal", "anom_start": 0, "anom_stop": 23},
    {"anomaly": "seasonal"},
    {"anomaly": "time"},
    {"scale": 2.0, "offset": 1.0, "anomaly": "monthly"},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2]},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2], "time_weights": "equal",
     "anomaly": "monthly"},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2], "anomaly": "time"},
    {"time_mean": "yearly", "time_mean_months": [1]},
    {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "anomaly": "seasonal",
     "season_ends": "keep"},
]


@pytest.mark.parametrize("processing", CASES, ids=lambda c: ",".join(f"{k}={v}" for k, v in
                                                                      c.items()) or "plain")
def test_the_step_on_the_map_is_the_maps_value(processing):
    @TS.with_xr
    def run():
        for t in (14, 25, 1):
            value, s = _map_and_series(processing, t)
            assert s.current is not None
            assert np.isclose(s.shown(), value), (processing, t, s.shown(), value)
            assert s.note == "", s.note
            assert s.map_anomaly == ("anomaly" in processing)
    run()


@TS.with_xr
def test_record_climatology_anomaly():
    value, s = _map_and_series({}, 14)                      # March 2001
    assert np.allclose(s.values, 10 * YEARS + MONTHS - 45)
    assert np.allclose(s.clim, 10 + np.arange(1, 13) - 45)     # the 3-year mean
    assert np.allclose(s.clim_std, 10.0)
    assert np.allclose(s.anomaly, 10 * (YEARS - 1))
    assert s.labels[s.current].startswith("2001-03")
    text = s.summary()
    assert "The usual March (2000–2002)" in text and "Anomaly: +0" in text, text
    assert s.csv().splitlines()[0] == "date,value,climatology,anomaly"
    assert len(s.csv().splitlines()) == 37


@TS.with_xr
def test_year_by_year_is_one_value_per_year():
    value, s = _map_and_series({"time_mean": "yearly", "time_mean_months": [12, 1, 2],
                                "time_weights": "equal"}, 13)
    assert s.kind == "yearly" and len(s.values) == 2
    assert s.labels == ["DJF 2000/01", "DJF 2001/02"] and s.current == 0
    assert np.isclose(s.values[0], 35 / 3 - 45) and np.isclose(value, s.values[0])
    assert "DJF 2000/01" in s.summary() and "usual DJF" in s.summary()


@TS.with_xr
def test_a_time_mean_marks_its_steps():
    value, s = _map_and_series({"time_mean": "range", "time_mean_start": 12,
                                "time_mean_stop": 23})
    assert s.kind == "mean" and s.current is None and s.averaged == list(range(12, 24))
    assert "time mean" in s.summary() and str(round(value, 2))[:3] in s.summary()


@TS.with_xr
def test_a_spatial_step_is_said():
    from esdtools.render import map_render as mr
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14,
                         processing={"anomaly": "zonal"})
    (d,), _p = mr.prepare_layers([layer], store)
    s = PS.point_series(layer, store, (0, 1), 90.0, -45.0, float(d.z[0, 1]))
    assert "can't follow" in s.note, s.note


@TS.with_xr
def test_no_record():
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="lat", time_index=0)
    with pytest.raises(ValueError):
        PS.point_series(layer, store, (0,), 0.0, -45.0)


def test_where_words():
    assert PS.where_words(330.0, 55.0) == "55.0°N, 30.0°W"
    assert PS.where_words(10.0, -12.5) == "12.5°S, 10.0°E"
