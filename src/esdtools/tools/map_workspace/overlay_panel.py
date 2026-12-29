"""
overlay_panel.py

The Plot page's Overlays tab, laid out like the Map and layer tabs (Projection
Studio's cards, chips, sliders and color swatches):

* ADD TO THE MAP: a tool for each kind of item. Rectangle, oval, polygon and
  line are drawn on the map as in Projection Studio (drag, or click corner by
  corner); a marker or a text is placed with one click; an arrow or a circle
  is dragged out from its tail or center. "Add at the middle" puts one in
  the middle of the view, to type its coordinates instead.
* ON THE MAP: every item, first drawn lowest; hide, duplicate, reorder and
  delete them.
* The selected item: its name, where it is (typed coordinates, or a table of
  corners for lines and polygons) and how it looks. The map shows handles for
  it at the same time, so it can be dragged into place instead: see
  canvas.PlotCanvas.
* CITIES and DAY & NIGHT: Projection Studio's own overlays, with its own
  windows for the details (they are part of the map, so they go with the
  map to Projection Studio and back).

The items themselves are plain dicts (overlays.py); this panel owns the list
and says when it changed. No drawing happens here.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QSizePolicy, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from esdtools.render import overlays as ov
from esdtools.ui import studio as studio_ui

#: The tools, in the order of the ADD card (three to a row).
TOOLS = (
    ("marker", "Click the map to place a marker"),
    ("text", "Click the map to place a text label"),
    ("arrow", "Drag on the map from the arrow's tail to its head"),
    ("line", "Click on the map to add points; double-click or press Enter to finish"),
    ("polygon", "Click on the map to add corners; double-click, press Enter or click "
                "the first corner to finish"),
    ("rect", "Drag on the map to draw a rectangle"),
    ("ellipse", "Drag on the map to draw an oval (hold ⇧ for a round one)"),
    ("circle", "Drag on the map from the center outward: a true circle, in km"),
    ("gridlabel", "Click the map to place a gridline label: it snaps to the nearest "
                  "gridline and says its latitude or longitude"),
)
#: Tools the map knows by another's name: a gridline label is placed with a
#: click, as a text is (then add_drawn makes it a gridline label).
CANVAS_TOOL = {"gridlabel": "text"}
TOOL_NOTES = {
    "": "Pick a tool, then click or drag on the map. Or add an item in the middle of "
        "the map and type where it goes:",
    "marker": "Click the map where the marker goes. Esc cancels.",
    "text": "Click the map where the text goes, then type it below. Esc cancels.",
    "arrow": "Drag from the tail to the head (or click both). Esc cancels.",
    "line": "Click to add points; double-click or Enter finishes. ⌫ undoes a point.",
    "polygon": "Click to add corners; double-click, Enter or the first corner "
               "finishes.",
    "rect": "Drag on the map to draw it. Esc cancels.",
    "ellipse": "Drag on the map to draw it (⇧ for a round one). Esc cancels.",
    "circle": "Drag from the center outward (or click the center, then the edge).",
    "gridlabel": "Click the map where a gridline label goes: it snaps to the nearest "
                 "gridline (latitude or longitude) and says its value. Drag it along the "
                 "line to move it. Esc cancels.",
}
#: The region tools of FIND EXTREMES: drawn like the shapes, but they put
#: markers on the highest or lowest values inside instead.
FIND_TOOLS = (
    ("rect", "Drag a rectangle around the region to search"),
    ("ellipse", "Drag an oval around the region to search (⇧ for a round one)"),
    ("circle", "Drag from the center outward: search within that many km"),
    ("polygon", "Click the corners of the region to search; double-click, Enter or "
                "the first corner finishes"),
)
FIND_INTRO = {
    "map": ("Draw a region on the map: markers go on the highest or lowest values of a "
            "plotted layer inside it, and carry the value."),
    "plot": ("Drag a box on the plot, or search all of it: markers go on the highest or "
             "lowest values of a plotted layer, and carry the value."),
}
#: The most extremes marked on a Section or Hovmöller.
MAX_MARKS = 100


def normalize_marks(marks: Any) -> List[Dict[str, Any]]:
    """Marks on a Section or Hovmöller, checked: {"x", "y", "kind": max |
    min, "value", "units", "layer", "name", "label"} (bad ones dropped)."""
    import math
    out: List[Dict[str, Any]] = []
    for m in marks if isinstance(marks, list) else []:
        if not isinstance(m, dict):
            continue
        try:
            x, y = float(m.get("x")), float(m.get("y"))
            value = float(m.get("value", float("nan")))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        out.append({"x": x, "y": y, "kind": "min" if m.get("kind") == "min" else "max",
                    "value": value, "units": str(m.get("units") or ""),
                    "layer": str(m.get("layer") or ""), "name": str(m.get("name") or ""),
                    "label": str(m.get("label") or "")})
        if len(out) >= MAX_MARKS:
            break
    return out


FIND_NOTE = ("Draw the region on the map. Markers go on the extremes of the chosen layer "
             "inside it; the region itself isn't kept. Esc cancels.")
#: Find extremes: how maxima and minima are marked.
FIND_LOOK = {"max": {"marker": "^", "color": "#E4572E"},
             "min": {"marker": "v", "color": "#2E6FE4"}}
LABEL_W = 78
#: Find extremes: the boxes two to a row.
FIND_FIELD_W = 84
PROMINENCE_EXAMPLE = (
    "Prominence, for example: a 1030 hPa high joined to a 1036 hPa high by a ridge "
    "whose lowest point is 1024 hPa stands 6 hPa above it. Prominence 4 keeps it as a "
    "high of its own; 10 leaves it out as part of the bigger one. Empty: no limit.")
#: A signal's own arguments must not land in a lambda's defaults (Qt passes
#: `checked` to the first parameter it finds): lambdas wired to `clicked`
#: take it explicitly, as `_c`.


def _parse_deg(text: str, lo: float, hi: float) -> Optional[float]:
    """'12.5', '-3', '40W', '12.5 S', '55°N' -> degrees, or None."""
    t = text.strip().replace("°", "").replace(",", ".")
    m = re.fullmatch(r"([-+]?\d*\.?\d+)\s*([NnSsEeWw]?)", t)
    if not m:
        return None
    v = float(m.group(1))
    if m.group(2).upper() in ("S", "W"):
        v = -abs(v)
    return v if lo <= v <= hi else None


class OverlaysPanel(QWidget):
    """The Overlays settings tab. Owns the item list; see the module doc."""

    #: The items changed (read them with items()).
    changed = Signal()
    #: Another item (or none) is selected.
    selectionChanged = Signal()
    #: Switch a tool on (a kind) or off ("").
    toolRequested = Signal(str)
    #: New lines, polygons and arrows follow great circles (or not).
    greatDefaultChanged = Signal(bool)
    #: A change to the map's own content (cities, day and night):
    #: (content key, dotted for nesting, or "content" with {key: value}, value, commit).
    contentChanged = Signal(str, object, bool)
    message = Signal(str)
    #: "Section along it" on a Line: its points [[lon, lat], ...] (a Section
    #: along the path, core/path_section.py).
    sectionRequested = Signal(object)
    #: The legend's settings changed (Legend card): the figure is drawn again.
    legendChanged = Signal()
    #: The Standard regions card changed (read them with regions_options()).
    regionsChanged = Signal()
    #: Find extremes on a Section or Hovmöller: drag a box on the plot (on/off).
    plotBoxRequested = Signal(bool)
    #: ... or search the whole plot (the page answers with find_in_plot).
    wholePlotRequested = Signal()
    #: The marks on a Section or Hovmöller changed (read them with marks()).
    marksChanged = Signal()
    #: The map's Grid label tool switched on or off (the Map tab's By hand).
    gridToolChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        S = studio_ui.studio()
        self.S, self.T, self.C, self.cg = S, S.T, S.C, S.cg
        self._items: List[Dict[str, Any]] = []
        self._sel = -1
        self._tool = ""
        self._center: Callable[[], Tuple[float, float]] = lambda: (0.0, 0.0)
        self._content: Dict[str, Any] = copy.deepcopy(self.cg.default_state()["content"])
        self._zone = "local"
        self.city_dialog = None
        self.night_dialog = None
        self._syncing = False
        self._built_for = -1
        self.great_default = False
        #: The Grid label tool is on (the map is told "text": CANVAS_TOOL), and
        #: how far apart the gridlines it snaps to are.
        self._grid_tool = False
        self.grid_step = 10.0
        #: How grid labels are made and look (the Map tab's By hand:
        #: grid_label_settings.GridLabelsBox, which changes it in place).
        from esdtools.tools.map_workspace.grid_label_settings import DEFAULT_LOOK
        self.grid_look: Dict[str, Any] = dict(DEFAULT_LOOK)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Always there: the tab is the same width whether it is long enough to
        # scroll or not (folded boxes made it jump).
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        inner = QWidget()
        inner.setObjectName("sidebar")
        self.col = QVBoxLayout(inner)
        self.col.setContentsMargins(0, 4, 12, 8)       # room for the scrollbar
        self.col.setSpacing(12)
        self._fields: Callable[[], List[Tuple[str, Any]]] = lambda: []
        self._find_tool = ""
        #: Extremes marked on a Section or Hovmöller (in the plot's own x, y).
        self._marks: List[Dict[str, Any]] = []
        # Reset overlays (red, at the top): every setting of this tab back to
        # its default, after asking (as a layer's Reset layer).
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)                     # (as every tab's top row)
        head.addWidget(self.C.label("Overlays", self.T.LABEL_STRONG), 1)
        self.reset_btn = self.C.ghost_button(
            "Reset overlays", lambda _c=False: self.reset_all(),
            "Every overlay off the map (the gridline labels placed by hand stay: they are "
            "the Map tab's), the legend, cities and day & night back to their defaults "
            "(you are asked first)", height=28, pad_x=12)
        self.reset_btn.setStyleSheet(self.T.ghost_qss(font_size=self.T.BUTTON_FS, pad_x=12))
        self.C.danger_style(self.reset_btn)
        self.C.fit_text(self.reset_btn, 12)
        # (shown in the deck above: SETTINGS FOR ... Reset overlays; Fold all here)
        self.reset_btn.setParent(self)
        self.reset_btn.hide()
        # Lock overlays (ui/locks.py): the settings here greyed and nothing on
        # the map to move, beside Fold all.
        from esdtools.ui import locks
        self.lock_chip = locks.lock_button(
            "Lock overlays",
            "Keep the overlays as they are: the settings here greyed, nothing on the map "
            "to choose or move. A padlock shows on Overlays above while they are locked. "
            "A right-click on Overlays above does it too.")
        head.addWidget(self.lock_chip, 0, Qt.AlignTop)
        self._head_row = head
        self.col.addLayout(head)
        self._build_legend()                   # (first: the figure's own, map or not)
        self._build_add()
        self._build_find()
        self._build_list()
        self.editor = self.C.Card("Selected")
        self.editor.body.setSpacing(8)
        self.col.addWidget(self.editor)
        self.editor_box = QVBoxLayout()
        self.editor_box.setSpacing(8)
        self.editor.body.addLayout(self.editor_box)
        self._build_cities()
        self._build_night()
        self._build_regions()
        self._build_inset()
        self.col.addStretch(1)
        from esdtools.ui import folding           # Settings › Plot page › Cards
        self.folds = folding.attach("overlays", self.col, head=self._head_row)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.setStyleSheet(self.T.APP)
        self._refresh_list()
        self._rebuild_editor()

    # ======================================================================
    # Small builders
    # ======================================================================
    def _small(self, text: str, slot, tip: str = "", height: int = 28) -> Any:
        C, T = self.C, self.T
        b = C.ghost_button(text, None, tip, height=height, pad_x=8)
        b.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=8))
        C.fit_text(b, 8)
        b.clicked.connect(lambda _c=False: slot())
        return b

    def _row(self, text: str, *widgets, stretch: bool = True) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = self.C.label(text, self.T.LABEL)
        lab.setFixedWidth(LABEL_W)
        row.addWidget(lab)
        for w in widgets:
            if isinstance(w, str):
                row.addWidget(self.C.label(w, self.T.LABEL_SMALL))
            elif hasattr(w, "addWidget") and not isinstance(w, QWidget):
                row.addLayout(w)
            else:
                row.addWidget(w)
        if stretch:
            row.addStretch(1)
        return row

    def _heading(self, card, title: str, button=None) -> None:
        head = QHBoxLayout()
        head.addWidget(self.C.label(title, self.T.SECTION), 1)
        if button is not None:
            head.addWidget(button)
        card.body.addLayout(head)

    # ======================================================================
    # ADD TO THE MAP
    # ======================================================================
    def _build_add(self):
        C, T = self.C, self.T
        card = C.Card()
        self._heading(card, "ADD TO THE MAP")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.tool_chips: Dict[str, Any] = {}
        # (Gridline labels are placed from the Map tab: Shape, frame & labels,
        # By hand; grid_label_settings.GridLabelsBox.)
        for i, (kind, tip) in enumerate((k, t) for k, t in TOOLS if k != "gridlabel"):
            chip = C.ToggleChip(f"{ov.KIND_GLYPHS[kind]}  {ov.KIND_NAMES[kind]}", False,
                                tip, height=30)
            chip.clicked.connect(lambda on, k=kind: self._pick_tool(k if on else ""))
            grid.addWidget(chip, i // 3, i % 3)
            self.tool_chips[kind] = chip
        card.body.addLayout(grid)
        self.great_chip = C.ToggleChip(
            "New lines, polygons and arrows follow great circles", False,
            "On: new lines, polygons and arrows follow great circles, the shortest path "
            "on the globe. Off: straight lines in longitude/latitude. Each item can be "
            "switched afterwards.", height=28)
        self.great_chip.toggled.connect(self._on_great_default)
        card.body.addWidget(self.great_chip)
        self.tool_note = C.label(TOOL_NOTES[""], T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.tool_note)
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.add_kind = C.combo([(f"{ov.KIND_GLYPHS[k]}  {ov.KIND_NAMES[k]}", k)
                                 for k, _tip in TOOLS if k != "gridlabel"], "marker")
        self.add_kind.setFixedHeight(30)
        add_row.addWidget(self.add_kind, 1)
        add_row.addWidget(self._small("Add at the middle", self._add_at_center,
                                      "Add one in the middle of the map, then type its "
                                      "coordinates below or drag it on the map",
                                      height=30))
        card.body.addLayout(add_row)
        # The box of a mode of variability (Niño 3.4, NAO, PDO, ...): its usual
        # EOF domain or index region, as a rectangle.
        from esdtools.core.modes import MODES
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.mode_combo = C.combo([("None", "")] + [(m.name, m.key) for m in MODES], "")
        self.mode_combo.setFixedHeight(30)
        self.mode_combo.setToolTip("The usual EOF domain or index region of a mode of "
                                   "variability (NOAA CPC, Hurrell 1995, Thompson & Wallace "
                                   "2000, Mantua et al. 1997, Saji et al. 1999, ...)")
        mode_row.addWidget(self.mode_combo, 1)
        self.mode_add_btn = self._small("Add its region", self._add_mode_box,
                                        "Add the mode's box as a rectangle, named after it; "
                                        "its edges can be changed below", height=30)
        self.mode_add_btn.setEnabled(False)
        self.mode_combo.currentIndexChanged.connect(
            lambda _i: self.mode_add_btn.setEnabled(bool(self.mode_combo.currentData())))
        mode_row.addWidget(self.mode_add_btn)
        # Regions: a mode of variability's box (Modes), or the CMIP standard
        # regions (CMIP: the AR6 reference regions of CMIP6, the CMIP7 domains).
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(C.label("Regions", T.LABEL_SMALL), 1)
        self.region_kind_seg = C.Segmented(
            [("Modes", "modes"), ("CMIP", "cmip")], "modes", height=28,
            tips=["The box of a mode of variability (Niño 3.4, NAO, PDO, ...)",
                  "The CMIP6 standard regions (the IPCC AR6 reference regions) and the "
                  "CMIP7 output domains"])
        self.region_kind_seg.setFixedWidth(150)
        self.region_kind_seg.changed.connect(lambda _v: self._show_region_kind())
        head.addWidget(self.region_kind_seg)
        card.body.addLayout(head)
        card.body.addLayout(self._build_region_look())     # (how the regions added look)
        self.mode_box = QWidget()
        self.mode_box.setLayout(mode_row)
        mode_row.setContentsMargins(0, 0, 0, 0)
        card.body.addWidget(self.mode_box)
        self.cmip_box = self._build_cmip_regions()
        card.body.addWidget(self.cmip_box)
        self._show_region_kind()
        self.col.addWidget(card)

    # -- Add to the map › Regions: how the regions added look ---------------------------
    #: The outline new regions get (Modes or CMIP): color, width (pt), line style.
    REGION_LOOK = {"edge": "#E4572E", "width": 1.5, "style": "-"}

    def _build_region_look(self):
        """Color, Width and Style for the regions added (labels above them);
        each one added can still be changed below, as any overlay."""
        from PySide6.QtWidgets import QGridLayout
        C, T = self.C, self.T
        self._region_look = dict(self.REGION_LOOK)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        self.region_color = C.ColorSwatch(28)
        self.region_color.set_color(self._region_look["edge"])
        self.region_color.setToolTip("The outline's color of the regions added")
        self.region_color.clicked.connect(lambda _c=False: self._pick_region_color())
        self.region_width = C.FloatField(self._region_look["width"], 0.1, 12.0, decimals=1,
                                         suffix=" pt", width=76)
        self.region_width.setToolTip("How thick the outline of the regions added is")
        self.region_width.valueEdited.connect(
            lambda v: self._region_look.update(width=float(v)))
        self.region_style = C.combo([(name, code) for name, code in ov.PATTERNS], "-")
        self.region_style.setFixedHeight(28)
        self.region_style.setToolTip("Solid, dashed, dotted or dash-dot outlines")
        self.region_style.currentIndexChanged.connect(
            lambda _i: self._region_look.update(style=self.region_style.currentData() or "-"))
        for c, (name, w) in enumerate((("Color", self.region_color),
                                       ("Width", self.region_width),
                                       ("Style", self.region_style))):
            grid.addWidget(C.label(name, T.LABEL_SMALL), 0, c)
            grid.addWidget(w, 1, c)
        grid.setColumnStretch(3, 1)
        return grid

    def _pick_region_color(self) -> None:
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._region_look.get("edge") or "#E4572E",
                                     "Regions", self, allow_none=False)
        if color and color.startswith("#"):
            self._region_look["edge"] = color
            self.region_color.set_color(color)

    def _region_styled(self, item):
        """A region added, in the chosen color, width and style (an outline)."""
        look = getattr(self, "_region_look", None) or self.REGION_LOOK
        item.update(edge=look["edge"], width=float(look["width"]), style=look["style"])
        return ov.normalize(item, 1) or item

    # -- Add to the map › Regions › CMIP (core/ref_regions.py) -------------------------
    CMIP_WHICH = [("All AR6 regions", "ar6"), ("AR6 land regions", "land"),
                  ("AR6 ocean regions", "ocean"), ("CMIP7 domains", "cmip7")]

    def _build_cmip_regions(self) -> QWidget:
        """Which regions (all AR6, land, ocean, CMIP7), a continent or an
        ocean, then one of them (or all of them) to add; or typed in."""
        from PySide6.QtWidgets import QGridLayout
        from esdtools.core import ref_regions as RR
        from esdtools.ui.region_picker import RegionPicker
        C, T = self.C, self.T
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        self.cmip_which = C.combo(self.CMIP_WHICH, "ar6")
        self.cmip_which.setFixedHeight(30)
        self.cmip_which.setToolTip("The IPCC AR6 reference regions (Iturbide et al. 2020), "
                                   "the CMIP6 standard regions: all, land or ocean; or the "
                                   "CMIP7 output domains (global, the hemispheres, ...)")
        self.cmip_group = C.combo([("Any", "")] + [(name, name) for name, _r in RR.groups()],
                                  "")
        self.cmip_group.setFixedHeight(30)
        self.cmip_group.setToolTip("Only the regions of a continent or an ocean")
        for c, (name, w) in enumerate((("Which", self.cmip_which),
                                       ("Continent or ocean", self.cmip_group))):
            grid.addWidget(C.label(name, T.LABEL_SMALL), 0, c)
            grid.addWidget(w, 1, c)
            grid.setColumnStretch(c, 1)
        col.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.cmip_combo = C.combo([("", "")])
        self.cmip_combo.setFixedHeight(30)
        self.cmip_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmip_combo.setMinimumContentsLength(8)
        self.cmip_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row.addWidget(self.cmip_combo, 1)
        self.cmip_add_btn = self._small(
            "Add", lambda: self._add_ref_regions(self._cmip_choice()),
            "Add the region (or all of them) as outlined polygons, named after them; "
            "their corners can be changed below", height=30)
        row.addWidget(self.cmip_add_btn)
        col.addLayout(row)
        col.addWidget(C.label("Or type them", T.LABEL_SMALL))
        type_row = QHBoxLayout()
        type_row.setSpacing(8)
        self.cmip_picker = RegionPicker(placeholder="MED, Northern Europe, Africa")
        type_row.addWidget(self.cmip_picker, 1)
        self.cmip_typed_btn = self._small(
            "Add these", lambda: self._add_ref_regions(self.cmip_picker.keys()),
            "Add the regions typed (or chosen) at the left as outlined polygons", height=30)
        type_row.addWidget(self.cmip_typed_btn, 0, Qt.AlignTop)
        col.addLayout(type_row)
        self.cmip_picker.changed.connect(
            lambda keys: self.cmip_typed_btn.setEnabled(bool(keys)))
        self.cmip_typed_btn.setEnabled(False)
        self.cmip_which.currentIndexChanged.connect(lambda _i: self._fill_cmip_combo())
        self.cmip_group.currentIndexChanged.connect(lambda _i: self._fill_cmip_combo())
        self._fill_cmip_combo()
        return box

    def _cmip_regions_listed(self) -> list:
        """The regions Which and Continent or ocean leave."""
        from esdtools.core import ref_regions as RR
        which = self.cmip_which.currentData() or "ar6"
        if which == "cmip7":
            return list(RR.cmip7())
        regions = [RR.find(k) for k, _w in RR.picks(which)]
        group = self.cmip_group.currentData() or ""
        if group:
            keep = {r.key for r in RR.group(group)}
            regions = [r for r in regions if r.key in keep]
        return regions

    def _fill_cmip_combo(self) -> None:
        """The regions listed, by name; first, when more than one, all of them."""
        which = self.cmip_which.currentData() or "ar6"
        self.cmip_group.setEnabled(which != "cmip7")     # (the domains have no continent)
        regions = self._cmip_regions_listed()
        group = self.cmip_group.currentData() or ""
        combo = self.cmip_combo
        blocked = combo.blockSignals(True)
        combo.clear()
        if len(regions) > 1:
            where = f" of {group}" if group and which != "cmip7" else ""
            combo.addItem(f"All {len(regions)}{where}", "*")
        for r in regions:
            combo.addItem(f"{r.acronym}  ·  {r.name}", r.key)
        combo.blockSignals(blocked)
        self.cmip_add_btn.setEnabled(bool(regions))
        if not regions:
            combo.addItem("None (no such region here)", "")

    def _cmip_choice(self) -> list:
        key = self.cmip_combo.currentData() or ""
        if key == "*":
            return [r.key for r in self._cmip_regions_listed()]
        return [key] if key else []

    def _show_region_kind(self) -> None:
        cmip = self.region_kind_seg.value() == "cmip"
        self.mode_box.setVisible(not cmip)
        self.cmip_box.setVisible(cmip)

    def _add_ref_regions(self, keys) -> list:
        """Standard regions as polygons (outlines: the data shows through),
        each named after its region; one cut at the date line joined again.
        The items added (up to the most overlays allowed)."""
        from esdtools.core import ref_regions as RR
        added = []
        for key in keys or ():
            r = RR.find(key)
            if r is None:
                continue
            if r.set == "cmip7" and r.acronym in RR.BANDS:
                # A band of latitude: its edges (the equator, 30°S) as lines all
                # round (Global: none, the whole map).
                lat0, lat1 = float(r.parts[0][:, 1].min()), float(r.parts[0][:, 1].max())
                for lat in (lat0, lat1):
                    if abs(lat) >= 89.999 or len(self._items) + len(added) >= ov.MAX_ITEMS:
                        continue
                    item = ov.new_item("line", [(-180.0, lat), (0.0, lat), (180.0, lat)], (),
                                       self._items + added, great_circle=False)
                    if item is not None:
                        item["name"] = r.words[:40]
                        added.append(self._region_styled(item))
                if r.acronym == "glb":
                    self.message.emit("Global is the whole map: it has no edge to draw.")
                continue
            for part in RR.joined_parts(r):
                if len(self._items) + len(added) >= ov.MAX_ITEMS:
                    break
                item = ov.new_item("polygon", [tuple(map(float, p)) for p in part], (),
                                   self._items + added, great_circle=False)
                if item is None:
                    continue
                item["name"] = r.words[:40]
                item["fill_alpha"] = 0.0
                added.append(self._region_styled(item))
        if not added:
            return []
        if len(self._items) + len(added) >= ov.MAX_ITEMS:
            self.message.emit(f"At most {ov.MAX_ITEMS} overlays.")
        self._items.extend(added)
        self._sel = len(self._items) - 1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()
        return added

    def _add_mode_box(self, key: str = ""):
        """The box of a mode of variability, as a rectangle named after it."""
        from esdtools.core.modes import MODES_BY_KEY
        mode = MODES_BY_KEY.get(key or self.mode_combo.currentData())
        if mode is None:
            return None
        lon0, lon1, lat0, lat1 = mode.box
        item = ov.new_item("rect", [(lon0, lat0), (lon1, lat1)], (), self._items)
        if item is None:
            return None
        item["name"] = mode.name
        item["fill_alpha"] = 0.0                  # an outline: the data shows through
        item = self._region_styled(item)
        self._append(item)
        return item

    def _pick_tool(self, kind: str):
        self._find_tool = ""
        self._grid_tool = kind == "gridlabel"
        if kind != "gridlabel":
            self._grid_remove = False          # (another tool: not removing labels)
        self.set_tool(kind)
        self.toolRequested.emit(CANVAS_TOOL.get(kind, kind))

    def set_tool(self, kind: str):
        """Show which tool is on (from the map: a finished or cancelled drawing).

        A FIND EXTREMES region tool stays armed after the map switches it off,
        because the map says so just before it hands over the region drawn."""
        if kind and kind != self._find_tool:
            self._find_tool = ""               # another tool, from the map
        was = getattr(self, "_grid_tool", False)
        if kind == "text" and was:
            kind = "gridlabel"                 # (the map's name for it: CANVAS_TOOL)
        elif kind != "gridlabel":
            # The map switches its tool off just before it hands over the
            # click (canvas._place): the click is still a grid label's.
            self._grid_last = bool(was) and not kind
            self._grid_tool = False
        if bool(self._grid_tool) != getattr(self, "_grid_said", False):
            self._grid_said = bool(self._grid_tool)
            self.gridToolChanged.emit(self._grid_said)
        finding = bool(kind) and kind == self._find_tool
        self._tool = kind if kind in self.tool_chips else ""
        for k, chip in self.tool_chips.items():
            chip.set_checked_silent(k == self._tool and not finding)
        for k, chip in getattr(self, "find_chips", {}).items():
            chip.set_checked_silent(k == kind and finding)
        self.tool_note.setText(TOOL_NOTES.get("" if finding else self._tool, TOOL_NOTES[""]))
        if hasattr(self, "find_note"):
            self.find_note.setText(FIND_NOTE if finding else self._find_hint())

    def _on_great_default(self, on: bool):
        self.great_default = bool(on)
        self.greatDefaultChanged.emit(self.great_default)

    def set_center_provider(self, fn: Callable[[], Tuple[float, float]]):
        """Where "Add at the middle" puts new items: the middle of the map."""
        self._center = fn

    def _add_at_center(self):
        kind = self.add_kind.currentData()
        try:
            lon, lat = self._center()
        except Exception:                          # noqa: BLE001
            lon, lat = 0.0, 0.0
        item = ov.starter(kind, lon, lat, self._items, self.great_default)
        if item is not None:
            self._append(item)

    # ======================================================================
    # FIND EXTREMES
    # ======================================================================
    def _build_find(self):
        """Draw a region; markers go on the highest or lowest values inside
        (core/extremes.py)."""
        C, T = self.C, self.T
        from esdtools.core import extremes as ex
        card = C.Card()
        self._heading(card, "FIND EXTREMES")
        self.find_intro = C.label(FIND_INTRO["map"], T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.find_intro)
        self.find_layer = C.combo([("No data plotted", None)], None)
        self.find_layer.setFixedHeight(30)
        self.find_layer.setToolTip("The layer to search: a filled, gridded or contour "
                                   "layer plotted")
        card.body.addLayout(self._row("Layer", self.find_layer, stretch=False))
        self.find_kind = C.Segmented([(name, key) for key, name in ex.KINDS.items()], "max",
                                     height=28)
        self.find_kind.setToolTip("Look for the highest values, the lowest, or both "
                                  "(as many of each)")
        card.body.addLayout(self._row("Find", self.find_kind, stretch=False))
        # Two to a row: how many and how far apart; height and prominence.
        self.find_count = C.FloatField(1, 1, ex.MAX_COUNT, 0, width=FIND_FIELD_W)
        self.find_count.setToolTip("How many to mark, the strongest first (of each, "
                                   "with Both)")
        self.find_distance = C.FloatField(0, 0, 20000, 0, " km", width=FIND_FIELD_W)
        self.find_distance.setToolTip(
            "Minimum distance: each extreme is at least this far (along the Earth) from "
            "a stronger one already marked, so one feature gets one marker. 0: no limit.")
        # A Section or Hovmöller has no distance along the Earth: grid cells instead.
        self.find_cells = C.FloatField(0, 0, 500, 0, " cells", width=FIND_FIELD_W)
        self.find_cells.setToolTip(
            "Minimum distance: each extreme is at least this many grid cells (across or "
            "up) from a stronger one already marked, so one feature gets one marker. "
            "0: no limit.")
        self.find_cells.hide()
        self.find_height = self._find_edit(
            "Off", "Height: only maxima above this value (minima below it), in the "
                   "layer's units. Empty: any value.")
        self.find_prom = self._find_edit(
            "Off", "Prominence: how far a peak stands above the highest saddle that joins "
                   "it to a higher peak in the region (a trough: below the lowest saddle "
                   "to a deeper one), in the layer's units. Leaves out small bumps on the "
                   "side of a big feature. Empty: any.")
        pairs = QGridLayout()
        pairs.setHorizontalSpacing(8)
        pairs.setVerticalSpacing(8)
        for r, (a, wa, b, wb) in enumerate((("How many", self.find_count, "Apart by",
                                             self.find_distance),
                                            ("Height", self.find_height, "Prominence",
                                             self.find_prom))):
            la = C.label(a, T.LABEL)
            la.setFixedWidth(LABEL_W)
            pairs.addWidget(la, r, 0)
            pairs.addWidget(wa, r, 1)
            # The second name against its box (right-aligned), and that box's
            # right edge on the card's, under Find's last button (Both).
            lb = C.label(b, T.LABEL)
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            pairs.addWidget(lb, r, 2)
            pairs.addWidget(wb, r, 3)
        pairs.addWidget(self.find_cells, 0, 3)      # (in place of km, on a Section)
        pairs.setColumnStretch(2, 1)
        card.body.addLayout(pairs)
        # Prominence is the unfamiliar one: an example, and a start for this layer.
        self.find_prom_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.find_prom_note.setToolTip(PROMINENCE_EXAMPLE)
        card.body.addWidget(self.find_prom_note)
        self.find_layer.currentIndexChanged.connect(lambda _i: self._show_prom_hint())
        chips = QGridLayout()
        chips.setSpacing(6)
        self.find_local = C.ToggleChip(
            "Peaks and troughs only", True,
            "On: only local extremes (no neighbouring grid cell is higher, or lower). "
            "Off: simply the highest (lowest) values, which can sit side by side "
            "unless they are kept apart by a distance.", height=28)
        self.find_edge = C.ToggleChip(
            "Leave out the edge", True,
            "Leave out values on the region's edge: they are often only the highest "
            "there because the region cuts through a bigger feature", height=28)
        self.find_label = C.ToggleChip(
            "Label with the value", True,
            "Write the value next to each marker (each marker keeps its value either "
            "way; see the selected marker below)", height=28)
        chips.addWidget(self.find_local, 0, 0)
        chips.addWidget(self.find_edge, 0, 1)
        chips.addWidget(self.find_label, 1, 0)
        card.body.addLayout(chips)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.find_chips: Dict[str, Any] = {}
        for i, (kind, tip) in enumerate(FIND_TOOLS):
            chip = C.ToggleChip(f"{ov.KIND_GLYPHS[kind]}  {ov.KIND_NAMES[kind]}", False,
                                tip, height=30)
            chip.clicked.connect(lambda on, k=kind: self._pick_find(k if on else ""))
            grid.addWidget(chip, i // 2, i % 2)
            self.find_chips[kind] = chip
        self.find_map_tools = QWidget()
        self.find_map_tools.setLayout(grid)
        grid.setContentsMargins(0, 0, 0, 0)
        card.body.addWidget(self.find_map_tools)
        # A Section or Hovmöller: a box dragged on the plot, or all of it.
        self.find_plot_tools = QWidget()
        prow = QGridLayout(self.find_plot_tools)
        prow.setContentsMargins(0, 0, 0, 0)
        prow.setSpacing(6)
        self.plot_box_chip = C.ToggleChip(
            f"{ov.KIND_GLYPHS['rect']}  Box", False,
            "Drag a box on the plot: markers go on the extremes inside it. Esc cancels.",
            height=30)
        self.plot_box_chip.clicked.connect(lambda on: self._pick_plot_box(bool(on)))
        self.plot_all_btn = self._small("Whole plot", lambda _c=False: self._whole_plot(),
                                        "Mark the extremes of all the plot shown", height=30)
        # Box and Whole plot the same size (as the chips above them).
        from PySide6.QtWidgets import QSizePolicy
        self.plot_all_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.plot_all_btn.setMinimumWidth(40)
        prow.setColumnStretch(0, 1)
        prow.setColumnStretch(1, 1)
        prow.addWidget(self.plot_box_chip, 0, 0)
        prow.addWidget(self.plot_all_btn, 0, 1)
        self.marks_note = C.label("", T.LABEL_SMALL)
        self.marks_clear = self._small("Clear marks", lambda _c=False: self.clear_marks(),
                                       "Remove the extremes marked on the plot", height=26)
        C.danger_style(self.marks_clear)
        prow.addWidget(self.marks_note, 1, 0)
        prow.addWidget(self.marks_clear, 1, 1)
        self.find_plot_tools.hide()
        card.body.addWidget(self.find_plot_tools)
        self.find_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.find_note)
        self.col.addWidget(card)
        self.refresh_find_layers()

    def _show_prom_hint(self):
        """An example of prominence, and a value to start from for the layer
        chosen: 10-20% of its range."""
        text = PROMINENCE_EXAMPLE
        layer = next((d for _n, d in self._field_layers()
                      if int(getattr(d, "index", 0)) == self.find_layer.currentData()), None)
        if layer is not None:
            import numpy as np
            from esdtools.core import extremes as ex
            z = np.ma.filled(np.ma.asarray(getattr(layer, "whole", layer).z, dtype=float),
                             np.nan)
            if np.isfinite(z).any():
                span = float(np.nanmax(z) - np.nanmin(z))
                units = getattr(layer, "units", "") or ""
                text += (f" This layer spans {ex.fmt(span, units)}: try "
                         f"{ex.fmt(0.1 * span)} to {ex.fmt(0.2 * span, units)} to start "
                         "(less inside a small region).")
        self.find_prom_note.setText(text)

    def _find_edit(self, placeholder: str, tip: str) -> QLineEdit:
        e = QLineEdit()
        e.setPlaceholderText(placeholder)
        e.setToolTip(tip)
        e.setStyleSheet(self.T.EDIT)
        e.setFixedHeight(30)
        e.setFixedWidth(FIND_FIELD_W)
        return e

    def set_field_provider(self, fn: Callable[[], List[Tuple[str, Any]]]):
        """The layers FIND EXTREMES can search: [(name, LayerData)], on the map."""
        self._fields = fn
        self.refresh_find_layers()

    def _field_layers(self) -> List[Tuple[str, Any]]:
        try:
            return [(n, d) for n, d in (self._fields() or [])
                    if getattr(d, "z", None) is not None]
        except Exception:                          # noqa: BLE001
            return []

    def refresh_find_layers(self):
        """List the layers there are now, keeping the one picked."""
        box = self.find_layer
        keep = box.currentData()
        layers = self._field_layers()
        box.blockSignals(True)
        box.clear()
        if not layers:
            box.addItem("No data plotted", None)
        for name, d in layers:
            box.addItem(name, int(getattr(d, "index", 0)))
        i = box.findData(keep) if keep is not None else -1
        box.setCurrentIndex(max(0, i))
        box.blockSignals(False)
        box.setEnabled(bool(layers))
        for chip in self.find_chips.values():
            chip.setEnabled(bool(layers))
        self.plot_box_chip.setEnabled(bool(layers))
        self.plot_all_btn.setEnabled(bool(layers))
        self._sync_find_mode()
        if not self._find_tool:
            self.find_note.setText(self._find_hint())
        self._show_prom_hint()

    def plot_mode(self) -> bool:
        """The layers to search are a Section's or Hovmöller's (not a map's)."""
        try:
            return any(getattr(d, "view", "map") != "map" for _n, d in (self._fields() or []))
        except Exception:                          # noqa: BLE001
            return False

    def _sync_find_mode(self):
        """A map: region tools and km; a Section or Hovmöller: a box on the
        plot, and grid cells apart."""
        plot = self.plot_mode()
        self.find_intro.setText(FIND_INTRO["plot" if plot else "map"])
        self.find_map_tools.setVisible(not plot)
        self.find_plot_tools.setVisible(plot)
        self.find_distance.setVisible(not plot)
        self.find_cells.setVisible(plot)
        if plot and self._find_tool:
            self._find_tool = ""
            for chip in self.find_chips.values():
                chip.set_checked_silent(False)
        if not plot and self.plot_box_chip.isChecked():
            self.plot_box_chip.set_checked_silent(False)
        n = len(self._marks)
        self.marks_note.setText(f"{n} marked" if n else "")
        self.marks_clear.setEnabled(bool(n))

    def _find_hint(self) -> str:
        if not self._field_layers():
            return ("Plot a filled, gridded or contour layer first: the search works on "
                    "the data plotted.")
        if self.plot_mode():
            return "Pick Box and drag on the plot, or press Whole plot."
        return "Pick a region tool, then draw on the map."

    def _pick_find(self, kind: str):
        if kind:
            self.refresh_find_layers()
            if not self._field_layers():
                self.find_chips[kind].set_checked_silent(False)
                self.message.emit("Plot some data on a map first: the search works on "
                                  "a plotted layer.")
                return
        self._find_tool = kind
        self.set_tool(kind)
        self.toolRequested.emit(kind)

    def find_options(self) -> Dict[str, Any]:
        """The search settings, as for extremes.ExtremeOptions."""
        def num(edit):
            text = edit.text().strip().replace(",", ".")
            try:
                return float(text) if text else None
            except ValueError:
                return None
        return {"kind": self.find_kind.value(), "count": int(round(self.find_count.value())),
                "local": self.find_local.isChecked(), "height": num(self.find_height),
                "prominence": num(self.find_prom),
                "distance_km": float(self.find_distance.value()),
                "distance_cells": int(round(self.find_cells.value())),
                "edge": self.find_edge.isChecked()}

    def find_extremes(self, region: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Mark the extremes of the chosen layer inside `region` (an Overlays
        shape). Returns the markers added."""
        from esdtools.core import extremes as ex
        layers = self._field_layers()
        key = self.find_layer.currentData()
        layer = next(((n, d) for n, d in layers if int(getattr(d, "index", 0)) == key),
                     layers[0] if layers else None)
        if layer is None:
            self.message.emit("Nothing to search: plot a layer on a map first.")
            return []
        name, d = layer
        whole = getattr(d, "whole", d)
        try:
            from esdtools.render.grids import is_cyclic
            periodic = bool(is_cyclic(whole))
        except Exception:                          # noqa: BLE001
            periodic = False
        opts = ex.ExtremeOptions.from_dict(dict(self.find_options(), distance_cells=0))
        try:
            found = ex.search(region, whole.z, whole.lon, whole.lat, opts, periodic)
        except ValueError as exc:
            self.message.emit(f"No extremes found: {exc}.")
            return []
        if not found:
            self.message.emit("No extremes in that region pass the settings (height, "
                              "prominence, edge). Try looser ones.")
            return []
        units = getattr(whole, "units", "") or ""
        label = self.find_label.isChecked()
        names = {s.get("name") for s in self._items}
        added: List[Dict[str, Any]] = []
        for e in found:
            item = ov.new_item("marker", [(e.lon, e.lat)], (), self._items + added)
            if item is None:
                continue
            n = 1
            word = "Max" if e.kind == "max" else "Min"
            while f"{word} {n}" in names:
                n += 1
            names.add(f"{word} {n}")
            item.update(FIND_LOOK[e.kind], name=f"{word} {n}", value=e.value,
                        value_units=units, value_layer=name, value_kind=e.kind,
                        value_prominence=e.prominence,
                        label=ex.fmt(e.value, units) if label else "")
            item = ov.normalize(item, len(self._items) + len(added) + 1)
            if item is not None:
                added.append(item)
        room = ov.MAX_ITEMS - len(self._items)
        if room < len(added):
            self.message.emit(f"At most {ov.MAX_ITEMS} overlays: "
                              f"{max(room, 0)} of {len(added)} markers added.")
            added = added[:max(room, 0)]
        if not added:
            return []
        self._items.extend(added)
        self._sel = len(self._items) - 1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()
        what = {"max": "maxima", "min": "minima", "both": "extremes"}[opts.kind]
        self.message.emit(f"{len(added)} {what} of {name} marked.")
        return added

    # -- Find extremes on a Section or Hovmöller ---------------------------
    def _pick_plot_box(self, on: bool):
        if on and not self._field_layers():
            self.plot_box_chip.set_checked_silent(False)
            self.message.emit("Plot some data first: the search works on a plotted layer.")
            return
        self.find_note.setText(
            "Drag a box on the plot (a click: all of it). Esc cancels." if on
            else self._find_hint())
        self.plotBoxRequested.emit(bool(on))

    def plot_box_ended(self):
        """(The canvas.) The box tool went off: Esc, or a box drawn."""
        self.plot_box_chip.set_checked_silent(False)
        self.find_note.setText(self._find_hint())

    def _whole_plot(self):
        if self.plot_box_chip.isChecked():
            self.plot_box_chip.set_checked_silent(False)
            self.plotBoxRequested.emit(False)
        self.wholePlotRequested.emit()

    def marks(self) -> List[Dict[str, Any]]:
        """The extremes marked on a Section or Hovmöller (figure options › marks)."""
        return copy.deepcopy(self._marks)

    def set_marks(self, marks: Any, emit: bool = False):
        self._marks = normalize_marks(marks)
        self._sync_find_mode()
        if emit:
            self.marksChanged.emit()

    def clear_marks(self):
        if not self._marks:
            return
        self._marks = []
        self._sync_find_mode()
        self.marksChanged.emit()
        self.message.emit("Marks cleared (Undo brings them back).")

    def find_in_plot(self, box: Optional[Tuple[float, float, float, float]]
                     ) -> List[Dict[str, Any]]:
        """Mark the extremes of the chosen layer of a Section or Hovmöller
        inside `box` (x0, x1, y0, y1 in the axes' values; None: all of it).
        Returns the marks added."""
        from esdtools.core import extremes as ex
        self.plot_box_chip.set_checked_silent(False)
        self.find_note.setText(self._find_hint())
        layers = [(n, d) for n, d in self._field_layers()
                  if getattr(d, "view", "map") != "map"]
        key = self.find_layer.currentData()
        layer = next(((n, d) for n, d in layers if int(getattr(d, "index", 0)) == key),
                     layers[0] if layers else None)
        if layer is None:
            self.message.emit("Nothing to search: plot a Section or Hovmöller first.")
            return []
        name, d = layer
        whole = getattr(d, "whole", d)
        opts = ex.ExtremeOptions.from_dict(dict(self.find_options(), distance_km=0.0))
        try:
            found = ex.search_box(whole.z, whole.lon, whole.lat, box, opts)
        except ValueError as exc:
            self.message.emit(f"No extremes found: {exc}.")
            return []
        if not found:
            self.message.emit("No extremes there pass the settings (height, prominence, "
                              "edge). Try looser ones.")
            return []
        units = getattr(whole, "units", "") or ""
        label = self.find_label.isChecked()
        names = {m.get("name") for m in self._marks}
        added: List[Dict[str, Any]] = []
        for e in found:
            n = 1
            word = "Max" if e.kind == "max" else "Min"
            while f"{word} {n}" in names:
                n += 1
            names.add(f"{word} {n}")
            added.append({"x": e.lon, "y": e.lat, "kind": e.kind, "value": e.value,
                          "units": units, "layer": name, "name": f"{word} {n}",
                          "label": ex.fmt(e.value, units) if label else ""})
        room = MAX_MARKS - len(self._marks)
        if room < len(added):
            self.message.emit(f"At most {MAX_MARKS} marks: {max(room, 0)} of "
                              f"{len(added)} added. Clear marks to start again.")
            added = added[:max(room, 0)]
        if not added:
            return []
        self._marks.extend(normalize_marks(added))
        self._sync_find_mode()
        self.marksChanged.emit()
        what = {"max": "maxima", "min": "minima", "both": "extremes"}[opts.kind]
        self.message.emit(f"{len(added)} {what} of {name} marked.")
        return added

    # ======================================================================
    # ON THE MAP
    # ======================================================================
    def _build_list(self):
        C, T = self.C, self.T
        card = C.Card()
        self.clear_btn = self._small("Delete all", self._delete_all,
                                     "Remove every item (Undo brings them back)", height=26)
        C.danger_style(self.clear_btn)
        self._heading(card, "ON THE MAP", self.clear_btn)
        self.list = QListWidget()
        self.list.setStyleSheet(T.LIST)
        self.list.setFixedHeight(150)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentRowChanged.connect(self._on_row)
        card.body.addWidget(self.list)
        self.empty_note = C.label("Nothing yet. Pick a tool above and click or drag on the "
                                  "map.", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.empty_note)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.hide_btn = self._small("Hide", self._toggle_visible, "Hide or show the item")
        self.dup_btn = self._small("Duplicate", self._duplicate, "A copy of the item")
        self.up_btn = self._small("↑", lambda: self._move(1),
                                  "Draw it one step higher (over the next item)")
        self.down_btn = self._small("↓", lambda: self._move(-1),
                                    "Draw it one step lower (under the previous item)")
        self.del_btn = C.danger_style(self._small("Delete", self._delete_selected,
                                                  "Remove the item"))
        for b in (self.hide_btn, self.dup_btn, self.up_btn, self.down_btn, self.del_btn):
            row.addWidget(b, 1)
        card.body.addLayout(row)
        # A Line: a vertical cross-section along it (a Section along the path).
        self.section_btn = self._small(
            "Section along this line", self._section_along,
            "A new layer: a vertical cross-section of the map's data along the line (its "
            "levels up, the distance along the line across), from the first layer with "
            "latitude and longitude")
        self.section_btn.setVisible(False)
        card.body.addWidget(self.section_btn)
        card.body.addWidget(C.label("Items later in the list are drawn over earlier ones. "
                                    "Click an item on the map to pick it here.",
                                    T.LABEL_SMALL, wrap=True))
        self.col.addWidget(card)

    def _icon(self, it: Dict[str, Any]) -> QIcon:
        k = it["kind"]
        if k == "marker":
            color = it["color"]
        elif k in ("text", "arrow"):
            color = it["color"]
        else:
            color = it["fill"] if it["fill"] != "none" and k != "line" else it["edge"]
        pm = QPixmap(14, 14)
        pm.fill(QColor(color) if color and color != "none" else QColor(0, 0, 0, 0))
        return QIcon(pm)

    def _row_text(self, it: Dict[str, Any]) -> str:
        text = f"{ov.KIND_GLYPHS[it['kind']]}  {it['name']}"
        if it["kind"] == "text" and it["text"] and it["text"] != it["name"]:
            text += f"  “{it['text'][:24]}”"
        return text + ("" if it.get("visible", True) else "   (hidden)")

    def _refresh_list(self):
        """The list: every item but the gridline labels placed by hand (the
        Map tab lists those). Not rows hidden in it: a hidden row chosen (a
        label dragged on the map) set off Qt's accessibility warnings
        ("QAccessibleList::child: Invalid index")."""
        self._syncing = True
        self.list.clear()
        self._list_rows = [i for i, it in enumerate(self._items)
                           if not (it.get("kind") == "text" and it.get("grid"))]
        for i in self._list_rows:
            it = self._items[i]
            item = QListWidgetItem(self._icon(it), self._row_text(it))
            item.setToolTip(f"{ov.KIND_NAMES[it['kind']]}: {ov.describe(it)}")
            if not it.get("visible", True):
                item.setForeground(QColor(self.T.FAINT))
            self.list.addItem(item)
        if self._sel in self._list_rows:
            self.list.setCurrentRow(self._list_rows.index(self._sel))
        else:
            self.list.setCurrentRow(-1)
        self._syncing = False
        has = any(not (it.get("kind") == "text" and it.get("grid")) for it in self._items)
        self.list.setVisible(has)
        self.empty_note.setVisible(not has)
        self.clear_btn.setEnabled(has)
        sel = self._current()
        for b in (self.hide_btn, self.dup_btn, self.del_btn):
            b.setEnabled(sel is not None)
        self.up_btn.setEnabled(sel is not None and self._sel < len(self._items) - 1)
        self.down_btn.setEnabled(sel is not None and self._sel > 0)
        if sel is not None:
            self.hide_btn.setText("Show" if not sel.get("visible", True) else "Hide")
        line = sel is not None and sel.get("kind") == "line" and len(sel.get("points") or []) >= 2
        self.section_btn.setVisible(bool(line))

    def _section_along(self):
        sel = self._current()
        if sel is not None and sel.get("kind") == "line":
            self.sectionRequested.emit([[float(p[0]), float(p[1])] for p in sel["points"]])

    def _on_row(self, row: int):
        if self._syncing:
            return
        rows = getattr(self, "_list_rows", [])
        self.select(rows[row] if 0 <= row < len(rows) else -1)

    # ======================================================================
    # The list: public
    # ======================================================================
    def items(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._items)

    annotations = items

    def reset_all(self, ask: bool = True) -> bool:
        """Reset overlays: every overlay taken off (the gridline labels, the
        Map tab's, stay), the legend, cities and day & night back to their
        defaults, new lines straight again. True when reset."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the overlays",
                           "Take every marker, text, arrow and shape off the map and put "
                           "the legend, cities and day & night back to their defaults?\n\n"
                           "Undo brings them back.", yes="Reset overlays"):
                return False
        from esdtools.render import legend as lg
        cg = self.cg
        self.set_tool("")
        self._items = [it for it in self._items if it.get("kind") == "text" and it.get("grid")]
        self._sel = -1
        self._marks = []
        self._refresh_list()
        self._rebuild_editor()
        self.great_chip.set_checked_silent(False)
        self._on_great_default(False)
        self.set_legend(dict(lg.DEFAULTS))
        self.legendChanged.emit()
        self.set_regions(None)
        self.regionsChanged.emit()
        d = cg.DEFAULT_CONTENT
        self.contentChanged.emit("content", {
            "capitals": False, "cities": False, "named_cities": False, "daynight": False,
            "city_style": copy.deepcopy(d["city_style"]), "night": copy.deepcopy(d["night"])},
            True)
        self.selectionChanged.emit()
        self.changed.emit()
        if hasattr(self, "marksChanged"):
            self.marksChanged.emit()
        return True

    def set_items(self, items: Any):
        """Show a saved or undone list (keeps the selection when it still exists)."""
        self._items = ov.normalize_all(items)
        if self._sel >= len(self._items):
            self._sel = -1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()

    set_annotations = set_items

    def selected_index(self) -> int:
        return self._sel

    def select(self, index: int):
        index = index if 0 <= index < len(self._items) else -1
        if index == self._sel:
            return
        self._flush_focus()
        self._sel = index
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()

    def add_drawn(self, geom: Dict[str, Any]):
        """A shape drawn, or a marker/text/arrow/circle placed, on the map."""
        if self._find_tool:
            self._find_tool = ""
            self.set_tool("")
            region = ov.new_item(geom.get("kind"), geom.get("points") or [],
                                 geom.get("size") or (), self._items)
            if region is None or region["kind"] not in dict(FIND_TOOLS):
                self.message.emit("Draw a rectangle, an oval, a circle or a polygon "
                                  "around the region to search.")
                return
            self.find_extremes(region)
            return
        if geom.get("kind") == "text" and (getattr(self, "_grid_tool", False)
                                           or getattr(self, "_grid_last", False)):
            self._grid_last = False
            lon, lat = (geom.get("points") or [[0.0, 0.0]])[0]
            if getattr(self, "_grid_remove", False):
                # Remove labels: the click takes away the nearest one.
                i = ov.nearest_grid_label(self._items, lon, lat)
                if i >= 0:
                    self.delete_item(i)
                self.set_grid_tool(True, remove=True)
                return
            self.add_grid_label(lon, lat)
            # Placing goes on (one label a click) until switched off or Esc.
            self.set_grid_tool(True)
            return
        item = ov.new_item(geom.get("kind"), geom.get("points") or [], geom.get("size") or (),
                           self._items, self.great_default)
        if item is None:
            self.message.emit("That shape is too small to keep. Try again.")
            return
        self._append(item)
        if item["kind"] == "text" and hasattr(self, "text_edit"):
            self.text_edit.setFocus()
            self.text_edit.selectAll()

    # -- grid labels (placed from the Map tab: grid_label_settings.GridLabelsBox) ----
    def set_grid_tool(self, on: bool, remove: bool = False) -> None:
        """The map's Grid label tool on or off: each click adds a label, or
        (`remove`) takes the nearest one away."""
        self._grid_remove = bool(on and remove)
        self._pick_tool("gridlabel" if on else "")

    def grid_removing(self) -> bool:
        return bool(getattr(self, "_grid_remove", False)) and self.grid_tool_on()

    def set_grid_free(self, index: int, on: bool) -> bool:
        """Grid label `index` free (anywhere, saying anything) or kept to its line."""
        if index not in self._grid_indices():
            return False
        self.replace_item(index, ov.set_grid_free(self._items[index], on))
        return True

    def set_grid_axis(self, index: int, axis: str) -> bool:
        """Grid label `index` a latitude ("lat") or a longitude ("lon") label."""
        if index not in self._grid_indices() or axis not in ov.GRID_AXES:
            return False
        self.replace_item(index, ov.set_grid_axis(self._items[index], axis))
        return True

    def delete_items(self, indices) -> int:
        """Several items taken away at once (the Map tab's chosen labels)."""
        gone = sorted({i for i in indices if 0 <= i < len(self._items)})
        if not gone:
            return 0
        self._items = [it for i, it in enumerate(self._items) if i not in gone]
        self._sel = -1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()
        return len(gone)

    def add_grid_label(self, lon: float, lat: float) -> Optional[Dict[str, Any]]:
        """A gridline label at (lon, lat), as grid_look says (the nearest
        line, kept to it)."""
        item = ov.grid_label(lon, lat, self._items, self.grid_step, self.grid_look)
        if item is not None:
            self._append(item)
        return item

    def add_grid_labels(self, spots) -> int:
        """Several gridline labels at once, [(lon, lat, axis)], each kept
        exactly where it is put (the Map tab's automatic labels made labels
        placed by hand). How many."""
        look = dict(self.grid_look, grid_snap="none")
        n = 0
        for lon, lat, axis in spots:
            if len(self._items) >= ov.MAX_ITEMS:
                break
            item = ov.grid_label(float(lon), float(lat), self._items, self.grid_step,
                                 dict(look, grid=axis))
            if item is not None:
                self._items.append(item)
                n += 1
        if n:
            self._sel = -1
            self._refresh_list()
            self._rebuild_editor()
            self.selectionChanged.emit()
            self.changed.emit()
        return n

    def set_grid_point(self, index: int, lon: float, lat: float) -> bool:
        """Grid label `index` put at (lon, lat), typed in the Map tab's list."""
        if index not in self._grid_indices():
            return False
        self.replace_item(index, ov.set_grid_point(self._items[index], lon, lat))
        return True

    def grid_tool_on(self) -> bool:
        return bool(getattr(self, "_grid_tool", False))

    def all_items(self) -> List[Dict[str, Any]]:
        """Every item on the map (the gridline labels among them, marked "grid")."""
        return list(self._items)

    def grid_items(self) -> Dict[int, Dict[str, Any]]:
        """The gridline labels, by their index among the items."""
        return {i: self._items[i] for i in self._grid_indices()}

    def set_grid_text(self, index: int, text: str) -> bool:
        """Grid label `index` moved to the line typed (60°N, 120°W, 240°).
        False when the words aren't a latitude or longitude."""
        if index not in self._grid_indices():
            return False
        moved = ov.set_grid_value(self._items[index], text)
        if moved is None:
            return False
        self.replace_item(index, moved)
        return True

    def _grid_indices(self) -> List[int]:
        return [i for i, it in enumerate(self._items)
                if it.get("kind") == "text" and it.get("grid")]

    def apply_grid_look(self) -> int:
        """Every grid label takes the window's settings (its own line kept).
        How many changed."""
        from esdtools.tools.map_workspace.grid_label_settings import SHARED
        n = 0
        for i in self._grid_indices():
            own = set(self._items[i].get("grid_own") or [])     # (its own look kept)
            new = dict(self._items[i], **{k: self.grid_look[k] for k in SHARED
                                          if k not in own})
            fixed = ov.normalize(new, i + 1)
            if fixed is not None:
                self._items[i] = fixed
                n += 1
        if n:
            self._refresh_list()
            self._rebuild_editor()
            self.changed.emit()
        return n

    def set_grid_style(self, indices, values: Dict[str, Any]) -> int:
        """Grid labels `indices` given a look of their own (`values`: color,
        fontsize, bold, italic, box, box_color), kept when the labels' look
        changes. How many."""
        n = 0
        for i in indices:
            if i in self._grid_indices():
                fixed = ov.normalize(ov.set_grid_own(self._items[i], values), i + 1)
                if fixed is not None:
                    self._items[i] = fixed
                    n += 1
        if n:
            self._refresh_list()
            self._rebuild_editor()
            self.changed.emit()
        return n

    def clear_grid_style(self, indices) -> int:
        """Grid labels `indices` back to the labels' look. How many."""
        n = 0
        for i in indices:
            if i in self._grid_indices() and self._items[i].get("grid_own"):
                fixed = ov.normalize(ov.clear_grid_own(self._items[i], self.grid_look), i + 1)
                if fixed is not None:
                    self._items[i] = fixed
                    n += 1
        if n:
            self._refresh_list()
            self._rebuild_editor()
            self.changed.emit()
        return n

    def remove_grid_labels(self) -> int:
        """Every grid label taken off the map. How many."""
        gone = self._grid_indices()
        if not gone:
            return 0
        self._items = [it for i, it in enumerate(self._items) if i not in gone]
        self._sel = -1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()
        return len(gone)

    def replace_item(self, index: int, item: Dict[str, Any]):
        """An item changed on the map (dragged, a corner added or removed)."""
        if not 0 <= index < len(self._items):
            return
        fixed = ov.normalize(item, index + 1)
        if fixed is None:
            return
        self._items[index] = fixed
        self._refresh_list()
        if index == self._sel:
            self._rebuild_editor()
        self.changed.emit()

    def delete_item(self, index: int):
        if not 0 <= index < len(self._items):
            return
        del self._items[index]
        self._sel = -1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()

    # ======================================================================
    # The list: buttons
    # ======================================================================
    def _append(self, item: Dict[str, Any]):
        if len(self._items) >= ov.MAX_ITEMS:
            self.message.emit(f"At most {ov.MAX_ITEMS} overlays.")
            return
        self._items.append(item)
        self._sel = len(self._items) - 1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()

    def _current(self) -> Optional[Dict[str, Any]]:
        return self._items[self._sel] if 0 <= self._sel < len(self._items) else None

    def _toggle_visible(self):
        it = self._current()
        if it is not None:
            it["visible"] = not it.get("visible", True)
            self._refresh_list()
            self.changed.emit()
            self.selectionChanged.emit()

    def _duplicate(self):
        it = self._current()
        if it is None:
            return
        dup = copy.deepcopy(it)
        dup["name"] = (it["name"] + " copy")[:40]
        dup = ov.moved(dup, 2.0, -2.0)            # a little aside, so both show
        fixed = ov.normalize(dup, len(self._items) + 1)
        if fixed is not None:
            self._items.insert(self._sel + 1, fixed)
            self._sel += 1
            self._refresh_list()
            self._rebuild_editor()
            self.selectionChanged.emit()
            self.changed.emit()

    def _move(self, by: int):
        i, j = self._sel, self._sel + by
        if not (0 <= i < len(self._items) and 0 <= j < len(self._items)):
            return
        self._items[i], self._items[j] = self._items[j], self._items[i]
        self._sel = j
        self._refresh_list()
        self.selectionChanged.emit()
        self.changed.emit()

    def _delete_selected(self):
        self.delete_item(self._sel)

    def _delete_all(self):
        # (The gridline labels stay: they belong to the Map tab.)
        keep = [it for it in self._items if it.get("kind") == "text" and it.get("grid")]
        if len(keep) == len(self._items):
            return
        self._items = keep
        self._sel = -1
        self._refresh_list()
        self._rebuild_editor()
        self.selectionChanged.emit()
        self.changed.emit()
        self.message.emit("Deleted every overlay. Undo brings them back.")

    # ======================================================================
    # The selected item
    # ======================================================================
    def _clear_editor(self):
        def clear(layout):
            while layout.count():
                entry = layout.takeAt(0)
                w = entry.widget()
                if w is not None:
                    # Hidden and deleted later, never here: the widget may be
                    # the very one whose signal led to this rebuild.
                    w.hide()
                    w.deleteLater()
                elif entry.layout() is not None:
                    clear(entry.layout())
        clear(self.editor_box)
        for name in ("text_edit", "table"):
            if hasattr(self, name):
                delattr(self, name)

    def _rebuild_editor(self):
        """Build the selected item's fields afresh (a new selection, or a change
        from the map)."""
        C, T = self.C, self.T
        self._flush_focus()
        self._clear_editor()
        self._built_for = self._sel
        it = self._current()
        heading = self.editor.heading
        if it is None:
            if heading is not None:
                heading.setText("SELECTED")
            self.editor_box.addWidget(C.label(
                "Pick an item in the list (or click it on the map) to move and style it.",
                T.LABEL_SMALL, wrap=True))
            return
        if heading is not None:
            heading.setText(ov.KIND_NAMES[it["kind"]].upper())
        self._syncing = True
        try:
            self._build_name(it)
            self._build_position(it)
            self._build_style(it)
        finally:
            self._syncing = False

    # -- editing helpers ------------------------------------------------------
    def _flush_focus(self):
        """Let a field being typed in finish (for the item it belongs to)
        before the fields are rebuilt or another item is picked."""
        fw = QApplication.focusWidget()
        if fw is not None and self.editor.isAncestorOf(fw):
            fw.clearFocus()

    def _commit(self, item: Dict[str, Any], rebuild: bool = False):
        """Keep an edited copy of the selected item (if it can be drawn)."""
        if self._syncing or self._current() is None or self._built_for != self._sel:
            return
        fixed = ov.normalize(item, self._sel + 1)
        if fixed is None:
            self.message.emit("That doesn't make a drawable shape; kept the last one.")
            self._rebuild_editor()
            return
        self._items[self._sel] = fixed
        self._refresh_list()
        if rebuild:
            self._rebuild_editor()
        self.changed.emit()

    def _set_many(self, values: Dict[str, Any]):
        it = self._current()
        if it is None or self._syncing:
            return
        self._commit(dict(copy.deepcopy(it), **values), rebuild=True)

    def _set(self, key: str, value: Any):
        it = self._current()
        if it is None or self._syncing:
            return
        if it.get(key) == value:
            return
        new = copy.deepcopy(it)
        new[key] = value
        # A few choices show or hide other fields.
        self._commit(new, rebuild=key in ("box", "fill", "label_box"))

    def _deg(self, value: float, lo: float, hi: float, slot) -> Any:
        f = self.C.FloatField(value, lo, hi, decimals=3, suffix="°", width=96)
        f.setToolTip("Degrees; N/S/E/W can be typed too (e.g. 40W, 12.5S)")
        f.valueEdited.connect(lambda _v: slot())
        return f

    def _swatch(self, key: str, title: str, allow_none: bool = False) -> Any:
        sw = self.C.ColorSwatch(28)
        sw.set_color(self._current().get(key) or "none")
        sw.clicked.connect(lambda _c=False: self._pick(key, title, allow_none))
        return sw

    def _pick(self, key: str, title: str, allow_none: bool):
        it = self._current()
        if it is None:
            return
        color = studio_ui.pick_color(it.get(key) if it.get(key) != "none" else "#808080",
                                     title, self, allow_none=allow_none)
        if not color or color == "auto":
            return
        self._set(key, color)
        if key not in ("box", "fill"):
            self._rebuild_editor()            # the swatch shows the new color

    def _slider(self, text: str, key: str, lo: float, hi: float, decimals: int = 1,
                suffix: str = "", tip: str = "") -> Any:
        w = self.C.SliderField(text, float(self._current().get(key, lo)), lo, hi,
                               decimals=decimals, suffix=suffix, inline=True, tip=tip)
        w.name.setFixedWidth(LABEL_W)
        w.valueChanged.connect(lambda v, k=key: self._set(k, float(v)))
        w.committed.connect(lambda v, k=key: self._set(k, float(v)))
        return w

    def _thirds(self, text: str, *cells) -> QHBoxLayout:
        """A row with its name, then three equal columns under a Segmented's
        three buttons (Behind: None · Halo · Box): each cell a widget or None."""
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = self.C.label(text, self.T.LABEL)
        lab.setFixedWidth(LABEL_W)
        row.addWidget(lab)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)              # (a Segmented's own spacing)
        for c in range(3):
            grid.setColumnStretch(c, 1)
            w = cells[c] if c < len(cells) else None
            if w is not None:
                w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                w.setMinimumWidth(0)
                grid.addWidget(w, 0, c)
        row.addLayout(grid, 1)
        return row

    def _width(self, key: str, lo: float, hi: float, tip: str) -> Any:
        """A width in points for `key` (the halo's, the box edge's)."""
        it = self._current() or {}
        f = self.C.FloatField(float(it.get(key, ov.DEFAULTS["text"].get(key, lo))), lo, hi, 1,
                              " pt", width=70)
        f.setFixedHeight(28)
        f.setToolTip(tip)
        f.valueEdited.connect(lambda v, k=key: self._set(k, float(v)))
        return f

    def _seg(self, options, key: str, height: int = 28) -> Any:
        seg = self.C.Segmented(list(options), self._current().get(key), height=height)
        seg.changed.connect(lambda v, k=key: self._set(k, v))
        return seg

    def _pattern_row(self):
        """Solid / Dashed / Dotted / Dash-dot on a row of their own, the full
        width of the panel, each button at least as wide as its word (in
        the label column's row they were squeezed and the words clipped)."""
        seg = self._seg(ov.PATTERNS, "style")
        paint = seg._paint

        def tight():                            # less padding than other rows
            paint()
            for btn, _v in seg._buttons:
                btn.setStyleSheet(btn.styleSheet() + " QPushButton { padding: 0 4px; }")
        seg._paint = tight
        tight()
        font = QFont(seg.font())
        font.setPixelSize(int(getattr(self.T, "UI_FS", 13)))
        font.setBold(True)                       # the picked one is bold
        metrics = QFontMetrics(font)
        for text, value in ov.PATTERNS:
            b = seg.button_for(value)
            if b is not None:
                b.setMinimumWidth(metrics.horizontalAdvance(text) + 14)
                b.setToolTip(f"{text} line")
        self.editor_box.addWidget(self.C.label("Line pattern", self.T.LABEL))
        self.editor_box.addWidget(seg)

    def _chip(self, text: str, key: str, tip: str = "") -> Any:
        chip = self.C.ToggleChip(text, bool(self._current().get(key)), tip, height=28)
        chip.toggled.connect(lambda on, k=key: self._set(k, bool(on)))
        return chip

    def _sub(self, text: str):
        self.editor_box.addWidget(self.C.label(text, self.T.LABEL_STRONG))

    # -- name ----------------------------------------------------------------
    def _build_name(self, it: Dict[str, Any]):
        name = QLineEdit(it["name"])
        name.setStyleSheet(self.T.EDIT)
        name.setFixedHeight(30)
        name.setMaxLength(40)
        name.editingFinished.connect(lambda: self._rename(name.text()))
        self.editor_box.addLayout(self._row("Name", name, stretch=False))

    def _rename(self, text: str):
        text = " ".join(text.split())
        it = self._current()
        if it is not None and text and text != it["name"]:
            self._set("name", text)

    # -- position --------------------------------------------------------------
    def _build_position(self, it: Dict[str, Any]):
        C, T = self.C, self.T
        k, pts = it["kind"], it["points"]
        self._sub("Position")
        if k in ("marker", "text"):
            self.lat = self._deg(pts[0][1], -90, 90, self._edit_point)
            self.lon = self._deg(ov.wrap(pts[0][0]), -360, 360, self._edit_point)
            self.editor_box.addLayout(self._row("Lat, lon", self.lat, ",", self.lon))
            hint = "Or drag it on the map."
        elif k == "arrow":
            self.a_lat = self._deg(pts[0][1], -90, 90, self._edit_arrow)
            self.a_lon = self._deg(ov.wrap(pts[0][0]), -360, 360, self._edit_arrow)
            self.b_lat = self._deg(pts[1][1], -90, 90, self._edit_arrow)
            self.b_lon = self._deg(ov.wrap(pts[1][0]), -360, 360, self._edit_arrow)
            self.editor_box.addLayout(self._row("From", self.a_lat, ",", self.a_lon))
            self.editor_box.addLayout(self._row("To", self.b_lat, ",", self.b_lon))
            hint = "Or drag either end on the map, or the round handle to move it."
        elif k == "rect":
            (lon0, lat0), (lon1, lat1) = pts
            self.r_s = self._deg(lat0, -90, 90, self._edit_rect)
            self.r_n = self._deg(lat1, -90, 90, self._edit_rect)
            self.r_w = self._deg(ov.wrap(lon0), -360, 360, self._edit_rect)
            self.r_e = self._deg(ov.wrap(lon1) if lon1 - lon0 < 360 else ov.wrap(lon0) + 360,
                                 -360, 360, self._edit_rect)
            self.editor_box.addLayout(self._row("Latitude", self.r_s, "to", self.r_n))
            self.editor_box.addLayout(self._row("Longitude", self.r_w, "to", self.r_e))
            whole = lon1 - lon0 >= 359.999
            self.rect_round_btn = self._small(
                "All the way round", self._rect_round,
                "Every longitude: with an edge at a pole, a polar cap", height=28)
            self.rect_round_btn.setEnabled(not whole)
            pole_n = (lat0 + lat1) >= 0
            self.rect_pole_btn = self._small(
                "To the North Pole" if pole_n else "To the South Pole", self._rect_pole,
                "Move the poleward edge to the pole, and go all the way round: the cap "
                "around the pole", height=28)
            self.rect_pole_btn.setEnabled(not (whole and abs(lat1 if pole_n else lat0) >= 90))
            self.editor_box.addLayout(self._row("", self.rect_round_btn, self.rect_pole_btn))
            hint = ("Longitudes run east from the first to the second, so 170°E to 170°W "
                    "crosses the date line, and -180 to 180 goes all the way round. Or drag "
                    "its corners on the map; a box dragged around a pole on a polar view "
                    "makes the cap.")
        elif k in ("ellipse", "circle"):
            self.c_lat = self._deg(pts[0][1], -90, 90, self._edit_round)
            self.c_lon = self._deg(ov.wrap(pts[0][0]), -360, 360, self._edit_round)
            self.editor_box.addLayout(self._row("Center", self.c_lat, ",", self.c_lon))
            if k == "ellipse":
                self.half_w = C.FloatField(it["size"][0], 0.01, 180.0, decimals=2,
                                           suffix="°", width=96)
                self.half_h = C.FloatField(it["size"][1], 0.01, 90.0, decimals=2,
                                           suffix="°", width=96)
                for f in (self.half_w, self.half_h):
                    f.valueEdited.connect(lambda _v: self._edit_round())
                self.editor_box.addLayout(self._row("Half-size", self.half_w, "×",
                                                    self.half_h))
                hint = ("Half-width in degrees of longitude × half-height in degrees of "
                        "latitude. Or drag its handles on the map.")
            else:
                self.radius = C.FloatField(it["size"][0], ov.RADIUS_KM[0], ov.RADIUS_KM[1],
                                           decimals=0, suffix=" km", width=110)
                self.radius.valueEdited.connect(lambda _v: self._edit_round())
                self.editor_box.addLayout(self._row("Radius", self.radius))
                hint = ("A true circle on the Earth: every point of its edge is this far "
                        "from the center. Or drag its handles on the map.")
        else:
            self._build_table(it)
            hint = ("Type in the table (N/S/E/W work), or drag the corners on the map; "
                    "drag a + to add a corner there, right-click a corner to remove it.")
        if k in ov.PATH_KINDS:
            seg = C.Segmented([("Straight", False), ("Great circle", True)],
                              bool(it.get("great_circle")), height=28,
                              tips=["Straight in longitude/latitude",
                                    "Along great circles: the shortest path on the globe"])
            seg.changed.connect(lambda v: self._set("great_circle", bool(v)))
            self.editor_box.addLayout(self._row("Path", seg, stretch=False))
        self.editor_box.addWidget(C.label(hint, T.LABEL_SMALL, wrap=True))

    def _build_table(self, it: Dict[str, Any]):
        T = self.T
        table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels(["Latitude", "Longitude", "Round"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        table.horizontalHeaderItem(2).setToolTip(
            "Round the corner off (a smooth curve) instead of a sharp corner. "
            "Or click a selected corner on the map again.")
        table.verticalHeader().setDefaultSectionSize(26)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setFixedHeight(min(7, len(it["points"]) + 1) * 26 + 10)
        table.setStyleSheet(
            f"QTableWidget {{ background: {T.FIELD}; color: {T.TEXT}; border: 1px solid "
            f"{T.BORDER}; border-radius: 8px; gridline-color: {T.BORDER_OFF}; "
            f"font-size: {T.UI_SMALL_FS + 1}px; }}"
            f"QTableWidget::item:selected {{ background: {T.ACCENT}; color: white; }}"
            f"QHeaderView::section {{ background: {T.CARD}; color: {T.MUTED}; border: none; "
            f"border-bottom: 1px solid {T.BORDER}; padding: 4px; "
            f"font-size: {T.UI_SMALL_FS}px; }}"
            f"QTableCornerButton::section {{ background: {T.CARD}; border: none; }}"
            f"QTableWidget QLineEdit {{ background: {T.FIELD}; color: {T.TEXT}; "
            f"border: 1px solid {T.ACCENT}; }}")
        table.verticalHeader().setStyleSheet(
            f"QHeaderView::section {{ background: {T.CARD}; color: {T.FAINT}; border: none; "
            f"padding: 0 6px; font-size: {T.UI_SMALL_FS}px; }}")
        smooth = set(it.get("smooth") or [])
        for i, (lon, lat) in enumerate(it["points"]):
            table.insertRow(i)
            table.setItem(i, 0, QTableWidgetItem(f"{lat:.4f}"))
            table.setItem(i, 1, QTableWidgetItem(f"{ov.wrap(lon):.4f}"))
            check = QTableWidgetItem("")
            if ov.can_smooth(it, i):
                check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                check.setCheckState(Qt.Checked if i in smooth else Qt.Unchecked)
            else:
                check.setFlags(Qt.ItemIsSelectable)      # a line's end: always sharp
                check.setToolTip("A line's ends have only one edge: nothing to round off")
            table.setItem(i, 2, check)
        table.cellChanged.connect(self._on_cell)
        self.table = table
        self.editor_box.addWidget(table)
        row = QHBoxLayout()
        row.setSpacing(6)
        word = "corner" if it["kind"] == "polygon" else "point"
        row.addWidget(self._small(f"+ {word.capitalize()}", self._add_point,
                                  f"Add a {word} after the selected row (half-way to the "
                                  f"next one)"), 1)
        row.addWidget(self.C.danger_style(self._small("Remove", self._remove_point,
                                                 f"Remove the selected {word}")), 1)
        row.addWidget(self._small("Paste list", self._paste_points,
                                  "Type or paste every point at once: latitude, longitude, "
                                  "one per line"), 1)
        self.editor_box.addLayout(row)
        corners = QHBoxLayout()
        corners.setSpacing(6)
        corners.addWidget(self._small("All round", lambda: self._all_smooth(True),
                                      f"Round off every {word} into one smooth curve"), 1)
        corners.addWidget(self._small("All sharp", lambda: self._all_smooth(False),
                                      f"Make every {word} sharp again"), 1)
        self.editor_box.addLayout(self._row("Corners", corners))

    def _edit_point(self):
        it = self._current()
        if it is None:
            return
        new = copy.deepcopy(it)
        new["points"] = [[self.lon.value(), self.lat.value()]]
        self._commit(new)

    def _edit_arrow(self):
        it = self._current()
        if it is None:
            return
        new = copy.deepcopy(it)
        new["points"] = [[self.a_lon.value(), self.a_lat.value()],
                         [self.b_lon.value(), self.b_lat.value()]]
        self._commit(new)

    def _edit_rect(self):
        it = self._current()
        if it is None:
            return
        west = self.r_w.value()
        width = (self.r_e.value() - west) % 360.0 or 360.0
        new = copy.deepcopy(it)
        new["points"] = [[west, min(self.r_s.value(), self.r_n.value())],
                         [west + width, max(self.r_s.value(), self.r_n.value())]]
        self._commit(new)

    def _rect_round(self):
        """Every longitude (a band of latitudes, or with an edge at a pole, a cap)."""
        it = self._current()
        if it is None or it["kind"] != "rect":
            return
        new = copy.deepcopy(it)
        (lon0, lat0), (_lon1, lat1) = it["points"]
        new["points"] = [[lon0, lat0], [lon0 + 360.0, lat1]]
        self._commit(new, rebuild=True)

    def _rect_pole(self):
        """The cap around the nearer pole: the poleward edge at the pole, and
        all the way round."""
        it = self._current()
        if it is None or it["kind"] != "rect":
            return
        new = copy.deepcopy(it)
        (lon0, lat0), (_lon1, lat1) = it["points"]
        if lat0 + lat1 >= 0:
            lat1 = 90.0
        else:
            lat0 = -90.0
        new["points"] = [[lon0, lat0], [lon0 + 360.0, lat1]]
        self._commit(new, rebuild=True)

    def _edit_round(self):
        it = self._current()
        if it is None:
            return
        new = copy.deepcopy(it)
        new["points"] = [[self.c_lon.value(), self.c_lat.value()]]
        new["size"] = ([self.half_w.value(), self.half_h.value()] if it["kind"] == "ellipse"
                       else [self.radius.value()])
        self._commit(new)

    def _all_smooth(self, on: bool):
        it = self._current()
        if it is None or it["kind"] not in ov.NODE_KINDS:
            return
        self._commit(ov.set_all_smooth(it, on), rebuild=True)

    def _on_cell(self, row: int, col: int):
        if self._syncing:
            return
        it = self._current()
        table = getattr(self, "table", None)
        if it is None or table is None or not 0 <= row < len(it["points"]):
            return
        cell = table.item(row, col)
        if col == 2:
            on = cell is not None and cell.checkState() == Qt.Checked
            if on != (row in (it.get("smooth") or [])):
                self._commit(ov.toggle_smooth(it, row))
            return
        lo, hi = (-90.0, 90.0) if col == 0 else (-360.0, 360.0)
        v = _parse_deg(cell.text() if cell is not None else "", lo, hi)
        lon, lat = it["points"][row]
        if v is None:
            self.message.emit("Type a number of degrees, like 12.5, -40 or 40W.")
            self._syncing = True
            if cell is not None:
                cell.setText(f"{lat:.4f}" if col == 0 else f"{ov.wrap(lon):.4f}")
            self._syncing = False
            return
        new = copy.deepcopy(it)
        new["points"][row] = [lon, v] if col == 0 else [ov.unwrap(v, lon), lat]
        self._commit(new)

    def _selected_row(self) -> int:
        table = getattr(self, "table", None)
        return table.currentRow() if table is not None else -1

    def _add_point(self):
        it = self._current()
        if it is None:
            return
        pts = it["points"]
        row = self._selected_row()
        row = row if 0 <= row < len(pts) else len(pts) - 1
        a = pts[row]
        if row + 1 < len(pts) or it["kind"] == "polygon":
            b = pts[(row + 1) % len(pts)]
            b = [ov.unwrap(b[0], a[0]), b[1]]
            lon, lat = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        else:
            prev = pts[row - 1] if row > 0 else [a[0] - 5, a[1]]
            lon = a[0] + (a[0] - ov.unwrap(prev[0], a[0]))
            lat = max(-90.0, min(90.0, a[1] + (a[1] - prev[1])))
        new = ov.insert_node(it, row, lon, lat)
        self._commit(new, rebuild=True)
        table = getattr(self, "table", None)
        if table is not None:
            table.selectRow(row + 1)

    def _remove_point(self):
        it = self._current()
        row = self._selected_row()
        if it is None:
            return
        if row < 0:
            self.message.emit("Pick the row to remove first.")
            return
        new = ov.delete_node(it, row)
        if new is None:
            need = ov.NODE_KINDS.get(it["kind"], 0)
            self.message.emit(f"A {ov.KIND_NAMES[it['kind']].lower()} needs at least "
                              f"{need} points.")
            return
        self._commit(new, rebuild=True)

    def _paste_points(self):
        it = self._current()
        if it is None:
            return
        shp = ov.shapes_module()
        text, ok = QInputDialog.getMultiLineText(
            self, "Points", "Latitude, longitude — one point per line "
            "(N/S/E/W work too, e.g. 55.5N 10E):", shp.format_nodes(it["points"]))
        if not ok:
            return
        try:
            nodes = shp.parse_nodes(text)
        except ValueError as exc:
            self.message.emit(str(exc))
            return
        need = ov.NODE_KINDS[it["kind"]]
        if len(nodes) < need:
            self.message.emit(f"A {ov.KIND_NAMES[it['kind']].lower()} needs at least "
                              f"{need} points.")
            return
        new = copy.deepcopy(it)
        if len(nodes) != len(new["points"]):
            new["smooth"] = []                  # other corners: start sharp
        new["points"] = [list(p) for p in nodes]
        self._commit(new, rebuild=True)

    # -- style -------------------------------------------------------------------
    def _build_style(self, it: Dict[str, Any]):
        C, T = self.C, self.T
        k = it["kind"]
        box = self.editor_box
        if k == "marker":
            self._sub("Marker")
            seg = C.Segmented([(g, code) for g, code, _n in ov.MARKERS], it["marker"],
                              height=30, tips=[n for _g, _c, n in ov.MARKERS])
            seg.changed.connect(lambda v: self._set("marker", v))
            box.addWidget(seg)
            box.addWidget(self._slider("Size", "msize", 2, 40, 1, " pt"))
            box.addLayout(self._row("Fill", self._swatch("color", "Marker color")))
            box.addLayout(self._row("Edge", self._swatch("edge", "Marker edge", True)))
            box.addWidget(self._slider("Edge width", "width", 0, 5, 1, " pt"))
            self._sub("Label")
            label = QLineEdit(it["label"])
            label.setPlaceholderText("None")
            label.setStyleSheet(T.EDIT)
            label.setFixedHeight(30)
            label.editingFinished.connect(lambda: self._set("label", label.text()))
            box.addLayout(self._row("Text", label, stretch=False))
            box.addLayout(self._row("Side", self._seg(ov.LABEL_SIDES, "label_side"),
                                    stretch=False))
            box.addWidget(self._slider("Size", "label_size", 6, 36, 0, " pt"))
            box.addLayout(self._row("Color", self._swatch("label_color", "Label color")))
            # A box behind the label: its fill, edge and padding.
            box.addWidget(self._chip("Box behind the label", "label_box",
                                     "A box behind the label: its fill, edge and padding "
                                     "below"))
            if it.get("label_box"):
                box.addLayout(self._row("Box fill", self._swatch("label_box_color", "Box fill",
                                                                 True)))
                box.addLayout(self._row("Box edge", self._swatch("label_box_edge", "Box edge",
                                                                 True)))
                box.addWidget(self._slider("Edge width", "label_box_edge_width", 0, 5, 1,
                                           " pt"))
                box.addWidget(self._slider("Padding", "label_box_pad", 0, 20, 1, " pt",
                                           "The space between the label's text and the "
                                           "box's edge"))
            if "value" in it:
                self._build_value(it)
        elif k == "text" and it.get("grid"):
            # A gridline label: listed and edited in the Map tab (Shape, frame
            # & labels › By hand), its look in ⚙ Labels there.
            self._sub("Gridline label")
            box.addWidget(self.C.label(
                "A gridline label placed by hand. Its place and words are in the Map tab › "
                "Shape, frame & labels › By hand; its look in ⚙ Labels there. Drag it on "
                "the map to move it.", T.LABEL_SMALL, wrap=True))
        elif k == "text":
            self._sub("Text")
            text = QLineEdit(it["text"])
            text.setStyleSheet(T.EDIT)
            text.setFixedHeight(30)
            text.editingFinished.connect(lambda: self._set("text", text.text()))
            text.setToolTip("The words on the map. \\n starts a new line.")
            self.text_edit = text
            box.addLayout(self._row("Text", text, stretch=False))
            box.addWidget(self._slider("Size", "fontsize", 6, 48, 0, " pt"))
            # Color, and Symbols (ui/symbols.py) for the text at the row's right:
            # in thirds, the color as wide as Behind's None (_thirds).
            from esdtools.ui import symbols
            self.text_symbols = symbols.button([text], height=28)
            box.addLayout(self._thirds("Color", self._swatch("color", "Text color"), None,
                                       self.text_symbols))
            style_row = QHBoxLayout()
            style_row.setSpacing(6)
            style_row.addWidget(self._chip("Bold", "bold"))
            style_row.addWidget(self._chip("Italic", "italic"))
            box.addLayout(self._row("Style", style_row, stretch=False))
            box.addLayout(self._row("Align", self._seg(ov.ALIGNS, "align"), stretch=False))
            box.addWidget(self._slider("Rotation", "rotation", -90, 90, 0, "°"))
            box.addLayout(self._row("Behind", self._seg(ov.TEXT_BOXES, "box"), stretch=False))
            # Under None · Halo · Box, a third each: the halo's color and
            # width; or the box's color, its edge's color and its edge's width.
            if it["box"] == "halo":
                box.addLayout(self._thirds("", self._swatch("box_color", "Halo color"),
                                           self._width("box_width", 0.5, 20.0,
                                                       "The halo's width round the "
                                                       "letters"), None))
            elif it["box"] == "box":
                box.addLayout(self._thirds(
                    "", self._swatch("box_color", "Box color"),
                    self._swatch("box_edge", "Box edge color", True),
                    self._width("box_edge_width", 0.0, 10.0,
                                "The box's edge's width (0: no edge)")))
            if it["box"] != "none":
                box.addWidget(self._slider("Opacity", "box_alpha", 0, 1, 2, "",
                                           "How solid the halo or box is"))
        elif k == "arrow":
            self._sub("Arrow")
            box.addLayout(self._row("Color", self._swatch("color", "Arrow color")))
            box.addWidget(self._slider("Width", "width", 0.3, 10, 1, " pt"))
            box.addWidget(self._slider("Head", "head", 4, 40, 0, " pt",
                                       "How big the arrowhead is"))
            self._pattern_row()
        else:
            self._sub("Edge")
            box.addLayout(self._row("Color", self._swatch("edge", "Edge color", True)))
            box.addWidget(self._slider("Width", "width", 0, 10, 1, " pt",
                                       "Edge width (0 for no edge)"))
            self._pattern_row()
            if k != "line":
                self._sub("Fill")
                box.addLayout(self._row("Color", self._swatch("fill", "Fill color", True)))
                alpha = self._slider("Opacity", "fill_alpha", 0, 1, 2, "",
                                     "0 is see-through, 1 is solid")
                alpha.setEnabled(it["fill"] != "none")
                box.addWidget(alpha)

    def _build_value(self, it: Dict[str, Any]):
        """A marker put down by Find extremes: the value it carries."""
        from esdtools.core import extremes as ex
        C, T = self.C, self.T
        self._sub("Value here")
        word = {"max": "Maximum", "min": "Minimum"}.get(it.get("value_kind"), "Value")
        text = f"{word}: {ex.fmt(it['value'], it.get('value_units', ''))}"
        if it.get("value_layer"):
            text += f", of {it['value_layer']}"
        prom = it.get("value_prominence")
        if isinstance(prom, float) and prom == prom:
            text += f" (prominence {ex.fmt(prom, it.get('value_units', ''))})"
        self.value_note = C.label(text, T.LABEL_SMALL, wrap=True)
        self.editor_box.addWidget(self.value_note)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.value_label_btn = self._small(
            "Label with the value",
            lambda: self._set_label(ex.fmt(it["value"], it.get("value_units", ""))),
            "Write the value next to the marker")
        self.value_number_btn = self._small(
            "Number only", lambda: self._set_label(ex.fmt(it["value"])),
            "Write the value without its units")
        row.addWidget(self.value_label_btn)
        row.addWidget(self.value_number_btn)
        row.addStretch(1)
        self.editor_box.addLayout(row)

    def _set_label(self, text: str):
        it = self._current()
        if it is None or it.get("label") == text:
            return
        new = copy.deepcopy(it)
        new["label"] = text
        self._commit(new, rebuild=True)

    # ======================================================================
    # CITIES and DAY & NIGHT (the map's own content)
    # ======================================================================
    def _build_cities(self):
        C, T = self.C, self.T
        card = C.Card()
        self.city_clear = self._small("Reset", self._clear_cities,
                                      "Every city setting back to its default: the markers "
                                      "off, the name list empty, their look as at first",
                                      height=26)
        C.danger_style(self.city_clear)
        self._heading(card, "CITIES", self.city_clear)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.city_chips: Dict[str, Any] = {}
        for key, text, tip in (
                ("capitals", "Capitals", "National capitals"),
                ("cities", "Cities", "Cities over a population limit (1 million to start)"),
                ("named_cities", "By name", "Cities you list by name (type them with "
                                            "⚙ Cities)")):
            chip = C.ToggleChip(text, bool(self._content.get(key)), tip, height=30)
            chip.clicked.connect(lambda on, k=key: self._on_city_chip(k, bool(on)))
            chips.addWidget(chip, 1)
            self.city_chips[key] = chip
        card.body.addLayout(chips)
        # (What is shown, "Off" or "Capitals, …", is on the last row, beside ⚙ Cities.)
        self.city_summary = C.label("", T.LABEL_SMALL)
        self.city_summary.setWordWrap(True)
        # A line through the cities listed by name, in the order listed: an
        # overlay of its own (Line), to restyle, edit or delete like any other.
        conn = QHBoxLayout()
        conn.setSpacing(6)
        self.city_line_btn = C.ghost_button(
            "╱ Connect cities", self._connect_cities,
            "Draw a line from city to city, in the order the names are listed (⚙ Cities). "
            "It is added to the overlays as a Line, to restyle or edit.", height=30, pad_x=8)
        conn.addWidget(self.city_line_btn)
        try:
            self.city_line_btn.setEnabled(len(self.cg.city_spec(self._content)["names"]) >= 2)
        except Exception:                          # noqa: BLE001 - on until synced
            pass
        # Great circle on or off (off: straight in longitude and latitude).
        from esdtools.ui.widgets import Switch
        conn.addStretch(1)
        tip = ("On: the shortest way over the globe, as a flight goes. Off: straight in "
               "longitude and latitude (straight on a Plate Carrée map).")
        self.city_great_switch = Switch(True, tip)
        conn.addWidget(self.city_great_switch)
        great_label = C.label("Great circle", T.LABEL_SMALL)
        great_label.setToolTip(tip)
        conn.addWidget(great_label)
        card.body.addLayout(conn)
        # What is shown, and ⚙ Cities, below Connect cities and Great circle.
        gear = QHBoxLayout()
        gear.addWidget(self.city_summary, 1)
        gear.addWidget(self.C.settings_button(
            "Cities", self.show_cities, "Settings for the cities: population limit, city "
            "names, and how markers and names look", height=30, pad_x=8))
        card.body.addLayout(gear)
        self.col.addWidget(card)

    def _connect_cities(self):
        """An overlay line through the cities named in ⚙ Cities, in that order."""
        names = list(self.cg.city_spec(self._content)["names"])
        if len(names) < 2:
            self.message.emit("List at least two cities by name first (⚙ Cities, By name).")
            self.show_cities()
            return
        try:
            from esdtools.maps import naturalearth
            found, missing = naturalearth.place_points(names, self.cg.city_scale(self._content))
        except Exception as exc:                   # noqa: BLE001 - said, nothing drawn
            self.message.emit(f"Couldn't read Natural Earth's cities: {exc}")
            return
        if len(found) < 2:
            self.message.emit("Fewer than two of the listed cities were found"
                              + (f" (not found: {', '.join(missing)})." if missing else "."))
            return
        great = self.city_great_switch.isChecked()
        item = ov.new_item("line", [(lon, lat) for _name, lon, lat in found], (),
                           self._items, great)
        if item is None:
            return
        item["name"] = " – ".join(name for name, _lon, _lat in found)[:60]
        item = ov.normalize(item, len(self._items) + 1) or item
        self._append(item)
        how = "great-circle" if great else "straight"
        self.message.emit(f"Added a {how} line through {len(found)} cities"
                          + (f" (not found: {', '.join(missing)})" if missing else "") + ".")

    # ======================================================================
    # LEGEND (render/legend.py): its entries are the layers' Legend labels
    # ======================================================================
    # ======================================================================
    # STANDARD REGIONS (core/ref_regions.py; render/region_outlines.py)
    # ======================================================================
    REGION_SHOWS = [("None", "none"), ("AR6 reference regions (all 58)", "all"),
                    ("AR6 land regions", "land"), ("AR6 ocean regions", "ocean"),
                    ("CMIP7 domains", "cmip7"), ("Chosen regions", "list")]

    def _build_regions(self):
        """The standard regions on the map: the IPCC AR6 reference regions
        (CMIP6) or the CMIP7 domains, their outlines and acronyms."""
        from PySide6.QtWidgets import QGridLayout
        from esdtools.render.defaults import DEFAULT_OPTIONS
        from esdtools.ui.region_picker import RegionPicker
        from esdtools.ui.widgets import Switch
        C, T = self.C, self.T
        self._regions: Dict[str, Any] = dict(DEFAULT_OPTIONS["regions"])
        card = self.regions_card = C.Card()
        reset = C.ghost_button("Reset", lambda _c=False: self.reset_regions(),
                               "No standard regions, and their look back to the default "
                               "(you are asked first)", height=26, pad_x=10)
        reset.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.danger_style(reset)
        C.fit_text(reset, 10)
        self.regions_reset_btn = reset
        self._heading(card, "STANDARD REGIONS", reset)
        card.body.addWidget(C.label("Show", T.LABEL))
        self.regions_show = C.combo(self.REGION_SHOWS, "none")
        self.regions_show.setFixedHeight(30)
        self.regions_show.setToolTip(
            "The IPCC AR6 WGI reference regions (Iturbide et al. 2020), the CMIP6 "
            "standard regions; or the CMIP7 output domains (global, the hemispheres, "
            "south of 30°S, Antarctica, Greenland)")
        self.regions_show.currentIndexChanged.connect(
            lambda _i: self._set_regions("show", self.regions_show.currentData() or "none"))
        card.body.addWidget(self.regions_show)
        self.regions_pick_label = C.label("Regions", T.LABEL)
        card.body.addWidget(self.regions_pick_label)
        self.regions_picker = RegionPicker()
        self.regions_picker.changed.connect(lambda keys: self._set_regions("codes", keys))
        card.body.addWidget(self.regions_picker)
        look = QGridLayout()
        look.setHorizontalSpacing(8)
        look.setVerticalSpacing(3)
        self.regions_color = C.ColorSwatch(28)
        self.regions_color.setToolTip("The outlines' and acronyms' color")
        self.regions_color.clicked.connect(lambda _c=False: self._pick_regions_color())
        self.regions_width = C.FloatField(1.0, 0.1, 8.0, decimals=1, suffix=" pt", width=76)
        self.regions_width.setToolTip("How thick the outlines are")
        self.regions_width.valueEdited.connect(lambda v: self._set_regions("width", float(v)))
        self.regions_labels = Switch(True)
        self.regions_labels.setToolTip("Each region's acronym at its middle (MED, NES …)")
        self.regions_labels.toggled.connect(lambda on: self._set_regions("labels", bool(on)))
        self.regions_size = C.FloatField(8.0, 4.0, 30.0, decimals=1, suffix=" pt", width=76)
        self.regions_size.setToolTip("The acronyms' size")
        self.regions_size.valueEdited.connect(
            lambda v: self._set_regions("label_size", float(v)))
        for c, (name, w) in enumerate((("Color", self.regions_color),
                                       ("Width", self.regions_width),
                                       ("Labels", self.regions_labels),
                                       ("Size", self.regions_size))):
            look.addWidget(C.label(name, T.LABEL_SMALL), 0, c)
            look.addWidget(w, 1, c)
        look.setColumnStretch(4, 1)
        self.regions_look = QWidget()
        self.regions_look.setLayout(look)
        card.body.addWidget(self.regions_look)
        self.regions_note = C.label(
            "AR6: Iturbide et al. (2020), doi:10.5194/essd-12-2959-2020 (CC BY 4.0). Land "
            "regions reach into the sea; for land only, add a land mask (Pre-process › "
            "Mask). CMIP7's Antarctica and Greenland are drawn as AR6's (EAN + WAN; GIC, "
            "with Iceland).", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.regions_note)
        self.col.addWidget(card)
        self._show_regions()

    def regions_options(self) -> Dict[str, Any]:
        out = dict(self._regions)
        out["codes"] = list(out.get("codes") or [])
        return out

    def set_regions(self, values: Optional[Dict[str, Any]]) -> None:
        """Show saved settings (a plot file, Undo) without a signal."""
        from esdtools.render.defaults import DEFAULT_OPTIONS
        self._regions = dict(DEFAULT_OPTIONS["regions"])
        for k, v in (values or {}).items():
            if k in self._regions:
                self._regions[k] = v
        self._show_regions()

    def _set_regions(self, key: str, value: Any) -> None:
        if self._regions.get(key) == value:
            return
        self._regions[key] = value
        if key == "codes" and value and self._regions.get("show") != "list":
            self._regions["show"] = "list"      # (regions picked: show them)
        self._show_regions()
        self.regionsChanged.emit()

    def _pick_regions_color(self) -> None:
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._regions.get("color") or "#B0306A",
                                     "Standard regions", self, allow_none=False)
        if color and color.startswith("#"):
            self._set_regions("color", color)

    def _show_regions(self) -> None:
        r = self._regions
        show = r.get("show") or "none"
        blocked = self.regions_show.blockSignals(True)
        self.regions_show.setCurrentIndex(max(0, self.regions_show.findData(show)))
        self.regions_show.blockSignals(blocked)
        self.regions_picker.set_keys(r.get("codes") or [])
        for w in (self.regions_pick_label, self.regions_picker):
            w.setVisible(show == "list")
        self.regions_look.setEnabled(show != "none")
        self.regions_color.set_color(r.get("color") or "#B0306A")
        self.regions_width.set_value(float(r.get("width") or 1.0))
        blocked = self.regions_labels.blockSignals(True)
        self.regions_labels.setChecked(bool(r.get("labels", True)))
        self.regions_labels.blockSignals(blocked)
        self.regions_size.set_value(float(r.get("label_size") or 8.0))
        self.regions_size.setEnabled(bool(r.get("labels", True)))

    # ======================================================================
    # MAP INSET (render/insets.py)
    # ======================================================================
    INSET_KINDS = [("None", "none"), ("Locator globe", "locator"), ("Zoomed region", "zoom")]
    INSET_SWATCH_W = 104                       # (a color chip: "Transparent" fits)
    INSET_FIELD_W = 66                         # (a number: "100 %", "0.5 pt" fit)
    INSET_GAP = 14                             # (between the groups on a row)
    INSET_CORNERS = [("Lower left", "lower left"), ("Lower right", "lower right"),
                     ("Upper left", "upper left"), ("Upper right", "upper right")]

    def _build_inset(self):
        """A small map in a corner: a locator globe (the view outlined on it) or
        a zoomed region (drawn larger, with the layers; its box on the map)."""
        from esdtools.render.defaults import DEFAULT_OPTIONS
        C, T = self.C, self.T
        self._inset: Dict[str, Any] = copy.deepcopy(DEFAULT_OPTIONS["inset"])
        card = self.inset_card = C.Card()
        reset = C.ghost_button("Reset", lambda _c=False: self.reset_inset(),
                               "No inset, and its settings back to the default", height=26,
                               pad_x=10)
        reset.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.danger_style(reset)
        C.fit_text(reset, 10)
        self.inset_reset_btn = reset
        self._heading(card, "MAP INSET", reset)
        self.inset_kind = C.Segmented(self.INSET_KINDS, "none", height=28,
                                      tips=["No inset",
                                            "The whole globe in a corner, centred where the "
                                            "map looks, with the map's view outlined on it",
                                            "A region drawn larger in a corner, with the "
                                            "layers; its box outlined on the map"])
        self.inset_kind.changed.connect(lambda v: self._set_inset("kind", str(v)))
        card.body.addWidget(self.inset_kind)
        self.inset_corner = C.combo(self.INSET_CORNERS, "lower left")
        self.inset_corner.setFixedHeight(28)
        self.inset_corner.currentIndexChanged.connect(
            lambda _i: self._set_inset("corner", self.inset_corner.currentData()))
        self.inset_size = C.FloatField(30.0, 15.0, 50.0, decimals=0, suffix=" %", width=76)
        self.inset_size.setToolTip("Its side, as a share of the map's shorter side")
        self.inset_size.valueEdited.connect(lambda v: self._set_inset("size", float(v) / 100.0))
        self.inset_color = C.ColorSwatch(28)
        self.inset_color.setToolTip("The color of the inset's frame, and of the outline "
                                    "(the view on the globe, the region on the map)")
        self.inset_color.clicked.connect(lambda _c=False: self._pick_inset_color())
        self.inset_width = C.FloatField(1.5, 0.2, 6.0, decimals=1, suffix=" pt", width=76)
        self.inset_width.setToolTip("How thick the frame and the outline are")
        self.inset_width.valueEdited.connect(lambda v: self._set_inset("width", float(v)))
        # Fine tuning: moved from its corner (X right, Y up), a share of the
        # map's width and height.
        self.inset_dx = C.FloatField(0.0, -90.0, 90.0, decimals=1, suffix=" %", width=76)
        self.inset_dx.setToolTip("Move it right (or left, below 0) from its corner, as a "
                                 "share of the map's width")
        self.inset_dx.valueEdited.connect(lambda v: self._set_inset("dx", float(v) / 100.0))
        self.inset_dy = C.FloatField(0.0, -90.0, 90.0, decimals=1, suffix=" %", width=76)
        self.inset_dy.setToolTip("Move it up (or down, below 0) from its corner, as a "
                                 "share of the map's height")
        self.inset_dy.valueEdited.connect(lambda v: self._set_inset("dy", float(v) / 100.0))
        # Its own map: land and ocean, coastlines, gridlines and their labels.
        # A color can be Transparent (not drawn) or the map style's own (the
        # picker's Reset to default).
        self.inset_swatches: Dict[str, Any] = {}
        self.inset_fields: Dict[str, Any] = {}

        def swatch(key, tip):
            w = C.ColorSwatch(28)
            w.setFixedWidth(self.INSET_SWATCH_W)   # ("Transparent" fits)
            w.setToolTip(tip)
            w.clicked.connect(lambda _c=False, _k=key: self._pick_inset_look(_k))
            self.inset_swatches[key] = w
            return w

        def field(key, lo, hi, tip, scale=1.0, decimals=1, suffix=" pt"):
            w = C.FloatField(lo, lo, hi, decimals=decimals, suffix=suffix,
                             width=self.INSET_FIELD_W)
            w.setToolTip(tip)
            w.valueEdited.connect(lambda v, _k=key, _s=scale: self._set_inset(_k, float(v) / _s))
            self.inset_fields[key] = (w, scale)
            return w

        def group(name, *widgets):
            """A label over its controls, the controls side by side and close
            (a color and its width read as one setting)."""
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(3)
            v.addWidget(C.label(name, T.LABEL_SMALL))
            h = QHBoxLayout()
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(4)
            for w in widgets:
                h.addWidget(w)
            v.addLayout(h)
            return box

        def row(*groups):
            """Groups left to right, the same gap between each (not columns)."""
            h = QHBoxLayout()
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(self.INSET_GAP)
            for g in groups:
                h.addWidget(g, 0, Qt.AlignLeft | Qt.AlignBottom)
            h.addStretch(1)
            return h

        # The corner list only as wide as its longest name and its arrow (the
        # style's font size, 10 px padding, 30 px arrow, its border).
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont(self.inset_corner.font())
        from esdtools.ui import theme as app_theme
        font.setPixelSize(int(app_theme.FS))
        fm = QFontMetrics(font)
        longest = max(fm.horizontalAdvance(text) for text, _v in self.INSET_CORNERS)
        self.inset_corner.setFixedWidth(longest + 10 + 30 + 6)
        self.inset_color.setFixedWidth(self.INSET_SWATCH_W)
        for f in (self.inset_dx, self.inset_dy, self.inset_size, self.inset_width):
            f.setFixedWidth(self.INSET_FIELD_W)
        self.inset_width.setToolTip("How thick the frame and the outline are")
        look = QVBoxLayout()
        look.setContentsMargins(0, 0, 0, 0)
        look.setSpacing(8)
        look.addLayout(row(group("Corner", self.inset_corner),
                           group("X (right)", self.inset_dx),
                           group("Y (up)", self.inset_dy),
                           group("Size", self.inset_size)))
        look.addLayout(row(
            group("Frame", self.inset_color, self.inset_width),
            group("Shade", swatch("shade", "Fill the map's view on the globe, or the "
                                           "region's box on the map (Transparent: no fill)"),
                  field("shade_alpha", 5.0, 100.0, "How strong the shade is (its opacity)",
                        100.0, 0, " %"))))
        heading = C.label("The inset's map", T.LABEL)
        heading.setContentsMargins(0, 6, 0, 0)
        look.addWidget(heading)
        look.addLayout(row(group("Land", swatch("land", "The land's color (Transparent: "
                                                        "none)")),
                           group("Ocean", swatch("ocean", "The ocean's color (Transparent: "
                                                          "none)"))))
        look.addLayout(row(
            group("Coastlines", swatch("coast_color", "The coastlines' color (Transparent: "
                                                      "no coastlines)"),
                  field("coast_width", 0.1, 5.0, "How thick the coastlines are")),
            group("Gridlines", swatch("grid_color", "Lines of longitude and latitude "
                                                    "(Transparent: none)"),
                  field("grid_width", 0.1, 3.0, "How thick the gridlines are"))))
        look.addLayout(row(
            group("Grid labels", swatch("label_color", "Longitudes and latitudes at the "
                                                       "inset's left and bottom (Transparent: "
                                                       "none)"),
                  field("label_size", 4.0, 16.0, "The labels' size"))))
        self.inset_look = QWidget()
        self.inset_look.setLayout(look)
        card.body.addWidget(self.inset_look)
        # The zoomed region: its box (west, east, south, north), or a standard
        # region's or a mode's.
        self.inset_zoom_box = QWidget()
        zl = QVBoxLayout(self.inset_zoom_box)
        zl.setSpacing(8)
        zl.setContentsMargins(0, 0, 0, 6)          # (a little room before Corner)
        zl.addWidget(C.label("The region (east from its west edge)", T.LABEL))
        self.inset_edges = []
        edges = []
        for name, lo, hi, tip in (
                ("West", -360.0, 360.0, "The region's west edge (the box runs east from it)"),
                ("East", -360.0, 360.0, "The region's east edge"),
                ("South", -90.0, 90.0, "The region's south edge"),
                ("North", -90.0, 90.0, "The region's north edge")):
            f = C.FloatField(0.0, lo, hi, decimals=1, suffix="°", width=74)
            f.setToolTip(tip)
            f.valueEdited.connect(lambda _v: self._inset_box_typed())
            self.inset_edges.append(f)
            edges.append(group(name, f))
        zl.addLayout(row(*edges))
        from esdtools.core import ref_regions as RR
        from esdtools.core.modes import MODES
        choices = [("Pick one…", "")] + [(f"{m.name} (a mode's box)", f"mode:{m.key}")
                                         for m in MODES] + \
            [(f"{r.acronym}  ·  {r.name}", r.key) for r in RR.ar6()]
        self.inset_region = C.combo(choices, "")
        self.inset_region.setFixedHeight(28)
        self.inset_region.setFixedWidth(260)       # (not the card's whole width)
        self.inset_region.setToolTip("A mode of variability's box (Niño 3.4, NAO ...) or an "
                                     "AR6 region's (the box that holds it)")
        self.inset_region.activated.connect(lambda _i: self._inset_from_region())
        zl.addLayout(row(group("Or a region's box", self.inset_region)))
        # Under None / Locator globe / Zoomed region: which region first, then
        # where the inset goes and how it looks.
        card.body.insertWidget(card.body.indexOf(self.inset_look), self.inset_zoom_box)
        self.inset_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.inset_note)
        self.col.addWidget(card)
        self._show_inset()

    def inset_options(self) -> Dict[str, Any]:
        return copy.deepcopy(self._inset)

    def set_inset(self, values: Optional[Dict[str, Any]]) -> None:
        """Show saved settings (a plot file, Undo) without a signal."""
        from esdtools.render.defaults import DEFAULT_OPTIONS
        self._inset = copy.deepcopy(DEFAULT_OPTIONS["inset"])
        for k, v in (values or {}).items():
            if k in self._inset:
                self._inset[k] = copy.deepcopy(v)
        self._show_inset()

    def _set_inset(self, key: str, value: Any) -> None:
        if self._inset.get(key) == value:
            return
        self._inset[key] = value
        self._show_inset()
        self.regionsChanged.emit()             # (the figure's options: drawn again)

    def _inset_box_typed(self) -> None:
        self._set_inset("box", [float(f.value()) for f in self.inset_edges])

    def _inset_from_region(self) -> None:
        key = self.inset_region.currentData() or ""
        box = None
        if key.startswith("mode:"):
            from esdtools.core.modes import MODES_BY_KEY
            mode = MODES_BY_KEY.get(key[5:])
            box = list(mode.box) if mode is not None else None
        elif key:
            from esdtools.core import ref_regions as RR
            r = RR.find(key)
            if r is not None:
                lon0, lon1, lat0, lat1 = r.box
                pad = 2.0                      # (a little round it)
                box = [lon0 - pad, lon1 + pad, max(-90.0, lat0 - pad), min(90.0, lat1 + pad)]
        self.inset_region.setCurrentIndex(0)
        if box is not None:
            self._set_inset("box", [float(v) for v in box])

    def _pick_inset_color(self) -> None:
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._inset.get("color") or "#D7263D", "Inset frame", self,
                                     allow_auto=True, allow_none=False)
        if color == "auto":
            from esdtools.render.defaults import DEFAULT_OPTIONS
            self._set_inset("color", DEFAULT_OPTIONS["inset"]["color"])
        elif color and color.startswith("#"):
            self._set_inset("color", color)

    def _inset_look_color(self, key: str) -> str:
        """What an inset color shows: its own, "none", or the map style's."""
        from esdtools.render import insets
        return insets.look_color(self._inset, key, getattr(self, "_content", None))

    def _pick_inset_look(self, key: str) -> None:
        """A look color: any, Transparent, or Reset to default (the map
        style's own; for the shade, gridlines and labels: none)."""
        from esdtools.render.defaults import DEFAULT_OPTIONS
        from esdtools.ui import studio as studio_ui
        names = {"coast_color": "Inset coastlines", "land": "Inset land",
                 "ocean": "Inset ocean", "shade": "Inset shade",
                 "grid_color": "Inset gridlines", "label_color": "Inset grid labels"}
        now = self._inset.get(key) if key == "shade" else self._inset_look_color(key)
        color = studio_ui.pick_color(now or "none", names.get(key, "Map inset"), self,
                                     allow_auto=True, allow_none=True)
        if not color:
            return                             # (cancelled)
        if color == "auto":
            self._set_inset(key, copy.deepcopy(DEFAULT_OPTIONS["inset"][key]))
        elif color == "none":
            self._set_inset(key, None if key == "shade" else "none")
        elif color.startswith("#"):
            self._set_inset(key, color)

    def _show_inset(self) -> None:
        o = self._inset
        kind = o.get("kind") or "none"
        self.inset_kind.set_value(kind)
        blocked = self.inset_corner.blockSignals(True)
        self.inset_corner.setCurrentIndex(max(0, self.inset_corner.findData(o.get("corner"))))
        self.inset_corner.blockSignals(blocked)
        self.inset_size.set_value(round(100.0 * float(o.get("size") or 0.3)))
        self.inset_color.set_color(o.get("color") or "#D7263D")
        self.inset_width.set_value(float(o.get("width") or 1.5))
        for f, key in ((self.inset_dx, "dx"), (self.inset_dy, "dy")):
            if not f.hasFocus():
                f.set_value(round(100.0 * float(o.get(key) or 0.0), 1))
        for f, v in zip(self.inset_edges, list(o.get("box") or [0, 0, 0, 0])[:4], strict=False):
            if not f.hasFocus():
                f.set_value(float(v))
        for key, w in self.inset_swatches.items():
            v = o.get(key) if key == "shade" else self._inset_look_color(key)
            w.set_color(v if isinstance(v, str) and v.startswith("#") else "none")
        for key, (w, scale) in self.inset_fields.items():
            if not w.hasFocus() and o.get(key) is not None:
                w.set_value(round(float(o[key]) * scale, 2))
        # A width or size only matters when its color is drawn.
        for color, key in (("coast_color", "coast_width"), ("grid_color", "grid_width"),
                           ("label_color", "label_size"), ("shade", "shade_alpha")):
            on = bool(o.get("shade")) if color == "shade" else \
                self._inset_look_color(color) != "none"
            self.inset_fields[key][0].setEnabled(on)
        self.inset_look.setVisible(kind != "none")
        self.inset_zoom_box.setVisible(kind == "zoom")
        note = {"locator": "The globe turns to where the map looks; the map's view is "
                           "outlined on it.",
                "zoom": "The layers drawn again over the region, its box outlined on the "
                        "map in the same color."}.get(kind, "")
        self.inset_note.setText(note)
        self.inset_note.setVisible(bool(note))

    def reset_inset(self) -> None:
        self.set_inset(None)
        self.regionsChanged.emit()

    def reset_regions(self, ask: bool = True) -> bool:
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the standard regions",
                           "Take the standard regions off the map and put their look back "
                           "to the default?", yes="Reset"):
                return False
        self.set_regions(None)
        self.regionsChanged.emit()
        return True

    def _build_legend(self):
        from esdtools.render import legend as lg
        from esdtools.tools.map_workspace.legend_settings import LegendSettings
        C, T = self.C, self.T
        self._legend: Dict[str, Any] = dict(lg.DEFAULTS)
        self._legend_views: list = []
        self._legend_dialog = None
        self._legend_drawn = None              # where it was last drawn (top-left)
        card = self.legend_card = C.Card()
        self.legend_settings = LegendSettings(self.legend, self._set_legend,
                                              put_many=self._set_legend_many, compact=True)
        # ⚙ Legend settings (every setting, in a window: the box's width and
        # padding, the keys' sizes too) and Show at the right of the heading.
        # Reset and Show at the heading's right; ⚙ Legend (every setting, in a
        # window: the title, the box's width and padding, the keys' sizes too)
        # at the card's bottom right.
        self.legend_more_btn = C.settings_button(
            "Legend", lambda: self.open_legend_dialog(),
            "Every setting of the legend in a window: also a title, the box's width, its "
            "padding, the room between entries and the size of each entry's key",
            height=28, pad_x=10)
        self.legend_reset_btn = C.ghost_button(
            "Reset", lambda _c=False: self.reset_legend(),
            "Every setting of the legend back to its default, and the legend off (you are "
            "asked first; the layers' labels stay)", height=26, pad_x=10)
        self.legend_reset_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.danger_style(self.legend_reset_btn)
        C.fit_text(self.legend_reset_btn, 10)
        buttons = QWidget()
        bl = QHBoxLayout(buttons)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        bl.addWidget(self.legend_settings.show_chip)
        bl.addWidget(self.legend_reset_btn)          # (Reset at the right of Show)
        self._heading(card, "LEGEND", buttons)
        # Where it goes first (Where, x, y), then its entries and the rest.
        card.body.addWidget(self.legend_settings.xy_row)
        card.body.addWidget(C.label(
            "Its entries: each layer's Legend label (here, or on the layer's tab: the "
            "same). A layer with none isn't in it.", T.LABEL_SMALL, wrap=True))
        # A box for each layer's label (set_legend_layers), its name above it.
        self.legend_label_box = QVBoxLayout()
        self.legend_label_box.setContentsMargins(0, 0, 0, 0)
        self.legend_label_box.setSpacing(8)
        card.body.addLayout(self.legend_label_box)
        self.legend_label_edits: Dict[int, QLineEdit] = {}
        self._legend_rows: List[Tuple[int, str]] = []
        self._legend_label_set: Callable[[int, str], None] = lambda _i, _t: None
        self._legend_views.append(self.legend_settings)
        card.body.addWidget(self.legend_settings)
        more = QHBoxLayout()
        more.setContentsMargins(0, 0, 0, 0)
        more.addStretch(1)
        more.addWidget(self.legend_more_btn)
        card.body.addLayout(more)
        self.col.addWidget(card)

    def set_legend_layers(self, rows: List[Tuple[int, str, str]],
                          on_edit: Optional[Callable[[int, str], None]] = None) -> None:
        """The layers' Legend labels, a box each: rows = [(layer index, its
        name ("Layer 1 (tas filled)"), its label)]; a box changed calls
        on_edit(index, text). The same rows again only update the texts."""
        if on_edit is not None:
            self._legend_label_set = on_edit
        shape = [(int(i), str(name)) for i, name, _label in rows]
        if shape != self._legend_rows:
            while self.legend_label_box.count():
                item = self.legend_label_box.takeAt(0)
                w = item.widget() if item is not None else None
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            self.legend_label_edits = {}
            C, T = self.C, self.T
            heads = []
            for i, name in shape:
                holder = QWidget()
                box = QVBoxLayout(holder)
                box.setContentsMargins(0, 0, 0, 0)
                box.setSpacing(3)
                head = QHBoxLayout()
                head.setContentsMargins(0, 0, 0, 0)
                head.addWidget(C.label(f"Label: {name}", T.LABEL), 1, Qt.AlignBottom)
                box.addLayout(head)
                heads.append(head)
                edit = QLineEdit()
                edit.setFixedHeight(30)
                edit.setStyleSheet(T.EDIT)
                edit.setPlaceholderText("none: not in the legend")
                edit.setToolTip("What the legend says for this layer (the same as the "
                                "Legend label on the layer's tab). Empty: no entry. "
                                "\\n starts a new line.")
                edit.editingFinished.connect(
                    lambda k=i, e=edit: self._legend_label_set(k, e.text().strip()))
                box.addWidget(edit)
                self.legend_label_box.addWidget(holder)
                self.legend_label_edits[i] = edit
            # Symbols (ui/symbols.py) above the first box's right: into the
            # label last typed in.
            self.legend_symbols = None
            if heads:
                from esdtools.ui import symbols
                self.legend_symbols = symbols.button(list(self.legend_label_edits.values()),
                                                     height=28)
                heads[0].addWidget(self.legend_symbols)
            self._legend_rows = shape
        for i, _name, label in rows:
            edit = self.legend_label_edits.get(int(i))
            if edit is not None and not edit.hasFocus() and edit.text() != (label or ""):
                edit.setText(label or "")

    def legend(self) -> Dict[str, Any]:
        """The legend's settings (figure options › legend)."""
        return dict(getattr(self, "_legend", {}))

    def set_legend(self, values: Optional[Dict[str, Any]]) -> None:
        """Show saved settings (a loaded plot, Undo), without redrawing."""
        from esdtools.render import legend as lg
        self._legend = dict(lg.DEFAULTS)
        self._legend.update({k: v for k, v in (values or {}).items() if k in lg.DEFAULTS})
        if self._legend.get("show") == "on":
            self._legend["show"] = "auto"      # (one switch now: shown, or not)
        self._show_legend()

    def reset_legend(self, ask: bool = True) -> bool:
        """Legend's Reset: every setting back to its default (off). The
        layers' labels stay (they are the layers')."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the legend",
                           "Put every setting of the legend back to its default (and switch "
                           "it off)? The layers' labels stay.\n\nUndo brings them back.",
                           yes="Reset"):
                return False
        from esdtools.render import legend as lg
        self.set_legend(dict(lg.DEFAULTS))
        self.legendChanged.emit()
        return True

    def _set_legend(self, key: str, value: Any) -> None:
        self._set_legend_many({key: value})

    def _set_legend_many(self, values: Dict[str, Any]) -> None:
        """Several settings at once (x, y and At x, y): one redraw."""
        new = {k: v for k, v in values.items() if self._legend.get(k) != v}
        if not new:
            return
        self._legend.update(new)
        self._show_legend()                    # (every view of them: the card, the window)
        self.legendChanged.emit()

    def show_legend_on(self) -> bool:
        """Switch the legend on (a layer was given a Legend label while it was
        off). True when it was off."""
        if self._legend.get("show") != "off":
            return False
        self._set_legend("show", "auto")
        return True

    def show_legend_place(self, corner) -> None:
        """(The canvas.) Where the legend was drawn: its top-left corner in
        the plot's fractions, or None; X and Y show it."""
        self._legend_drawn = tuple(corner) if corner else None
        for view in list(getattr(self, "_legend_views", [])):
            try:
                view.show_drawn(self._legend_drawn)
            except RuntimeError:
                self._legend_views.remove(view)

    def _show_legend(self) -> None:
        for view in list(getattr(self, "_legend_views", [])):
            try:
                view.show_values()
            except RuntimeError:               # (a closed window's)
                self._legend_views.remove(view)

    def open_legend_dialog(self, parent=None):
        """The legend's settings in a window (from a layer's Legend card ⚙),
        kept in step with this tab's Legend card."""
        from esdtools.tools.map_workspace.legend_settings import LegendDialog
        dlg = self._legend_dialog
        if dlg is None:
            dlg = self._legend_dialog = LegendDialog(self.legend, self._set_legend,
                                                     parent or self,
                                                     put_many=self._set_legend_many)
            self._legend_views.append(dlg.settings)
        dlg.settings.show_drawn(self._legend_drawn)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _build_night(self):
        C, T = self.C, self.T
        card = C.Card()
        head = QHBoxLayout()
        head.addWidget(C.label("DAY & NIGHT", T.SECTION), 1)
        self.night_chip = C.ToggleChip("Show", False, "Shade the part of the Earth where "
                                       "it is night at the chosen time", height=26)
        self.night_chip.setFixedWidth(84)
        self.night_chip.clicked.connect(lambda on: self._on_daynight(bool(on)))
        head.addWidget(self.night_chip)
        card.body.addLayout(head)
        # Where it is drawn among the data layers (codegen.NIGHT_LAYERS):
        # under them all, above the shading (the default), above the contour
        # lines, or above the arrows too.
        cg = self.cg
        self.night_layer_seg = C.Segmented(
            [(label, key) for key, (label, _z) in cg.NIGHT_LAYERS.items()], "shading",
            height=28,
            tips=["Under every data layer and the coastlines",
                  "Over the filled and gridded layers, under contour lines and arrows "
                  "(the default)",
                  "Over the filled and gridded layers and the contour lines, under the "
                  "arrows",
                  "Over every data layer, arrows included, and the coastlines"])
        self.night_layer_seg.changed.connect(lambda v: self.contentChanged.emit(
            "content", {"night.layer": v}, True))
        self.night_layer_seg.setEnabled(bool(self._content.get("daynight")))
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(C.label("Draw over", T.LABEL))
        line.addWidget(self.night_layer_seg, 1)
        # Short words, the small font, each button as wide as its word: none
        # is cut off in the narrow sidebar.
        C.fit_segmented(self.night_layer_seg, T, font_px=T.UI_SMALL_FS)
        card.body.addLayout(line)
        line = QHBoxLayout()
        self.night_summary = C.label("", T.LABEL_SMALL)
        self.night_summary.setWordWrap(True)
        line.addWidget(self.night_summary, 1)
        line.addWidget(self.C.settings_button(
            "Day & night", self.show_daynight, "Settings for day and night: time, time "
            "zone, shading and NASA's night lights", height=30, pad_x=8))
        card.body.addLayout(line)
        self.col.addWidget(card)

    def sync_content(self, content: Dict[str, Any]):
        """Show the map's cities and day & night settings (and the inset's
        colors in the map's style); emits nothing."""
        self._content = copy.deepcopy(content)
        if hasattr(self, "inset_swatches"):
            self._show_inset()
        cg = self.cg
        for key, chip in self.city_chips.items():
            chip.set_checked_silent(bool(content.get(key)))
        try:
            self.city_summary.setText(cg.city_summary(content))
        except Exception:                          # noqa: BLE001
            self.city_summary.setText("")
        try:
            listed = len(cg.city_spec(content)["names"])
        except Exception:                          # noqa: BLE001
            listed = 0
        self.city_line_btn.setEnabled(listed >= 2)
        self.city_line_btn.setToolTip(
            "Draw a line from city to city, in the order the names are listed (⚙ Cities). "
            "It is added to the overlays as a Line, to restyle or edit."
            + ("" if listed >= 2 else " List at least two cities by name first."))
        self.night_chip.set_checked_silent(bool(content.get("daynight")))
        try:
            self.night_layer_seg.set_value(cg.night_spec(content)["layer"])
        except Exception:                          # noqa: BLE001
            pass
        self.night_layer_seg.setEnabled(bool(content.get("daynight")))
        self.night_summary.setText(self._night_text(content))
        for dialog in (self.city_dialog, self.night_dialog):
            if dialog is not None:
                try:
                    dialog.sync(content)
                except Exception:                  # noqa: BLE001
                    pass

    def _night_text(self, c: Dict[str, Any]) -> str:
        if not c.get("daynight"):
            return "Off"
        try:
            when = self.cg.night_time(c)
            text = (f"{when.astimezone():%Y-%m-%d %H:%M} local" if self._zone == "local"
                    else f"{when:%Y-%m-%d %H:%M} UTC")
            return text + ("  ·  lights" if self.cg.night_spec(c)["lights"] else "")
        except Exception:                          # noqa: BLE001
            return "On"

    def _on_city_chip(self, key: str, on: bool):
        cg = self.cg
        if key == "named_cities" and on and not cg.city_spec(self._content)["names"]:
            # Nothing to show yet: ask for the names instead.
            self.city_chips[key].set_checked_silent(False)
            self.show_cities()
            edit = getattr(self.city_dialog, "names_edit", None)
            if edit is not None:
                edit.setFocus()
            self.message.emit("Type the city names to show, then click Show only these "
                              "or Add to map.")
            return
        self.contentChanged.emit(key, bool(on), True)

    def _clear_cities(self):
        """Cities' Reset: off, no names, the default look."""
        cg = self.cg
        style = copy.deepcopy(cg.DEFAULT_CONTENT["city_style"])
        style["names"] = []
        self.contentChanged.emit("content", {"capitals": False, "cities": False,
                                             "named_cities": False,
                                             "city_style": style}, True)

    def _reset_cities(self):
        cg = self.cg
        style = copy.deepcopy(cg.DEFAULT_CONTENT["city_style"])
        current = cg.city_spec(self._content)
        style["names"] = current["names"]
        style["min_pop"] = current["min_pop"]
        self.contentChanged.emit("city_style", style, True)

    def _on_daynight(self, on: bool):
        update: Dict[str, Any] = {"daynight": bool(on)}
        if on and not self.cg.night_spec(self._content)["when"]:
            update["night.when"] = self.cg.utc_now_text()
        self.contentChanged.emit("content", update, True)

    def _on_zone(self, zone: str):
        self._zone = zone if zone in ("local", "utc") else "local"
        self.night_summary.setText(self._night_text(self._content))

    def _show(self, dialog):
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_cities(self):
        D = self.S.D
        if self.city_dialog is None:
            self.city_dialog = D.CityDialog(self._content, self)
            self.city_dialog.changed.connect(lambda p, v, c: self.contentChanged.emit(p, v, c))
            self.city_dialog.resetAll.connect(self._reset_cities)
        self.city_dialog.sync(self._content)
        self._show(self.city_dialog)

    def show_daynight(self):
        D = self.S.D
        if self.night_dialog is None:
            self.night_dialog = D.DayNightDialog(self._content, self._zone, self)
            self.night_dialog.changed.connect(lambda p, v, c: self.contentChanged.emit(p, v, c))
            self.night_dialog.showToggled.connect(lambda on: self._on_daynight(bool(on)))
            self.night_dialog.zoneChanged.connect(self._on_zone)
        self.night_dialog.sync(self._content)
        self._show(self.night_dialog)
