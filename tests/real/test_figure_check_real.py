"""The figure check in Save figure (real Qt, off screen): a filled map in jet
with a colorbar label without units, to be saved 3 in wide, shows the
"Before saving" window with three things; its fixes give the layer viridis
and a label with {unit}, and the width that makes the text big enough;
once all are fixed Save anyway reads Save; and Go back saves nothing.
Nothing to look at: no window at all."""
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


def test_figure_check_before_saving(tmp_path, monkeypatch):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
    try:
        _check(tmp_path, monkeypatch)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _check(tmp_path, monkeypatch):
    import numpy as np
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from esdtools.app import window
    from esdtools.ui import figure_check_dialog as fcd

    lat, lon = np.linspace(-80, 80, 17), np.arange(0, 360, 20.0)
    z = 15 + 10 * np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]
    path = str(tmp_path / "t.nc")
    xr.Dataset({"tas": (("lat", "lon"), z, {"units": "degC"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    w = window.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.store.open(path)
    layer = w.layers[0]
    layer.path, layer.variable, layer.plot_type = path, "tas", "filled"
    w.go_to_plot()
    _settle(app, 0.5)
    page = w.plot_page
    panel = next(p for p in page._panels if p.layer is layer)
    panel._set("cmap", "jet")
    panel._set("cbar_label", "Temperature")
    _settle(app, 0.5)
    remembered = []
    monkeypatch.setattr(page, "_remember_width", lambda v: remembered.append(v))

    seen = {}

    def fix_all(self):
        seen["keys"] = [f.key for f in self.findings]
        seen["first"] = self.save_btn.text()
        for f in list(self.findings):
            btn = self._buttons.get(id(f))
            if btn is not None:
                btn.click()
        seen["after"] = self.save_btn.text()
        seen["left"] = self.left()
        return 1

    monkeypatch.setattr(fcd.FigureCheckDialog, "exec", fix_all)
    width = page.check_figure(3.0, saving=True)
    assert {"small_text", "rainbow", "units"} <= set(seen["keys"]), seen["keys"]
    assert seen["first"] == "Save anyway" and seen["after"] == "Save" and not seen["left"]
    assert width is not None and width > 3.0 and remembered == [width]
    assert layer.settings["cmap"] == "viridis" and layer.settings["cbar_label"] == \
        "Temperature ({unit})"

    # Nothing left to look at (at its new width): no window.
    def never(self):
        raise AssertionError("no window when there is nothing to look at")

    monkeypatch.setattr(fcd.FigureCheckDialog, "exec", never)
    assert page.check_figure(width, saving=True) == width

    # Go back: nothing saved.
    panel._set("cmap", "jet")
    _settle(app, 0.3)
    monkeypatch.setattr(fcd.FigureCheckDialog, "exec", lambda self: 0)
    assert page.check_figure(width, saving=True) is None
    for spec in w.layers:
        spec.processing = {}
    w._dirty = False if hasattr(w, "_dirty") else None
    w.hide()
