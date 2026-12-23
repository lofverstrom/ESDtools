"""
marked_lines.py

The Map tab's Marked lines: latitude and longitude lines of interest (the
Arctic Circle, the Equator, 40°N...) drawn in a color, width and pattern of
their own, over the data, whether gridlines are on or not. The lines are
kept in the map's content (content["grid"]["marked"], see
maps/codegen.marked_lines) and drawn by codegen.marked_line_code.

    MarkedLinesEditor   the list, with each line's switch, color, width,
                        pattern and Remove, and a row to add one
    presets_button(...) "Add a preset line": the usual lines
                        (codegen.MARKED_PRESETS), from presets_menu

Each line sits in a framed box of its own, with two rows to fit the
sidebar: its switch (a chip with its name: on, the line is drawn; off, it
is kept, style and all, but not drawn) with Remove beside it, then its
color, width and pattern.

The rows are rebuilt only when lines are added or taken away; a change of
style updates the row in place, so a field being typed in keeps its focus.
"""
from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.maps import codegen as cg
from esdtools.ui import studio_theme as T
from esdtools.ui.color_picker import ColorPickerDialog
from esdtools.ui.maps import controls as C

#: Height of the controls in a line's rows.
ROW_H = 28
#: The Value box: one number, so narrow.
VALUE_W = 64
#: The Pattern box at least this wide (it is made as wide as its longest
#: word needs, "Dash-dot", with the arrow: pattern_width).
PATTERN_W = 96
#: The color button: as wide as its hex code needs, no wider (the Pattern box
#: takes the rest).
SWATCH_W = 104
#: ... and at least this wide.
SWATCH_MIN_W = 56


def pattern_width(box) -> int:
    """The width the Pattern box needs for its longest word and its arrow."""
    try:
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont(box.font())
        font.setPixelSize(T.UI_FS)
        fm = QFontMetrics(font)
        words = max((fm.horizontalAdvance(box.itemText(k)) for k in range(box.count())),
                    default=0)
        return max(PATTERN_W, int(words) + 52)           # (padding, the arrow, the border)
    except Exception:                                     # noqa: BLE001 - (a stand-in Qt)
        return PATTERN_W + 24


def presets_button(add: Callable[[str, float], None]) -> QPushButton:
    """"Add a preset line", the width of the card, laid out as the other
    drop-downs are: its words set in from the left edge as a drop-down's text
    is (PRESET_TEXT_INSET), the same down arrow at the right end. The usual
    lines (presets_menu) one click away.

    The words and the arrow are labels inside the button (Qt's own text and
    menu indicator are left out: a push button's text-align and padding are
    not honoured alike on every platform style). Borrowed: hiding the menu
    indicator sub-control
    (https://doc.qt.io/qt-6/stylesheet-examples.html#customizing-qpushbutton-s-menu-indicator-sub-control)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QHBoxLayout, QLabel
    btn = C.ghost_button("", None,
                         "The Equator, the tropics, the polar circles, the prime meridian, "
                         "the date line", height=32, pad_x=12)
    btn.setAccessibleName(PRESET_TEXT)
    btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    btn.setStyleSheet(btn.styleSheet() + "QPushButton::menu-indicator { image: none; width: 0px; }")
    lay = QHBoxLayout(btn)
    lay.setContentsMargins(PRESET_TEXT_INSET, 0, 8, 0)
    lay.setSpacing(6)
    btn.text_label = QLabel(PRESET_TEXT)
    btn.text_label.setStyleSheet(f"color: {T.TEXT_SOFT}; font-size: {T.UI_FS}px; "
                                 "background: transparent; border: none;")
    btn.text_label.setAttribute(Qt.WA_TransparentForMouseEvents)
    lay.addWidget(btn.text_label)
    lay.addStretch(1)
    btn.arrow_label = QLabel()
    btn.arrow_label.setPixmap(QIcon(T.CHEVRON).pixmap(T.ARROW_PX, T.ARROW_PX))
    btn.arrow_label.setFixedSize(T.ARROW_PX, T.ARROW_PX)
    btn.arrow_label.setStyleSheet("background: transparent; border: none;")
    btn.arrow_label.setAttribute(Qt.WA_TransparentForMouseEvents)
    lay.addWidget(btn.arrow_label)
    btn.setMenu(presets_menu(btn, add))
    return btn


#: The preset lines' button: its words, and how far they sit from its left
#: edge (a drop-down's: its 10 px padding and Qt's few pixels of text margin).
PRESET_TEXT = "Add a preset line"
PRESET_TEXT_INSET = 14


def presets_menu(parent, add: Callable[[str, float], None]) -> QMenu:
    """The usual lines (the Equator, the tropics, the polar circles, the prime
    meridian, the date line): choosing one calls add(axis, value)."""
    menu = QMenu(parent)
    for name, axis, value in cg.MARKED_PRESETS:
        menu.addAction(name).triggered.connect(lambda _=False, a=axis, v=value: add(a, v))
    return menu


class MarkedLinesEditor(QWidget):
    """The marked lines and a row to add one (see the module)."""

    #: The new list of marked lines (codegen.marked_lines form).
    linesChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lines: List[Dict[str, Any]] = []
        self._rows: List[Dict[str, Any]] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        lay.addLayout(self.rows)
        self.empty = C.label("None yet: pick one of the usual lines above, or type a "
                             "latitude or longitude below.", T.LABEL_SMALL, wrap=True)
        lay.addWidget(self.empty)

        # A latitude or longitude of one's own: Lat | Lon, the degrees, Add line.
        add = QHBoxLayout()
        add.setSpacing(6)
        self.axis = C.Segmented([("Lat", "lat"), ("Lon", "lon")], "lat", height=ROW_H,
                                tips=["A line along a latitude (a parallel)",
                                      "A line along a longitude (a meridian)"])
        self.axis.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        add.addWidget(self.axis, 1)
        self.value = QLineEdit()
        self.value.setPlaceholderText("66.56")
        self.value.setFixedHeight(ROW_H)
        self.value.setFixedWidth(VALUE_W)
        self.value.setStyleSheet(T.EDIT)
        self.value.setToolTip("Degrees: north or east positive, south or west negative. "
                              "Enter adds the line.")
        self.value.returnPressed.connect(self._add_typed)
        add.addWidget(self.value)
        self.add_btn = self._button("Add line", self._add_typed, "Mark this line")
        self.add_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        add.addWidget(self.add_btn, 1)
        lay.addLayout(add)

    # -- the list -------------------------------------------------------------------
    def lines(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._lines)

    def set_lines(self, lines: List[Dict[str, Any]]) -> None:
        """Show `lines`; emits nothing."""
        lines = copy.deepcopy(lines)
        same = [(m["axis"], m["value"]) for m in lines] == \
            [(m["axis"], m["value"]) for m in self._lines] and len(self._rows) == len(lines)
        self._lines = lines
        if not same:
            self._rebuild()
        for row, line in zip(self._rows, self._lines, strict=False):
            self._show(row, line)
        self.empty.setVisible(not self._lines)
        full = len(self._lines) >= cg.MAX_MARKED
        self.add_btn.setEnabled(not full)
        self.value.setEnabled(not full)

    def _rebuild(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows = []
        for i, line in enumerate(self._lines):
            box, row = self._row(i, line)
            self.rows.addWidget(box)
            self._rows.append(row)

    def _row(self, i: int, line: Dict[str, Any]):
        # Each line in a box of its own, so its two rows read as one.
        box = QFrame()
        box.setObjectName("markedLine")
        box.setStyleSheet(f"QFrame#markedLine {{ border: 1px solid {T.BORDER}; "
                          f"border-radius: 8px; background: {T.BG}; }}")
        col = QVBoxLayout(box)
        col.setContentsMargins(8, 8, 8, 8)
        col.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        chip = C.ToggleChip(cg.marked_name(line), line["on"],
                            "On: the line is drawn. Off: it is kept (with its style) but "
                            "not drawn.", height=ROW_H)
        chip.toggled.connect(lambda on, k=i: self._set(k, "on", bool(on)))
        top.addWidget(chip, 2)
        remove = self._button("Remove", lambda _=False, k=i: self._remove(k),
                              "Take this line away")
        C.danger_style(remove)
        remove.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top.addWidget(remove, 1)
        col.addLayout(top)
        style = QHBoxLayout()
        style.setSpacing(6)
        swatch = C.ColorSwatch(ROW_H - 2)
        # No wider than its code needs (SWATCH_W), narrower when the card is:
        # a fixed width with the Pattern box's made the row wider than the
        # Map tab's column.
        swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        swatch.setMinimumWidth(SWATCH_MIN_W)
        swatch.setMaximumWidth(SWATCH_W)
        swatch.setToolTip("The line's color")
        swatch.clicked.connect(lambda _=False, k=i: self._pick(k))
        style.addWidget(swatch, 1)
        width = C.FloatField(line["width"], cg.LINE_WIDTH_MIN, cg.LINE_WIDTH_MAX, decimals=1,
                             suffix=" pt", width=70)
        width.setToolTip("The line's width")
        width.valueEdited.connect(lambda v, k=i: self._set(k, "width", float(v)))
        style.addWidget(width)
        pattern = C.combo(list(cg.LINE_PATTERNS), line["style"])
        pattern.setFixedHeight(ROW_H)
        # As wide as its longest word needs, and the rest of the row (the
        # color button no wider than its hex code).
        pattern.setMinimumWidth(pattern_width(pattern))
        pattern.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        pattern.setToolTip("The line's pattern")
        pattern.currentIndexChanged.connect(
            lambda _i, k=i, box_=pattern: self._set(k, "style", box_.currentData()))
        style.addWidget(pattern, 1)
        col.addLayout(style)
        return box, {"chip": chip, "swatch": swatch, "width": width, "pattern": pattern,
                     "remove": remove}

    def _show(self, row: Dict[str, Any], line: Dict[str, Any]) -> None:
        row["chip"].set_checked_silent(line["on"])
        row["chip"].setText(cg.marked_name(line))
        row["swatch"].set_color(line["color"])
        row["width"].set_value(float(line["width"]))
        box = row["pattern"]
        blocked = box.blockSignals(True)
        box.setCurrentIndex(max(0, box.findData(line["style"])))
        box.blockSignals(blocked)
        on = bool(line["on"])
        for key in ("swatch", "width", "pattern"):
            row[key].setEnabled(on)

    @staticmethod
    def _button(text: str, slot, tip: str):
        # The one button size (it was the hints' smaller one).
        btn = C.ghost_button(text, slot, tip, height=ROW_H, pad_x=10)
        btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        try:
            C.fit_text(btn, 10)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        return btn

    # -- changes ------------------------------------------------------------------
    def _emit(self, lines: List[Dict[str, Any]]) -> None:
        self.linesChanged.emit(cg.marked_lines(lines))

    def add(self, axis: str, value: float) -> None:
        """Mark a line (from the typed value or Presets); one already marked
        is switched on instead of added twice."""
        lines = copy.deepcopy(self._lines)
        for line in lines:
            if line["axis"] == axis and abs(line["value"] - float(value)) < 1e-6:
                line["on"] = True
                self._emit(lines)
                return
        if len(lines) >= cg.MAX_MARKED:
            return
        # A new line looks like the last one added.
        style = {k: lines[-1][k] for k in ("color", "width", "style")} if lines else {}
        lines.append(dict(cg.MARKED_DEFAULT, **style, axis=axis, value=float(value), on=True))
        self._emit(lines)

    def _add_typed(self) -> None:
        try:
            v = float(self.value.text().replace("°", "").strip())
        except ValueError:
            return
        axis = self.axis.value() or "lat"
        if axis == "lat" and not -90.0 <= v <= 90.0:
            return
        self.value.clear()
        self.add(axis, v)

    def _set(self, i: int, key: str, value) -> None:
        if 0 <= i < len(self._lines) and value is not None and self._lines[i][key] != value:
            lines = copy.deepcopy(self._lines)
            lines[i][key] = value
            self._emit(lines)

    def _pick(self, i: int) -> None:
        color = ColorPickerDialog.get_color(self._lines[i]["color"], "Marked line color", self)
        if color and (color.startswith("#") or color == "none"):
            self._set(i, "color", color.upper() if color.startswith("#") else color)

    def _remove(self, i: int) -> None:
        if 0 <= i < len(self._lines):
            lines = copy.deepcopy(self._lines)
            del lines[i]
            self._emit(lines)
