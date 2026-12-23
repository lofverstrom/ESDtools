"""The map's size with several layers: room is kept only for colorbars that
are drawn (not for a layer in One color), and the layered drawing never
stacks pictures made for two different layouts (round 31)."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_speed as TS  # noqa: E402
from esdtools.render import layered  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402

LON = np.arange(0.0, 360.0, 2.0)
LAT = np.arange(-89.0, 90.0, 2.0)
FIELD = np.sin(np.deg2rad(LAT))[:, None] * 20 + np.cos(np.deg2rad(LON))[None, :] * 10
MASK = np.where(FIELD > 5, 1.0, np.nan)


def _mask(**s):
    return mr.LayerData(0, "filled", "M", LON, LAT, z=MASK, label="M",
                        settings=mr.settings_for("filled", s))


def _field(**s):
    return mr.LayerData(1, "filled", "T", LON, LAT, z=FIELD, label="T",
                        settings=mr.settings_for("filled", s))


def _axes(layers, cache=None):
    return mr.render_view(TS.STATE, layers, 700, 420, 100.0, {"thin": False}, 0, cache)


@TS.with_fakes
def test_one_color_layer_keeps_no_colorbar_room():
    alone = _axes([_field()])[1]
    both = _axes([_mask(one_color="#888888"), _field()])[1]
    assert both == alone, (both, alone)
    # Its colorbar switch, still on, changes nothing either.
    assert _axes([_mask(one_color="#888888", colorbar=False), _field()])[1] == alone


@TS.with_fakes
def test_layered_drawing_matches_one_pass_while_switching():
    """Switching the masked layer's colorbar and One color on and off, and
    the field's colorbar: each layered picture is the one-pass one."""
    cache = mr.LayerCache()
    b = _field()
    steps = [({}, {}), ({"one_color": "#888888"}, {}), ({"one_color": "#888888"}, {}),
             ({"one_color": "#888888", "colorbar": False}, {}),
             ({"one_color": "#888888", "colorbar": False}, {"colorbar": False}),
             ({"one_color": "#888888"}, {"colorbar": False}), ({}, {"colorbar": False}),
             ({}, {})]
    for sa, sb in steps:
        f = _field(**sb)
        f.z, f.lon, f.lat = b.z, b.lon, b.lat
        layers = [_mask(**sa), f]
        got = _axes(layers, cache)
        want = _axes(layers)
        assert got[1] == want[1], (sa, sb)
        assert TS._diff(got[0], want[0]) <= 3, (sa, sb)


@TS.with_fakes
def test_map_moved_means_one_pass(monkeypatch=None):
    """If the map sits elsewhere than in the kept pictures (something the
    layout key missed), the parts are not stacked: one pass instead."""
    cache = mr.LayerCache()
    layers = [_mask(), _field()]
    _axes(layers, cache)
    _axes(layers, cache)
    assert cache.box is not None
    cache.box = (0.0, 0.0, 0.5, 0.5)             # as if drawn in another layout
    restyled = [_mask(alpha=0.5), layers[1]]
    restyled[0].z = layers[0].z
    got = _axes(restyled, cache)
    want = _axes(restyled)
    assert TS._diff(got[0], want[0]) == 0, "drawn in one go"
    assert cache.box != (0.0, 0.0, 0.5, 0.5)
    assert layered._MOVED is not None
