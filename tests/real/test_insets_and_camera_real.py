"""Map insets (render/insets.py) and the movie's camera on the Movie page
(real libraries, off screen): a locator globe and a zoomed region drawn in a
corner, saved with the plot; a turning globe and keyframes made into frames,
on one step when the data has no time to step through."""
from __future__ import annotations

import os
import sys
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
pytest.importorskip("cartopy")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture
def page(tmp_path):
    from PySide6.QtWidgets import QApplication
    from esdtools.app import window
    app = QApplication.instance() or QApplication([])
    lat, lon = np.linspace(-80, 80, 17), np.arange(0, 360, 20.0)
    path = str(tmp_path / "t.nc")
    xr.Dataset({"tas": (("lat", "lon"), np.cos(np.radians(lat))[:, None] + 0 * lon,
                        {"units": "K"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    w = window.MainWindow()
    w.resize(1400, 900)
    w.store.open(path)
    layer = w.layers[0]
    layer.path, layer.variable, layer.plot_type = path, "tas", "filled"
    w.show()
    w.go_to_plot()
    _settle(app, 0.8)
    yield app, w, w.plot_page
    w.hide()


def _insets(fig):
    return [a for a in fig.axes if getattr(a, "_cp_inset", False)]


def test_a_locator_globe_and_a_zoomed_region(page):
    from esdtools.render import figure as F
    app, w, p = page
    state = p.map_panel.state()
    opts = dict(p.figure_options(), inset={"kind": "locator", "corner": "upper right",
                                           "size": 0.3})
    fig = F.build_figure(state, p._render_layers(), 900, 600, 100, opts)
    (ax2,) = _insets(fig)
    main = fig.axes[0].get_position()
    assert ax2.get_position().x1 <= main.x1 + 1e-6 and ax2.get_position().y1 <= main.y1 + 1e-6
    assert ax2.get_position().x0 > main.x0 + main.width / 2, "upper right"
    opts["inset"] = {"kind": "zoom", "box": [-20.0, 40.0, 30.0, 60.0], "corner": "lower left"}
    fig = F.build_figure(state, p._render_layers(), 900, 600, 100, opts)
    (ax2,) = _insets(fig)
    assert len(ax2.collections) > 0, "the layers drawn in the zoomed region"
    lon0, lon1, lat0, lat1 = ax2.get_extent(crs=__import__("cartopy.crs", fromlist=["x"]).PlateCarree())
    assert lat0 == pytest.approx(30.0, abs=0.5) and lat1 == pytest.approx(60.0, abs=0.5)
    opts["inset"] = {"kind": "none"}
    assert _insets(F.build_figure(state, p._render_layers(), 900, 600, 100, opts)) == []


def test_the_inset_card_is_saved_with_the_plot(page):
    app, w, p = page
    op = p.overlay_panel
    op.inset_kind.set_value("zoom")
    op.inset_kind.changed.emit("zoom")
    op.inset_region.setCurrentIndex(op.inset_region.findData("ar6:MED"))
    op._inset_from_region()
    _settle(app, 0.5)
    saved = p.figure_state()["inset"]
    assert saved["kind"] == "zoom" and saved["box"][2] < 30.0 < saved["box"][3]
    assert [f.value() for f in op.inset_edges] == pytest.approx(saved["box"]), \
        "the box's edges shown in West, East, South and North"
    op.reset_inset()
    assert p.figure_options()["inset"]["kind"] == "none"
    p.apply_state(p.map_panel.state(), dict(p.figure_state(), inset=saved))
    assert op.inset_options()["kind"] == "zoom" and op.inset_zoom_box.isVisibleTo(op)


def test_the_movie_camera(page):
    from esdtools.app.movie_page import MoviePage
    from esdtools.export import camera
    app, w, p = page
    mp = MoviePage()
    mp.set_context(w.layers, w.store, p)
    mp.refresh()
    mp.frames_mode.set_value("still")
    mp.still_frames.setValue(6)
    mp.camera.set_value("spin")
    mp._show_camera()
    assert mp.go_btn.isEnabled(), "no time axis: a movie on this step"
    assert mp.movie_deltas() == [0] * 6
    states = mp.camera_states(p.map_panel.state())
    assert len(states) == 6 and states[0]["projection"] == "Orthographic"
    mp.camera.set_value("keys")
    mp.key_frame.setValue(1)
    mp._add_keyframe()
    v = camera.view_of(p.map_panel.state())
    p._set_map_state(camera.with_view(p.map_panel.state(),
                                      dict(v, zoom=float(v.get("zoom") or 1.0) * 2)))
    mp.key_frame.setValue(6)
    mp._add_keyframe()
    assert [f for f, _v in mp.keyframes] == [0, 5] and mp.keys_list.count() == 2
    states = mp.camera_states(p.map_panel.state())
    zooms = [s["zoom"] for s in states]
    assert zooms[0] == pytest.approx(zooms[-1] / 2) and zooms == sorted(zooms)
    mp.keys_list.setCurrentRow(0)
    mp._show_keyframe()
    assert p.map_panel.state()["zoom"] == pytest.approx(zooms[0])
    mp._remove_keyframe()
    assert len(mp.keyframes) == 1


def test_the_inset_moves_and_has_its_own_look(page):
    from esdtools.render import figure as F
    app, w, p = page
    state = p.map_panel.state()
    base = {"kind": "zoom", "box": [-20.0, 40.0, 30.0, 60.0], "corner": "lower left"}
    opts = dict(p.figure_options(), inset=base)
    (a,) = _insets(F.build_figure(state, p._render_layers(), 900, 600, 100, opts))
    opts["inset"] = dict(base, dx=0.1, dy=0.2, grid_color=None, label_color=None,
                         shade="#FFD000",
                         ocean="#FFFFFF", coast_color="#0000FF", coast_width=1.2)
    fig = F.build_figure(state, p._render_layers(), 900, 600, 100, opts)
    (b,) = _insets(fig)
    main = fig.axes[0].get_position()
    assert b.get_position().x0 - a.get_position().x0 == pytest.approx(0.1 * main.width, rel=0.02)
    assert b.get_position().y0 - a.get_position().y0 == pytest.approx(0.2 * main.height, rel=0.02)
    from cartopy.mpl.gridliner import Gridliner
    assert any(isinstance(x, Gridliner) for x in b.artists), "gridlines on the inset"
    from matplotlib.colors import to_hex
    assert to_hex(b.get_facecolor()) == "#ffffff", "its ocean"
    widths = [getattr(c, "get_linewidth", lambda: None)() for c in b.collections]
    assert any(np.any(np.isclose(np.atleast_1d(x), 1.2)) for x in widths if x is not None), \
        "its coastlines"
    shaded = [pt for pt in fig.axes[0].patches if to_hex(pt.get_facecolor()) == "#ffd000"]
    assert shaded, "the region's box shaded on the main map"


def test_the_inset_cards_look_controls(page, monkeypatch):
    from esdtools.maps import codegen as cg
    from esdtools.render.defaults import DEFAULT_OPTIONS
    from esdtools.ui import studio as studio_ui
    app, w, p = page
    op = p.overlay_panel
    op.inset_kind.set_value("locator")
    op.inset_kind.changed.emit("locator")
    op.inset_dx.valueEdited.emit(5.0)
    pal = cg.palette(p.map_panel.state()["content"])
    # The style's own colors by default; gridlines and labels transparent.
    assert op.inset_swatches["land"].color() == pal["land"].upper()
    assert op.inset_swatches["coast_color"].color() == pal["coast"].upper()
    assert op.inset_swatches["grid_color"].is_no_fill()
    assert not op.inset_fields["grid_width"][0].isEnabled(), "no gridlines: their width dimmed"
    answers = iter(["#336699", "none", "auto"])
    monkeypatch.setattr(studio_ui, "pick_color", lambda *a, **k: next(answers))
    op._pick_inset_look("grid_color")              # a color: gridlines drawn
    assert p.figure_options()["inset"]["grid_color"] == "#336699"
    assert op.inset_fields["grid_width"][0].isEnabled()
    op._pick_inset_look("coast_color")             # Transparent: no coastlines
    assert p.figure_options()["inset"]["coast_color"] == "none"
    op._pick_inset_look("grid_color")              # Reset to default: transparent again
    assert p.figure_options()["inset"]["grid_color"] == DEFAULT_OPTIONS["inset"]["grid_color"]
    assert p.figure_options()["inset"]["dx"] == pytest.approx(0.05)
    op.set_inset({"kind": "zoom", "shade": "#123456", "coast": False})   # (an older save)
    assert op.inset_swatches["shade"].color() == "#123456"
    from esdtools.render import insets
    assert insets.options({"inset": {"coast": False}})["coast_color"] == "none"
