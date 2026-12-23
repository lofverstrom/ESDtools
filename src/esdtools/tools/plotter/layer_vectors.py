"""
layer_vectors.py

The Vectors cards: arrows, streamlines or barbs, their colors and sizes,
and the reference arrow's value, text and place.

A mixin of LayerPanel (layer_panel.py): it builds its controls into the
panel and reads and writes the layer's settings through the panel's self.s,
_set and small builders (_row, _edit, _swatch, _pick ...).
"""
from __future__ import annotations

from typing import Any, Dict

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QWidget

from esdtools.render import map_render as mr
from esdtools.ui.widgets import divider
from esdtools.tools.plotter.layer_common import KEY_POSITIONS, PAIR_W


#: Shaft width (pt), head width and head length (in shaft widths): one range
#: for the three sliders.
ARROW_RANGE = (0.5, 10.0)

#: What each card's Reset puts back (the vector defaults: render/defaults.py).
COLOR_KEYS = ("color", "edge_color", "edge_width", "flag_color", "alpha")
ARROW_KEYS = ("arrow_density", "arrow_width", "head_width", "head_length", "arrow_scale",
              "arrow_hold", "arrow_pivot", "arrow_angles")
KEY_KEYS = ("key", "key_value", "key_label", "key_pos", "key_x", "key_y", "key_size",
            "key_color", "key_text_color", "key_box", "key_box_color", "key_box_edge",
            "key_box_edge_width", "key_box_pad")


class VectorPart:
    """The Vectors cards of a vector layer's tab. A mixin of LayerPanel."""

    # ======================================================================
    # Vectors
    # ======================================================================
    def _slider(self, text, key, lo, hi, decimals, tip=""):
        w = self.C.SliderField(text, float(self.s[key]), lo, hi, decimals=decimals, tip=tip)
        w.committed.connect(lambda v, k=key, d=decimals:
                            self._set(k, int(round(v)) if d == 0 else round(v, d)))
        # (kept, so a card's Reset shows the default again: _sync_vector)
        self.__dict__.setdefault("_vec_sliders", {})[key] = w
        return w

    # -- small builders: names above their widgets, each at its left edge ---------
    def _above(self, card, parts):
        """A row of widgets with their names on the row above, each name at
        its widget's left edge: parts = [(name, widget, stretch)]. Returns
        (the row's widget, {column: (name label, widget)})."""
        C, T = self.C, self.T
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        cells = {}
        for c, (name, widget, stretch) in enumerate(parts):
            lab = C.label(name, T.LABEL)
            lab.setMinimumWidth(0)
            grid.addWidget(lab, 0, c)
            grid.addWidget(widget, 1, c)
            grid.setColumnStretch(c, int(stretch))
            cells[c] = (lab, widget)
        box._grid = grid
        card.body.addWidget(box)
        return box, cells

    @staticmethod
    def _grows(*widgets):
        """Boxes that share their row's width (no wider than they must be at
        least, none fixed)."""
        for w in widgets:
            w.setMinimumWidth(56)
            w.setMaximumWidth(16777215)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _build_vector(self):
        C = self.C
        # (Arrows · Streamlines · Barbs: the chips at the top of the tab, layer_type.py.)
        # Colors: Fill, Edge, Width (and a barb's Flags) side by side, names above.
        card = C.Card("Colors")
        self.colors_reset = self._card_reset(card, COLOR_KEYS, "Colors")
        self.color_swatch = self._swatch()
        self.color_swatch.setToolTip("The vectors' color")
        self.color_swatch.clicked.connect(lambda: self._pick("color", "Vector color"))
        self.edge_swatch = self._swatch()
        self.edge_swatch.setToolTip("The arrows' outline. The dashed square in the picker "
                                    "means no outline.")
        self.edge_swatch.clicked.connect(lambda: self._pick("edge_color", "Arrow edge color",
                                                            allow_none=True))
        self.edge_width = C.FloatField(0.3, 0.0, 5.0, decimals=1, suffix=" pt",
                                       width=PAIR_W)
        self.edge_width.setToolTip("Width of the arrows' outline; 0 draws none")
        self.edge_width.valueEdited.connect(lambda v: self._set("edge_width", round(v, 2)))
        self.flag_swatch = self._swatch()
        self.flag_swatch.setToolTip("The barbs' flags")
        self.flag_swatch.clicked.connect(lambda: self._pick("flag_color", "Barb flag color",
                                                            allow_none=True))
        self._grows(self.edge_width)
        for sw in (self.color_swatch, self.edge_swatch, self.flag_swatch):
            sw.setMinimumWidth(56)
        self.color_box, self.color_cells = self._above(card, [
            ("Fill", self.color_swatch, 1), ("Edge", self.edge_swatch, 1),
            ("Width", self.edge_width, 1), ("Flags", self.flag_swatch, 1)])
        # (Shown by kind in _sync_vector: Edge and Width for arrows, Flags for barbs.)
        self.edge_row = self.edge_swatch
        self.flag_row = self.flag_swatch
        self._build_opacity(card)
        self.col.addWidget(card)

        self.arrow_card = C.Card("Arrows")
        self.arrows_reset = self._card_reset(self.arrow_card, ARROW_KEYS, "Arrows")
        self.arrow_card.body.addWidget(self._slider("Density", "arrow_density", 6, 60, 0,
                                                    "Arrows across the map"))
        # Shaft width, head width and head length on one scale (ARROW_RANGE),
        # so the same number sits at the same place on each slider.
        lo, hi = ARROW_RANGE
        self.arrow_card.body.addWidget(self._slider("Shaft width", "arrow_width", lo, hi, 1))
        self.arrow_card.body.addWidget(self._slider("Head width", "head_width", lo, hi, 1,
                                                    "In shaft widths"))
        self.arrow_card.body.addWidget(self._slider("Head length", "head_length", lo, hi, 1,
                                                    "In shaft widths"))
        # (None: three significant figures, for speeds in m/s or Pa/s alike)
        self.scale_field_v = C.FloatField(0.0, 0.0, 1e9, decimals=None, width=90)
        self.scale_field_v.setToolTip(
            "How much speed one arrow as long as the map is wide stands for, in the "
            "data's units. A smaller number makes every arrow longer, a larger one "
            "shorter. Grey: worked out from the arrows on the map. Type a number to "
            "keep it; 0 goes back to automatic.")
        self.scale_field_v.valueEdited.connect(lambda v: self._set("arrow_scale", v or None))
        # Scale, and beside it the lock that keeps it from step to step.
        self.hold_chip = C.ToggleChip("Lock across time steps", False)
        self.hold_chip.setToolTip(
            "While stepping through time (or playing), keep the arrow scale and the "
            "reference arrow's length of the step shown when this was switched on, so an "
            "arrow of a given length means the same speed in every step. Off: each step "
            "scales its arrows to its own speeds. Movies always lock them. A Scale or Length "
            "typed in is always kept.")
        self.hold_chip.toggled.connect(lambda on: self._set("arrow_hold", bool(on)))
        scale_row = QHBoxLayout()
        scale_row.setSpacing(8)
        scale_row.addWidget(self.scale_field_v)
        scale_row.addWidget(self.hold_chip, 1)
        self.arrow_card.body.addWidget(divider())   # the arrows' shape above, their length below
        self._row(self.arrow_card, "Scale", scale_row)
        self.pivot_seg = C.Segmented([(label, key) for key, label in mr.PIVOTS.items()], "tail",
                                     height=28,
                                     tips=["Each arrow starts at its grid point",
                                           "Each arrow is centred on its grid point",
                                           "Each arrow ends at its grid point"])
        self.pivot_seg.changed.connect(lambda v: self._set("arrow_pivot", v))
        self._row(self.arrow_card, "Pivot", self.pivot_seg)
        self.angles_seg = C.Segmented([(label, key) for key, label in mr.ANGLES.items()], "uv",
                                      height=28,
                                      tips=["matplotlib's angles='uv': each arrow points along "
                                            "its components on the screen. The usual choice "
                                            "for winds and currents. Looks the same as xy on "
                                            "most maps, which keep x and y at the same scale.",
                                            "angles='xy': each arrow points from (x, y) to "
                                            "(x+u, y+v) in the map's own coordinates. Differs "
                                            "from uv only where x and y aren't drawn at the "
                                            "same scale, which most map projections here "
                                            "avoid — so the two usually look identical."])
        self.angles_seg.changed.connect(lambda v: self._set("arrow_angles", v))
        self._row(self.arrow_card, "Angles", self.angles_seg)
        self.col.addWidget(self.arrow_card)

        # Reference arrow: every name above its widget, at its left edge.
        self.key_card = C.Card("Reference arrow")
        self.key_reset = self._card_reset(self.key_card, KEY_KEYS, "Reference arrow")
        self.key_chip = C.ToggleChip("Show", True, "Show the reference arrow (its length "
                                     "and text under the map's top right, unless placed "
                                     "elsewhere)", height=30)
        self.key_chip.toggled.connect(lambda on: self._set("key", bool(on)))
        self.key_value = C.FloatField(0.0, 0.0, 1e9, decimals=2, width=110)
        self.key_value.setToolTip("How long the arrow is, in the data's units. Grey: a "
                                  "round number picked from the data; type 0 to go back "
                                  "to it.")
        self.key_value.valueEdited.connect(lambda v: self._set("key_value", v or None))
        self._grows(self.key_value)
        self.key_chip.setMinimumWidth(0)
        self.key_chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._above(self.key_card, [("Reference arrow", self.key_chip, 1),
                                    ("Length", self.key_value, 1)])
        self.key_text = self._edit("{length} {unit}")
        self.key_text.setToolTip("The arrow's text. {length} is the arrow's length (the "
                                 "Length box, or the one picked for it) and {unit} the "
                                 "vectors' units after pre-processing: “{length} {unit}” "
                                 "(the default) reads “5 m/s”. Empty goes back to that.")
        self.key_text.editingFinished.connect(
            lambda: self._set("key_label", self.key_text.text().strip()))
        self._above(self.key_card, [("Label", self.key_text, 1)])
        # Position, x and y on one row (the dropdown narrower: 2 : 1 : 1).
        self.key_pos = C.combo(KEY_POSITIONS, "top right")
        self.key_pos.setMinimumWidth(0)
        self.key_pos.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.key_pos.currentIndexChanged.connect(self._on_key_pos)
        self.key_x = C.FloatField(0.93, -0.5, 1.5, decimals=2, width=80)
        self.key_y = C.FloatField(1.04, -0.5, 1.5, decimals=2, width=80)
        self.key_x.valueEdited.connect(lambda v: self._set_many(key_x=v, key_pos="custom"))
        self.key_y.valueEdited.connect(lambda v: self._set_many(key_y=v, key_pos="custom"))
        self._grows(self.key_x, self.key_y)
        place_tip = ("In fractions of the map: 0,0 is its bottom left corner and 1,1 its top "
                     "right. Above 1 is in the band kept above the map (below 0, the one "
                     "under it): a larger y is always higher, and the map itself stays put.")
        for f in (self.key_x, self.key_y):
            f.setToolTip(place_tip)
        self.key_xy_row, _c = self._above(self.key_card, [
            ("Position", self.key_pos, 2), ("x", self.key_x, 1), ("y", self.key_y, 1)])
        # Arrow color, Text color and the text's size on one row.
        self.key_size = C.FloatField(8.0, 4.0, 24.0, decimals=0, suffix=" pt", width=PAIR_W)
        self.key_size.setToolTip("The label's text size")
        self.key_size.valueEdited.connect(lambda v: self._set("key_size", float(v)))
        self.key_color_swatch = self._swatch()
        self.key_color_swatch.setToolTip("The reference arrow's own color: fill, edge color "
                                         "and edge width all match the plotted arrows. The "
                                         "dashed square means it matches them automatically; "
                                         "“Reset to default” in the picker goes back to that.")
        self.key_color_swatch.clicked.connect(
            lambda: self._pick("key_color", "Reference arrow color", allow_auto=True))
        self.key_text_color_swatch = self._swatch()
        self.key_text_color_swatch.setToolTip("The reference arrow's label text. The dashed "
                                              "square means black, the default; “Reset to "
                                              "default” in the picker goes back to that.")
        self.key_text_color_swatch.clicked.connect(
            lambda: self._pick("key_text_color", "Reference arrow text color", allow_auto=True))
        self._grows(self.key_size)
        for sw in (self.key_color_swatch, self.key_text_color_swatch):
            sw.setMinimumWidth(56)
        self.key_card.body.addWidget(divider())     # where it is above, how it looks below
        self._above(self.key_card, [("Arrow color", self.key_color_swatch, 1),
                                    ("Text", self.key_text_color_swatch, 1),
                                    ("Size", self.key_size, 1)])
        # A box behind the arrow and its label (render/label_box.py): Box
        # behind and its padding on one row; its fill, edge and line width under.
        self.key_box_chip = C.ToggleChip("Box behind", False,
                                         "A box behind the reference arrow and its label: "
                                         "its fill, edge and padding", height=30)
        self.key_box_chip.setMinimumWidth(0)
        self.key_box_chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.key_box_chip.toggled.connect(lambda on: self._set("key_box", bool(on)))
        self.key_box_pad = C.FloatField(3.0, 0.0, 40.0, decimals=1, suffix=" pt",
                                        width=PAIR_W)
        self.key_box_pad.setToolTip("The space between the arrow and its text and the "
                                    "box's edge")
        self.key_box_pad.valueEdited.connect(lambda v: self._set("key_box_pad", float(v)))
        self._grows(self.key_box_pad)
        self._above(self.key_card, [("Box", self.key_box_chip, 1),
                                    ("Box padding", self.key_box_pad, 1)])
        self.key_box_fill = self._swatch()
        self.key_box_fill.setToolTip("The box's fill (“No fill” in the picker: none)")
        self.key_box_fill.clicked.connect(
            lambda: self._pick("key_box_color", "Box fill", allow_none=True))
        self.key_box_edge = self._swatch()
        self.key_box_edge.setToolTip("The box's edge color (“No fill” in the picker: no "
                                     "edge)")
        self.key_box_edge.clicked.connect(
            lambda: self._pick("key_box_edge", "Box edge", allow_none=True))
        self.key_box_width = C.FloatField(0.8, 0.0, 10.0, decimals=1, suffix=" pt",
                                          width=PAIR_W)
        self.key_box_width.setToolTip("The box's edge width")
        self.key_box_width.valueEdited.connect(lambda v: self._set("key_box_edge_width",
                                                                   float(v)))
        self._grows(self.key_box_width)
        for sw in (self.key_box_fill, self.key_box_edge):
            sw.setMinimumWidth(56)
        self._above(self.key_card, [("Box fill", self.key_box_fill, 1),
                                    ("Box edge", self.key_box_edge, 1),
                                    ("Line width", self.key_box_width, 1)])
        self.col.addWidget(self.key_card)

        self.stream_card = C.Card("Streamlines")
        self.stream_card.body.addWidget(self._slider("Density", "stream_density", 0.3, 4, 1))
        self.stream_card.body.addWidget(self._slider("Line width", "stream_width", 0.2, 3, 1))
        self.stream_card.body.addWidget(self._slider("Arrow size", "stream_arrow", 0.3, 3, 1))
        self.col.addWidget(self.stream_card)

        self.barb_card = C.Card("Barbs")
        self.barb_card.body.addWidget(self._slider("Density", "barb_density", 6, 40, 0,
                                                   "Barbs across the map"))
        self.barb_card.body.addWidget(self._slider("Length", "barb_length", 3, 10, 1))
        self.barb_card.body.addWidget(self._slider("Line width", "barb_width", 0.2, 2, 1))
        self.col.addWidget(self.barb_card)

    def _on_vector_style(self, key: str):
        if self._syncing:
            return
        self.layer.vector_style = key
        self._sync()
        self.styleChanged.emit()
        self.changed.emit()

    def _on_key_pos(self, _i: int):
        pos = self.key_pos.currentData()
        if pos == "custom":
            # Start from wherever the arrow is now, so choosing Custom doesn't move it.
            old = self.s.get("key_pos", "top right")
            if old in mr.KEY_POSITIONS:
                x, y = mr.KEY_POSITIONS[old][:2]
                self._set_many(key_pos="custom", key_x=x, key_y=y)
                return
        self._set("key_pos", pos)

    def _auto_key(self) -> str:
        if self.data is None or self.data.u is None:
            return "5 m/s"
        value = float(self.s.get("key_value") or mr.nice_key(self.data.u, self.data.v))
        from esdtools.core.unit_text import shown
        return mr.key_label(value, shown(self.data.units), {})

    def show_drawn_scale(self, scale) -> None:
        """(The Plot page, after drawing.) The arrow scale matplotlib worked
        out, shown in the Scale box while none is typed in."""
        self._drawn_scale = float(scale) if scale else None
        if not hasattr(self, "scale_field_v"):
            return
        if self.s.get("arrow_scale") or self.scale_field_v.hasFocus():
            return
        self.scale_field_v.set_auto(self._drawn_scale)

    def _sync_vector(self, s: Dict[str, Any]):
        style = self.layer.vector_style
        self.vstyle_seg.set_value(style)
        for key, w in getattr(self, "_vec_sliders", {}).items():
            if key in s:
                w.set_value(float(s[key]))
        arrows = style == "quiver"
        self.arrow_card.setVisible(arrows)
        self.key_card.setVisible(arrows)
        self.stream_card.setVisible(style == "streamlines")
        self.barb_card.setVisible(style == "barbs")
        shown = {1: arrows, 2: arrows, 3: style == "barbs"}
        for c, on in shown.items():
            lab, w = self.color_cells[c]
            lab.setVisible(on)
            w.setVisible(on)
            self.color_box._grid.setColumnStretch(c, 1 if on else 0)
        self.color_swatch.set_color(s.get("color") or "#1B2638")
        edge = s.get("edge_color")
        self.edge_swatch.set_color(edge or "none")
        flag = s.get("flag_color")
        self.flag_swatch.set_color(flag or (s.get("color") or "#1B2638"), auto=not flag)
        self.edge_width.set_value(float(s.get("edge_width") or 0))
        self.scale_field_v.set_or_auto(s.get("arrow_scale"), getattr(self, "_drawn_scale", None))
        self.hold_chip.set_checked_silent(bool(s.get("arrow_hold", False)))
        self.pivot_seg.set_value(s.get("arrow_pivot") or "tail")
        self.angles_seg.set_value(s.get("arrow_angles") or "uv")
        key_on = bool(s.get("key", True))
        self.key_chip.set_checked_silent(key_on)
        auto_key = None
        if self.data is not None and self.data.u is not None:
            try:
                auto_key = float(mr.nice_key(self.data.u, self.data.v))
            except (TypeError, ValueError):
                auto_key = None
        self.key_value.set_or_auto(s.get("key_value"), auto_key)
        if not self.key_text.hasFocus():
            self.key_text.setText(s.get("key_label") or mr.KEY_LABEL_DEFAULT)
        self.key_text.setPlaceholderText(self._auto_key())
        i = self.key_pos.findData(s.get("key_pos", "top right"))
        self.key_pos.setCurrentIndex(max(0, i))
        pos = s.get("key_pos", "top right")
        x, y = (mr.KEY_POSITIONS[pos][:2] if pos in mr.KEY_POSITIONS
                else (s.get("key_x", 0.93), s.get("key_y", 1.04)))
        self.key_x.set_value(float(x))
        self.key_y.set_value(float(y))
        self.key_size.set_value(float(s.get("key_size", 8)))
        key_color = s.get("key_color")
        self.key_color_swatch.set_color(key_color or (s.get("color") or "#1B2638"),
                                        auto=not key_color)
        key_text_color = s.get("key_text_color")
        self.key_text_color_swatch.set_color(key_text_color or "#000000", auto=not key_text_color)
        box_on = bool(s.get("key_box"))
        self.key_box_chip.set_checked_silent(box_on)
        self.key_box_fill.set_color(s.get("key_box_color") or "none")
        self.key_box_edge.set_color(s.get("key_box_edge") or "none")
        self.key_box_width.set_value(float(s.get("key_box_edge_width") or 0.0))
        self.key_box_pad.set_value(float(s.get("key_box_pad") if s.get("key_box_pad")
                                         is not None else 3.0))
        for w in (self.key_value, self.key_text, self.key_pos, self.key_x, self.key_y,
                  self.key_size, self.key_color_swatch, self.key_text_color_swatch,
                  self.key_box_chip):
            w.setEnabled(key_on)
        for w in (self.key_box_fill, self.key_box_edge, self.key_box_width, self.key_box_pad):
            w.setEnabled(key_on and box_on)
