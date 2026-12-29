"""The Caption box on the Plot page's Map tab (real Qt, off screen): written
from the plot and following it, kept as edited (with the plot file, and by
Undo), Write it again, and Export's item going to it."""
from __future__ import annotations

import os
import sys

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("xarray")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def test_caption_box():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import test_slicing as TS
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import plot_page

    class _Jobs:
        def submit(self, fn, on_done):
            on_done(fn(), None)

        def call(self, fn):
            return fn()

    @TS.with_xr
    def run():
        page = plot_page.PlotPage()
        page.jobs = _Jobs()
        page.set_layers([dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas")],
                        TS._Store(TS._years3()))
        app.processEvents()
        assert page.caption_card.title().upper() == "CAPTION"
        page.refresh_caption()
        text = page.caption_edit.toPlainText()
        assert text.startswith("Colors show ") and page.caption_state() == ""
        assert not page._caption_again.isEnabled(), "nothing to write again"
        assert page.figure_state()["caption"] == "", "written for you: not kept"
        # Edited: kept (in the plot file's figure), Write it again offered.
        page.caption_edit.setPlainText("My caption.")
        assert page.caption_state() == "My caption." and page._caption_again.isEnabled()
        assert page.figure_state()["caption"] == "My caption."
        page.refresh_caption()
        assert page.caption_edit.toPlainText() == "My caption.", "edits stay"
        # A plot opened with a caption of its own; and one without.
        page.set_caption_state("From a file.")
        assert page.caption_edit.toPlainText() == "From a file."
        page.set_caption_state("")
        assert page.caption_edit.toPlainText() == text
        page.caption_edit.setPlainText("Mine again.")
        assert page.write_caption_again(ask=False)
        assert page.caption_state() == "" and page.caption_edit.toPlainText() == text
        # Export ▾ › A caption for the figure: the Map tab, at the box.
        page.go_to_caption()
        assert page.tabs.currentWidget() is page.map_panel
    run()
