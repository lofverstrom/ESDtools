"""
load_view.py

Load Data's Plot as (map, section, Hovmöller): the latitude and longitude to
draw against, the dimensions, the data check, the variable's details and
the dimension filter.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.ui.widgets import set_state
from esdtools.app.load_common import DIM_FILTER_KEYS, esc


class ViewPart:
    """LayerEditor's Plot as section."""

    # ======================================================================
    # Plot as: map, section, Hovmöller
    # ======================================================================
    # -- the latitude and longitude to draw against (core/steps/coords.py) ----------------
    def _build_coords_row(self) -> QWidget:
        """Latitude ▾ Longitude ▾: shown for a variable with none found for it
        (its grid's own picked from the file's variables on the same
        dimensions), or with more than one to choose from (a staggered grid's
        T and U points). Pre-process › Coordinates & dimensions has the same."""
        self.coords_row = QWidget()
        row = QHBoxLayout(self.coords_row)
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(8)
        self.coords_lat = QComboBox()
        self.coords_lon = QComboBox()
        for box, word in ((self.coords_lat, "Latitude"), (self.coords_lon, "Longitude")):
            box.setFixedHeight(T.CTRL_H)
            box.setMinimumWidth(110)
            box.setToolTip(f"The variable of the file to use as the {word.lower()}: on the "
                           "same grid as the data. Every layer of this variable follows.")
            box.currentIndexChanged.connect(self._on_coords_pick)
            row.addWidget(QLabel(word))
            row.addWidget(box, 1)
        self.coords_row.setVisible(False)
        return self.coords_row

    def _sync_coords_row(self, var) -> None:
        if var is None or self.info is None:
            self.coords_row.setVisible(False)
            return
        from esdtools.core.steps import coords as CS
        lats, lons = (CS.coordinate_choices(self.info, var)
                      if self.info is not None and var is not None and self.layer.view == "map"
                      else ([], []))
        free = var is not None and (CS.unplaced(var, getattr(self.info, "dataset", None))
                                    or getattr(var, CS._BEFORE, None) is not None)
        show = bool(lats and lons) and (free or len(lats) > 1 or len(lons) > 1)
        for box, names, now in ((self.coords_lat, lats, getattr(var, "lat_name", "")),
                                (self.coords_lon, lons, getattr(var, "lon_name", ""))):
            blocked = box.blockSignals(True)
            box.clear()
            if free:
                box.addItem("Choose…", "")
            for i, name in enumerate(names):
                box.addItem(name + ("  (its own)" if i == 0 and not free else ""), name)
            picked = (self.layer.processing or {}).get(
                CS.COORDS_LAT if box is self.coords_lat else CS.COORDS_LON) or now
            box.setCurrentIndex(max(0, box.findData(picked)))
            box.blockSignals(blocked)
        self.coords_row.setVisible(show)

    def _on_coords_pick(self, _i: int = 0) -> None:
        from esdtools.core.steps import coords as CS
        lat, lon = self.coords_lat.currentData(), self.coords_lon.currentData()
        if self.info is None or not self.layer.variable:
            return
        if not lat or not lon:                     # "Choose…": none picked
            lat = lon = None
        own = lat is None or (self.coords_lat.itemData(0), self.coords_lon.itemData(0)) == (lat, lon)
        rest = {k: v for k, v in (self.layer.processing or {}).items()
                if k not in (CS.COORDS_LAT, CS.COORDS_LON)}
        self.layer.processing = rest if own else dict(rest, **{CS.COORDS_LAT: lat,
                                                               CS.COORDS_LON: lon})
        if CS.match_coords(self.layer, self.info):
            self._fill_var_combo(current=self.layer.variable)
            self._on_variable_changed()

    def _usable(self, var):
        if self.layer.view == "map":
            from esdtools.core.steps import coords as CS
            if CS.unplaced(var) and all(CS.coordinate_choices(self.info, var)):
                return True, ""                   # (its latitude and longitude to pick)
            return var.plottable, var.reason
        return var.section_ok, var.section_reason

    def _var_category(self, var):
        """A variable that can't be a Map but can be a Section or Hovmöller
        (MOC and the like) gets its own heading in the list rather than
        being greyed out among the truly unusable ones."""
        if self.layer.view == "map" and not var.plottable and var.section_ok \
                and not self._usable(var)[0]:
            return dm.SECTION_ONLY_GROUP
        return None

    def _show_series_views(self, var) -> None:
        """Line plot and Markers beside Hovmöller for a variable with one
        dimension; the button for the layer's view checked."""
        one = bool(dm.series_dim(var))
        for key in dm.SERIES_VIEWS:
            self.view_seg.set_option_visible(key, one)
        shown = dm.shown_view(self.layer, var)
        self.view_seg.set_value(shown if shown in dm.VIEW_NOTES else "map")
        self.view_note.setText(dm.VIEW_NOTES.get(shown, ""))

    def _on_view(self, view: str):
        var = self._current_var()
        if view in dm.SERIES_VIEWS:
            if var is None or not dm.series_dim(var):
                return
            dm.set_series_view(self.layer, var, view)
            self.view_note.setText(dm.VIEW_NOTES.get(view, ""))
            self._fill_var_combo(current=self.layer.variable)
            self._update_var_info(var)
            self._refresh_time(var)
            self._refresh_dims(var)
            self._refresh_plot_types(var)
            self._refresh_vector(var)
            self.changed.emit()
            return
        if view == self.layer.view and dm.shown_view(self.layer, var) == view:
            return
        if self.layer.view == "section" and dm.shown_view(self.layer, var) != "section":
            self.layer.axes = {}                 # was a line plot: choose the axes again
        self.layer.view = view
        self.view_note.setText(dm.VIEW_NOTES.get(view, ""))
        if view != "map" and self.layer.plot_type == "vector":
            self.layer.plot_type = "filled"
        if self.info is not None:
            chosen = self._fill_var_combo(current=self.layer.variable)
            if chosen != self.layer.variable:
                self._on_variable_changed()
                return
        var = self._current_var()
        self._update_var_info(var)
        self._run_check(var)
        is_formula = var is not None and self._is_formula(var.name)
        self.formula_btn.setText("Change formula" if is_formula else "Formula")
        self._refresh_time(var)
        self._refresh_dims(var)
        self._refresh_plot_types(var)
        self._refresh_vector(var)
        self._auto_hatch_only(var)
        self.changed.emit()

    def _refresh_dims(self, var):
        """Time and Level for a map; Dimensions for a Section or Hovmöller (and
        for a map whose variable has other dimensions too)."""
        view = self.layer.view
        self.time_box.setVisible(view == "map")
        self.level_box.setVisible(view == "map")
        self.dims_panel.set_context(self.info, var, self.layer)
        needed = self.dims_panel.needed()
        self.dims_box.setVisible(needed)
        if not needed:
            return
        self.dims_title.set_note("(what the plot is drawn against)" if view != "map"
                                 else "(besides time and level)")
        self._update_dims_info(var)

    def _update_dims_info(self, var):
        if var is None:
            return
        view = self.layer.view
        if view == "map":
            self.dims_info.set_text("These dimensions aren't time, level, latitude or "
                                    "longitude: choose one value of each, or average.")
            return
        problems = dm.section_problems(self.layer, var)
        shown = dm.shown_view(self.layer, var)
        name = {**dm.VIEWS, **dm.SERIES_VIEWS}.get(shown, "")
        lines = [f"<b>{esc(name)}</b>: " + esc(dm.VIEW_NOTES[shown])]
        if shown in dm.SERIES_VIEWS:
            lines.append("Its look (line, markers, colors, sizes) is set on the Plot page, "
                         "beside the plot.")
        elif view == "section":
            lines.append("Every dimension not on an axis is taken at one value, or "
                         "averaged (weighted).")
        else:
            lines.append("Time runs across; choose what goes up (or none, for a time "
                         "series), and where on the map.")
        if problems:
            lines.append("<br>".join(esc(p) for p in problems))
        self.dims_info.set_text("<br>".join(lines), "warning" if problems else "normal")

    def _on_dims_changed(self):
        self._update_dims_info(self._current_var())
        self.timeChanged.emit()
        self.changed.emit()

    # -- the data check (core/data_check.py) -------------------------------------------
    def _run_check(self, var: Optional[dm.VarInfo]):
        """Check the chosen variable (sampled, on a thread of its own); the
        findings, less those already fixed, in the Data check box."""
        if var is None or self.info is None:
            self._check_for = None
            self.check_panel.show_findings([])
            return
        from esdtools.core import data_check
        info, layer = self.info, self.layer
        key = (info.path, var.name, layer.level_index)
        self._check_for = key

        def done(found, exc):
            if self._check_for != key:
                return                        # another variable was picked since
            self._show_check(found if exc is None else [], var)
        try:
            from esdtools.ui import background
            background.run(lambda: data_check.check(info, var, layer), done,
                           name="data-check")
        except Exception:                     # noqa: BLE001 - checked here then
            done(data_check.check(info, var, layer), None)

    def _show_check(self, found, var):
        from esdtools.core import data_check
        p = self.layer.processing or {}
        self.check_panel.show_findings([f for f in (found or [])
                                        if not data_check.fixed(p, f, var)])

    def _apply_check_fix(self, f):
        """A Fix button: the fix on Pre-process (where it can be changed)."""
        self._apply_check_fixes([f])

    def _apply_check_fixes(self, found):
        """Fix all (or one Fix button): each fix on Pre-process, then the
        check again, once."""
        from esdtools.core import data_check
        var = self._current_var()
        if self.info is None or var is None:
            return
        for f in found or ():
            self._one_check_fix(f, var)
        data_check.forget(self.info.path)
        self._run_check(var)
        self._refresh_all()
        self.changed.emit()

    def _one_check_fix(self, f, var):
        from esdtools.core import data_check
        if "time_shift_days" in f.fix:
            # The dates belong to the file (Pre-process › Calendar does the same).
            used = self.info.set_time_shift(float(f.fix["time_shift_days"]))
            proc = {k: v for k, v in (self.layer.processing or {}).items()
                    if k != "time_shift_days"}
            if used:
                proc["time_shift_days"] = used
            self.layer.processing = proc
            self.timeAxisChanged.emit(self.info.path)
        else:
            self.layer.processing = data_check.apply_fix(self.layer.processing, f, var)
            if "coords_radians" in f.fix:
                from esdtools.core.steps import coords
                coords.match_file(self.layer, self.info)

    def _vector_line(self) -> tuple:
        """(the vector pairing's note as a line of the panel, its state)."""
        note = getattr(self, "_vector_note", None)
        if not note or self.layer.plot_type != "vector":
            return "", "normal"
        text, state = note
        color = getattr(T, self.NOTE_COLORS.get(state, ""), None)
        line = f"<span style='color:{color}'><b>{text}</b></span>" if color else text
        return line, state

    def _update_var_info(self, var: Optional[dm.VarInfo]):
        """Dimensions and sizes of the chosen variable, and what each one is for
        (and, for a vector, how its components were paired)."""
        note, note_state = self._vector_line()
        if var is None:
            text = ("Dimensions appear here once a variable is chosen."
                    if self.info is not None else "Load a file first.")
            self.var_info.set_text(text + (f"<br>{note}" if note else ""), note_state)
            return
        roles = {var.time_dim: "time", var.level_dim: "level", var.y_dim: "lat",
                 var.x_dim: "lon"}
        if var.grid == "unstructured":
            roles[var.x_dim] = "mesh cells"
        dims = []
        for dim, size in zip(var.dims, var.shape, strict=True):
            role = roles.get(dim) or ("first index" if dim in var.extra_dims else "")
            tag = (f" <span style='color:{T.TEXT_FAINT}'>({role})</span>"
                   if role and role != dim.lower() else "")
            dims.append(f"{esc(dim)} {size}{tag}")
        shape = " × ".join(str(n) for n in var.shape) or "scalar"
        head = f"<b>{esc(var.name)}</b>"
        if var.units:
            from esdtools.core.unit_text import shown
            tidy = shown(var.units)
            head += f"  [{esc(tidy)}]" if tidy == var.units else \
                f"  [{esc(tidy)}]  <span style='color:#888'>(file: {esc(var.units)})</span>"
        lines = [head]
        if self._is_formula(var.name):
            f = self.store.formulas_for(self.info.path).get(var.name, {})
            lines.append(f"A formula: {esc(var.name)} = {esc(f.get('expr', ''))}")
        elif var.long_name:
            lines.append(esc(var.long_name))
        lines.append(f"Dimensions: {'  ·  '.join(dims) or 'none'}")
        lines.append(f"Shape: {shape}")
        if var.lat_name and var.lat_name != var.y_dim:
            kind = {"curvilinear": "curvilinear grid", "unstructured": "unstructured mesh"}.get(
                var.grid, "grid")
            lines.append(f"Coordinates: {esc(var.lat_name)}, {esc(var.lon_name)} ({kind})")
        state = "normal"
        if self.layer.view == "map" and not var.plottable:
            lines.append(f"Can't be mapped: {esc(var.reason)}"
                         + ("; choose Plot as: Section" if var.section_ok else ""))
            state = "warning"
        elif self.layer.view != "map" and not var.section_ok:
            lines.append(f"Can't be drawn: {esc(var.section_reason)}")
            state = "warning"
        if note:
            lines.insert(1, note)                  # (right under the name: seen first)
            if note_state != "normal" and state == "normal":
                state = note_state
        self.var_info.set_text("<br>".join(lines), state)

    # -- the dimension filter ------------------------------------------------
    def _update_dim_filter(self, info: Optional[dm.DatasetInfo]):
        counts = {}
        if info is not None:
            for var in info.variables.values():
                counts[var.dim_group] = counts.get(var.dim_group, 0) + 1
        for key in DIM_FILTER_KEYS:
            n = counts.get(key, 0)
            label = key.replace("-D", "D")             # "2-D" -> "2D"
            self.dim_filter.set_option_text(key, f"{label} ({n})" if n else label)
            self.dim_filter.set_option_visible(key, n > 0)
        groups = sorted((k for k in DIM_FILTER_KEYS if counts.get(k)),
                        key=dm.dim_group_sort_key)
        # Worth offering whenever the file has variables to filter by.
        self.dim_filter.setVisible(bool(groups))
        if self.dim_filter.value() not in ["all"] + groups:
            self.dim_filter.set_value("all")

    def _fill_var_combo(self, current: Optional[str] = None) -> str:
        if self.info is None:
            return ""
        group = self.dim_filter.value() or "all"
        variables = list(self.info.variables.values())
        only = None if group == "all" else [v.name for v in variables if v.dim_group == group]
        return self.var_combo.set_variables(variables, current=current, only=only,
                                            grouped=(group == "all"), usable=self._usable,
                                            category=self._var_category)

    def _on_dim_filter(self, group: str):
        if self.info is None:
            return
        self.dim_filter.set_value(group)
        before = self.layer.variable
        chosen = self._fill_var_combo(current=before)
        if chosen != before:
            self._on_variable_changed()

    def _on_completer(self, value):
        text = value if isinstance(value, str) else value.data()
        self._select_by_name(str(text))

    def _select_by_name(self, text: str):
        text = text.strip()
        if not text or self.info is None:
            return
        names = list(self.info.variables)
        match = text if text in names else next((n for n in names if n.lower() == text.lower()), None)
        if match is None:
            self._set_var_hint(f"No variable named “{esc(text)}” in this file.", "error")
            return
        var = self.info.variables[match]
        ok, why = self._usable(var)
        if not ok:
            hint = " Try Plot as: Section." if self.layer.view == "map" and var.section_ok else ""
            self._set_var_hint(f"{esc(match)} can't be drawn this way ({esc(why)}).{hint}",
                               "error")
            return
        if self.var_combo.findData(match, Qt.UserRole) < 0:
            # Filtered out of the list: show every variable again.
            self.dim_filter.set_value("all")
            self._fill_var_combo(current=match)
        self.var_combo.select_name(match)
        self.search_edit.setText(match)

    def _set_var_hint(self, text: str, state: str = "normal"):
        self.var_hint.setText(text)
        self.var_hint.setVisible(bool(text))
        set_state(self.var_hint, "state", state)
        set_state(self.search_edit, "invalid", state == "error")
