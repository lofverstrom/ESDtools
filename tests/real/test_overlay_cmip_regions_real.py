"""Overlays › Add to the map › Regions on the Plot page (real Qt, off screen):
Modes (a mode of variability's box) or CMIP (the AR6 reference regions and the
CMIP7 domains, by land, ocean, continent or ocean, or typed in by acronym, long
name or continent), added as outlined polygons."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("cartopy")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_cmip_regions_listed_and_added():
    import copy

    from PySide6.QtWidgets import QApplication
    from esdtools.app import window
    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)            # (the page's tabs change the defaults they show)
    app = QApplication.instance() or QApplication([])
    try:
        w = window.MainWindow()
        w.go_to_plot()
        _settle(app, 0.5)
        op = w.plot_page.overlay_panel
        assert op.region_kind_seg.value() == "modes"
        assert op.mode_box.isVisibleTo(op) and not op.cmip_box.isVisibleTo(op)
        op.region_kind_seg.set_value("cmip")
        op._show_region_kind()
        assert op.cmip_box.isVisibleTo(op) and not op.mode_box.isVisibleTo(op)

        op.cmip_group.setCurrentIndex(op.cmip_group.findData("Europe"))
        items = [op.cmip_combo.itemData(i) for i in range(op.cmip_combo.count())]
        assert items == ["*", "ar6:NEU", "ar6:WCE", "ar6:EEU", "ar6:MED"]
        op.cmip_which.setCurrentIndex(op.cmip_which.findData("ocean"))
        items = [op.cmip_combo.itemData(i) for i in range(op.cmip_combo.count())]
        assert items == ["ar6:MED"], "Europe's ocean regions: the Mediterranean alone"
        op.cmip_which.setCurrentIndex(op.cmip_which.findData("cmip7"))
        assert not op.cmip_group.isEnabled()
        op.cmip_which.setCurrentIndex(op.cmip_which.findData("ar6"))
        op.cmip_combo.setCurrentIndex(0)                       # All 4 of Europe
        before = len(op.items()) if hasattr(op, "items") else len(op._items)
        added = op._add_ref_regions(op._cmip_choice())
        assert [a["name"] for a in added][:2] == ["N. Europe (AR6 NEU)",
                                                  "West & Central Europe (AR6 WCE)"]
        assert all(a["kind"] == "polygon" and a["fill_alpha"] == 0.0
                   and not a["great_circle"] for a in added)
        assert len(op._items) == before + 4

        op.cmip_picker.edit.setText("Northwestern North America, Pacific, nh, glb")
        op.cmip_picker._typed()
        assert op.cmip_picker.keys()[:4] == ["ar6:NWN", "ar6:NPO", "ar6:EPO", "ar6:SPO"]
        added = op._add_ref_regions(op.cmip_picker.keys())
        kinds = [(a["name"].split(" (")[0], a["kind"]) for a in added]
        assert kinds == [("N.W. North America", "polygon"), ("N. Pacific Ocean", "polygon"),
                         ("Equatorial Pacific Ocean", "polygon"),
                         ("S. Pacific Ocean", "polygon"), ("Northern Hemisphere", "line")]
        npo = added[1]
        assert max(p[0] for p in npo["points"]) > 180.0, "across the date line: one shape"
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def test_regions_added_take_the_chosen_color_width_and_style():
    import copy

    from PySide6.QtWidgets import QApplication
    from esdtools.app import window
    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)
    app = QApplication.instance() or QApplication([])
    try:
        w = window.MainWindow()
        w.go_to_plot()
        _settle(app, 0.5)
        op = w.plot_page.overlay_panel
        op._region_look["edge"] = "#1F77B4"
        op.region_color.set_color("#1F77B4")
        op.region_width.set_value(3.0)
        op.region_width.valueEdited.emit(3.0)
        op.region_style.setCurrentIndex(op.region_style.findData("--"))
        mode = op._add_mode_box("nino34") or op._add_mode_box(op.mode_combo.itemData(1))
        added = op._add_ref_regions(["ar6:NPO", "cmip7:nh"]) + [mode]
        assert len(added) == 3
        for item in added:
            assert (item["edge"], item["width"], item["style"]) == ("#1F77B4", 3.0, "--"), item
        assert added[1]["kind"] == "line" and added[2]["kind"] == "rect"
        assert added[0]["fill_alpha"] == 0.0 and added[2]["fill_alpha"] == 0.0
        assert max(p[0] for p in added[0]["points"]) > 180.0
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)
