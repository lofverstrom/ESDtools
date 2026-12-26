"""
text_styles.py

The settings windows (⚙ Titles, ⚙ Axis labels) for the map's titles and axis titles: for each
text its own size, weight, slant, font family and color, and a nudge in
points (and, for the vertical axis title, which way it reads). Values are
kept with the rest of the titles / axis titles (map_render.DEFAULT_OPTIONS
"titles" and "axes", keys like "left_size" or "ylabel_dx"); an empty value
means "as the shared setting on the tab" (or the theme's color).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence, Tuple

from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QSizePolicy, QSpacerItem, QTabWidget, QVBoxLayout,
    QWidget,
)

from esdtools.render.defaults import text_part
from esdtools.ui import fonts
from esdtools.ui import studio as studio_ui

FIELDS = ("size", "weight", "style", "family", "color", "dx", "dy")
#: Each text's column, side by side (two texts: the axis labels).
COLUMN_W = 400


class TextPartsDialog(QDialog):
    """One column (two texts) or tab (more) per text (`parts`: (key
    prefix, name)), changes applied
    as they are made through `set_value(key, value)`; `values()` gives the
    current dict. `rotation` names the part that can also be turned."""

    def __init__(self, parent, title: str, parts: Sequence[Tuple[str, str]],
                 values: Callable[[], Dict[str, Any]], set_value: Callable[[str, Any], None],
                 rotation: Optional[str] = None, note: str = "", texts: bool = False,
                 extra: Optional[QWidget] = None, on_sync: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        S = studio_ui.studio()
        self.C, self.T = S.C, S.T
        C, T = self.C, self.T
        self._values, self._set_value = values, set_value
        self._parts = list(parts)
        self._rotation = rotation
        #: Each tab starts with the text itself (the same as the box on the
        #: tab: a change in either shows in the other).
        self._texts = bool(texts)
        self._syncing = False
        self._w: Dict[str, Dict[str, Any]] = {}
        #: More settings under the texts (`extra`), shown again by `on_sync`.
        self._on_sync = on_sync
        self.setWindowTitle(title)
        # Its tabs: readable on hover whatever the theme (the map deck's own tab
        # style, which it would inherit, is for the deck's background).
        self.setStyleSheet(
            T.APP + f"QTabBar::tab:hover:!selected {{ color: {T.TEXT}; }}"
            f"QTabBar::tab:selected {{ color: white; }}")
        # Two texts (the axis labels) side by side, for an overview; more
        # (the three titles) one tab each.
        self.side_by_side = len(self._parts) <= 2
        self.setMinimumWidth(COLUMN_W * len(self._parts) + 60 if self.side_by_side else 430)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        if note:
            col.addWidget(C.label(note, T.LABEL_SMALL, wrap=True))
        self.tabs = None
        self.reset_buttons: Dict[str, Any] = {}
        if self.side_by_side:
            from esdtools.ui.widgets import divider
            row = QHBoxLayout()
            row.setSpacing(16)
            for i, (prefix, name) in enumerate(self._parts):
                if i:
                    row.addWidget(divider(vertical=True))
                part = QVBoxLayout()
                part.setSpacing(8)
                part.addWidget(C.label(name, T.LABEL_STRONG))
                part.addWidget(self._build_part(prefix), 1)
                btn = C.danger_style(C.ghost_button(
                    "Reset", lambda _c=False, p=prefix: self._reset(p),
                    f"The {name.lower()} one back to the shared settings on the tab",
                    height=30, pad_x=12))
                self.reset_buttons[prefix] = btn
                foot = QHBoxLayout()
                foot.addWidget(btn)
                foot.addStretch(1)
                part.addLayout(foot)
                row.addLayout(part, 1)
            col.addLayout(row)
        else:
            self.tabs = QTabWidget()
            for prefix, name in self._parts:
                self.tabs.addTab(self._build_part(prefix), name)
            col.addWidget(self.tabs)
        if extra is not None:
            col.addWidget(extra)
        buttons = QHBoxLayout()
        if not self.side_by_side:
            buttons.addWidget(C.danger_style(C.ghost_button(
                "Reset this one", self._reset_current, "Back to the shared settings on the tab",
                height=30, pad_x=12)))
        buttons.addStretch(1)
        buttons.addWidget(C.primary_button("Done", self.accept))
        col.addLayout(buttons)
        self.sync()

    def showEvent(self, event):
        # Enter in a box only commits it (no button is the default: the
        # Color button would open its grid).
        self.C.enter_stays_in_fields(self)
        super().showEvent(event)

    # -- building -------------------------------------------------------------
    def _build_part(self, prefix: str) -> QWidget:
        """One text's settings, each name above its control: the text across
        the whole width; its size, color and Symbols; Bold and Italic; the
        font family; the nudge; (the vertical axis label) which way it reads."""
        C, T = self.C, self.T
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(4, 10, 4, 4)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        w: Dict[str, Any] = {}
        at = [0]

        def names(*words):
            # A row of names, the controls on the row below (one third each).
            r = at[0]
            for c, word in enumerate(words):
                if word:
                    grid.addWidget(C.label(word, T.LABEL), r, c)
            at[0] += 1

        def controls(*items):
            r = at[0]
            for item in items:
                widget, c, span = item
                if isinstance(widget, QWidget):
                    grid.addWidget(widget, r, c, 1, span)
                else:
                    grid.addLayout(widget, r, c, 1, span)
            grid.setRowMinimumHeight(r, 30)
            at[0] += 1
            grid.addItem(QSpacerItem(0, 6), at[0], 0)     # (a gap before the next names)
            at[0] += 1

        def grow(widget):
            widget.setMinimumWidth(0)
            widget.setMaximumWidth(16777215)
            widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            return widget

        if self._texts:
            from PySide6.QtWidgets import QLineEdit
            w["text"] = QLineEdit()
            w["text"].setFixedHeight(30)
            w["text"].setStyleSheet(T.EDIT)
            w["text"].setPlaceholderText("none")
            w["text"].setToolTip("The text itself (the same as its box on the tab). "
                                 "\\n starts a new line.")
            w["text"].editingFinished.connect(
                lambda p=prefix: self._set(p, self._w[p]["text"].text().strip()))
            names("Text")
            controls((w["text"], 0, 3))
        w["size"] = grow(C.FloatField(0.0, 0.0, 96.0, decimals=1, suffix=" pt", width=90))
        w["size"].setToolTip("Grey: the size set on the tab, which this text uses unless "
                             "you type another. Type 0 to go back to it.")
        w["size"].valueEdited.connect(lambda v, p=prefix: self._set(f"{p}_size", v or None))
        w["color"] = grow(C.ColorSwatch(30))
        w["color"].setToolTip("The text's color. The dashed square: as on the tab (else "
                              "the map style's).")
        w["color"].clicked.connect(lambda _c=False, p=prefix: self._pick_color(p))
        # The color first, then the size and Symbols.
        parts = [(w["color"], 0, 1), (w["size"], 1, 1)]
        if self._texts:
            from esdtools.ui import symbols
            w["symbols"] = grow(symbols.button([w["text"]], parent=self))
            parts.append((w["symbols"], 2, 1))
        names("Color", "Size")
        controls(*parts)
        # Bold and Italic: on, bold or italic; off, normal (each its own,
        # whatever the tab says; Reset goes back to the tab's).
        w["bold"] = grow(C.ToggleChip("Bold", False, "Bold (off: normal weight)", height=30))
        w["bold"].clicked.connect(
            lambda on, p=prefix: self._set(f"{p}_weight", "bold" if on else "normal"))
        w["italic"] = grow(C.ToggleChip("Italic", False, "Italic (off: upright)", height=30))
        w["italic"].clicked.connect(
            lambda on, p=prefix: self._set(f"{p}_style", "italic" if on else "normal"))
        w["weight"], w["slant"] = w["bold"], w["italic"]
        names("Style")
        controls((w["bold"], 0, 1), (w["italic"], 1, 1))
        w["family"] = grow(C.combo([("Figure font (Settings)", "")]
                                   + [(f, f) for f in fonts.families()], ""))
        w["family"].setMaxVisibleItems(20)
        w["family"].currentIndexChanged.connect(
            lambda _i, p=prefix: self._set(f"{p}_family",
                                           self._w[p]["family"].currentData() or ""))
        names("Font family")
        controls((w["family"], 0, 3))
        w["dx"] = grow(C.FloatField(0.0, -500.0, 500.0, decimals=1, suffix=" pt", width=90))
        w["dx"].setToolTip("Nudge it right (negative: left), in points")
        w["dx"].valueEdited.connect(lambda v, p=prefix: self._set(f"{p}_dx", float(v)))
        w["dy"] = grow(C.FloatField(0.0, -500.0, 500.0, decimals=1, suffix=" pt", width=90))
        w["dy"].setToolTip("Nudge it up (negative: down), in points")
        w["dy"].valueEdited.connect(lambda v, p=prefix: self._set(f"{p}_dy", float(v)))
        names("Move right", "Move up")
        controls((w["dx"], 0, 1), (w["dy"], 1, 1))
        if prefix == self._rotation:
            w["rotation"] = C.Segmented([("Reads up", 90), ("Level", 0), ("Reads down", 270)],
                                        90, height=28, equal=True)
            w["rotation"].changed.connect(lambda v, p=prefix: self._set(f"{p}_rotation", int(v)))
            names("Direction")
            controls((w["rotation"], 0, 3))
        grid.setRowStretch(at[0], 1)
        self._w[prefix] = w
        return page

    # -- changes ----------------------------------------------------------------
    def _set(self, key: str, value):
        if self._syncing:
            return
        self._set_value(key, value)

    def _pick_color(self, prefix: str):
        v = self._values()
        color = studio_ui.pick_color(v.get(f"{prefix}_color") or "#1B2638", "Text color", self,
                                     allow_auto=True)
        if color is None:
            return
        self._set_value(f"{prefix}_color", color if color.startswith("#") or color == "none" else None)
        self.sync()

    def _reset_current(self):
        """Reset this one (tabs): the tab shown; side by side, the first."""
        index = self.tabs.currentIndex() if self.tabs is not None else 0
        self._reset(self._parts[max(0, index)][0])

    def _reset(self, prefix: str):
        defaults = {"size": None, "weight": "", "style": "", "family": "", "color": None,
                    "dx": 0.0, "dy": 0.0}
        for f, value in defaults.items():
            self._set_value(f"{prefix}_{f}", value)
        if prefix == self._rotation:
            self._set_value(f"{prefix}_rotation", 90)
        self.sync()

    def sync(self):
        v = self._values()
        self._syncing = True
        try:
            if self._on_sync is not None:
                self._on_sync()
            for prefix, w in self._w.items():
                if "text" in w and not w["text"].hasFocus():
                    w["text"].setText(str(v.get(prefix) or ""))
                shared = text_part({**v, f"{prefix}_size": None}, prefix, "")["size"]
                w["size"].set_or_auto(v.get(f"{prefix}_size"), shared)
                # Lit when it is bold (italic): its own, else as the tab.
                part = text_part(v, prefix, "")
                w["bold"].set_checked_silent(part["weight"] == "bold")
                w["italic"].set_checked_silent(part["style"] == "italic")
                i = w["family"].findData(v.get(f"{prefix}_family") or "")
                w["family"].setCurrentIndex(max(0, i))
                color = v.get(f"{prefix}_color")
                w["color"].set_color(color or v.get("color") or "#1B2638", auto=not color)
                w["dx"].set_value(float(v.get(f"{prefix}_dx") or 0))
                w["dy"].set_value(float(v.get(f"{prefix}_dy") or 0))
                if "rotation" in w:
                    try:
                        r = int(v.get(f"{prefix}_rotation", 90))
                    except (TypeError, ValueError):
                        r = 90
                    w["rotation"].set_value(r if r in (0, 90, 270) else 90)
        finally:
            self._syncing = False


def summary(values: Dict[str, Any], parts: Sequence[Tuple[str, str]]) -> str:
    """"Left: 14 pt, bold, moved" style note of what the settings window changed."""
    out = []
    for prefix, name in parts:
        bits = []
        if values.get(f"{prefix}_size"):
            bits.append(f"{float(values[f'{prefix}_size']):g} pt")
        for key in ("weight", "style"):
            if values.get(f"{prefix}_{key}"):
                bits.append(str(values[f"{prefix}_{key}"]))
        if values.get(f"{prefix}_family"):
            bits.append(str(values[f"{prefix}_family"]))
        if values.get(f"{prefix}_color"):
            bits.append(str(values[f"{prefix}_color"]))
        if values.get(f"{prefix}_dx") or values.get(f"{prefix}_dy"):
            bits.append("moved")
        rot = values.get(f"{prefix}_rotation")
        if rot not in (None, 90, "90"):
            bits.append("level" if int(rot) == 0 else "reads down")
        if bits:
            out.append(f"{name}: " + ", ".join(bits))
    return "  ·  ".join(out)
