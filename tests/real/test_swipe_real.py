"""Swipe compare (real Qt, off screen): the map toolbar's button opens the
window; left is the plot now, right the plot half a year on; both are drawn
and their maps meet; one layer alone can be chosen, and Swap swaps; the
line moves with a click and the arrow keys; and the page itself is unchanged."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
pd = pytest.importorskip("pandas")
pytest.importorskip("cartopy")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def _data(path):
    import numpy as np
    t = pd.date_range("2000-01-01", periods=12, freq="MS") + pd.Timedelta(days=14)
    lat = np.linspace(-80, 80, 17)
    lon = np.arange(0, 360, 20.0)
    z = (10 + 15 * np.cos(np.radians(lat))[None, :, None]
         + 8 * np.cos(np.arange(12) * 2 * np.pi / 12)[:, None, None] + 0 * lon)
    xr.Dataset({"tas": (("time", "lat", "lon"), z, {"units": "degC"})},
               coords={"time": t, "lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)


def _wait(app, win, seq=None):
    for _ in range(400):
        _settle(app, 0.05)
        if win.view.a is not None and (seq is None or win._seq == seq) and \
                not win._timer.isActive():
            _settle(app, 0.3)
            return
    raise AssertionError("not drawn")


def test_swipe_compare(tmp_path):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
    try:
        _check(tmp_path)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _check(tmp_path):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from esdtools.app import window

    path = str(tmp_path / "t.nc")
    _data(path)
    w = window.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.store.open(path)
    layer = w.layers[0]
    layer.path, layer.variable, layer.plot_type = path, "tas", "filled"
    w.go_to_plot()
    _settle(app, 0.8)
    page = w.plot_page
    before = (layer.time_index, layer.visible, dict(layer.settings))

    page.view.swipe_btn.click()
    win = page._swipe_window
    win.resize(1000, 700)
    _wait(app, win)
    assert win.side(0).what == -1 and win.side(1).what == -1
    assert win.time_box[0].currentIndex() == 0 and win.time_box[1].currentIndex() == 6
    assert win.view.words[1].startswith("The plot · ") and "07" in win.view.words[1]
    assert win.view.a_axes == pytest.approx(win.view.b_axes, abs=1.0), "the maps meet"
    assert win.view.note == ""
    assert win.view.a.size() == win.view.b.size()
    # The two pictures differ (January 8 °C warmer than July everywhere).
    assert win.view.a != win.view.b

    # One layer alone; Swap.
    win.show_box[1].setCurrentIndex(win.show_box[1].findData(0))
    _wait(app, win)
    assert win.side(1).what == 0 and win.view.words[1].startswith(layer.name)
    win.swap()
    _wait(app, win)
    assert win.side(0).what == 0 and win.side(1).what == -1

    # The line: a click, the arrow keys.
    v = win.view
    ev = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(v.width() * 0.25, 20),
                     QPointF(v.width() * 0.25, 20), Qt.LeftButton, Qt.LeftButton,
                     Qt.NoModifier)
    v.mousePressEvent(ev)
    assert v.split == pytest.approx(0.25, abs=0.01)
    from PySide6.QtGui import QKeyEvent
    v.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
    assert v.split == pytest.approx(0.27, abs=0.01)

    assert (layer.time_index, layer.visible, dict(layer.settings)) == before, "unchanged"
    win.close()
    for spec in w.layers:
        spec.processing = {}
    w._dirty = False if hasattr(w, "_dirty") else None
    w.hide()
