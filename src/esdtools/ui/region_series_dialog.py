"""
region_series_dialog.py

The Plot page's "Time series of a region" window (core/region_series.py):
a region's area mean of what the map shows, step after step, with its
climatology and its anomaly, in the three plots of the time series at a
point (ui/point_series_dialog.py), and its trend. Not modal; each box
dragged on the map, or region picked here, shows in the same window.

    dlg = RegionSeriesDialog(parent)
    dlg.regionRequested.connect(...)    # (box, name): a region picked or typed here
    dlg.analysisRequested.connect(...)  # (box, name): "Open in Climate Analysis…"
    dlg.show_busy(box, name)            # reading
    dlg.show_series(series)             # a RegionSeries
    dlg.show_message(text)
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit

from esdtools.core import regions as R
from esdtools.ui.point_series_dialog import CLIM, PointSeriesDialog

#: The dropdown's first entry: the box dragged on the map (or typed).
DRAWN = "A box on the map"


class RegionSeriesDialog(PointSeriesDialog):
    regionRequested = Signal(object, str)
    analysisRequested = Signal(object, str)
    #: (box, name): "Add as a line layer": the region's record as a line on the plot.
    layerRequested = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Time series of a region")
        self.returns_where = "over the region"      # (the return periods' sentence)
        self._box: Optional[tuple] = None
        self._name = ""
        T = self.T
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("Region"))
        self.combo = QComboBox()
        self.combo.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
        self.combo.addItem(DRAWN, "")
        for name, _box in R.area_mean_boxes():
            self.combo.addItem(name, name)
        self.combo.setToolTip("A named region or index box (Niño 3.4 …), or the box "
                              "dragged out on the map with the time-series tool")
        self.combo.activated.connect(self._on_combo)
        row.addWidget(self.combo)
        self.edit = QLineEdit()
        self.edit.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
        self.edit.setPlaceholderText("170W-120W, 5S-5N   or   lon0, lon1, lat0, lat1")
        self.edit.setToolTip("Type a box (170W-120W, 5S-5N, or four numbers lon0, lon1, "
                             "lat0, lat1) or a region's name, then press Enter")
        self.edit.returnPressed.connect(self._on_typed)
        row.addWidget(self.edit, 1)
        self.layer_btn = self.C.primary_button(
            "Add as a line layer", self._to_layer,
            "The region's record as a layer of its own: a line along time, the area mean "
            "over the box, drawn on the Plot page (it goes first; the map's layers stay). "
            "Saved with the plot and in exported scripts. Another region adds another line "
            "on the same axes.")
        self.layer_btn.setEnabled(False)
        row.addWidget(self.layer_btn)
        self.analysis_btn = self.C.ghost_button(
            "Open in Climate Analysis", self._to_analysis,
            "The layer and this region on Climate Analysis's Time series page: monthly, "
            "seasonal or annual means, smoothing, the series as a dataset, and its "
            "correlation or regression with fields")
        row.addWidget(self.analysis_btn)
        from esdtools.core import features
        if not features.analysis_enabled():             # (core/features.py)
            self.analysis_btn.setEnabled(False)
            self.analysis_btn.setToolTip(features.ANALYSIS_NOTE)
        self.layout().insertLayout(0, row)
        self.problem = QLabel("")
        self.problem.setObjectName("Muted")
        self.layout().insertWidget(1, self.problem)

    # -- picking a region here -------------------------------------------------------
    def _on_combo(self, _i: int):
        name = self.combo.currentData() or ""
        if not name:
            return
        found = R.find_named(name)
        if found is not None:
            self.regionRequested.emit(tuple(found[1]), found[0])

    def _on_typed(self):
        text = self.edit.text()
        box, why = R.parse_box(text)
        if box is None:
            self.problem.setText(why)
            return
        self.problem.setText("")
        found = R.find_named(text)
        self.regionRequested.emit(tuple(box), found[0] if found else "")

    def _to_analysis(self):
        if self._box is not None:
            self.analysisRequested.emit(tuple(self._box), self._name)

    def _to_layer(self):
        if self._box is not None:
            self.layerRequested.emit(tuple(self._box), self._name)

    def _show_region(self, box, name: str):
        self._box, self._name = tuple(box), name or ""
        i = self.combo.findData(self._name) if self._name else 0
        self.combo.setCurrentIndex(i if i >= 0 else 0)
        self.edit.setText(R.box_text(self._box))
        self.problem.setText("")
        self.analysis_btn.setEnabled(True)

    # -- showing ---------------------------------------------------------------------
    def show_busy(self, box, name: str = ""):
        """Reading the region's record (a moment for a long record)."""
        self._show_region(box, name)
        self.layer_btn.setEnabled(False)
        where = f"{name} ({R.box_text(box)})" if name else R.box_text(box)
        self.series = None
        self.heading.setText(f"Time series of {where}")
        self.sentence.setText("Reading the record over the region…")
        self.returns.setText("")
        self.returns_btn.setEnabled(False)
        self.note.setText("")
        self.figure.clear()
        self.canvas.draw_idle()
        self.copy_btn.setEnabled(False)
        for w in (self.bins_label, self.bins):
            w.setVisible(False)
        self._up()

    def show_message(self, text: str):
        super().show_message(text)
        self.heading.setText("Time series of a region")
        self.layer_btn.setEnabled(False)

    def show_series(self, s):
        super().show_series(s)
        self._show_region(s.box, s.region_name)
        self.layer_btn.setEnabled(True)
        self.heading.setText(f"{s.name}: area mean over {s.region_words()}")
        self.sentence.setText(self.sentence_for(s))
        what = (f"Each step is the area-weighted mean of what the map shows over the region "
                f"({s.points:,} grid points, {s.weighting})"
                + (", the mean speed for arrows" if s.vector else "") + ". ")
        self.note.setText(what + self.note.text().replace("at this point", "over the region"))

    def sentence_for(self, s) -> str:
        trend = s.trend_words() if hasattr(s, "trend_words") else ""
        return s.summary() + (f"  {trend}." if trend else "")

    def _draw(self, s):
        super()._draw(s)
        t = s.trend() if hasattr(s, "trend") else None
        axes = self.figure.axes
        if t is None or len(axes) < 3:
            return
        rate, _p, _n = t
        x = np.asarray(s.x, float)
        y = np.asarray(s.anomaly, float)
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 2:
            return
        # The fitted line through the anomaly's own mean, on the anomaly plot.
        xm, ym = float(x[ok].mean()), float(y[ok].mean())
        xs = np.array([x[ok].min(), x[ok].max()])
        axes[2].plot(xs, ym + rate / 10.0 * (xs - xm), color=CLIM, lw=1.4, ls="--",
                     zorder=6, label=f"trend {rate:+.3g} per decade")
        from esdtools.ui.point_series_dialog import legend_outside
        legend_outside(axes[2])
        self.canvas.draw_idle()
