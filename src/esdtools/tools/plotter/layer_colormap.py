"""
layer_colormap.py

The Colormap card: source, category and colormap (Colormap Studio's
picker), reversing, and the whole of Colormap Studio as a plug-in.

A mixin of LayerPanel (layer_panel.py): it builds its controls into the
panel and reads and writes the layer's settings through the panel's self.s,
_set and small builders (_row, _edit, _swatch, _pick ...).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.ui import studio as studio_ui
from esdtools.tools.plotter.layer_common import FALLBACK_CMAPS


#: The width boxes of the Colormap card (the Outline's, the grid cells' edges'):
#: one width.
EDGE_WIDTH_W = 74


def _same_width(source: QWidget, targets: List[QWidget]) -> None:
    """`targets` kept as wide as `source` (every time it is resized): the
    Colormap card's color chips under one another the same width as Missing
    data's, their neighbours taking the rest of their rows.
    Borrowed: Qt's event filters (https://doc.qt.io/qt-6/qobject.html#installEventFilter)."""
    from PySide6.QtCore import QEvent, QObject

    class _Follow(QObject):
        def eventFilter(self, obj, event):
            try:
                if event.type() == QEvent.Resize:
                    for t in targets:
                        t.setFixedWidth(obj.width())
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass
            return False

    follow = _Follow(source)
    source.installEventFilter(follow)
    source.__dict__["_same_width"] = follow    # (kept alive with it)

#: "Seen as" choices: (kind of vision, severity, words). The full forms and
#: a milder one of each, the more common.
#: How the "Seen as" row shares its width: the list, Normal vision. (The
#: list now takes only what its longest choice needs: SEEN_AS_W.)
SEEN_AS_STRETCH = (3, 2)
#: The "Seen as" list's width: its longest choice ("Normal vision") and the arrow.
SEEN_AS_W = 150
SEEN_AS = (("normal", 1.0, "Normal vision"),
           ("protan", 1.0, "Red-blind"), ("protan", 0.6, "Red-weak"),
           ("deutan", 1.0, "Green-blind"), ("deutan", 0.6, "Green-weak"),
           ("tritan", 1.0, "Blue-blind"), ("tritan", 0.6, "Blue-weak"),
           ("greyscale", 1.0, "Greyscale"))


def seen_as_key(vision: str, severity: float) -> str:
    return f"{vision}:{float(severity):g}"


def _tint(color: str, base: str, t: float) -> str:
    """`base` with `t` of `color` mixed in (hex colors): the suggestion box's shade."""
    try:
        a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    except (TypeError, ValueError, IndexError):
        return base
    return "#" + "".join(f"{round(y + (x - y) * t):02X}" for x, y in zip(a, b, strict=True))


#: Colormap Studio's "This project" source, as a layer's Source box names it.
STUDIO_LABEL = "Colormap Studio"
STUDIO_TIP = ("The colormaps on Colormap Studio's tabs (once it has been opened), and "
              "under Loaded, the one this layer uses from it")
#: What the Colormap box says with nothing from Colormap Studio to show.
STUDIO_EMPTY = "Nothing yet: open Colormap Studio and Apply a colormap"


class ColormapPart:
    """The Colormap card of a layer's tab. A mixin of LayerPanel."""

    # ======================================================================
    # Colormap
    # ======================================================================
    def _build_colormap(self):
        C, T = self.C, self.T
        card = C.Card("Colormap")
        studio_btn = C.dark_button("Open colormap studio", None,
                                   "Build a colormap by splicing, rebalancing, discretizing "
                                   "or painting it, then Apply it to this layer", pad_x=12)
        studio_btn.clicked.connect(C.busy_click(
            studio_btn, "Opening…",
            lambda: (self.colormapStudioRequested.emit(self), _studio_hold())[1]))
        self.studio_btn = studio_btn
        # The same dark navy as the Studio button: the two go together.
        load_btn = C.dark_button("Load colormap", self.load_colormap_file,
                                 "A colormap saved from Colormap Studio: a project (.json) "
                                 "or an exported script (.py); or a list of #RRGGBB colors",
                                 pad_x=12)
        self.load_btn = load_btn
        top = QHBoxLayout()
        top.setSpacing(8)
        # Each as wide as its words, the row shared in proportion (the Studio's a
        # little wider): no text cut, and nothing wider than the tab.
        C.share_row([studio_btn, load_btn], T.UI_FS, 12, top)
        card.body.addLayout(top)

        self.cm = studio_ui.colormaps()
        self.cat_combo = None
        if self.cm is not None:
            cu, W = self.cm.cu, self.cm.W
            # Source and Category side by side, each titled above its box (as
            # Colormap Studio picks them); the colormap gets a full row below,
            # since its preview needs the width.
            self.source_combo = self._source_combo(cu)
            self.source_combo.currentIndexChanged.connect(self._on_source)
            self.cat_combo = C.combo([(c, c) for c in cu.category_names()], cu.ALL_CATEGORY)
            self.cat_combo.currentIndexChanged.connect(self._on_category)
            pick = QGridLayout()
            pick.setHorizontalSpacing(8)
            pick.setVerticalSpacing(3)
            pick.addWidget(C.label("Source", T.LABEL), 0, 0)
            pick.addWidget(C.label("Category", T.LABEL), 0, 1)
            for col, box in enumerate((self.source_combo, self.cat_combo)):
                box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                box.setMinimumWidth(0)
                pick.addWidget(box, 1, col)
            pick.setColumnStretch(0, 1)
            pick.setColumnStretch(1, 1)
            card.body.addLayout(pick)
            self.cmap_combo = W.CmapComboBox(cu.all_colormap_names(), "viridis",
                                             icon_width=96, icon_height=14)
            self.cmap_combo.setStyleSheet(T.COMBO)
            self.cmap_combo.setFixedHeight(T.UI_CTRL_H)
            self.cmap_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.cmap_combo.setMinimumContentsLength(6)
            self.cmap_combo.currentIndexChanged.connect(self._on_cmap)
        else:
            self.cmap_combo = C.combo([(n, n) for n in FALLBACK_CMAPS], "viridis")
            self.cmap_combo.currentIndexChanged.connect(self._on_cmap)
            card.body.addWidget(C.label(studio_ui.colormaps_error(), T.LABEL_SMALL, wrap=True))
            studio_btn.setEnabled(False)
        self._row(card, "Colormap", self.cmap_combo)
        self.custom_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.custom_note)
        # Right under the colormap: Reverse, with the color-blind badge beside
        # it (see _build_cvd_note, which lays out that row and the ones below).
        self.reverse_chip = C.ToggleChip("⇄  Reverse", False, "Flip the colormap")
        self.reverse_chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.reverse_chip.toggled.connect(lambda on: self._set("reverse", bool(on)))
        self._build_cvd_note(card)
        self.missing_row = self.outline_row = self.one_row = None
        if self.kind in ("gridded", "filled") and self.view in ("map", "section"):
            # Two rows of controls, each with its names on the row above:
            # Missing data, the Outline and its width; then One color, a switch
            # (off by default) and its color.
            self.missing_swatch = self._swatch()
            self.missing_swatch.setToolTip(
                "Where there is no data: missing values (below the sea floor in a "
                "section, say), and the map beyond the grid (round a displaced pole, past "
                "a regional domain). Dashed: left empty.")
            self.missing_swatch.clicked.connect(
                lambda: self._pick("missing_color", "Missing data color", allow_none=True))
            # A line along the data's outer edge: between where there is data
            # and where there isn't (render/outline.py): round the cells of a
            # gridded layer, along the filled area of a filled one.
            self.edge_swatch = self._swatch()
            self.edge_swatch.setToolTip(
                "A line along the data's outer edge (a model's own coastline, from its "
                "land mask, or its sea floor in a section), not round every cell. "
                "Dashed: no line.")
            self.edge_swatch.clicked.connect(
                lambda: self._pick("edge_color", "The data's outline", allow_none=True))
            self.edge_width = C.FloatField(1.0, 0.1, 10.0, decimals=1, suffix=" pt",
                                           width=EDGE_WIDTH_W)
            self.edge_width.setToolTip("The outline's width")
            self.edge_width.valueEdited.connect(lambda v: self._set("edge_width", float(v)))
            # A thin line between the colormap's own settings and these.
            from esdtools.ui.widgets import divider
            card.body.addWidget(divider())
            holder = self._named_row(card, [("Missing data", self.missing_swatch, 1),
                                            ("Outline", self.edge_swatch, 1),
                                            ("Width", self.edge_width, 0)])
            self.missing_row = self.outline_row = holder
            # One color for all the data instead of the colormap (a land mask
            # in grey, say): a switch, off by default, then its color.
            self.one_chip = C.ToggleChip(
                "Use one color", False,
                "Draw every value in one color: the colormap and the colorbar are switched "
                "off. For a land mask in grey, say (hide the rest on the Pre-process page).",
                height=30)
            self.one_chip.toggled.connect(self._on_one_color)
            self.one_swatch = self._swatch()
            self.one_swatch.setToolTip("The one color every value is drawn in")
            self.one_swatch.clicked.connect(
                lambda: self._pick("one_color", "One color for all the data",
                                   allow_none=True))   # (empty: the colormap again)
            # The Color chip as wide as Missing data's (see _same_width); the
            # switch takes the rest of the row.
            self.one_row = self._named_row(card, [("One color (no colormap)", self.one_chip, 1),
                                                  ("Color", self.one_swatch, None)])
            #: The color last used, to bring back when switched on again.
            self._one_last = "#888888"
        self.cells_row = None
        if self.kind == "gridded" and self.view == "map":
            # Grid cells: the colors, the colors with each cell outlined, or
            # the outlines alone (the grid itself; render/fields.cell_mode).
            self.cells_seg = C.Segmented(
                [("Colors", "fill"), ("Outlined", "both"), ("Edges", "edges"),
                 ("Dots", "dots")],
                "fill", height=30, equal=False,
                tips=["Each cell in its color (the usual look)",
                      "Each cell in its color, with its outline drawn",
                      "Only the cells' outlines, no colors: a picture of the grid itself "
                      "(no colorbar)",
                      "A dot of its value's color at each point: stations (a table of "
                      "places), or each cell's centre"])
            self.cells_seg.changed.connect(lambda v: self._set("cells", v))
            self.cells_row = self._named_row(card, [("Grid cells", self.cells_seg, 1)])
            self.cell_swatch = self._swatch()
            self.cell_swatch.setToolTip("The color of the cells' outlines")
            self.cell_swatch.clicked.connect(lambda: self._pick("cell_color", "Cell outlines",
                                                                allow_none=True))
            # As wide as the Outline's Width box above, right beside the Edge
            # color chip (as wide as Missing data's: see _same_width); the rest
            # of the row empty.
            self.cell_width = C.FloatField(0.4, 0.05, 5.0, decimals=2, suffix=" pt",
                                           width=EDGE_WIDTH_W)
            self.cell_width.setToolTip("The width of the cells' outlines, in points")
            self.cell_width.valueEdited.connect(lambda v: self._set("cell_width", round(v, 2)))
            self.cell_style_row = self._named_row(card, [("Edge color", self.cell_swatch, None),
                                                         ("Width", self.cell_width, 0),
                                                         ("", QWidget(), 1)])
            # Dots: their shape and size (render/fields.dot_style); their edge is
            # Edge color and Width above (none: no edge).
            self.dot_marker = C.combo([("Circles", "o"), ("Squares", "s"), ("Triangles", "^"),
                                       ("Diamonds", "D"), ("Triangles down", "v"),
                                       ("Pentagons", "p"), ("Hexagons", "h"), ("Stars", "*")],
                                      "o")
            self.dot_marker.setToolTip("The dots' shape")
            self.dot_marker.currentIndexChanged.connect(
                lambda _i: self._set("dot_marker", self.dot_marker.currentData()))
            self.dot_size = C.FloatField(8.0, 1.0, 40.0, decimals=1, suffix=" pt",
                                         width=EDGE_WIDTH_W)
            self.dot_size.setToolTip("How big each dot is, across, in points")
            self.dot_size.valueEdited.connect(lambda v: self._set("dot_size", round(v, 1)))
            self.dot_row = self._named_row(card, [("Dot shape", self.dot_marker, 1),
                                                  ("Size", self.dot_size, 0)])
            self._build_dot_extras(card)
            self.cells_note = C.label("", T.LABEL_SMALL, wrap=True)
            card.body.addWidget(self.cells_note)
        if self.missing_row is not None:
            _same_width(self.missing_swatch, [self.one_swatch] + (
                [self.cell_swatch] if self.cells_row is not None else []))
        self.col.addWidget(card)

    def _build_dot_extras(self, card) -> None:
        """Dots sized by another variable (and their key), labels, and a filter
        (render/fields.py: _draw_dots)."""
        C, T = self.C, self.T
        self.dot_size_var = C.combo([("Alike", "")])
        self.dot_size_var.setToolTip("Size the dots by this layer's own values, or by another "
                                     "variable of the file: the bigger the value, the "
                                     "bigger the dot (its area)")
        self.dot_size_var.currentIndexChanged.connect(
            lambda _i: self._set("dot_size_var", self.dot_size_var.currentData() or ""))
        self.dot_size_min = C.FloatField(4.0, 1.0, 60.0, decimals=1, suffix=" pt",
                                         width=EDGE_WIDTH_W)
        self.dot_size_min.setToolTip("The smallest value's dot, across")
        self.dot_size_min.valueEdited.connect(lambda v: self._set("dot_size_min", round(v, 1)))
        self.dot_size_max = C.FloatField(20.0, 1.0, 80.0, decimals=1, suffix=" pt",
                                         width=EDGE_WIDTH_W)
        self.dot_size_max.setToolTip("The biggest value's dot, across")
        self.dot_size_max.valueEdited.connect(lambda v: self._set("dot_size_max", round(v, 1)))
        self.dot_size_row = self._named_row(card, [("Size by", self.dot_size_var, 1),
                                                   ("From", self.dot_size_min, 0),
                                                   ("To", self.dot_size_max, 0)])
        from esdtools.ui.widgets import Switch
        self.dot_key = Switch(True, "A key of the sizes in the map's lower left corner")
        self.dot_key.toggled.connect(lambda on: self._set("dot_size_legend", bool(on)))
        key_row = QWidget()
        kl = QHBoxLayout(key_row)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(8)
        kl.addWidget(self.dot_key)
        kl.addWidget(C.label("Key of sizes", T.LABEL_SMALL))
        kl.addStretch(1)
        self.dot_key_row = key_row
        card.body.addWidget(key_row)
        self.dot_labels = C.Segmented([("Off", "off"), ("Names", "names"),
                                       ("Values", "values")], "off", height=30,
                                      tips=["No labels",
                                            "Each station's name beside its dot (those "
                                            "that would cover another are left out)",
                                            "Each dot's value beside it"])
        self.dot_labels.changed.connect(lambda v: self._set("dot_labels", v))
        self.dot_label_size = C.FloatField(8.0, 4.0, 30.0, decimals=1, suffix=" pt",
                                           width=EDGE_WIDTH_W)
        self.dot_label_size.setToolTip("The labels' text size")
        self.dot_label_size.valueEdited.connect(
            lambda v: self._set("dot_label_size", round(v, 1)))
        self.dot_label_row = self._named_row(card, [("Labels", self.dot_labels, 1),
                                                    ("Text", self.dot_label_size, 0)])
        self.dot_filter_var = C.combo([("Every point", "")])
        self.dot_filter_var.setToolTip("Show only the dots where another variable is at "
                                       "least (or at most) a value: stations with 30 years "
                                       "of record, say")
        self.dot_filter_var.currentIndexChanged.connect(
            lambda _i: self._set("dot_filter_var", self.dot_filter_var.currentData() or ""))
        self.dot_filter_op = C.combo([("≥", ">="), ("≤", "<=")], ">=")
        self.dot_filter_op.setFixedWidth(64)
        self.dot_filter_op.setToolTip("At least (≥) or at most (≤)")
        self.dot_filter_op.currentIndexChanged.connect(
            lambda _i: self._set("dot_filter_op", self.dot_filter_op.currentData()))
        self.dot_filter_value = C.FloatField(0.0, -1e12, 1e12, decimals=None,
                                             width=EDGE_WIDTH_W)
        self.dot_filter_value.setToolTip("The value, in that variable's own units")
        self.dot_filter_value.valueEdited.connect(
            lambda v: self._set("dot_filter_value", float(v)))
        self.dot_filter_row = self._named_row(card, [("Show only where", self.dot_filter_var, 1),
                                                     ("", self.dot_filter_op, 0),
                                                     ("Value", self.dot_filter_value, 0)])

    def _fill_dot_combo(self, box, chosen: str, cands, first: str, own: bool = False) -> None:
        from esdtools.render.layer_data import DOT_SELF
        names = list(cands)
        if chosen and chosen not in names and chosen != DOT_SELF:
            names.insert(0, chosen)            # (kept, though not in the file now)
        blocked = box.blockSignals(True)
        box.clear()
        box.addItem(first, "")
        if own:
            box.addItem("This layer's values", DOT_SELF)
        for n in names:
            box.addItem(n, n)
        i = box.findData(chosen)
        box.setCurrentIndex(i if i >= 0 else 0)
        box.blockSignals(blocked)

    def _sync_dot_extras(self, s, dots: bool) -> None:
        if "dot_size_row" not in self.__dict__:
            return
        d = getattr(self, "data", None)
        cands = list(getattr(d, "dot_candidates", []) or [])
        sized = bool(s.get("dot_size_var"))
        for w in (self.dot_size_row, self.dot_label_row, self.dot_filter_row):
            w.setVisible(dots)
        self.dot_key_row.setVisible(dots and sized)
        self._fill_dot_combo(self.dot_size_var, s.get("dot_size_var") or "", cands, "Alike",
                             own=True)
        self._fill_dot_combo(self.dot_filter_var, s.get("dot_filter_var") or "", cands,
                             "Every point")
        self.dot_size_min.set_value(float(s.get("dot_size_min") or 4.0))
        self.dot_size_max.set_value(float(s.get("dot_size_max") or 20.0))
        for w in (self.dot_size_min, self.dot_size_max):
            w.setEnabled(sized)
        self.dot_size.setEnabled(not sized)
        blocked = self.dot_key.blockSignals(True)
        self.dot_key.setChecked(bool(s.get("dot_size_legend", True)))
        self.dot_key.blockSignals(blocked)
        how = s.get("dot_labels") if s.get("dot_labels") in ("off", "names", "values") \
            else "off"
        self.dot_labels.set_value(how)
        self.dot_label_size.set_value(float(s.get("dot_label_size") or 8.0))
        self.dot_label_size.setEnabled(how != "off")
        filtered = bool(s.get("dot_filter_var"))
        i = self.dot_filter_op.findData(s.get("dot_filter_op") or ">=")
        if i >= 0 and i != self.dot_filter_op.currentIndex():
            blocked = self.dot_filter_op.blockSignals(True)
            self.dot_filter_op.setCurrentIndex(i)
            self.dot_filter_op.blockSignals(blocked)
        self.dot_filter_value.set_value(float(s.get("dot_filter_value") or 0.0))
        for w in (self.dot_filter_op, self.dot_filter_value):
            w.setEnabled(filtered)

    def _on_one_color(self, on: bool):
        """One color switched on (its color: the last one used, grey at
        first) or off (the colormap again)."""
        if on:
            self._set("one_color", self.s.get("one_color") or self._one_last)
        else:
            if self.s.get("one_color"):
                self._one_last = self.s["one_color"]
            self._set("one_color", None)

    def _named_row(self, card, parts, add: bool = True) -> QWidget:
        """One row of controls with their names on the row above:
        parts = [(name, widget, stretch)]; a widget that doesn't stretch
        (a number box, a list: 0) has its name the same width as itself; None:
        a widget sized from elsewhere (its name left as it is). One grid, so
        each name starts exactly at its control's left edge."""
        C, T = self.C, self.T
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        for col, (text, widget, stretch) in enumerate(parts):
            name = C.label(text, T.LABEL)
            if stretch is not None and not stretch:
                # As wide as its control: a fixed one's width, or (a list)
                # what it needs for its longest choice.
                w = widget.maximumWidth()
                if not (isinstance(w, int) and 0 < w < 2000):
                    w = widget.sizeHint().width()
                name.setFixedWidth(w if isinstance(w, int) and 0 < w < 2000 else 74)
            grid.addWidget(name, 0, col)
            grid.addWidget(widget, 1, col)
            grid.setColumnStretch(col, int(stretch or 0))
        if add:
            card.body.addWidget(holder)
        return holder

    # -- color vision ---------------------------------------------------------
    #: How many color-blind safe colormaps to offer instead of one that isn't.
    CVD_SUGGESTIONS = 3

    def _build_cvd_note(self, card):
        """Colormap Studio's color-blind badge for the colormap in use (click
        it for the Color vision check window, the same as the Studio's) and,
        when the colormap isn't safe, safe ones of the same kind to switch to."""
        C, T = self.C, self.T
        self.cvd_mod = studio_ui.colormap_vision() if self.cm is not None else None
        self._cvd_check = None
        self._cvd_anchors: List[str] = []
        self._cvd_kind = "auto"             # "Check as" chosen in the window, this session
        self._cvd_severity = 1.0
        self._cvd_dialog = None
        #: Colors other layers draw over this one (contour lines ...): set by
        #: the Plot page, a function returning vision.Companion tuples.
        if 'cvd_companions' not in self.__dict__:      # (the Plot page's, if set before the cards)
            self.cvd_companions = lambda: []
        self.cvd_badge = None
        # Row 1: Reverse, and the badge beside it.
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        # Reverse a little wider than its words; the badge at the row's right.
        self.reverse_chip.setMinimumWidth(self.reverse_chip.sizeHint().width() + 36)
        line.addWidget(self.reverse_chip)
        line.addStretch(1)
        if self.cvd_mod is not None:
            # As wide as its longest words, whatever the rating (nothing moves).
            self.cvd_badge = self.cvd_mod.VisionBadge(wide=True)
            self.cvd_badge.setFixedHeight(T.UI_CTRL_H - 4)
            self.cvd_badge.clicked.connect(self.open_cvd_check)
            line.addWidget(self.cvd_badge)
        card.body.addLayout(line)
        # Then what blends into the map (missing data, lines over it) ...
        self.cvd_with = C.label("", T.LABEL_SMALL, wrap=True)
        self.cvd_with.setVisible(False)
        card.body.addWidget(self.cvd_with)
        # ... safe colormaps to try instead, on a shaded box that says why: one
        # clicked is previewed on the figure, kept only with Apply (Back puts
        # the colormap that was there back), and last "Seen as".
        self._cvd_alts: List[str] = []
        #: While previewing: the colormap to go back to, and the suggestions
        #: offered for it (kept while the preview, a safe one, is drawn).
        self._cvd_preview_from: Optional[Any] = None
        self._cvd_preview_alts: List[str] = []
        self.cvd_try = QFrame()
        self.cvd_try.setObjectName("CvdSuggest")
        self.cvd_try.setStyleSheet(
            f"QFrame#CvdSuggest {{ background: {_tint(T.WARNING, T.CARD, 0.16)}; "
            f"border: 1px solid {T.WARNING}; border-radius: 8px; }}")
        box = QVBoxLayout(self.cvd_try)
        box.setContentsMargins(10, 8, 10, 8)
        box.setSpacing(6)
        self.cvd_try_title = C.label("", T.LABEL_SMALL, wrap=True)
        # (QLabel only: a rule with no selector reaches the tooltip too, and
        # makes it see-through.)
        self.cvd_try_title.setStyleSheet(
            f"QLabel {{ color: {T.TEXT}; font-size: {T.UI_SMALL_FS}px; "
            "background: transparent; border: none; }")
        box.addWidget(self.cvd_try_title)
        # While the suggestions are looked for (_cvd_found): a turning sign.
        self.cvd_looking_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.cvd_looking_note.setStyleSheet(
            f"QLabel {{ color: {T.MUTED}; font-size: {T.UI_SMALL_FS}px; "
            "background: transparent; border: none; }")
        self.cvd_looking_note.setVisible(False)
        box.addWidget(self.cvd_looking_note)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.cvd_buttons = []
        for i in range(self.CVD_SUGGESTIONS):
            btn = C.ToggleChip("", False, "", height=T.UI_CTRL_H - 4)
            btn.clicked.connect(lambda _c=False, k=i: self._preview_cvd_alternative(k))
            # An equal share of the row each, whatever the names (a long one is
            # cut short; its tooltip has it whole): the box never changes width
            # as one or another is previewed.
            # (Expanding with a small minimum and an equal stretch: the row is
            # shared out evenly, and a long name's words get smaller, then cut.)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setMinimumWidth(40)
            self.cvd_buttons.append(btn)
            row.addWidget(btn, 1)
        box.addLayout(row)
        self.cvd_preview_row = QWidget()
        prow = QHBoxLayout(self.cvd_preview_row)
        prow.setContentsMargins(0, 0, 0, 0)
        prow.setSpacing(6)
        self.cvd_preview_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.cvd_preview_note.setStyleSheet(
            f"QLabel {{ color: {T.TEXT}; font-size: {T.UI_SMALL_FS}px; "
            "background: transparent; border: none; }")
        prow.addWidget(self.cvd_preview_note, 1)
        self.cvd_back = C.ghost_button("Back", lambda _c=False: self.end_cvd_preview(False),
                                       "Put the colormap that was there back")
        prow.addWidget(self.cvd_back)
        self.cvd_apply = C.primary_button("Apply", lambda _c=False: self.end_cvd_preview(True),
                                          "Keep the colormap being previewed")
        prow.addWidget(self.cvd_apply)
        box.addWidget(self.cvd_preview_row)
        self.cvd_preview_row.setVisible(False)
        card.body.addWidget(self.cvd_try)
        self.cvd_try.setVisible(False)
        self._build_seen_as(card)
        # The colors' opacity, right under how they are seen.
        self._build_opacity(card)
        if self.cvd_badge is not None:
            self.cvd_badge.setVisible(False)

    def _build_seen_as(self, card):
        """"Seen as [..]" and "Normal vision": the whole figure as a color-blind
        reader sees it, and straight back. The same on every layer's card:
        the Plot page keeps them all showing what the figure shows."""
        C, T = self.C, self.T
        self.seen_as_row = QWidget()
        row = QHBoxLayout(self.seen_as_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(C.label("Seen as", T.LABEL))
        self.seen_as_combo = C.combo([(words, seen_as_key(v, sev)) for v, sev, words in SEEN_AS],
                                     seen_as_key("normal", 1.0))
        self.seen_as_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.seen_as_combo.setToolTip(
            "Show the whole figure as a color-blind reader sees it (\u201c-weak\u201d: the "
            "milder, more common forms). Only the screen changes: saved figures and "
            "exports keep the real colors.")
        self.seen_as_combo.currentIndexChanged.connect(self._on_seen_as)
        # The list as wide as its longest choice, Normal vision the rest.
        self.seen_as_combo.setFixedWidth(SEEN_AS_W)
        row.addWidget(self.seen_as_combo)
        self.normal_view = C.ToggleChip("Normal vision", True,
                                        "Back to the real colors (on while they are shown)",
                                        height=T.UI_CTRL_H)
        self.normal_view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.normal_view.setMinimumWidth(110)
        self.normal_view.clicked.connect(self._on_normal_view)
        row.addWidget(self.normal_view, 1)
        card.body.addWidget(self.seen_as_row)

    def _on_seen_as(self, _i: int):
        key = self.seen_as_combo.currentData() or "normal:1"
        vision, _, severity = str(key).partition(":")
        self.visionRequested.emit(vision or "normal", float(severity or 1.0))

    def _on_normal_view(self, *_):
        # On means "the real colors": clicking it when they are already shown
        # leaves it on rather than turning into nothing.
        self.visionRequested.emit("normal", 1.0)
        self.normal_view.set_checked_silent(True)

    def show_vision(self, vision: str, severity: float = 1.0):
        """Show what the figure is being shown as (the Plot page calls this
        on every card), without asking for it again."""
        if not hasattr(self, "seen_as_combo"):
            return
        i = self.seen_as_combo.findData(seen_as_key(vision, severity))
        blocked = self.seen_as_combo.blockSignals(True)
        self.seen_as_combo.setCurrentIndex(max(0, i))
        self.seen_as_combo.blockSignals(blocked)
        self.normal_view.set_checked_silent(vision == "normal")

    def _cvd_subject(self, s: Dict[str, Any]):
        """(colors, kind, name) to check: a named colormap's colors as every
        picker checks them; for one from Colormap Studio, the colors the
        Studio checked (its project's) and what it checked them as."""
        cu = self.cm.cu
        spec = s.get("cmap")
        if isinstance(spec, str) and spec:
            kind = cu.cvd_kind_of(spec)
            return cu.colormap_hex(spec, kind), kind, spec
        if isinstance(spec, dict):
            project = spec.get("project") if isinstance(spec.get("project"), dict) else {}
            colors = [c for c in project.get("colors") or [] if isinstance(c, str)]
            if len(colors) < 2:
                colors = [c for c in spec.get("colors") or [] if isinstance(c, str)]
            vision = project.get("vision") if isinstance(project.get("vision"), dict) else {}
            return colors, vision.get("kind") or "auto", ""
        return [], "auto", ""

    def _cvd_with(self, s: Dict[str, Any]) -> list:
        """The colors drawn with this layer's colormap: its missing-data fill,
        and whatever the other layers draw over it (the Plot page says)."""
        out = []
        missing = s.get("missing_color")
        if self.kind in ("gridded", "filled") and isinstance(missing, str) \
                and missing.startswith("#"):
            out.append(("Missing data", missing, "fill"))
        hatch = getattr(self, "hatch_companion", None)
        if callable(hatch):
            try:
                part = hatch(s)
            except Exception:                  # noqa: BLE001 - the colormap's check still stands
                part = None
            if part is not None:
                out.append(part)
        try:
            out.extend(self.cvd_companions() or [])
        except Exception:                      # noqa: BLE001 - the colormap's check still stands
            pass
        return out

    def refresh_cvd(self):
        """Check again (another layer's lines or colormap changed, say): a
        filled or gridded layer's colormap, a contour layer's line color."""
        self._update_cvd_note(self.s)
        update_lines = getattr(self, "_update_line_cvd", None)
        if callable(update_lines):
            update_lines(self.s)
        update_hatch = getattr(self, "_update_hatch_cvd", None)
        if callable(update_hatch):
            update_hatch(self.s)

    def _cvd_levels(self, s: Dict[str, Any]) -> int:
        try:
            return max(2, int(s.get("n_levels") or 10))
        except (TypeError, ValueError):
            return 10

    def _update_cvd_note(self, s: Dict[str, Any]):
        # Only a filled or gridded layer's card has a colormap to check.
        if getattr(self, "cm", None) is None or getattr(self, "cvd_mod", None) is None \
                or getattr(self, "cvd_badge", None) is None:
            return
        cu, V = self.cm.cu, self.cvd_mod
        try:
            colors, kind, name = self._cvd_subject(s)
            if self._cvd_kind != "auto":
                kind = self._cvd_kind
            n = self._cvd_levels(s)
            # The rating at once (the badge, the warning); the safe colormaps
            # to suggest are looked for on a thread (_find_cvd_suggestions):
            # rating every installed colormap took a moment, and the figure
            # waited for it before showing the new colors.
            try:
                check = V.run_check(colors, n, kind, 1.0, self._cvd_with(s), suggest=False)
            except TypeError:                  # (an older Colormap Studio)
                check = V.run_check(colors, n, kind, 1.0, self._cvd_with(s))
        except Exception:                      # noqa: BLE001 - no badge rather than no panel
            check = None
        previewing = self._cvd_preview_from is not None
        if previewing and s.get("cmap") not in self._cvd_preview_alts:
            # Another colormap chosen meanwhile (the list, the Studio): that one stays.
            self._cvd_preview_from, self._cvd_preview_alts = None, []
            previewing = False
        if check is None or check.rating == "none":
            self.cvd_badge.setVisible(False)
            self.cvd_try.setVisible(previewing)
            self.cvd_with.setVisible(False)
            return
        self._show_cvd_with(check)
        self._cvd_anchors, self._cvd_check = colors, check
        self.cvd_badge.show_check(check)
        self.cvd_badge.setVisible(True)
        searching = False
        if previewing:
            alts = list(self._cvd_preview_alts)
        else:
            found = check.suggestions
            if not found and check.rating in ("caution", "problem"):
                found = self._cvd_found(colors, check.kind)
                searching = found is None
            alts = [a for a in (found or []) if a != name][:self.CVD_SUGGESTIONS]
        self._cvd_alts = alts
        for i, btn in enumerate(self.cvd_buttons):
            if i < len(alts):
                btn.setText(alts[i])
                btn.setToolTip(f"Preview {alts[i]} on the figure "
                               f"({cu.cvd_rating(alts[i]).words()}); Apply keeps it")
            btn.set_checked_silent(previewing and i < len(alts) and alts[i] == s.get("cmap"))
            btn.setVisible(i < len(alts))
        # (While they are looked for: the warning at once, and a sign that
        # suggestions are on their way.)
        self.cvd_try.setVisible(bool(alts) or searching)
        self._show_cvd_try_text(s, check, name, searching)
        if self._cvd_dialog is not None and self._cvd_dialog.isVisible():
            self._show_cvd_dialog()

    def _show_cvd_with(self, check):
        """Under the badge: what blends into the map (the first two; the
        check window has them all). While previewing, its room is held as it
        was, so the box under it doesn't move from one suggestion to another."""
        T = self.T
        if self._cvd_preview_from is None:
            self.cvd_with.setMinimumHeight(0)
        elif self.cvd_with.minimumHeight() == 0:
            held = self.cvd_with.sizeHint().height() if self.cvd_with.isVisible() else 0
            self.cvd_with.setMinimumHeight(max(1, held))
        # (The hatching's own rating is in the Hatching card: not repeated here,
        # where turning hatching on would push the cards below down.)
        mine = [i for i in check.with_map if not str(i.message).startswith("Hatching")]
        issues = [i for i in mine if i.vision != "greyscale"] or mine
        if not issues:
            if self._cvd_preview_from is not None and self.cvd_with.minimumHeight() > 1:
                self.cvd_with.setText("")      # (its room kept while previewing)
                return
            self.cvd_with.setVisible(False)
            return
        worst = "problem" if any(i.level == "problem" for i in issues) else "caution"
        color = T.DANGER if worst == "problem" else getattr(T, "WARNING", T.MUTED)
        mark = "\u2715" if worst == "problem" else "!"
        lines = [i.message for i in issues[:2]]
        more = len(mine) - len(lines)
        text = f"{mark}  " + "\n".join(lines)
        if more > 0:
            text += f"\n(and {more} more in the check window)"
        self.cvd_with.setStyleSheet(f"color: {color}; font-size: {T.UI_SMALL_FS}px;")
        self.cvd_with.setText(text)
        self.cvd_with.setVisible(True)

    def open_cvd_check(self):
        """The Color vision check window for this layer's colormap."""
        if self.cvd_mod is None:
            return None
        if self._cvd_dialog is None:
            dlg = self.cvd_mod.VisionCheckDialog(self.window())
            dlg.kindChanged.connect(self._on_cvd_kind)
            dlg.severityChanged.connect(self._on_cvd_severity)
            self._cvd_dialog = dlg
        self._show_cvd_dialog()
        self._cvd_dialog.show()
        self._cvd_dialog.raise_()
        return self._cvd_dialog

    def _show_cvd_dialog(self):
        """The window's check: at its Severity, as it says to check."""
        dlg, V = self._cvd_dialog, self.cvd_mod
        colors, kind, _name = self._cvd_subject(self.s)
        kind = self._cvd_kind if self._cvd_kind != "auto" else kind
        dlg.setWindowTitle(f"Color vision check \u2014 {self.layer.name}")
        dlg.set_kind(self._cvd_kind)
        dlg.set_severity(self._cvd_severity)
        check = V.run_check(colors, self._cvd_levels(self.s), kind, self._cvd_severity,
                            self._cvd_with(self.s))
        dlg.show_check(colors, check)

    def _on_cvd_kind(self, kind: str):
        self._cvd_kind = kind or "auto"
        self._update_cvd_note(self.s)
        if self._cvd_dialog is not None:
            self._show_cvd_dialog()

    def _on_cvd_severity(self, severity: float):
        self._cvd_severity = float(severity)
        if self._cvd_dialog is not None:
            self._show_cvd_dialog()

    #: Safe colormaps found for a colormap: {(its colors, kind): names}, shared
    #: by every layer tab (the same colormap needs looking for only once).
    _CVD_FOUND: Dict[tuple, List[str]] = {}

    def _cvd_found(self, colors, kind: str):
        """The suggestions for `colors`, or None while they are looked for
        (started here, on a thread: ui/background.py; when they come, the
        card shows them, if the colormap is still the same)."""
        key = (tuple(colors), str(kind))
        if key in self._CVD_FOUND:
            return self._CVD_FOUND[key]
        if getattr(self, "_cvd_looking", None) == key:
            return None
        self._cvd_looking = key
        V = self.cvd_mod
        from esdtools.ui import background

        def done(found, _error):
            self._CVD_FOUND[key] = list(found or [])
            if getattr(self, "_cvd_looking", None) == key:
                self._cvd_looking = None
                try:
                    self._update_cvd_note(self.s)
                except RuntimeError:           # (the tab was closed meanwhile)
                    pass

        finder = getattr(V, "suggestions", None)
        if finder is None:
            return []
        background.run(lambda: finder(list(colors), kind), done, name="cvd-suggestions")
        if key in self._CVD_FOUND:               # (found already: a quick finder)
            return self._CVD_FOUND[key]
        self._start_cvd_spinner()
        return None

    #: The busy sign's frames (a quarter turn each tick), as Load Data's.
    _SPIN = "◐◓◑◒"

    def _start_cvd_spinner(self):
        from PySide6.QtCore import QTimer
        if getattr(self, "_cvd_spin_timer", None) is None:
            self._cvd_spin_timer = QTimer(self)
            self._cvd_spin_timer.setInterval(250)
            self._cvd_spin_timer.timeout.connect(self._tick_cvd_spinner)
        self._cvd_spin_n = 0
        self._cvd_spin_timer.start()

    def _tick_cvd_spinner(self):
        if getattr(self, "_cvd_looking", None) is None:
            self._cvd_spin_timer.stop()
            return
        self._cvd_spin_n = getattr(self, "_cvd_spin_n", 0) + 1
        self.cvd_looking_note.setText(
            f"{self._SPIN[self._cvd_spin_n % 4]}  Looking for color-blind safe colormaps "
            "of the same kind…")

    def _show_cvd_try_text(self, s: Dict[str, Any], check, name: str,
                           searching: bool = False) -> None:
        """The shaded box's words: what is wrong, and (while previewing) what
        is shown and how to keep it."""
        previewing = self._cvd_preview_from is not None
        if previewing:
            was = self._cvd_preview_from
            was = was if isinstance(was, str) else "the Colormap Studio colormap"
            self.cvd_try_title.setText(
                f"\u26A0  {was} isn\u2019t color-blind safe. Safer colormaps of the same "
                "kind (click one to preview it):")
            # (the same words whichever is previewed: the box keeps its size)
            self.cvd_preview_note.setText(f"Apply keeps the one shown; Back puts {was} back.")
        else:
            why = ""
            try:
                why = check.summary().split(": ", 1)[-1].rstrip(".")
            except Exception:                  # noqa: BLE001 - a plainer sentence
                why = ""
            what = ("isn\u2019t color-blind safe" if check.rating == "problem" else
                    "needs care for color-blind readers")
            self.cvd_try_title.setText(
                f"\u26A0  {name or 'This colormap'} {what}" + (f": {why}" if why else "")
                + (". " if searching else ". Safer colormaps of the same kind \u2014 click one "
                   "to preview it on the figure, then Apply to keep it:"))
        if searching:
            self.cvd_looking_note.setText(f"{self._SPIN[0]}  Looking for color-blind safe "
                                          "colormaps of the same kind…")
        self.cvd_looking_note.setVisible(searching)
        self.cvd_preview_row.setVisible(previewing)

    def _preview_cvd_alternative(self, index: int):
        """Show a suggested color-blind safe colormap on the figure, without
        keeping it yet (Apply keeps it, Back puts the old one back)."""
        if not 0 <= index < len(self._cvd_alts):
            return
        if self._cvd_preview_from is None:
            self._cvd_preview_from = self.s.get("cmap")
            self._cvd_preview_alts = list(self._cvd_alts)
        self._cvd_kind = "auto"
        self._set("cmap", self._cvd_alts[index])

    def end_cvd_preview(self, apply: bool) -> None:
        """Stop previewing: keep the colormap shown (Apply), or put the one that
        was there back (Back, or leaving the card without applying)."""
        was = self._cvd_preview_from
        if was is None:
            return
        self._cvd_preview_from, self._cvd_preview_alts = None, []
        if apply:
            self._update_cvd_note(self.s)
        else:
            self._set("cmap", was)

    def hideEvent(self, event):                # noqa: N802 - Qt's name
        # A preview not applied isn't kept when the card goes away (another
        # layer, another page); a window minimised keeps it.
        try:
            spontaneous = event.spontaneous()
        except Exception:                      # noqa: BLE001
            spontaneous = False
        # (__dict__: a layer tab whose cards aren't built yet is hidden too,
        # by the tab stack, and must not be built for it)
        if not spontaneous and self.__dict__.get("_cvd_preview_from") is not None:
            self.end_cvd_preview(False)
        super().hideEvent(event)

    def _cmap_name_in_combo(self) -> str:
        if self.cm is not None:
            return self.cmap_combo.currentText().strip()
        return self.cmap_combo.currentData() or ""

    def _source_combo(self, cu) -> QComboBox:
        """Colormap packages, as in Colormap Studio: matplotlib, seaborn,
        cmocean, cmcrameri, colorcet, cmasher. Ones that aren't installed are
        listed greyed out, with the pip command in their tooltip."""
        from PySide6.QtGui import QBrush, QColor
        box = self.C.combo([], None)
        for row, key in enumerate(cu.source_keys()):
            source = cu.SOURCE_BY_KEY[key]
            available = cu.source_available(key)
            # (Colormap Studio's own "This project": here it is Colormap Studio,
            # the colormaps its tabs hold and the ones loaded on this layer.)
            label = STUDIO_LABEL if key == cu.STUDIO_SOURCE else source.label
            box.addItem(label if available else f"{label} (not installed)", key)
            item = box.model().item(row)
            if item is None:
                continue
            if key == cu.STUDIO_SOURCE:
                item.setToolTip(STUDIO_TIP)
            elif available:
                item.setToolTip(source.note)
            else:
                item.setEnabled(False)
                item.setForeground(QBrush(QColor("#6b7686")))
                item.setToolTip(f"{source.note}\n\nInstall with:  "
                                f"{cu.source_install_hint(key)}")
        box.setCurrentIndex(max(0, box.findData(cu.MATPLOTLIB_SOURCE)))
        box.setToolTip("Which package the colormaps come from. Packages that "
                       "aren't installed are greyed out.")
        return box

    def _studio_shown(self) -> bool:
        return self.cm is not None and self.source_combo.currentData() == self.cm.cu.STUDIO_SOURCE

    def _loaded_entries(self) -> List[tuple]:
        """The colormap from Colormap Studio this layer uses, as the Loaded
        entry: (its name, its colors, a tooltip)."""
        spec = self.s.get("cmap")
        if not isinstance(spec, dict) or len(spec.get("colors") or []) < 2:
            return []
        where = self._studio_tab_words(spec)
        tip = f"Made in Colormap Studio{where}: Open colormap studio to change it"
        return [(str(spec.get("name") or "custom"), list(spec["colors"]), tip)]

    def _studio_tab_words(self, spec: Dict[str, Any]) -> str:
        """", on the Splice tab" for a colormap whose project says its tab."""
        project = spec.get("project") if isinstance(spec.get("project"), dict) else {}
        label = getattr(self.cm.cu, "STUDIO_NAMES", {}).get(project.get("tab"))
        return f", on the {label}" if label else ""

    def _fill_studio(self) -> None:
        """Source Colormap Studio: the colormaps its tabs hold now (when it
        has been open in this window), and under them, Loaded, the one this
        layer uses (chosen, when it uses one)."""
        names = self._cmap_names()                 # (the tabs': cmap_utils.studio_names)
        loaded = self._loaded_entries()
        self.cmap_combo.set_entries(names, loaded, ("loaded", 0) if loaded else None,
                                    empty=STUDIO_EMPTY)

    def _source_key(self) -> str:
        return self.source_combo.currentData() or self.cm.cu.MATPLOTLIB_SOURCE

    def _cmap_names(self) -> List[str]:
        """The colormaps for the chosen source, narrowed by category:
        matplotlib's own categories for its maps, "Color-blind safe" for any."""
        return list(self.cm.W.picker_names(self.cat_combo, self._source_key()))

    def _update_category_state(self):
        self.cm.W.sync_category_items(self.cat_combo, self._source_key())

    def _refill_cmaps(self):
        """Show the colormaps for the source and category and, unless the
        current one is among them, switch to the first one straight away
        (Colormap Studio: its colormaps shown, nothing switched to)."""
        if self._studio_shown():
            self._fill_studio()
            return
        current = self.s["cmap"] if isinstance(self.s["cmap"], str) else None
        names = self._cmap_names()
        if not names:
            return
        self.cmap_combo.set_names(names, current if current in names else None)
        name = self._cmap_name_in_combo()
        if name and name != current:
            self._set("cmap", name)

    def _on_source(self, _i: int):
        if self._syncing or self.cm is None:
            return
        self._update_category_state()
        if (self._source_key() == self.cm.cu.MATPLOTLIB_SOURCE
                and self.cat_combo.currentText() != self.cm.cu.SAFE_CATEGORY):
            self._syncing = True
            self.cat_combo.setCurrentIndex(max(0, self.cat_combo.findData(
                self.cm.cu.ALL_CATEGORY)))
            self._syncing = False
        self._refill_cmaps()

    def _on_category(self, _i: int):
        """A new category shows its colormaps and, unless the current one is
        among them, switches to the category's first one straight away."""
        if self._syncing or self.cm is None:
            return
        self._refill_cmaps()

    def _on_cmap(self, _i: int):
        if self._syncing:
            return
        if self.cm is not None and self.cmap_combo.is_custom():
            return                              # (the one in use: Loaded)
        name = self._cmap_name_in_combo()
        if not name or (self.cm is not None
                        and self.cmap_combo.is_heading(self.cmap_combo.currentIndex())):
            return
        if self._studio_shown():
            self.use_studio_tab(name)
        else:
            self._set("cmap", name)

    def use_studio_tab(self, name: str) -> bool:
        """A tab's colormap from Colormap Studio ("Splice tab"), used as Apply
        there would: its colors, and the Studio's whole project (so opening
        it again from this layer carries on, on that tab). Its colors are
        taken now: they don't change with the tab afterwards."""
        cu = self.cm.cu
        colors = cu.studio_colors(name)
        if len(colors) < 2:
            return False
        key = next((k for k, v in getattr(cu, "STUDIO_NAMES", {}).items() if v == name), "")
        project = cu.current_project()
        if isinstance(project, dict):
            project = dict(project, tab=key or project.get("tab"))
        data = {"name": name, "colors": colors, "project": project}
        if key in ("discretize", "scratch") and len(colors) <= 64:
            # Boxes: each a band of the layer's levels, as Apply sends them.
            data.update(discrete=list(colors), n_levels=len(colors))
        self.set_studio_colormap(data)
        return True

    def set_studio_colormap(self, data: Dict[str, Any]):
        """A colormap applied from Colormap Studio: its smooth ramp (for a
        continuous colorbar), its boxes (the discrete colors: each level
        band is drawn in its box's color, render/fields.studio_boxes) and as
        many levels as boxes, and the Studio's project (to reopen it)."""
        colors = [c for c in data.get("colors") or [] if isinstance(c, str)]
        if len(colors) < 2:
            return
        spec = {"name": str(data.get("name") or "custom"), "colors": colors,
                "project": data.get("project")}
        boxes = [c for c in data.get("discrete") or [] if isinstance(c, str)]
        if len(boxes) >= 2:
            spec["discrete"] = boxes
        more = {}
        try:
            n = int(data.get("n_levels") or 0)
        except (TypeError, ValueError):
            n = 0
        if len(boxes) >= 2 and n >= 2 and self.s.get("range", "auto") != "manual":
            # As many level bands as the Studio's boxes, so each band is a box.
            more = {"n_levels": len(boxes), "level_mode": "count"}
        # Reverse stays on when it was turned on for a Studio colormap here (the
        # Studio shows its colormap the right way round: the flip is the
        # layer's, and applying again must not drop it); over a named
        # colormap, the Studio's colormap comes as it is.
        # A colormap from a color table imported in the Studio: its values
        # become the layer's levels (typed, as the Levels card shows them), by
        # band (each an equal share, as the table's bands) or by value.
        levels = []
        for v in data.get("levels") or []:
            try:
                levels.append(float(v))
            except (TypeError, ValueError):
                pass
        if len(levels) >= 2:
            more = {"range": "manual", "levels_as": "edges",
                    "levels_text": ", ".join(f"{v:g}" for v in levels),
                    "norm": "boundary" if data.get("levels_how") == "by band" else "linear"}
        keep = isinstance(self.s.get("cmap"), dict) and bool(self.s.get("reverse"))
        self._set_many(cmap=spec, reverse=keep, **more)

    def load_colormap_file(self, path: str = "") -> bool:
        """A colormap from a file saved from Colormap Studio (see
        core/colormap_files.py), used for this layer."""
        from esdtools.core import colormap_files as cf
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Load a colormap", "", cf.FILE_FILTER)
            if not path:
                return False
        try:
            data = cf.read_colormap(path)
        except cf.ColormapFileError as exc:
            self.custom_note.setText(f"Couldn't load that colormap: {exc}")
            self.custom_note.setVisible(True)
            return False
        if not isinstance(data.get("project"), dict):
            # A colormap that came without a Studio project (a script, a list,
            # a .cpt): one made for it, so Open colormap studio shows it on
            # the tab that edits it.
            data["project"] = cf.project_for(data.get("name"), data.get("colors"),
                                             data.get("discrete"))
        self.set_studio_colormap(data)
        return True

    def studio_project(self) -> Optional[dict]:
        spec = self.s.get("cmap")
        return spec.get("project") if isinstance(spec, dict) else None

    def _sync_cmap(self, s: Dict[str, Any]):
        spec = s.get("cmap")
        custom = isinstance(spec, dict)
        if self.cm is not None and custom:
            # A colormap from Colormap Studio: Source Colormap Studio, the
            # tabs' colormaps in the box, and this one under Loaded, chosen.
            self._syncing = True
            try:
                self.source_combo.setCurrentIndex(
                    self.source_combo.findData(self.cm.cu.STUDIO_SOURCE))
                self.cat_combo.setCurrentIndex(max(0, self.cat_combo.findData(
                    self.cm.cu.ALL_CATEGORY)))
                self._update_category_state()
                self.cmap_combo.set_reversed(bool(s.get("reverse")))
                self._fill_studio()
            finally:
                self._syncing = False
        elif self.cm is not None:
            if not custom and spec and self.cmap_combo.findText(spec) < 0:
                cu = self.cm.cu
                # Show the colormap's own package, and all of its colormaps.
                key = cu.source_of_colormap(spec)
                i = self.source_combo.findData(key)
                item = self.source_combo.model().item(i) if i >= 0 else None
                if item is None or not item.isEnabled():
                    key = cu.MATPLOTLIB_SOURCE
                self.source_combo.setCurrentIndex(max(0, self.source_combo.findData(key)))
                self.cat_combo.setCurrentIndex(max(0, self.cat_combo.findData(cu.ALL_CATEGORY)))
                names = self._cmap_names() or list(cu.all_colormap_names())
                if spec not in names:
                    # A colormap Colormap Studio doesn't list: add it, so the
                    # box shows what the map uses rather than the first entry.
                    names.append(spec)
                self.cmap_combo.set_names(names, spec)
            self._update_category_state()
            if spec:
                self.cmap_combo.setCurrentIndex(max(0, self.cmap_combo.findText(spec)))
            self.cmap_combo.set_reversed(bool(s.get("reverse")))
        else:
            i = self.cmap_combo.findData(spec if isinstance(spec, str) else "viridis")
            self.cmap_combo.setCurrentIndex(max(0, i))
        self.custom_note.setText(
            "From Colormap Studio. To use a named colormap again, choose its Source above."
            if custom else "")
        self.custom_note.setVisible(custom)
        self._update_cvd_note(s)
        self.reverse_chip.set_checked_silent(bool(s.get("reverse")))
        if self.missing_row is not None:
            self.missing_swatch.set_color(s.get("missing_color") or "none")
        if self.one_row is not None:
            one = s.get("one_color")
            if one:
                self._one_last = one
            self.one_chip.set_checked_silent(bool(one))
            self.one_swatch.set_color(one or self._one_last)
            self.one_swatch.setEnabled(bool(one))
        if self.cells_row is not None:
            mode = s.get("cells") if s.get("cells") in ("fill", "both", "edges",
                                                         "dots") else "fill"
            self.cells_seg.set_value(mode)
            self.cell_style_row.setVisible(mode != "fill")
            self.cell_swatch.set_color(s.get("cell_color") or "#333333")
            self.cell_width.set_value(float(s.get("cell_width") or 0.4))
            dots = mode == "dots"
            self.dot_row.setVisible(dots)
            i = self.dot_marker.findData(s.get("dot_marker") or "o")
            if i >= 0 and i != self.dot_marker.currentIndex():
                blocked = self.dot_marker.blockSignals(True)
                self.dot_marker.setCurrentIndex(i)
                self.dot_marker.blockSignals(blocked)
            self.dot_size.set_value(float(s.get("dot_size") or 8.0))
            self._sync_dot_extras(s, dots)
            self.cell_swatch.setToolTip("The dots' edge (none: no edge)" if dots
                                        else "The color of the cells' outlines")
            grid = getattr(getattr(self, "data", None), "grid", "") or ""
            note = ""
            if dots:
                note = str(getattr(getattr(self, "data", None), "dot_note", "") or "")
                if note:
                    note = "Dots: " + note + "."
            elif mode != "fill" and grid == "unstructured":
                note = ("This file has no cell outlines (only each point's place): the "
                        "triangles between its points are drawn.")
            elif mode != "fill":
                note = ("Zoomed far out, cells smaller than the screen can show are "
                        "merged: zoom in (or Detail › Full) to see every cell.")
            self.cells_note.setText(note)
            self.cells_note.setVisible(bool(note))
        if self.outline_row is not None:
            self.edge_swatch.set_color(s.get("edge_color") or "none")
            self.edge_width.set_value(float(s.get("edge_width") or 1.0))
            self.edge_width.setEnabled(bool(s.get("edge_color")))


def _studio_hold() -> int:
    from esdtools.tools import studio_link
    return studio_link.busy_hold_ms()
