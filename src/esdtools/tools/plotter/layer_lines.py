"""
layer_lines.py

Lines: a contour layer's line color, width, pattern and labels, its
highlighted lines (values of your own drawn their own way: the zero line,
say), and a line plot's (a Section or Hovmoller reduced to one dimension).

A mixin of LayerPanel (layer_panel.py): it builds its controls into the
panel and reads and writes the layer's settings through the panel's self.s,
_set and small builders (_row, _edit, _swatch, _pick ...).
"""
from __future__ import annotations

from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from esdtools.ui import studio as studio_ui
from esdtools.tools.plotter.layer_common import LINE_PATTERNS


class LinesPart:
    """The line cards of a contour layer's or a line plot's tab. A mixin of LayerPanel."""

    # ======================================================================
    # Contour lines
    # ======================================================================
    def _build_lines(self):
        C = self.C
        card = C.Card("Lines")
        # Color and width on one line.
        line = QHBoxLayout()
        line.setSpacing(8)
        self.color_swatch = self._swatch()
        self.color_swatch.clicked.connect(lambda: self._pick("color", "Line color"))
        line.addWidget(self.color_swatch, 1)
        line.addWidget(C.label("Width", self.T.LABEL))
        self.width_field = C.FloatField(0.8, 0.1, 6.0, decimals=1, suffix=" pt", width=80)
        self.width_field.valueEdited.connect(lambda v: self._set("linewidth", round(v, 2)))
        line.addWidget(self.width_field)
        self._row(card, "Color", line)
        self._build_line_cvd(card)
        self.pattern_combo = C.combo(LINE_PATTERNS, "-")
        self.pattern_combo.currentIndexChanged.connect(
            lambda _i: self._set("linestyle", self.pattern_combo.currentData()))
        # The pattern and "dashed below zero" share a row: the chip is as wide
        # as its words, the dropdown takes the rest.
        pat = QHBoxLayout()
        pat.setSpacing(8)
        self.pattern_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.pattern_combo.setMinimumWidth(0)
        pat.addWidget(self.pattern_combo, 1)
        self.neg_chip = C.ToggleChip("Dashed < 0", True,
                                     "Draw negative levels dashed, the usual convention "
                                     "for anomalies", height=self.T.UI_CTRL_H)
        self.neg_chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        # (Roomy, so the row is balanced: about half of it.)
        self.neg_chip.setFixedWidth(self._text_width("Dashed < 0", self.T.BUTTON_FS) + 56)
        self.neg_chip.toggled.connect(lambda on: self._set("negative_dashed", bool(on)))
        pat.addWidget(self.neg_chip)
        self._row(card, "Pattern", pat)
        self._build_opacity(card)              # the lines' opacity, with the lines
        self.col.addWidget(card)
        self._build_highlight()

        T = self.T
        card = C.Card("Labels")
        # Top row: Label the lines and Break line under labels, sharing it.
        line = QHBoxLayout()
        line.setSpacing(8)
        self.labels_chip = C.ToggleChip("Label the lines", False, height=30)
        self.labels_chip.toggled.connect(lambda on: self._set("labels", bool(on)))
        self.label_inline = C.ToggleChip("Break line under labels", True,
                                         "Cut a gap in the line where its label sits, so "
                                         "the label is easy to read", height=30)
        self.label_inline.toggled.connect(lambda on: self._set("label_inline", bool(on)))
        for chip in (self.labels_chip, self.label_inline):
            chip.setMinimumWidth(0)            # (the row is shared, never wider than the tab)
            line.addWidget(chip, 1)
        card.body.addLayout(line)
        # Next row: the color, the size, Bold and Italic.
        look = QHBoxLayout()
        look.setSpacing(8)
        self.label_color = self._swatch()
        self.label_color.setToolTip("The labels' color. The dashed square means each "
                                    "label takes its line's color, the default.")
        self.label_color.clicked.connect(self._pick_label_color)
        self.label_color.setMinimumWidth(36)
        look.addWidget(self.label_color, 1)
        self.label_size = C.FloatField(7.0, 3.0, 48.0, decimals=1, suffix=" pt", width=80)
        self.label_size.setToolTip("Label size")
        self.label_size.valueEdited.connect(lambda v: self._set("label_size", float(v)))
        look.addWidget(self.label_size)
        from esdtools.tools.map_workspace.map_panel import bold_italic
        self.label_style_chips = bold_italic(
            C, lambda k, v: self._set(f"label_{k}", v), "labels")
        for chip, words in zip(self.label_style_chips, ("Bold", "Italic"), strict=True):
            # Wide enough for its word at the buttons' own size (never shrunk).
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            chip.setFixedWidth(self._text_width(words, T.BUTTON_FS) + 26)
            look.addWidget(chip)
        card.body.addLayout(look)
        self.label_rows = [self.label_color, self.label_size, self.label_inline,
                           self.label_style_chips[0], self.label_style_chips[1]]
        # Behind each label (as the Map tab's gridline labels): nothing, a
        # halo round the letters or a box; its color and how solid it is.
        self.label_bg_seg = C.Segmented([("None", "none"), ("Halo", "halo"), ("Box", "box")],
                                        "none", height=30, equal=True,
                                        tips=["Nothing behind the labels",
                                              "An outline of a color round the letters",
                                              "A box of a color behind each label"])
        self.label_bg_seg.changed.connect(lambda v: self._set("label_bg", v))
        self.label_bg_color = self._swatch()
        self.label_bg_color.setToolTip("The halo's or box's color")
        self.label_bg_color.clicked.connect(self._pick_label_bg_color)
        self.label_bg_color.setMinimumWidth(36)
        self.label_bg_alpha = C.FloatField(0.85, 0.0, 1.0, decimals=2, width=64)
        self.label_bg_alpha.setToolTip("How solid the halo or box is, 0 to 1")
        self.label_bg_alpha.valueEdited.connect(lambda v: self._set("label_bg_alpha", float(v)))
        from PySide6.QtWidgets import QGridLayout
        self.label_bg_row = QWidget()
        bg = QGridLayout(self.label_bg_row)
        bg.setContentsMargins(0, 0, 0, 0)
        bg.setHorizontalSpacing(8)
        bg.setVerticalSpacing(3)
        for c, (name, w, share) in enumerate((("Background", self.label_bg_seg, 3),
                                              ("Color", self.label_bg_color, 1),
                                              ("Opacity", self.label_bg_alpha, 0))):
            bg.addWidget(C.label(name, T.LABEL), 0, c)
            bg.addWidget(w, 1, c)
            bg.setColumnStretch(c, share)
        card.body.addWidget(self.label_bg_row)
        self.label_rows.append(self.label_bg_row)
        self.label_decimals = C.combo([("Auto", -1)] + [(str(n), n) for n in range(0, 7)], -1)
        self.label_decimals.setToolTip("Decimal places in the labels. Auto writes each value "
                                       "as briefly as it allows (2, 2.5, 0.125).")
        self.label_decimals.currentIndexChanged.connect(self._on_label_decimals)
        self.label_every = C.FloatField(1, 1, 20, decimals=0, width=64)
        self.label_every.setToolTip("Label every level (1), every other level (2), ...")
        self.label_every.valueEdited.connect(lambda v: self._set("label_every", int(v)))
        numl = QHBoxLayout()
        numl.setSpacing(8)
        numl.addWidget(self.label_decimals, 1)
        numl.addWidget(C.label("every", T.LABEL_SMALL))
        numl.addWidget(self.label_every)
        numl.addWidget(C.label("level", T.LABEL_SMALL))
        self.label_rows.append(self._row(card, "Decimals", numl))
        # Which lines: only those at values of your own (empty: as above).
        self.label_values = self._edit("All of them (or: 0, 10, 20)")
        self.label_values.setToolTip("Label only the lines at these values (the nearest "
                                     "level to each), e.g. 0, 10, 20. Empty: every line, "
                                     "or every n-th as Decimals' “every” says.")
        self.label_values.editingFinished.connect(self._on_label_values)
        self.label_rows.append(self._row(card, "Lines", self.label_values))
        # The labels' angle: along their line, or all at one angle.
        # (Short words, so the row is never wider than the tab.)
        self.label_angle_seg = C.Segmented([("Along", "line"), ("Fixed", "fixed")],
                                           "line", height=30, equal=True,
                                           tips=["Each label turned to follow its line",
                                                 "Every label at the angle in the box"])
        self.label_angle_seg.changed.connect(self._on_label_angle_mode)
        self.label_angle = C.FloatField(0.0, -180.0, 180.0, decimals=0, suffix="°", width=64)
        self.label_angle.setToolTip("The labels' angle, counter-clockwise from level")
        self.label_angle.valueEdited.connect(lambda v: self._set("label_angle", float(v)))
        ang = QHBoxLayout()
        ang.setSpacing(8)
        ang.addWidget(self.label_angle_seg, 1)
        ang.addWidget(self.label_angle)
        self.label_rows.append(self._row(card, "Angle", ang))
        # Where: matplotlib's places, or by hand (one at each click on the
        # map, listed; matplotlib's own hidden unless kept).
        self.label_where_seg = C.Segmented(
            [("Automatic", "auto"), ("By hand", "hand")], "auto", height=30, equal=True,
            tips=["Where matplotlib puts them, along each line",
                  "Where you click on the map (listed below); matplotlib's own are "
                  "left out unless kept"])
        self.label_where_seg.changed.connect(self._on_label_where)
        self.label_rows.append(self._row(card, "Where", self.label_where_seg))
        # By hand: as the Map tab's gridline labels placed by hand
        # (grid_label_settings.GridLabelsBox): the two click modes, a table of
        # the labels (a number typed in moves one), Remove chosen and Remove
        # all in red under it.
        self.hand_box = QWidget()
        hb = QVBoxLayout(self.hand_box)
        hb.setContentsMargins(0, 4, 0, 0)
        hb.setSpacing(8)
        self.label_place_chip = C.ToggleChip(
            "Place on the figure", False,
            "On: click the map or plot where a label goes, on its line (each click adds "
            "one, on the line at the place nearest the click). Esc or a click here stops.",
            height=30)
        self.label_place_chip.toggled.connect(lambda on: self._on_label_place(on, "add"))
        self.label_place_chip.setMinimumWidth(0)
        # Half the row, as each of the buttons under it (across it, it was
        # out of balance with them).
        place_row = QHBoxLayout()
        place_row.setSpacing(8)
        place_row.addWidget(self.label_place_chip, 1)
        place_row.addStretch(1)
        hb.addLayout(place_row)
        # Move labels and Remove labels (as the Map tab's gridline labels'):
        # for Automatic too (its labels first become labels placed by hand,
        # where they are). Under Where, outside the By hand box.
        self.label_move_chip = C.ToggleChip(
            "Move labels", False,
            "On: click a label on the map or plot, then where it goes. Automatic labels "
            "first become labels placed by hand, where they are. Esc or a click here "
            "stops.", height=30)
        self.label_move_chip.toggled.connect(lambda on: self._on_label_place(on, "move"))
        self.label_erase_chip = C.ToggleChip(
            "Remove labels", False,
            "On: click a label on the map or plot to take it away (the one nearest the "
            "click). Automatic labels first become labels placed by hand, where they are. "
            "Esc or a click here stops.", height=30)
        self.label_erase_chip.toggled.connect(lambda on: self._on_label_place(on, "remove"))
        self.label_edit_row = QWidget()
        er = QHBoxLayout(self.label_edit_row)
        er.setContentsMargins(0, 0, 0, 0)
        er.setSpacing(8)
        for chip in (self.label_move_chip, self.label_erase_chip):
            chip.setMinimumWidth(0)
            er.addWidget(chip, 1)
        self.label_keep_chip = C.ToggleChip(
            "Keep automatic too", False,
            "On: matplotlib's own labels stay as well as those placed by hand", height=30)
        self.label_keep_chip.toggled.connect(lambda on: self._set("label_auto", bool(on)))
        self.label_from_auto_btn = C.ghost_button(
            "Start from automatic", self._label_spots_from_auto,
            "Put a label where matplotlib puts each one (near, on a projected map), to "
            "keep, move or remove one by one", height=30, pad_x=8)
        two = QHBoxLayout()
        two.setSpacing(8)
        for w in (self.label_keep_chip, self.label_from_auto_btn):
            w.setMinimumWidth(0)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            two.addWidget(w, 1)
        hb.addLayout(two)
        from PySide6.QtWidgets import (QAbstractItemView, QHeaderView, QTableWidget)
        table = self.label_table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels(["#", "Lon", "Lat"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        table.setColumnWidth(0, 36)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(28)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.setMinimumHeight(120)
        table.setToolTip("Each row a label placed by hand, where it is. Type a number to "
                         "move one. Shift or Ctrl/⌘ chooses several.")
        table.setStyleSheet(
            f"QTableWidget {{ background: {T.FIELD}; color: {T.TEXT}; border: 1px solid "
            f"{T.BORDER}; border-radius: 8px; gridline-color: {T.BORDER_OFF}; "
            f"font-size: {T.UI_SMALL_FS + 1}px; }}"
            f"QTableWidget::item:selected {{ background: {T.BORDER}; color: {T.TEXT}; }}"
            f"QHeaderView::section {{ background: {T.CARD}; color: {T.MUTED}; border: none; "
            f"border-bottom: 1px solid {T.BORDER}; padding: 4px; "
            f"font-size: {T.UI_SMALL_FS}px; }}"
            f"QTableWidget QLineEdit {{ background: {T.FIELD}; color: {T.TEXT}; "
            f"border: 1px solid {T.ACCENT}; }}")
        table.cellChanged.connect(self._on_label_cell)
        table.itemSelectionChanged.connect(self._enable_label_list)
        hb.addWidget(table)
        self._label_filling = False
        self.label_empty = C.label("None yet: switch on Place on the figure and click where "
                                   "one goes, or Start from automatic.", T.LABEL_SMALL,
                                   wrap=True)
        hb.addWidget(self.label_empty)
        self.label_remove_btn = C.ghost_button(
            "Remove chosen", self._remove_label_spot,
            "Take the chosen labels away (Shift or Ctrl/⌘ in the list chooses several)",
            height=30)
        self.label_clear_btn = C.ghost_button(
            "Remove all", self._clear_label_spots,
            "Take every label placed by hand away", height=30)
        two = QHBoxLayout()
        two.setSpacing(8)
        for btn in (self.label_remove_btn, self.label_clear_btn):
            C.danger_style(btn)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setMinimumWidth(0)
            two.addWidget(btn, 1)
        hb.addLayout(two)
        card.body.addWidget(self.hand_box)
        self.label_rows.append(self.hand_box)
        card.body.addWidget(self.label_edit_row)
        self.label_rows.append(self.label_edit_row)
        self._label_click = "add"
        self._move_from = None
        self.col.addWidget(card)

    # -- contour labels: which lines, their angle, placed by hand -----------------
    def _on_label_values(self):
        from esdtools.render import map_render as _mr
        text = self.label_values.text().strip()
        if not text:
            self._set("label_values", [])
            return
        levels, error = _mr.parse_levels(text)
        if error:
            self.label_values.setToolTip(f"{error}")
            return
        self._set("label_values", [float(v) for v in levels])

    def _on_label_angle_mode(self, mode: str):
        self._set("label_angle", None if mode == "line" else float(self.label_angle.value()))

    def _on_label_where(self, where: str):
        if where == "hand":
            self._set_many(label_where="hand", labels=True)
        else:
            if any(c.isChecked() for c in self._label_chips().values()):
                self.labelPlaceRequested.emit(False)
            self._set("label_where", "auto")

    def _label_chips(self):
        return {"add": self.label_place_chip, "move": self.label_move_chip,
                "remove": self.label_erase_chip}

    def _on_label_place(self, on: bool, mode: str = "add"):
        """Place on the figure ("add"), Move labels ("move": a click picks a
        label, the next puts it there) or Remove labels ("remove"): the
        map's (plot's) clicks come to label_click while one is on. Move and
        Remove on Automatic labels: they become labels placed by hand first."""
        self._label_click = mode
        self._move_from = None
        for m, chip in self._label_chips().items():
            if m != mode:
                chip.set_checked_silent(False)
        if on and mode in ("move", "remove") and not self._spots() and \
                (self.s.get("label_where") or "auto") != "hand":
            self._label_spots_from_auto()
        self.labelPlaceRequested.emit(bool(on))

    def set_label_placing(self, on: bool):
        """The Plot page says whether clicks place labels now (Esc stops it)."""
        mode = getattr(self, "_label_click", "add")
        for m, chip in self._label_chips().items():
            chip.set_checked_silent(bool(on) and mode == m)
        if not on:
            self._move_from = None

    def _spots(self):
        return [list(p) for p in (self.s.get("label_spots") or [])]

    def _on_map(self) -> bool:
        """Whether this layer is drawn on a map (else a Section, Hovmöller:
        the labels' places are the plot's own x and y)."""
        return getattr(getattr(self, "data", None), "view", "map") == "map"

    def add_label_spot(self, lon: float, lat: float):
        """A click on the map (or plot) while placing: one more label at
        (lon, lat) (a Section's x, y), or (Remove by clicking) the one
        nearest it taken away."""
        spots = self._spots()
        mode = getattr(self, "_label_click", "add")
        if mode == "remove":
            if not spots:
                return
            del spots[self._nearest_spot(spots, lon, lat)]
            self._set("label_spots", spots)
            return
        if mode == "move":
            if not spots:
                return
            pick = self.__dict__.get("_move_from")
            if pick is None or not 0 <= pick < len(spots):
                # The first click: the label nearest it, chosen in the list.
                self._move_from = self._nearest_spot(spots, lon, lat)
                try:
                    self.label_table.setCurrentCell(self._move_from, 1)
                except Exception:              # noqa: BLE001
                    pass
                return
            # The next: it goes there.
            spots[pick] = [round(float(lon), 4), round(float(lat), 4)]
            self._move_from = None
            self._set_many(label_spots=spots, labels=True, label_where="hand")
            return
        spots.append([round(float(lon), 4), round(float(lat), 4)])
        self._set_many(label_spots=spots, labels=True, label_where="hand")

    label_click = add_label_spot

    def _nearest_spot(self, spots, lon: float, lat: float) -> int:
        """The index of the label placed by hand nearest (lon, lat): on a map
        by distance on the globe (roughly), on a plot as on the screen, each
        axis by its own extent."""
        import math
        if self._on_map():
            coslat = math.cos(math.radians(float(lat)))

            def far(p):
                dlon = (p[0] - float(lon) + 180.0) % 360.0 - 180.0
                return (dlon * coslat) ** 2 + (p[1] - float(lat)) ** 2
        else:
            sx, sy = self._plot_spans()

            def far(p):
                return ((p[0] - float(lon)) / sx) ** 2 + ((p[1] - float(lat)) / sy) ** 2
        return min(range(len(spots)), key=lambda k: far(spots[k]))

    def _plot_spans(self):
        """How far each of a plot's axes reaches (for the nearest label)."""
        import numpy as np
        out = []
        for name in ("lon", "lat"):
            try:
                v = np.asarray(getattr(self.data, name), dtype=float)
                v = v[np.isfinite(v)]
                span = float(v.max() - v.min()) if v.size else 1.0
            except Exception:                  # noqa: BLE001 - (no data: even)
                span = 1.0
            out.append(span if span > 0 else 1.0)
        return tuple(out)

    def _chosen_label_rows(self):
        rows = sorted({i.row() for i in self.label_table.selectedIndexes()})
        if not rows and self.label_table.currentRow() >= 0:
            rows = [self.label_table.currentRow()]
        return [r for r in rows if 0 <= r < len(self._spots())]

    def _remove_label_spot(self):
        rows = self._chosen_label_rows()
        spots = self._spots()
        if not rows:
            return
        keep = [p for k, p in enumerate(spots) if k not in rows]
        self._set("label_spots", keep)
        if keep:
            self.label_table.setCurrentCell(min(rows[0], len(keep) - 1), 1)

    def _clear_label_spots(self):
        self._set("label_spots", [])

    def _on_label_cell(self, row: int, col: int):
        """A number typed in the table: that label moved there."""
        if self._label_filling or col not in (1, 2):
            return
        spots = self._spots()
        if not 0 <= row < len(spots):
            return
        item = self.label_table.item(row, col)
        value = _coordinate(item.text() if item is not None else "", col, self._on_map())
        if value is None:
            self._show_label_spots(spots, force=True)
            return
        spots[row][col - 1] = round(value, 4)
        self._set("label_spots", spots)

    def _label_spots_from_auto(self):
        """Start from automatic: a label by hand where matplotlib puts each."""
        from esdtools.render.fields import auto_label_spots
        try:
            spots = auto_label_spots(self.data) if self.data is not None else []
        except Exception:                      # noqa: BLE001 - nothing to start from
            spots = []
        if not spots:
            return
        self._set_many(label_spots=spots, labels=True, label_where="hand", label_auto=False)

    def _enable_label_list(self):
        n = len(self._spots())
        self.label_remove_btn.setEnabled(bool(n) and bool(self._chosen_label_rows()))
        self.label_clear_btn.setEnabled(n > 0)

    def _label_heads(self):
        """The table's column names: Lon, Lat on a map; the plot's axes."""
        if self._on_map():
            return ["#", "Lon", "Lat"]
        heads = []
        for name, word in (("xaxis", "Horizontal"), ("yaxis", "Vertical")):
            axis = getattr(self.data, name, None)
            dim = getattr(axis, "dim", "") if axis is not None else ""
            heads.append(str(dim) if dim else word)
        return ["#"] + heads

    def _show_label_spots(self, spots, force: bool = False):
        from PySide6.QtWidgets import QTableWidgetItem
        on_map = self._on_map()
        heads = self._label_heads()
        rows = [[str(k + 1)] + _spot_words(p, on_map) for k, p in enumerate(spots)]
        table = self.label_table
        shown = [[(table.item(r, c).text() if table.item(r, c) is not None else "")
                  for c in range(3)] for r in range(table.rowCount())]
        if force or shown != rows or getattr(self, "_label_heads_shown", None) != heads:
            from PySide6.QtCore import Qt
            self._label_filling = True
            try:
                keep = table.currentRow()
                table.setHorizontalHeaderLabels(heads)
                self._label_heads_shown = heads
                table.setRowCount(len(rows))
                for r, words in enumerate(rows):
                    for c, text in enumerate(words):
                        item = QTableWidgetItem(text)
                        if c == 0:
                            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                        table.setItem(r, c, item)
                if 0 <= keep < len(rows):
                    table.setCurrentCell(keep, 1)
            finally:
                self._label_filling = False
        self.label_empty.setVisible(not spots)
        self._enable_label_list()

    def _build_highlight(self):
        """Highlight: lines at values of your own (the zero line, say), each
        in its own color, width and pattern, labelled or not, over the
        layer's others (highlight_lines.py; as the Map tab's Marked lines)."""
        C, T = self.C, self.T
        card = C.Card("Highlight")
        card.body.addWidget(C.label("Lines at values of your own, each drawn its own way "
                                    "over the others (e.g. the zero line, thick and black).",
                                    T.LABEL_SMALL, wrap=True))
        from esdtools.tools.plotter.highlight_lines import HighlightEditor
        self.hl_editor = HighlightEditor()
        self.hl_editor.linesChanged.connect(self._on_hl_lines)
        card.body.addWidget(self.hl_editor)
        self.col.addWidget(card)

    def _on_hl_lines(self, lines):
        """The highlighted lines changed: kept as "hl_lines" (and their values
        as "hl_values", as before each line had its own style)."""
        self._set_many(hl_lines=list(lines), hl_values=[o["value"] for o in lines])

    def _text_width(self, text: str, px: int) -> int:
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont()
        font.setPixelSize(px)
        font.setBold(True)
        try:
            return int(QFontMetrics(font).horizontalAdvance(text))
        except Exception:                      # noqa: BLE001
            return len(text) * px // 2 + 8

    def _pick_label_color(self):
        color = studio_ui.pick_color(self.s.get("label_color") or self.s.get("color")
                                     or "#1B2638", "Contour label color", self,
                                     allow_auto=True)
        if color is None:
            return
        self._set("label_color", color if color.startswith("#") or color == "none" else None)

    def _pick_label_bg_color(self):
        color = studio_ui.pick_color(self.s.get("label_bg_color") or "#FFFFFF",
                                     "Behind the contour labels", self)
        if color is None or not color.startswith("#"):
            return
        self._set("label_bg_color", color)

    def _on_label_decimals(self, _i):
        v = self.label_decimals.currentData()
        self._set("label_decimals", None if v is None or int(v) < 0 else int(v))

    # ======================================================================
    # A line (a Section or Hovmöller reduced to one dimension)
    # ======================================================================
    def _build_line(self):
        """A layer with one dimension (Load Data's Line plot or Markers, or a
        Section / Hovmöller with one axis): a line, markers, or both; the
        line's color, pattern and width; the markers' shape, size, fill and
        edge."""
        C, T = self.C, self.T
        card = C.Card("Line and markers")
        self.series_seg = C.Segmented([("Line", "line"), ("Markers", "markers"),
                                       ("Both", "both")], "line", height=30, equal=True,
                                      tips=["A line through the values",
                                            "A marker at each value, no line",
                                            "A line, with a marker at each value"])
        self.series_seg.changed.connect(self._on_series)
        self._row(card, "Show", self.series_seg)
        # The color as wide as the dropdowns under it; the width a slider with
        # its box, as Opacity's.
        self.line_swatch = self._swatch()
        self.line_swatch.setToolTip("The line's color (and the markers', unless their "
                                    "fill is set)")
        self.line_swatch.clicked.connect(lambda: self._pick("color", "Line color"))
        self._row(card, "Color", self.line_swatch)
        self.line_pattern = C.combo(LINE_PATTERNS, "-")
        self.line_pattern.currentIndexChanged.connect(
            lambda _i: self._set("linestyle", self.line_pattern.currentData()))
        self.line_rows = [self._row(card, "Pattern", self.line_pattern)]
        self.line_width = C.SliderField("Width", 1.6, 0.1, 8.0, decimals=1, suffix=" pt",
                                        tip="How thick the line is")
        self.line_width.committed.connect(lambda v: self._set("linewidth", round(float(v), 2)))
        card.body.addWidget(self.line_width)
        self.line_rows.append(self.line_width)
        # -- markers
        self.line_marker = C.combo([("Circles", "o"), ("Dots", "."), ("Squares", "s"),
                                    ("Diamonds", "D"), ("Triangles", "^"), ("Crosses", "x"),
                                    ("Plus signs", "+"), ("Stars", "*")], "o")
        self.line_marker.currentIndexChanged.connect(
            lambda _i: self._set_many(marker=self.line_marker.currentData(),
                                      marker_shape=self.line_marker.currentData()))
        self.marker_rows = [self._row(card, "Marker", self.line_marker)]
        self.marker_size = C.SliderField("Size", 5.0, 1.0, 24.0, decimals=1, suffix=" pt",
                                         tip="How big each marker is")
        self.marker_size.committed.connect(lambda v: self._set("markersize",
                                                               round(float(v), 1)))
        card.body.addWidget(self.marker_size)
        self.marker_rows.append(self.marker_size)
        self.marker_fill = self._swatch()
        self.marker_fill.setToolTip("The markers' fill (Automatic: the line's color)")
        self.marker_fill.clicked.connect(
            lambda: self._pick("marker_color", "Marker fill", allow_none=True, allow_auto=True))
        self.marker_edge = self._swatch()
        self.marker_edge.setToolTip("An edge round each marker (none: no edge)")
        self.marker_edge.clicked.connect(
            lambda: self._pick("marker_edge", "Marker edge", allow_none=True))
        self.marker_edge_width = C.FloatField(0.8, 0.0, 6.0, decimals=1, suffix=" pt",
                                              width=72)
        self.marker_edge_width.setToolTip("How thick the markers' edge is")
        self.marker_edge_width.valueEdited.connect(
            lambda v: self._set("marker_edge_width", round(float(v), 2)))
        colors = QWidget()
        line = QHBoxLayout(colors)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        for text, w in (("Fill", self.marker_fill), ("Edge", self.marker_edge),
                        ("", self.marker_edge_width)):
            if text:
                line.addWidget(C.label(text, T.LABEL_SMALL))
            line.addWidget(w, 1 if text else 0)
        self.marker_rows.append(self._row(card, "Colors", colors))
        self.line_values = C.combo([("Automatic", "auto"), ("Up the vertical axis", "y"),
                                    ("Along the horizontal axis", "x")], "auto")
        self.line_values.setToolTip("Automatic: along the horizontal axis, except for a "
                                    "profile (a line along depth, pressure or height), whose "
                                    "values go along the horizontal axis with the levels up "
                                    "the vertical one")
        self.line_values.currentIndexChanged.connect(
            lambda _i: self._set("values_on", self.line_values.currentData()))
        self._row(card, "Values", self.line_values)
        self._build_opacity(card)
        card.body.addWidget(C.label("Several line layers share the axes, with a legend.",
                                    T.LABEL_SMALL, wrap=True))
        self.col.addWidget(card)

    # -- error bars: another variable of the file (render/section_render._draw_error) --
    #: How the error is given, and how it is drawn.
    ERR_FROM = [("None", "none"), ("± error", "pm"), ("Low, high", "bounds")]
    ERR_STYLES = [("Band", "band"), ("Bars", "bars"), ("Both", "both")]

    def _build_error(self):
        """Error bars: from another variable of the file (the same dimensions):
        ± its values, or its low and high values; drawn as a shaded band,
        bars with caps, or both, in the line's color unless chosen."""
        C, T = self.C, self.T
        card = self.err_card = C.Card("Error bars")
        self.err_from = C.Segmented(self.ERR_FROM, "none", height=30, equal=False,
                                    tips=["No error bars",
                                          "± error: the line ± another variable's values "
                                          "(an error, a standard deviation: temp_err, "
                                          "temp_sd ...)",
                                          "Low, high: two variables give the low and high "
                                          "values (temp_lo, temp_hi; a range, "
                                          "percentiles ...)"])
        self.err_from.changed.connect(self._on_err_from)
        self._row(card, "From", self.err_from)
        self.err_var = C.combo([], "")
        self.err_var.setToolTip("The variable giving the error: the line goes ± its values")
        self.err_var.currentIndexChanged.connect(
            lambda _i: self._set("err_var", self.err_var.currentData() or ""))
        self.err_var_row = self._row(card, "Error (±)", self.err_var)
        self.err_lo = C.combo([], "")
        self.err_lo.setToolTip("The variable giving the low values")
        self.err_lo.currentIndexChanged.connect(
            lambda _i: self._set("err_lo", self.err_lo.currentData() or ""))
        self.err_hi = C.combo([], "")
        self.err_hi.setToolTip("The variable giving the high values")
        self.err_hi.currentIndexChanged.connect(
            lambda _i: self._set("err_hi", self.err_hi.currentData() or ""))
        self.err_bounds_rows = [self._row(card, "Low", self.err_lo),
                                self._row(card, "High", self.err_hi)]
        self.err_style = C.Segmented(self.ERR_STYLES, "band", height=30, equal=False,
                                     tips=["A shaded band between the low and high values",
                                           "A bar at each value, with caps",
                                           "The band and the bars"])
        self.err_style.changed.connect(lambda v: self._set("err_style", v))
        self.err_look_rows = [self._row(card, "Show as", self.err_style)]
        self.err_swatch = self._swatch()
        self.err_swatch.setToolTip("The error bars' color (Automatic: the line's)")
        self.err_swatch.clicked.connect(
            lambda: self._pick("err_color", "Error bars", allow_none=False, allow_auto=True))
        self.err_alpha = C.FloatField(0.25, 0.02, 1.0, decimals=2, width=72)
        self.err_alpha.setToolTip("How solid the shaded band is (1: solid)")
        self.err_alpha.valueEdited.connect(lambda v: self._set("err_alpha", round(v, 2)))
        self.err_caps = C.FloatField(3.0, 0.0, 12.0, decimals=1, suffix=" pt", width=72)
        self.err_caps.setToolTip("How wide the bars' caps are (0: none)")
        self.err_caps.valueEdited.connect(lambda v: self._set("err_capsize", round(v, 1)))
        self.err_look_rows.append(self._row(card, "Color", self.err_swatch))
        sizes = QWidget()
        line = QHBoxLayout(sizes)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        for text, w in (("Band opacity", self.err_alpha), ("Caps", self.err_caps)):
            line.addWidget(C.label(text, T.LABEL_SMALL))
            line.addWidget(w, 0)
        line.addStretch(1)
        self.err_look_rows.append(self._row(card, "Look", sizes))
        self.err_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.err_note)
        self.col.addWidget(card)

    # -- trend and y axis (core/line_extras.py; render/section_render.trend_of) -----
    def _build_trend(self):
        """Trend & y axis: which axis the line is read on (Right: a second axis
        of its own), and a straight-line trend over all of it or a span."""
        C, T = self.C, self.T
        card = self.trend_card = C.Card("Trend & y axis")
        self.y_axis = C.Segmented([("Left", "left"), ("Right", "right")], "left", height=30,
                                  equal=False,
                                  tips=["Read on the left axis, with the other lines",
                                        "Read on a second axis on the right: for a line in "
                                        "other units or of another size"])
        self.y_axis.changed.connect(lambda v: self._set("y_axis", v))
        self._row(card, "Y axis", self.y_axis)
        self.trend_mode = C.Segmented([("Off", "off"), ("Straight line", "linear")], "off",
                                      height=30, equal=False,
                                      tips=["No trend line",
                                            "The straight line that fits the values best "
                                            "(least squares), dashed in the line's color"])
        self.trend_mode.changed.connect(lambda v: self._set("trend", v))
        self._row(card, "Trend", self.trend_mode)
        span = QWidget()
        line = QHBoxLayout(span)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        self.trend_from = self._edit("first")
        self.trend_to = self._edit("last")
        for key, box, tip in (("trend_from", self.trend_from,
                               "From: a year (1979), a month (1979-01) or a day; empty: "
                               "from the first value"),
                              ("trend_to", self.trend_to,
                               "To: a year, month or day (counted whole: 2023 is to the "
                               "end of 2023); empty: to the last value")):
            box.setToolTip(tip)
            box.setFixedWidth(96)
            box.editingFinished.connect(lambda k=key, b=box: self._set_trend_span(k, b))
        line.addWidget(C.label("From", T.LABEL_SMALL))
        line.addWidget(self.trend_from)
        line.addWidget(C.label("to", T.LABEL_SMALL))
        line.addWidget(self.trend_to)
        line.addStretch(1)
        self.trend_rows = [self._row(card, "Over", span)]
        from esdtools.ui.widgets import Switch
        self.trend_legend = Switch(True)
        self.trend_legend.setToolTip("The slope after the line's name in the legend: "
                                     "(trend +0.19 °C per decade)")
        self.trend_legend.toggled.connect(lambda on: self._set("trend_legend", bool(on)))
        self.trend_rows.append(self._row(card, "In the legend", self.trend_legend,
                                         stretch=False))
        self.trend_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.trend_note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        card.body.addWidget(self.trend_note)
        self.col.addWidget(card)

    def _set_trend_span(self, key: str, box) -> None:
        from esdtools.core import line_extras as LE
        text = box.text().strip()
        d = getattr(self, "data", None)
        time = self._time_axis(d)
        if text and LE.when(text, time) is None:
            self.trend_note.setText(f"“{text}” isn't a date: type a year (1979), a month "
                                    "(1979-01) or a day (1979-01-15)." if time else
                                    f"“{text}” isn't a number.")
            return
        self._set(key, text)

    @staticmethod
    def _time_axis(d):
        from esdtools.render.section_render import _value_axis
        try:
            xa = _value_axis(d)[0] if d is not None else None
        except Exception:                      # noqa: BLE001 - (no data yet)
            xa = None
        from esdtools.core import line_extras as LE
        return LE.axis_time(xa) if xa is not None else True

    def _sync_trend(self, s: Dict[str, Any]) -> None:
        if "trend_card" not in self.__dict__:
            return
        from esdtools.core import line_extras as LE
        from esdtools.render.section_render import _value_axis, trend_of, trend_words
        d = getattr(self, "data", None)
        self.y_axis.set_value("right" if s.get("y_axis") == "right" else "left")
        mode = "linear" if s.get("trend") == "linear" else "off"
        self.trend_mode.set_value(mode)
        for box, key in ((self.trend_from, "trend_from"), (self.trend_to, "trend_to")):
            if not box.hasFocus():
                box.setText(str(s.get(key) or ""))
        self.trend_legend.setChecked(bool(s.get("trend_legend", True)))
        for w in self.trend_rows:
            w.setVisible(mode != "off")
        note = ""
        try:
            profile = d is not None and _value_axis(d)[0] is None
        except Exception:                      # noqa: BLE001
            profile = False
        if profile:
            note = "A profile (values across): no trend or second axis."
        elif mode != "off" and d is not None:
            dd = _with(d, s)                    # (the card's settings, not the last drawn)
            t = trend_of(dd)
            if t is None:
                note = "Too few values for a trend there (at least 3)."
            else:
                note = (f"Trend: {trend_words(dd)} ({LE.period_words(t, self._time_axis(d))},"
                        f" {t.n} values).")
        self.trend_note.setText(note)
        self.trend_note.setVisible(bool(note))

    def _on_err_from(self, mode: str) -> None:
        """None, ± a variable or Low and high: chosen, with the variables a
        name suggests (temp_err; temp_lo and temp_hi) when none is chosen yet."""
        from esdtools.render import layer_data as LD
        changes = {"err_mode": mode}
        cands = list(getattr(getattr(self, "data", None), "err_candidates", []) or [])
        guess = LD.guess_error(self.layer.variable or "", cands)
        if mode == "pm" and not self.s.get("err_var"):
            changes["err_var"] = guess.get("err_var") or (cands[0] if cands else "")
        if mode == "bounds" and not (self.s.get("err_lo") and self.s.get("err_hi")):
            changes["err_lo"] = guess.get("err_lo") or (cands[0] if cands else "")
            changes["err_hi"] = guess.get("err_hi") or (cands[1] if len(cands) > 1 else "")
        self._set_many(**changes)

    def _fill_err_combo(self, box, chosen: str, cands) -> None:
        names = list(cands)
        if chosen and chosen not in names:
            names.insert(0, chosen)            # (kept, though not in the file now)
        blocked = box.blockSignals(True)
        box.clear()
        if not names:
            box.addItem("(no other variable of the same shape)", "")
        for n in names:
            box.addItem(n, n)
        i = box.findData(chosen)
        box.setCurrentIndex(i if i >= 0 else 0)
        box.blockSignals(blocked)

    def _sync_error(self, s: Dict[str, Any]) -> None:
        if "err_card" not in self.__dict__:
            return
        mode = s.get("err_mode") if s.get("err_mode") in ("pm", "bounds") else "none"
        self.err_from.set_value(mode)
        d = getattr(self, "data", None)
        cands = list(getattr(d, "err_candidates", []) or [])
        self._fill_err_combo(self.err_var, s.get("err_var") or "", cands)
        self._fill_err_combo(self.err_lo, s.get("err_lo") or "", cands)
        self._fill_err_combo(self.err_hi, s.get("err_hi") or "", cands)
        self.err_var_row.setVisible(mode == "pm")
        for w in self.err_bounds_rows:
            w.setVisible(mode == "bounds")
        for w in self.err_look_rows:
            w.setVisible(mode != "none")
        style = s.get("err_style") if s.get("err_style") in ("bars", "band", "both") else "band"
        self.err_style.set_value(style)
        self.err_swatch.set_color(s.get("err_color") or s.get("color") or "#1B2638")
        self.err_alpha.set_value(float(s.get("err_alpha", 0.25)))
        self.err_alpha.setEnabled(style != "bars")
        self.err_caps.set_value(float(s.get("err_capsize", 3.0)))
        self.err_caps.setEnabled(style != "band")
        note = ""
        if mode != "none":
            if getattr(d, "err_note", ""):
                note = f"No error bars: {d.err_note}."
            elif mode == "pm":
                note = ("± the variable's values, as the file has them (an anomaly or a units "
                        "offset moves the line, not how far its error reaches).")
            else:
                note = "From the low values to the high ones, as the line is taken."
        elif not cands:
            note = "Error bars need another variable of the same shape in the file."
        self.err_note.setText(note)
        self.err_note.setVisible(bool(note))

    def _on_series(self, key: str) -> None:
        # The marker's shape is kept (marker_shape) while a line is shown alone.
        shape = self.s.get("marker_shape") or self.s.get("marker") or "o"
        self._set_many(series=key, marker="" if key == "line" else shape, marker_shape=shape)

    # -- how well the lines stand out over the filled layers beneath ----------
    #: The rating's look: symbol, and the theme color's name.
    LINE_LOOK = {"good": ("\u2713", "SUCCESS"), "limited": ("!", "WARNING"),
                 "poor": ("\u2715", "DANGER")}

    def _build_line_cvd(self, card):
        """Under the line color: good / limited / poor, how well lines of that
        color stand out over the colormap of each filled or gridded layer
        shown beneath them, for every kind of color vision; and a color that
        would do better, one click away."""
        C, T = self.C, self.T
        #: Set by the Plot page: [(layer name, colormap colors)] of the filled
        #: and gridded layers shown on the same map.
        if 'cvd_beneath' not in self.__dict__:      # (the Plot page's, if set before the cards)
            self.cvd_beneath = lambda: []
        self.line_cvd = C.label("", T.LABEL_SMALL, wrap=True)
        self.line_cvd.setVisible(False)
        card.body.addWidget(self.line_cvd)
        self.line_cvd_try = C.ghost_button("", self._use_better_line_color)
        self.line_cvd_try.setVisible(False)
        self._better_line = None
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.line_cvd_try)
        row.addStretch(1)
        card.body.addLayout(row)

    def _update_line_cvd(self, s: Dict[str, Any]):
        if not hasattr(self, "line_cvd"):
            return
        from esdtools.core import cvd
        T = self.T
        beneath = []
        try:
            beneath = [(n, c) for n, c in (self.cvd_beneath() or []) if len(c) >= 2]
        except Exception:                      # noqa: BLE001 - no rating rather than no card
            beneath = []
        line = s.get("color") or "#1B2638"
        if s.get("cmap") or not beneath or not str(line).startswith("#"):
            self.line_cvd.setVisible(False)
            self.line_cvd_try.setVisible(False)
            return
        order = {"good": 0, "limited": 1, "poor": 2}
        rated = [(name, cvd.line_rating(colors, line[:7])) for name, colors in beneath]
        worst = max((r for _n, r in rated), key=lambda r: order[r.rating]).rating
        symbol, color_name = self.LINE_LOOK[worst]
        lines = []
        for name, r in rated:
            if r.rating == "good":
                lines.append(f"Over {name}: good for every kind of color vision.")
            else:
                who = ("for anyone" if r.vision == "normal" else "for "
                       + cvd.vision_name(r.vision).split(" (")[0].lower() + " readers")
                lines.append(f"Over {name}: {cvd.LINE_WORDS[r.rating].lower()} \u2014 hard to "
                             f"see over {r.share:.0%} of its colormap {who} "
                             f"(from {r.where()}).")
        color = getattr(T, color_name, T.MUTED)
        self.line_cvd.setStyleSheet(f"color: {color}; font-size: {T.UI_SMALL_FS}px;")
        self.line_cvd.setText(f"{symbol}  Line color: {cvd.LINE_WORDS[worst]}. "
                              + " ".join(lines))
        self.line_cvd.setToolTip(
            "How well lines of this color stand out over the colormap of the filled and "
            "gridded layers shown on the same map: the share of each colormap they have "
            "less than 2:1 contrast with, for the worst kind of color vision "
            "(good: 10% or less; poor: more than 30%).")
        self.line_cvd.setVisible(True)
        better = None
        if worst != "good":
            # One color that does best over all of them.
            best = None
            for c in cvd.LINE_CANDIDATES:
                if c.upper() == line[:7].upper():
                    continue
                rs = [cvd.line_rating(colors, c) for _n, colors in beneath]
                key = (max(order[r.rating] for r in rs), max(r.share for r in rs))
                if best is None or key < best[0]:
                    best = (key, c)
            if best is not None and best[0][0] < order[worst]:
                better = best[1]
        self._better_line = better
        if better:
            words = {"#000000": "black", "#1B2638": "dark navy", "#404040": "dark grey",
                     "#FFFFFF": "white", "#D9D9D9": "light grey"}.get(better, better)
            self.line_cvd_try.setText(f"Try {words} lines")
            self.line_cvd_try.setToolTip(f"Use {better} for the lines: it stands out better "
                                         "over the colormaps beneath")
        self.line_cvd_try.setVisible(bool(better))

    def _use_better_line_color(self):
        if self._better_line:
            self._set("color", self._better_line)

    def _sync_lines(self, s: Dict[str, Any]):
        self._update_line_cvd(s)
        self.color_swatch.set_color(s.get("color") or "#1B2638")
        self.width_field.set_value(float(s.get("linewidth", 0.8)))
        i = self.pattern_combo.findData(s.get("linestyle", "-"))
        self.pattern_combo.setCurrentIndex(max(0, i))
        self.neg_chip.set_checked_silent(bool(s.get("negative_dashed", True)))
        on = bool(s.get("labels", False))
        self.labels_chip.set_checked_silent(on)
        self.label_size.set_value(float(s.get("label_size", 7)))
        self.label_size.setEnabled(on)
        lc = s.get("label_color")
        self.label_color.set_color(lc or s.get("color") or "#1B2638", auto=not lc)
        from esdtools.tools.map_workspace.map_panel import show_bold_italic
        show_bold_italic(self.label_style_chips, s.get("label_weight"), s.get("label_style"))
        dec = s.get("label_decimals")
        self.label_decimals.setCurrentIndex(
            max(0, self.label_decimals.findData(-1 if dec is None else int(dec))))
        self.label_every.set_value(float(s.get("label_every") or 1))
        self.label_inline.set_checked_silent(bool(s.get("label_inline", True)))
        bg = s.get("label_bg") or "none"
        self.label_bg_seg.set_value(bg)
        self.label_bg_color.set_color(s.get("label_bg_color") or "#FFFFFF")
        self.label_bg_alpha.set_value(float(s.get("label_bg_alpha", 0.85)))
        self.label_bg_color.setEnabled(on and bg != "none")
        self.label_bg_alpha.setEnabled(on and bg != "none")
        if not self.label_values.hasFocus():
            self.label_values.setText(", ".join(f"{v:g}" for v in s.get("label_values") or []))
        angle = s.get("label_angle")
        self.label_angle_seg.set_value("line" if angle is None else "fixed")
        self.label_angle.set_value(float(angle or 0.0))
        self.label_angle.setEnabled(on and angle is not None)
        spots = s.get("label_spots") or []
        where = s.get("label_where") or ("hand" if spots else "auto")
        self.label_where_seg.set_value(where)
        self.hand_box.setVisible(where == "hand")
        self.label_keep_chip.set_checked_silent(bool(s.get("label_auto")))
        self._show_label_spots(spots)
        for w in self.label_rows:
            w.setEnabled(on)
        if hasattr(self, "hl_editor"):
            from esdtools.render.fields import highlight_lines
            self.hl_editor.label_size = float(s.get("label_size") or 7.0)
            self.hl_editor.set_lines(highlight_lines(s))

    def _sync_line(self, s: Dict[str, Any]):
        series = s.get("series") or "line"
        if series == "line" and s.get("marker"):
            series = "both"                    # (a line with markers, set before Show)
        self.series_seg.set_value(series)
        color = s.get("color") or "#1B2638"
        self.line_swatch.set_color(color)
        self.line_width.set_value(float(s.get("linewidth", 1.6)))
        for box, key, default in ((self.line_pattern, "linestyle", "-"),
                                  (self.line_marker, "marker_shape", s.get("marker") or "o"),
                                  (self.line_values, "values_on", "auto")):
            box.setCurrentIndex(max(0, box.findData(s.get(key) or default)))
        self.marker_size.set_value(float(s.get("markersize") or 5.0))
        self.marker_fill.set_color(s.get("marker_color") or color)
        self.marker_edge.set_color(s.get("marker_edge") or "none")
        self.marker_edge_width.set_value(float(s.get("marker_edge_width") or 0.0))
        self.marker_edge_width.setEnabled(s.get("marker_edge") not in (None, "", "none"))
        for w in self.line_rows:
            w.setEnabled(series != "markers")
        for w in self.marker_rows:
            w.setEnabled(series != "line")
        self._sync_error(s)
        self._sync_trend(s)


def _with(d, s):
    """A copy of layer data `d` with the panel's settings `s` (shown before
    it is drawn again)."""
    import copy as _copy
    out = _copy.copy(d)
    out.settings = dict(d.settings, **{k: s.get(k) for k in
                                       ("trend", "trend_from", "trend_to")})
    return out


def _spot_words(p, on_map: bool):
    """A label's place as the table shows it: 50.0°N, 10.0°E on a map; the
    plot's own numbers on a Section."""
    x, y = float(p[0]), float(p[1])
    if not on_map:
        return [f"{x:g}", f"{y:g}"]
    lon = (x + 180.0) % 360.0 - 180.0
    return [f"{abs(lon):.1f}°{'E' if lon >= 0 else 'W'}",
            f"{abs(y):.1f}°{'N' if y >= 0 else 'S'}"]


def _coordinate(text: str, col: int, on_map: bool):
    """A number typed in the table (on a map: 30S, 120W, 45.5°N too), or None."""
    t = str(text).strip().upper().replace("°", "").replace(" ", "")
    sign = 1.0
    if on_map and t and t[-1] in "NSEW":
        if t[-1] in ("S", "W"):
            sign = -1.0
        if (t[-1] in "NS") != (col == 2):
            return None                        # (a latitude in the Lon column)
        t = t[:-1]
    try:
        v = float(t) * sign
    except ValueError:
        return None
    if on_map and col == 2 and not -90.0 <= v <= 90.0:
        return None
    return v
