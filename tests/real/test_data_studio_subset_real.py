"""Data Studio's Subset and Join pages (real Qt, off screen): a box across
the date line, every 3rd step and some levels saved as a new file (never the
original); a point's record as a table; files joined in time order, a
repeated step kept once, a gap named, a file on another grid left out. The
settings columns never scroll sideways."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_subset_and_join(tmp_path, monkeypatch):
    import numpy as np
    from PySide6.QtWidgets import QApplication, QScrollArea
    app = QApplication.instance() or QApplication([])
    import test_nc_subset as TS
    from esdtools.tools.data_studio import common as K
    from esdtools.tools.data_studio.app import build_window

    a = TS._file(tmp_path / "tas_2000.nc", "2000-01-01", 12)
    b = TS._file(tmp_path / "tas_2001.nc", "2001-01-01", 12, skip=(4, 5))
    c = TS._file(tmp_path / "tas_2002.nc", "2001-10-01", 6)
    coarse = TS._file(tmp_path / "coarse.nc", "2003-01-01", 3, lon=TS.LON[::2])
    win = build_window()
    win.resize(1500, 900)
    win.show()
    _settle(app)

    # -- Subset ------------------------------------------------------------------------
    win.show_tool("subset")
    page = win.page("subset")
    assert page.open(a)
    _settle(app)
    assert len(page._checks) == 2 and page.time_card.isVisible() and \
        page.levels_card.isVisible()
    page.box_edit.setText("150E-90W, 30S-30N")
    page.region_how.set_value("box")
    page._changed()
    page.every.setCurrentIndex(page.every.findData(3))
    page.z_from.setCurrentIndex(1)
    page.z_to.setCurrentIndex(2)
    _settle(app, 0.5)
    assert page.region_note.text() == "144 grid cells in the box"
    assert "4 of 12 steps" in page.kept.text()
    assert page.save_btn.isEnabled()
    for area in win.findChildren(QScrollArea):
        if area.isVisible() and area.widget() is not None and \
                area.horizontalScrollBarPolicy() == 1:
            assert area.widget().minimumSizeHint().width() <= area.viewport().width() + 1
    out = str(tmp_path / "pacific.nc")
    monkeypatch.setattr(K, "save_file", lambda *a_, **k: out)
    page.save_as()
    with xr.open_dataset(out) as ds:
        assert dict(ds.sizes)["time"] == 4 and list(ds.lev.values) == [850.0, 500.0]
        assert ds.lon.values[0] == 155.0 and ds.lon.values[-1] == -95.0
    monkeypatch.setattr(K, "save_file", lambda *a_, **k: a)        # the original
    page.save_as()
    with xr.open_dataset(a) as ds:
        assert dict(ds.sizes)["time"] == 12, "the original is never written"
    # nothing ticked: nothing to save
    page._tick_all(False)
    assert not page.save_btn.isEnabled()
    page._tick_all(True)
    # a point's record as a table
    page.table_how.set_value("point")
    page.lat_edit.setText("51.5")
    page.lon_edit.setText("-0.1")
    table, words = page.table()
    assert len(table) == 12 and "52.5°N" in words
    csv = str(tmp_path / "london.csv")
    monkeypatch.setattr(K, "save_file", lambda *a_, **k: csv)
    page.save_table()
    text = open(csv, encoding="utf-8").read()
    assert text.startswith("# tas from tas_2000.nc") and str(tmp_path) not in text

    # -- Join --------------------------------------------------------------------------
    win.show_tool("join")
    join = win.page("join")
    join.add([c, coarse, a, b])
    _settle(app)
    res = join.result
    assert [os.path.basename(p.path) for p in res.parts] == ["tas_2000.nc", "tas_2001.nc",
                                                             "tas_2002.nc"]
    assert join.table.rowCount() == 4
    assert join.table.item(3, 4).text().startswith("a different grid")
    assert "Missing: 2001-05 to 2001-06" in join.result_text.text()
    joined = str(tmp_path / "joined.nc")
    monkeypatch.setattr(K, "save_file", lambda *a_, **k: joined)
    join.save_as()
    with xr.open_dataset(joined) as ds:
        assert ds.sizes["time"] == 25
        assert (np.diff(ds.time.values).astype(float) > 0).all()
    join.table.selectRow(3)
    join.remove_picked()
    assert len(join.parts) == 3 and not join.result.left_out
    join.clear()
    assert not join.parts and not join.save_btn.isEnabled()
    win.close()
