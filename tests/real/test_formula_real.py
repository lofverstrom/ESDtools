"""Formulas (core/formula.py) on the real xarray: a variable read lazily a
piece at a time (xarray's BackendArray), its slices, time means and time
axis as the file's own, and the exported script making it again."""
from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
import pytest

xr = pytest.importorskip("xarray")


def test_formula_variable_is_lazy_and_right(sample, store):
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    info = store.open(sample)
    units, how = store.define_formula(sample, "speed", "sqrt(u**2 + v**2)")
    assert units == "m s-1", (units, how)
    assert store.define_formula(sample, "tasC", "tas - 273.15")[0] == "degC"
    var = info.variables["speed"]
    assert var.time_dim == "time" and var.plottable
    # Lazy: nothing worked out until a piece is asked for.
    data = getattr(info.dataset["speed"].variable, "_data", None)
    assert not isinstance(data, np.ndarray), type(data)
    raw = xr.open_dataset(sample)
    want = np.hypot(raw["u"].values[7].astype(float), raw["v"].values[7].astype(float))
    np.testing.assert_allclose(info.dataset["speed"].isel(time=7).values, want, rtol=1e-5)
    np.testing.assert_allclose(info.dataset["speed"][3:5, 1, ::2].values,
                               np.hypot(raw["u"].values[3:5, 1, ::2].astype(float),
                                        raw["v"].values[3:5, 1, ::2].astype(float)), rtol=1e-5)
    layer = dm.LayerSpec(name="S", path=sample, variable="speed",
                         processing={"time_mean": "all", "time_weights": "equal"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    full = np.hypot(raw["u"].values.astype(float), raw["v"].values.astype(float))
    np.testing.assert_allclose(d.z, full.mean(axis=0), rtol=1e-4)
    # The time axis switched (bounds on or off): the formula stays.
    on = info.time_from_bounds
    info.set_time_from_bounds(not on)
    assert "speed" in info.dataset.variables
    info.set_time_from_bounds(on)
    layer = dm.LayerSpec(name="T", path=sample, variable="tasC", time_index=4)
    (d,), problems = mr.prepare_layers([layer], store)
    # The formula works in double precision; the file's values are single
    # (float32 - 273.15 would round each result to about 1e-5 K near 0 °C).
    np.testing.assert_allclose(d.z, raw["tas"].values[4].astype(float) - 273.15,
                               rtol=1e-6, atol=1e-5)


def test_formula_in_the_simple_script(sample, store, tmp_path):
    pytest.importorskip("cartopy")
    from esdtools.core import data_model as dm
    from esdtools.export import simple_code
    from esdtools.render import map_render as mr
    store.open(sample)
    store.define_formula(sample, "tasC", "tas - 273.15")
    a = dm.LayerSpec(name="T", path=sample, variable="tasC", time_index=3)
    b = dm.LayerSpec(name="T0", path=sample, variable="tasC", time_index=0, visible=False)
    c = dm.LayerSpec(name="Change", combine={"expr": "A - B", "refs": {"A": a.uid,
                                                                        "B": b.uid}})
    specs = [a, b, c]
    data, problems = mr.prepare_layers(specs, store)
    assert not problems, problems
    shown = [d for d in data if d.index != 1]
    state = {"projection": "PlateCarree", "params": {}, "zoom": 1.0, "ox": 0.0, "oy": 0.0,
             "content": {}}
    text = simple_code.script(state, specs, shown, {}, store, 8.0, 5.0)
    path = tmp_path / "plot_formula.py"
    path.write_text(text, encoding="utf-8")
    env = dict(os.environ, MPLBACKEND="Agg")
    run = subprocess.run([sys.executable, str(path)], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]
