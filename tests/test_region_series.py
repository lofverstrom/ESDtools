"""core/region_series.py: a region's area mean through time (the Plot
page's "Time series of a region"): the cells' areas as weights, the box on
the grid (across the date line too), the masks, and the step on the map
equal to the map's own area mean over the box, whatever the Pre-process
steps in time. On the stand-in xarray when the real one isn't installed."""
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
from esdtools.core import region_series as RS  # noqa: E402

YEAR = np.repeat(np.arange(3), 12)
MONTH = np.tile(np.arange(1, 13), 3)


def _data(lon_weight=0.0):
    """Three years, monthly, on 4 latitudes x 4 longitudes: value = 10 * year
    + month + lat / 10 + lon_weight * lon."""
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    lat = np.array([-60.0, -20.0, 20.0, 60.0])
    lon = np.array([0.0, 90.0, 180.0, 270.0])
    vals = (10.0 * YEAR + MONTH)[:, None, None] + lat[None, :, None] / 10.0 \
        + lon_weight * lon[None, None, :]
    return TS.DS({
        "time": TS.DA(t, ("time",), {"axis": "T"}),
        "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"}),
        "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"}),
        "tas": TS.DA(vals, ("time", "lat", "lon"), {"units": "K"}),
    })


def _run(processing, box, time_index=14, lon_weight=0.0, name=""):
    from esdtools.render import map_render as mr
    store = TS._Store(_data(lon_weight))
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=time_index,
                         processing=dict(processing))
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    return RS.region_series(layer, store, box, map_layer=d, name=name), d, layer, store


@TS.with_xr
def test_weighted_by_area_over_the_box():
    s, d, layer, store = _run({}, (-180, 180, -90, 90))
    # Rows at ±20 count cos(20)/cos(60) times the ones at ±60, but the field
    # is symmetric in latitude: the mean is 10 * year + month.
    assert np.allclose(s.values, 10 * YEAR + MONTH)
    assert s.points == 16 and s.region_words() == "180°W–180°E, 90°S–90°N"
    north, *_ = _run({}, (-180, 180, 10, 90))
    w = np.cos(np.deg2rad([20.0, 60.0]))
    want = 10 * YEAR + MONTH + (2.0 * w[0] + 6.0 * w[1]) / w.sum()
    assert np.allclose(north.values, want), "the bigger cells at 20°N count more"
    assert north.points == 8


@TS.with_xr
def test_a_one_point_box_is_the_points_series():
    s, d, layer, store = _run({"anomaly": "monthly"}, (80, 100, 15, 25))
    p = PS.point_series(layer, store, (2, 1), 90.0, 20.0)
    assert s.points == 1
    assert np.allclose(s.values, p.values) and np.allclose(s.anomaly, p.anomaly)


@TS.with_xr
def test_across_the_date_line():
    s, *_ = _run({}, (170, 200, -90, 90), lon_weight=0.01)       # 180 only
    assert s.points == 4 and np.allclose(s.values, 10 * YEAR + MONTH + 1.8)
    s2, *_ = _run({}, (-100, 10, -90, 90), lon_weight=0.01)     # 270 (= -90) and 0
    assert s2.points == 8 and np.allclose(s2.values, 10 * YEAR + MONTH + 1.35)


CASES = [
    {},
    {"anomaly": "monthly"},
    {"anomaly": "time"},
    {"scale": 2.0, "offset": 1.0, "anomaly": "seasonal"},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2]},
    {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "anomaly": "monthly"},
    {"region_on": True, "region_lat0": 0, "region_lat1": 90, "region_lon0": -180,
     "region_lon1": 180, "region_keep": "inside"},
    {"mask_below": 12.0},
]


@pytest.mark.parametrize("processing", CASES, ids=lambda c: ",".join(f"{k}={v}" for k, v in
                                                                      c.items()) or "plain")
def test_the_step_on_the_map_is_the_maps_area_mean(processing):
    @TS.with_xr
    def run():
        for t in (14, 25):
            s, d, *_ = _run(processing, (-180, 180, -90, 90), t)
            assert s.current is not None
            assert s.map_value is not None
            if "mask_below" in processing:
                continue                       # (the mask changes from step to step)
            assert np.isclose(s.shown(), s.map_value), (processing, t, s.shown(), s.map_value)
            assert s.note == "", s.note
    run()


@TS.with_xr
def test_masks_and_words():
    s, *_ = _run({"region_on": True, "region_lat0": 0, "region_lat1": 90,
                  "region_lon0": -180, "region_lon1": 180, "region_keep": "inside"},
                 (-180, 180, -90, 90), name="Everywhere")
    assert s.points == 8, "the Pre-process region keeps the north only"
    assert s.region_words().startswith("Everywhere (")
    assert s.csv().startswith("# Area mean over Everywhere")
    cut, *_ = _run({"mask_below": 12.0}, (-180, 180, -90, 90))
    assert np.isnan(cut.values[0]) or cut.values[0] >= 12.0
    with pytest.raises(ValueError):
        _run({}, (100, 110, -10, 10))           # no grid point in it
    with pytest.raises(ValueError):
        _run({}, (0, 0, 0, 0))                  # not a box


@TS.with_xr
def test_trend_per_decade():
    s, *_ = _run({}, (-180, 180, -90, 90))
    rate, p, n = s.trend()
    # 10 a year, in steps of a year, on top of the seasonal cycle: close to
    # 100 per decade (a fitted line through steps is a little less steep).
    assert 80.0 < rate < 105.0 and p < 0.01 and n == 36
    assert s.trend_words().startswith("Trend +89") and "significant at 95 %" in s.trend_words()


def test_reading_in_ranges():
    assert RS._runs(np.array([0, 1, 2, 7, 8])) == [slice(0, 3), slice(7, 9)]
    assert RS._runs(np.array([5])) == [slice(5, 6)]
    # Whole pieces of the file along time; never more steps than there are.
    assert RS._steps_per_read(840, 1000, 12) % 12 == 0
    assert RS._steps_per_read(840, 10_000_000, 12) == 12, "one piece, even if big"
    assert RS._steps_per_read(840, 10_000_000, 1) == 1
    assert RS._steps_per_read(5, 10, 1) == 5


@TS.with_xr
def test_read_joins_two_runs_and_picks_scattered_points():
    ds = _data(lon_weight=1.0)
    da = ds["tas"]
    vals = RS._read(da, {"lon": np.array([0, 3]), "lat": slice(0, 4)}, "time", 0, 2,
                    ["time", "lat", "lon"])
    assert vals.shape == (2, 4, 2) and vals.dtype == np.float32
    assert np.allclose(vals[0, 0], [1 + -6.0 + 0.0, 1 - 6.0 + 270.0])
    picked = RS._read(da, {"lon": np.array([0, 2, 3]), "lat": slice(1, 2)}, "time", 3, 4,
                      ["time", "lat", "lon"])
    assert np.allclose(picked[0, 0], [4 - 2.0 + 0.0, 4 - 2.0 + 180.0, 4 - 2.0 + 270.0])


def test_worker_processes_only_when_worth_it(tmp_path):
    big = 10 ** 9
    f = tmp_path / "x.nc"
    f.write_bytes(b"CDF")
    assert RS._parallel_ok(str(f), 10, 10) == 0, "small: read here"
    assert RS._parallel_ok("https://x/dodsC/a.nc", big, 1) == 0, "web: read here"
    assert RS._parallel_ok(str(tmp_path / "*.nc"), big, 1) == 0, "several files: here"
    import os
    want = 0 if (os.cpu_count() or 1) < 2 else min(RS.PARALLEL_MAX_WORKERS,
                                                   (os.cpu_count() or 1) - 1)
    assert RS._parallel_ok(str(f), big, 1) == want


@TS.with_xr
def test_worker_reads_as_here():
    ds = _data(lon_weight=0.5)
    sel = {"lat": slice(0, 4), "lon": np.array([0, 1, 3])}
    live = np.arange(12)
    wl = np.linspace(1.0, 2.0, 12)
    RS._W.update(ds=ds, names=["tas"], sel=sel, time_dim="time",
                 order=["time", "lat", "lon"], live=live, wl=wl, scale=1.0, offset=0.0,
                 cut_p=None, shape=tuple(ds["tas"].shape))
    t0, means = RS._worker_means(4, 9)
    vals = RS._read(ds["tas"], sel, "time", 4, 9, ["time", "lat", "lon"])
    assert t0 == 4 and np.allclose(means, RS._means(vals, live, wl, 1.0, 0.0, None))
    RS._W.clear()
