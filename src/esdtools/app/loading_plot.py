"""
loading_plot.py

The small window in front while a saved plot is restored (LoadingPlot),
and HTML escaping for the window's messages.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from esdtools.core import htmltext as html   # html.escape without html.entities (core/htmltext.py)


def _esc(text) -> str:
    return html.escape(str(text))


class LoadingPlot:
    """A small window, in front, while a saved plot is restored: what is being
    done ("Opening layer 2 of 4: …"), a bar, and the wait cursor; the window
    is redrawn between steps so it never looks stuck. Closes itself after.

    Borrowed: QProgressDialog (window-modal, no Cancel: a half-restored plot
    would be worse than waiting)."""

    def __init__(self, parent, name: str, steps: int = 1):
        self.parent, self.name, self.steps = parent, name, max(1, int(steps))
        self.done = 0
        self.dialog = None

    def __enter__(self):
        try:
            from PySide6.QtWidgets import QProgressDialog
            dlg = QProgressDialog(f"Loading {self.name}…", "", 0, self.steps, self.parent)
            dlg.setWindowTitle("Loading plot")
            dlg.setCancelButton(None)
            dlg.setWindowModality(Qt.WindowModal)
            dlg.setMinimumDuration(0)
            dlg.setMinimumWidth(420)
            dlg.setAutoClose(False)
            dlg.setAutoReset(False)
            dlg.setValue(0)
            dlg.show()
            self.dialog = dlg
        except Exception:                      # noqa: BLE001 - (a stand-in Qt) no window
            self.dialog = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self._cursor = True
        self._pump()
        return self

    def step(self, text: str) -> None:
        """The next step: its words, the bar a notch on, the window redrawn."""
        if self.dialog is not None:
            try:
                self.dialog.setLabelText(text)
                self.dialog.setValue(min(self.done, self.steps))
            except RuntimeError:               # (closed)
                pass
        self.done += 1
        self._pump()

    @staticmethod
    def _pump():
        try:
            QApplication.processEvents()
        except Exception:                      # noqa: BLE001
            pass

    def close(self) -> None:
        if self.dialog is not None:
            try:
                self.dialog.close()
            except RuntimeError:
                pass
            self.dialog = None
        if getattr(self, "_cursor", False):
            self._cursor = False
            QApplication.restoreOverrideCursor()

    def __exit__(self, *exc):
        self.close()
        return False
