"""
export_page.py

The Export data page: the data being plotted, written to a NetCDF file,
after all of the Pre-process page's steps and at full resolution, for the
current step or a range of steps (data_export.py does the work, on a worker
thread).
"""
from __future__ import annotations

import copy
import os
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QVBoxLayout, QWidget,
)

from esdtools.export import data_export
from esdtools.core import data_model as dm
from esdtools.export import movie
from esdtools.core import preprocess
from esdtools.ui import theme as T
from esdtools.core import timeline
from esdtools.app.movie_page import (
    BUTTON_GAP, PROGRESS_QSS, SETTINGS, StepRange, card, muted, page_scaffold,
)
from esdtools.ui.task_runner import TaskRunner
from esdtools.ui.widgets import (
    DangerButton, GhostButton, InfoPanel, PrimaryButton, SegmentedControl, Switch, fit_fields,
)

#: Above this, ask before writing.
BIG_BYTES = 2 * 1024 ** 3


class ExportPage(QWidget):
    def __init__(self, app_version: str = "", parent=None):
        super().__init__(parent)
        self.app_version = app_version
        self.layers: List[dm.LayerSpec] = []
        self.store: Optional[dm.DatasetStore] = None
        self.runner = TaskRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_finished)
        self._switches: Dict[int, Switch] = {}

        col = page_scaffold(self, "export", "Export data",
                            "Save the data being plotted, after pre-processing, to a "
                            "NetCDF file.")

        lay = card(col, "layers", "Layers")
        self.layer_rows = QWidget()
        self.layer_box = QVBoxLayout(self.layer_rows)
        self.layer_box.setContentsMargins(0, 0, 0, 0)
        self.layer_box.setSpacing(6)
        lay.addWidget(self.layer_rows)
        lay.addWidget(muted("Each layer becomes one variable (a vector layer two: its "
                            "eastward and northward parts), named after the variable in "
                            "its file, with the units after any conversion and the "
                            "pre-processing done written in its attributes. The values are "
                            "the whole field at the file's own resolution, not thinned for "
                            "the screen."))

        lay = card(col, "clock", "Time")
        self.when = SegmentedControl({"now": "This step", "range": "A range of steps"},
                                     spacing=BUTTON_GAP)
        self.when.changed.connect(self._on_when)
        lay.addWidget(self.when)
        self.now_note = muted("")
        lay.addWidget(self.now_note)
        self.range = StepRange()
        self.range.changed.connect(self._update_estimate)
        self.range.setVisible(False)
        lay.addWidget(self.range)
        self.range_note = muted("Steps are those of the first layer that moves in time; "
                                "the other layers with a time axis move by as many steps, "
                                "and each step is pre-processed as set (masks with Sync on "
                                "take each step). Layers without a time axis are written "
                                "once.")
        self.range_note.setVisible(False)
        lay.addWidget(self.range_note)

        lay = card(col, "file", "File")
        # Never filled in from an earlier export, and never remembered: a
        # path names folders on this computer, which a shared or online
        # Plot Studio mustn't show the next person. (An older version
        # remembered it; that is forgotten here.)
        QSettings(*SETTINGS).remove("export/path")
        self.path = QLineEdit("")
        self.path.setPlaceholderText("Where to save the NetCDF file…")
        self.path.setFixedHeight(T.CTRL_H)
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP + 2)
        row.addWidget(self.path, 1)
        browse = GhostButton("Browse", "folder")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        lay.addLayout(row)
        self.estimate = muted("")
        lay.addWidget(self.estimate)

        lay = card(col, "export", "Write it")
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP + 4)
        self.go_btn = PrimaryButton("Export", "export", "")
        self.go_btn.clicked.connect(self.start)
        row.addWidget(self.go_btn)
        # Cancel in the danger color (as Reset elsewhere), and both buttons
        # one height.
        self.cancel_btn = DangerButton("Cancel")
        self.cancel_btn.clicked.connect(self.runner.cancel)
        for b in (self.go_btn, self.cancel_btn):
            b.setFixedHeight(T.CTRL_H)
        self.cancel_btn.setEnabled(False)
        row.addWidget(self.cancel_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setStyleSheet(PROGRESS_QSS)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        self.status = InfoPanel()
        self.status.setVisible(False)
        lay.addWidget(self.status)
        col.addStretch(1)
        fit_fields(self)

    # ----------------------------------------------------------------------------
    def set_context(self, layers: List[dm.LayerSpec], store: dm.DatasetStore):
        self.layers, self.store = layers, store

    def refresh(self):
        if self.store is None:
            return
        chosen = {pos for pos, sw in self._switches.items() if sw.isChecked()}
        first_time = not self._switches
        while self.layer_box.count():
            item = self.layer_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._switches = {}
        # (A formula of layers has no file of its own: its layers are exported.)
        ready = [(pos, spec) for pos, spec in enumerate(self.layers)
                 if not spec.is_empty() and not spec.is_formula()
                 and not dm.layer_problems(spec, self.store)]
        if not ready:
            self.layer_box.addWidget(muted("No layer is ready yet: choose a file and a "
                                           "variable on Load Data."))
        for pos, spec in ready:
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            sw = Switch(spec.visible if first_time else (pos in chosen or spec.visible))
            sw.toggled.connect(self._update_estimate)
            hl.addWidget(sw)
            what = spec.variable + (f" / {spec.v_variable}" if spec.plot_type == "vector"
                                    else "")
            extra = "  ·  pre-processed" if preprocess.is_active(spec.processing) else ""
            hidden = "" if spec.visible else "  ·  hidden on the Plot page"
            hl.addWidget(QLabel(f"<b>{spec.name}</b>  {what}  ·  "
                                f"{dm.PLOT_TYPES[spec.plot_type].title}{extra}{hidden}"))
            hl.addStretch(1)
            self.layer_box.addWidget(row)
            self._switches[pos] = sw
        lead, first, last = movie.lead_steps(self.layers, self.store)
        self.range.set_lead(lead, first, last)
        self.when.set_option_enabled("range", lead is not None,
                                     "" if lead is not None else "No layer moves in time")
        if lead is None:
            self.when.set_value("now")
            self._on_when("now")
            self.now_note.setText("The layers as they are now (none has more than one "
                                  "timestep).")
        else:
            times = timeline.layer_times(self.layers, self.store)
            self.now_note.setText(f"The step shown now: {timeline.date_text(times)} (step "
                                  f"{lead.index + 1} of {lead.count} of "
                                  f"{self.layers[lead.pos].name}).")
        self.go_btn.setEnabled(bool(ready) and not self.runner.running)
        self._update_estimate()

    def _on_when(self, key: str):
        ranged = key == "range"
        self.range.setVisible(ranged)
        self.range_note.setVisible(ranged)
        self.now_note.setVisible(not ranged)
        self._update_estimate()

    def _positions(self) -> List[int]:
        return [pos for pos, sw in self._switches.items() if sw.isChecked()]

    def _deltas(self) -> List[int]:
        return self.range.deltas() if self.when.value() == "range" else [0]

    def _update_estimate(self, *_):
        if self.store is None:
            return
        n = len(self._deltas())
        size = data_export.estimate_bytes(self.layers, self.store, self._positions(), n)
        self.estimate.setText(f"{len(self._positions())} layer(s), {n} step(s): about "
                              f"{_human(size)} of data before compression.")

    def _browse(self):
        start = self.path.text().strip() or os.path.join(os.path.expanduser("~"),
                                                         "esdtools_data.nc")
        path, _ = QFileDialog.getSaveFileName(self, "Save the data as", start,
                                              "NetCDF (*.nc)")
        if path:
            if not path.lower().endswith(".nc"):
                path += ".nc"
            self.path.setText(path)

    def start(self):
        if self.runner.running or self.store is None:
            return
        positions = self._positions()
        if not positions:
            self._say("Choose at least one layer.", "warning")
            return
        path = self.path.text().strip()
        if not path:
            self._browse()
            path = self.path.text().strip()
            if not path:
                return
        if not path.lower().endswith(".nc"):
            path += ".nc"
            self.path.setText(path)
        deltas = self._deltas()
        size = data_export.estimate_bytes(self.layers, self.store, positions, len(deltas))
        if size > BIG_BYTES:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Export data", f"This is about {_human(size)} of data. "
                           "It is gathered in memory before it is written. Go ahead?",
                           yes="Export"):
                return
        layers = copy.deepcopy(self.layers)
        store, version = self.store, self.app_version
        self.go_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(deltas))
        self.progress.setValue(0)
        self._say(f"Writing {os.path.basename(path)}…")
        self.runner.start(lambda progress, cancelled: data_export.export(
            path, layers, store, positions, deltas, version, progress, cancelled))

    def _on_progress(self, done: int, total: int, what: str):
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self._say(what)

    def _on_finished(self, result: Any, error: Any):
        self.go_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress.setVisible(False)
        if error is not None:
            self._say(f"Couldn't write the file: {error}", "error")
            return
        if result.get("cancelled"):
            self._say("Stopped; nothing was written.", "warning")
            return
        text = (f"Saved <b>{os.path.basename(result['path'])}</b>: {', '.join(result['variables'])}, "
                f"{result['frames']} step(s).")
        if result.get("problems"):
            text += "<br>Notes: " + "; ".join(result["problems"][:4])
        self._say(text, "warning" if result.get("problems") else "normal")

    def _say(self, html: str, state: str = "normal"):
        self.status.set_text(html, state)
        self.status.setVisible(bool(html))


def _human(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n} bytes"
