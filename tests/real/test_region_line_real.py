"""Time series of a region › Add as a line layer (real Qt, off screen): the
region's record becomes a layer of its own, a line along time with the same
numbers as the window's; it goes first so the Plot page shows it; a second
region adds a second line, in another color, on the same axes; the same
region twice adds nothing; and the map's layer stays."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
pd = pytest.importorskip("pandas")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def _data(path):
    import numpy as np
    rng = np.random.default_rng(1)
    t = pd.date_range("2000-01-01", periods=36, freq="MS") + pd.Timedelta(days=14)
    lat = np.linspace(-87.5, 87.5, 36)
    lon = np.arange(0, 360, 10.0)
    z = (15 + 10 * np.cos(np.radians(lat))[None, :, None]
         + 3 * np.sin(np.arange(36) * 2 * np.pi / 12)[:, None, None]
         + rng.normal(0, 0.5, (36, 36, 36)))
    xr.Dataset({"tas": (("time", "lat", "lon"), z, {"units": "degC", "long_name": "temp"})},
               coords={"time": t, "lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)


def test_region_series_as_a_line_layer(tmp_path):
    # The window puts the Settings page's colormap into the plot defaults
    # (window._apply_layer_defaults): kept as they were for the tests after.
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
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
    from esdtools.core import data_model as dm
    from esdtools.render import layer_data as LD

    path = str(tmp_path / "t.nc")
    _data(path)
    w = window.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.store.open(path)
    first = w.layers[0]
    first.path, first.variable, first.plot_type = path, "tas", "filled"
    w.go_to_plot()
    _settle(app, 0.5)
    page = w.plot_page

    def series_for(box, name):
        dlg = page.show_region_series(box, name)
        for _ in range(300):
            _settle(app, 0.03)
            if dlg.series is not None:
                return dlg
        raise AssertionError("no series")

    # -- the first region --------------------------------------------------------------
    box = (-170.0, -120.0, -5.0, 5.0)
    dlg = series_for(box, "Niño 3.4")
    assert dlg.layer_btn.isEnabled()
    dlg.layer_btn.click()
    _settle(app, 0.3)
    assert len(w.layers) == 2
    line = w.layers[0]
    assert line.name == "tas over Niño 3.4" and not line.auto_named
    assert (line.view, line.axes, line.plot_type) == ("hovmoller", {"y": ""}, "line")
    assert line.where["mode"] == "region" and line.where["lon0"] == -170.0
    assert w.layers[1] is first and first.view == "map", "the map's layer stays"
    assert line.settings["legend_label"] == "Niño 3.4"
    assert page.legend_options().get("show", "off") != "off", "the legend switched on"
    out, problems = LD.prepare_layers([line], w.store)
    assert not problems
    y = np.asarray(out[0].z, float).ravel()
    assert np.allclose(y, dlg.series.values, atol=1e-5), "the window's numbers"

    # -- a second region: a second line, another color, after the first ---------------------
    dlg = series_for((0.0, 60.0, 30.0, 60.0), "")
    dlg.layer_btn.click()
    _settle(app, 0.3)
    assert len(w.layers) == 3
    assert w.layers[0] is line and w.layers[1].name.startswith("tas over ")
    assert w.layers[1].settings["color"] != line.settings["color"]
    assert w.layers[1].settings["legend_label"] == "0°–60°E, 30°N–60°N"
    assert w.layers[2] is first

    # -- the same region again: nothing new --------------------------------------------
    dlg = series_for(box, "Niño 3.4")
    dlg.layer_btn.click()
    _settle(app, 0.3)
    assert len(w.layers) == 3

    # -- it is saved with the plot (a plain layer) -------------------------------------
    again = dm.LayerSpec.from_dict(line.to_dict())
    assert again.where == line.where and again.view == "hovmoller"
    for spec in w.layers:
        spec.processing = {}
    w._dirty = False if hasattr(w, "_dirty") else None
    w.hide()
