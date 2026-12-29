"""
mode_recolor.py

RecolorMode: a colormap given new colors at its start, middle and end,
stepping between them as the original does (core/recolor.py does the work):
RdBu with its blues swapped for yellows climbs in lightness and colorfulness
just as the blues did. Or, starting from nothing, a smooth colormap through
the three colors.

    Start from      a colormap (Package, Category, Colormap, Reverse), or
                    nothing (smooth, through the colors)
    Shape           Two sides (a middle: RdBu) or One way (viridis); guessed
                    from the colormap picked
    Lightness       Like the original (each color keeps its lightness: the
                    map looks the same in grey) or Like my colors (the same
                    steps, ending at the colors picked)
    Start, Middle, End    a swatch each (click to choose), a box to type a hex
                    code or a color name, and ↺ back to the original's
    Match the other side  the start as light and as colorful as the end,
                    the opposite hue (a balanced two-sided map)
    the bars        the original and the result, each with its grey below
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QVBoxLayout,
    QWidget,
)

import cmap_utils as cu
from esdtools.core import recolor as RC
from mode_common import (
    UI_CTRL_H, UI_EDIT_STYLE, UI_FS, UI_LABEL, CmapPicker, _field_label, _ghost_button, _title_row,
    segment_pair, style_segment,
)
from widgets import ColorSwatch, FoldRow, GradientBar, ReverseToggle, add_color_names, \
    parse_typed_color

#: Where the tab starts: RdBu, the two-sided map the idea came from.
RECOLOR_DEFAULT_CMAP = "RdBu"
#: The colors a smooth colormap starts with (nothing to start from).
SMOOTH_DEFAULTS = ("#2B5D8A", "#F4F1EA", "#C2452D")
#: A picked color this much lighter or darker than the map's own end (OKLab
#: lightness) is worth a word, with Lightness like the original.
LIGHTNESS_NOTE = 0.12
SLOTS = ("start", "middle", "end")
SLOT_WORDS = {"start": "Start", "middle": "Middle", "end": "End"}


class _Slot(QWidget):
    """One of Start, Middle, End: its name, a swatch (click to choose), a
    box to type a color, and ↺ back to the original's."""

    changed = Signal()

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.original: Optional[str] = None
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        col.addWidget(_field_label(SLOT_WORDS[name]))
        self.swatch = ColorSwatch("#808080")
        self.swatch.setFixedHeight(44)
        self.swatch.setMinimumWidth(120)
        self.swatch.setToolTip(f"Click to choose the {SLOT_WORDS[name].lower()} color")
        self.swatch.clicked.connect(lambda _s: self._choose())
        col.addWidget(self.swatch)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.edit = QLineEdit()
        self.edit.setStyleSheet(UI_EDIT_STYLE)
        self.edit.setFixedHeight(UI_CTRL_H - 4)
        self.edit.setMinimumWidth(90)
        self.edit.setToolTip("A hex code (#F2C200) or a color name (gold, tab:orange, "
                             "xkcd:mustard …): Enter takes it")
        add_color_names(self.edit)
        self.edit.editingFinished.connect(self._typed)
        row.addWidget(self.edit, 1)
        self.back = _ghost_button("\u21ba", self.restore, width=40)
        self.back.setToolTip("Back to the original's color")
        row.addWidget(self.back)
        col.addLayout(row)

    def color(self) -> str:
        return self.swatch.color() or "#808080"

    def set_color(self, color: str, silent: bool = False):
        color = color.upper()
        self.swatch.set_color(color)
        self.edit.setText(color)
        self.back.setEnabled(bool(self.original) and color != (self.original or "").upper())
        if not silent:
            self.changed.emit()

    def set_original(self, color: Optional[str]):
        self.original = color.upper() if color else None
        self.back.setEnabled(bool(self.original) and self.color() != self.original)
        self.back.setVisible(bool(self.original))

    def restore(self):
        if self.original:
            self.set_color(self.original)

    def _choose(self):
        picked = QColorDialog.getColor(QColor(self.color()), self,
                                       f"The {SLOT_WORDS[self.name].lower()} color")
        if picked.isValid():
            self.set_color(picked.name())

    def _typed(self):
        hit = parse_typed_color(self.edit.text())
        if hit is None:
            self.edit.setText(self.color())        # not a color: back to the last good one
        elif hit != self.color():
            self.set_color(hit)


class RecolorMode(QWidget):
    """See the module."""

    colormapChanged = Signal(list)
    #: Which studio colormap this tab publishes, so it is never offered itself.
    STUDIO_KEY = "recolor"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.from_colormap = True
        self.two = True
        self.keep_lightness = True
        self.reversed_ = False
        self._base: List[str] = []
        self._result: List[str] = []
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)
        root.addLayout(_title_row(
            "Recolor",
            "New colors at the start, middle and end; the colormap keeps the original's "
            "steps between them (its lightness and how colorful it gets)."))

        # -- what to start from ---------------------------------------------
        self.source_fold = FoldRow()
        first = self.source_fold.first
        first.addWidget(_field_label("Start from"))
        self.from_map_btn, self.from_none_btn = segment_pair(
            "A colormap", "Nothing",
            "Recolor a colormap: the new one keeps its steps",
            "A smooth colormap through your colors, with even steps")
        self.from_map_btn.clicked.connect(lambda: self.set_from_colormap(True))
        self.from_none_btn.clicked.connect(lambda: self.set_from_colormap(False))
        first.addWidget(self.from_map_btn)
        first.addWidget(self.from_none_btn)
        first.addSpacing(10)
        self.picker = CmapPicker(on_change=self._on_cmap, exclude=self.STUDIO_KEY,
                                 current=RECOLOR_DEFAULT_CMAP)
        self.package_label = _field_label("Package")
        self.category_label = _field_label("Category")
        self.cmap_label = _field_label("Colormap")
        second = self.source_fold.second
        for w in (self.package_label, self.picker.package_combo, self.category_label,
                  self.picker.cat_combo, self.cmap_label, self.picker.source_combo):
            second.addWidget(w)
        self.reverse_toggle = ReverseToggle(height=UI_CTRL_H, font_size=UI_FS)
        self.reverse_toggle.toggledState.connect(self._on_reverse)
        second.addSpacing(8)
        second.addWidget(self.reverse_toggle)
        root.addWidget(self.source_fold)

        # -- shape and lightness ----------------------------------------------
        self.how_fold = FoldRow()
        row = self.how_fold.first
        row.addWidget(_field_label("Shape"))
        self.two_btn, self.one_btn = segment_pair(
            "Two sides", "One way",
            "A middle color, and an arm out to each end (RdBu, coolwarm)",
            "From the start to the end (viridis, Blues)")
        self.two_btn.clicked.connect(lambda: self.set_two(True))
        self.one_btn.clicked.connect(lambda: self.set_two(False))
        row.addWidget(self.two_btn)
        row.addWidget(self.one_btn)
        row = self.how_fold.second
        self.lightness_label = _field_label("Lightness")
        row.addWidget(self.lightness_label)
        self.keep_btn, self.mine_btn = segment_pair(
            "Like the original", "Like my colors",
            "Each color keeps the original's lightness: the map looks the same in grey, "
            "and your colors give the hue and how colorful it is",
            "The original's lightness steps, stretched to end at exactly the colors "
            "you picked")
        self.keep_btn.clicked.connect(lambda: self.set_keep_lightness(True))
        self.mine_btn.clicked.connect(lambda: self.set_keep_lightness(False))
        row.addWidget(self.keep_btn)
        row.addWidget(self.mine_btn)
        root.addWidget(self.how_fold)

        # -- the three colors ----------------------------------------------------
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        self.slots = {name: _Slot(name) for name in SLOTS}
        for i, name in enumerate(SLOTS):
            grid.addWidget(self.slots[name], 0, i)
            grid.setColumnStretch(i, 1)
            self.slots[name].changed.connect(self._refresh)
        root.addLayout(grid)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.match_btn = _ghost_button("Match the other side", self._match_other_side)
        self.match_btn.setToolTip("The start as light and as colorful as the end, with "
                                  "the opposite hue: a balanced two-sided colormap")
        self.swap_btn = _ghost_button("Swap the ends", self._swap)
        self.swap_btn.setToolTip("The start's color to the end, and the end's to the start")
        actions.addWidget(self.match_btn)
        actions.addWidget(self.swap_btn)
        actions.addStretch(1)
        root.addLayout(actions)

        # -- the bars -----------------------------------------------------------
        self.base_caption = _field_label("Original, and in grey")
        root.addWidget(self.base_caption)
        self.base_bar = GradientBar(height=30)
        self.base_grey = GradientBar(height=18)
        root.addWidget(self.base_bar)
        root.addWidget(self.base_grey)
        root.addWidget(_field_label("Result, and in grey"))
        self.result_bar = GradientBar(height=40, values=True)
        self.result_grey = GradientBar(height=18)
        root.addWidget(self.result_bar)
        root.addWidget(self.result_grey)
        self.note = QLabel("")
        self.note.setStyleSheet(UI_LABEL)
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        root.addWidget(self.note)
        root.addStretch()

        style_segment((self.from_map_btn, self.from_none_btn), 0)
        style_segment((self.keep_btn, self.mine_btn), 0)
        self._load_base(reset_colors=True)

    # ------------------------------------------------------------------
    # Choices
    # ------------------------------------------------------------------
    def set_from_colormap(self, on: bool):
        self.from_colormap = bool(on)
        style_segment((self.from_map_btn, self.from_none_btn), 0 if on else 1)
        for w in (self.package_label, self.picker.package_combo, self.category_label,
                  self.picker.cat_combo, self.cmap_label, self.picker.source_combo,
                  self.reverse_toggle, self.lightness_label, self.keep_btn, self.mine_btn):
            w.setEnabled(self.from_colormap)
        if not self.from_colormap:
            self._base = []
            for name, color in zip(SLOTS, SMOOTH_DEFAULTS, strict=False):
                if not self._loading:
                    self.slots[name].set_color(color, silent=True)
                self.slots[name].set_original(None)
            self._refresh()
        else:
            self._load_base(reset_colors=not self._loading)

    def set_two(self, on: bool):
        self.two = bool(on)
        style_segment((self.two_btn, self.one_btn), 0 if self.two else 1)
        self.slots["middle"].setVisible(self.two)
        self.match_btn.setVisible(self.two)
        if self._base and not self._loading:
            self._take_ends(only_missing=False)
        self._refresh()

    def set_keep_lightness(self, on: bool):
        self.keep_lightness = bool(on)
        style_segment((self.keep_btn, self.mine_btn), 0 if on else 1)
        self._refresh()

    def _on_cmap(self, _name: str):
        self._load_base(reset_colors=True)

    def _on_reverse(self, checked: bool):
        self.reversed_ = bool(checked)
        self.picker.set_reversed(self.reversed_)
        self._load_base(reset_colors=True)

    def _load_base(self, reset_colors: bool):
        """Sample the chosen colormap; with `reset_colors`, its own start,
        middle and end become the picked colors (and the shape is guessed)."""
        if not self.from_colormap:
            return
        self._base = [cu.hex_from_rgba(c) for c in
                      cu.sample_colormap(self.picker.name, RC.N, reversed_=self.reversed_)]
        if reset_colors:
            two = RC.two_sided(self._base)
            self.two = two
            style_segment((self.two_btn, self.one_btn), 0 if two else 1)
            self.slots["middle"].setVisible(two)
            self.match_btn.setVisible(two)
            self._take_ends(only_missing=False)
        else:
            self._set_originals()
        self._refresh()

    def _set_originals(self):
        start, middle, end = RC.ends(self._base, self.two) if self._base else (None,) * 3
        for name, color in zip(SLOTS, (start, middle, end), strict=False):
            self.slots[name].set_original(color)

    def _take_ends(self, only_missing: bool):
        self._set_originals()
        for name in SLOTS:
            slot = self.slots[name]
            if slot.original and not (only_missing and slot.color()):
                slot.set_color(slot.original, silent=True)

    def _match_other_side(self):
        self.slots["start"].set_color(RC.other_side(self.slots["end"].color()))

    def _swap(self):
        a, b = self.slots["start"].color(), self.slots["end"].color()
        self.slots["start"].set_color(b, silent=True)
        self.slots["end"].set_color(a)

    # ------------------------------------------------------------------
    # The result
    # ------------------------------------------------------------------
    def colors(self) -> List[str]:
        middle = self.slots["middle"].color() if self.two else None
        base = self._base if self.from_colormap else None
        return RC.recolor(base, self.slots["start"].color(), self.slots["end"].color(), middle,
                          "original" if self.keep_lightness else "mine")

    @staticmethod
    def _greys(colors: List[str]) -> List[str]:
        out = []
        for L in RC.lightness_of(colors):
            v = int(round(max(0.0, min(1.0, L)) * 255))
            out.append(f"#{v:02X}{v:02X}{v:02X}")
        return out

    def _refresh(self):
        if self._loading:
            return
        self._result = self.colors()
        show_base = self.from_colormap and bool(self._base)
        for w in (self.base_caption, self.base_bar, self.base_grey):
            w.setVisible(show_base)
        if show_base:
            self.base_bar.set_colors(self._base)
            self.base_grey.set_colors(self._greys(self._base))
        self.result_bar.set_colors(self._result)
        self.result_grey.set_colors(self._greys(self._result))
        self.note.setText(self._note())
        self._emit()

    def _note(self) -> str:
        """A word when the map's own end isn't the color picked (Lightness like
        the original keeps the original's lightness)."""
        if not (self.from_colormap and self.keep_lightness and self._result):
            if not self.from_colormap:
                return ("A smooth colormap through your colors: even steps in lightness "
                        "and colorfulness between them.")
            return ("The original's lightness steps run between your colors: the ends are "
                    "exactly the colors picked.")
        drawn = {"start": self._result[0], "end": self._result[-1]}
        words = []
        for name in ("start", "end"):
            picked = self.slots[name].color()
            dL = RC.lightness_of([drawn[name]])[0] - RC.lightness_of([picked])[0]
            if abs(dL) >= LIGHTNESS_NOTE:
                words.append(f"the {name} is {'lighter' if dL > 0 else 'darker'} than "
                             f"{picked} ({drawn[name]})")
        if not words:
            return ("Each color keeps the original's lightness, so the map looks the same "
                    "in grey; your colors give the hue and how colorful it is.")
        return ("Each color keeps the original's lightness, so " + " and ".join(words) +
                ". Lightness: Like my colors ends at exactly the colors picked.")

    def _emit(self):
        if self._result:
            self.colormapChanged.emit(list(self._result))

    def emit_current(self):
        self._emit()

    def refresh_sources(self):
        self.picker.refresh()

    def reset(self):
        self.from_colormap = True
        self.keep_lightness = True
        style_segment((self.keep_btn, self.mine_btn), 0)
        self.reversed_ = False
        self.reverse_toggle.set_checked(False)
        self.picker.set_reversed(False)
        self.set_from_colormap(True)

    # ------------------------------------------------------------------
    # Project
    # ------------------------------------------------------------------
    def project_state(self) -> dict:
        return {"from_colormap": self.from_colormap, "cmap_name": self.picker.name,
                "source_key": self.picker.source_key, "reversed": self.reversed_,
                "two_sided": self.two, "keep_lightness": self.keep_lightness,
                "colors": {name: self.slots[name].color() for name in SLOTS}}

    def load_project_state(self, data: dict):
        if not isinstance(data, dict):
            return
        self._loading = True
        try:
            key = data.get("source_key")
            if isinstance(key, str) and key in cu.SOURCE_BY_KEY:
                self.picker.source_key = key
                i = self.picker.package_combo.findData(key)
                if i >= 0:
                    blocked = self.picker.package_combo.blockSignals(True)
                    self.picker.package_combo.setCurrentIndex(i)
                    self.picker.package_combo.blockSignals(blocked)
            name = data.get("cmap_name")
            if isinstance(name, str) and name:
                self.picker._populate(prefer=name)
            self.reversed_ = bool(data.get("reversed", False))
            self.reverse_toggle.set_checked(self.reversed_)
            self.picker.set_reversed(self.reversed_)
            self.set_from_colormap(bool(data.get("from_colormap", True)))
            self.set_two(bool(data.get("two_sided", True)))
            self.set_keep_lightness(bool(data.get("keep_lightness", True)))
            colors = data.get("colors") or {}
            for name in SLOTS:
                hit = parse_typed_color(str(colors.get(name, "")))
                if hit:
                    self.slots[name].set_color(hit, silent=True)
            if self.from_colormap:
                self._base = [cu.hex_from_rgba(c) for c in
                              cu.sample_colormap(self.picker.name, RC.N,
                                                 reversed_=self.reversed_)]
                self._set_originals()
        finally:
            self._loading = False
        self._refresh()
