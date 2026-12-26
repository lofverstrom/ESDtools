"""
widgets.py

Small widgets Climate Analysis's pages share.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from esdtools.ui.widgets import Switch

#: The gap between buttons side by side (segmented choices, button rows), so
#: each reads as a button of its own.
BUTTON_GAP = 6
#: The gap in a row of separate buttons.
ROW_GAP = 10


class ToggleRow(QWidget):
    """A switch with its label (clicking the label flips it too), used in
    place of a checkbox: isChecked, setChecked and toggled as a QCheckBox."""

    toggled = Signal(bool)

    def __init__(self, text: str, checked: bool = False, tip: str = "", parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)
        self.switch = Switch(checked, tip)
        self.switch.toggled.connect(self.toggled.emit)
        row.addWidget(self.switch)
        self.label = QLabel(text)
        self.label.setCursor(Qt.PointingHandCursor)
        self.label.setToolTip(tip)
        self.label.mousePressEvent = lambda _e: self.switch.toggle()
        row.addWidget(self.label)
        row.addStretch()

    def isChecked(self) -> bool:
        return self.switch.isChecked()

    def setChecked(self, on: bool) -> None:
        self.switch.setChecked(bool(on))
