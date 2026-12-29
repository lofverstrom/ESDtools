"""Richer line plots in the window (real Qt, off screen): a line layer's
Trend & y axis card (Right puts it on a second axis, and the Figure tab
then shows Right axis; a trend from a year says its slope; a date that
isn't one is said); the Figure tab's Periods & dates (a line that can't be
read is said; the plot gets the shading); and the Axes card's ranges fit
the tab's column (nothing cut off at the side)."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
pytest.importorskip("pandas")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_line_extras_in_the_window(tmp_path):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
    try:
        _check(tmp_path)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _check(tmp_path):
    from PySide6.QtWidgets import QApplication, QScrollArea
    app = QApplication.instance() or QApplication([])
    from test_line_extras import _line_layers

    from esdtools.app import window
    from esdtools.core import plot_state
    specs, _data, _store = _line_layers(tmp_path, xr)
    for s in specs:
        s.settings = {"color": s.settings["color"]}       # (plain: set here below)
    plot = str(tmp_path / "lines.pstudio")
    plot_state.write(plot, plot_state.make(specs, {}, {}, plot))
    w = window.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.load_plot_state(plot)
    _settle(app, 0.5)
    w.go_to_plot()
    _settle(app, 1.0)
    page = w.plot_page
    temp = next(p for p in page._panels if p.layer.variable == "temp")
    ice = next(p for p in page._panels if p.layer.variable == "ice")
    fp = page.figure_panel
    assert not fp.y2label_row.isVisibleTo(fp)

    ice.y_axis.changed.emit("right")
    _settle(app, 0.8)
    assert ice.layer.settings["y_axis"] == "right"
    assert fp.y2label_row.isVisibleTo(fp), "Right axis shown once a line is on it"

    temp.trend_mode.changed.emit("linear")
    _settle(app, 0.3)
    temp.trend_from.setText("1980s")
    temp._set_trend_span("trend_from", temp.trend_from)
    assert "isn't a date" in temp.trend_note.text()
    assert temp.layer.settings.get("trend_from", "") == ""
    temp.trend_from.setText("1980")
    temp._set_trend_span("trend_from", temp.trend_from)
    _settle(app, 0.5)
    assert temp.trend_note.text().startswith("Trend: +0.20 °C per decade (1980–2023")

    fp.period_edits["periods_text"].setPlainText("1991-2020 Normal\nsoon")
    _settle(app, 1.2)
    assert "soon" in fp.periods_note.text()
    assert fp.section()["periods_text"] == "1991-2020 Normal\nsoon"
    assert page.figure_options()["section"]["periods_text"].startswith("1991-2020")

    page.tabs.setCurrentWidget(fp)
    _settle(app, 0.5)
    sc = fp.findChild(QScrollArea)
    assert sc.widget().minimumSizeHint().width() <= sc.viewport().width(), \
        "the Figure tab fits its column"
    for spec in w.layers:
        spec.processing = {}
    w._dirty = False if hasattr(w, "_dirty") else None
    w.hide()
