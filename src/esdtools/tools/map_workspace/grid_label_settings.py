"""
grid_label_settings.py

Gridline labels placed by hand (render/overlays.grid_label), listed in the
Map tab's Gridlines & labels card when Where is By hand:

    [ Place labels on the map ]  [   + Add   ]
    ┌ Latitude │ Longitude │ Label │ Line │ Free ┐
    │ 60       │ -40       │ 60°N  │ Lat  │      │   each row one label: type a
    │ 55       │ -70       │ 65°W  │ Lon  │ Free │   number to move it, or what it
    └──────────┴───────────┴───────┴──────┴──────┘   says; Line: a latitude or a
    [Remove chosen] [Remove all]                     longitude label

Clicking the map (Place labels on the map) adds a label on the nearest
gridline; dragged on the map, its row follows. A label keeps to its line
and says that line's value; switched to Free it stays where it is put and
says whatever is typed (65°W at 70°W, say). Several rows can be chosen
(Shift or Ctrl/⌘) and removed together.

Below, for every Where (edit_row, which the Map tab places): Move labels
and Remove labels. Labels placed round the edge, inside it or on lines are
first made labels placed by hand where they are (the Map tab's
`to_hand`, asked first), then a click on the map takes the nearest away,
or one is dragged to move it.

The labels are items of the Overlays tab's (overlay_panel.py: the `host`),
which draws them and lets them be dragged; they are listed here only.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from PySide6.QtCore import QEvent, QObject, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QGridLayout, QHBoxLayout,
                               QHeaderView,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from esdtools.ui import studio as studio_ui

#: The settings a new grid label starts from (render/overlays.DEFAULTS["text"]
#: keys; "grid" "" is the nearest line). The Map tab's ⚙ Labels sets them
#: (look_from_labels).
DEFAULT_LOOK: Dict[str, Any] = {
    "grid": "", "grid_step": 10.0, "grid_snap": "line", "grid_lon_format": "ew",
    "grid_lat_format": "ns", "fontsize": 11.0, "color": "#1B2638", "bold": False,
    "italic": False, "box": "halo", "box_color": "#FFFFFF", "box_edge": "none",
    "box_alpha": 0.85}
#: What every grid label shares: its look and numbers. Which line it is on,
#: and how it keeps to the gridlines, are its own (the ⚙ Labels window's
#: placing settings are for the next ones).
SHARED = tuple(k for k in DEFAULT_LOOK if k not in ("grid", "grid_snap", "grid_step"))
COLUMNS = ("Latitude", "Longitude", "Label", "Line", "Free")
#: The Line column's choices.
LINE_CHOICES = (("Lat", "lat"), ("Lon", "lon"))
#: The Line and Free columns' widths (their list and switch whole).
LINE_COL_W, FREE_COL_W = 70, 60
#: The gap above Move labels and Remove labels (another thing than Where).
EDIT_ROW_GAP = 10
#: A press on one of these (or a kind of them) is a press on the map.
MAP_WIDGETS = ("MapCanvas", "MapView")


def look_from_labels(ls: Dict[str, Any], pal: Dict[str, str]) -> Dict[str, Any]:
    """The look of the labels placed by hand from the map's label settings
    (maps/codegen.label_spec; its palette for what is left to the style),
    so every gridline label looks the same."""
    box = ls["box"] if ls["box"] != "auto" else "box"     # (on the map: a box)
    return {"grid": ls["hand_axis"], "grid_step": float(ls["hand_step"]),
            "grid_snap": ls["hand_snap"], "grid_lon_format": ls["lon_format"],
            "grid_lat_format": ls["lat_format"], "fontsize": float(ls["size"]),
            "color": ls["color"] or pal["label"], "bold": ls["weight"] == "bold",
            "italic": ls["style"] == "italic", "box": box,
            "box_color": ls["box_color"] or pal["paper"],
            "box_edge": ls["box_edge"] or "none", "box_alpha": float(ls["box_alpha"])}


def _number(text: str, kind: str) -> Optional[float]:
    """A latitude or longitude typed: 60, -30.5, 30S, 120W, 240."""
    from esdtools.render import overlays as ov
    words = str(text or "").strip()
    try:
        return float(words.replace("°", ""))
    except ValueError:
        pass
    got = ov.parse_degrees(words, kind)
    return got[1] if got is not None and got[0] == kind else None


class _ClickAway(QObject):
    """While labels are being placed or removed: a press anywhere but on the
    map (or on the button itself) stops it, so a click elsewhere never
    leaves the map adding labels unseen."""

    def __init__(self, box):
        super().__init__(box)
        self.box = box

    def eventFilter(self, obj, event):           # noqa: N802 (Qt's name)
        try:
            # (The real Qt shows a press to the window first, a QWindow and no
            # widget, then to the widget under the mouse: only the widget's
            # says where the click is. Taken as "elsewhere", the window's
            # switched placing off before the map had the click.)
            is_widget = getattr(obj, "isWidgetType", None)
            if is_widget is not None and not is_widget():
                return False
            if event.type() == QEvent.MouseButtonPress and self.box.tool_on():
                w = obj
                while w is not None:
                    # (the map itself: the Plot page's is a PlotCanvas in a
                    # PlotMapView, kinds of MapCanvas and MapView)
                    if w in self.box.keep_widgets() or any(
                            c.__name__ in MAP_WIDGETS for c in type(w).__mro__):
                        return False
                    w = w.parentWidget() if hasattr(w, "parentWidget") else None
                self.box.stop_tools()
        except Exception:                      # noqa: BLE001 - never in the way
            pass
        return False


class GridLabelStyleDialog(QDialog):
    """Style chosen: the chosen labels' own look, kept when the labels' look
    (⚙ Labels) changes: color and size, bold and italic, and their
    background (none, a halo of a color and width, or a box of a color with
    an edge of a color and width, and how solid it is). Reset gives them the
    labels' look again."""

    #: The color button's width, and the width fields'.
    COLOR_W, FIELD_W = 120, 84

    def __init__(self, box: "GridLabelsBox"):
        super().__init__(box.window())
        self.box = box
        C, T = box.C, box.T
        self.C, self.T = C, T
        self.setWindowTitle("Chosen labels' look")
        self.setStyleSheet(T.APP)
        self.setModal(False)
        self.setMinimumWidth(420)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        self.what = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.what)
        # Color and Size on one row, their names above them.
        self.color = C.ColorSwatch(30)
        self.color.setFixedWidth(self.COLOR_W)
        self.color.setToolTip("The chosen labels' color")
        self.color.clicked.connect(lambda _c=False: self._pick("color", "Chosen labels' color"))
        self.size = C.FloatField(11.0, 4.0, 48.0, decimals=1, suffix=" pt", width=self.FIELD_W)
        self.size.setToolTip("The chosen labels' size")
        self.size.valueEdited.connect(lambda v: self._put(fontsize=float(v)))
        col.addWidget(self._named([("Color", self.color), ("Size", self.size)]))
        # Bold and Italic, at the one button size (as wide as their words).
        from PySide6.QtWidgets import QSizePolicy
        self.bold = C.ToggleChip("Bold", False, "The chosen labels in bold", height=30)
        self.bold.clicked.connect(lambda on: self._put(bold=bool(on)))
        self.italic = C.ToggleChip("Italic", False, "The chosen labels slanted", height=30)
        self.italic.clicked.connect(lambda on: self._put(italic=bool(on)))
        row = QHBoxLayout()
        row.setSpacing(8)
        for chip in (self.bold, self.italic):
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            C.refit_text(chip)
            row.addWidget(chip)
        row.addStretch(1)
        col.addLayout(row)
        # Background: None · Halo · Box, and under them what each has.
        from esdtools.render.overlays import TEXT_BOXES
        col.addWidget(C.label("Background", T.LABEL))
        self.behind = C.Segmented(list(TEXT_BOXES), "halo", height=30,
                                  tips=["Nothing behind the words", "A soft edge round "
                                        "the words (they read over any color)",
                                        "A box behind the words"])
        self.behind.changed.connect(lambda v: (self._put(box=v), self._show_background()))
        col.addWidget(self.behind)
        # The halo's color and the box's: a button each (both set box_color),
        # each in its own row, so neither row changes width when swapped.
        self.back_color = C.ColorSwatch(30)
        self.back_color.setFixedWidth(self.COLOR_W)
        self.back_color.setToolTip("The halo's color")
        self.back_color.clicked.connect(lambda _c=False: self._pick("box_color", "Halo color"))
        self.box_color = C.ColorSwatch(30)
        self.box_color.setFixedWidth(self.COLOR_W)
        self.box_color.setToolTip("The box's color")
        self.box_color.clicked.connect(lambda _c=False: self._pick("box_color", "Box color"))
        self.halo_width = C.FloatField(3.0, 0.5, 20.0, decimals=1, suffix=" pt",
                                       width=self.FIELD_W)
        self.halo_width.setToolTip("The halo's width round the letters")
        self.halo_width.valueEdited.connect(lambda v: self._put(box_width=float(v)))
        self.edge_color = C.ColorSwatch(30)
        self.edge_color.setFixedWidth(self.COLOR_W)
        self.edge_color.setToolTip("The box's edge's color (dashed: no edge)")
        self.edge_color.clicked.connect(
            lambda _c=False: self._pick("box_edge", "Box edge color", allow_none=True))
        self.edge_width = C.FloatField(1.0, 0.0, 10.0, decimals=1, suffix=" pt",
                                       width=self.FIELD_W)
        self.edge_width.setToolTip("The box's edge's width (0: no edge)")
        self.edge_width.valueEdited.connect(lambda v: self._put(box_edge_width=float(v)))
        self.halo_row = self._named([("Halo color", self.back_color),
                                     ("Halo width", self.halo_width)])
        self.box_row = self._named([("Box color", self.box_color), ("Edge color", self.edge_color),
                                    ("Edge width", self.edge_width)])
        # The halo's row and the box's in one place, one shown at a time: a
        # stack keeps one size, so the window doesn't grow (and spread the
        # extra height round Background) when one is swapped for the other.
        # With None: an empty page, as tall (the stack keeps its largest page's
        # size, so the window keeps one width and height for all three).
        from PySide6.QtWidgets import QStackedWidget
        self.none_page = QWidget()
        self.bg_stack = QStackedWidget()
        self.bg_stack.addWidget(self.none_page)
        self.bg_stack.addWidget(self.halo_row)
        self.bg_stack.addWidget(self.box_row)
        col.addWidget(self.bg_stack)
        self.opacity = C.SliderField("Opacity", 0.85, 0.0, 1.0, decimals=2, inline=True,
                                     tip="How solid the halo or box is")
        self.opacity.committed.connect(lambda v: self._put(box_alpha=float(v)))
        self.opacity_stack = QStackedWidget()
        self.opacity_stack.addWidget(QWidget())       # (None: room kept, nothing shown)
        self.opacity_stack.addWidget(self.opacity)
        col.addWidget(self.opacity_stack)
        foot = QHBoxLayout()
        self.back_btn = C.danger_style(C.ghost_button(
            "Reset", self._back, "The chosen labels look as the others do again "
            "(⚙ Labels)", height=30))
        foot.addWidget(self.back_btn)
        foot.addStretch(1)
        foot.addWidget(C.primary_button("Done", self.accept))
        col.addLayout(foot)
        # The window as tall as what it holds, always (never left taller).
        from PySide6.QtWidgets import QLayout
        col.setSizeConstraint(QLayout.SetFixedSize)
        self.sync()

    def showEvent(self, event):                  # noqa: N802 - Qt's name
        # Enter in a width box only commits it: in a dialog it clicked the
        # first button too, Background's None.
        self.C.enter_stays_in_fields(self)
        super().showEvent(event)

    def _named(self, parts) -> QWidget:
        """Controls on one row, each with its name on the row above."""
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        for c, (name, w) in enumerate(parts):
            grid.addWidget(self.C.label(name, self.T.LABEL), 0, c)
            if w is not None:
                grid.addWidget(w, 1, c)
        grid.setColumnStretch(len(parts), 1)
        holder.grid = grid
        return holder

    def _show_background(self) -> None:
        """Under Background: nothing (None, the room kept), the halo's color
        and width, or the box's color, edge color and edge width; and the
        opacity for a halo or a box."""
        kind = self.behind.value() if hasattr(self.behind, "value") else "halo"
        page = {"halo": self.halo_row, "box": self.box_row}.get(kind, self.none_page)
        self.bg_stack.setCurrentWidget(page)
        self.opacity_stack.setCurrentIndex(0 if page is self.none_page else 1)
        on = self.color.isEnabled()
        for w in (self.halo_row, self.box_row, self.opacity):
            w.setEnabled(on)

    def _chosen(self):
        return self.box._chosen_all()

    def sync(self) -> None:
        """Show the first chosen label's look."""
        chosen = self._chosen()
        items = self.box.host.grid_items() if self.box.host is not None else {}
        it = items.get(chosen[0]) if chosen else None
        n = len(chosen)
        self.what.setText(("No label chosen: choose one (or several) in the list." if not n
                           else f"The look of the {n} chosen label{'s' if n > 1 else ''} "
                           "only; the others keep the labels' look (⚙ Labels)."))
        for w in (self.color, self.size, self.bold, self.italic, self.behind, self.back_btn):
            w.setEnabled(bool(it))
        if it:
            self.color.set_color(it.get("color") or "#1B2638")
            self.size.set_value(float(it.get("fontsize") or 11.0))
            self.bold.set_checked_silent(bool(it.get("bold")))
            self.italic.set_checked_silent(bool(it.get("italic")))
            self.behind.set_value(it.get("box") or "halo")
            self.back_color.set_color(it.get("box_color") or "#FFFFFF")
            self.box_color.set_color(it.get("box_color") or "#FFFFFF")
            self.halo_width.set_value(float(it.get("box_width", 3.0)))
            self.edge_color.set_color(it.get("box_edge") or "none")
            self.edge_width.set_value(float(it.get("box_edge_width", 1.0)))
            self.opacity.set_value(float(it.get("box_alpha", 0.85)))
            self.back_btn.setEnabled(any((items.get(i) or {}).get("grid_own") for i in chosen))
        self._show_background()

    def _put(self, **values) -> None:
        if self.box.host is not None and self._chosen():
            self.box.host.set_grid_style(self._chosen(), values)
            self.box.refresh()
            self.sync()

    def _pick(self, key: str, title: str, allow_none: bool = False) -> None:
        items = self.box.host.grid_items() if self.box.host is not None else {}
        chosen = self._chosen()
        now = (items.get(chosen[0]) or {}).get(key) if chosen else None
        color = studio_ui.pick_color(now if now not in (None, "none") else "#808080", title,
                                     self, allow_none=allow_none)
        if color and (color.startswith("#") or (allow_none and color == "none")):
            self._put(**{key: color.upper() if color.startswith("#") else color})

    def _back(self, _c=False) -> None:
        if self.box.host is not None and self._chosen():
            self.box.host.clear_grid_style(self._chosen())
            self.box.refresh()
            self.sync()


class GridLabelsBox(QWidget):
    """See the module."""

    #: (unused now: the numbers are set in ⚙ Labels) kept for callers.
    formatChanged = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        S = studio_ui.studio()
        self.C, self.T = S.C, S.T
        C, T = self.C, self.T
        self.host = None
        #: Where a label added with + Add goes: () -> (lon, lat), set by the
        #: Map tab (the middle of the view).
        self.center: Optional[Callable[[], Any]] = None
        #: The Map tab: () -> bool, the labels made labels placed by hand
        #: (from Edges, Inside or On lines; asked first). None: they are.
        self.to_hand: Optional[Callable[[], bool]] = None
        self.look: Dict[str, Any] = dict(DEFAULT_LOOK)
        self._rows: list = []                  # (item index) per table row
        self._filling = False
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 4, 0, 0)
        col.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.place_chip = C.ToggleChip(
            "Place labels on the map", False,
            "On: each click on the map adds a label there, on the nearest gridline "
            "(⚙ Labels: a latitude or a longitude, kept to a gridline or a crossing). "
            "Click here again, Esc, or anywhere else, to stop.", height=30)
        self.place_chip.setMinimumWidth(0)
        self.place_chip.toggled.connect(self._on_place)
        self.add_btn = C.ghost_button("+ Add", self._add,
                                      "Add a label in the middle of the map, then type where "
                                      "it goes", height=30, pad_x=10)
        self.add_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(self.add_btn, 10)
        # Place a little narrower, + Add wider than its words: 3 to 2.
        top.addWidget(self.place_chip, 3)
        top.addWidget(self.add_btn, 2)
        col.addLayout(top)
        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        self.note.setVisible(False)
        col.addWidget(self.note)

        table = self.table = QTableWidget(0, len(COLUMNS))
        table.setHorizontalHeaderLabels(list(COLUMNS))
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        # Line and Free as wide as their controls need (Lat ▾ whole), the
        # numbers and words sharing the rest.
        for c, w in ((3, LINE_COL_W), (4, FREE_COL_W)):
            table.horizontalHeader().setSectionResizeMode(c, QHeaderView.Fixed)
            table.setColumnWidth(c, w)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(28)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        # Several at once: Shift for a run, Ctrl/⌘ for one more.
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.setMinimumHeight(140)
        table.setToolTip("Each row a label on the map. Type a latitude or longitude to move "
                         "it (60, -30.5, 30S, 120W), or in Label what it says (60°N, 120°W, "
                         "240°: it moves to that line). Line: a latitude or a longitude "
                         "label. Free: kept where it is put, saying whatever you type "
                         "(65°W at 70°W, say). Shift or Ctrl/⌘ chooses several.")
        table.setStyleSheet(
            f"QTableWidget {{ background: {T.FIELD}; color: {T.TEXT}; border: 1px solid "
            f"{T.BORDER}; border-radius: 8px; gridline-color: {T.BORDER_OFF}; "
            f"font-size: {T.UI_SMALL_FS + 1}px; }}"
            # A chosen row light grey, its words as the others' (on the accent
            # color they were hard to read, and Free's blue on it).
            f"QTableWidget::item:selected {{ background: {T.BORDER}; color: {T.TEXT}; }}"
            f"QHeaderView::section {{ background: {T.CARD}; color: {T.MUTED}; border: none; "
            f"border-bottom: 1px solid {T.BORDER}; padding: 4px; "
            f"font-size: {T.UI_SMALL_FS}px; }}"
            f"QTableWidget QLineEdit {{ background: {T.FIELD}; color: {T.TEXT}; "
            f"border: 1px solid {T.ACCENT}; }}")
        table.cellChanged.connect(self._on_cell)
        table.itemSelectionChanged.connect(self._on_select)
        col.addWidget(table)
        self.empty = C.label("None yet: switch on Place labels on the map and click where "
                             "one goes, or + Add.", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.empty)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.remove_btn = C.ghost_button("Remove chosen", self._remove_one,
                                         "Take the chosen labels off the map (Shift or "
                                         "Ctrl/⌘ in the list chooses several)", height=30)
        C.danger_style(self.remove_btn)
        self.remove_all_btn = C.ghost_button("Remove all", self._remove_all,
                                             "Take every label placed by hand off the map",
                                             height=30)
        C.danger_style(self.remove_all_btn)
        # Two rows of two, each pair sharing the card's width: four in one row
        # made the Map tab wider than its column (its right part cut off).
        foot.addWidget(self.remove_btn, 1)
        foot.addWidget(self.remove_all_btn, 1)
        col.addLayout(foot)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        # Symbols (ui/symbols.py) under the list: into the chosen label's text.
        from esdtools.ui import symbols
        self.symbols_btn = symbols.button(
            target=symbols.CallbackTarget(self._chosen_text, self._set_chosen_text))
        self.symbols_btn.setToolTip("Symbols, units and math for the chosen label's text "
                                    "(it goes in as LaTeX, $...$). Choose a label in the "
                                    "list first.")
        foot.addWidget(self.symbols_btn, 1)
        # Style chosen: the chosen labels' own look (GridLabelStyleDialog).
        self.style_btn = C.ghost_button("Style chosen", self._style_chosen,
                                        "A look of their own for the chosen labels (a "
                                        "color that reads over the data under them, a "
                                        "size, bold ...), kept when ⚙ Labels changes",
                                        height=30)
        foot.addWidget(self.style_btn, 1)
        self.style_dialog = None
        col.addLayout(foot)
        from PySide6.QtWidgets import QSizePolicy as _SP
        for b in (self.remove_btn, self.remove_all_btn, self.symbols_btn, self.style_btn):
            b.setSizePolicy(_SP.Expanding, _SP.Fixed)
            b.setMinimumWidth(0)

        # Move labels / Remove labels: for every Where (the Map tab places
        # this row below the list, shown whenever there are labels), a gap
        # above it (EDIT_ROW_GAP).
        self.edit_row = QWidget()
        er = QHBoxLayout(self.edit_row)
        er.setContentsMargins(0, EDIT_ROW_GAP, 0, 0)
        er.setSpacing(8)
        self.move_chip = C.ToggleChip(
            "Move labels", False,
            "Drag a label on the map to move it. Labels round the edge, inside it or on "
            "lines first become labels placed by hand, where they are.", height=30)
        self.move_chip.toggled.connect(self._on_move)
        self.erase_chip = C.ToggleChip(
            "Remove labels", False,
            "Click a label on the map to take it away (Esc, or a click anywhere else, "
            "stops). Labels round the edge, inside it or on lines first become labels "
            "placed by hand, where they are.", height=30)
        self.erase_chip.toggled.connect(self._on_erase)
        for chip in (self.move_chip, self.erase_chip):
            chip.setMinimumWidth(0)
            er.addWidget(chip, 1)
        self._click_away = _ClickAway(self)
        self._watching = False
        self.sync()

    # -- the Overlays tab, which holds the labels ------------------------------------------
    def attach(self, host) -> None:
        """`host`: the Overlays panel (its grid label methods)."""
        self.host = host
        if host is None:
            return
        host.grid_look.update(self.look)
        self.look = host.grid_look
        host.changed.connect(self.refresh)
        if hasattr(host, "selectionChanged"):
            host.selectionChanged.connect(self._show_selected)
        if hasattr(host, "gridToolChanged"):
            host.gridToolChanged.connect(self._show_tool)
        self.sync()

    def set_look(self, look: Dict[str, Any]) -> None:
        """The look and placing settings (look_from_labels): every grid label
        takes the look, the next ones the placing too."""
        if all(self.look.get(k) == v for k, v in look.items()):
            return
        shared_changed = any(self.look.get(k) != look[k] for k in SHARED if k in look)
        self.look.update(look)
        if shared_changed and self.host is not None:
            self.host.apply_grid_look()

    # -- the map's tools ----------------------------------------------------------------
    def tool_on(self) -> bool:
        return self.host is not None and bool(self.host.grid_tool_on())

    def keep_widgets(self) -> tuple:
        """Presses on these don't stop placing or removing (they are its switches)."""
        return (self.place_chip, self.erase_chip)

    def stop_tools(self) -> None:
        """Placing or removing labels off (another Where, a click elsewhere)."""
        if self.host is not None and self.host.grid_tool_on():
            self.host.set_grid_tool(False)
        for chip in (self.place_chip, self.erase_chip, self.move_chip):
            chip.set_checked_silent(False)
        self._watch(False)

    def _watch(self, on: bool) -> None:
        """The click-away filter on the whole application while a tool is on."""
        if on == self._watching:
            return
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is None:
                return
            if on:
                app.installEventFilter(self._click_away)
            else:
                app.removeEventFilter(self._click_away)
            self._watching = on
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def _show_tool(self, on: bool) -> None:
        """The map's tool changed (Esc, another tool): the chips follow."""
        removing = bool(on) and self.host is not None and self.host.grid_removing()
        self.place_chip.set_checked_silent(bool(on) and not removing)
        self.erase_chip.set_checked_silent(removing)
        if on:
            self.move_chip.set_checked_silent(False)
        self._watch(bool(on))

    def _hand_first(self) -> bool:
        """Labels not placed by hand made so first (asked): False if not."""
        if self.to_hand is None:
            return True
        try:
            return bool(self.to_hand())
        except Exception:                      # noqa: BLE001
            return False

    # -- changes ------------------------------------------------------------------------
    def _on_place(self, on: bool) -> None:
        if self.host is None:
            self.place_chip.set_checked_silent(False)
            return
        self.host.set_grid_tool(bool(on))
        self._show_tool(bool(on))

    def _on_erase(self, on: bool) -> None:
        if self.host is None or (on and not self._hand_first()):
            self.erase_chip.set_checked_silent(False)
            return
        self.host.set_grid_tool(bool(on), remove=True)
        self._show_tool(bool(on))

    def _on_move(self, on: bool) -> None:
        if self.host is None or (on and not self._hand_first()):
            self.move_chip.set_checked_silent(False)
            return
        if on:
            if self.host.grid_tool_on():
                self.host.set_grid_tool(False)
            self.place_chip.set_checked_silent(False)
            self.erase_chip.set_checked_silent(False)
            self.move_chip.set_checked_silent(True)
            self.note.setText("Drag a label on the map to move it.")
            self.note.setVisible(True)
        else:
            self.note.setVisible(False)

    def _add(self) -> None:
        if self.host is None:
            return
        lon, lat = (self.center() if self.center is not None else (0.0, 0.0))
        self.host.add_grid_label(float(lon), float(lat))
        if self._rows:
            self.table.selectRow(len(self._rows) - 1)

    def _chosen_all(self) -> list:
        """The items of every chosen row."""
        rows = set()
        try:
            for rng in self.table.selectedRanges():
                rows.update(range(rng.topRow(), rng.bottomRow() + 1))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        if not rows:
            r = self.table.currentRow()
            if 0 <= r < len(self._rows):
                rows.add(r)
        return [self._rows[r] for r in sorted(rows) if 0 <= r < len(self._rows)]

    def _chosen(self) -> Optional[int]:
        r = self.table.currentRow()
        return self._rows[r] if 0 <= r < len(self._rows) else None

    def _style_chosen(self, _c=False) -> None:
        """The chosen labels' own look (a small window, kept open)."""
        if self.style_dialog is None:
            self.style_dialog = GridLabelStyleDialog(self)
        self.style_dialog.sync()
        self.style_dialog.show()
        try:
            self.style_dialog.raise_()
            self.style_dialog.activateWindow()
        except Exception:                      # noqa: BLE001
            pass

    def _chosen_text(self) -> str:
        """The chosen label's words (Symbols adds to them)."""
        i = self._chosen()
        it = self.host.grid_items().get(i) if (self.host is not None and i is not None) else None
        return str(it.get("text") or "") if it else ""

    def _set_chosen_text(self, words: str) -> None:
        """The chosen label's words (from Symbols). It becomes Free (it says
        the words wherever it is: a symbol isn't a latitude or longitude)."""
        i = self._chosen()
        if self.host is None or i is None:
            return
        it = self.host.grid_items().get(i) or {}
        if not it.get("grid_free"):
            self.host.set_grid_free(i, True)
        self.host.set_grid_text(i, words)
        self.refresh()

    def _on_select(self) -> None:
        if self._filling:
            return
        chosen = self._chosen_all()
        i = self._chosen()
        if len(chosen) == 1 and i is not None and self.host is not None \
                and getattr(self.host, "_sel", -1) != i:
            self.host.select(i)
        self._enable()

    def _show_selected(self) -> None:
        """A label chosen on the map: its row chosen here."""
        sel = getattr(self.host, "_sel", -1)
        if sel in self._rows and self.table.currentRow() != self._rows.index(sel):
            self._filling = True
            self.table.selectRow(self._rows.index(sel))
            self._filling = False
            self._enable()

    def _on_cell(self, row: int, column: int) -> None:
        if self._filling or self.host is None or not 0 <= row < len(self._rows) \
                or column > 2:
            return
        i = self._rows[row]
        it = self.host.grid_items().get(i)
        cell = self.table.item(row, column)
        words = cell.text() if cell is not None else ""
        if it is None:
            return
        lon, lat = it["points"][0]
        ok = True
        if column == 2:
            ok = self.host.set_grid_text(i, words)
        else:
            v = _number(words, "lat" if column == 0 else "lon")
            if v is None or (column == 0 and not -90 <= v <= 90):
                ok = False
            else:
                lat, lon = (v, lon) if column == 0 else (lat, v)
                ok = self.host.set_grid_point(i, lon, lat)
        if not ok:
            self.note.setText("Type a latitude (60, -30.5, 30S) or longitude (120W, 240) in "
                              "its column, or in Label a latitude or longitude (60°N, "
                              "120°W, 240°). Free: any words.")
            self.note.setVisible(True)
            self.refresh()
        else:
            self.note.setVisible(False)

    def _on_line(self, row: int, axis: str) -> None:
        if self._filling or self.host is None or not 0 <= row < len(self._rows):
            return
        self.host.set_grid_axis(self._rows[row], axis)

    def _on_free(self, row: int, on: bool) -> None:
        if self._filling or self.host is None or not 0 <= row < len(self._rows):
            return
        self.host.set_grid_free(self._rows[row], bool(on))

    def _remove_one(self) -> None:
        chosen = self._chosen_all()
        if chosen and self.host is not None:
            if len(chosen) == 1:
                self.host.delete_item(chosen[0])
            else:
                self.host.delete_items(chosen)

    def _remove_all(self) -> None:
        if self.host is not None:
            self.host.remove_grid_labels()

    # -- what is shown ----------------------------------------------------------------
    def _line_box(self, row: int, axis: str):
        box = self.C.combo(LINE_CHOICES, axis if axis in ("lat", "lon") else "lat")
        box.setFixedHeight(24)
        box.setMinimumWidth(0)
        # The table's text size, little padding: "Lat" and "Lon" whole by the arrow.
        box.setStyleSheet(box.styleSheet() + f" QComboBox {{ font-size: {self.T.UI_SMALL_FS + 1}px; "
                          "padding: 0 2px 0 6px; }")
        box.setToolTip("A latitude label (Lat) or a longitude label (Lon)")
        box.currentIndexChanged.connect(
            lambda _i, r=row, b=box: self._on_line(r, b.currentData()))
        return box

    def _free_chip(self, row: int, on: bool):
        chip = self.C.ToggleChip("Free", bool(on),
                                 "Free: kept where it is put, saying whatever you type "
                                 "(65°W at 70°W, say). Off: on its line, saying its value.",
                                 height=22)
        chip.setMinimumWidth(0)
        chip.toggled.connect(lambda v, r=row: self._on_free(r, v))
        return chip

    def refresh(self) -> None:
        """The table again (the Overlays tab changed: a label added, dragged,
        removed)."""
        keep = self.table.currentRow()
        items = self.host.grid_items() if self.host is not None else {}
        self._filling = True
        try:
            self._rows = list(items)
            self.table.setRowCount(len(self._rows))
            for r, i in enumerate(self._rows):
                it = items[i]
                lon, lat = it["points"][0]
                for c, text in enumerate((f"{lat:g}", f"{lon:g}", str(it["text"]))):
                    cell = self.table.item(r, c)
                    if cell is None:
                        self.table.setItem(r, c, QTableWidgetItem(text))
                    elif cell.text() != text:
                        cell.setText(text)
                # A label with a look of its own says so (Style chosen).
                cell = self.table.item(r, 2)
                if cell is not None:
                    cell.setToolTip("Its own look (Style chosen): "
                                    + ", ".join(it["grid_own"]) if it.get("grid_own")
                                    else "")
                # Line and Free: a list and a switch in their cells (kept when
                # they already say the same).
                axis, free = it.get("grid", "lat"), bool(it.get("grid_free", False))
                box = self.table.cellWidget(r, 3)
                if not (isinstance(box, QComboBox) and box.currentData() == axis):
                    self.table.setCellWidget(r, 3, self._line_box(r, axis))
                chip = self.table.cellWidget(r, 4)
                if chip is None or not hasattr(chip, "isChecked") or chip.isChecked() != free:
                    self.table.setCellWidget(r, 4, self._free_chip(r, free))
            if 0 <= keep < len(self._rows):
                self.table.selectRow(keep)
        finally:
            self._filling = False
        self.empty.setVisible(not self._rows)
        self._enable()

    def _enable(self) -> None:
        on = self.host is not None
        self.remove_btn.setEnabled(on and bool(self._chosen_all()))
        self.symbols_btn.setEnabled(on and self._chosen() is not None)
        self.style_btn.setEnabled(on and bool(self._chosen_all()))
        if getattr(self, "style_dialog", None) is not None:
            self.style_dialog.sync()
        self.remove_all_btn.setEnabled(on and bool(self._rows))
        self.add_btn.setEnabled(on)
        self.place_chip.setEnabled(on)
        self.move_chip.setEnabled(on)
        self.erase_chip.setEnabled(on)

    def sync(self) -> None:
        if self.host is None:
            self.note.setText("Labels are placed by hand on the Plot page's map.")
            self.note.setVisible(True)
        else:
            self.note.setVisible(False)
            self._show_tool(bool(self.host.grid_tool_on()))
        self.refresh()
