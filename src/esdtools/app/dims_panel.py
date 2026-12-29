"""
dims_panel.py

The Load Data page's "Dimensions" section: what a Section or Hovmöller is
drawn against, and how every other dimension of the variable is taken. Also
shown for a map when the variable has dimensions besides time, level,
latitude and longitude (an ensemble member, a basin, a component...).

It writes LayerSpec.axes, .picks, .where and .time_index (see data_model
and slicing.py, which does the reading).
"""
from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QSpinBox,
    QVBoxLayout, QWidget,
)

from esdtools.core import htmltext as html   # html.escape without html.entities (core/htmltext.py)
from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.ui.widgets import SegmentedControl, fit_fields, flexible_combo

#: The Section's x "dimension" along a path (core/path_section.PATH_DIM).
PATH = "path"

#: Above this many values, a dimension is picked with a number box, not a list.
LIST_MAX = 400


def esc(text) -> str:
    return html.escape(str(text))


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


def _muted(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("Muted")
    label.setWordWrap(True)
    label.setTextFormat(Qt.RichText)
    return label


def role_of(var: dm.VarInfo, dim: str) -> str:
    if dim == var.time_dim:
        return "time"
    if dim == var.level_dim:
        return "level"
    if dim == var.y_dim and dim == var.x_dim:
        return "mesh cells"
    if dim == var.y_dim:
        return "latitude" if var.grid == "regular" else "grid y"
    if dim == var.x_dim:
        return "longitude" if var.grid == "regular" else "grid x"
    return ""


def default_axes(var: dm.VarInfo, view: str) -> Dict[str, str]:
    """A sensible start: latitude across and the vertical up for a Section
    (an overturning streamfunction, a zonal-mean section), the vertical (else
    latitude) against time for a Hovmöller."""
    long = [d for d in var.dims if var.size_of(d) >= 2]
    not_time = [d for d in long if d != var.time_dim]
    vertical = var.level_dim if var.level_dim in not_time else None
    lat = var.y_dim if (var.y_dim in not_time and var.grid == "regular") else None
    if view == "hovmoller":
        y = vertical or lat or (not_time[0] if not_time else "")
        return {"y": y or ""}
    x = lat or next((d for d in not_time if d != vertical), None) or (not_time[0] if not_time else "")
    horizontal = {var.y_dim, var.x_dim}
    # Up: the vertical, else another dimension that isn't latitude/longitude (a
    # surface field gives a line: its zonal mean against latitude).
    y = vertical if vertical and vertical != x else next(
        (d for d in not_time if d != x and d not in horizontal), "")
    if not x and not_time:
        x = not_time[0]
    return {"x": x or "", "y": y or ""}


def default_where(var: dm.VarInfo, axes: Dict[str, str]) -> Dict[str, object]:
    free = [d for d in dict.fromkeys((var.y_dim, var.x_dim)) if d and d not in axes.values()]
    if not free or var.lat_name is None:
        return {"mode": "pick"}
    return {"mode": "region", "lat0": -90.0, "lat1": 90.0, "lon0": -180.0, "lon1": 180.0,
            "lat": 0.0, "lon": 0.0}


class DimsPanel(QWidget):
    """The rows; rebuilt whenever the variable or the view changes."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layer: Optional[dm.LayerSpec] = None
        self.var: Optional[dm.VarInfo] = None
        self.info: Optional[dm.DatasetInfo] = None
        self._building = False
        self.col = QVBoxLayout(self)
        self.col.setContentsMargins(0, 0, 0, 0)
        self.col.setSpacing(8)

    # ------------------------------------------------------------------------------
    def set_context(self, info: Optional[dm.DatasetInfo], var: Optional[dm.VarInfo],
                    layer: dm.LayerSpec):
        self.info, self.var, self.layer = info, var, layer
        self.rebuild()

    def needed(self) -> bool:
        """Whether there is anything to show."""
        if self.var is None or self.layer is None:
            return False
        if self.layer.view != "map":
            return self.var.section_ok
        return bool(self.var.extra_dims)

    def _clear(self):
        while self.col.count():
            item = self.col.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _clear_layout(self, lay):
        while lay.count():
            item = lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def rebuild(self):
        self._building = True
        try:
            self._clear()
            var, layer = self.var, self.layer
            if not self.needed():
                return
            if layer.view == "map":
                self._rows(list(var.extra_dims), map_view=True)
                return
            self._ensure_defaults()
            self._axis_rows()
            free = self._free_horizontal()
            if free and var.lat_name is not None:
                self._where_rows()
            others = [d for d in var.dims if d not in self._axes_used()]
            if (layer.where or {}).get("mode", "pick") != "pick":
                others = [d for d in others if d not in free]
            self._rows(others)
            self.col.addWidget(_muted(self._summary()))
        finally:
            self._building = False
            fit_fields(self)

    def _ensure_defaults(self):
        var, layer = self.var, self.layer
        axes = dict(layer.axes or {})
        valid = True
        if layer.view == "section":
            valid = (axes.get("x") in var.dims or (axes.get("x") == PATH and self._can_path())) \
                and (not axes.get("y") or axes.get("y") in var.dims)
        else:
            valid = not axes.get("y") or (axes.get("y") in var.dims and axes["y"] != var.time_dim)
            axes.pop("x", None)
        if not axes or not valid:
            axes = default_axes(var, layer.view)
            layer.where = default_where(var, axes)
        layer.axes = axes
        if not layer.where:
            layer.where = default_where(var, axes)
        # Picks left from another variable are dropped.
        layer.picks = {d: p for d, p in (layer.picks or {}).items() if d in var.dims}

    def _can_path(self) -> bool:
        """Whether a Section can run along a path (the variable has latitude
        and longitude on dimensions of its own)."""
        var = self.var
        return bool(var.lat_name and var.lon_name and var.y_dim and var.x_dim
                    or (var.grid == "unstructured" and var.lat_name and var.x_dim))

    def _along_path(self) -> bool:
        return self.layer.view == "section" and (self.layer.axes or {}).get("x") == PATH

    def _axes_used(self) -> List[str]:
        var, layer = self.var, self.layer
        used = []
        if layer.view == "hovmoller":
            used.append(var.time_dim)
        else:
            used.append((layer.axes or {}).get("x", ""))
        if (layer.axes or {}).get("y"):
            used.append(layer.axes["y"])
        return [d for d in used if d]

    def _free_horizontal(self) -> List[str]:
        var = self.var
        return [d for d in dict.fromkeys((var.y_dim, var.x_dim)) if d and d not in self._axes_used()]

    def _dim_text(self, dim: str) -> str:
        role = role_of(self.var, dim)
        n = self.var.size_of(dim)
        return f"{dim}  ({n}{', ' + role if role and role != dim.lower() else ''})"

    # -- the axes ----------------------------------------------------------------------
    def _axis_rows(self):
        var, layer = self.var, self.layer
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        long_dims = [d for d in var.dims if var.size_of(d) >= 2]
        grid.addWidget(_field_label("Horizontal axis"), 0, 0)
        if layer.view == "hovmoller":
            grid.addWidget(QLabel(f"time: {esc(self._dim_text(var.time_dim))}"), 0, 1)
        else:
            box = QComboBox()
            box.setFixedHeight(T.CTRL_H)
            for d in long_dims:
                box.addItem(self._dim_text(d), d)
            if self._can_path():
                # Any line across the map (core/path_section.py).
                box.addItem("Distance along a path (drawn or typed)", PATH)
            box.setCurrentIndex(max(0, box.findData(layer.axes.get("x", ""))))
            box.currentIndexChanged.connect(lambda _i, b=box: self._set_axis("x", b.currentData()))
            grid.addWidget(box, 0, 1)
        grid.addWidget(_field_label("Vertical axis"), 1, 0)
        box = QComboBox()
        box.setFixedHeight(T.CTRL_H)
        box.addItem("None: draw a line" if layer.view == "section" else "None: a time series (a line)", "")
        for d in long_dims:
            if layer.view == "hovmoller" and d == var.time_dim:
                continue
            if self._along_path() and d in (var.y_dim, var.x_dim):
                continue                              # (they are the path)
            box.addItem(self._dim_text(d), d)
        box.setCurrentIndex(max(0, box.findData(layer.axes.get("y", ""))))
        box.currentIndexChanged.connect(lambda _i, b=box: self._set_axis("y", b.currentData()))
        grid.addWidget(box, 1, 1)
        grid.setColumnStretch(1, 1)
        self.col.addLayout(grid)

    def _set_axis(self, which: str, dim: str):
        if self._building:
            return
        axes = dict(self.layer.axes or {})
        other = "y" if which == "x" else "x"
        if dim and axes.get(other) == dim:
            axes[other] = axes.get(which, "")         # swapped
        axes[which] = dim or ""
        var = self.var
        was_path = (self.layer.where or {}).get("mode") == "path"
        if axes.get("x") == PATH:
            # Along a path: latitude and longitude are the path; up, the vertical.
            if axes.get("y") in (var.y_dim, var.x_dim, PATH):
                axes["y"] = var.level_dim if var.level_dim and var.size_of(var.level_dim) >= 2 \
                    else ""
            self.layer.where = {"mode": "path",
                                "points": list((self.layer.where or {}).get("points") or [])}
        elif was_path:
            self.layer.where = default_where(var, axes)
        self.layer.axes = axes
        self.layer.where = self.layer.where or default_where(self.var, axes)
        self._changed(rebuild=True)

    # -- where on the map ----------------------------------------------------------
    def _path_rows(self):
        """Along a path: its points, typed (or from a Line drawn on the map)."""
        from esdtools.core import path_section as PS
        from PySide6.QtWidgets import QLineEdit
        row = QHBoxLayout()
        row.addWidget(_field_label("The path"))
        edit = QLineEdit(PS.path_text((self.layer.where or {}).get("points") or []))
        edit.setFixedHeight(T.CTRL_H)
        edit.setPlaceholderText("75W 10S; 60W 15S; 40W 20S")
        edit.setToolTip("Two points or more, each a longitude and a latitude, separated by "
                        "semicolons; the path follows great circles between them")
        self.path_edit = edit
        row.addWidget(edit, 1)
        self.col.addLayout(row)
        self.path_note = _muted(
            "Or draw a Line on the map (Plot page, Overlays) and click Section along this "
            "line. The section runs along great circles between the points, the distance "
            "across and the corners named along the top.")
        self.col.addWidget(self.path_note)
        edit.editingFinished.connect(self._on_path_typed)

    def _on_path_typed(self):
        from esdtools.core import path_section as PS
        points, why = PS.parse_path(self.path_edit.text())
        if why:
            self.path_note.setText(why)
            return
        self.layer.where = {"mode": "path", "points": points}
        self.path_edit.setText(PS.path_text(points))
        self._changed()

    def _where_rows(self):
        layer = self.layer
        if self._along_path():
            self._path_rows()
            return
        where = dict(layer.where or {})
        head = QHBoxLayout()
        head.addWidget(_field_label("On the map"))
        seg = SegmentedControl(dm.WHERE_MODES)
        seg.set_value(where.get("mode", "pick"))
        seg.changed.connect(self._set_where_mode)
        head.addWidget(seg)
        head.addStretch(1)
        self.col.addLayout(head)
        mode = where.get("mode", "pick")
        if mode == "point":
            row = QHBoxLayout()
            row.addWidget(_field_label("Latitude"))
            row.addWidget(self._deg("lat", -90, 90))
            row.addSpacing(10)
            row.addWidget(_field_label("Longitude"))
            row.addWidget(self._deg("lon", -360, 360))
            row.addStretch(1)
            self.col.addLayout(row)
            self.col.addWidget(_muted("The grid point nearest this latitude and longitude."))
        elif mode == "region":
            row = QHBoxLayout()
            row.addWidget(_field_label("Latitudes"))
            row.addWidget(self._deg("lat0", -90, 90))
            row.addWidget(QLabel("to"))
            row.addWidget(self._deg("lat1", -90, 90))
            row.addSpacing(10)
            row.addWidget(_field_label("Longitudes"))
            row.addWidget(self._deg("lon0", -360, 360))
            row.addWidget(QLabel("to"))
            row.addWidget(self._deg("lon1", -360, 360))
            row.addStretch(1)
            self.col.addLayout(row)
            self.col.addWidget(_muted(
                "Averaged over the box, weighted by cell area (a latitude or longitude "
                "on an axis is cropped to the box instead). Longitudes go east from the "
                "first to the second, so 150 to −120 crosses the date line. −90 to 90, "
                "−180 to 180 is the whole globe (with latitude on an axis: the zonal mean)."))
        else:
            self.col.addWidget(_muted("Latitude and longitude are picked below like any "
                                      "other dimension (by index)."))

    def _deg(self, key: str, lo: float, hi: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(lo, hi)
        box.setDecimals(2)
        box.setSingleStep(1.0)
        box.setSuffix("°")
        box.setFixedHeight(T.CTRL_H)
        box.setMinimumWidth(128)
        box.setKeyboardTracking(False)
        default = {"lat0": -90.0, "lat1": 90.0, "lon0": -180.0, "lon1": 180.0}.get(key, 0.0)
        box.setValue(float((self.layer.where or {}).get(key, default)))
        box.valueChanged.connect(lambda v, k=key: self._set_where(k, float(v)))
        return box

    def _set_where_mode(self, mode: str):
        where = dict(self.layer.where or {})
        where["mode"] = mode
        for k, v in {"lat0": -90.0, "lat1": 90.0, "lon0": -180.0, "lon1": 180.0,
                     "lat": 0.0, "lon": 0.0}.items():
            where.setdefault(k, v)
        self.layer.where = where
        self._changed(rebuild=True)

    def _set_where(self, key: str, value: float):
        if self._building:
            return
        where = dict(self.layer.where or {})
        where[key] = value
        self.layer.where = where
        self._changed()

    # -- every other dimension -------------------------------------------------------
    def _rows(self, dims: List[str], map_view: bool = False):
        if not dims:
            return
        var, layer = self.var, self.layer
        from esdtools.core import preprocess   # on first use: it loads the steps
        p = preprocess.settings(layer.processing)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.addWidget(_field_label("Other dimensions" if not map_view else
                                    "Other dimensions (besides time and level)"), 0, 0, 1, 3)
        r = 1
        for dim in dims:
            grid.addWidget(QLabel(esc(self._dim_text(dim))), r, 0)
            if dim == var.time_dim and p.get("time_mean", "none") != "none":
                grid.addWidget(_muted("Averaged: the time mean on the Pre-process page"), r, 1, 1, 2)
                r += 1
                continue
            if dim == var.x_dim and p.get("zonal_mean") and var.grid == "regular":
                grid.addWidget(_muted("Averaged: the zonal mean on the Pre-process page"), r, 1, 1, 2)
                r += 1
                continue
            if var.size_of(dim) <= 1:
                labels = self._labels(dim)
                grid.addWidget(_muted("One value only" + (f": {esc(labels[0])}" if labels and
                                                           labels[0] else "")), r, 1, 1, 2)
                r += 1
                continue
            pick = self._pick(dim)
            how = QComboBox()
            how.setFixedHeight(T.CTRL_H)
            for key, text in dm.PICKS.items():
                how.addItem(text, key)
            how.setCurrentIndex(max(0, how.findData(pick.get("how", "one"))))
            how.currentIndexChanged.connect(lambda _i, d=dim, b=how: self._set_pick(d, how=b.currentData()))
            grid.addWidget(how, r, 1)
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(6)
            n = var.size_of(dim)
            if pick.get("how", "one") == "one":
                hl.addWidget(self._index_box(dim, "index", pick.get("index", 0), n), 1)
                if dim == var.time_dim:
                    hl.addWidget(_muted("moves with the time bar"))
            elif pick.get("how") == "mean":
                hl.addWidget(self._index_box(dim, "start", pick.get("start", 0), n), 1)
                hl.addWidget(QLabel("to"))
                hl.addWidget(self._index_box(dim, "stop", pick.get("stop", n - 1), n), 1)
            else:
                hl.addWidget(_muted(self._weight_note(dim)))
            grid.addWidget(holder, r, 2)
            r += 1
        grid.setColumnStretch(2, 1)
        self.col.addLayout(grid)

    def _weight_note(self, dim: str) -> str:
        var = self.var
        if dim == var.time_dim:
            return "weighted by the length of each step"
        if dim == var.y_dim and var.grid == "regular":
            return "weighted by each row's area"
        return "weighted by cell width"

    def _pick(self, dim: str) -> Dict:
        var, layer = self.var, self.layer
        pick = {"how": "one", "index": 0, "start": 0, "stop": var.size_of(dim) - 1}
        if dim == var.time_dim:
            pick["index"] = int(layer.time_index)
        elif dim == var.level_dim and layer.level_index is not None:
            pick["index"] = int(layer.level_index)
        stored = (layer.picks or {}).get(dim)
        if isinstance(stored, dict):
            pick.update(stored)
        if dim == var.time_dim and pick.get("how") == "one":
            pick["index"] = int(layer.time_index)
        return pick

    def _labels(self, dim: str) -> List[str]:
        if self.info is None:
            return []
        try:
            return dm.dim_labels(self.info, self.var, dim, self.layer.processing)
        except Exception:                      # noqa: BLE001
            return []

    def _index_box(self, dim: str, key: str, value: int, n: int) -> QWidget:
        labels = self._labels(dim)
        if n <= LIST_MAX:
            box = QComboBox()
            box.setMaxVisibleItems(18)
            # Long names (POP's transport regions: "Atlantic Ocean + Mediterranean
            # Sea + ...") end in "…" rather than widening the page; in full in the
            # open list (up to 640 px) and as tooltips.
            flexible_combo(box, 120, max_popup=640)
            for i in range(n):
                lab = labels[i] if i < len(labels) and labels[i] else ""
                box.addItem(f"{i + 1} — {lab}" if lab else f"{i + 1}")
            box.setCurrentIndex(min(max(int(value), 0), n - 1))
            box.setToolTip(box.currentText())
            box.currentIndexChanged.connect(lambda i, d=dim, k=key: self._set_pick(d, **{k: int(i)}))
            return box
        spin = QSpinBox()
        spin.setRange(1, n)
        spin.setValue(min(max(int(value), 0), n - 1) + 1)
        spin.setFixedHeight(T.CTRL_H)
        spin.setKeyboardTracking(False)
        spin.setPrefix("Step " if dim == self.var.time_dim else "")
        spin.valueChanged.connect(lambda v, d=dim, k=key: self._set_pick(d, **{k: int(v) - 1}))
        return spin

    def _set_pick(self, dim: str, **values):
        if self._building:
            return
        var, layer = self.var, self.layer
        pick = self._pick(dim)
        rebuild = "how" in values and values["how"] != pick.get("how")
        pick.update(values)
        picks = dict(layer.picks or {})
        picks[dim] = pick
        layer.picks = picks
        if dim == var.time_dim and pick.get("how") == "one":
            layer.time_index = int(pick.get("index", 0))
        if dim == var.level_dim and pick.get("how") == "one" and layer.view == "map":
            layer.level_index = int(pick.get("index", 0))
        self._changed(rebuild=rebuild)

    def _changed(self, rebuild: bool = False):
        if rebuild:
            self.rebuild()
        self.changed.emit()

    # -- what it adds up to -------------------------------------------------------
    def _summary(self) -> str:
        var, layer = self.var, self.layer
        x = var.time_dim if layer.view == "hovmoller" else layer.axes.get("x", "")
        y = layer.axes.get("y", "")
        across = "the distance along the path" if x == PATH else x
        what = (f"<b>{esc(y)}</b> up, <b>{esc(across)}</b> across" if y
                else f"a line along <b>{esc(across)}</b>")
        problems = dm.section_problems(layer, var)
        text = f"Draws {what}."
        if problems:
            text += "  " + " ".join(esc(p) + "." for p in problems)
        return text
