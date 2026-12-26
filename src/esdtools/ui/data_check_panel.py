"""
data_check_panel.py

Load Data's "Data check" box (core/data_check.py): what looks wrong with the
chosen variable, a line each, with a Fix button where Pre-process has one.
Hidden when there is nothing to say.

    panel = DataCheckPanel()
    panel.fixRequested.connect(...)      # (a data_check.Finding)
    panel.show_findings(findings)        # [] hides it
    panel.show_checking()                # while the check runs
"""
from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from esdtools.core import htmltext as html
from esdtools.ui import icons
from esdtools.ui import theme as T
from esdtools.ui.widgets import GhostButton, set_state


class DataCheckPanel(QFrame):
    """A pale amber box: a heading and one row per finding."""

    fixRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("InfoPanel")
        self.setProperty("state", "warning")
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 8, 12, 8)
        col.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.icon = QLabel()
        self.icon.setPixmap(icons.pixmap("alert", T.WARNING, 18))
        head.addWidget(self.icon, 0, Qt.AlignTop)
        self.heading = QLabel("")
        self.heading.setObjectName("InfoText")
        self.heading.setTextFormat(Qt.RichText)
        head.addWidget(self.heading, 1)
        col.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        col.addLayout(self.rows)
        self.findings: List = []
        self.buttons: List[GhostButton] = []
        self.setVisible(False)

    def _clear(self):
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.buttons = []

    def show_checking(self):
        """(Nothing shown while checking: a box that comes and goes would jump.)"""

    def show_findings(self, findings: List) -> None:
        self._clear()
        self.findings = list(findings or [])
        if not self.findings:
            self.setVisible(False)
            return
        # (Not before: an empty check must not import numpy at the start.)
        from esdtools.core.data_check import WHERE
        warn = [f for f in self.findings if f.severity == "warning"]
        n = len(self.findings)
        self.heading.setText(
            f"<b>Data check</b>: {n} thing{'s' if n != 1 else ''} to look at"
            + ("" if warn else " (notes)"))
        set_state(self, "state", "warning" if warn else "normal")
        self.icon.setPixmap(icons.pixmap("alert" if warn else "info",
                                         T.WARNING if warn else T.TEXT_MUTED, 18))
        for f in self.findings:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(26, 0, 0, 0)
            lay.setSpacing(10)
            text = html.escape(f.text)
            if f.hint and not f.fix:
                text += f" <span style='color:{T.TEXT_MUTED}'>{html.escape(f.hint)}</span>"
            label = QLabel(text)
            label.setObjectName("InfoText")
            label.setWordWrap(True)
            label.setTextFormat(Qt.RichText)
            lay.addWidget(label, 1)
            if f.fix:
                btn = GhostButton(f.fix_label or "Fix")
                btn.setToolTip(f"Sets it on {WHERE.get(f.where, 'Pre-process')}, where it "
                               "can be changed or undone")
                btn.clicked.connect(lambda _=False, f=f: self.fixRequested.emit(f))
                lay.addWidget(btn, 0, Qt.AlignVCenter)
                self.buttons.append(btn)
            self.rows.addWidget(row)
        self.setVisible(True)
