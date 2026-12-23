"""The legend is a part of its own in the layered drawing: showing it,
changing it or typing a layer's legend label redraws the legend alone (the
map and the layers come from the kept pictures), and the picture is the
same as drawing everything in one go."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_layered_layout as TL  # noqa: E402
import test_speed as TS  # noqa: E402
from esdtools.render import layered  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def _draw(layers, legend, cache=None):
    return mr.render_view(TS.STATE, layers, 700, 420, 100.0,
                          {"thin": False, "legend": legend}, 0, cache)


@TS.with_fakes
def test_legend_alone_redrawn():
    cache = mr.LayerCache()
    f = TL._field()
    off = {"show": "off"}
    _draw([f], off, cache)
    _draw([f], off, cache)                      # (parts kept from here)
    passes = []
    real = layered.perf.step

    def counting(label):
        passes.append(label)
        return real(label)
    layered.perf.step = counting
    try:
        for legend, label in (({"show": "on", "loc": "upper left"}, "Temperature"),
                              ({"show": "on", "loc": "upper left"}, "Temp. (°C)"),
                              ({"show": "on", "loc": "lower right", "title": "Key"}, "T")):
            g = TL._field(legend_label=label)
            g.z, g.lon, g.lat = f.z, f.lon, f.lat
            passes.clear()
            got = _draw([g], legend, cache)
            drawn = [p for p in passes if p.startswith("pass:")]
            assert drawn == ["pass: legend"], drawn
            want = _draw([g], legend)
            assert got[1] == want[1]
            assert TS._diff(got[0], want[0]) <= 3, legend
    finally:
        layered.perf.step = real


@TS.with_fakes
def test_legend_outside_moves_the_map():
    """Outside the map, the legend counts in the layout: one pass."""
    cache = mr.LayerCache()
    f = TL._field(legend_label="T")
    _draw([f], {"show": "on"}, cache)
    geo = cache.geometry
    _draw([f], {"show": "on", "loc": "outside right"}, cache)
    assert cache.geometry != geo


def test_frame_look_moves_nothing():
    """The alternating frame is a part of its own: its look isn't in the
    layout key (the map and layers are kept), but in the frame's own."""
    base = dict(TS.STATE, content=dict(TS.STATE["content"], edge={"shape": "view",
                                                                   "frame": "plain"}))
    framed = dict(base, content=dict(base["content"], edge={"shape": "view",
                                                            "frame": "alternating",
                                                            "width": 8.0}))
    key = lambda st: layered._geometry_key(st, [], 700, 420, 100.0, {})
    assert key(base) == key(framed)
    assert layered._frame_key(base) != layered._frame_key(framed)
    wedge = dict(base, content=dict(base["content"], edge={"shape": "wedge"}))
    assert key(wedge) != key(base), "the shape moves the map"
