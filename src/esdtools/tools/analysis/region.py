"""
region.py

Choosing a region, three ways that always agree:

* a dropdown of modes of variability (Niño 3.4, NAO, PDO, ...) and of
  Plot Studio's land and ocean regions;
* a box to type into: a name, "lon0, lon1, lat0, lat1", or "170W-120W, 5S-5N";
* "Draw on map…": Plot Studio's map with its rectangle tool, and the
  four edges to adjust by hand.

The four edges (West, East, South, North) are always shown and editable.
"""
from __future__ import annotations

import copy
import traceback
from typing import Optional, Tuple

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from esdtools.tools.analysis import catalog as cat
from esdtools.ui import theme as T
from esdtools.ui.widgets import GhostButton

Box = Tuple[float, float, float, float]
WHOLE = "Whole domain"
CUSTOM = "Custom"


def _spin(lo: float, hi: float, suffix: str) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(lo, hi)
    box.setDecimals(2)
    box.setSingleStep(1.0)
    box.setSuffix(suffix)
    box.setFixedHeight(T.CTRL_H)
    box.setMinimumWidth(96)
    box.setKeyboardTracking(False)
    return box


class EdgeFields(QWidget):
    """West, East, South, North, as four spin boxes."""

    edited = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.west, self.east = _spin(-360, 360, "° E"), _spin(-360, 360, "° E")
        self.south, self.north = _spin(-90, 90, "° N"), _spin(-90, 90, "° N")
        for col, (text, box, tip) in enumerate((
                ("West", self.west, "The western edge, °E (negative for °W)"),
                ("East", self.east, "The eastern edge, °E. Smaller than West: the box "
                                    "crosses the date line"),
                ("South", self.south, "The southern edge, °N (negative for °S)"),
                ("North", self.north, "The northern edge, °N"))):
            label = QLabel(text)
            label.setObjectName("FieldLabel")
            grid.addWidget(label, 0, col)
            box.setToolTip(tip)
            box.valueChanged.connect(lambda _v: self.edited.emit())
            grid.addWidget(box, 1, col)
        grid.setColumnStretch(4, 1)
        self.set_box((-180, 180, -90, 90))

    def box(self) -> Box:
        return (self.west.value(), self.east.value(), self.south.value(), self.north.value())

    def set_box(self, box: Box) -> None:
        for w, v in zip((self.west, self.east, self.south, self.north), box, strict=True):
            w.blockSignals(True)
            w.setValue(float(v))
            w.blockSignals(False)


class RegionPicker(QWidget):
    """`changed(box or None, name)`: None is the whole domain.

    kind "eof" puts the modes of variability first and says what each is
    usually computed from; "region" puts the regions first."""

    changed = Signal(object, str)

    def __init__(self, kind: str = "region", parent=None):
        super().__init__(parent)
        self.kind = kind
        self._box: Optional[Box] = None
        self._name = WHOLE
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.combo = QComboBox()
        self.combo.setFixedHeight(T.CTRL_H)
        self.combo.setMinimumWidth(280)
        self._fill_combo()
        self.combo.activated.connect(self._on_combo)
        row.addWidget(self.combo)
        self.edit = QLineEdit()
        self.edit.setFixedHeight(T.CTRL_H)
        self.edit.setPlaceholderText("A name, lon0, lon1, lat0, lat1, or 170W-120W, 5S-5N")
        self.edit.setToolTip(
            "Type a mode or region (NAO, Niño 3.4, North Atlantic), four numbers "
            "(lon0, lon1, lat0, lat1), or ranges (170W-120W, 5S-5N), then press Enter.")
        self.edit.returnPressed.connect(self._on_typed)
        row.addWidget(self.edit, 1)
        self.map_btn = GhostButton("Draw on map", "map")
        self.map_btn.setToolTip("Draw the box on a map with the rectangle tool, "
                                "and adjust its edges")
        self.map_btn.clicked.connect(self.draw_on_map)
        row.addWidget(self.map_btn)
        col.addLayout(row)

        self.edges = EdgeFields()
        self.edges.edited.connect(self._on_edges)
        col.addWidget(self.edges)
        self.note = QLabel("")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        col.addWidget(self.note)
        self._show(None, WHOLE)

    # ------------------------------------------------------------------
    def _fill_combo(self):
        c = self.combo
        c.addItem(WHOLE, WHOLE)

        def section(title):
            c.insertSeparator(c.count())
            c.addItem(title, None)
            item = c.model().item(c.count() - 1)
            if item is not None:
                item.setEnabled(False)

        def modes():
            section("Modes of variability")
            for m in cat.MODES:
                c.addItem(f"   {m.name}", m.name)

        def places():
            regions = cat.regions()
            try:
                from esdtools.maps.projections import LAND_REGIONS, OCEAN_REGIONS
                groups = (("Land regions", LAND_REGIONS), ("Ocean basins", OCEAN_REGIONS))
            except Exception:                  # noqa: BLE001
                groups = (("Regions", regions),)
            for title, names in groups:
                section(title)
                for name in names:
                    if name != "Global":
                        c.addItem(f"   {name}", name)

        if self.kind == "eof":
            modes()
            places()
        else:
            places()
            modes()
        c.insertSeparator(c.count())
        c.addItem(CUSTOM, CUSTOM)

    def value(self) -> Tuple[Optional[Box], str]:
        return self._box, self._name

    def set_value(self, box: Optional[Box], name: str = "") -> None:
        self._show(box, name or (WHOLE if box is None else CUSTOM), emit=False)

    def _show(self, box: Optional[Box], name: str, emit: bool = True):
        self._box, self._name = box, name
        i = self.combo.findData(name)
        self.combo.setCurrentIndex(i if i >= 0 else self.combo.findData(CUSTOM))
        self.edges.set_box(box or (-180, 180, -90, 90))
        self.edges.setEnabled(True)
        self.edit.setText("" if box is None else cat.box_text(box))
        mode = next((m for m in cat.MODES if m.name == name), None)
        if mode is not None:
            self.note.setText(f"{mode.note}. Usually from {mode.variable}.")
        elif box is not None and box[1] < box[0]:
            self.note.setText("East is west of West: the box crosses the date line.")
        else:
            self.note.setText("")
        if emit:
            self.changed.emit(box, name)

    def _on_combo(self, _index: int):
        name = self.combo.currentData()
        if name is None:
            return
        if name == WHOLE:
            self._show(None, WHOLE)
        elif name == CUSTOM:
            self._show(self.edges.box(), CUSTOM)
        else:
            found = cat.find_named(name)
            if found is not None:
                self._show(tuple(found[1]), found[0])

    def _on_typed(self):
        box, why = cat.parse_box(self.edit.text())
        if box is None:
            self.note.setText(why)
            return
        found = cat.find_named(self.edit.text())
        self._show(box, found[0] if found else CUSTOM)

    def _on_edges(self):
        box, why = cat.check_box(self.edges.box())
        if box is None:
            self.note.setText(why)
            return
        self._show(box, CUSTOM)

    def draw_on_map(self):
        dialog = RegionMapDialog(self._box, self)
        if dialog.exec() == QDialog.Accepted and dialog.box is not None:
            self._show(dialog.box, CUSTOM)


class RegionMapDialog(QDialog):
    """Plot Studio's map, to draw the box with the rectangle tool; the
    four edges beside it follow, and can be typed into."""

    def __init__(self, box: Optional[Box], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Draw a region")
        self.resize(1080, 700)
        self.box: Optional[Box] = box
        self.view = None
        self._state = None
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(10)

        bar = QHBoxLayout()
        self.draw_btn = QPushButton("Draw rectangle")
        self.draw_btn.setObjectName("Ghost")
        self.draw_btn.setCheckable(True)
        self.draw_btn.setFixedHeight(T.CTRL_H)
        self.draw_btn.setToolTip("Then drag on the map. Pan and zoom as usual when it's off.")
        bar.addWidget(self.draw_btn)
        self.hint = QLabel("Drag on the map to draw the box, or type its edges.")
        self.hint.setObjectName("Muted")
        bar.addWidget(self.hint, 1)
        col.addLayout(bar)

        try:
            from esdtools.maps import codegen as cg
            from esdtools.ui.maps.map_canvas import MapView
            self.view = MapView()
            state = cg.default_state("PlateCarree")
            if box is not None:
                lon0, lon1 = box[0], box[1] if box[1] > box[0] else box[1] + 360
                state["params"]["central_longitude"] = 180.0 if (lon0 + lon1) / 2 > 90 \
                    or (lon0 + lon1) / 2 < -90 else 0.0
            self._state = state
            canvas = self.view.canvas
            canvas.stateEdited.connect(self._on_state)
            canvas.shapeDrawn.connect(self._on_drawn)
            canvas.drawToolChanged.connect(lambda k: self.draw_btn.setChecked(k == "rect"))
            canvas.drawNote.connect(lambda t: t and self.hint.setText(t))
            self.draw_btn.toggled.connect(
                lambda on: canvas.set_draw_tool("rect" if on else ""))
            col.addWidget(self.view, 1)
        except Exception as exc:              # noqa: BLE001 - no Cartopy: edges only
            traceback.print_exc()
            self.draw_btn.setEnabled(False)
            note = QLabel(f"The map can't be drawn here ({exc}). Type the edges below.")
            note.setWordWrap(True)
            col.addWidget(note, 1)

        self.edges = EdgeFields()
        if box is not None:
            self.edges.set_box(box)
        self.edges.edited.connect(self._on_edges)
        col.addWidget(self.edges)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Ghost")
        cancel.setFixedHeight(T.CTRL_H)
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Use this region")
        ok.setObjectName("Primary")
        ok.setFixedHeight(T.CTRL_H)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        col.addLayout(buttons)
        self._redraw()

    # ------------------------------------------------------------------
    def _redraw(self, fast: bool = False):
        if self.view is None or self._state is None:
            return
        from esdtools.maps import shapes as shp
        state = copy.deepcopy(self._state)
        shapes = []
        if self.box is not None:
            lon0, lon1, lat0, lat1 = self.box
            if lon1 < lon0:
                lon1 += 360
            shape = shp.new_shape("rect", [[lon0, lat0], [lon1, lat1]])
            if shape is not None:
                shapes.append(shape)
        state["content"]["shapes"] = shapes
        self.view.canvas.show_state(state, fast=fast)

    def _on_state(self, state, commit: bool):
        """Pan and zoom (the canvas never keeps the state itself)."""
        self._state = state
        self._redraw(fast=not commit)

    def _on_drawn(self, draft):
        if not isinstance(draft, dict) or draft.get("kind") != "rect":
            return
        (lon0, lat0), (lon1, lat1) = draft["points"][:2]
        if lon1 - lon0 >= 359.999:             # all the way round (a polar cap)
            lon0, lon1 = -180.0, 180.0
        wrap = lambda v: ((v + 180) % 360) - 180 if abs(v) > 180 else v  # noqa: E731
        box, _why = cat.check_box((round(wrap(lon0), 2), round(wrap(lon1), 2),
                                   round(lat0, 2), round(lat1, 2)))
        if box is not None:
            self.box = box
            self.edges.set_box(box)
            self.hint.setText(cat.box_text(box))
            self._redraw()

    def _on_edges(self):
        box, why = cat.check_box(self.edges.box())
        self.hint.setText(why or cat.box_text(box))
        if box is not None:
            self.box = box
            self._redraw()

    def done(self, result: int):
        if self.view is not None:
            try:
                self.view.canvas.shutdown()
            except Exception:                  # noqa: BLE001 - closing anyway
                pass
        super().done(result)
