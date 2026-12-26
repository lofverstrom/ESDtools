"""A box behind the reference arrow, with the real Cartopy: drawn on the map,
and written into the advanced script, which runs."""
from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip("xarray")
pytest.importorskip("cartopy.crs")
pytest.importorskip("scipy")


def test_key_box_drawn_and_exported(sample, store, tmp_path):
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.core import plot_state
    from esdtools.export import export_code
    from esdtools.render import map_render as mr
    store.open(sample)
    spec = dm.LayerSpec(name="Wind", path=sample, variable="u", v_variable="v",
                        plot_type="vector", time_index=3,
                        settings={"key_box": True, "key_box_color": "#FFFF00",
                                  "key_box_edge": "#FF0000", "key_box_edge_width": 2.0,
                                  "key_box_pad": 5.0})
    data, problems = mr.prepare_layers([spec], store)
    assert not problems, problems
    state = mb.with_projection(mb.default_state(), "Robinson")
    opts = mr.options_for({})
    fig = mr.build_figure(state, data, 800, 500, 100.0, opts)
    fig.canvas.draw()
    rgba = np.asarray(fig.canvas.buffer_rgba())
    yellow = (rgba[..., 0] > 240) & (rgba[..., 1] > 240) & (rgba[..., 2] < 40)
    assert yellow.sum() > 300, "the box behind the reference arrow"
    path = tmp_path / "boxed.py"
    doc = plot_state.make([spec], state, {}, str(path))
    text = export_code.script(state, [spec], data, {}, store, doc, 8.0, 5.0)
    assert "def box_behind_key" in text and "box_behind_key(ax, qk" in text
    path.write_text(text, encoding="utf-8")
    run = subprocess.run([sys.executable, str(path)], cwd=str(tmp_path),
                         env=dict(os.environ, MPLBACKEND="Agg"),
                         capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]
