"""Gridded › Dots › Size by "This layer's values" on the Plot page (real Qt, off
screen): choosing it reads the layer again, and the dots differ in size."""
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


def test_dots_sized_by_their_own_values(tmp_path):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)            # (the page's tabs change the defaults they show)
    try:
        _check(tmp_path)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _check(tmp_path):
    import numpy as np
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from esdtools.app import window
    from esdtools.render import fields as F
    from esdtools.render import layer_data as LD

    lat, lon = np.linspace(-80, 80, 9), np.arange(0, 360, 30.0)
    z = 15 + 10 * np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]
    path = str(tmp_path / "t.nc")
    xr.Dataset({"tas": (("lat", "lon"), z, {"units": "degC"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    w = window.MainWindow()
    w.store.open(path)
    layer = w.layers[0]
    layer.path, layer.variable, layer.plot_type = path, "tas", "gridded"
    w.go_to_plot()
    _settle(app, 0.5)
    page = w.plot_page
    panel = next(p for p in page._panels if p.layer is layer)
    panel._set("cells", "dots")
    panel._set("dot_size_var", LD.DOT_SELF)
    _settle(app, 1.5)
    d = next(x for x in page._data if x.index == page._layers.index(layer))
    assert d.dot_size_values is not None, "read again with the layer's own values"
    assert F.dot_size_range(d) == pytest.approx((float(z.min()), float(z.max())))
