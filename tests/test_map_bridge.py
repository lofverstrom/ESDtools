"""The Projection Studio bridge. Skipped when projection-selector isn't next to main.py."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import map_bridge as mb  # noqa: E402

pytestmark = pytest.mark.skipif(mb.studio_dir() is None, reason="Projection Studio not found")


def test_default_state_is_light_plate_carree():
    st = mb.default_state()
    assert st["projection"] == "PlateCarree"
    assert st["content"]["style"] == "light"


def test_names_are_forgiving():
    assert mb.find_projection("robinson") == "Robinson"
    assert mb.find_projection("North Polar Stereo") == "NorthPolarStereo"
    assert mb.find_region("north atlantic") == "North Atlantic"
    assert mb.find_projection("no such thing") is None


def test_grid_step_round_trip():
    st = mb.with_grid_step(mb.default_state(), 30)
    assert mb.grid_step(st) == 30
    assert mb.grid_step(mb.with_grid_step(st, 0)) == 0
    st["content"]["grid"].update(top=True, max_lat=85.0)
    for step in (0, 15):
        g = mb.with_grid_step(st, step)["content"]["grid"]
        assert g["top"] is True and g["max_lat"] == 85.0, "a new spacing keeps them"


def test_projection_switch_keeps_center():
    st = mb.default_state()
    st["params"]["central_longitude"] = 150.0
    new = mb.with_projection(st, "Robinson")
    assert new["projection"] == "Robinson"
    assert new["params"]["central_longitude"] == 150.0
