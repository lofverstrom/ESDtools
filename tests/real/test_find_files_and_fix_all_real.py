"""Load Data (real Qt, off screen): Find files (a folder's files found by what
they hold, picked and opened) and the data check's Fix all."""
from __future__ import annotations

import os
import sys
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
pytest.importorskip("netCDF4")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_find_files_in_a_folder(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from esdtools import SETTINGS_ID
    from esdtools.core import file_index as FI
    monkeypatch.setattr(FI, "index_dir", lambda: str(tmp_path / "cache"))
    app = QApplication.instance() or QApplication([])
    settings = QSettings(*SETTINGS_ID)
    before = settings.value("find/folder")
    settings.remove("find/folder")
    try:
        _find(app, tmp_path)
    finally:                                   # (the folder remembered as it was)
        if before:
            settings.setValue("find/folder", before)
        else:
            settings.remove("find/folder")


def _find(app, tmp_path):
    from esdtools.app.find_files_dialog import FindFilesDialog
    for name, var, freq in (("one.nc", "tas", "mon"), ("two.nc", "pr", "day")):
        xr.Dataset({var: (("lat", "lon"), np.zeros((2, 3)))},
                   attrs={"variable_id": var, "frequency": freq}).to_netcdf(tmp_path / name)
    d = FindFilesDialog(None, folder="")
    d.set_folder(str(tmp_path), wait=True)
    assert d.list.count() == 2
    assert "Variables" in d.facets.text() and str(tmp_path) not in d.folder_label.text(), \
        "the folder by its name only"
    d._add_word("pr")
    d._search()
    assert d.list.count() == 1 and d.list.currentItem().text().startswith("two.nc")
    d._open()
    assert d.path() == os.path.join(str(tmp_path), "two.nc")
    _settle(app)


def test_fix_all_on_load_data(tmp_path):
    import copy

    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)            # (the page's tabs change the defaults they show)
    try:
        _fix_all(tmp_path)
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def _fix_all(tmp_path):
    from PySide6.QtWidgets import QApplication
    from esdtools.app import window
    from esdtools.app.load_page import LayerEditor
    from esdtools.core import data_check
    app = QApplication.instance() or QApplication([])
    lat, lon = np.linspace(-80, 80, 9), np.arange(0, 360, 30.0)
    z = np.full((12, 9, 12), 1.0)
    z[:, 0, 0] = -999.0                                  # a fill value left in
    z[:, 1, 1] = -5.0                                    # rain below zero
    t = np.array([f"2001-{m:02d}-15" for m in range(1, 13)], dtype="datetime64[ns]")
    path = str(tmp_path / "pr.nc")
    xr.Dataset({"pr": (("time", "lat", "lon"), z, {"units": "mm/day", "long_name": "rain"})},
               coords={"time": t, "lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    w = window.MainWindow()
    w.show()
    _settle(app, 0.3)
    ed = w.findChild(LayerEditor)
    data_check.forget()
    ed.load_file(path, wait=True)
    _settle(app, 2.0)
    panel = ed.check_panel
    assert {"fill", "range"} <= {f.key for f in panel.findings}, [f.key for f in panel.findings]
    assert panel.fix_all_btn.isVisibleTo(panel)
    panel.fix_all_btn.click()
    _settle(app, 2.0)
    p = ed.layer.processing or {}
    assert -999.0 in (p.get("mask_equal") or []) and p.get("mask_below") == 0.0
    assert not {"fill", "range"} & {f.key for f in panel.findings}
    w.hide()
