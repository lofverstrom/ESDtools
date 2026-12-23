"""
readability.py

The Readability panel under the preview: the pairs of colors that must read
well (text on cards, text on the accent, the sidebar's text, ...), each with
a sample, its contrast ratio and whether that is enough. Clicking one shows
that part of the preview and its colors, ready to change.
"""
from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from esdtools.core import theme_spec as ts
from esdtools.tools.theme_builder.roles import CONTRAST_ROLES
from esdtools.ui import theme as T


class _Pair(QFrame):
    clicked = Signal(str)

    def __init__(self, what: str, parent=None):
        super().__init__(parent)
        self.what = what
        self.setObjectName("SubCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Show this part and its colors")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 10, 6)
        row.setSpacing(10)
        self.sample = QLabel("Aa")
        self.sample.setFixedSize(42, 30)
        self.sample.setAlignment(Qt.AlignCenter)
        row.addWidget(self.sample)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.name = QLabel(what)
        self.name.setObjectName("FieldLabel")
        texts.addWidget(self.name)
        self.value = QLabel("")
        self.value.setObjectName("Muted")
        texts.addWidget(self.value)
        row.addLayout(texts, 1)
        self.mark = QLabel("")
        row.addWidget(self.mark)

    def show_pair(self, fg: str, bg: str, ratio: float, need: float):
        self.sample.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 6px; "
                                  "font-size: 15px; font-weight: 700;")
        self.value.setText(f"{ratio:.1f} : 1   (aim for {need:g})")
        ok = ratio >= need
        self.mark.setText("✓" if ok else "✗ low")
        self.mark.setStyleSheet(f"color: {T.SUCCESS if ok else T.WARNING}; font-weight: 700;")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.what)
        super().mousePressEvent(event)


class ReadabilityPanel(QFrame):
    """`roleRequested(role)`: a pair was clicked (the part of the preview)."""

    roleRequested = Signal(str)
    COLUMNS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 10, 14, 12)
        col.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("Readability")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        note = QLabel("Contrast ratios (WCAG): 4.5 or more reads well for text, 7 or more for "
                      "long reading, 3 is enough for large text and outlines. Click one to "
                      "change its colors.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        head.addWidget(note, 1)
        col.addLayout(head)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.pairs: List[_Pair] = []
        for i, (what, _fg, _bg, _need) in enumerate(ts.CONTRAST_PAIRS):
            pair = _Pair(what)
            pair.clicked.connect(self._clicked)
            grid.addWidget(pair, i // self.COLUMNS, i % self.COLUMNS)
            self.pairs.append(pair)
        for c in range(self.COLUMNS):
            grid.setColumnStretch(c, 1)
        col.addLayout(grid)

    def show_spec(self, spec):
        for pair, (_what, fg, bg, ratio, need) in zip(self.pairs, ts.contrast_pairs(spec), strict=False):
            pair.show_pair(fg, bg, ratio, need)

    def _clicked(self, what: str):
        role = CONTRAST_ROLES.get(what)
        if role:
            self.roleRequested.emit(role)
