"""Drawing with the real Cartopy and matplotlib: a map with a filled layer
and arrows on an orthographic projection, drawn and saved; the arrows'
regridding (render/vector_grid.py) against Cartopy's own; and the exported
Python scripts run."""
from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip("xarray")
ccrs = pytest.importorskip("cartopy.crs")
pytest.importorskip("scipy")


def _layers(sample, store=None):
    from esdtools.core import data_model as dm
    if store is not None:
        store.open(sample)                      # (Load Data opens it first)
    return [dm.LayerSpec(name="T", path=sample, variable="tas", plot_type="filled",
                         time_index=7),
            dm.LayerSpec(name="Wind", path=sample, variable="u", v_variable="v",
                         plot_type="vector", time_index=7)]


def _state(projection="Orthographic"):
    from esdtools.core import map_bridge as mb
    return mb.with_projection(mb.default_state(), projection)


def test_draw_and_save(sample, store, tmp_path):
    from esdtools.render import map_render as mr
    specs = _layers(sample, store)
    data, problems = mr.prepare_layers(specs, store)
    assert not problems and len(data) == 2, problems
    opts = mr.options_for({})
    fig = mr.build_figure(_state(), data, 800, 600, 100.0, opts)
    fig.canvas.draw()
    rgba = np.asarray(fig.canvas.buffer_rgba())
    assert rgba.shape[:2] == (600, 800) and rgba[..., :3].std() > 5, "something is drawn"
    for fmt in ("png", "pdf", "svg"):
        path = tmp_path / f"map.{fmt}"
        mr.save(str(path), _state(), data, 8.0, 6.0, 100, opts, fmt=fmt)
        assert path.stat().st_size > 1000, fmt


def test_shaded_fields_as_an_image(sample, store, tmp_path):
    """Save figure › Shaded fields: Image puts the filled layer in the PDF and
    SVG as one picture (the coastlines, arrows and text stay vectors); Vector
    keeps every contour band a shape."""
    from esdtools.render import map_render as mr
    data, problems = mr.prepare_layers(_layers(sample, store), store)
    assert not problems
    opts = mr.options_for({})
    for fmt, picture in (("pdf", b"/Subtype /Image"), ("svg", b"<image")):
        vec, img = tmp_path / f"vector.{fmt}", tmp_path / f"image.{fmt}"
        mr.save(str(vec), _state(), data, 8.0, 6.0, 150, opts, fmt=fmt)
        mr.save(str(img), _state(), data, 8.0, 6.0, 150, opts, fmt=fmt, fields_as_image=True)
        assert picture in img.read_bytes(), fmt
        assert picture not in vec.read_bytes(), fmt


def _field(nlon, nlat):
    lon = np.linspace(-180, 180, nlon, endpoint=False)
    lat = np.linspace(-89, 89, nlat)
    L, P = np.meshgrid(lon, lat)
    u = 10 * np.cos(np.deg2rad(P)) * np.sin(np.deg2rad(2 * L)) + 5
    v = 8 * np.sin(np.deg2rad(3 * P)) * np.cos(np.deg2rad(L))
    return lon, lat, L, P, u, v


def test_vector_grid_matches_cartopy():
    from cartopy.vector_transform import vector_scalar_to_grid
    from esdtools.render.vector_grid import to_grid
    src, tgt = ccrs.PlateCarree(), ccrs.Orthographic(-30, 40)
    ext = tuple(tgt.x_limits) + tuple(tgt.y_limits)
    # Curvilinear coordinates: Cartopy's own interpolation, the same numbers
    # (65,000 points: only those near the arrows are triangulated). Within a
    # small part of the speed: newer Cartopy and SciPy differ from ours in
    # the last digits (up to about 0.01 of a speed of 5 in Cartopy 0.25).
    lon, lat, L, P, u, v = _field(360, 181)
    L2 = L + 3 * np.sin(np.deg2rad(2 * P))
    a = to_grid(src, tgt, (25, 25), L2, P, u, v, ext)
    b = vector_scalar_to_grid(src, tgt, (25, 25), L2, P, u, v, target_extent=ext)
    for k in range(4):
        np.testing.assert_allclose(np.ma.filled(np.ma.asarray(a[k], float), np.nan),
                                   np.ma.filled(np.ma.asarray(b[k], float), np.nan),
                                   rtol=1e-2, atol=2e-2, equal_nan=True)
    # A regular grid: bilinear, within a small part of the speed.
    lon, lat, L, P, u, v = _field(144, 73)
    a = to_grid(src, tgt, (25, 25), lon, lat, u, v, ext)
    b = vector_scalar_to_grid(src, tgt, (25, 25), lon, lat, u, v, target_extent=ext)
    ua, ub = np.asarray(a[2], float), np.ma.filled(np.ma.asarray(b[2], float), np.nan)
    va, vb = np.asarray(a[3], float), np.ma.filled(np.ma.asarray(b[3], float), np.nan)
    both = np.isfinite(ua) & np.isfinite(ub)
    assert both.sum() >= 0.95 * np.isfinite(ub).sum()
    diff = np.hypot(ua - ub, va - vb)[both]
    assert diff.max() < 0.05 * np.hypot(ub, vb)[both].mean(), diff.max()


def test_quiver_shape_as_cartopy():
    import matplotlib.pyplot as plt
    from esdtools.render.vector_grid import quiver_shape
    ax = plt.axes(projection=ccrs.Robinson())
    ext = ax.get_extent(ax.projection)
    own = getattr(ax, "_regrid_shape_aspect", None)
    if own is None:
        pytest.skip("this Cartopy has no _regrid_shape_aspect")
    assert tuple(own(20, ext)) == quiver_shape(ax, 20, ext)
    plt.close("all")


@pytest.mark.parametrize("kind", ["advanced", "simple"])
def test_exported_scripts_run(sample, store, tmp_path, kind):
    from esdtools.core import plot_state
    from esdtools.export import export_code, simple_code
    from esdtools.render import map_render as mr
    specs = _layers(sample, store)
    data, problems = mr.prepare_layers(specs, store)
    assert not problems, problems
    state = _state("Robinson")
    path = tmp_path / f"plot_{kind}.py"
    if kind == "advanced":
        doc = plot_state.make(specs, state, {}, str(path))
        text = export_code.script(state, specs, data, {}, store, doc, 8.0, 5.0)
    else:
        text = simple_code.script(state, specs, data, {}, store, 8.0, 5.0)
    path.write_text(text, encoding="utf-8")
    env = dict(os.environ, MPLBACKEND="Agg")
    run = subprocess.run([sys.executable, str(path)], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]


def test_exported_notebook_runs(sample, store, tmp_path):
    """Export > Jupyter notebook: its code cells, one after another, as Jupyter's
    inline backend runs them (pyplot lets the figure go after each cell)."""
    import json
    from esdtools.export import notebook_code
    from esdtools.render import map_render as mr
    specs = _layers(sample, store)
    data, problems = mr.prepare_layers(specs, store)
    assert not problems, problems
    text = notebook_code.notebook(_state("Robinson"), specs, data, {}, store, 8.0, 5.0)
    cells = [c for c in json.loads(text)["cells"] if c["cell_type"] == "code"]
    script = "\n\nplt.close('all')\n\n".join("".join(c["source"]) for c in cells)
    script += "\n\nfig.savefig('notebook.png', dpi=50)\n"
    path = tmp_path / "notebook_cells.py"
    path.write_text(script, encoding="utf-8")
    env = dict(os.environ, MPLBACKEND="Agg")
    run = subprocess.run([sys.executable, str(path)], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]
    assert (tmp_path / "notebook.png").stat().st_size > 1000


def test_alt_text_on_real_maps(sample, store, tmp_path):
    """Alt text (core/alt_text.py): land and sea told apart by Natural Earth's
    land when Cartopy has it, and the alt text in saved PNG, SVG and PDF files."""
    from esdtools.core import alt_text as A
    from esdtools.render import map_render as mr
    A._LAND.clear()
    if A.on_land(100, 65) is not None:          # the outline is on disk
        assert A.on_land(100, 65) and not A.on_land(-40, 30)
        assert A.place_name(100, 65) == "over Siberia"
        assert A.place_name(-40, 30) == "over the North Atlantic"
    specs = _layers(sample, store)
    data, problems = mr.prepare_layers(specs, store)
    assert not problems, problems
    text = A.alt_text(data, specs, store)
    assert text.startswith(("Map of", "Cross-section of")) and len(text) < 600, text
    for fmt in ("png", "svg", "pdf"):
        path = tmp_path / f"fig.{fmt}"
        mr.save(str(path), _state("Robinson"), data, 6.0, 4.0, 60,
                {"thin": False, "alt_text": "Alt words here"}, fmt=fmt)
        assert b"Alt words here" in path.read_bytes(), fmt


@pytest.mark.parametrize("kind", ["draw", "advanced", "simple"])
def test_highlighted_contours_on_a_map(sample, store, tmp_path, kind):
    """Lines > Highlight on a map: the highlighted value drawn on its own (and
    not again among the other lines), here and in the exported scripts."""
    from esdtools.core import data_model as dm
    from esdtools.core import plot_state
    from esdtools.export import export_code, simple_code
    from esdtools.render import map_render as mr
    store.open(sample)
    specs = [dm.LayerSpec(name="T", path=sample, variable="tas", plot_type="contour",
                          time_index=7,
                          settings={"range": "manual", "levels_text": "260, 270, 280, 290",
                                    "hl_values": [280.0], "hl_color": "#FF0000",
                                    "hl_width": 3.0})]
    data, problems = mr.prepare_layers(specs, store)
    assert not problems, problems
    state = _state("Robinson")
    if kind == "draw":
        fig = mr.build_figure(state, data, 800, 500, 100.0, mr.options_for({}))
        sets = [a for a in fig.axes[0].get_children() if hasattr(a, "levels")]
        levels = [list(s.levels) for s in sets]
        assert [280.0] in levels and all(280.0 not in lv for lv in levels if len(lv) > 1)
        return
    path = tmp_path / f"plot_{kind}.py"
    if kind == "advanced":
        doc = plot_state.make(specs, state, {}, str(path))
        text = export_code.script(state, specs, data, {}, store, doc, 8.0, 5.0)
    else:
        text = simple_code.script(state, specs, data, {}, store, 8.0, 5.0)
    assert "280" in text
    path.write_text(text, encoding="utf-8")
    env = dict(os.environ, MPLBACKEND="Agg")
    run = subprocess.run([sys.executable, str(path)], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]
