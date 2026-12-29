"""
check_page.py

Data Studio's Check page (core/file_check.py does the work): every variable
of a file, each with its numbers (range, mean, how much is missing) and what
Plot Studio's data check finds wrong with it, in one scroll. It checks the
file last opened on the Tables or netCDF page, or one opened here; the
reading runs on a thread of its own, so a big file doesn't stop the window.

`openIn(page, path)`: Look in Tables / netCDF, to fix what was found there.
"""
from __future__ import annotations

import math
import os
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.core import file_check as FC
from esdtools.core import htmltext as H
from esdtools.core import readers
from esdtools.tools.data_studio import common as K
from esdtools.ui import controls as C
from esdtools.ui import studio_theme as ST
from esdtools.ui import theme as T
from esdtools.ui.widgets import InfoPanel

OPEN_FILTER = ("Data files (*.nc *.nc4 *.cdf *.grib *.grb *.grib2 *.csv *.txt *.tsv *.dat "
               "*.xlsx *.xls *.npy *.npz);;All files (*)")
#: The widest the variables' cards grow (they read better than a full-width row).
CARDS_MAX_W = 900


def _num(v: float) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    a = abs(v)
    if a >= 1e6 or (0 < a < 1e-3):
        return f"{v:.3g}"
    return f"{v:.4g}"


def is_table(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in readers.TABLE + readers.EXCEL


class CheckPage(QWidget):
    openIn = Signal(str, str)                   # ("tables" | "netcdf", path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.path = ""
        self.report: Optional[FC.FileReport] = None
        self._busy = False
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(10)
        bar, row = K.top_bar()
        row.addWidget(C.ghost_button("Open file…", self.choose,
                                     "Any file Plot Studio opens: netCDF, GRIB, tables …"))
        self.file = K.file_label()
        row.addWidget(self.file, 1)
        self.again_btn = C.ghost_button("Check again", lambda: self.check(self.path),
                                        "Read the file again (after saving a tidied copy, "
                                        "open that one)")
        row.addWidget(self.again_btn)
        self.look_btn = C.dark_button("Look in Tables", self._look)
        row.addWidget(self.look_btn)
        col.addWidget(bar)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setFrameShape(QFrame.NoFrame)
        from esdtools.ui.no_sideways import keep_left
        keep_left(area)
        body = QWidget()
        body.setObjectName("PageBody")
        outer = QHBoxLayout(body)
        outer.setContentsMargins(0, 0, 8, 8)
        self.cards = QVBoxLayout()
        self.cards.setSpacing(12)
        holder = QWidget()
        holder.setLayout(self.cards)
        holder.setMaximumWidth(CARDS_MAX_W)
        outer.addWidget(holder, 1)
        outer.addStretch(0)
        area.setWidget(body)
        col.addWidget(area, 1)
        self._show_empty()

    # ------------------------------------------------------------------
    def choose(self):
        path = K.open_file(self, "Check a file", OPEN_FILTER)
        if path:
            self.check(path)

    def follow(self, path: str):
        """The file opened on another page: checked when this page shows."""
        if path and not K.same_file(path, self.path):
            self.path = path
            self.report = None

    def showEvent(self, event):
        super().showEvent(event)
        if self.path and self.report is None and not self._busy:
            self.check(self.path)

    def check(self, path: str):
        if not path or self._busy:
            return
        from esdtools.ui import background
        self.path = path
        self._busy = True
        self._clear()
        self.file.setText(K.file_words(path, "checking …"))
        self.cards.addWidget(K.note("Reading a sample of each variable …"))
        self.cards.addStretch(1)
        background.run(lambda: FC.check_file(path), self._done, name="data-studio-check")

    def _done(self, report, error):
        self._busy = False
        if error is not None:
            report = FC.FileReport(self.path, error=str(error) or type(error).__name__)
        self.report = report
        self._show(report)

    def _look(self):
        if self.path:
            self.openIn.emit("tables" if is_table(self.path) else "netcdf", self.path)

    # ------------------------------------------------------------------
    def _clear(self):
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def _show_empty(self):
        self._clear()
        self.file.setText("No file checked")
        self.again_btn.setEnabled(False)
        self.look_btn.setVisible(False)
        self.cards.addWidget(K.note(
            "Open a file to check it before plotting: fill values left in the data, values "
            "the units don't allow (rain below zero, temperatures in K that look like °C), "
            "time steps that repeat or are missing, coordinates in radians. The file last "
            "opened on the Tables or netCDF page is checked when you come here."))
        self.cards.addStretch(1)

    def _show(self, report: FC.FileReport):
        self._clear()
        self.again_btn.setEnabled(True)
        self.look_btn.setVisible(True)
        self.look_btn.setText("Look in Tables" if is_table(report.path) else "Look in netCDF")
        self.file.setText(K.file_words(report.path, FC.summary(report)))
        if report.error:
            panel = InfoPanel("alert")
            panel.set_text(H.escape(f"Plot Studio can't read it: {report.error}"), "error")
            self.cards.addWidget(panel)
            self.cards.addStretch(1)
            return
        if report.notes:
            panel = InfoPanel("info")
            panel.set_text("<br>".join(H.escape(n) for n in report.notes))
            self.cards.addWidget(panel)
        for v in report.variables:
            self.cards.addWidget(self._var_card(v))
        if report.skipped:
            card = C.Card("Not plotted")
            card.body.addWidget(K.note("<br>".join(H.escape(s) for s in report.skipped[:30])))
            self.cards.addWidget(card)
        self.cards.addStretch(1)

    def _var_card(self, v: FC.VarReport) -> C.Card:
        card = C.Card(v.name)
        head = K.note(H.escape(v.what) if v.what else "<i>no long name or units</i>")
        card.body.addWidget(head)
        card.body.addWidget(K.note(H.escape(f"{v.shape} · {v.grid}")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(2)
        cells = (("Values read", f"{v.values:,}" + (" (a sample)" if v.sampled else "")),
                 ("Missing", f"{100 * v.missing:.1f} %"), ("Lowest", _num(v.lo)),
                 ("Highest", _num(v.hi)), ("Mean", _num(v.mean)))
        for i, (name, value) in enumerate(cells):
            grid.addWidget(C.label(name, ST.LABEL_SMALL), 0, i)
            label = QLabel(value)
            label.setStyleSheet(f"color: {ST.TEXT}; font-size: {ST.UI_FS}px; font-weight: 600;")
            grid.addWidget(label, 1, i)
        grid.setColumnStretch(len(cells), 1)
        card.body.addLayout(grid)
        for f in v.findings:
            panel = InfoPanel("alert")
            words = H.escape(f.text)
            if f.fix_label:
                words += (f"<br><span style='color:{T.TEXT_MUTED}'>In Plot Studio: "
                          f"Pre-process › {H.escape(f.fix_label)}</span>")
            elif f.hint:
                words += f"<br><span style='color:{T.TEXT_MUTED}'>{H.escape(f.hint)}</span>"
            panel.set_text(words, "warning" if f.severity == "warning" else "normal")
            card.body.addWidget(panel)
        if not v.findings:
            card.body.addWidget(K.note("Nothing found to look at."))
        return card
