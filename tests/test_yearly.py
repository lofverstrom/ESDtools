"""Averages, Year by year: each year's chosen months on their own (the
Januaries, one per year) or averaged (each winter's DJF mean), the time bar
stepping through the years; incomplete seasons at the ends left out or kept."""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess as P  # noqa: E402
from esdtools.core import slicing  # noqa: E402

# _years3: Jan 2000 .. Dec 2002 (steps 0-35), value = 10 * year index + month + lat.
DJF = {"time_mean": "yearly", "time_mean_months": [12, 1, 2], "time_weights": "equal"}


@TS.with_xr
def test_blocks_and_ends():
    store = TS._Store(TS._years3())
    var = store.info.variables["tas"]
    blocks, labels, left = slicing.season_blocks(store.info, var, P.settings(DJF))
    # Winter 1999/2000 has no December, 2002/03 only one: left out.
    assert blocks == [[11, 12, 13], [23, 24, 25]] and left == 2, (blocks, left)
    assert labels == ["DJF 2000/01", "DJF 2001/02"], labels
    kept, labels, left = slicing.season_blocks(store.info, var, P.settings(
        dict(DJF, season_ends="keep")))
    assert kept == [[0, 1], [11, 12, 13], [23, 24, 25], [35]] and left == 0
    assert labels[0] == "DJF 1999/00 (part)"
    jan, labels, _ = slicing.season_blocks(store.info, var, P.settings(
        dict(DJF, time_mean_months=[1])))
    assert jan == [[0], [12], [24]] and labels == ["Jan 2000", "Jan 2001", "Jan 2002"]
    # From … to: within 2001 and 2002 only.
    some, _l, _ = slicing.season_blocks(store.info, var, P.settings(
        dict(DJF, time_mean_months=[6, 7, 8], time_mean_start=12)))
    assert some == [[17, 18, 19], [29, 30, 31]]


@TS.with_xr
def test_steps_shown_and_values():
    from esdtools.core import timeline
    from esdtools.render import map_render as mr
    store = TS._Store(TS._years3())
    var = store.info.variables["tas"]
    layer = dm.LayerSpec(name="W", path="f.nc", variable="tas", time_index=13, processing=DJF)
    assert dm.moves_in_time(layer, var)
    steps, labels, dated = slicing.shown_steps(layer, var, store.info)
    assert steps == [11, 23] and labels == ["DJF 2000/01", "DJF 2001/02"] and not dated
    (t,) = timeline.layer_times([layer], store)
    assert t.count == 2 and t.index == 0
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert np.allclose(d.z, (12 + 11 + 12) / 3 + store.info.dataset["lat"].values[:, None])
    assert "DJF 2000/01" in d.when, d.when
    # The second winter, and a July (between winters: the one before).
    layer.time_index = 24
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.allclose(d.z[0], (22 + 21 + 22) / 3 - 45)
    layer.time_index = 30
    assert slicing.time_steps(layer, var, store.info)[0] == [23, 24, 25]
    # Minus the DJF climatology (the same months; every DJF month of the record).
    layer.time_index = 13
    layer.processing = dict(DJF, anomaly="monthly", anom_weights="equal")
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert np.allclose(d.z, 35 / 3 - 15.0), d.z
    assert "minus the DJF climatology" in d.label, d.label
