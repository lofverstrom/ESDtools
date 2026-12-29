"""Save figure › Journal and Text (real Qt, off screen): a journal's column
width fills Width; True size lets a vector file take that width (drawn at
it, so its text prints at its point size); render/journals.py's widths."""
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


def test_journal_widths():
    from esdtools.render import journals as J
    assert J.width_of("ams1") == 3.2 and J.width_of("nature2") == pytest.approx(7.20, abs=0.01)
    assert J.journal_for(3.5) == "nature1" and J.journal_for(4.0) == "custom"
    assert J.true_size((10.0, 5.0), 3.2) == (3.2, 1.6)


def test_the_save_dialog_offers_journals_and_true_size(monkeypatch):
    import copy

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from esdtools import SETTINGS_ID
    from esdtools.app import window
    from esdtools.render.defaults import DEFAULTS
    from esdtools.tools.map_workspace.save_dialog import make_save_dialog
    kept = copy.deepcopy(DEFAULTS)
    app = QApplication.instance() or QApplication([])
    settings = QSettings(*SETTINGS_ID)
    before = settings.value("figure/true_size")
    try:
        settings.setValue("figure/true_size", "false")
        w = window.MainWindow()
        w.go_to_plot()
        _settle(app, 0.5)
        page = w.plot_page
        d = make_save_dialog(page.S, page.map_panel.state(), 0.5, page, (10.0, 5.0))
        d.format_seg.set_value("pdf")
        d._refresh()
        assert not d.width_field.isEnabled(), "a vector file: the screen's figure, scaled"
        d.journal_combo.setCurrentIndex(d.journal_combo.findData("nature1"))
        assert d.width_field.value() == pytest.approx(3.5, abs=0.05)
        d.text_size_seg.set_value(True)
        d.text_size_seg.changed.emit(True)
        assert d.true_size and d.width_field.isEnabled()
        assert "True size" in d.note.text()
        d.width_field.set_value(6.5)
        d.width_field.valueChanged.emit(6.5)             # (as dragging or typing it)
        _settle(app)
        assert d.journal_combo.currentData() == "ams3", "a width that is a journal's names it"
    finally:
        settings.setValue("figure/true_size", before if before is not None else "false")
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def test_the_check_runs_beside_the_choices():
    """Save figure's right column: the figure check, run again as the width,
    the journal and the text size change; small text offers True size."""
    import copy

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from esdtools import SETTINGS_ID
    from esdtools.app import window
    from esdtools.render.defaults import DEFAULTS
    from esdtools.tools.map_workspace.save_dialog import make_save_dialog
    kept = copy.deepcopy(DEFAULTS)
    app = QApplication.instance() or QApplication([])
    settings = QSettings(*SETTINGS_ID)
    before = settings.value("figure/true_size")
    try:
        settings.setValue("figure/true_size", "false")
        w = window.MainWindow()
        w.resize(1400, 900)
        w.show()
        w.go_to_plot()
        _settle(app, 0.6)
        page = w.plot_page
        seen = []

        def run(width, true):
            seen.append((round(width, 2), true))
            return page.figure_findings(width, true)

        d = make_save_dialog(page.S, page.map_panel.state(), 0.5, page,
                             page.screen_figure_in(), check=(run, page.apply_check_fix))
        assert d.check_panel is not None
        d.check_panel.check_now()
        assert len(d.check_panel.check_rows) == len(__import__(
            "esdtools.render.figure_check", fromlist=["x"]).CHECKS)
        d.journal_combo.setCurrentIndex(d.journal_combo.findData("ams1"))
        d.check_panel.check_now()
        assert seen[-1] == (3.2, False), "the journal's width, checked"
        keys = [f.key for f in d.check_panel.findings]
        assert "small_text" in keys, "a 10-inch-wide window's text, scaled to 3.2 in"
        d.check_panel._buttons["true_size"].click()
        d.check_panel.check_now()
        assert d.true_size and seen[-1] == (3.2, True)
        assert "small_text" not in [f.key for f in d.check_panel.findings], \
            "at its true size the text prints at its point size"
    finally:
        settings.setValue("figure/true_size", before if before is not None else "false")
        DEFAULTS.clear()
        DEFAULTS.update(kept)
