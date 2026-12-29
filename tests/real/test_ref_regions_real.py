"""Standard regions in the window (real Qt, off screen): the Overlays tab's
Standard regions card (Show, the picker, the look) goes into the figure
options, is saved with the plot and comes back, and Undo takes it back;
Pre-process › Mask › Standard regions sets the layer's region shapes; and a
region series over an AR6 region uses its outline, and Add as a line layer
keeps it."""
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


def test_standard_regions_in_the_window(tmp_path):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
    try:
        _check(tmp_path)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _check(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from test_ref_regions import _expected, _grid_file

    from esdtools.app import window
    from esdtools.app.preprocess_page import PreprocessPage
    from esdtools.core import data_model as dm
    from esdtools.core import ref_regions as RR
    path, lon, lat = _grid_file(tmp_path, xr)
    w = window.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.store.open(path)
    layer = w.layers[0]
    layer.path, layer.variable, layer.plot_type = path, "v", "filled"
    w.go_to_plot()
    _settle(app, 0.8)
    page = w.plot_page
    op = page.overlay_panel

    # -- Overlays › Standard regions ---------------------------------------------------
    assert page.figure_options()["regions"]["show"] == "none"
    op.regions_show.setCurrentIndex(op.regions_show.findData("all"))
    _settle(app, 0.3)
    assert page.figure_options()["regions"]["show"] == "all"
    assert not op.regions_picker.isVisibleTo(op)
    op.regions_picker.edit.setText("MED, npo, nowhere")
    op.regions_picker._typed()
    _settle(app, 0.3)
    regions = page.figure_options()["regions"]
    assert regions["show"] == "list" and regions["codes"] == ["ar6:MED", "ar6:NPO"]
    assert "Not a region: nowhere" in op.regions_picker.note.text()
    op.regions_width.valueEdited.emit(2.0)
    _settle(app, 0.8)
    saved = page.figure_state()["regions"]
    assert saved["codes"] == ["ar6:MED", "ar6:NPO"] and saved["width"] == 2.0
    # Back from a saved plot (the figure settings), then Undo.
    op.set_regions(None)
    assert page.figure_options()["regions"]["show"] == "none"
    page.apply_state({}, dict(page.figure_state(), regions=saved))
    assert page.figure_options()["regions"]["codes"] == ["ar6:MED", "ar6:NPO"]
    _settle(app, 1.0)
    op.regions_show.setCurrentIndex(op.regions_show.findData("cmip7"))
    _settle(app, 1.5)
    page.undo()
    _settle(app, 0.5)
    assert page.figure_options()["regions"]["show"] == "list", "Undo takes it back"

    # -- Pre-process › Mask › Standard regions ---------------------------------------------
    pre = PreprocessPage(w.store)
    pre.set_layers([layer], 0)
    _settle(app, 0.2)
    pre.region_on.setChecked(True)
    pre.region_kind.changed.emit("shapes")
    pre.region_kind.set_value("shapes")
    pre.region_picker._set_and_say(["ar6:SAS"])
    _settle(app, 0.2)
    assert layer.processing.get("region_shapes") == ["ar6:SAS"]
    assert pre.region_picker.isVisibleTo(pre)
    pre.region_kind.changed.emit("box")
    assert not layer.processing.get("region_shapes"), "A box again: no regions"
    layer.processing = {}

    # -- a region series over an AR6 region, and its line layer ---------------------------------
    name = RR.find("SAS").words
    dlg = page.show_region_series(RR.find("SAS").box, name)
    for _ in range(300):
        _settle(app, 0.03)
        if dlg.series is not None:
            break
    want, n = _expected(lon, lat, "ar6:SAS", step=0)
    assert dlg.series.points == n
    assert float(dlg.series.values[0]) == pytest.approx(want, abs=1e-5)
    dlg.layer_btn.click()
    _settle(app, 0.5)
    line = w.layers[0]
    assert line.where.get("shapes") == ["ar6:SAS"]
    from esdtools.render import layer_data as LD
    out, problems = LD.prepare_layers([line], w.store)
    assert not problems and float(out[0].z[0]) == pytest.approx(want, abs=1e-5)
    for spec in w.layers:
        spec.processing = {}
    w._dirty = False if hasattr(w, "_dirty") else None
    w.hide()
    del dm
