"""The data check on Load Data (core/data_check.py): fill values left in,
values out of a sensible range or in other units, repeated, backward and
missing time steps, month-end stamps, unreadable calendars, radians; and
each fix through Pre-process doing what it says."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from esdtools.core import data_check as C  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402


def _ds(vals=None, units="K", times=None, lat=None, lon=None, coord_units=True,
        name="tas", long_name="", more=None, time_attrs=None):
    if times is None:
        times = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                         dtype="datetime64[ns]")
    lat = np.array([-45.0, 0.0, 45.0]) if lat is None else lat
    lon = np.array([0.0, 90.0, 180.0, 270.0]) if lon is None else lon
    if vals is None:
        vals = 280.0 + np.arange(times.size)[:, None, None] * 0.1 \
            + lat[None, :, None] * 0.2 + lon[None, None, :] * 0.0
    attrs = {"units": units}
    if long_name:
        attrs["long_name"] = long_name
    attrs.update(more or {})
    return TS.DS({
        "time": TS.DA(times, ("time",), dict({"axis": "T"}, **(time_attrs or {}))),
        "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"} if coord_units else {}),
        "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"} if coord_units else {}),
        name: TS.DA(vals, ("time", "lat", "lon"), attrs),
    })


def _found(ds, name="tas", layer=None):
    C.forget()
    store = TS._Store(ds)
    info = store.open("f.nc")
    return store, info, C.check(info, info.variables[name], layer)


def _keys(found):
    return [f.key for f in found]


@TS.with_xr
def test_clean_file_has_nothing():
    _s, _i, found = _found(_ds())
    assert found == [], [f.text for f in found]


@TS.with_xr
def test_fill_values_left_in():
    from esdtools.render import map_render as mr
    ds = _ds()
    vals = np.array(ds["tas"].values, float)
    vals[:, 0, 0] = -999.0
    store, info, found = _found(_ds(vals))
    f = next(f for f in found if f.key == "fill")
    assert f.fix == {"mask_equal": [-999.0]} and "Hide -999" in f.fix_label, f
    assert "range" not in _keys(found), "the fill value isn't a range problem too"
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=3)
    layer.processing = C.apply_fix(layer.processing, f, info.variables["tas"])
    assert C.fixed(layer.processing, f, info.variables["tas"])
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems and np.isnan(d.z[0, 0]) and np.isfinite(d.z[1, 1])
    # Huge ones (1e20), whatever else.
    vals[:, 0, 0] = 1e20
    _s, _i, found = _found(_ds(vals))
    assert next(f for f in found if f.key == "fill").fix == {"mask_equal": [1e20]}


@TS.with_xr
def test_values_in_other_units_and_out_of_range():
    ds = _ds()
    celsius = np.array(ds["tas"].values, float) - 273.15
    _s, _i, found = _found(_ds(celsius))
    f = next(f for f in found if f.key == "units")
    assert f.fix == {"unit_from": "degC"} and "look like °C" in f.text, f.text
    _s, _i, found = _found(_ds(celsius + 273.15, units="degC"))
    assert next(f for f in found if f.key == "units").fix == {"unit_from": "K"}
    hot = np.array(ds["tas"].values, float)
    hot[0, 1, 1] = 420.0
    store, info, found = _found(_ds(hot))
    f = next(f for f in found if f.key == "range")
    assert f.fix == {"mask_above": 350.0}, f.fix
    # Shown in °C (Pre-process › Units): the cutoff moves with them.
    p = C.apply_fix({"unit_to": "degC"}, f, info.variables["tas"])
    assert abs(p["mask_above"] - (350.0 - 273.15)) < 1e-9, p
    assert C.fixed(p, f, info.variables["tas"])
    # An anomaly: no range to keep to.
    _s, _i, found = _found(_ds(hot - 280.0, long_name="temperature anomaly"))
    assert "range" not in _keys(found) and "units" not in _keys(found)


@TS.with_xr
def test_precipitation_below_zero():
    vals = np.abs(np.random.default_rng(1).normal(size=(36, 3, 4))) * 1e-5
    vals[0, 1, 1] = -1e-10
    _s, _i, found = _found(_ds(vals, units="kg m-2 s-1", name="pr"), "pr")
    assert "range" not in _keys(found), "a tiny negative: rounding, fine"
    vals[0, 1, 1] = -5e-6
    _s, _i, found = _found(_ds(vals, units="kg m-2 s-1", name="pr"), "pr")
    assert next(f for f in found if f.key == "range").fix == {"mask_below": 0.0}


@TS.with_xr
def test_time_steps():
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    rep = t.copy()
    rep[5] = rep[4]
    _s, _i, found = _found(_ds(times=rep))
    f = next(f for f in found if f.key == "time_repeat")
    assert "step 6" in f.text and not f.fix and f.hint, f.text
    back = t.copy()
    back[[7, 8]] = back[[8, 7]]
    _s, _i, found = _found(_ds(times=back))
    assert "time_order" in _keys(found)
    gap = np.concatenate([t[:10], t[13:]])
    vals = 280.0 + np.zeros((gap.size, 3, 4))
    _s, _i, found = _found(_ds(vals, times=gap))
    f = next(f for f in found if f.key == "time_gap")
    assert f.text.startswith("3 months are missing"), f.text
    # Monthly means stamped at the end: 1 February ... 1 January.
    ends = np.array([np.datetime64(f"{2000 + (m // 12)}-{m % 12 + 1:02d}-01")
                     for m in range(1, 37)], dtype="datetime64[ns]")
    store, info, found = _found(_ds(times=ends))
    f = next(f for f in found if f.key == "time_stamp")
    assert f.fix == {"time_shift_days": -15.0}, f.fix
    # Stamped on the 1st of their own month (January on 1 January): left alone.
    starts = np.array([np.datetime64(f"{2000 + (m // 12)}-{m % 12 + 1:02d}-01")
                       for m in range(36)], dtype="datetime64[ns]")
    _s, _i, found = _found(_ds(times=starts))
    assert "time_stamp" not in _keys(found)


@TS.with_xr
def test_calendar_not_read():
    store, info, _f = _found(_ds())
    info.times_decoded = False
    info.dataset["time"].attrs["calendar"] = "noleap"
    C.forget()
    found = C.check(info, info.variables["tas"])
    f = next(f for f in found if f.key == "calendar")
    assert "noleap" in f.text and "cftime" in f.hint, (f.text, f.hint)


@TS.with_xr
def test_radians_and_their_fix():
    from esdtools.core.steps import coords
    from esdtools.render import map_render as mr
    lat = np.deg2rad(np.array([-45.0, 0.0, 45.0]))
    lon = np.deg2rad(np.array([0.0, 90.0, 180.0, 270.0]))
    store, info, found = _found(_ds(lat=lat, lon=lon, coord_units=False))
    f = next(f for f in found if f.key == "radians")
    assert f.fix == {"coords_radians": True} and f.where == "coords"
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=0)
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.nanmax(np.abs(d.lat)) < 1.0, "as the file says: radians"
    layer.processing = C.apply_fix(layer.processing, f)
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems and abs(np.nanmax(d.lat) - 45.0) < 1e-9, d.lat
    assert abs(np.nanmax(d.lon) - 270.0) < 1e-9, d.lon
    # The exported scripts turn them into degrees too.
    from esdtools.export import export_code
    lines = "\n".join(export_code.layer_loader(1, layer, store, set()))
    assert "lat = np.rad2deg(lat)" in lines and "lon = np.rad2deg(lon)" in lines, lines
    # Another layer of the file takes it; switched off, the file is as it was.
    other = dm.LayerSpec(name="U", path="f.nc", variable="tas")
    coords.match_file(other, info)
    assert other.processing.get("coords_radians") is True
    layer.processing["coords_radians"] = False
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.nanmax(np.abs(d.lat)) < 1.0
    assert "units" not in info.dataset["lat"].attrs
    # Degrees said so: nothing found.
    _s, _i, found = _found(_ds())
    assert "radians" not in _keys(found)


# -- the Dataset doctor: the file's description, packed values, calendars -------------
@TS.with_xr
def test_no_units_and_coordinates_without_units():
    _s, _i, found = _found(_ds(units="", coord_units=False))
    keys = _keys(found)
    assert "no_units" in keys and "coord_units" in keys
    assert all(f.severity == "note" for f in found if f.key in ("no_units", "coord_units"))


@TS.with_xr
def test_a_fraction_needs_no_units():
    _s, _i, found = _found(_ds(units="", name="sftlf", long_name="land area fraction",
                               vals=np.full((36, 3, 4), 0.5)), name="sftlf")
    assert "no_units" not in _keys(found)


@TS.with_xr
def test_longitudes_out_of_order_and_latitudes_north_to_south():
    _s, _i, found = _found(_ds(lon=np.array([0.0, 120.0, 60.0, 270.0])))
    assert "lon_order" in _keys(found)
    _s, _i, found = _found(_ds(lon=np.array([180.0, 270.0, 0.0, 90.0])))
    assert "lon_order" not in _keys(found), "one jump at the date line is fine"
    _s, _i, found = _found(_ds(lat=np.array([45.0, 0.0, -45.0])))
    assert "lat_north_south" in _keys(found)


@TS.with_xr
def test_packed_values_not_unpacked_and_the_fix():
    ds = _ds(vals=np.full((36, 3, 4), 1200.0), more={"scale_factor": 0.01,
                                                      "add_offset": 273.15})
    _s, _i, found = _found(ds)
    f = next(f for f in found if f.key == "packed")
    assert f.fix == {"scale": 0.01, "offset": 273.15} and f.where == "units"
    proc = C.apply_fix({}, f)
    assert proc["scale"] == 0.01 and C.fixed(proc, f)


@TS.with_xr
def test_calendars_and_stamps_on_the_first():
    first = np.array([f"{2000 + y}-{m:02d}-01" for y in range(3) for m in range(1, 13)],
                     dtype="datetime64[ns]")
    _s, _i, found = _found(_ds(times=first))
    assert "time_bounds" in _keys(found)
    assert [f for f in found if f.key == "time_bounds"][0].severity == "note"
    _s, _i, found = _found(_ds(time_attrs={"calendar": "noleap"}))
    assert "calendar" not in _keys(found), "noleap, the usual models': nothing to say"


def test_fix_all_takes_one_fix_per_setting():
    a = C.Finding("fill", "x", fix={"mask_equal": [-999.0]}, fix_label="Hide −999")
    b = C.Finding("range", "y", fix={"mask_below": 0.0}, fix_label="Hide below 0")
    c = C.Finding("range", "z", fix={"mask_below": 150.0}, fix_label="Hide below 150")
    d = C.Finding("time_gap", "w", severity="note")
    assert C.fixes([a, b, c, d]) == [a, b]
