"""esdtools/notebook.py: Plot Studio's maps from a notebook. Layers
are made as the command line makes them, read and drawn by the app's own
code (the same data as prepare_layers gives the Plot page), and a plot goes
to and from a .pstudio file the app opens. On the stand-in xarray (and, to
draw, the stand-in map of test_speed) when the real libraries aren't
installed; tests/real/test_notebook_real.py draws with the real ones."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import warnings

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
import test_speed  # noqa: E402
from esdtools import notebook as cp  # noqa: E402
from esdtools.core import map_bridge as mb  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def _dataset():
    """Three years of monthly tas, u and v on a 30-degree grid."""
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    lat = np.arange(-75.0, 76.0, 30.0)
    lon = np.arange(0.0, 360.0, 30.0)
    step = np.arange(t.size)[:, None, None]
    tas = 280.0 + step + np.cos(np.deg2rad(lat))[None, :, None] * 20 + 0 * lon[None, None, :]
    u = 5.0 + 0 * tas + step * 0.1
    v = -2.0 + 0 * tas
    coords = {"time": TS.DA(t, ("time",), {"axis": "T"}),
              "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"}),
              "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"})}
    data = {"tas": TS.DA(tas, ("time", "lat", "lon"), {"units": "K"}),
            "u": TS.DA(u, ("time", "lat", "lon"), {"units": "m s-1"}),
            "v": TS.DA(v, ("time", "lat", "lon"), {"units": "m s-1"})}
    if TS.REAL:
        return TS.DS({**coords, **data})
    # (The stand-in takes the coordinates apart: else each variable would be
    # taken for a coordinate of the others.)
    return TS.fake_xr.Dataset(data, coords=coords)


class _Maps:
    """Maps drawable without Cartopy: the map engine says it's there (its
    state is handled by the real map code, which needs no Cartopy)."""

    def __enter__(self):
        self.real = mb.available
        mb.available = lambda: (True, "")
        return self

    def __exit__(self, *exc):
        mb.available = self.real


def _plot(**kw):
    store = TS._Store(_dataset())
    with _Maps():
        return cp.plot("f.nc", "tas", store=store, **kw), store


@TS.with_xr
def test_layers_as_the_command_line_makes_them():
    p, store = _plot(time="2001-03", kind="pcolormesh", cmap="RdBu_r")
    spec = p.layers[0]
    assert (spec.variable, spec.plot_type, spec.time_index) == ("tas", "gridded", 14)
    assert spec.settings["cmap"] == "RdBu_r" and p.settings(1)["cmap"] == "RdBu_r"
    assert "n_levels" in p.settings(1), "the app's defaults for the kind"
    p.add(var="u,v", style="barbs", name="Wind")             # the same file
    w = p.layers[1]
    assert (w.variable, w.v_variable, w.plot_type, w.vector_style) == ("u", "v", "vector", "barbs")
    assert w.time_index == 14, "the file's other layer's step (Sync time)"
    p.add("f.nc", "tas", time=-1, kind="contour")
    assert p.layers[2].time_index == 35, "-1: the last step"
    p.add("f.nc", "tas", time=2)
    assert p.layers[3].time_index == 1, "2: the second step, as the app counts"
    try:
        p.style(1, n_levles=5)
        raise AssertionError("an unknown setting")
    except ValueError as exc:
        assert "n_levels" in str(exc), exc
    try:
        p.add("f.nc", "nope")
        raise AssertionError("an unknown variable")
    except ValueError as exc:
        assert "nope" in str(exc)
    p.remove("Wind")
    assert [s.name for s in p.layers] == ["Layer 1", "Layer 3", "Layer 4"]
    assert "Layer 1: tas (gridded), step 15" in repr(p)


@TS.with_xr
def test_time_and_steps():
    p, store = _plot(time=5)
    p.add(var="u,v")
    p.step()
    assert [s.time_index for s in p.layers] == [5, 5]
    p.step(-2)
    assert [s.time_index for s in p.layers] == [3, 3]
    p.time("2002-12")
    assert [s.time_index for s in p.layers] == [35, 35]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        p.step()
    assert [s.time_index for s in p.layers] == [35, 35]
    assert any("as far as" in str(w.message) for w in caught)
    assert "as far as" in p.warnings[-1]


@TS.with_xr
def test_the_map():
    # (Fitting a region needs Cartopy: tests/real/test_notebook_real.py.)
    p, store = _plot(projection="north polar stereo", title="Wind")
    assert p.map_state["projection"] == "NorthPolarStereo"
    assert p._figure["titles"]["center"] == "Wind"
    zoom = p.map_state["zoom"]
    p.zoom(2)
    assert np.isclose(p.map_state["zoom"], zoom * 2)
    p.map(coastlines=False)
    assert p.map_state["content"]["coastlines"] is False
    try:
        p.projection("Robinsen")
        raise AssertionError("an unknown projection")
    except ValueError as exc:
        assert "Robinson" in str(exc)


@TS.with_xr
def test_the_same_data_as_the_plot_page_and_drawn():
    p, store = _plot(time=7)
    p.add(var="u,v", style="arrows")
    data = p.data()
    page, _problems = mr.prepare_layers(p.layers, store)
    assert len(data) == 2
    assert np.array_equal(np.asarray(data[0].z), np.asarray(page[0].z))
    assert np.array_equal(np.asarray(data[1].u), np.asarray(page[1].u))
    assert p.when == "Layer 1: 2000-07-15; Layer 2: 2000-07-15", "step 7: July"
    p.hide(2)
    assert [d.index for d in p.data()] == [0], "a hidden layer isn't drawn"
    # (Arrows need Cartopy's map, so the stand-in map draws the field alone:
    # tests/real/test_notebook_real.py draws both.)
    saved = test_speed._install_fakes()               # (a map without Cartopy)
    try:
        png = p.png(width=6, height=4, dpi=50)
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 1000
        assert p._repr_png_()[:4] == b"\x89PNG"
        with tempfile.TemporaryDirectory() as tmp:
            out = p.save(os.path.join(tmp, "map.png"), width=6, height=4, dpi=50)
            assert os.path.getsize(out) > 1000
        fig = p.figure(6, 4)
        assert fig.axes, "a matplotlib Figure"
    finally:
        test_speed._restore(saved)


@TS.with_xr
def test_to_and_from_the_app():
    from esdtools.core import plot_state
    p, store = _plot(time=3, projection="Robinson", title="T", cmap="viridis")
    p.add(var="u,v")
    with tempfile.TemporaryDirectory() as tmp:
        path = p.to_pstudio(os.path.join(tmp, "fig"))
        assert path.endswith(".pstudio")
        layers, map_state, figure, _notes = plot_state.read(path)
        assert [(s.variable, s.time_index) for s in layers] == [("tas", 2), ("u", 2)]
        assert layers[0].settings["cmap"] == "viridis"
        assert map_state["projection"] == "Robinson" and figure["titles"]["center"] == "T"
        with _Maps(), warnings.catch_warnings():
            warnings.simplefilter("ignore")         # ("f.nc" is the stand-in's)
            q = cp.open(path, store=store)
        assert [s.variable for s in q.layers] == ["tas", "u"]
        assert q.map_state["projection"] == "Robinson"
        assert q._figure["titles"]["center"] == "T"


def test_no_qt():
    """The notebook module and the code it draws with don't load Qt."""
    code = ("import sys; sys.path.insert(0, 'src'); "
            "from esdtools import notebook; "
            "from esdtools.render import map_render, figure, draw; "
            "from esdtools.core import cli, plot_state, timeline; "
            "print('PySide6' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == "False", out


@TS.with_xr
def test_variables_printed_where_the_notebook_shows_them():
    """The list goes to sys.stdout as it is when called (a notebook's cell
    output), not the one there was when the code was imported (the terminal
    Jupyter was started from)."""
    import contextlib
    import io
    store = TS._Store(_dataset())
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        names = cp.variables("f.nc", store=store)
    assert {"tas", "u", "v"} <= set(names)
    assert "tas" in buf.getvalue() and "m s-1" in buf.getvalue()
