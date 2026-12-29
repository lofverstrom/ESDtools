"""Start from an example (real Qt, off screen): the gallery shows a card for
each example by theme, with its picture once drawn; search narrows them;
an example whose data is missing can't be opened; a double click opens one.
Through the window (Load ▾ › An example…) the example is loaded as a saved
plot is, and Save still starts in the folder it did before."""
from __future__ import annotations

import os
import sys
import time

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


def test_the_gallery(tmp_path, monkeypatch):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))   # (pictures: here)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    try:
        _check(tmp_path, monkeypatch)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _check(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from test_gallery import _examples

    from esdtools.app import example_gallery as EG
    from esdtools.core import gallery as G
    root, _nc = _examples(tmp_path, xr)
    plots = G.find_examples(root)

    dlg = EG.ExampleGallery(None, plots)
    dlg.resize(1100, 760)
    dlg.show()
    _settle(app, 0.3)
    assert len(dlg.cards) == 4
    for _ in range(400):
        _settle(app, 0.05)
        if not dlg._queue and not dlg._drawing:
            break
    warm = next(c for c in dlg.cards if c.ex.title == "Warm seas")
    assert warm.pic.pixmap() is not None and not warm.pic.pixmap().isNull(), "drawn"
    gone = next(c for c in dlg.cards if c.ex.title == "Gone")
    dlg._select(gone)
    assert not dlg.open_btn.isEnabled(), "its data is missing"
    dlg.search.setText("warm")
    _settle(app, 0.1)
    assert [c.ex.title for c in dlg.cards] == ["Warm seas"]
    dlg.cards[0].opened.emit(dlg.cards[0])          # (a double click)
    assert dlg.chosen == warm.ex.path and dlg.result() == 1

    # -- through the window ------------------------------------------------------------
    from esdtools.app import window
    from esdtools.app.window import SETTINGS
    w = window.MainWindow()
    w.resize(1500, 950)
    w.show()
    _settle(app, 0.3)
    before = QSettings(*SETTINGS).value("state_dir", "")
    try:
        _through_the_window(app, w, warm, tmp_path, monkeypatch, EG, SETTINGS)
    finally:
        QSettings(*SETTINGS).setValue("state_dir", before or "")   # (yours, as it was)


def _through_the_window(app, w, warm, tmp_path, monkeypatch, EG, SETTINGS):
    from PySide6.QtCore import QSettings
    QSettings(*SETTINGS).setValue("state_dir", str(tmp_path / "mine"))

    def choose(self):
        self.chosen = warm.ex.path
        return 1

    monkeypatch.setattr(EG.ExampleGallery, "exec", choose)
    assert w.open_plot_state("example")
    _settle(app, 0.5)
    assert [s.variable for s in w.layers] == ["tos"]
    assert os.path.basename(w.layers[0].path) == "sst.nc"
    assert QSettings(*SETTINGS).value("state_dir") == str(tmp_path / "mine")
    menu = w.editors[0].open_btn.menu()                 # (Load Data's Load plot ▾)
    assert [a.text() for a in menu.actions()] == ["A plot file…", "An example…"]
    menu = w.plot_page.load_btn.menu()                  # (the Plot page's Load ▾)
    assert [a.text() for a in menu.actions()] == ["A plot file…", "An example…"]
    for spec in w.layers:
        spec.processing = {}
    w._dirty = False if hasattr(w, "_dirty") else None
    w.hide()
