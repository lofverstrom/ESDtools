"""Swipe compare (render/swipe.py): what a side can show (the plot, or each
layer that draws as the plot does); a side's layers (one layer alone, at
its own time step; the plot at another time moves the layers that follow
the time bar); its words; one color range for both sides (automatic ranges
only); lining the pictures up; and ghosts (the other side's layers, unseen,
not in the legend) for a Section's or a line plot's shared axes."""
from __future__ import annotations

import types

import numpy as np
import pytest

from esdtools.core import data_model as dm
from esdtools.core import timeline
from esdtools.render import swipe as SW


def _spec(name, path="a.nc", t=0, sync=True, visible=True):
    return types.SimpleNamespace(name=name, path=path, combine=None, view="map",
                                 time_index=t, sync_time=sync, visible=visible,
                                 settings={}, variable="tas")


def _times(n=12, now=0, pos=(0, 1, 2)):
    labels = [f"m{i + 1:02d}" for i in range(n)]
    return [timeline.LayerTime(pos=p, index=now, count=n, labels=labels,
                               values=list(range(n))) for p in pos]


def test_choices_and_words():
    specs = [_spec("Shading"), _spec("Contours"), _spec("Empty", path="")]
    assert SW.choices(specs, [0, 1]) == [(-1, "The plot as it is"), (0, "Shading alone"),
                                         (1, "Contours alone")]
    times = _times(pos=(0, 1))
    assert SW.words(specs, times, SW.Side()) == "The plot · m01"
    assert SW.words(specs, times, SW.Side(1, 6)) == "Contours · m07"
    assert SW.steps(times, SW.Side(), specs)[6] == "m07"
    assert SW.words(specs, [], SW.Side()) == "The plot", "no time axis"


def test_side_specs():
    specs = [_spec("A"), _spec("B", sync=False), _spec("C")]
    times = _times(now=2)
    alone = SW.side_specs(specs, times, SW.Side(1, 5))
    assert [s.visible for s in alone] == [False, True, False]
    assert alone[1].time_index == 5 and specs[1].time_index == 0, "copies, not the page's"
    # The plot at another time: every layer moved as the time bar moves it, so
    # layers at different steps (January and July of one field) keep apart.
    real = [dm.LayerSpec(name=n, path="a.nc", variable="tas", time_index=i)
            for n, i in (("A", 2), ("B", 8), ("C", 2))]
    ts = _times(now=2)
    ts[1].index = 8
    later = SW.side_specs(real, ts, SW.Side(-1, 5))
    assert [s.time_index for s in later] == [5, 11, 5] and real[1].time_index == 8
    assert all(s.visible for s in later)
    # A climatology's bar visits some steps only: the layer's own step.
    t = _times(n=3, pos=(0,))
    t[0].steps = [0, 4, 8]
    assert SW.side_specs([_spec("A")], t, SW.Side(0, 2))[0].time_index == 8


def _data(z, rng="auto", kind="filled", index=0):
    d = types.SimpleNamespace(kind=kind, settings={"range": rng}, z=np.asarray(z, float),
                              index=index)
    d.whole = d
    return d


def test_same_colors():
    a, b = _data([0, 10]), _data([5, 30])
    left, right = SW.same_colors([a], [b])
    assert left[0].settings["_held_range"] == (0.0, 30.0) == right[0].settings["_held_range"]
    assert "_held_range" not in a.settings, "the layers given are not changed"
    typed = _data([5, 30], rng="manual")
    left, right = SW.same_colors([a], [typed])
    assert "_held_range" not in left[0].settings, "typed levels: each its own"
    lines = _data([1, 2], kind="line")
    left, right = SW.same_colors([lines, a], [b])
    assert left[1].settings["_held_range"] == (0.0, 30.0), "paired among colored layers"


def test_align():
    assert SW.aligned((10, 20, 300, 200), (10.4, 20, 300, 200.5))
    sx, sy, dx, dy = SW.align((10, 20, 300, 200), (40, 20, 240, 160))
    assert (sx, sy) == pytest.approx((1.25, 1.25))
    # B's map corner (40, 20) lands on A's (10, 20); its far corner on A's.
    assert 40 * sx + dx == pytest.approx(10) and 20 * sy + dy == pytest.approx(20)
    assert (40 + 240) * sx + dx == pytest.approx(310)


def test_ghosts():
    import copy as _copy
    own = [_spec("Mine")]
    other = [_spec("Theirs"), _spec("Hidden", visible=False)]
    out = SW.with_ghosts(own, other)
    assert [s.name for s in out] == ["Mine", "Theirs (the other side)"]
    assert out[1].settings["alpha"] == 0.0 and out[1].settings["colorbar"] is False
    datas = [_copy.copy(_data([1, 2], index=0)), _data([1, 2], index=1)]
    marked = SW.mark_ghosts(datas, 1)
    assert not marked[0].settings.get("_ghost") and marked[1].settings["_ghost"]
    left, _right = SW.same_colors(marked, [_data([0, 5])])
    assert left[0].settings["_held_range"] == (0.0, 5.0), "a ghost isn't paired"
    from esdtools.render import legend
    lines = [types.SimpleNamespace(kind="line", name="Mine", settings={}),
             types.SimpleNamespace(kind="line", name="Ghost", settings={"_ghost": True})]
    assert [e[1] for e in legend.entries(lines, {"legend": {"show": "on"}})] == ["Mine"]
    from esdtools.render.section_render import error_style
    assert error_style({"_ghost": True, "err_alpha": 0.3})["alpha"] == 0.0


def test_default_sides():
    specs = [_spec("Jan"), _spec("Jul", t=6)]
    for s in specs:
        s.plot_type = "filled"
    left, right = SW.default_sides(specs, _times(pos=(0, 1)), [0, 1])
    assert (left.what, right.what) == (0, 1), "two colored layers: each alone"
    one = SW.default_sides(specs[:1], _times(pos=(0,)), [0])
    assert one[0].what == one[1].what == -1 and one[1].step == 6, "half a year on"


def test_a_layer_alone_shows_its_colorbar():
    specs = [_spec("A"), _spec("B")]
    specs[1].settings = {"colorbar": False, "cbar_auto": True}     # (off: A's came first)
    alone = SW.side_specs(specs, [], SW.Side(1))
    assert "colorbar" not in alone[1].settings and specs[1].settings["colorbar"] is False
