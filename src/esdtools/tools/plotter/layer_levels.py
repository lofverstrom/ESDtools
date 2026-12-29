"""
layer_levels.py

The Levels and range card: automatic, symmetric or typed levels, the
norm, discrete or continuous colors, what happens out of range; and the
window listing the levels in use.

A mixin of LayerPanel (layer_panel.py): it builds its controls into the
panel and reads and writes the layer's settings through the panel's self.s,
_set and small builders (_row, _edit, _swatch, _pick ...).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict

import numpy as np

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QPlainTextEdit, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.render import map_render as mr
from esdtools.tools.plotter.layer_common import (
    EXTENDS, _fmt, NORM_NOTES, RANGE_MODES, SYM_COMBO_W, SYM_MODES, TAIL_CHOICES,
)

if TYPE_CHECKING:
    from esdtools.tools.plotter.layer_panel import LayerPanel


def _nth(n: int) -> str:
    """"" for 1; the English ending otherwise: 2nd, 3rd, 4th, 11th."""
    n = int(n)
    if n == 1:
        return ""
    if 10 <= n % 100 <= 20:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


#: The Norm list's width: "Symmetric log" fits, and Colors' two buttons beside it.
NORM_COMBO_W = 136


def _words_width(text: str, px: int) -> int:
    """How wide `text` is at `px` (bold: the widest a button shows it)."""
    from PySide6.QtGui import QFont, QFontMetrics
    font = QFont()
    font.setPixelSize(px)
    font.setBold(True)
    try:
        return int(QFontMetrics(font).horizontalAdvance(text))
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        return 8 * len(text)


class LevelsPart:
    """The Levels and range card of a layer's tab. A mixin of LayerPanel."""

    # ======================================================================
    # Levels and range
    # ======================================================================
    def _build_range(self, field: bool):
        C, T = self.C, self.T
        card = C.Card()
        # The heading, with the data's statistics and histogram at its right:
        # a guide to choosing the levels below.
        head = QHBoxLayout()
        head.setSpacing(8)
        card.heading = C.label("LEVELS & RANGE", T.SECTION)
        head.addWidget(card.heading, 1)
        self.numbers_btn = C.ghost_button(
            "Statistics & histogram", self._show_numbers,
            "The data's minimum, maximum, mean, spread, percentiles and % missing, and a "
            "histogram of its values in the layer's colors with its levels marked: a "
            "guide to choosing levels (also on the map's toolbar)", height=28, pad_x=10)
        self.numbers_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(self.numbers_btn, 10)
        # Contour lines: No contours beside Manual, under Symmetric (the range's
        # 2 x 2 grid below), the same place whatever the range.
        self.no_contours_btn = None
        self.no_contours_manual_btn = None          # (one chip now: the heading's)
        if self.kind == "contour":
            self.no_contours_btn = C.ToggleChip(
                "No contours", False,
                "No contour lines (the highlighted lines still show). With Automatic or "
                "Symmetric the number of levels goes to 0; with Manual the typed levels "
                "are kept. Click again to draw the lines.", height=30)
            self.no_contours_btn.clicked.connect(lambda on: self._on_no_contours(bool(on)))
        head.addWidget(self.numbers_btn)
        card.body.addLayout(head)
        # Automatic · Symmetric · Manual, all one width: on a contour layer a
        # 2 x 2 grid with No contours in the fourth place (the same place
        # whatever the range), elsewhere one row.
        self.range_seg = C.Segmented(
            RANGE_MODES, "auto", height=30, equal=True,
            columns=2 if self.no_contours_btn is not None else 0,
            tips=["Levels from the data's own minimum and maximum",
                  "Levels centred on zero, for anomalies",
                  "Type the levels yourself"])
        self.range_seg.changed.connect(self._on_range)
        if self.no_contours_btn is not None:
            self.range_seg.grid.addWidget(self.no_contours_btn, 1, 1)
        card.body.addWidget(self.range_seg)

        # -- Ends (Automatic, Symmetric): min to max, or percentiles ------------------
        self.tails_seg = C.Segmented(
            TAIL_CHOICES, 0.0, height=28, equal=True,
            tips=["The colorbar runs from the data's minimum to its maximum (percentiles: "
                  "the next two)",
                  "Leave out the 2 % highest and lowest values (grid points): the "
                  "colorbar runs from the 2nd to the 98th percentile, its arrows take "
                  "the rest. Symmetric: the 98th percentile of the size of the values",
                  "Leave out the 5 % highest and lowest values (grid points): the "
                  "colorbar runs from the 5th to the 95th percentile, its arrows take "
                  "the rest. Symmetric: the 95th percentile of the size of the values"])
        self.tails_seg.changed.connect(lambda v: self._set("tails", float(v or 0.0)))
        # (its label above it: a side label leaves the three buttons too little room)
        self.tails_row = QWidget()
        ends = QVBoxLayout(self.tails_row)
        ends.setContentsMargins(0, 0, 0, 0)
        ends.setSpacing(4)
        ends.addWidget(C.label("Ends of the colorbar", T.LABEL))
        ends.addWidget(self.tails_seg)
        card.body.addWidget(self.tails_row)

        # -- symmetric: which extreme ---------------------------------------------
        # The extreme and, for "Set value", the value itself, on one row.
        sym = QHBoxLayout()
        sym.setSpacing(6)
        self.sym_combo = C.combo(SYM_MODES, "absmax")
        self.sym_combo.setFixedWidth(SYM_COMBO_W)
        self.sym_combo.setToolTip("What sets the ends: the colorbar runs from minus this to "
                                  "plus this. Larger side: whichever of the maximum and "
                                  "minimum is further from zero. Set value: the number in "
                                  "the box.")
        self.sym_combo.currentIndexChanged.connect(
            lambda _i: self._set("sym_mode", self.sym_combo.currentData()))
        sym.addWidget(self.sym_combo)
        self.sym_pm = C.label("±", T.LABEL)
        sym.addWidget(self.sym_pm)
        self.sym_value = C.FloatField(1.0, 0.0, 1e12, decimals=3, width=96)
        self.sym_value.setToolTip("The colorbar's ends: minus and plus this value")
        self.sym_value.valueEdited.connect(lambda v: self._set_many(sym_value=v, sym_mode="value"))
        sym.addWidget(self.sym_value)
        sym.addStretch(1)
        self.sym_row = self._row(card, "Extremes", sym)
        self.sym_value_row = None
        self.sym_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.sym_note)

        # -- manual: typed levels ---------------------------------------------------
        # One line that grows as the levels wrap past the column's width.
        self.levels_edit = C.GrowingEdit("e.g. -10, -5, 0, 5, 10  ·  0:5:50  ·  "
                                         "np.linspace(0, 50, 11)")
        self.levels_edit.setToolTip(
            "Levels separated by commas or spaces. start:step:stop adds an evenly "
            "spaced run, stop included: 0:5:50 is 0, 5, 10 … 50. numpy works too: "
            "np.linspace(1, 10, 10), np.arange(1, 11, 1), np.logspace(-2, 2, 5), "
            "np.arange(-10, 11, 2) * 0.5, and they mix: -5, np.arange(0, 50, 10), 100. "
            "Press Enter (or click elsewhere) to use them; the box grows as the "
            "levels wrap.")
        self.levels_edit.returnPressed.connect(self._commit_levels)
        self.levels_edit.editingFinished.connect(self._commit_levels)
        # The typed levels: the row's whole width.
        self.levels_edit_row = QWidget()
        erow = QHBoxLayout(self.levels_edit_row)
        erow.setContentsMargins(0, 0, 0, 0)
        erow.setSpacing(8)
        erow.addWidget(self.levels_edit, 1)
        card.body.addWidget(self.levels_edit_row)
        self.edges_seg = None
        if field:
            self.edges_seg = C.Segmented(
                [("Box edges", "edges"), ("Box centers", "centers")], "edges", height=28,
                tips=["The values are the boundaries between colors",
                      "The values are the middle of each color box; the edges fall halfway "
                      "between them"])
            self.edges_seg.changed.connect(lambda v: self._set("levels_as", v))
            card.body.addWidget(self.edges_seg)
        self.levels_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.levels_note)

        # -- automatic levels: how many, or how far apart --------------------------
        self.mode_seg = C.Segmented([("Number of levels", "count"), ("Spacing", "interval")],
                                    "count", height=30,
                                    tips=["Roughly this many levels, at tidy values",
                                          "A level every so many units"])
        self.mode_seg.changed.connect(self._on_level_mode)
        card.body.addWidget(self.mode_seg)
        lines_only = self.kind == "contour"
        self.count_field = C.SliderField("Levels", float(self.s.get("n_levels", 12)),
                                         0 if lines_only else 3, 60, decimals=0,
                                         tip="How many levels (rounded to tidy values when "
                                             "the range is automatic)"
                                             + ("; 0: no contour lines" if lines_only else ""))
        self.count_field.committed.connect(lambda v: self._set("n_levels", int(round(v))))
        card.body.addWidget(self.count_field)
        self.interval_field = C.FloatField(1.0, 1e-9, 1e12, decimals=3, width=110)
        self.interval_field.setToolTip("The distance between neighbouring levels, in the "
                                       "variable's units")
        self.interval_field.valueEdited.connect(lambda v: self._set("interval", v))
        self.interval_row = self._row(card, "Spacing", self.interval_field, stretch=False)
        self.interval_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.interval_note)

        self.style_seg_cb = None
        self.extend_combo = None
        self.norm_combo = None
        if field:
            from esdtools.ui.widgets import divider
            card.body.addWidget(divider())      # the levels above, how they're colored below
            # Norm: which matplotlib norm maps values onto the colormap; and
            # Colors (discrete, continuous) beside it, their names above them.
            self.norm_combo = C.combo([(label, key) for key, label in mr.NORMS.items()], "linear")
            self.norm_combo.setFixedWidth(NORM_COMBO_W)   # (room for Colors beside it)
            self.norm_combo.setToolTip(
                "How values are spread over the colormap (a matplotlib norm). Linear: evenly. "
                "Log: by orders of magnitude. Symmetric log: log on both sides of zero, "
                "linear close to it. Power: stretched by a power γ. Two-slope: one slope each "
                "side of a center value.")
            self.norm_combo.currentIndexChanged.connect(
                lambda _i: self._set("norm", self.norm_combo.currentData()))
            self.style_seg_cb = C.Segmented([("Discrete", "discrete"), ("Continuous", "continuous")],
                                            "discrete", height=30,
                                            tips=["One flat color per level: a stepped colorbar",
                                                  "Colors blend smoothly: a continuous colorbar"])
            self.style_seg_cb.changed.connect(lambda v: self._set("cbar_style", v))
            self._named_row(card, [("Norm", self.norm_combo, 0),
                                   ("Colors", self.style_seg_cb, 1)])
            # The norm's own number (γ, the linear width, ...), when it has one.
            self.norm_param_label = C.label("γ", T.LABEL)
            self.norm_param = C.FloatField(0.5, -1e12, 1e12, decimals=3, width=90)
            self.norm_param.valueEdited.connect(self._on_norm_param)
            self.norm_param_row = QWidget()
            pr = QHBoxLayout(self.norm_param_row)
            pr.setContentsMargins(0, 0, 0, 0)
            pr.setSpacing(8)
            pr.addWidget(self.norm_param_label)
            pr.addWidget(self.norm_param)
            pr.addStretch(1)
            card.body.addWidget(self.norm_param_row)
            # Midpoint's second number: where on the colormap the center goes.
            self.norm_at = C.FloatField(0.5, 0.0, 1.0, decimals=2, width=72)
            self.norm_at.setToolTip("Where the center value sits on the colormap: 0 is its "
                                    "start, 1 its end, 0.5 its middle")
            self.norm_at.valueEdited.connect(lambda v: self._set("norm_at", float(v)))
            self.norm_at_label = self._row(card, "Center at", self.norm_at, stretch=False)
            self.norm_note = C.label("", T.LABEL_SMALL, wrap=True)
            card.body.addWidget(self.norm_note)
            # Outside, Under and Over on one row, their names above them (as
            # the Colormap card's Missing data, Outline and Width).
            self.extend_combo = C.combo(EXTENDS, "both")
            self.extend_combo.setToolTip(
                "What happens to values beyond the first and last level: arrows at the "
                "ends of the colorbar color them (Under, Over); Clip leaves them out.")
            self.extend_combo.currentIndexChanged.connect(
                lambda _i: self._set("extend", self.extend_combo.currentData()))
            self.end_swatches = {}
            parts = [("Outside", self.extend_combo, 0)]
            for key, word, tip in (
                    ("under_color", "Under", "The color below the first level (the low end's "
                                             "flag). Dashed: automatic, the colormap's own."),
                    ("over_color", "Over", "The color above the last level (the high end's "
                                           "flag). Dashed: automatic, the colormap's own.")):
                sw = self._swatch()
                sw.setToolTip(tip)
                sw.clicked.connect(lambda _=False, k=key, w=word: self._pick(
                    k, f"{w} color (the colorbar's end flag)", allow_none=True))
                parts.append((word, sw, 1))
                self.end_swatches[key] = sw
            self.ends_row = self._named_row(card, parts)
        # What levels the layer is drawn with: a one-line summary, the full
        # list a click away.
        # (The summary on a line of its own, so Show levels is always the same
        # width: the card's, as when the summary is empty.)
        self.levels_used = C.label("", T.LABEL_SMALL, wrap=True)
        self.levels_used.setToolTip("The levels this layer is drawn with right now")
        card.body.addWidget(self.levels_used)
        show = C.ghost_button("Show levels", self._show_levels, "List every level in use, "
                              "copy them, edit them and send them to the Manual levels",
                              height=30, pad_x=10)
        show.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(show, 10)
        # As wide as its words, at the left; Use as Manual levels beside it
        # (greyed while the range is Manual: they are the Manual levels then).
        show.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        show.setFixedWidth(_words_width("Show levels", T.BUTTON_FS) + 34)
        self.show_levels_btn = show
        use = C.ghost_button("Use as Manual levels", self._use_as_manual,
                             "Make the levels drawn now this layer's Manual levels, to "
                             "edit or keep as they are", height=30, pad_x=10)
        use.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(use, 10)
        use.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        use.setFixedWidth(_words_width("Use as Manual levels", T.BUTTON_FS) + 34)
        self.use_manual_btn = use
        show_row = QHBoxLayout()
        show_row.setContentsMargins(0, 0, 0, 0)
        show_row.setSpacing(8)
        show_row.addWidget(show)
        show_row.addWidget(use)
        show_row.addStretch(1)
        card.body.addLayout(show_row)
        # Another layer's levels (a filled field and contours of it, say): copied in
        # as this layer's Manual levels.
        copy_row = QHBoxLayout()
        copy_row.setContentsMargins(0, 0, 0, 0)        # (lined up with the rows above)
        copy_row.setSpacing(8)
        self.copy_levels_combo = C.combo([], None)
        self.copy_levels_combo.setToolTip("The layer whose levels to copy")
        copy_row.addWidget(self.copy_levels_combo, 1)
        self.copy_levels_btn = C.ToggleChip(
            "Copy levels", False,
            "On: this layer uses that layer's levels, exactly as it draws them, as its "
            "Manual levels, and follows them when they change there. It stays highlighted "
            "while the levels are the same; editing this layer's levels (or a click here) "
            "lets go.", height=30)
        self.copy_levels_btn.clicked.connect(lambda on: self._on_copy_chip(bool(on)))
        # As wide as its words at the buttons' size; the list takes the rest.
        self.copy_levels_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.copy_levels_btn.setFixedWidth(_words_width("Copy levels", T.BUTTON_FS) + 34)
        self.copy_levels_combo.setMinimumWidth(60)
        copy_row.addWidget(self.copy_levels_btn)
        self.copy_levels_box = QWidget()
        self.copy_levels_box.setLayout(copy_row)
        self.copy_levels_row = self._row(card, "Levels of", self.copy_levels_box)
        # Every Nth of its levels, from the kth: lines at every second level of
        # the filled layer under them, say.
        pick = QHBoxLayout()
        pick.setContentsMargins(0, 0, 0, 0)
        pick.setSpacing(8)
        self.copy_every = C.FloatField(1, 1, 50, decimals=0, width=56)
        self.copy_every.setToolTip("Take every Nth of its levels: 1 every level, 2 every "
                                   "second level, 3 every third …")
        self.copy_start = C.FloatField(1, 1, 500, decimals=0, width=56)
        self.copy_start.setToolTip("The first level taken: 1 its first (lowest) level, 3 "
                                   "its third …; then every Nth from there")
        for f in (self.copy_every, self.copy_start):
            f.valueEdited.connect(lambda _v: self._on_copy_pick())
        pick.addWidget(self.copy_every)
        pick.addWidget(C.label("level, starting at level", T.LABEL))
        pick.addWidget(self.copy_start)
        pick.addStretch(1)
        self.copy_pick_box = QWidget()
        self.copy_pick_box.setLayout(pick)
        self.copy_pick_row = self._row(card, "Take every", self.copy_pick_box)
        self.copy_levels_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.copy_levels_note.setVisible(False)
        card.body.addWidget(self.copy_levels_note)
        if 'level_sources' not in self.__dict__:      # (the Plot page's, if set before the cards)
            self.level_sources = None
        self._show_copy_levels(False)
        self.col.addWidget(card)

    # -- copying another layer's levels ------------------------------------------
    def _show_copy_levels(self, on: bool):
        self.copy_levels_row.setVisible(on)
        self.copy_pick_row.setVisible(on)
        if not on:
            self.copy_levels_note.setVisible(False)

    def refresh_level_sources(self):
        """The other layers with levels (filled, gridded, contour), offered in
        "Levels of" (set by the Plot page: level_sources)."""
        if not hasattr(self, "copy_levels_combo"):
            return                          # a layer with no Levels card (vectors)
        get = getattr(self, "level_sources", None)
        sources = get() if callable(get) else []
        combo = self.copy_levels_combo
        link = self.level_link()
        current = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        for name, panel in sources:
            combo.addItem(name, panel)
        # The linked layer (by its uid, whatever it is called now), else the
        # one picked before (by name).
        i = next((k for k, (_n, panel) in enumerate(sources)
                  if link and getattr(getattr(panel, "layer", None), "uid", "") == link), -1)
        if i < 0 and current:
            i = combo.findText(current)
        combo.setCurrentIndex(i if i >= 0 else 0)
        combo.blockSignals(False)
        self._show_copy_levels(bool(sources))
        self._show_link()

    # A link: this layer's Manual levels are another layer's, kept the same.
    # layer.settings["levels_link"] is that layer's uid (its name for good, so
    # renaming or moving it keeps the link; files from before held its name:
    # data_model.link_levels_by_uid); ["levels_link_text"] is the text
    # written for it, so an edit here (anything else) lets go.
    def level_link(self) -> str:
        return str(self.layer.settings.get("levels_link") or "")

    def level_link_name(self) -> str:
        """The name of the layer whose levels this one follows, as it is now."""
        link = self.level_link()
        get = getattr(self, "level_sources", None)
        for name, panel in (get() if callable(get) else []):
            if getattr(getattr(panel, "layer", None), "uid", "") == link:
                return name
        return "another layer"

    def _linked_still(self) -> bool:
        s = self.layer.settings
        return bool(s.get("levels_link")) and s.get("range") == "manual" \
            and (s.get("levels_text") or "") == (s.get("levels_link_text") or "")

    def _show_link(self):
        on = self._linked_still()
        self.copy_levels_btn.set_checked_silent(on)
        if on:
            self.copy_levels_note.setText(f"Following {self.level_link_name()}'s levels: they "
                                          "change here when they change there.")
            self.copy_levels_note.setVisible(True)

    def _on_copy_chip(self, on: bool):
        if on:
            if not self.copy_levels():
                self.copy_levels_btn.set_checked_silent(False)
        else:
            self.unlink_levels()

    def unlink_levels(self):
        """Stop following the other layer (the levels stay as they are)."""
        for key in ("levels_link", "levels_link_text"):
            self.layer.settings.pop(key, None)
        self.copy_levels_btn.set_checked_silent(False)
        self.copy_levels_note.setText("Not following another layer's levels any more; "
                                      "they stay as they are.")
        self.copy_levels_note.setVisible(True)

    @staticmethod
    def _levels_text(levels) -> str:
        return ", ".join(f"{float(v):.10g}" for v in levels)

    def _copy_pick(self):
        """(every, start): which of the other layer's levels are taken (start
        from 1, the first)."""
        s = self.layer.settings
        try:
            every = max(1, int(s.get("levels_link_every") or 1))
            start = max(1, int(s.get("levels_link_start") or 1))
        except (TypeError, ValueError):
            every, start = 1, 1
        return every, start

    @staticmethod
    def picked_levels(levels, every: int = 1, start: int = 1):
        """Every `every`th of `levels`, from the `start`th (1: the first)."""
        return list(levels)[max(0, int(start) - 1)::max(1, int(every))]

    def _on_copy_pick(self):
        """Every N / from level k changed: kept, and the copy made again."""
        self.layer.settings["levels_link_every"] = int(self.copy_every.value())
        self.layer.settings["levels_link_start"] = int(self.copy_start.value())
        if self._linked_still():
            self.copy_levels(link=True)

    def copy_levels(self, source=None, link: bool = True) -> bool:
        """The levels another layer is drawn with, as this layer's Manual levels
        (and, with `link`, kept the same when they change there)."""
        if not hasattr(source, "current_levels"):        # (a button's `checked`)
            source = self.copy_levels_combo.currentData()
        found = source.current_levels() if source is not None else None
        name = getattr(getattr(source, "layer", None), "name", "that layer")
        if not found or found[0] is None or not len(found[0]):
            self.copy_levels_note.setText(f"{name} has no levels to copy yet (no data).")
            self.copy_levels_note.setVisible(True)
            return False
        every, start = self._copy_pick()
        levels = self.picked_levels([float(v) for v in found[0]], every, start)
        if not levels:
            self.copy_levels_note.setText(f"{name} has fewer than {start} levels: nothing "
                                          "to take from there.")
            self.copy_levels_note.setVisible(True)
            return False
        text = self._levels_text(levels)
        values = {"range": "manual", "levels_text": text}
        if self.kind in ("filled", "gridded") and not self._linked_still():
            values["levels_as"] = "edges"
        if link:
            self.layer.settings["levels_link"] = getattr(getattr(source, "layer", None),
                                                         "uid", "") or name
            self.layer.settings["levels_link_text"] = text
            if hasattr(source, "level_link") and source.level_link() == self.layer.uid:
                source.unlink_levels()         # not both ways round: this one wins
        self._set_many(**values)
        which = "" if (every, start) == (1, 1) else \
            f" (every {every}{_nth(every)} from its level {start})"
        self.copy_levels_note.setText(
            f"{len(levels)} levels copied from {name}{which}"
            + (": they follow its levels from now on." if link else
               ": they're this layer's Manual levels now."))
        self.copy_levels_note.setVisible(True)
        self.copy_levels_btn.set_checked_silent(self._linked_still())
        return True

    def sync_level_link(self, panels: Dict[str, Any]) -> bool:
        """Follow the linked layer's levels (`panels`: uid -> panel). True when
        this layer's levels changed."""
        link = self.level_link()
        if not link:
            return False
        if not self._linked_still():
            self.unlink_levels()                 # edited here: let go
            return False
        source = panels.get(link)
        if source is None or source is self:
            return False
        found = source.current_levels()
        if not found or found[0] is None or not len(found[0]):
            return False
        picked = self.picked_levels(found[0], *self._copy_pick())
        if not picked:
            return False
        text = self._levels_text(picked)
        if text == self.layer.settings.get("levels_text"):
            return False
        self.layer.settings["levels_link_text"] = text
        self._set_many(range="manual", levels_text=text)
        self.copy_levels_note.setText(f"Following {source.layer.name}'s levels: updated "
                                      f"({len(picked)} "
                                      "levels).")
        self.copy_levels_note.setVisible(True)
        return True

    def _show_numbers(self):
        """The numbers window for this layer (made once, then kept up to date)."""
        from esdtools.ui import data_summary as ds
        dlg = ds.open_numbers(self, "_numbers_dialog", f"The numbers · {self.layer.name}")
        self._refresh_numbers(force=True)
        return dlg

    def _refresh_numbers(self, force: bool = False):
        dlg = getattr(self, "_numbers_dialog", None)
        if dlg is None or not (force or dlg.isVisible()):
            return
        from esdtools.ui import data_summary as ds
        d = self.data.whole if self.data is not None else None
        if d is None or d.z is None:
            dlg.show_data([], heading="This layer has no data to count yet.")
            return
        found = self.current_levels()
        levels = found[0] if found else None
        colors = None
        if self.kind in ("filled", "gridded"):
            colors = ds.layer_colors(mr.settings_for(self.kind, self.layer.settings), levels)
        heading = (d.label or self.layer.name) + (f"  ·  {d.when}" if d.when else "")
        note = f"After the pre-processing: {d.steps}." if d.steps else ""
        # Latitudes only on a map (a Section's "lat" holds its y axis).
        lat = d.lat if getattr(d, "view", "map") == "map" else None
        from esdtools.core.unit_text import shown
        dlg.show_data([ds.Field(self.layer.name, d.z, lat)], shown(d.units), heading,
                      levels=levels, colors=colors, note=note)

    def current_levels(self):
        """The levels in use (None without data)."""
        if self.data is None or self.data.z is None:
            return None
        import dataclasses
        d = dataclasses.replace(self.data, settings=mr.settings_for(self.kind, self.layer.settings))
        try:
            if self.kind == "contour":
                return mr.contour_levels(d), None
            levels, _ticks, extend = mr.field_levels(d)
            return levels, extend
        except Exception:                      # noqa: BLE001 - a summary only
            return None

    def _levels_summary(self) -> str:
        found = self.current_levels()
        if not found:
            return ""
        levels, extend = found
        if not len(levels):
            return ""
        what = "lines" if self.kind == "contour" else "level edges"
        text = f"Levels used: {len(levels)} {what}, {_fmt(levels[0])} to {_fmt(levels[-1])}"
        if len(levels) > 2:
            steps = np.diff(levels)
            if np.allclose(steps, steps[0], rtol=1e-6):
                text += f", every {_fmt(steps[0])}"
        if extend and extend != "neither":
            text += {"both": "; arrows at both ends", "min": "; arrow below",
                     "max": "; arrow above"}.get(extend, "")
        return text + "."

    def _show_levels(self):
        found = self.current_levels()
        if not found:
            return
        LevelsDialog(self, found[0]).exec()

    def _use_as_manual(self):
        """Use as Manual levels: the levels drawn now, as the Manual levels."""
        found = self.current_levels()
        if not found or len(found[0]) < 2:
            return
        text = ", ".join(_fmt(v) for v in found[0])
        self._set_many(range="manual", levels_text=text, levels_as="edges")

    def _on_level_mode(self, mode: str):
        """Number of levels or Spacing. Spacing with none typed yet starts
        from a tidy step across the range in use, so the levels change at
        once (not only after a spacing is typed and Enter pressed)."""
        if mode == "interval" and not self.s.get("interval"):
            step = self._tidy_step()
            if step:
                self.interval_field.set_value(step)
                self._set_many(level_mode=mode, interval=step)
                return
        self._set("level_mode", mode)

    def _tidy_step(self):
        """About n_levels tidy steps across the range in use (MaxNLocator's)."""
        try:
            from matplotlib.ticker import MaxNLocator
            z = self.data.z if self.data is not None else None
            if z is None:
                return None
            lo, hi = mr.value_range(z, self.s)
            n = max(2, int(self.s.get("n_levels", 12) or 12))
            ticks = MaxNLocator(n).tick_values(lo, hi)
            step = float(ticks[1] - ticks[0]) if len(ticks) > 1 else 0.0
            return float(f"{step:.6g}") if step > 0 else None
        except Exception:                      # noqa: BLE001 - typed by hand then
            return None

    def _on_no_contours(self, on: bool):
        """No contours. With Manual levels: no lines, the typed levels kept
        ("no_contours"). Otherwise: the number of levels 0 (the number before
        kept); off again: that number back (and no lines in Manual either)."""
        n = int(self.s.get("n_levels", 12) or 0)
        if self.s.get("range") == "manual":
            self._set("no_contours", bool(on))
        elif on and n > 0:
            self.layer.settings["n_levels_before"] = n
            self._set("n_levels", 0)
        elif not on:
            before = int(self.layer.settings.get("n_levels_before") or 12)
            self._set_many(n_levels=max(1, before) if n <= 0 else n, no_contours=False)

    def _on_norm_param(self, value: float):
        key = {"power": "norm_gamma", "symlog": "norm_linthresh",
               "twoslope": "norm_center", "midpoint": "norm_center"}.get(
            self.s.get("norm", "linear"))
        if key == "norm_gamma":
            value = max(0.05, float(value))
        elif key == "norm_linthresh":
            value = abs(float(value)) or None
        if key:
            self._set(key, value)

    def _on_range(self, mode: str):
        if mode == "manual" and not (self.s.get("levels_text") or "").strip():
            # Start the box from the levels in use, so there is something to edit.
            text = ""
            if self.data is not None and self.data.z is not None:
                levels, _ticks = mr.levels_and_ticks(self.data.z, self.s)
                text = ", ".join(_fmt(v) for v in levels)
            self._set_many(range="manual", levels_text=text)
            self.levels_edit.setFocus()
            return
        self._set("range", mode)

    def _commit_levels(self):
        text = self.levels_edit.text().strip()
        if text == (self.s.get("levels_text") or ""):
            return
        levels, error = mr.parse_levels(text)
        if error:
            self._show_levels_note(error, error=True)
            return
        self._set("levels_text", text)

    def _show_levels_note(self, text: str, error: bool = False):
        T = self.T
        self.levels_note.setText(text)
        self.levels_note.setStyleSheet(f"color: {T.DANGER if error else T.MUTED}; "
                                       f"font-size: {T.UI_SMALL_FS}px;")
        self.levels_note.setVisible(bool(text))

    def _sync_range(self, s: Dict[str, Any]):
        self._refresh_numbers()                # the numbers window follows the levels
        if hasattr(self, "copy_levels_btn"):
            if self.level_link() and not self._linked_still():
                self.unlink_levels()           # this layer's levels edited: let go
            self.copy_levels_btn.set_checked_silent(self._linked_still())
            every, start = self._copy_pick()
            self.copy_every.set_value(every)
            self.copy_start.set_value(start)
        none = bool(s.get("no_contours")) or (
            s.get("range") != "manual" and int(s.get("n_levels", 12) or 0) <= 0)
        for chip in (getattr(self, "no_contours_btn", None),
                     getattr(self, "no_contours_manual_btn", None)):
            if chip is not None:
                chip.set_checked_silent(none)
        summary = self._levels_summary()
        self.levels_used.setText(summary)
        self.levels_used.setVisible(bool(summary))
        mode = s.get("range", "auto")
        self.range_seg.set_value(mode)
        sym, manual = mode == "symmetric", mode == "manual"

        self.sym_row.setVisible(sym)
        self.tails_row.setVisible(mode in ("auto", "symmetric") and
                                  not (sym and s.get("sym_mode") == "value"))
        try:
            tails = float(s.get("tails") or 0.0)
        except (TypeError, ValueError):
            tails = 0.0
        self.tails_seg.set_value(min(TAIL_CHOICES, key=lambda c: abs(c[1] - tails))[1])
        i = self.sym_combo.findData(s.get("sym_mode", "absmax"))
        self.sym_combo.setCurrentIndex(max(0, i))
        by_value = s.get("sym_mode") == "value"
        self.sym_pm.setVisible(by_value)
        self.sym_value.setVisible(by_value)
        if s.get("sym_value"):
            self.sym_value.set_value(float(s["sym_value"]))
        note = ""
        if sym and self.data is not None and self.data.z is not None:
            lo, hi = mr.value_range(self.data.z, s)
            note = f"The colorbar runs from {_fmt(lo)} to {_fmt(hi)}."
            if not by_value:
                self.sym_value.set_value(hi)
        self.sym_note.setText(note)
        self.sym_note.setVisible(bool(note))

        self.levels_edit_row.setVisible(manual)
        if not self.levels_edit.hasFocus():
            self.levels_edit.setText(s.get("levels_text", ""))
        if self.edges_seg is not None:
            self.edges_seg.setVisible(manual)
            self.edges_seg.set_value(s.get("levels_as", "edges"))
        if manual:
            levels, error = mr.parse_levels(s.get("levels_text", ""))
            if error:
                self._show_levels_note(error, error=True)
            elif not levels:
                self._show_levels_note("Type the levels, then press Enter.")
            else:
                what = "colors" if s.get("levels_as") == "centers" else "levels"
                self._show_levels_note(f"{len(levels)} {what}: {_fmt(levels[0])} to "
                                       f"{_fmt(levels[-1])}.")
        else:
            self._show_levels_note("")

        if self.norm_combo is not None:
            kind = s.get("norm", "linear")
            i = self.norm_combo.findData(kind)
            self.norm_combo.setCurrentIndex(max(0, i))
            param = {"power": ("Gamma γ", "norm_gamma", 0.5),
                     "symlog": ("Linear ±", "norm_linthresh", 0),
                     "twoslope": ("Center", "norm_center", 0.0),
                     "midpoint": ("Center", "norm_center", 0.0)}.get(kind)
            self.norm_at_label.setVisible(kind == "midpoint")
            at = s.get("norm_at")
            self.norm_at.set_value(float(0.5 if at is None else at))
            self.norm_param_row.setVisible(param is not None)
            self.norm_param_label.setVisible(param is not None)
            self.norm_param.setVisible(param is not None)
            if param is not None:
                self.norm_param_label.setText(param[0])
                if kind == "symlog" and not s.get("norm_linthresh"):
                    # As make_norm picks it: 1% of the largest level.
                    found = self.current_levels()
                    auto = None
                    if found and len(found[0]):
                        lv = found[0]
                        auto = max(abs(float(lv[0])), abs(float(lv[-1]))) / 100.0 or 1.0
                    self.norm_param.set_auto(auto)
                else:
                    self.norm_param.set_value(float(s.get(param[1]) or param[2]))
            self.norm_note.setText(NORM_NOTES.get(kind, ""))
            self.norm_note.setVisible(kind != "linear")

        interval = s.get("level_mode") == "interval"
        if hasattr(self, "use_manual_btn"):
            self.use_manual_btn.setEnabled(not manual)
        self.mode_seg.setVisible(not manual)
        self.mode_seg.set_value(s.get("level_mode", "count"))
        self.count_field.setVisible(not manual and not interval)
        self.count_field.set_value(float(s.get("n_levels", 12)))
        self.interval_row.setVisible(not manual and interval)
        if s.get("interval"):
            self.interval_field.set_value(float(s["interval"]))
        note = ""
        if (not manual and interval and self.data is not None and self.data.z is not None
                and mr.spacing_set_aside(self.data.z, s)):
            note = ("This spacing doesn't fit the data's values now (did the units "
                    "change?), so automatic levels are used. Type a new spacing to use it.")
        self.interval_note.setText(note)
        self.interval_note.setVisible(bool(note))
        if self.style_seg_cb is not None:
            self.style_seg_cb.set_value(s.get("cbar_style", "discrete"))
        if self.extend_combo is not None:
            # (An older "Automatic" shows as, and now is, arrows at both ends.)
            i = self.extend_combo.findData(s.get("extend", "both"))
            i = i if i >= 0 else self.extend_combo.findData("both")
            self.extend_combo.setCurrentIndex(max(0, i))
            for key, sw in getattr(self, "end_swatches", {}).items():
                sw.set_color(s.get(key) or "none")
                sw.setEnabled(s.get("extend", "both") != "neither" and not s.get("one_color"))


class LevelsDialog(QDialog):
    """Every level a layer uses: to read, copy, or make the Manual levels."""

    def showEvent(self, event):
        # Enter in a field only commits it (see controls.enter_stays_in_fields).
        self.panel.C.enter_stays_in_fields(self)
        super().showEvent(event)

    def __init__(self, panel: "LayerPanel", levels):
        super().__init__(panel)
        from PySide6.QtGui import QGuiApplication

        C, T = panel.C, panel.T
        self.panel = panel
        self.setWindowTitle(f"Levels · {panel.layer.name}")
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(420)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        self.text = ", ".join(_fmt(v) for v in levels)
        col.addWidget(C.label(f"{len(levels)} levels, as the layer is drawn now (edit them "
                              "here if you like):", T.LABEL, wrap=True))
        box = self.box = QPlainTextEdit(self.text)
        # Black on white, so the numbers stand out whatever the theme.
        box.setStyleSheet(
            "QPlainTextEdit { background: #ffffff; color: #000000; "
            "border: 1px solid #9aa4b2; border-radius: 6px; padding: 6px; "
            f"font-size: {T.UI_FS}px; selection-background-color: #bcd4f6; "
            "selection-color: #000000; }")
        box.setFixedHeight(120)
        col.addWidget(box)
        col.addWidget(C.label("“Use as Manual levels” sends the list as it is here (edited "
                              "or not) to the Manual levels.", T.LABEL_SMALL, wrap=True))
        self.note = C.label("", f"color: {T.DANGER}; font-size: {T.UI_SMALL_FS}px;", wrap=True)
        self.note.setVisible(False)
        col.addWidget(self.note)
        row = QHBoxLayout()
        row.addWidget(C.ghost_button("Copy", lambda: QGuiApplication.clipboard().setText(
            self._typed()), "Copy the list to the clipboard", height=30, pad_x=12))
        row.addWidget(C.ghost_button("Use as Manual levels", self._use, height=30, pad_x=12))
        row.addStretch(1)
        row.addWidget(C.primary_button("Done", self.accept))
        col.addLayout(row)

    def _typed(self) -> str:
        return " ".join(self.box.toPlainText().split())

    def _use(self):
        """The list as it is here (edited or not) as the Manual levels."""
        text = self._typed()
        levels, error = mr.parse_levels(text)
        if error or not len(levels):
            self.note.setText(error or "Type at least one level.")
            self.note.setVisible(True)
            return
        self.panel._set_many(range="manual", levels_text=text, levels_as="edges")
        self.accept()
