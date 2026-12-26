"""
code_view.py

Code… (an analysis page, the Results page): the code of an analysis, to
read, copy or save, two ways:

    Script                      a Python script that does what Run does and
                                runs on its own (code_export.py): the
                                settings, the data, the analysis's function
                                from runs.py, saving and pictures
    Everything that runs        the analysis run again with tracing on, and
    (expert)                    every function of Plot Studio it went
                                through written out in full, with the
                                library calls each made and the statements
                                that didn't run marked (code_trace.py)

The second runs the analysis once more (a few times slower than Run, on a
thread of its own), so it is made only when asked for.
"""
from __future__ import annotations

import os
import threading
import traceback
from typing import Callable, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from esdtools.ui import theme as T
from esdtools.ui.widgets import InfoPanel, SegmentedControl

VIEWS = {"script": "Script (runs on its own)", "full": "Everything that runs (expert)"}
POLL_MS = 150


class CodeDialog(QDialog):
    """`make_script()` -> the script's text; `make_full()` -> the full listing
    (slow: run on a thread); `save_script(path)` -> the files written (the
    script, and results it reads)."""

    def __init__(self, title: str, make_script: Callable[[], str],
                 make_full: Callable[[], str], save_script: Callable[[str], List[str]],
                 start_dir: str = "", file_stem: str = "analysis", parent=None):
        super().__init__(parent)
        self._make_script, self._make_full, self._save_script = \
            make_script, make_full, save_script
        self.start_dir, self.file_stem = start_dir, file_stem
        self.texts = {"script": "", "full": ""}
        self.errors = {"script": "", "full": ""}
        self._thread: Optional[threading.Thread] = None
        self._box: dict = {}
        self.setWindowTitle(f"Code: {title}")
        self.resize(1000, 760)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(10)
        self.info = InfoPanel("info")
        col.addWidget(self.info)
        row = QHBoxLayout()
        from esdtools.tools.analysis.widgets import BUTTON_GAP
        self.view = SegmentedControl(VIEWS, spacing=BUTTON_GAP, tips={
            "script": "A Python script that does what Run does, using Plot Studio's "
                      "functions: to run, change, or run outside the app",
            "full": "Run it again with tracing on, and show in full every function of "
                    "Plot Studio it goes through, with the numpy/xarray calls each "
                    "makes and the branches it doesn't take"})
        self.view.set_value("script")
        self.view.changed.connect(self._on_view)
        row.addWidget(self.view)
        row.addStretch()
        col.addLayout(row)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        try:
            from PySide6.QtGui import QFontDatabase
            font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
            font.setPointSize(max(10, font.pointSize()))
            self.text.setFont(font)
        except Exception:                          # noqa: BLE001 - the default font then
            pass
        col.addWidget(self.text, 1)
        bottom = QHBoxLayout()
        self.note = QLabel("")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        bottom.addWidget(self.note, 1)
        self.copy_btn = self._button("Copy", self.copy)
        self.save_btn = self._button("Save", lambda: self.save())
        close = self._button("Close", self.accept)
        for b in (self.copy_btn, self.save_btn, close):
            bottom.addWidget(b)
        col.addLayout(bottom)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._load_script()

    def _button(self, text: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("Ghost")
        b.setFixedHeight(T.CTRL_H)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda *_: slot())
        return b

    # -- the two views ------------------------------------------------------------------
    def current(self) -> str:
        return self.view.value() if hasattr(self.view, "value") else "script"

    def _show(self, which: str):
        if self.errors[which]:
            self.info.set_text(f"Couldn't make it: {self.errors[which]}", "error")
            self.text.setPlainText("")
        elif which == "script":
            self.info.set_text(
                "<b>Script</b>: a Python script that does what Run does with these settings: "
                "the settings, the data read as the Data page reads it, the analysis's own "
                "function (copied from Plot Studio's runs.py), the result saved as "
                "NetCDF and drawn. It runs on its own (Plot Studio's source, numpy, "
                "xarray, matplotlib; no Qt). <b>Everything that runs</b> shows the "
                "calculation itself, every function in full.")
            self.text.setPlainText(self.texts["script"])
        else:
            self.info.set_text(
                "<b>Everything that runs</b>: the analysis run again with tracing on; every "
                "function of Plot Studio it went through, in full and in the order "
                "called, with the numpy/xarray/scipy calls each made, and "
                "<i># ✗ not run</i> over the statements these settings skip.")
            self.text.setPlainText(self.texts["full"])
        self.copy_btn.setEnabled(bool(self.texts[which]))
        self.save_btn.setEnabled(bool(self.texts[which]))

    def _load_script(self):
        try:
            self.texts["script"] = self._make_script()
        except Exception as exc:                  # noqa: BLE001 - said in the dialog
            traceback.print_exc()
            self.errors["script"] = str(exc) or type(exc).__name__
        self._show("script")

    def _on_view(self, which: str):
        if which == "full" and not self.texts["full"] and not self.errors["full"]:
            self.load_full()
            return
        self._show(which)

    def load_full(self, wait: bool = False):
        """Run the analysis again, traced (on a thread; `wait`: here and now)."""
        if self._thread is not None:
            return
        self.text.setPlainText("")
        self.info.set_text("Running the analysis again with tracing on, to see every "
                           "function it goes through… (a few times slower than Run)")
        self.copy_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        box = self._box = {}

        def job():
            try:
                box["text"] = self._make_full()
            except Exception as exc:              # noqa: BLE001 - said in the dialog
                traceback.print_exc()
                box["error"] = str(exc) or type(exc).__name__

        if wait:
            job()
            self._finish()
            return
        self._thread = threading.Thread(target=job, daemon=True)
        self._thread.start()
        self._timer.start()

    def _poll(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._timer.stop()
        self._finish()

    def _finish(self):
        self._thread = None
        self.texts["full"] = self._box.get("text", "")
        self.errors["full"] = self._box.get("error", "")
        if self.current() == "full":
            self._show("full")

    # -- out ----------------------------------------------------------------------------
    def copy(self):
        text = self.texts[self.current()]
        if text:
            QApplication.clipboard().setText(text)
            self.note.setText("Copied.")

    def save(self, path: str = "") -> str:
        which = self.current()
        if not self.texts[which]:
            return ""
        if not path:
            from PySide6.QtWidgets import QFileDialog
            stem = self.file_stem + ("" if which == "script" else "_everything")
            start = os.path.join(self.start_dir, stem + ".py")
            path, _ = QFileDialog.getSaveFileName(self, "Save the code", start,
                                                  "Python (*.py)")
        if not path:
            return ""
        if not path.endswith(".py"):
            path += ".py"
        try:
            if which == "script":
                made = self._save_script(path)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self.texts["full"])
                made = [os.path.abspath(path)]
        except Exception as exc:                  # noqa: BLE001 - said in the dialog
            self.note.setText(f"Couldn't save it: {exc}")
            return ""
        extra = f" (and {len(made) - 1} result file(s) it reads)" if len(made) > 1 else ""
        self.note.setText(f"Saved: {made[0]}{extra}")
        return made[0]
