"""tools/plotter/read_ahead.py: the next time steps, read before they're
asked for. (BackgroundJobs's background jobs: tests/headless/round69_test.py.)"""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import timeline  # noqa: E402
from esdtools.render import layer_data, map_render  # noqa: E402
from esdtools.tools.plotter import read_ahead as RA  # noqa: E402


def _layers(t=5, n=2):
    out = [dm.LayerSpec(name=f"L{i}", path="/data/f.nc", variable=v, plot_type="filled",
                        time_index=t) for i, v in enumerate(("ws", "t2m")[:n])]
    return out


def _times(layers, count=10):
    return [timeline.LayerTime(pos=i, index=spec.time_index, count=count,
                               labels=[f"day {k}" for k in range(count)])
            for i, spec in enumerate(layers)]


class _Reads:
    """map_render.prepare_layers (and layer_data's) stood in: which layers
    and steps were read; each step's data a field of `size` floats."""

    def __init__(self, size=1000):
        self.read, self.size, self.titles = [], size, []

    def __call__(self, layers, store, cache=None, hidden=None, skip_hidden=False,
                 title="read data"):
        self.titles.append(title)
        out = []
        for i, spec in enumerate(layers):
            key = map_render._prepare_key(spec)
            if cache is not None and key in cache:
                out.append(cache[key])
                continue
            self.read.append((spec.variable, spec.time_index))
            d = map_render.LayerData(index=i, kind="filled", name=spec.name,
                                     lon=np.arange(3.0), lat=np.arange(2.0),
                                     z=np.full(self.size, float(spec.time_index), np.float32))
            if cache is not None:
                cache[key] = d
            out.append(d)
        return out, []

    def __enter__(self):
        self.real = map_render.prepare_layers
        map_render.prepare_layers = self
        return self

    def __exit__(self, *exc):
        map_render.prepare_layers = self.real


def test_plans_the_way_the_bar_goes():
    layers = _layers(t=5)
    times = _times(layers)
    plans = RA.plans(layers, times, 1, 3)
    assert [p[1][0].time_index for p in plans] == [6, 7, 8]
    assert [p[1][0].time_index for p in RA.plans(layers, times, -2, 3)] == [3, 1]
    assert layers[0].time_index == 5, "the page's own layers aren't moved"
    assert len(RA.plans(layers, times, 1, 9)) == 4, "not past the last step"
    keys, ahead = plans[0]
    assert keys == {map_render._prepare_key(s) for s in ahead} and len(keys) == 2


def test_steps_read_ahead_are_taken_and_not_read_again():
    layers = _layers(t=5)
    ra = RA.ReadAhead(steps=2)
    prepared = {map_render._prepare_key(s): object() for s in layers}   # step 5, shown
    with _Reads() as reads:
        todo = ra.want(RA.plans(layers, _times(layers), 1, 2), prepared)
        assert len(todo) == 2
        assert ra.want(RA.plans(layers, _times(layers), 1, 2), prepared) == [], \
            "already queued: not again"
        for keys, ahead in todo:
            assert ra.run(keys, ahead, None, prepared)
        assert sorted(reads.read) == [("t2m", 6), ("t2m", 7), ("ws", 6), ("ws", 7)]
        assert set(reads.titles) == {"read ahead"}
        # Step 6 asked for: taken, not read.
        nxt = _layers(t=6)
        assert all(ra.has(map_render._prepare_key(s)) for s in nxt)
        assert ra.take(nxt, prepared) == 2
        assert all(float(prepared[map_render._prepare_key(s)].z[0]) == 6 for s in nxt)
        # From 6 on: 7 is there already, only 8 read.
        reads.read.clear()
        for keys, ahead in ra.want(RA.plans(nxt, _times(nxt), 1, 2), prepared):
            ra.run(keys, ahead, None, prepared)
        assert sorted(reads.read) == [("t2m", 8), ("ws", 8)]


def test_turning_back_lets_the_steps_ahead_go():
    layers = _layers(t=5)
    ra = RA.ReadAhead(steps=2)
    with _Reads() as reads:
        for keys, ahead in ra.want(RA.plans(layers, _times(layers), 1, 2), {}):
            ra.run(keys, ahead, None, {})
        assert len(ra) == 4
        todo = ra.want(RA.plans(layers, _times(layers), -1, 2), {})
        assert len(ra) == 0, "the steps the other way: let go"
        stale = ra.want(RA.plans(layers, _times(layers), 1, 1), {})
        reads.read.clear()
        for keys, ahead in todo:                       # queued before: not wanted now
            assert not ra.run(keys, ahead, None, {})
        assert reads.read == []
        for keys, ahead in stale:
            assert ra.run(keys, ahead, None, {})
        ra.clear()
        assert len(ra) == 0 and ra.held_bytes() == 0


def test_layers_that_dont_move_are_not_read_again():
    moving = _layers(t=5, n=1)[0]
    still = dm.LayerSpec(name="topo", path="/data/g.nc", variable="orog", plot_type="filled")
    layers = [moving, still]
    times = [timeline.LayerTime(pos=0, index=5, count=10, labels=[""] * 10),
             timeline.LayerTime(pos=1, index=0, count=0, labels=[])]
    prepared = {map_render._prepare_key(s): "shown" for s in layers}
    ra = RA.ReadAhead(steps=1)
    with _Reads() as reads:
        for keys, ahead in ra.want(RA.plans(layers, times, 1, 1), prepared):
            ra.run(keys, ahead, None, prepared)
        assert reads.read == [("ws", 6)]
        assert not ra.has(map_render._prepare_key(still)), "kept once, by the page"


def test_memory_budget():
    layers = _layers(t=0, n=1)
    ra = RA.ReadAhead(steps=5, budget_mb=2.5)          # a step: 1 MB
    with _Reads(size=2 ** 18) as reads:                 # 2^18 float32 = 1 MB
        for keys, ahead in ra.want(RA.plans(layers, _times(layers), 1, 5), {}):
            ra.run(keys, ahead, None, {})
        assert len(reads.read) == 2 and ra.held_bytes() == 2 * 2 ** 20


def test_prepare_layers_title():
    import inspect
    assert inspect.signature(layer_data.prepare_layers).parameters["title"].default == \
        "read data"
