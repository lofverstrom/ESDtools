"""
legend_settings.py

The legend's settings (render/legend.py) as one set of controls, used twice:
the Overlays tab's Legend card, and the window a layer's Legend card opens
(⚙ Legend). Both show the same settings, kept by the Overlays panel: a
change in either is shown in the other at once.

    Show: a button (off at first), which the host puts in its heading
    Where, x and y (always shown: where the legend is now, as the vector
    layers' reference arrow shows where it is; typing one places it there;
    on the Overlays tab's card, at its top: compact)
    Title                                    (the window only)
    Text size, Text color, Columns           (in thirds, names on the row above)
    Frame (a switch, on a row of its own)
    Fill, Edge, Width (the frame's)          (in thirds; shown while the frame is on)
    Box width (of the plot's), Padding, Between      (the window only)
    Key length, Key height (each entry's line or strip)   (the window only)
    Opacity (its number by its name, the slider the full width under them)
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.render import legend as lg
from esdtools.ui import studio as studio_ui

#: The label column's width (Where, Place).
LABEL_W = 56
#: The text size box: no wider than "48.0 pt" needs; Columns: two digits.
SIZE_W, COLS_W, PAD_W = 72, 44, 64


def _label_font(lab) -> QFont:
    """A label's font at the labels' size (studio_theme.LABEL's)."""
    font = QFont(lab.font())
    font.setPixelSize(int(studio_ui.studio().T.UI_FS))
    return font


class LegendSettings(QWidget):
    """The controls; `get()` gives the settings, `put(key, value)` changes
    one, `put_many({key: value})` several at once (one redraw)."""

    def __init__(self, get: Callable[[], Dict[str, Any]], put: Callable[[str, Any], None],
                 parent=None, put_many: Optional[Callable[[Dict[str, Any]], None]] = None,
                 compact: bool = False):
        """`compact`: the card's (the Overlays tab's) settings: Where, x and y
        left for the host to place (self.xy_row, not in this layout), and
        Box width, Padding, Between and the keys' sizes only in the window
        (⚙ Legend settings)."""
        super().__init__(parent)
        S = studio_ui.studio()
        self.C, self.T = S.C, S.T
        self._get, self._put = get, put
        self._put_many = put_many or (lambda values: [put(k, v) for k, v in values.items()])
        self._syncing = False
        #: Where the legend was last drawn: its top-left corner (axes fractions).
        self._drawn: Optional[Tuple[float, float]] = None
        C, T = self.C, self.T
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)

        # Show: a button, off at first. Not in this layout: the host puts it
        # in its heading (as Day & night's Show).
        self.show_chip = C.ToggleChip(
            "Show", False, "Show the legend: an entry for each layer with a Legend label "
            "(and, on a line plot of several lines, each line)", height=26)
        self.show_chip.setFixedWidth(84)
        self.show_chip.clicked.connect(lambda on: self._set("show", "auto" if on else "off"))

        self.loc = C.combo(list(lg.LOCATIONS), "best")
        self.loc.setToolTip("Where the legend goes: inside the plot (Best place: where it "
                            "covers the least), outside it, or At x, y")
        self.loc.currentIndexChanged.connect(lambda _i: self._on_loc())
        C.fit_popup_width(self.loc)

        # x and y: always shown, beside Where (names above). Where it is now
        # (worked out when it is drawn); typing one puts it there (At x, y).
        self.x_field = C.FloatField(0.02, -0.5, 1.5, decimals=2, width=PAD_W)
        self.y_field = C.FloatField(0.98, -0.5, 1.5, decimals=2, width=PAD_W)
        tip = ("The legend's top-left corner, as a share of the plot's width (x: 0 its "
               "left edge, 1 its right) and height (y: 0 the bottom, 1 the top); below 0 "
               "or above 1 is outside the plot. Shows where it is now; type a number to "
               "put it there.")
        for f in (self.x_field, self.y_field):
            f.setToolTip(tip)
            f.valueEdited.connect(lambda _v: self._place_at())
        # Where a little narrower, x and y a little wider (2 : 1 : 1 of the row).
        for f in (self.x_field, self.y_field):
            f.setMinimumWidth(56)
            f.setMaximumWidth(16777215)
            f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.loc.setMinimumWidth(0)
        self.loc.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.xy_row = self._named([("Where", self.loc, 2), ("x", self.x_field, 1),
                                   ("y", self.y_field, 1)])
        if not compact:
            col.addWidget(self.xy_row)

        self.title = QLineEdit()
        self.title.setFixedHeight(30)
        self.title.setStyleSheet(T.EDIT)
        self.title.setPlaceholderText("none")
        self.title.setToolTip("A title over the legend's entries (optional). \\n starts a "
                              "new line.")
        self.title.editingFinished.connect(lambda: self._set("title", self.title.text().strip()))
        # Title: its name above it, the box the column's full width (with
        # Symbols at its right: ui/symbols.py). Most legends have none: in
        # the window only (not the Overlays card).
        from esdtools.ui import symbols
        title_line = QWidget()
        tl = QHBoxLayout(title_line)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(8)
        tl.addWidget(self.title, 1)
        self.title_symbols = symbols.button([self.title])
        tl.addWidget(self.title_symbols)
        self.title_row = self._above("Title", title_line)
        if not compact:
            col.addWidget(self.title_row)

        # Text size, Columns and Text color; Frame, Fill and Edge: names above,
        # in one grid, so Text color is as wide as Fill and Edge and sits over
        # Edge, and Text size and Columns share the room over Frame and Fill.
        self.size = C.FloatField(12.0, 4.0, 48.0, decimals=1, suffix=" pt", width=SIZE_W)
        self.size.setToolTip("The legend's text size")
        self.size.valueEdited.connect(lambda v: self._set("font_size", float(v)))
        self.cols = C.FloatField(1, 1, 10, decimals=0, width=COLS_W)
        self.cols.setToolTip("Columns: entries side by side (1 a column, more for a row)")
        self.cols.valueEdited.connect(lambda v: self._set("ncol", int(v)))
        self.size.setMinimumWidth(COLS_W)
        self.size.setMaximumWidth(16777215)
        self.size.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cols.setFixedWidth(PAD_W)
        # The frame's line width, beside Edge.
        self.edge_width = C.FloatField(0.8, 0.0, 10.0, decimals=1, suffix=" pt", width=PAD_W)
        self.edge_width.setToolTip("The frame's line width")
        self.edge_width.valueEdited.connect(lambda v: self._set("edge_width", float(v)))
        self.text_color = C.ColorSwatch(30)
        self.text_color.setToolTip("The words' color (Default: the figure's text color)")
        self.text_color.clicked.connect(lambda: self._pick("text_color", "Legend text"))
        from esdtools.ui.widgets import Switch
        self.frame = Switch(True, "A box round the legend, filled with its background")
        self.frame.toggled.connect(lambda on: self._set("frame", bool(on)))
        frame_box = QWidget()
        fb = QHBoxLayout(frame_box)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.addWidget(self.frame, 0, Qt.AlignVCenter)
        fb.addStretch(1)
        frame_box.setFixedSize(56, 30)
        self.face = C.ColorSwatch(30)
        self.face.setToolTip("The box's fill (Default: the plot's background)")
        self.face.clicked.connect(lambda: self._pick("face", "Legend fill"))
        self.edge = C.ColorSwatch(30)
        self.edge.setToolTip("The box's edge (Default: the plot's frame color)")
        self.edge.clicked.connect(lambda: self._pick("edge", "Legend edge"))
        for sw in (self.text_color, self.face, self.edge):
            sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            sw.setMinimumWidth(60)
        # Text color, Size, Columns in thirds; Frame on a row of its own,
        # and while it is on, Fill, Edge and the frame's Width in thirds under
        # it: every box as wide as its neighbours, none too wide.
        for w in (self.size, self.cols, self.edge_width):
            w.setMinimumWidth(48)
            w.setMaximumWidth(16777215)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        boxes = QWidget()
        g = QGridLayout(boxes)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(3)
        # (the color first, then the text's size)
        for c, (name, w) in enumerate((("Text color", self.text_color), ("Size", self.size),
                                       ("Columns", self.cols))):
            g.addWidget(C.label(name, T.LABEL), 0, c)
            g.addWidget(w, 1, c)
            g.setColumnStretch(c, 1)
        col.addWidget(boxes)
        frame_line = QHBoxLayout()
        frame_line.setSpacing(10)
        frame_line.addWidget(frame_box)
        frame_line.addWidget(C.label("Frame: a box round the legend", T.LABEL))
        frame_line.addStretch(1)
        col.addLayout(frame_line)
        self.frame_rows = QWidget()
        g = QGridLayout(self.frame_rows)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(3)
        for c, (name, w) in enumerate((("Fill", self.face), ("Edge", self.edge),
                                       ("Width", self.edge_width))):
            g.addWidget(C.label(name, T.LABEL), 0, c)
            g.addWidget(w, 1, c)
            g.setColumnStretch(c, 1)
        col.addWidget(self.frame_rows)

        self.pad = C.FloatField(0.4, 0.0, 4.0, decimals=1, width=PAD_W)
        self.pad.setToolTip("Room between the box's edge and its entries, in text heights "
                            "(0.4: matplotlib's own)")
        self.pad.valueEdited.connect(lambda v: self._set("pad", float(v)))
        self.spacing = C.FloatField(0.5, 0.0, 4.0, decimals=1, width=PAD_W)
        self.spacing.setToolTip("Room between one entry and the next, in text heights")
        self.spacing.valueEdited.connect(lambda v: self._set("spacing", float(v)))
        # The box's width (0: as its entries need), its padding and the room
        # between entries; then each entry's key (its line or strip): length
        # and height.
        self.box_width = C.FloatField(0.0, 0.0, 300.0, decimals=0, suffix=" %", width=PAD_W)
        self.box_width.setToolTip("The legend's width as a share of the plot's (100 %: as "
                                  "wide as the plot, its entries spread across it). Auto "
                                  "(grey, 0): as wide as its entries need.")
        self.box_width.valueEdited.connect(lambda v: self._set("width", round(float(v) / 100.0,
                                                                            3)))
        self.key_length = C.FloatField(2.0, 0.2, 10.0, decimals=1, width=PAD_W)
        self.key_length.setToolTip("How long each entry's line (or colormap strip) is, in "
                                   "text heights (2: matplotlib's own)")
        self.key_length.valueEdited.connect(lambda v: self._set("key_length", float(v)))
        self.key_height = C.FloatField(0.7, 0.2, 5.0, decimals=1, width=PAD_W)
        self.key_height.setToolTip("How tall each entry's key (a colormap strip, a marker's "
                                   "room) is, in text heights (0.7: matplotlib's own)")
        self.key_height.valueEdited.connect(lambda v: self._set("key_height", float(v)))
        for f in (self.box_width, self.pad, self.spacing, self.key_length, self.key_height):
            f.setMinimumWidth(48)
            f.setMaximumWidth(16777215)
            f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.size_rows = [self._named([("Box width", self.box_width, 1),
                                       ("Padding", self.pad, 1), ("Between", self.spacing, 1)]),
                          self._named([("Key length", self.key_length, 1),
                                       ("Key height", self.key_height, 1)])]
        for row in self.size_rows:
            if compact:
                row.setVisible(False)          # (in ⚙ Legend settings)
            else:
                col.addWidget(row)

        # Opacity: its number by its name, the slider the full width under
        # them (as a layer's Colormap › Opacity).
        self.alpha = C.SliderField("Opacity", 0.85, 0.0, 1.0, decimals=2,
                                   tip="How solid the box's fill is: 0 clear, 1 solid")
        self.alpha.committed.connect(lambda v: self._set("alpha", float(v)))
        col.addWidget(self.alpha)
        self.show_values()

    # -- small builders --------------------------------------------------------------
    def _name(self, text: str):
        lab = self.C.label(text, self.T.LABEL)
        lab.setFixedWidth(LABEL_W)
        return lab

    def _row(self, text: str, *widgets, grow: bool = False):
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._name(text))
        for w in widgets:
            row.addWidget(w, 1 if grow else 0)
        if not grow:
            row.addStretch(1)
        return row

    def _above(self, text: str, widget) -> QWidget:
        """`widget` with its name on the line above, at its left edge."""
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        box.addWidget(self.C.label(text, self.T.LABEL))
        box.addWidget(widget)
        return holder

    def _named(self, parts, stretch: bool = False) -> QWidget:
        """Controls on one row, their names on the row above (as a layer's
        Colormap card: Missing data, Outline, Width): parts = [(name,
        widget, stretch)]; a name over a fixed one is as wide as it."""
        C, T = self.C, self.T
        holder = QWidget()
        grid = QGridLayout(holder)                 # (each name over its control's left edge)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        for c, (text, widget, grow) in enumerate(parts):
            name = C.label(text, T.LABEL)
            if not grow:
                # As wide as the control, or as its name if that is wider
                # (the control at its left).
                w = widget.maximumWidth()
                w = w if 0 < w < 2000 else 72
                try:
                    w = max(w, int(QFontMetrics(_label_font(name)).horizontalAdvance(text)) + 4)
                except Exception:              # noqa: BLE001 - (a stand-in Qt) as it is
                    pass
                name.setFixedWidth(w)
                if w > widget.maximumWidth():
                    slot = QWidget()
                    slot.setFixedWidth(w)
                    lay = QHBoxLayout(slot)
                    lay.setContentsMargins(0, 0, 0, 0)
                    lay.addWidget(widget)
                    lay.addStretch(1)
                    widget = slot
            grid.addWidget(name, 0, c)
            grid.addWidget(widget, 1, c)
            grid.setColumnStretch(c, int(grow))
        if stretch:
            grid.setColumnStretch(len(parts), 1)
        return holder

    # -- values ------------------------------------------------------------------
    def _set(self, key: str, value: Any) -> None:
        if not self._syncing:
            self._put(key, value)

    def _on_loc(self) -> None:
        if self._syncing:
            return
        loc = self.loc.currentData()
        if loc == "manual":
            # Start from where it is now, so choosing At x, y doesn't move it.
            x, y = self._drawn or (self.x_field.value(), self.y_field.value())
            self._put_many({"loc": "manual", "x": round(float(x), 2),
                            "y": round(float(y), 2)})
        else:
            self._put("loc", loc)

    def _place_at(self) -> None:
        """X or Y typed: the legend goes there (Where: At x, y)."""
        if not self._syncing:
            self._put_many({"loc": "manual", "x": float(self.x_field.value()),
                            "y": float(self.y_field.value())})

    def _pick(self, key: str, title: str) -> None:
        start = self._get().get(key) or {"text_color": "#1B2638", "face": "#FFFFFF",
                                         "edge": "#C9D2DE"}[key]
        color = studio_ui.pick_color(start, title, self, allow_auto=True)
        if color is None:
            return
        self._set(key, color if color.startswith("#") or color == "none" else None)

    def show_drawn(self, corner: Optional[Tuple[float, float]]) -> None:
        """Where the legend was drawn (its top-left corner, or None): shown
        in x and y unless it is placed At x, y (then they show those)."""
        self._drawn = (float(corner[0]), float(corner[1])) if corner else None
        self.show_values()

    def show_values(self) -> None:
        """Show the settings as they are (after a change here or elsewhere)."""
        v = lg.settings({"legend": self._get()})
        self._syncing = True
        try:
            self.show_chip.set_checked_silent(v["show"] != "off")
            self.loc.setCurrentIndex(max(0, self.loc.findData(v["loc"])))
            x, y = ((float(v["x"]), float(v["y"])) if v["loc"] == "manual" or not self._drawn
                    else self._drawn)
            for field, value in ((self.x_field, x), (self.y_field, y)):
                if not field.hasFocus():
                    field.set_value(round(value, 2))
            if not self.title.hasFocus():
                self.title.setText(str(v["title"] or ""))
            self.size.set_value(float(v["font_size"] or 12.0))
            self.cols.set_value(int(v["ncol"] or 1))
            self.frame.setChecked(bool(v["frame"]))
            self.frame_rows.setVisible(bool(v["frame"]))
            self.pad.set_value(float(v["pad"]))
            self.spacing.set_value(float(v["spacing"]))
            self.edge_width.set_value(float(v["edge_width"]))
            w = float(v["width"] or 0.0)
            self.box_width.set_or_auto(round(w * 100.0) if w > 0 else None, 0.0)
            self.key_length.set_value(float(v["key_length"]))
            self.key_height.set_value(float(v["key_height"]))
            self.alpha.set_value(float(v["alpha"] if v["alpha"] is not None else 0.85))
            for sw, key, default in ((self.text_color, "text_color", "#1B2638"),
                                     (self.face, "face", "#FFFFFF"),
                                     (self.edge, "edge", "#C9D2DE")):
                sw.set_color(v[key] or default, auto=not v[key])
        finally:
            self._syncing = False


class LegendDialog(QDialog):
    """The legend's settings in a window of their own (from a layer's Legend
    card): the same settings as the Overlays tab's Legend card, kept in step."""

    def __init__(self, get, put, parent=None, put_many=None):
        super().__init__(parent)
        self.setWindowTitle("Legend settings")
        self.setModal(False)
        S = studio_ui.studio()
        self.setStyleSheet(S.T.APP)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 16)
        col.setSpacing(10)
        self.settings = LegendSettings(get, put, self, put_many=put_many)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(S.C.label("The same settings as the Overlays tab's Legend card. "
                                 "Its entries: each layer's Legend label.",
                                 S.T.LABEL_SMALL, wrap=True), 1)
        head.addWidget(self.settings.show_chip, 0, Qt.AlignTop)
        col.addLayout(head)
        col.addWidget(self.settings)
        done = S.C.primary_button("Done", self.close)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(done)
        col.addLayout(row)
        self.setMinimumWidth(400)
        self.setAttribute(Qt.WA_DeleteOnClose, False)

    def showEvent(self, event):
        # Enter in a box only commits it: no button is the window's default
        # (the first one, Text color, opened its color grid on Enter).
        studio_ui.studio().C.enter_stays_in_fields(self)
        super().showEvent(event)
