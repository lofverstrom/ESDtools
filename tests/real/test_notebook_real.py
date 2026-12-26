"""esdtools/notebook.py with the real xarray, netCDF4 and Cartopy: a
map drawn from a notebook is the app's own, pixel for pixel (the same
layers, map and options saved the app's way: render/draw.save), and a plot
goes to a .pstudio and back."""
from __future__ import annotations

import warnings

import numpy as np
import pytest

pytest.importorskip("xarray")
pytest.importorskip("cartopy.crs")
pytest.importorskip("scipy")


def test_variables(sample, capsys):
    from esdtools import notebook as cp
    names = cp.variables(sample)
    assert {"tas", "u", "v"} <= set(names)
    assert "tas" in capsys.readouterr().out


def test_the_same_figure_as_the_app(sample, tmp_path):
    import matplotlib.image as mpimg
    from esdtools import notebook as cp
    from esdtools.render import map_render as mr
    p = cp.plot(sample, "tas", time="1995-06", projection="Robinson", title="T",
                cmap="RdBu_r")
    p.add(var="u,v", style="arrows")
    ours = p.save(str(tmp_path / "notebook.png"), width=8, height=5, dpi=80)
    # The app's way: its layers read for the Plot page, saved by Save figure.
    data, problems = mr.prepare_layers(p.layers, p.store)
    assert not problems
    opts = mr.options_for({"titles": {"center": "T"}})
    opts["thin"], opts["stride"] = False, 1
    theirs = str(tmp_path / "app.png")
    mr.save(theirs, p.map_state, data, 8.0, 5.0, 80, opts)
    a, b = mpimg.imread(ours), mpimg.imread(theirs)
    assert a.shape == b.shape and np.array_equal(a, b), "pixel for pixel"
    assert a[..., :3].std() > 0.05, "something is drawn"
    png = p.png(width=6, height=4, dpi=60)
    assert png[:4] == b"\x89PNG"
    for fmt in ("pdf", "svg"):
        assert (tmp_path / f"m.{fmt}").exists() is False
        p.save(str(tmp_path / f"m.{fmt}"), width=6, height=4)
        assert (tmp_path / f"m.{fmt}").stat().st_size > 1000


def test_steps_region_and_pstudio(sample, tmp_path):
    from esdtools import notebook as cp
    p = cp.plot(sample, "tas", time=1, projection="North Polar Stereo", region="Arctic")
    assert p.map_state["region"] == "Arctic"
    p.step(12)
    assert p.layers[0].time_index == 12 and "1991-01" in p.when
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p.time(-1).step()
    assert any("as far as" in w for w in p.warnings)
    path = p.to_pstudio(str(tmp_path / "arctic.pstudio"))
    q = cp.open(path)
    assert q.map_state == p.map_state
    assert [(s.variable, s.time_index) for s in q.layers] == \
        [(s.variable, s.time_index) for s in p.layers]
    assert q.png(width=5, height=5, dpi=40)[:4] == b"\x89PNG"
