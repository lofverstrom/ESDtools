"""Gridlines on top, and longitude lines that stop short of the poles."""
import copy
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.maps import codegen as cg  # noqa: E402
from esdtools.maps import quick_render as qr  # noqa: E402


def _content(**grid):
    c = copy.deepcopy(cg.DEFAULT_CONTENT)
    c["gridlines"] = True
    c["grid"].update(grid)
    return c


def _grid_code(c):
    state = cg.default_state()
    state["content"] = c
    try:
        lines = cg.body_lines(state, None)
    except ImportError:          # needs Cartopy
        return None
    return [s for s in lines if ".gridlines(" in s]


def test_defaults():
    g = cg.grid_spec(cg.DEFAULT_CONTENT)
    assert g["top"] is False and g["max_lat"] == 90.0


def test_clamped_and_cleaned():
    assert cg.grid_spec(_content(max_lat=10))["max_lat"] == cg.GRID_MAX_LAT_MIN
    assert cg.grid_spec(_content(max_lat=200))["max_lat"] == cg.GRID_MAX_LAT_MAX
    assert cg.grid_spec(_content(max_lat="x"))["max_lat"] == 90.0
    assert cg.grid_spec(_content(max_lat=float("nan")))["max_lat"] == 90.0
    assert cg.grid_spec(_content(max_lat=84.96))["max_lat"] == 85.0
    assert cg.grid_spec(_content(top=1))["top"] is True
    # The old grid_step setting still reads, with the new defaults.
    old = {"grid_step": 30}
    g = cg.grid_spec(old)
    assert g["mode"] == "manual" and g["top"] is False and g["max_lat"] == 90.0


def test_code():
    plain = _grid_code(_content())
    if plain is None:
        return
    assert plain and "zorder" not in plain[0] and "ylim" not in plain[0]
    code = _grid_code(_content(top=True, max_lat=85))[0]
    state = cg.default_state()
    state["content"] = _content(top=True)
    assert f"gl.set_zorder({cg.GRID_TOP_ZORDER})" in cg.body_lines(state, None)
    assert f"zorder={cg.GRID_TOP_ZORDER}" in code and "ylim=(-85, 85)" in code


def test_quick_lines_limit():
    lon, lat = qr._lines([0.0, 90.0], "lon", limit=85.0)
    good = lat[np.isfinite(lat)]
    assert good.min() == -85.0 and good.max() == 85.0
    lon, lat = qr._lines([0.0], "lon")
    good = lat[np.isfinite(lat)]
    assert good.max() == 90.0
