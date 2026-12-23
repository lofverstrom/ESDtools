"""Hidden layers aren't read: stepping through time with a layer switched
off keeps the data it was last shown with (render/layer_data.prepare_layers'
`hidden`), until it is shown again; a movie leaves them out altogether
(`skip_hidden`). A layer a shown formula of layers is made from is read."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from esdtools.core import data_model as dm  # noqa: E402


def _counting(store):
    """The store, counting the slices read (slicing.read) per variable."""
    from esdtools.core import slicing
    reads = []
    real = slicing.read

    def read(layer, store_, *args, **kwargs):
        reads.append(layer.name)
        return real(layer, store_, *args, **kwargs)
    return reads, read


def test_hidden_layers_keep_their_data_until_shown():
    import test_formula as TF
    import test_slicing as SL
    from esdtools.core import slicing
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store, info = TF._store(SL._years3())
        a = dm.LayerSpec(name="Shown", path="f.nc", variable="tas", time_index=2)
        b = dm.LayerSpec(name="Hidden", path="f.nc", variable="tas", time_index=5,
                         plot_type="contour")
        reads, counted = _counting(store)
        real = slicing.read
        slicing.read = counted
        cache = {}
        try:
            first, problems = mr.prepare_layers([a, b], store, cache)
            assert not problems and reads == ["Shown", "Hidden"], (problems, reads)
            assert not any(d.stale for d in first)
            # Hidden, then a step on: only the shown layer is read.
            b.visible = False
            a.time_index, b.time_index = 3, 6
            kept = {d.index: d for d in first}
            reads.clear()
            data, _p = mr.prepare_layers([a, b], store, cache, kept)
            assert reads == ["Shown"]
            assert [d.stale for d in data] == [False, True]
            assert np.array_equal(data[1].z, first[1].z)          # step 5's, as shown last
            # Its pre-processing changed meanwhile: read after all.
            reads.clear()
            b.processing = {"unit_to": "degC"}
            data, _p = mr.prepare_layers([a, b], store, cache, kept)
            assert reads == ["Hidden"] and not data[1].stale       # (a: read already)
            # Shown again: read at the step shown.
            b.processing = {}
            b.visible = True
            reads.clear()
            data, _p = mr.prepare_layers([a, b], store, cache, kept)
            assert reads == ["Hidden"] and not data[1].stale
            raw = np.asarray(info.dataset["tas"].values)
            assert np.allclose(data[1].z, raw[6])
            # A movie: hidden layers left out.
            b.visible = False
            reads.clear()
            data, _p = mr.prepare_layers([a, b], store, skip_hidden=True)
            assert reads == ["Shown"] and [d.index for d in data] == [0]
        finally:
            slicing.read = real
    go()


def test_a_shown_formula_of_layers_reads_its_hidden_parts():
    import test_formula as TF
    import test_slicing as SL
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store, info = TF._store(SL._years3())
        a = dm.LayerSpec(name="Late", path="f.nc", variable="tas", time_index=26)
        b = dm.LayerSpec(name="Early", path="f.nc", variable="tas", time_index=2)
        c = dm.LayerSpec(name="Change", plot_type="filled",
                         combine={"expr": "A - B", "refs": {"A": a.uid, "B": b.uid}})
        first, _p = mr.prepare_layers([c, a, b], store)
        a.visible = b.visible = False
        assert mr.needed_now([c, a, b]) == {1, 2}
        b.time_index = 3
        kept = {d.index: d for d in first}
        data, problems = mr.prepare_layers([c, a, b], store, None, kept)
        assert not problems and not any(d.stale for d in data)
        raw = np.asarray(info.dataset["tas"].values)
        assert np.allclose(data[0].z, raw[26] - raw[3])            # the step asked for
        # The formula hidden too: its parts aren't needed now.
        c.visible = False
        assert mr.needed_now([c, a, b]) == set()
        b.time_index = 4
        data, _p = mr.prepare_layers([c, a, b], store, None, {d.index: d for d in data})
        assert [d.stale for d in data] == [True, False, True]
        data, _p = mr.prepare_layers([c, a, b], store, skip_hidden=True)
        assert data == []
    go()
