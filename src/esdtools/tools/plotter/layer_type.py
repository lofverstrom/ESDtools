"""
layer_type.py

The row of small chips at the top of a layer tab that switches how the layer
is drawn, without going back to Load Data:

    Filled · Gridded · Contour        a layer of one variable (map or section)
    Arrows · Streamlines · Barbs      a vector layer

The one chosen is filled with the theme's dark navy (a bigger choice than a
layer's colors); the others are outlined buttons.
A Map / Section / Hovmöller switch, or a change between one variable and a
vector (that needs a second variable), stays on Load Data: those read other
data.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget

#: The chips for a layer of one variable: (plot type, words, tip).
FIELD_TYPES: List[Tuple[str, str, str]] = [
    ("filled", "Filled", "Smooth filled contours"),
    ("gridded", "Gridded", "Each grid cell its own color (no smoothing)"),
    ("contour", "Contour", "Contour lines"),
]
#: The chips for a vector layer: (vector style, words, tip).
VECTOR_TYPES: List[Tuple[str, str, str]] = [
    ("quiver", "Arrows", "An arrow at each point: its direction and size"),
    ("streamlines", "Streamlines", "Lines that follow the flow"),
    ("barbs", "Barbs", "Wind barbs, as on a weather map"),
]

#: Each chip's height.
CHIP_H = 30


def chip_qss(T, chosen: bool) -> str:
    """Chosen: filled with the theme's dark navy (as Go to Plot and the
    Studios' buttons: how a layer is drawn is a bigger choice than its
    colors); not chosen: outlined, so each reads as a button to click. The
    border is 1 px either way, so nothing moves when the choice changes. The
    words at the size of every other button (they share a row three to a
    tab's width: room for "Streamlines" at that size)."""
    if chosen:
        from esdtools.ui import theme as _theme
        return _theme.sidebar_button_qss(font_size=T.BUTTON_FS, radius=8, pad_x=8)
    return T.ghost_qss(font_size=T.BUTTON_FS, checked=False, radius=8, pad_x=8)


class TypeChips(QWidget):
    """A row of chips, one of them chosen (see the module)."""

    #: A chip clicked: its key (not sent for the one already chosen, or by set_value).
    changed = Signal(str)

    def __init__(self, T, items: List[Tuple[str, str, str]], value: str, parent=None):
        super().__init__(parent)
        self.T = T
        self._value = value
        self.chips: Dict[str, QPushButton] = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for key, words, tip in items:
            chip = QPushButton(words)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setFixedHeight(CHIP_H)
            chip.setToolTip(tip)
            chip.setAutoDefault(False)
            # Each shares the row (no wider than the tab: no sideways scrolling).
            chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            chip.setMinimumWidth(40)
            chip.clicked.connect(lambda _c=False, k=key: self._click(k))
            row.addWidget(chip, 1)
            self.chips[key] = chip
        self._restyle()

    def value(self) -> str:
        return self._value

    def set_value(self, key: str) -> None:
        """Show `key` as chosen (sends nothing)."""
        if key != self._value:
            self._value = key
            self._restyle()

    def _click(self, key: str) -> None:
        if key == self._value:
            return
        self.set_value(key)
        self.changed.emit(key)

    def _restyle(self) -> None:
        for key, chip in self.chips.items():
            chip.setStyleSheet(chip_qss(self.T, key == self._value))
