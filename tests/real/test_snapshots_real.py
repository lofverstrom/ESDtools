"""Snapshots on the Plot page (real Qt, off screen): the camera keeps the plot
with a picture, the strip shows them (never scrolling sideways: "+N" for the
older ones), hovering shows one over the map, a click brings it back as a
step of Undo, × deletes one (Bring back undoes it), Delete all every one
for good (the strip goes), and they go into the plot file and back."""
from __future__ import annotations

import os
import sys

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("xarray")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def test_snapshots_on_the_plot_page():
    from PySide6.QtWidgets import QApplication, QToolButton
    app = QApplication.instance() or QApplication([])
    import test_slicing as TS
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import plot_page

    class _Jobs:
        def submit(self, fn, on_done):
            on_done(fn(), None)

        def call(self, fn):
            return fn()

    def settle():
        for _ in range(3):
            app.processEvents()

    @TS.with_xr
    def run():
        page = plot_page.PlotPage()
        page.jobs = _Jobs()
        layer = dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas")
        page.set_layers([layer], TS._Store(TS._years3()))
        page.resize(1400, 900)
        page.show()
        settle()
        assert not page.snapshot_strip.isVisible(), "no strip before a snapshot"
        assert page.view.snap_btn.isVisible()
        page.view.snap_btn.click()                              # the camera
        settle()
        first = page.snapshots()[0]
        assert first.name == "1 · First" and first.picture[:3] == b"\xff\xd8\xff"
        assert page.snapshot_strip.isVisible()
        # The strip made the map shorter: the first picture taken again at its new
        # size (as the map is redrawn; here at once), the same as the next ones.
        from PySide6.QtGui import QImage
        page._recapture(last=True)
        settle()
        first_h = QImage.fromData(first.picture).height()
        panel = page._panels[0]
        panel._set("cmap", "magma")
        settle()
        page._record_history()
        second = page.take_snapshot()
        assert second.name == "2 · Colormap → magma", second.name
        assert QImage.fromData(second.picture).height() == first_h, "the same size"
        # Hover: its picture over the map; away: gone.
        page.preview_snapshot(first.sid)
        assert page._snap_cover.isVisible()
        page.preview_snapshot(None)
        assert not page._snap_cover.isVisible()
        # Brought back: its settings, one step of Undo.
        assert page.restore_snapshot(first.sid)
        settle()
        assert "cmap" not in layer.settings
        page._history_timer.stop()
        page._record_history()
        page.undo()
        settle()
        assert layer.settings.get("cmap") == "magma", "Undo: as it was"
        # Into the plot file and back; renamed; deleted.
        doc = page.snapshots_doc()
        page.set_snapshots_doc(doc)
        assert [s.name for s in page.snapshots()] == [first.name, second.name]
        assert page.rename_snapshot(page.snapshots()[0].sid, "Viridis")
        assert page.snapshots()[0].name == "Viridis"
        # Narrow: the newest that fit, and "+N" for the others (no sideways scrolling).
        for _ in range(8):
            page.take_snapshot()
        page.snapshot_strip.setFixedWidth(500)
        page._fill_strip()
        settle()
        from esdtools.tools.plotter.plot_snapshots import _Thumb
        more = [b for b in page.snapshot_strip.findChildren(QToolButton)
                if b.text().startswith("+")]
        assert more and more[0].menu() is not None
        shown = len(page.snapshot_strip.findChildren(_Thumb))
        assert shown + int(more[0].text()[1:]) == len(page.snapshots())
        # Its ×: gone at once; Bring back puts it back in its place.
        page.snapshot_strip.setMinimumWidth(0)
        page.snapshot_strip.setMaximumWidth(16777215)
        page._fill_strip()
        last = page.snapshots()[-1]
        thumb = next(t for t in page.snapshot_strip.findChildren(_Thumb) if t.sid == last.sid)
        assert not thumb.close_btn.isHidden()
        thumb.close_btn.click()
        settle()
        assert len(page.snapshots()) == 9 and not page._snap_back.isHidden()
        assert page.bring_back_snapshots() == 1 and page.snapshots()[-1].sid == last.sid
        assert page._snap_back.isHidden(), "nothing more to bring back"
        # Delete all (asked; here not): for good, the strip gone till the next one.
        thumb = page.snapshot_strip.findChildren(_Thumb)[0]
        thumb.close_btn.click()
        settle()
        assert not page._snap_back.isHidden()
        assert page.delete_all_snapshots(ask=False)
        assert page.snapshots() == [] and not page.snapshot_strip.isVisible()
        assert page._snap_bin == [] and page.bring_back_snapshots() == 0, "nothing to bring back"
        page.take_snapshot()
        assert page.snapshot_strip.isVisible() and len(page.snapshots()) == 1
        page.close()
    run()
