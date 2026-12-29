"""
label_settings.py

The Map tab's ⚙ Labels window (beside Gridline labels, in the Shape, frame
& labels card): every setting of the gridline labels, wherever they go
(round the edge, inside the map, on chosen lines, placed by hand), and the
figure's background round the map. Kept in the map's content
(maps/codegen.py: label_spec, edge_spec), so it is saved with a plot or a
view. Two columns of groups, each under its name and a line:

    NUMBERS                               ROUND THE EDGE      (Edges only)
    Longitudes   [120°W] [240°]           Sides  [Left][Right][Top][Bottom]
    Latitudes    [30°S]  [-30°]           Gap    Longitudes [5 pt]  Latitudes [6 pt]
    TEXT                                  PLACED BY HAND      (By hand only)
    Size  [8 pt]   Color [  ]             A click places  [Nearest][Latitude][Longitude]
    Style [Bold] [Italic]                 Keeps to        [Gridline][Crossing][Anywhere]
    Font  [Sans] [Serif] [Mono]           Gridlines every [10°]
    BEHIND EACH LABEL                     DRAWING ORDER
    Behind [Automatic] [None]             Layer order [7]  (higher: on top)
           [Halo]      [Box]              FIGURE
    Fill [  ]  Edge [  ]                  Background [  ] round the map
    Edge width [0.5 pt]       (Halo: Halo width [3 pt])
    Opacity ───●──── 0.75
    [Reset labels]                                               [Close]

A group that doesn't apply to where the labels go now is greyed out (and
says when it does).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from esdtools.ui import studio as studio_ui

#: How wide a color chip is here: wide enough for its color's code
#: ("#1B2638", "Default", "Transparent").
CHIP_W = 112
#: The names' column: as wide as the longest name ("Gridlines every").
NAME_W = 118


class LabelSettingsDialog(QDialog):
    """See the module. `set_label(key, value)` and `set_edge(key, value)`
    change the map; `reset()` puts every label setting back; sync(content)
    shows it."""

    def __init__(self, content: Dict[str, Any], set_label: Callable[[str, Any], None],
                 set_edge: Callable[[str, Any], None], parent=None,
                 reset: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        S = studio_ui.studio()
        self.C, self.T, self.cg, self.D = S.C, S.T, S.cg, S.D
        C, T = self.C, self.T
        self.setWindowTitle("Gridline labels")
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(900)
        self._set_label, self._set_edge = set_label, set_edge
        self._content = content
        self._syncing = False
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)
        root.addWidget(C.label("Every setting of the gridline labels. Groups that don't "
                               "apply to where the labels go now (the card's Edges, Inside, "
                               "On lines or By hand) are greyed out.", T.LABEL_SMALL,
                               wrap=True))
        cols = QHBoxLayout()
        cols.setSpacing(28)
        left, right = QVBoxLayout(), QVBoxLayout()
        for c in (left, right):
            c.setSpacing(8)
        cols.addLayout(left, 1)
        cols.addLayout(right, 1)
        root.addLayout(cols)

        # -- numbers -------------------------------------------------------------
        grid = self._group(left, "NUMBERS")
        self.lon_seg = C.Segmented([("120°W", "ew"), ("240°", "360")], "ew", height=30,
                                   equal=True,
                                   tips=["Longitudes east and west of Greenwich, to 180°",
                                         "Longitudes from 0° to 360° east"])
        self.lon_seg.changed.connect(lambda v: self._label("lon_format", v))
        self._row(grid, 0, "Longitudes", self.lon_seg)
        self.lat_seg = C.Segmented([("30°S", "ns"), ("-30°", "signed")], "ns", height=30,
                                   equal=True,
                                   tips=["Latitudes north and south of the Equator",
                                         "Latitudes as numbers, south negative"])
        self.lat_seg.changed.connect(lambda v: self._label("lat_format", v))
        self._row(grid, 1, "Latitudes", self.lat_seg)

        # -- text ------------------------------------------------------------------
        grid = self._group(left, "TEXT")
        cg = self.cg
        self.size = C.FloatField(8.0, cg.LABEL_SIZE_MIN, cg.LABEL_SIZE_MAX, decimals=1,
                                 suffix=" pt", width=84)
        self.size.setToolTip("How big the labels' words are, in points")
        self.size.valueEdited.connect(lambda v: self._label("size", round(float(v), 1)))
        self.color = self._chip("The words' color. Dashed: the map style's own (Reset to "
                                "default in the picker goes back to it).",
                                lambda: self._pick("color", "Label color", label=True,
                                                   auto=True))
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.size)
        line.addWidget(C.label("Color", T.LABEL_SMALL))
        line.addWidget(self.color)
        line.addStretch(1)
        self._row(grid, 0, "Size", line)
        self.bold = C.ToggleChip("Bold", False, "Bold words", height=30)
        self.bold.toggled.connect(lambda on: self._label("weight", "bold" if on else "normal"))
        self.italic = C.ToggleChip("Italic", False, "Slanted words", height=30)
        self.italic.toggled.connect(lambda on: self._label("style",
                                                           "italic" if on else "normal"))
        line = QHBoxLayout()
        line.setSpacing(8)
        for w in (self.bold, self.italic):
            w.setMinimumWidth(80)
            line.addWidget(w)
        line.addStretch(1)
        self._row(grid, 1, "Style", line)
        self.family = C.Segmented(list(cg.LABEL_FAMILIES), "sans-serif", height=30,
                                  equal=True, tips=["Plain letters (as these)",
                                                    "Letters with serifs (as in a book)",
                                                    "Every letter as wide (as a typewriter)"])
        self.family.changed.connect(lambda v: self._label("family", v))
        self._row(grid, 2, "Font", self.family)

        # -- behind each label -------------------------------------------------------
        grid = self._group(left, "BEHIND EACH LABEL")
        self.box_seg = C.Segmented(
            [("Automatic", "auto"), ("None", "none"), ("Halo", "halo"), ("Box", "box")],
            "auto", height=30, columns=2,
            tips=["A box behind the labels on the map (Inside, On lines, By hand), "
                  "nothing behind those round the edge",
                  "Nothing behind the labels",
                  "An outline of the fill color round each letter",
                  "A small box behind each label"])
        self.box_seg.changed.connect(lambda v: self._label("box", v))
        self._row(grid, 0, "Behind", self.box_seg)
        self.fill = self._chip("The halo's or box's fill. Dashed: the map's paper color.",
                               lambda: self._pick("box_color", "Label fill", label=True,
                                                  auto=True))
        self.edge = self._chip("The box's edge. Dashed: none.",
                               lambda: self._pick("box_edge", "Label box edge", label=True,
                                                  auto=True))
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.fill)
        line.addWidget(C.label("Edge", T.LABEL_SMALL))
        line.addWidget(self.edge)
        line.addStretch(1)
        self._row(grid, 1, "Fill", line)
        # One width row: the box's edge's, or with Halo the halo's.
        self.edge_width = C.FloatField(0.5, 0.0, 5.0, decimals=1, suffix=" pt", width=84)
        self.edge_width.setToolTip("How thick the box's edge is")
        self.edge_width.valueEdited.connect(lambda v: self._label("box_edge_width",
                                                                  round(v, 2)))
        self.halo_width = C.FloatField(3.0, 0.1, 20.0, decimals=1, suffix=" pt", width=84)
        self.halo_width.setToolTip("How wide the halo is round each letter")
        self.halo_width.valueEdited.connect(lambda v: self._label("halo_width", round(v, 2)))
        line = QHBoxLayout()
        line.addWidget(self.edge_width)
        line.addWidget(self.halo_width)
        line.addStretch(1)
        self._row(grid, 2, "Edge width", line)
        self.width_name = grid.itemAtPosition(2, 0).widget()
        self.alpha = C.SliderField("", 0.75, 0.0, 1.0, decimals=2, inline=True,
                                   tip="How solid the box or halo is (0: see-through)")
        self.alpha.name.setVisible(False)
        self.alpha.committed.connect(lambda v: self._label("box_alpha", round(v, 2)))
        self._row(grid, 3, "Opacity", self.alpha)
        self.behind_rows = [self.fill, self.edge, self.edge_width, self.halo_width, self.alpha]
        left.addStretch(1)

        # -- round the edge ----------------------------------------------------------
        self.edge_group, grid = self._group(right, "ROUND THE EDGE", note="(Edges only)",
                                            box=True)
        sides = QHBoxLayout()
        sides.setSpacing(6)
        self.sides: Dict[str, Any] = {}
        for side, title in cg.LABEL_SIDES:
            chip = C.ToggleChip(title, True, f"Labels along the map's {side} edge", height=30)
            chip.clicked.connect(lambda on, sd=side: self._on_side(sd, on))
            sides.addWidget(chip, 1)
            self.sides[side] = chip
        self._row(grid, 0, "Sides", sides)
        self.pad_lon = C.FloatField(5.0, cg.LABEL_PAD_MIN, cg.LABEL_PAD_MAX, decimals=1,
                                    suffix=" pt", width=84)
        self.pad_lon.setToolTip("The gap between the map and the longitude labels along its "
                                "top and bottom")
        self.pad_lon.valueEdited.connect(lambda v: self._label("pad_lon", round(v, 1)))
        self.pad_lat = C.FloatField(6.0, cg.LABEL_PAD_MIN, cg.LABEL_PAD_MAX, decimals=1,
                                    suffix=" pt", width=84)
        self.pad_lat.setToolTip("The gap between the map and the latitude labels along its "
                                "left and right sides")
        self.pad_lat.valueEdited.connect(lambda v: self._label("pad_lat", round(v, 1)))
        line = QHBoxLayout()
        line.setSpacing(8)
        for text, w in (("Longitudes", self.pad_lon), ("Latitudes", self.pad_lat)):
            line.addWidget(C.label(text, T.LABEL_SMALL))
            line.addWidget(w)
        line.addStretch(1)
        self._row(grid, 1, "Gap", line)

        # -- placed by hand -----------------------------------------------------------
        self.hand_group, grid = self._group(right, "PLACED BY HAND", note="(By hand only)",
                                            box=True)
        self.hand_axis = C.Segmented([("Nearest", ""), ("Latitude", "lat"),
                                      ("Longitude", "lon")], "", height=30, equal=True,
                                     tips=["The latitude or longitude of the gridline nearest "
                                           "the click", "Always a latitude (a parallel's)",
                                           "Always a longitude (a meridian's)"])
        self.hand_axis.changed.connect(lambda v: self._label("hand_axis", v))
        self._row(grid, 0, "A click places", self.hand_axis)
        self.hand_snap = C.Segmented([("Gridline", "line"), ("Crossing", "corner"),
                                      ("Anywhere", "none")], "line", height=30, equal=True,
                                     tips=["On its gridline, anywhere along it",
                                           "Where two gridlines cross",
                                           "Where it is put (no snapping)"])
        self.hand_snap.changed.connect(lambda v: self._label("hand_snap", v))
        self._row(grid, 1, "Keeps to", self.hand_snap)
        self.hand_step = C.FloatField(10.0, 0.5, 90.0, decimals=1, suffix="°", width=84)
        self.hand_step.setToolTip("How far apart the gridlines a label keeps to are")
        self.hand_step.valueEdited.connect(lambda v: self._label("hand_step", round(v, 2)))
        line = QHBoxLayout()
        line.addWidget(self.hand_step)
        line.addStretch(1)
        self._row(grid, 2, "Gridlines every", line)

        # -- drawing order ---------------------------------------------------------------
        grid = self._group(right, "DRAWING ORDER")
        self.zorder = C.FloatField(7.0, 0.0, 100.0, decimals=1, width=84)
        self.zorder.setToolTip("The labels' place in the drawing order (matplotlib's "
                               "zorder): higher is drawn on top")
        self.zorder.valueEdited.connect(lambda v: self._label("zorder", round(v, 2)))
        line = QHBoxLayout()
        line.addWidget(self.zorder)
        line.addStretch(1)
        self._row(grid, 0, "Layer order", line)
        grid.addWidget(C.label("A number, decimals allowed: higher is drawn on top. 7 (the "
                               "usual): over everything, a frame too; 2: under the "
                               "coastlines (3) and contour lines (2.6).", T.LABEL_SMALL,
                               wrap=True), 1, 1)

        # -- figure ------------------------------------------------------------------
        grid = self._group(right, "FIGURE")
        self.figure = self._chip("The figure's background round the map (titles, labels "
                                 "and colorbars sit on it). Dashed: the map style's own.",
                                 lambda: self._pick("figure_color", "Figure background",
                                                    label=False, auto=True))
        line = QHBoxLayout()
        line.addWidget(self.figure)
        line.addWidget(C.label("round the map", T.LABEL_SMALL))
        line.addStretch(1)
        self._row(grid, 0, "Background", line)
        right.addStretch(1)

        foot = QHBoxLayout()
        self.reset_btn = C.ghost_button("Reset labels", lambda: reset() if reset else None,
                                        "Every setting here back to its default (the labels "
                                        "placed by hand stay)", height=30)
        C.danger_style(self.reset_btn)
        self.reset_btn.setVisible(reset is not None)
        foot.addWidget(self.reset_btn)
        foot.addStretch(1)
        foot.addWidget(C.ghost_button("Close", self.accept, height=30))
        root.addLayout(foot)
        self.sync(content)

    # -- builders ---------------------------------------------------------------------
    def _group(self, col, title: str, note: str = "", box: bool = False):
        """A group: its name (and when it applies) over a line, then a grid
        of rows. Returns the grid, or (holder, grid) when `box`."""
        from esdtools.ui.widgets import divider
        C, T = self.C, self.T
        holder = QWidget()
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(0, 6, 0, 2)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(C.label(title, T.SECTION))
        if note:
            head.addWidget(C.label(note, T.LABEL_SMALL))
        head.addStretch(1)
        lay.addLayout(head)
        lay.addWidget(divider())
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        col.addWidget(holder)
        return (holder, grid) if box else grid

    def _row(self, grid, row: int, name: str, what) -> None:
        lab = self.C.label(name, self.T.LABEL)
        lab.setFixedWidth(NAME_W)
        grid.addWidget(lab, row, 0)
        if isinstance(what, QWidget):
            grid.addWidget(what, row, 1)
        else:
            grid.addLayout(what, row, 1)

    def _chip(self, tip: str, slot):
        sw = self.C.ColorSwatch(30)
        sw.setFixedWidth(CHIP_W)
        sw.setToolTip(tip)
        sw.clicked.connect(lambda _=False: slot())
        return sw

    # -- changes ----------------------------------------------------------------------
    def _label(self, key: str, value):
        if not self._syncing:
            self._set_label(key, value)

    def _on_side(self, side: str, on: bool):
        sides = dict(self.cg.label_spec(self._content)["sides"])
        sides[side] = bool(on)
        self._label("sides", sides)

    def _pick(self, key: str, title: str, label: bool, auto: bool):
        c = self._content
        pal = self.cg.palette(c)
        spec = self.cg.label_spec(c) if label else self.cg.edge_spec(c)
        fallback = {"figure_color": pal["figure"], "color": pal["label"]}.get(key, pal["paper"])
        now = spec.get(key) or fallback
        color = studio_ui.pick_color(now, title, self, allow_auto=auto, allow_none=True)
        if color is None:
            return
        value = None if color in (self.D.ColorPickerDialog.AUTO, "none") else color
        if value is not None and not str(value).startswith("#"):
            return
        (self._set_label if label else self._set_edge)(key, value)

    def sync(self, content: Dict[str, Any]) -> None:
        self._content = content
        cg = self.cg
        ls, edge, pal = cg.label_spec(content), cg.edge_spec(content), cg.palette(content)
        self._syncing = True
        try:
            self.lon_seg.set_value(ls["lon_format"])
            self.lat_seg.set_value(ls["lat_format"])
            self.size.set_value(ls["size"])
            self.color.set_color(ls["color"] or pal["label"], auto=not ls["color"])
            self.bold.set_checked_silent(ls["weight"] == "bold")
            self.italic.set_checked_silent(ls["style"] == "italic")
            self.family.set_value(ls["family"])
            self.box_seg.set_value(ls["box"])
            self.fill.set_color(ls["box_color"] or pal["paper"], auto=not ls["box_color"])
            self.edge.set_color(ls["box_edge"] or "none")
            self.edge_width.set_value(ls["box_edge_width"])
            self.halo_width.set_value(ls["halo_width"])
            halo = ls["box"] == "halo"
            self.edge_width.setVisible(not halo)
            self.halo_width.setVisible(halo)
            self.width_name.setText("Halo width" if halo else "Edge width")
            self.alpha.set_value(ls["box_alpha"])
            for side, chip in self.sides.items():
                chip.set_checked_silent(ls["sides"][side])
            self.pad_lon.set_value(ls["pad_lon"])
            self.pad_lat.set_value(ls["pad_lat"])
            self.hand_axis.set_value(ls["hand_axis"])
            self.hand_snap.set_value(ls["hand_snap"])
            self.hand_step.set_value(ls["hand_step"])
            self.zorder.set_value(ls["zorder"])
            self.figure.set_color(edge["figure_color"] or pal["figure"],
                                  auto=not edge["figure_color"])
            plain = ls["box"] == "none"
            for w in self.behind_rows:
                w.setEnabled(not plain)
            self.edge_group.setEnabled(ls["place"] == "edges")
            self.hand_group.setEnabled(ls["place"] == "hand")
        finally:
            self._syncing = False
