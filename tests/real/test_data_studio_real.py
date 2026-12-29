"""Data Studio (real Qt, off screen): a table opens with its missing values
ticked, Mark as missing empties them, Find lights the cells and Replace all
changes them, a column is renamed; a netCDF file's attribute, storage and CF
fixes, Save as (never the original); the Check page reads a file on a
thread of its own. The settings columns never scroll sideways."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

TABLE = """station,lat,lon,date,temp,rain
Alpha,60.1,10.5,2021-01-01,-3.5,0.0
Alpha,60.1,10.5,2021-02-01,-999,NA
Bravo,45.2,-3.1,2021-01-01,8.1,2.5
Bravo,45.2,-3.1,2021-02-01,9.0,n/a
Charlie,30.0,25.0,2021-01-01,22.5,1.0
Charlie,30.0,25.0,2021-02-01,23.1,--
"""


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def _no_sideways(window):
    from PySide6.QtWidgets import QScrollArea
    for area in window.findChildren(QScrollArea):
        if area.isVisible() and area.widget() is not None and \
                area.horizontalScrollBarPolicy() == 1:        # Qt.ScrollBarAlwaysOff
            assert area.widget().minimumSizeHint().width() <= area.viewport().width() + 1, \
                (area.widget().minimumSizeHint().width(), area.viewport().width())


def test_data_studio(tmp_path):
    import numpy as np
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from esdtools.tools.data_studio.app import build_window, page_for

    assert page_for("a.csv") == "tables" and page_for("b.nc") == "netcdf"
    assert page_for("c.grib") == "check"
    table = tmp_path / "stations.csv"
    table.write_text(TABLE)
    win = build_window()
    win.resize(1500, 900)
    win.show()
    _settle(app)

    # -- a table ---------------------------------------------------------------------------
    assert win.open_path(str(table))
    t = win.page("tables")
    _settle(app)
    assert t.model.rowCount() == 6 and t.model.columnCount() == 6
    assert "6 rows × 6 columns" in t.file.text()
    assert t.read_title.text().startswith("3 stations")
    ticked = [cb.property("missing_text") for cb in t._checks if cb.isChecked()]
    assert set(ticked) == {"-999", "NA", "n/a", "--"}
    assert "a fill number" in t._checks[0].text()
    _no_sideways(win)
    t.mark_missing()
    assert t.doc.frame.at[1, "temp"] == "" and t.undo_btn.isEnabled()
    assert not t._checks and not t.mark_btn.isVisible()
    t.find_box.setText("Bravo")
    t.find()
    assert t.model.found == {(2, "station"), (3, "station")}
    assert t.find_note.text().startswith("2 cells match")
    t.replace_box.setText("Brest")
    t.replace_all()
    assert t.doc.frame.station.tolist()[2:4] == ["Brest", "Brest"]
    assert t.doc.rename("temp", "temperature")
    t.undo()
    t.undo()
    assert t.doc.frame.station.tolist()[2] == "Bravo"
    out = str(tmp_path / "stations_tidy.csv")
    t.doc.save(out)
    assert "-999" not in open(out).read()

    # -- a netCDF file ---------------------------------------------------------------------
    nc = str(tmp_path / "f.nc")
    xr.Dataset({"tas": (("lat", "lon"), np.full((4, 5), 280.0), {"units": "K"})},
               coords={"lat": np.linspace(-60, 60, 4),
                       "lon": np.arange(0, 360, 72.0)}).to_netcdf(nc)
    assert win.open_path(nc)
    n = win.page("netcdf")
    _settle(app)
    variables = n.tree.topLevelItem(3)
    assert variables.childCount() == 1
    n.tree.setCurrentItem(variables.child(0))
    _settle(app)
    assert n.current == ("tas", "var") and n.storage_card.isVisible()
    assert n.table.rowCount() == 1
    n.type_box.setCurrentIndex(n.type_box.findData("float32"))
    n.compress.setChecked(True)
    _settle(app)
    assert n.doc.storage("tas").dtype == "float32" and n.doc.storage("tas").compress
    assert "After the changes" in n.size_text.text()
    fixable = [h for h in n.doc.hints() if h.value is not None]
    assert fixable
    n.fix_all()
    assert n.doc.ds.attrs["Conventions"] == "CF-1.8"
    _no_sideways(win)
    tidy = str(tmp_path / "f_tidy.nc")
    n.doc.save(tidy)
    with xr.open_dataset(tidy) as ds:
        assert ds["tas"].encoding["dtype"] == np.dtype("float32")
        assert "Data Studio from f.nc" in ds.attrs["history"]

    # -- the check -------------------------------------------------------------------------
    win.show_tool("check")
    c = win.page("check")
    for _ in range(200):
        _settle(app, 0.05)
        if c.report is not None:
            break
    assert c.report is not None and c.report.path == nc
    assert c.look_btn.text() == "Look in netCDF"
    c.check(str(table))
    for _ in range(200):
        _settle(app, 0.05)
        if c.report is not None and c.report.path == str(table):
            break
    assert any(f.key == "fill" for v in c.report.variables for f in v.findings)
    win.page("tables").doc.dirty = False
    win.page("netcdf").doc.dirty = False
    win.close()
