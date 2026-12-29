"""Sections, Hovmöllers, averages: slicing.py's reductions, on a stand-in
xarray (tests/fake_xr.py) when the real one isn't installed."""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

try:
    import xarray as xr  # noqa: F401
    REAL = True
except ImportError:
    REAL = False
    import fake_xr


def with_xr(test):
    """The stand-in xarray only while the test runs (the other tests must
    see that xarray isn't there)."""
    import functools

    @functools.wraps(test)
    def run(*a, **k):
        if REAL:
            return test(*a, **k)
        before = sys.modules.get("xarray")
        sys.modules["xarray"] = fake_xr
        try:
            return test(*a, **k)
        finally:
            if before is None:
                sys.modules.pop("xarray", None)
            else:
                sys.modules["xarray"] = before
    return run

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess  # noqa: E402
from esdtools.core import slicing  # noqa: E402

if REAL:
    import xarray as X

    def DA(values, dims, attrs=None):
        return X.Variable(dims, np.asarray(values), attrs or {})

    def DS(variables):
        coords = {k: v for k, v in variables.items() if len(v.dims) == 1 and v.dims[0] == k}
        data = {k: v for k, v in variables.items() if k not in coords}
        return X.Dataset(data, coords=coords)
else:
    def DA(values, dims, attrs=None):
        return fake_xr.DataArray(values, dims, attrs)

    def DS(variables):
        return fake_xr.Dataset(variables)


class _Store:
    def __init__(self, ds):
        self.info = dm.DatasetInfo("f.nc", ds, "netcdf")
        for name in ds.variables:
            self.info.variables[name] = dm.describe_variable(ds, name)

    def open(self, path):
        return self.info

    get = open


def _moc():
    t = np.array(["2000-01-15", "2000-02-15", "2000-03-15"], dtype="datetime64[ns]")
    lat = np.linspace(-30, 60, 7)
    z = np.array([5.0, 50, 200, 1000, 3000])
    vals = np.zeros((3, 2, 3, 5, 7))
    for ti in range(3):
        for r in range(2):
            for c in range(3):
                vals[ti, r, c] = ti * 100 + r * 10 + c + z[:, None] * 0 + lat[None, :] * 0.001
    return DS({
        "time": DA(t, ("time",), {"axis": "T"}),
        "lat_aux_grid": DA(lat, ("lat_aux_grid",), {"units": "degrees_north"}),
        "moc_z": DA(z, ("moc_z",), {"units": "m", "positive": "down", "long_name": "depth"}),
        "transport_reg": DA(np.arange(2.0), ("transport_reg",)),
        "moc_comp": DA(np.arange(3.0), ("moc_comp",)),
        "MOC": DA(vals, ("time", "transport_reg", "moc_comp", "moc_z", "lat_aux_grid"),
                  {"units": "Sverdrups"}),
    })


@with_xr
def test_moc_section_with_picks_and_means():
    store = _Store(_moc())
    var = store.info.variables["MOC"]
    assert not var.plottable and var.section_ok            # not a map, but a section
    layer = dm.LayerSpec(path="f.nc", variable="MOC", view="section", time_index=2,
                         axes={"x": "lat_aux_grid", "y": "moc_z"},
                         picks={"transport_reg": {"how": "one", "index": 1},
                                "moc_comp": {"how": "all"}})
    assert dm.layer_problems(layer, store) == []
    sl = slicing.read(layer, store)
    assert sl.axes == ("moc_z", "lat_aux_grid")
    vals = np.asarray(sl.data.values)
    assert vals.shape == (5, 7)
    # time 2, region 1, mean over components 0..2 (equal widths) = 200 + 10 + 1
    assert np.allclose(vals[:, 0] - np.asarray(store.info.dataset["lat_aux_grid"].values)[0]
                       * 0.001, 211.0)
    axis = slicing.axis_for(store.info, var, "moc_z", sl.data)
    assert axis.down and "depth" in axis.label
    # Stepping moves it (time taken at one step) ...
    assert dm.moves_in_time(layer, var)
    # ... unless time is averaged.
    layer.processing = {"time_mean": "all"}
    assert not dm.moves_in_time(layer, var)
    sl = slicing.read(layer, store)
    # 31, 29 (2000 is a leap year) and 31 days: weighted by days in month
    expect = (31 * 11 + 29 * 111 + 31 * 211) / 91.0
    assert np.allclose(np.asarray(sl.data.values)[0, 0] - (-30 * 0.001), expect)
    assert any("days in each month" in n for n in sl.notes)


def _t4():
    t = np.array([f"2001-{m:02d}-15" for m in range(1, 13)], dtype="datetime64[ns]")
    lev = np.array([1000.0, 500, 200])
    lat = np.array([-45.0, -15, 15, 45])
    lon = np.array([0.0, 90, 180, 270])
    vals = (np.arange(12)[:, None, None, None] * 1.0 + lev[None, :, None, None] * 0
            + lat[None, None, :, None] + lon[None, None, None, :] * 0.01)
    return DS({
        "time": DA(t, ("time",), {"axis": "T"}),
        "lev": DA(lev, ("lev",), {"units": "hPa", "positive": "down"}),
        "lat": DA(lat, ("lat",), {"units": "degrees_north"}),
        "lon": DA(lon, ("lon",), {"units": "degrees_east"}),
        "ta": DA(vals, ("time", "lev", "lat", "lon"), {"units": "K"}),
    })


@with_xr
def test_hovmoller_region_mean_is_area_weighted():
    store = _Store(_t4())
    layer = dm.LayerSpec(path="f.nc", variable="ta", view="hovmoller", axes={"y": "lev"},
                         where={"mode": "region", "lat0": -50, "lat1": 50, "lon0": -10,
                                "lon1": 100})
    assert dm.layer_problems(layer, store) == []
    sl = slicing.read(layer, store)
    assert sl.axes == ("lev", "time")
    vals = np.asarray(sl.data.values)
    lat = np.array([-45.0, -15, 15, 45])
    w = np.cos(np.deg2rad(lat))                       # equal row widths here
    expect_lat = (w * lat).sum() / w.sum()             # 0 by symmetry
    expect = np.arange(12) + expect_lat + np.mean([0.0, 0.9])     # lon 0 and 90 in the box
    assert np.allclose(vals[0], expect)
    assert any("area-weighted" in n for n in sl.notes)
    assert not dm.moves_in_time(layer, store.info.variables["ta"])


@with_xr
def test_hovmoller_anomaly_from_the_time_mean():
    """Pre-process › Anomaly › Remove the time mean, with time along an axis:
    each row minus its mean along time (it used to be left as it was)."""
    from esdtools.render import map_render as mr
    store = _Store(_t4())
    layer = dm.LayerSpec(path="f.nc", variable="ta", view="hovmoller", axes={"y": "lev"},
                         where={"mode": "region", "lat0": -50, "lat1": 50, "lon0": -10,
                                "lon1": 100},
                         processing={"anomaly": "time", "anom_weights": "equal"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    raw = np.asarray(slicing.read(layer, store).data.values, float)
    want = raw - raw.mean(axis=1, keepdims=True)
    assert np.allclose(d.z, want), (d.z[0][:4], want[0][:4])
    assert "time mean" in d.steps, d.steps


@with_xr
def test_point_and_zonal_mean_and_months():
    store = _Store(_t4())
    layer = dm.LayerSpec(path="f.nc", variable="ta", view="hovmoller", axes={"y": ""},
                         where={"mode": "point", "lat": 14, "lon": 175})
    sl = slicing.read(layer, store)
    assert sl.axes == ("time",)                       # a time series: a line
    assert np.allclose(np.asarray(sl.data.values)[:3], np.array([0, 1, 2]) + 15 + 1.8)
    # A zonal-mean section, DJF mean, days-weighted.
    layer = dm.LayerSpec(path="f.nc", variable="ta", view="section",
                         axes={"x": "lat", "y": "lev"},
                         processing={"zonal_mean": True, "time_mean": "months",
                                     "time_mean_months": [12, 1, 2]})
    sl = slicing.read(layer, store)
    vals = np.asarray(sl.data.values)
    assert vals.shape == (3, 4)
    djf = (31 * 0 + 28 * 1 + 31 * 11) / 90.0
    assert np.allclose(vals[0], djf + np.array([-45.0, -15, 15, 45]) + np.mean([0, .9, 1.8, 2.7]))
    assert any("DJF" in n for n in sl.notes)


def test_region_mask_and_area_weights():
    p = preprocess.settings({"region_on": True, "region_lat0": 0, "region_lat1": 30,
                             "region_lon0": 150, "region_lon1": -150})
    lon = np.array([140.0, 160, 179, -170, -140])
    lat = np.array([10.0, -10])
    keep = preprocess.region_keep(lon, lat, p, (2, 5))
    assert keep.tolist() == [[False, True, True, True, False], [False] * 5]
    # Uneven rows (a Gaussian grid): each row's band of the sphere, its edges
    # half way to the neighbours (the end rows as wide as the step beside them,
    # never past a pole): -90..-30, -30..5, 5..15, 15..25.
    w = preprocess.lat_weights(np.array([-60.0, 0, 10, 20]))
    assert np.allclose(w, np.diff(np.sin(np.deg2rad([-90.0, -30, 5, 15, 25]))))
    whole = preprocess.lat_weights(np.linspace(-89.5, 89.5, 180))
    assert np.isclose(whole.sum(), 2.0)                     # the whole sphere
    # A curvilinear grid's worked-out areas shrink towards the pole.
    lat2 = np.repeat(np.array([0.0, 30, 60])[:, None], 4, axis=1)
    lon2 = np.repeat(np.array([0.0, 10, 20, 30])[None, :], 3, axis=0)
    a = preprocess.curvilinear_areas(lon2, lat2)
    assert a[0, 1] > a[1, 1] > a[2, 1] > 0


@with_xr
def test_prepare_and_draw_a_section_and_a_time_mean_map():
    from esdtools.render import map_render as mr
    store = _Store(_t4())
    sec = dm.LayerSpec(name="S", path="f.nc", variable="ta", view="section",
                       axes={"x": "lat", "y": "lev"},
                       processing={"zonal_mean": True, "unit_to": "degC"})
    line = dm.LayerSpec(name="L", path="f.nc", variable="ta", view="hovmoller", axes={"y": ""},
                        where={"mode": "region", "lat0": -90, "lat1": 90, "lon0": -180,
                               "lon1": 180})
    mp = dm.LayerSpec(name="M", path="f.nc", variable="ta", level_index=0,
                      processing={"time_mean": "all", "region_on": True, "region_lat0": 0,
                                  "region_lat1": 90, "region_lon0": -180, "region_lon1": 180})
    datas, problems = mr.prepare_layers([sec, line, mp], store)
    assert not problems, problems
    s, l_, m = datas
    assert s.view == "section" and s.z.shape == (3, 4) and s.units in ("°C", "degC")
    assert np.allclose(s.z[0], 0 + np.array([-45.0, -15, 15, 45]) + 1.35 - 273.15)
    assert s.yaxis.down and "zonal mean" in s.steps
    assert l_.view == "line" and l_.kind == "line" and l_.z.shape == (12,)
    assert l_.xaxis.is_time and 2001 < l_.lon[0] < 2001.1
    assert m.view == "map" and m.z.shape == (4, 4)
    # time mean of 0..11 weighted by days in month (2001: not a leap year)
    days = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], float)
    tmean = (np.arange(12) * days).sum() / days.sum()
    assert np.isnan(m.z[0, 0]) and np.isnan(m.z[1, 0])      # south of the equator: masked
    assert np.allclose(m.z[2, 0], tmean + 15)
    assert "time mean" in m.when
    # Sections and lines draw (no map needed).
    rgba = mr.render({}, [s], 500, 300, 100.0, {})
    assert rgba.shape == (300, 500, 4)
    rgba = mr.render({}, [l_], 500, 300, 100.0, {})
    assert rgba.shape == (300, 500, 4)


def test_ticks_follow_a_narrower_range():
    from esdtools.render import map_render as mr
    ticks = np.array([-10.0, -5, 0, 5, 10])
    assert mr.ticks_in_range(ticks, np.linspace(-6, 6, 13)).tolist() == [-5.0, 0.0, 5.0]
    assert mr.ticks_in_range(ticks, np.linspace(1, 4, 7)) is None      # too few: automatic


@with_xr
def test_singleton_level_and_depth_in_metres():
    z = np.array([500.0])
    ds = DS({"z_t": DA(z, ("z_t",), {"units": "centimeters", "positive": "down"}),
             "lat": DA(np.array([0.0, 10.0]), ("lat",), {"units": "degrees_north"}),
             "lon": DA(np.array([0.0, 10.0, 20.0]), ("lon",), {"units": "degrees_east"}),
             "SST": DA(np.ones((1, 2, 3)), ("z_t", "lat", "lon"), {"units": "degC"})})
    store = _Store(ds)
    var = store.info.variables["SST"]
    assert var.level_dim == "z_t" and var.size_of("z_t") == 1
    assert len(dm.dim_labels(store.info, var, "z_t")) == 1
    layer = dm.LayerSpec(path="f.nc", variable="SST")
    assert dm.layer_problems(layer, store) == []                         # nothing to choose
    layer.level_index = 5
    assert dm.layer_problems(layer, store)                               # no level 6
    p = {"dim_scale": {"z_t": {"factor": 0.01, "units": "m"}}}
    assert dm.dim_labels(store.info, var, "z_t", p)[0].startswith("5")
    assert preprocess.dim_targets("centimeters")["m"] == 0.01


def _years3():
    """Three years of monthly data: value = 10 * year index + month (1-12),
    plus latitude, so each month's climatology is 10 + month + lat."""
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    lat = np.array([-45.0, 45.0])
    lon = np.array([0.0, 90.0, 180.0])
    year = np.repeat(np.arange(3), 12)
    month = np.tile(np.arange(1, 13), 3)
    vals = (10.0 * year + month)[:, None, None] + lat[None, :, None] + lon[None, None, :] * 0
    return DS({
        "time": DA(t, ("time",), {"axis": "T"}),
        "lat": DA(lat, ("lat",), {"units": "degrees_north"}),
        "lon": DA(lon, ("lon",), {"units": "degrees_east"}),
        "tas": DA(vals, ("time", "lat", "lon"), {"units": "K"}),
    })


@with_xr
def test_monthly_climatology_steps_through_its_months():
    from esdtools.core import timeline
    from esdtools.render import map_render as mr
    store = _Store(_years3())
    var = store.info.variables["tas"]
    assert slicing.season_order([1, 2, 12]) == [12, 1, 2]
    assert slicing.season_order([11, 12, 1, 2, 3]) == [11, 12, 1, 2, 3]
    layer = dm.LayerSpec(name="C", path="f.nc", variable="tas", time_index=13,
                         processing={"time_mean": "monthly",
                                     "time_mean_months": list(range(1, 13)),
                                     "time_weights": "equal"})
    assert dm.moves_in_time(layer, var)
    steps, labels, dated = slicing.shown_steps(layer, var, store.info)
    assert steps == list(range(12)) and labels[0] == "January" and not dated
    # Step 13 is February 2001: the bar is at February, the mean of the 3 Februaries.
    (t,) = timeline.layer_times([layer], store)
    assert (t.count, t.index, t.labels[t.index]) == (12, 1, "February")
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert np.allclose(d.z[0], 10.0 + 2 - 45)                  # years 0, 10, 20: mean 10
    assert "February in 3 years, 2000–2002" in d.when
    # One step on: March (the layer's own step becomes the first March).
    timeline.apply_delta([layer], [t], 1)
    assert layer.time_index == 2
    # DJF: three steps, December first; the base period is the last two years.
    layer.processing.update(time_mean_months=[12, 1, 2], time_mean_start=12)
    layer.time_index = 0                         # January 2000: before the base period
    (t,) = timeline.layer_times([layer], store)
    assert t.labels == ["December", "January", "February"] and t.index == 1
    assert t.steps == [23, 12, 13]
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.allclose(d.z[0], 15.0 + 1 - 45)                  # years 10, 20: mean 15


@with_xr
def test_anomaly_from_the_monthly_climatology():
    from esdtools.core import timeline
    from esdtools.render import map_render as mr
    store = _Store(_years3())
    layer = dm.LayerSpec(name="A", path="f.nc", variable="tas", time_index=26,
                         processing={"anomaly": "monthly"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    # March 2002 (20 + 3) minus the March mean (10 + 3): 10 everywhere.
    assert np.allclose(d.z, 10.0) and "monthly climatology" in d.label
    # Every step: the bar visits all 36; a base period of the first two years.
    (t,) = timeline.layer_times([layer], store)
    assert t.count == 36 and t.steps is None
    layer.processing.update(anom_start=0, anom_stop=23)
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.allclose(d.z, 15.0)                              # 23 - (3 + 13) / 2
    # A season's months only: the bar visits the 9 DJF steps.
    layer.processing["anom_months"] = [12, 1, 2]
    (t,) = timeline.layer_times([layer], store)
    assert t.count == 9 and t.steps[:3] == [0, 1, 11] and t.index == 8   # March 2002 -> Dec 2002


@with_xr
def test_monthly_anomaly_along_a_time_axis():
    from esdtools.render import map_render as mr
    store = _Store(_years3())
    line = dm.LayerSpec(name="H", path="f.nc", variable="tas", view="hovmoller",
                        axes={"y": ""}, where={"mode": "point", "lat": 40, "lon": 0},
                        processing={"anomaly": "monthly"})
    (d,), problems = mr.prepare_layers([line], store)
    assert not problems, problems
    assert np.allclose(d.z, np.repeat([-10.0, 0.0, 10.0], 12))    # each year minus the mean
    line.processing["anom_months"] = [12, 1, 2]                    # DJF only: the rest left out
    (d,), _p = mr.prepare_layers([line], store)
    assert np.isnan(d.z[2]) and d.z[11] == -10.0 and np.isfinite(d.z).sum() == 9


@with_xr
def test_time_mean_minus_a_season_climatology():
    """Averages and Anomaly together: a DJF (or ANN) mean minus the JJA climatology."""
    from esdtools.render import map_render as mr
    store = _Store(_years3())
    layer = dm.LayerSpec(name="A", path="f.nc", variable="tas", time_index=5,
                         processing={"time_mean": "months", "time_mean_months": [12, 1, 2],
                                     "time_weights": "equal", "anomaly": "monthly",
                                     "anom_months": [6, 7, 8], "anom_weights": "equal"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    # DJF over 3 years: 10 + 5; the JJA climatology: 10 + 7.
    assert np.allclose(d.z, -2.0), d.z
    assert "minus the JJA climatology" in d.label, d.label
    layer.processing["time_mean_months"] = list(range(1, 13))
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.allclose(d.z, 16.5 - 17.0)
    # A base period of the first two years: JJA 5 + 7.
    layer.processing.update(time_mean_months=[12, 1, 2], anom_start=0, anom_stop=23)
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.allclose(d.z, 15.0 - 12.0)
    idx, words = slicing.time_steps(layer, store.info.variables["tas"], store.info,
                                    dict(slicing.preprocess.settings(layer.processing),
                                         time_mean="clim_months"))
    assert idx == [5, 6, 7, 17, 18, 19] and "JJA" in words, (idx, words)


def test_dates_moved_by_days():
    """Pre-process: Calendar. Monthly means stamped on the 1st of the next
    month move back 15 days into their own month; the months follow."""
    t = np.array(["2000-02-01", "2000-03-01", "2000-04-01"], dtype="datetime64[ns]")
    moved = dm.shift_times(t, -15)
    assert str(moved[0])[:10] == "2000-01-17" and moved.dtype == t.dtype
    assert np.allclose(dm.shift_times(np.array([31.0, 59.0]), -15, "days since 2000-01-01"),
                       [16.0, 44.0])
    assert np.allclose(dm.shift_times(np.array([24.0]), -0.5, "hours since 2000-01-01"), [12.0])
    try:
        dm.shift_times(np.array([1.0]), 1, "months since 2000-01-01")
        raise AssertionError("months can't be moved by days")
    except ValueError:
        pass


@with_xr
def test_file_dates_moved_and_layers_follow():
    from esdtools.core.steps import calendar
    t = np.array([f"2000-{m:02d}-01" for m in range(2, 13)] + ["2001-01-01"],
                 dtype="datetime64[ns]")
    lat, lon = np.array([0.0, 10.0]), np.array([0.0, 10.0, 20.0])
    ds = DS({"time": DA(t, ("time",), {"axis": "T"}),
             "lat": DA(lat, ("lat",), {"units": "degrees_north"}),
             "lon": DA(lon, ("lon",), {"units": "degrees_east"}),
             "tas": DA(np.zeros((12, 2, 3)), ("time", "lat", "lon"), {"units": "K"})})
    store = _Store(ds)
    info = store.info
    var = info.variables["tas"]
    assert info.time_labels("time")[0].text.startswith("2000-02-01")
    before = dm.time_axis_key(info.path)
    assert info.set_time_shift(-15) == -15
    assert info.time_labels("time")[0].text.startswith("2000-01-17")
    assert dm.time_axis_key(info.path) == before + 1, "data read before is told apart"
    assert list(slicing.step_months(info, var)) == list(range(1, 13)), "January first"
    # A layer of the file takes the file's shift; a saved layer puts its own back.
    spec = dm.LayerSpec(path="f.nc", variable="tas")
    assert not calendar.match_file(spec, info)
    assert spec.processing["time_shift_days"] == -15
    saved = dm.LayerSpec(path="f.nc", variable="tas", processing={"time_shift_days": -10})
    assert calendar.match_file(saved, info) and info.time_shift_days == -10
    info.set_time_shift(0)
    assert info.time_labels("time")[0].text.startswith("2000-02-01")
