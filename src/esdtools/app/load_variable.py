"""
load_variable.py

Load Data's Variable: the variables listed (a formula among them), picked,
and what changes with them.
"""
from __future__ import annotations

from typing import Optional

from esdtools.core import data_model as dm
from esdtools.app.load_common import esc


class VariablePart:
    """LayerEditor's Variable section."""

    # ======================================================================
    # Variable
    # ======================================================================
    def _current_var(self) -> Optional[dm.VarInfo]:
        if self.info is None:
            return None
        return self.info.variables.get(self.layer.variable)

    def _refresh_all(self):
        """Bring every section in line with the file and variable."""
        if self.info is None:
            blocked = self.var_combo.blockSignals(True)
            self.var_combo.clear()
            self.var_combo.blockSignals(blocked)
            self.completer.model().setStringList([])
            self._update_dim_filter(None)
        self.var_combo.set_placeholder("Select a variable…" if self.info is not None
                                       else "Load a file first")
        self.var_combo.setEnabled(self.info is not None)
        self.search_edit.setEnabled(self.info is not None)
        self.same_card.setEnabled(self.info is not None)
        if self.info is None:
            self.new_card.setChecked(True)
        self._on_variable_changed()
        from esdtools.core import features
        self.analyse_btn.setEnabled(features.analysis_enabled() and self.info is not None
                                    and bool(self.layer.variable))
        if not features.analysis_enabled():
            self.analyse_btn.setToolTip(features.ANALYSIS_NOTE)
        self.formula_btn.setEnabled(self.info is not None)

    # -- formulas ----------------------------------------------------------------------
    def _is_formula(self, name: str) -> bool:
        get = getattr(self.store, "formulas_for", None)
        return bool(self.info is not None and get is not None and name in get(self.info.path))

    def _formula(self):
        """"Formula…": make one (or change the one chosen) and choose it."""
        if self.info is None:
            return
        from esdtools.ui.formula_dialog import FormulaDialog
        current = self.layer.variable if self._is_formula(self.layer.variable) else ""
        dlg = FormulaDialog(self.store, self.info.path, self, name=current)
        if not dlg.exec():
            return
        self.variables_changed(select=dlg.made or None)
        self.formulasChanged.emit(self.info.path)

    def variables_changed(self, select: Optional[str] = None):
        """The file's variables changed (a formula made, changed or removed)."""
        if self.info is None:
            return
        info = self.store.get(self.info.path) or self.info
        self.info = info
        self._update_dim_filter(info)
        self.completer.model().setStringList(list(info.variables))
        want = select or self.layer.variable
        if select and self.dim_filter.value() != "all":
            self.dim_filter.set_value("all")
        chosen = self._fill_var_combo(current=want)
        if select:
            self.var_combo.select_name(select)
        if chosen != self.layer.variable or select:
            self._on_variable_changed()
        else:
            self._update_var_info(self._current_var())

    def _on_variable_changed(self, *_):
        name = self.var_combo.current_name() if self.info is not None else ""
        if self.info is not None:
            self.layer.variable = name
        var = self._current_var()
        if not self.search_edit.hasFocus():
            self.search_edit.setText(name)
        self._show_series_views(var)
        if (self.info is not None and self.layer.view == "map" and var is not None
                and not var.plottable and dm.series_dim(var)):
            # One dimension (a time series): a line plot, at once.
            dm.set_series_view(self.layer, var, "line")
            self._show_series_views(var)
            self._fill_var_combo(current=name)
            self._set_var_hint(f"“{esc(name)}” has one dimension "
                               f"({esc(dm.series_dim(var))}), so Plot as switched to Line "
                               "plot.", "warning")
        elif (self.info is not None and self.layer.view == "map" and var is not None
                and not var.plottable and self._usable(var)[0]):
            # No latitude and longitude found for it, but the file has
            # variables on its grid that can be: they are picked below.
            self._set_var_hint(f"No latitude and longitude were found for “{esc(name)}”: "
                               "choose them below, from the file's variables on its grid.",
                               "warning")
        elif (self.info is not None and self.layer.view == "map" and var is not None
                and not var.plottable and var.section_ok):
            # Picked from "Section / Hovmöller only": it isn't unusable, it
            # just needs a different Plot as, so switch there instead of
            # leaving a chosen variable looking broken.
            self.view_seg.set_value("section")
            self.view_note.setText(dm.VIEW_NOTES.get("section", ""))
            self.layer.view = "section"
            if self.layer.plot_type == "vector":
                self.layer.plot_type = "filled"
            self._fill_var_combo(current=name)
            self._set_var_hint(f"“{esc(name)}” can't be a map, so Plot as switched to "
                               "Section.", "warning")
        else:
            self._set_var_hint("")
        self._update_var_info(var)
        self._sync_coords_row(var)
        self._run_check(var)
        is_formula = var is not None and self._is_formula(var.name)
        self.formula_btn.setText("Change formula" if is_formula else "Formula")
        self._refresh_time(var)
        self._refresh_level(var)
        self._refresh_dims(var)
        dm.auto_dots(self.layer, var)          # (stations: dots, the first time)
        self._refresh_plot_types(var)
        self._refresh_vector(var)
        self._auto_hatch_only(var)
        self.changed.emit()
