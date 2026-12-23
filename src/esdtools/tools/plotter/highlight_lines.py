"""
highlight_lines.py

A contour layer's Highlight card: lines at values of your own (the zero
line, say), each drawn its own way over the layer's other lines. Laid out
as the Map tab's Marked lines (ui/maps/marked_lines.py): each line in a
framed box of its own,

    Line at 0                                   [Remove]
    [color          ] [2.0 pt] [Solid  v]
    [Label     ] [Break line] [7.0 pt]   (its label's size: grey, the Labels card's)

and a row to add one: [value] [Add line]. The lines are kept in the
layer's settings as "hl_lines" (render/fields.highlight_lines).

The rows are rebuilt only when lines are added or taken away; a change of
style updates the row in place, so a field being typed in keeps its focus.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget

from esdtools.render.fields import HL_LINE_DEFAULT, MAX_HL_LINES, highlight_lines
from esdtools.tools.plotter.layer_common import LINE_PATTERNS
from esdtools.ui import studio as studio_ui
from esdtools.ui.maps import marked_lines as ML

#: Height of the controls in a line's rows.
ROW_H = 28
#: (The Pattern list's width: marked_lines.pattern_width.)


def _fmt(v: float) -> str:
    return f"{float(v):g}"


class HighlightEditor(QWidget):
    """The highlighted lines and a row to add one (see the module)."""

    #: The new list of lines (as highlight_lines gives them).
    linesChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        S = studio_ui.studio()
        self.C, self.T = S.C, S.T
        C, T = self.C, self.T
        self._lines: List[Dict[str, Any]] = []
        self._rows: List[Dict[str, Any]] = []
        #: The Labels card's size (what a line's own size defaults to).
        self.label_size = 7.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        lay.addLayout(self.rows)
        self.empty = C.label("None yet: type a value below (0 for the zero line, say).",
                             T.LABEL_SMALL, wrap=True)
        lay.addWidget(self.empty)
        add = QHBoxLayout()
        add.setSpacing(6)
        self.value = QLineEdit()
        self.value.setPlaceholderText("e.g. 0")
        self.value.setFixedHeight(30)
        self.value.setStyleSheet(T.EDIT)
        self.value.setToolTip("A value in the layer's units. Enter adds the line.")
        self.value.returnPressed.connect(self._add_typed)
        add.addWidget(self.value, 1)
        self.add_btn = self._button("Add line", self._add_typed, "Highlight the line at "
                                    "this value", height=30)
        add.addWidget(self.add_btn)
        lay.addLayout(add)
        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        self.note.setVisible(False)
        lay.addWidget(self.note)
        self.empty.setVisible(True)

    def _button(self, text: str, slot, tip: str, height: int = ROW_H):
        C, T = self.C, self.T
        btn = C.ghost_button(text, lambda _c=False: slot(), tip, height=height, pad_x=10)
        btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(btn, 10)
        return btn

    # -- the list -------------------------------------------------------------------
    def lines(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._lines)

    def set_lines(self, lines: List[Dict[str, Any]]) -> None:
        """Show `lines`; emits nothing."""
        lines = highlight_lines({"hl_lines": copy.deepcopy(lines or [])})
        same = ([m["value"] for m in lines] == [m["value"] for m in self._lines]
                and len(self._rows) == len(lines))
        self._lines = lines
        if not same:
            self._rebuild()
        for row, line in zip(self._rows, self._lines, strict=False):
            self._show(row, line)
        self.empty.setVisible(not self._lines)
        full = len(self._lines) >= MAX_HL_LINES
        self.add_btn.setEnabled(not full)
        self.value.setEnabled(not full)

    def _rebuild(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows = []
        for i, line in enumerate(self._lines):
            box, row = self._row(i, line)
            self.rows.addWidget(box)
            self._rows.append(row)

    def _row(self, i: int, line: Dict[str, Any]):
        C, T = self.C, self.T
        box = QFrame()
        box.setObjectName("hlLine")
        box.setStyleSheet(f"QFrame#hlLine {{ border: 1px solid {T.BORDER}; "
                          f"border-radius: 8px; background: {T.BG}; }}")
        col = QVBoxLayout(box)
        col.setContentsMargins(8, 8, 8, 8)
        col.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        name = C.label(f"Line at {_fmt(line['value'])}", T.LABEL)
        top.addWidget(name, 1)
        remove = self._button("Remove", lambda k=i: self._remove(k), "Take this line away")
        C.danger_style(remove)
        top.addWidget(remove)
        col.addLayout(top)
        style = QHBoxLayout()
        style.setSpacing(6)
        swatch = C.ColorSwatch(ROW_H)
        swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        swatch.setMinimumWidth(ML.SWATCH_MIN_W)      # (as Marked lines: the Pattern box's
        swatch.setMaximumWidth(ML.SWATCH_W)          # words whole, the row in the card)
        swatch.setToolTip("The line's color")
        swatch.clicked.connect(lambda _=False, k=i: self._pick(k))
        style.addWidget(swatch, 1)
        width = C.FloatField(line["width"], 0.1, 10.0, decimals=1, suffix=" pt", width=70)
        width.setFixedHeight(ROW_H)
        width.setToolTip("The line's width")
        width.valueEdited.connect(lambda v, k=i: self._set(k, "width", round(float(v), 2)))
        style.addWidget(width)
        pattern = C.combo(list(LINE_PATTERNS), line["style"])
        pattern.setFixedHeight(ROW_H)
        pattern.setMinimumWidth(ML.pattern_width(pattern))
        pattern.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        pattern.setToolTip("The line's pattern")
        pattern.currentIndexChanged.connect(
            lambda _i, k=i, box_=pattern: self._set(k, "style", box_.currentData()))
        style.addWidget(pattern, 1)
        col.addLayout(style)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        label = C.ToggleChip("Label", False, "Write its value on the line (in the Labels "
                             "card's color and font)", height=ROW_H)
        label.clicked.connect(lambda on, k=i: self._set(k, "label", bool(on)))
        chips.addWidget(label, 1)
        inline = C.ToggleChip("Break line", True,
                              "Cut a gap in the line under its label", height=ROW_H)
        inline.clicked.connect(lambda on, k=i: self._set(k, "inline", bool(on)))
        chips.addWidget(inline, 1)
        size = C.FloatField(0.0, 0.0, 48.0, decimals=1, suffix=" pt", width=70)
        size.setFixedHeight(ROW_H)
        size.setToolTip("Its label's size. Grey: the Labels card's size; type 0 to go "
                        "back to it.")
        size.valueEdited.connect(lambda v, k=i: self._set(k, "size", float(v) if v else None))
        chips.addWidget(size)
        col.addLayout(chips)
        return box, {"name": name, "swatch": swatch, "width": width, "pattern": pattern,
                     "label": label, "inline": inline, "size": size, "remove": remove}

    def _show(self, row: Dict[str, Any], line: Dict[str, Any]) -> None:
        row["name"].setText(f"Line at {_fmt(line['value'])}")
        row["swatch"].set_color(line["color"])
        if not row["width"].hasFocus():
            row["width"].set_value(float(line["width"]))
        box = row["pattern"]
        blocked = box.blockSignals(True)
        box.setCurrentIndex(max(0, box.findData(line["style"])))
        box.blockSignals(blocked)
        row["label"].set_checked_silent(bool(line["label"]))
        row["inline"].set_checked_silent(bool(line["inline"]))
        row["inline"].setEnabled(bool(line["label"]))
        if not row["size"].hasFocus():
            row["size"].set_or_auto(line.get("size"), self.label_size)
        row["size"].setEnabled(bool(line["label"]))

    # -- changes ------------------------------------------------------------------
    def _emit(self, lines: List[Dict[str, Any]]) -> None:
        self.linesChanged.emit(highlight_lines({"hl_lines": lines}))

    def add(self, value: float) -> None:
        """Highlight the line at `value` (one already there is left as it is)."""
        lines = copy.deepcopy(self._lines)
        if any(abs(o["value"] - float(value)) < 1e-12 for o in lines) \
                or len(lines) >= MAX_HL_LINES:
            return
        # A new line looks like the last one added.
        style = ({k: lines[-1][k] for k in ("color", "width", "style", "label", "inline",
                                            "size")}
                 if lines else {})
        lines.append(dict(HL_LINE_DEFAULT, **style, value=float(value)))
        self._emit(lines)

    def _add_typed(self) -> None:
        text = self.value.text().strip().replace(",", ".")
        try:
            v = float(text)
        except ValueError:
            self.note.setText(f"“{text}” isn't a number." if text else "")
            self.note.setVisible(bool(text))
            return
        self.note.setVisible(False)
        self.value.clear()
        self.add(v)

    def _set(self, i: int, key: str, value) -> None:
        if 0 <= i < len(self._lines) and (value is not None or key == "size") \
                and self._lines[i].get(key) != value:
            lines = copy.deepcopy(self._lines)
            lines[i][key] = value
            self._emit(lines)

    def _pick(self, i: int) -> None:
        color = studio_ui.pick_color(self._lines[i]["color"], "Highlighted line", self)
        if color and (color.startswith("#") or color == "none"):
            self._set(i, "color", color)

    def _remove(self, i: int) -> None:
        if 0 <= i < len(self._lines):
            lines = copy.deepcopy(self._lines)
            del lines[i]
            self._emit(lines)
