"""Pre-process > Mask > Hide values equal to (a fill value, say)."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import preprocess as P  # noqa: E402
from esdtools.core import steps  # noqa: E402


def test_parse_and_defaults():
    assert P.settings({})["mask_equal"] == []
    assert P.parse_equal_values("-999, 0;1e20  5") == ([-999.0, 0.0, 1e20, 5.0], "")
    assert P.parse_equal_values("") == ([], "")
    assert "x" in P.parse_equal_values("1, x")[1]
    assert P.equal_values({"mask_equal": [1, "2", "bad", float("nan")]}) == [1.0, 2.0]


def test_values_hidden():
    z = np.array([[-999.0, 0.0, 1.0], [2.0, np.float32(-999.0), 1e20 * (1 + 1e-8)]])
    keep = P.value_keep(z, {"mask_equal": [-999.0, 1e20]})
    assert keep.tolist() == [[False, True, True], [True, False, False]]
    keep = P.value_keep(z, {"mask_equal": [0.0], "mask_above": 1.5})
    assert keep.tolist() == [[True, False, True], [False, True, False]]
    assert P.value_keep(z, {}) is None
    step = steps.get("mask_values")
    assert step.active(P.settings({"mask_equal": [0.0]}))
    assert not step.active(P.settings({}))


def test_applied_and_described():
    z = np.array([[1.0, -999.0], [3.0, 4.0]])
    lon, lat = np.array([0.0, 10.0]), np.array([0.0, 10.0])
    out, _label, done, problem = P.apply(z, lon, lat, "K", {"mask_equal": [-999.0]})
    assert np.isnan(out[0, 1]) and np.isfinite(out).sum() == 3 and not problem
    u = np.array([[3.0, 0.0]])
    v = np.array([[4.0, 0.0]])
    uu, vv, *_rest = P.apply_vector(u, v, np.array([0.0, 1.0]), np.array([0.0]), "m/s",
                                   {"mask_equal": [0.0]})
    assert np.isnan(uu[0, 1]) and np.isnan(vv[0, 1]) and uu[0, 0] == 3.0, "calm points hidden"
    from esdtools.core import copy_steps as CS
    from esdtools.core import data_model as dm
    spec = dm.LayerSpec(path="/d/a.nc", variable="pr", processing={"mask_equal": [0.0]})
    assert "hide 0" in CS.describe(steps.get("mask_values"), spec)


def test_script_lines():
    from esdtools.core.steps import CodeContext
    step = steps.get("mask_values")
    ctx = CodeContext(spec=None, var=None, store=None, targets=["z"], vector=False,
                      sel_nt={}, scale=1.0, offset=0.0, label="", needs=set(),
                      num=lambda v: f"{float(v):g}", affine=lambda *a: "",
                      open_line=lambda *a: "")
    lines = step.code(ctx, P.settings({"mask_equal": [-999.0], "mask_below": 0.0}))
    text = "\n".join(lines)
    assert "np.isclose(z, -999, rtol=1e-06, atol=0)" in text and "(z < 0)" in text
    ns = {"np": np, "z": np.array([-999.0, -1.0, 5.0])}
    exec(text.replace("\n    ", "\n").strip(), ns)         # noqa: S102
    assert np.isnan(ns["z"][0]) and np.isnan(ns["z"][1]) and ns["z"][2] == 5.0
