"""
preprocess_dims.py

The Pre-process page's step cards made from a registered step's fields
(core/steps), its coordinates, and the dimensions' crop, flip and units.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from esdtools.core import preprocess as P
from esdtools.ui import theme as T
from esdtools.ui.widgets import Card, SegmentedControl, Switch, fit_fields


class DimsPart:
    """PreprocessPage's step cards, coordinates and dimensions."""

    def _step_card(self, step) -> QWidget:
        """A card for a registered step, made from its fields (core/steps)."""
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "sliders", step.title, "", step.card)
        self._step_fields(step, cl)
        return card

    def _step_fields(self, step, cl) -> None:
        """A registered step's description and fields, added to a card."""
        if step.description:
            note = QLabel(step.description)
            note.setObjectName("Muted")
            note.setWordWrap(True)
            cl.addWidget(note)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, 130)
        grid.setColumnStretch(2, 1)
        for r, f in enumerate(step.fields):
            if f.kind == "choice":
                w = SegmentedControl(dict(f.choices or {}))
                w.changed.connect(lambda v, k=f.key: self._put(k, v))
            elif f.kind == "switch":
                w = Switch(False, f.tip)
                w.toggled.connect(lambda on, k=f.key: self._put(k, bool(on)))
            else:
                w = QLineEdit()
                w.setFixedHeight(T.CTRL_H)
                w.setMinimumWidth(160)
                w.editingFinished.connect(lambda k=f.key, e=w, kind=f.kind:
                                          self._on_step_text(k, e, kind))
            self._grid_row(grid, r, f.label, w, f.tip)
            self._step_widgets[f.key] = (f, w)
        cl.addLayout(grid)

    def _on_step_text(self, key: str, edit: QLineEdit, kind: str):
        text = edit.text().strip()
        if kind != "number":
            self._put(key, text)
            return
        default = P.DEFAULTS.get(key)
        try:
            value = float(text) if text else default
        except ValueError:
            edit.setText("" if default is None else f"{default:g}")
            return
        self._put(key, value)

    def _sync_coords_pick(self, spec, var):
        """Draw against: the file's latitudes and longitudes on this
        variable's grid, its own first."""
        from esdtools.core.steps import coords as CS
        info = self.store.get(spec.path) if spec is not None and spec.path else None
        lats, lons = (CS.coordinate_choices(info, var) if info is not None and var is not None
                      else ([], []))
        # (a variable with none of its own: "Choose…" first, as on Load Data)
        free = var is not None and (CS.unplaced(var, getattr(info, "dataset", None))
                                    or getattr(var, CS._BEFORE, None) is not None)
        for box, names, now in ((self.coords_lat, lats, getattr(var, "lat_name", "")),
                                (self.coords_lon, lons, getattr(var, "lon_name", ""))):
            blocked = box.blockSignals(True)
            box.clear()
            if free:
                box.addItem("Choose…", "")
            for i, name in enumerate(names):
                box.addItem(name + ("  (its own)" if i == 0 and not free else ""), name)
            box.setCurrentIndex(max(0, box.findData(now)))
            box.blockSignals(blocked)
        self.coords_pick_row.setVisible(bool(lats and lons) and (
            free or len(lats) > 1 or len(lons) > 1))

    def _own_coords(self, spec):
        """The variable's own latitude and longitude again (Reset)."""
        from esdtools.core.steps import coords as CS
        info = self.store.get(spec.path) if spec.path else None
        for layer in self.layers:
            if layer.path == spec.path and layer.variable == spec.variable:
                had = CS.COORDS_LAT in (layer.processing or {})
                layer.processing = {k: v for k, v in (layer.processing or {}).items()
                                    if k not in (CS.COORDS_LAT, CS.COORDS_LON)}
                if had or layer is spec:
                    CS.match_coords(layer, info)

    def _on_coords_pick(self, _i: int):
        spec, var = self._spec(), self._var()
        lat, lon = self.coords_lat.currentData(), self.coords_lon.currentData()
        if spec is None or var is None:
            return
        from esdtools.core.steps import coords as CS
        if not lat or not lon:                     # "Choose…": none picked
            lat = lon = None
        own = lat is None or (self.coords_lat.itemData(0), self.coords_lon.itemData(0)) == (lat, lon)
        info = self.store.get(spec.path)
        # The variable's, in this file: every layer of it says the same.
        for i, layer in enumerate(self.layers):
            if layer.path == spec.path and layer.variable == spec.variable:
                rest = {k: v for k, v in (layer.processing or {}).items()
                        if k not in (CS.COORDS_LAT, CS.COORDS_LON)}
                layer.processing = rest if own else dict(rest, **{CS.COORDS_LAT: lat,
                                                                  CS.COORDS_LON: lon})
                CS.match_coords(layer, info)
                if layer is not spec:
                    self.changed.emit(i)
        self.changed.emit(self.index)

    def _sync_steps(self, p):
        for key, (f, w) in self._step_widgets.items():
            value = p.get(key)
            if f.kind == "choice":
                w.set_value(str(value))
            elif f.kind == "switch":
                w.setChecked(bool(value))
            elif f.kind == "number":
                w.setText("" if value is None or value == P.DEFAULTS.get(key) else f"{value:g}")
            else:
                w.setText(str(value or ""))

    def _reset_group(self, group: str):
        spec = self._spec()
        if spec is None:
            return
        if "+" in group:                       # a card for more than one group
            spec.processing = {k: v for k, v in (spec.processing or {}).items()
                               if not any(k in P.GROUPS.get(g, ()) for g in group.split("+"))}
            if "coords" in group.split("+"):
                self._set_radians(False)       # the file's own, again (every layer of it)
                self._own_coords(spec)
            self._sync()
            self.changed.emit(self.index)
            return
        if group == "calendar":
            self._set_shift(0.0)            # the file's dates, for every layer of it
            return
        spec.processing = {k: v for k, v in (spec.processing or {}).items()
                           if k not in P.GROUPS[group]}
        if group == "coords":
            self._set_radians(False)           # the file's own, again (every layer of it)
            self._own_coords(spec)
        self._sync()
        self.changed.emit(self.index)

    # -- dimensions shown in other units ------------------------------------------
    def _sync_dims(self, spec, var):
        grid = self.dims_grid
        while grid.count():
            item = grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        info = self.store.get(spec.path)
        ds = info.dataset if info is not None else None
        rows = []
        for dim in var.dims:
            if ds is None or dim == var.time_dim or dim not in ds.variables:
                continue
            try:
                values = np.asarray(ds.variables[dim].values)
                if values.dtype.kind not in "fiu" or var.size_of(dim) < 1:
                    continue
            except Exception:                  # noqa: BLE001
                continue
            # (Latitude and longitude too: a Section's axes in other units, or
            # flipped. A map is drawn by its degrees either way.)
            units = str(ds.variables[dim].attrs.get("units", "") or "")
            rows.append((dim, units))
        self.dims_grid_holder.setVisible(bool(rows))
        if not rows:
            grid.addWidget(QLabel("No dimension with values to show in other units, flip or crop."),
                           0, 0)
            self.dims_grid_holder.setVisible(True)
            return
        flipped = set(P.settings(spec.processing).get("dim_flip") or [])
        self.dim_flip_switches = {}
        self.dim_crop_edits = {}
        for r, (dim, units) in enumerate(rows):
            grid.addWidget(QLabel(f"{dim}  ({units or 'no units'}, {var.size_of(dim)})"), r, 0)
            # Flip: its values and the data along it in the opposite order.
            flip = Switch(dim in flipped, f"Flip {dim}: its values and the data along it in "
                                          "the opposite order, so a Section, Hovmöller or "
                                          "line plot runs the other way along it")
            flip.toggled.connect(lambda on, d=dim: self._set_dim_flip(d, on))
            self.dim_flip_switches[dim] = flip
            factor, shown = P.dim_scale(spec.processing, dim)
            # Crop: only the values from .. to .. (in the units shown).
            crop = P.dim_crop(spec.processing, dim)
            ends = []
            for k, hint in ((0, "from"), (1, "to")):
                edit = QLineEdit("" if crop is None or crop[k] is None
                                 else f"{crop[k] * factor:g}")
                edit.setPlaceholderText(hint)
                edit.setFixedHeight(T.CTRL_H)
                edit.setFixedWidth(96)
                edit.setToolTip(f"Crop {dim}: only its values from .. to .. (in "
                                f"{shown or units or 'its units'}; empty: no limit)")
                ends.append(edit)
            for edit in ends:
                edit.editingFinished.connect(
                    lambda d=dim, e=tuple(ends): self._set_dim_crop(d, e))
            self.dim_crop_edits[dim] = tuple(ends)
            crop_box = QWidget()
            cbl = QHBoxLayout(crop_box)
            cbl.setContentsMargins(12, 0, 0, 0)
            cbl.setSpacing(6)
            cbl.addWidget(QLabel("Crop"))
            cbl.addWidget(ends[0])
            cbl.addWidget(QLabel("to"))
            cbl.addWidget(ends[1])
            grid.addWidget(crop_box, r, 3)
            flip_box = QWidget()
            fl = QHBoxLayout(flip_box)
            fl.setContentsMargins(12, 0, 0, 0)
            fl.setSpacing(6)
            fl.addWidget(flip)
            fl.addWidget(QLabel("Flip"))
            grid.addWidget(flip_box, r, 2)
            targets = P.dim_targets(units)
            if targets:
                box = QComboBox()
                box.setFixedHeight(T.CTRL_H)
                box.addItem(f"As in the file ({units})", "")
                for name, f in targets.items():
                    box.addItem(f"in {name}  (× {f:g})", name)
                box.setCurrentIndex(max(0, box.findData(shown or "")))
                box.currentIndexChanged.connect(
                    lambda _i, d=dim, b=box, t=targets: self._set_dim_units(
                        d, b.currentData(), t.get(b.currentData(), 1.0)))
                grid.addWidget(box, r, 1)
            else:
                fac = QLineEdit("" if factor == 1.0 else f"{factor:g}")
                fac.setPlaceholderText("× factor")
                fac.setFixedHeight(T.CTRL_H)
                lab = QLineEdit(shown or "")
                lab.setPlaceholderText("new units")
                lab.setFixedHeight(T.CTRL_H)

                def commit(_=None, d=dim, fe=fac, le=lab):
                    try:
                        f = float(fe.text()) if fe.text().strip() else 1.0
                    except ValueError:
                        fe.setText("")
                        f = 1.0
                    self._set_dim_units(d, le.text().strip(), f)
                fac.editingFinished.connect(commit)
                lab.editingFinished.connect(commit)
                holder = QWidget()
                hl = QHBoxLayout(holder)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.addWidget(fac)
                hl.addWidget(lab)
                grid.addWidget(holder, r, 1)
        grid.setColumnStretch(4, 1)
        fit_fields(self.dims_grid_holder)

    def _set_dim_crop(self, dim: str, edits):
        """Crop `dim` to the range typed (in the units shown: kept in the
        file's own); typed the wrong way round, put in order."""
        if self._syncing:
            return
        spec = self._spec()
        if spec is None:
            return
        ends = []
        for edit in edits:
            text = edit.text().strip()
            try:
                ends.append(float(text) if text else None)
            except ValueError:
                edit.setText("")
                ends.append(None)
        if None not in ends and ends[0] > ends[1]:
            ends.reverse()
            for edit, v in zip(edits, ends, strict=False):
                edit.setText(f"{v:g}")
        crops = dict(P.settings(spec.processing).get("dim_crop") or {})
        if ends == [None, None]:
            crops.pop(dim, None)
        else:
            f = P.dim_scale(spec.processing, dim)[0] or 1.0   # the units shown now
            crops[dim] = [None if v is None else v / f for v in ends]
        self._put("dim_crop", crops)

    def _set_dim_flip(self, dim: str, on: bool):
        if self._syncing:
            return
        spec = self._spec()
        if spec is None:
            return
        flips = [d for d in (P.settings(spec.processing).get("dim_flip") or []) if d != dim]
        if on:
            flips.append(dim)
        self._put("dim_flip", flips)

    def _set_dim_units(self, dim: str, units: str, factor: float):
        if self._syncing:
            return
        spec = self._spec()
        if spec is None:
            return
        scales = dict(P.settings(spec.processing).get("dim_scale") or {})
        before = P.dim_scale(spec.processing, dim)
        if units or factor != 1.0:
            scales[dim] = {"factor": float(factor), "units": units}
        else:
            scales.pop(dim, None)
        self._put("dim_scale", scales)
        var = self._var()
        if var is not None and before[0] != float(factor) and \
                P.dim_crop(spec.processing, dim) is not None:
            # The crop's ends shown in the new units (kept in the file's).
            self._sync_dims(spec, var)

    def _grid_row(self, grid, r, text, widget, note):
        name = QLabel(text)
        grid.addWidget(name, r, 0)
        grid.addWidget(widget, r, 1, Qt.AlignLeft)
        label = QLabel(note)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        grid.addWidget(label, r, 2)
        return name, label
