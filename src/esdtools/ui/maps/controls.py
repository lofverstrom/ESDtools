"""
controls.py

Projection Studio's widgets: Plot Studio's shared controls
(esdtools.ui.controls, which the Plot page and Colormap Studio use too)
plus the projection picker, which only makes sense here.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox

from esdtools.maps import projections as pj
from esdtools.ui import studio_theme as T
from esdtools.ui.controls import *  # noqa: F401,F403
from esdtools.ui.controls import compact_combo, style_popup


# ---------------------------------------------------------------------------
# Projection picker
# ---------------------------------------------------------------------------
class ProjectionCombo(QComboBox):
    """Projection list grouped under non-selectable category headings."""

    projectionChosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(T.UI_CTRL_H)
        self.setStyleSheet(T.COMBO)
        self.setCursor(Qt.PointingHandCursor)
        self.setMaxVisibleItems(24)
        style_popup(self)
        model = QStandardItemModel(self)
        head_font = QFont()
        head_font.setBold(True)
        head_font.setPointSizeF(max(8.0, head_font.pointSizeF() * 0.85))
        for category, specs in pj.grouped():
            head = QStandardItem(category.upper())
            head.setFlags(Qt.NoItemFlags)
            head.setFont(head_font)
            head.setForeground(QBrush(QColor(T.ACCENT_LIGHT)))
            model.appendRow(head)
            for s in specs:
                item = QStandardItem("   " + s.label)
                item.setData(s.key, Qt.UserRole)
                item.setToolTip(s.description)
                model.appendRow(item)
        self.setModel(model)
        compact_combo(self, 10)
        self._keys = [s.key for _, specs in pj.grouped() for s in specs]
        self.currentIndexChanged.connect(self._emit)

    def keys(self) -> List[str]:
        return list(self._keys)

    def current_key(self) -> Optional[str]:
        return self.currentData(Qt.UserRole)

    def set_key(self, key: str):
        i = self.findData(key, Qt.UserRole)
        if i >= 0:
            blocked = self.blockSignals(True)
            self.setCurrentIndex(i)
            self.blockSignals(blocked)

    def step(self, delta: int):
        key = self.current_key()
        i = self._keys.index(key) if key in self._keys else 0
        self.set_key(self._keys[(i + delta) % len(self._keys)])
        self._emit()

    def _emit(self, *_):
        key = self.current_key()
        if key:
            self.projectionChosen.emit(key)
