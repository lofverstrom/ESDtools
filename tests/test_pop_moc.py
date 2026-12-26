"""POP's MOC as the CESM long-term-mean files have it: lat_aux_grid with no
attributes, moc_z in centimetres with only its units, transport_reg and
moc_comp with no coordinate variables. Its dimensions recognised (latitude,
depth), a Section of it read whole (not cropped to one depth), moc_z offered
in m or km, and a dimension flipped."""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess  # noqa: E402
from esdtools.core import slicing  # noqa: E402


def _pop_moc():
    t = np.array(["0250-01-15", "0250-02-15"], dtype="datetime64[ns]")
    lat = np.linspace(-34.0, 90.0, 9)
    z = np.array([0.0, 1000.0, 5000.0, 20000.0, 100000.0, 550000.0])   # cm
    vals = np.zeros((2, 2, 3, z.size, lat.size))
    vals[...] = z[:, None] * 1e-4 + lat[None, :] * 0.01
    return TS.DS({
        "time": TS.DA(t, ("time",), {"axis": "T"}),
        "lat_aux_grid": TS.DA(lat, ("lat_aux_grid",)),
        "moc_z": TS.DA(z, ("moc_z",), {"units": "centimeters"}),
        "MOC": TS.DA(vals, ("time", "transport_reg", "moc_comp", "moc_z", "lat_aux_grid"),
                     {"units": "Sverdrups"}),
    })


@TS.with_xr
def test_pop_moc_dimensions():
    store = TS._Store(_pop_moc())
    var = store.info.variables["MOC"]
    assert var.y_dim == "lat_aux_grid", "a latitude by its name and values"
    assert var.level_dim == "moc_z", "a depth by its units (cm)"
    assert var.section_ok
    assert preprocess.dim_targets("centimeters").get("m") == 0.01


@TS.with_xr
def test_pop_moc_section_whole_and_flipped():
    store = TS._Store(_pop_moc())
    var = store.info.variables["MOC"]
    # Where on the map: a region (the whole globe), as a layer may still say.
    layer = dm.LayerSpec(path="f.nc", variable="MOC", view="section",
                         axes={"x": "lat_aux_grid", "y": "moc_z"},
                         picks={"transport_reg": {"how": "one", "index": 1},
                                "moc_comp": {"how": "one", "index": 0}},
                         where={"mode": "region", "lat0": -90.0, "lat1": 90.0,
                                "lon0": -180.0, "lon1": 180.0})
    sl = slicing.read(layer, store)
    z = np.asarray(sl.data.values)
    assert sl.axes == ("moc_z", "lat_aux_grid") and z.shape == (6, 9), z.shape
    axis = slicing.axis_for(store.info, var, "moc_z", sl.data, layer.processing)
    assert axis.down and axis.vertical and not axis.flipped
    # In km.
    layer.processing = {"dim_scale": {"moc_z": {"factor": 1e-5, "units": "km"}}}
    axis = slicing.axis_for(store.info, var, "moc_z", sl.data, layer.processing)
    assert np.isclose(axis.values[-1], 5.5) and "km" in axis.label
    # Flipped: the data and the depths the other way round, together.
    layer.processing = {"dim_flip": ["moc_z"]}
    assert preprocess.is_active(layer.processing)
    sl2 = slicing.read(layer, store)
    z2 = np.asarray(sl2.data.values)
    assert np.allclose(z2, z[::-1]), "the data along moc_z in the opposite order"
    axis = slicing.axis_for(store.info, var, "moc_z", sl2.data, layer.processing)
    assert axis.flipped and axis.values[0] == 550000.0 and axis.values[-1] == 0.0
    # (each value still beside its own depth)
    assert np.allclose(z2[:, 0], axis.values * 1e-4 + (-34.0) * 0.01)


@TS.with_xr
def test_flip_turns_the_plot_axes():
    from esdtools.render import section_render as sr

    class D:
        view = "section"
        settings = {}

    d = D()
    d.xaxis = slicing.Axis("lat", np.arange(3.0), "lat", flipped=True)
    d.yaxis = slicing.Axis("depth", np.arange(3.0), "depth", down=True, flipped=True)
    assert sr.x_inverted([d]) is True
    assert sr.y_inverted([d], {"y_invert": "auto"}) is False, "down, flipped: up again"
    assert sr.y_inverted([d], {"y_invert": "yes"}) is True, "the Plot page's choice wins"
    d.yaxis = slicing.Axis("depth", np.arange(3.0), "depth", down=True)
    assert sr.y_inverted([d], {"y_invert": "auto"}) is True


@TS.with_xr
def test_pop_moc_section_cropped():
    store = TS._Store(_pop_moc())
    var = store.info.variables["MOC"]
    layer = dm.LayerSpec(path="f.nc", variable="MOC", view="section",
                         axes={"x": "lat_aux_grid", "y": "moc_z"},
                         picks={"transport_reg": {"how": "one", "index": 1},
                                "moc_comp": {"how": "one", "index": 0}})
    full = np.asarray(slicing.read(layer, store).data.values)
    lat = np.linspace(-34.0, 90.0, 9)
    # -30 to 60 °N, the top 1000 m (moc_z in cm), typed 60 to -30: in order.
    layer.processing = {"dim_crop": {"lat_aux_grid": [60.0, -30.0],
                                     "moc_z": [None, 100000.0]}}
    assert preprocess.is_active(layer.processing)
    assert preprocess.dim_crop(layer.processing, "lat_aux_grid") == (-30.0, 60.0)
    sl = slicing.read(layer, store)
    z = np.asarray(sl.data.values)
    keep_lat = np.flatnonzero((lat >= -30) & (lat <= 60))
    assert z.shape == (5, keep_lat.size), z.shape
    assert np.allclose(z, full[:5][:, keep_lat])
    xa = slicing.axis_for(store.info, var, "lat_aux_grid", sl.data, layer.processing)
    ya = slicing.axis_for(store.info, var, "moc_z", sl.data, layer.processing)
    assert np.allclose(xa.values, lat[keep_lat]) and ya.values[-1] == 100000.0
    # Cropped and flipped: the axis still beside its own values.
    layer.processing["dim_flip"] = ["moc_z"]
    sl = slicing.read(layer, store)
    ya = slicing.axis_for(store.info, var, "moc_z", sl.data, layer.processing)
    assert list(ya.values) == [100000.0, 20000.0, 5000.0, 1000.0, 0.0]
    assert np.allclose(np.asarray(sl.data.values), full[:5][::-1][:, keep_lat])
    # Nothing in the range: said.
    layer.processing = {"dim_crop": {"moc_z": [1e9, 2e9]}}
    try:
        slicing.read(layer, store)
        raise AssertionError("an empty crop should say so")
    except ValueError as exc:
        assert "crop" in str(exc)
