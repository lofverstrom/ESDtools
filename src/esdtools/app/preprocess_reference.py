"""
preprocess_reference.py

The Pre-process page's anomaly from a file (Anomaly › Field): the
reference file and variable, its own steps, and a climatology made from it.
"""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QGridLayout, QLabel, QLineEdit, QWidget

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.ui import theme as T
from esdtools.ui.widgets import GhostButton, InfoPanel
from esdtools.ui.widgets import flexible_combo
from esdtools.app.preprocess_common import MASK_COMBO_MAX_W, _rows_html


class ReferencePart:
    """PreprocessPage's reference field (an anomaly from a file)."""

    def _build_reference_box(self) -> QWidget:
        from esdtools.core import reference as R
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(3, 1)
        self.ref_file = QLineEdit()
        self.ref_file.setFixedHeight(T.CTRL_H)
        self.ref_file.setPlaceholderText("This layer's file")
        self.ref_file.setToolTip("The file the field to subtract is in (a climatology, "
                                 "another run...). Empty: this layer's own file.")
        self.ref_file.editingFinished.connect(self._on_ref_file)
        browse = GhostButton("Browse", "folder")
        browse.clicked.connect(self._browse_ref)
        grid.addWidget(QLabel("File"), 0, 0)
        grid.addWidget(self.ref_file, 0, 1, 1, 3)
        grid.addWidget(browse, 0, 4)
        self.ref_var = QComboBox()
        self.ref_var.setFixedHeight(T.CTRL_H)
        self.ref_var.setMinimumWidth(220)
        self.ref_var.currentIndexChanged.connect(self._on_ref_var)
        flexible_combo(self.ref_var, 300)
        self.ref_var.setMaximumWidth(MASK_COMBO_MAX_W)      # as the Mask's Variable
        grid.addWidget(QLabel("Variable"), 1, 0)
        grid.addWidget(self.ref_var, 1, 1, 1, 2)
        self.ref_match = QComboBox()
        self.ref_match.setFixedHeight(T.CTRL_H)
        for key, text in R.MATCHES.items():
            self.ref_match.addItem(text, key)
        self.ref_match.setToolTip(
            "Which of its steps goes with this timestep. Automatically: a 12-step "
            "climatology by month, a time series by the nearest date, a single field for "
            "every step.")
        self.ref_match.currentIndexChanged.connect(lambda _i: self._on_ref_match())
        flexible_combo(self.ref_match, 220)
        grid.addWidget(QLabel("Its step"), 2, 0)
        grid.addWidget(self.ref_match, 2, 1, 1, 2)
        self.make_clim = GhostButton("Make a monthly climatology from this data", "calendar")
        self.make_clim.setToolTip(
            "Work out the mean of each calendar month over every year of this layer's "
            "variable, once, and save it as a NetCDF file (next to the data unless you "
            "choose otherwise). That file is then the field to subtract: it is read "
            "quickly every time, instead of the whole record being averaged again.")
        self.make_clim.clicked.connect(self._make_climatology)
        grid.addWidget(self.make_clim, 3, 1, 1, 4, Qt.AlignLeft)
        self.ref_steps_btn = GhostButton("Its own steps", "sliders")
        self.ref_steps_btn.setToolTip(
            "Pre-process the field to subtract as a layer is: its units, scale and offset, "
            "masks, region, a time mean (e.g. the mean of 1981–2010 of a long run) ... "
            "It is then subtracted as it comes out, so its units must match this layer's "
            "(said under the plot when they don't).")
        self.ref_steps_btn.clicked.connect(self._edit_ref_steps)
        grid.addWidget(QLabel("Steps"), 4, 0)
        grid.addWidget(self.ref_steps_btn, 4, 1, Qt.AlignLeft)
        self.ref_steps_note = QLabel("")
        self.ref_steps_note.setObjectName("Muted")
        self.ref_steps_note.setWordWrap(True)
        grid.addWidget(self.ref_steps_note, 4, 2, 1, 3)
        self.ref_note = QLabel("")
        self.ref_note.setObjectName("Muted")
        self.ref_note.setWordWrap(True)
        grid.addWidget(self.ref_note, 5, 1, 1, 4)
        # What the field is, in its file and as it is subtracted (core/reference.py).
        self.ref_info = InfoPanel("datafile")
        grid.addWidget(self.ref_info, 6, 0, 1, 5)
        self.ref_box = box
        box.setVisible(False)
        return box

    def _sync_reference(self, spec, var, p):
        from esdtools.core import reference as R  # noqa: F401
        self.ref_box.setVisible(p["anomaly"] == "field")
        self.ref_file.setText(p.get("ref_file") or "")
        self._fill_ref_vars(p.get("ref_file") or spec.path, p.get("ref_var") or spec.variable)
        self.ref_match.setCurrentIndex(max(0, self.ref_match.findData(p.get("ref_match"))))
        self.make_clim.setEnabled(bool(var is not None and var.time_dim))
        self._show_ref_note()

    def _fill_ref_vars(self, path: str, current: str):
        blocked = self.ref_var.blockSignals(True)
        self.ref_var.clear()
        try:
            info = self.store.open(path) if path else None
        except Exception as exc:              # noqa: BLE001 - shown in the list
            self.ref_var.addItem(f"Couldn't open the file: {exc}", "")
            info = None
        if info is not None:
            from esdtools.core import reference as R
            spec, mine = self._spec(), self._var()
            section = spec is not None and mine is not None and R.is_section(spec)
            for name, var in info.variables.items():
                # A section or Hovmöller: the variables with its axes (of any
                # number of dimensions); a map: those on a map.
                if not (R.fits_section(spec, mine, var) if section else var.plottable):
                    continue
                dims = " × ".join(f"{d} {n}" for d, n in zip(var.dims, var.shape, strict=True))
                self.ref_var.addItem(f"{name}   ({dims})", name)
        i = self.ref_var.findData(current) if current else -1
        self.ref_var.setCurrentIndex(max(0, i))
        self.ref_var.blockSignals(blocked)

    def _show_ref_note(self):
        """Which step of the reference this timestep uses (or what's wrong)."""
        from esdtools.core import reference as R
        spec, var = self._spec(), self._var()
        if spec is None or var is None or not self.ref_box.isVisible():
            return
        p = P.settings(spec.processing)
        try:
            path = p.get("ref_file") or spec.path
            rinfo = self.store.open(path)
            name = p.get("ref_var") or spec.variable
            rvar = rinfo.variables.get(name)
            if rvar is None:
                self.ref_note.setText(f"There is no {name} in that file.")
                self.ref_info.set_text(f"There is no {html.escape(name)} in that file.",
                                       "warning")
                return
            if R.is_section(spec):
                _spec, how = R.section_reference_spec(spec, var, self.store.open(spec.path),
                                                      rinfo, rvar, p)
            else:
                _sel, how = R.selection(spec, var, self.store.open(spec.path), rinfo, rvar,
                                        p.get("ref_match") or "auto")
            units = f" Its units: {rvar.units}." if rvar.units and rvar.units != var.units \
                else ""
            own = R.describe_own_steps(p)
            self.ref_steps_note.setText(
                f"Its own: {own}. It is subtracted as they leave it." if own else
                "None: it is read as it is, and takes this layer's units step.")
            if own and P.settings(R.own_steps(p)).get("time_mean", "none") != "none":
                how = "the time mean set in its own steps"
            self.ref_note.setText(f"This timestep takes {how} of {name}.{units}")
            in_file, used = R.describe_field(spec, var, self.store.open(spec.path), rinfo,
                                             rvar, p)
            bad = any(k == "Can't be used" or "can't be subtracted" in t for k, t in used)
            self.ref_info.set_text(_rows_html([("", "<b>The field</b>")] + in_file
                                              + [("", "<b>As subtracted at this step</b>")]
                                              + used), "warning" if bad else "normal")
        except Exception as exc:              # noqa: BLE001 - said on the page
            self.ref_note.setText(f"Can't use it: {exc}")
            self.ref_info.set_text(f"Can't use it: {html.escape(str(exc))}", "warning")

    def _on_ref_match(self):
        """How its step is chosen: its own steps follow (core/reference.py,
        steps_for_match): By month makes a long series its monthly climatology,
        a date or step number takes away a time mean of its own."""
        from esdtools.core import reference as R
        if self._syncing:
            return
        match = self.ref_match.currentData() or "auto"
        self._put("ref_match", match)
        spec = self._spec()
        rvar = self._ref_var()
        if spec is not None and rvar is not None:
            p = P.settings(spec.processing)
            own = R.own_steps(p)
            new = R.steps_for_match(match, rvar, own)
            if new != own:
                self._put("ref_processing", new)
        self._show_ref_note()

    def _ref_var(self):
        """The field to subtract's VarInfo, or None."""
        spec = self._spec()
        if spec is None:
            return None
        p = P.settings(spec.processing)
        try:
            rinfo = self.store.open(p.get("ref_file") or spec.path)
        except Exception:                      # noqa: BLE001 - said in the note
            return None
        return rinfo.variables.get(p.get("ref_var") or spec.variable)

    def _edit_ref_steps(self):
        """Its own steps…: the field to subtract's Pre-process steps, in a
        window of their own (app/reference_steps_dialog.py)."""
        from esdtools.app.reference_steps_dialog import ReferenceStepsDialog
        from esdtools.core import reference as R
        spec, var = self._spec(), self._var()
        if spec is None or var is None:
            return
        p = P.settings(spec.processing)
        try:
            path = p.get("ref_file") or spec.path
            rinfo = self.store.open(path)
            name = p.get("ref_var") or spec.variable
            rvar = rinfo.variables.get(name)
            if rvar is None:
                raise ValueError(f"there is no {name} in that file")
            made = R.section_reference_spec if R.is_section(spec) else R.reference_spec
            ref_spec, _how = made(spec, var, self.store.open(spec.path), rinfo, rvar, p)
        except Exception as exc:              # noqa: BLE001 - said on the page
            self.ref_note.setText(f"Can't open the field to subtract: {exc}")
            return
        dialog = ReferenceStepsDialog(self.store, ref_spec, spec.name, self)
        if dialog.exec() and dialog.steps() is not None:
            own = dialog.steps()
            self._put("ref_processing", own)
            # How its step is chosen follows a time mean of its own (one field, or
            # by month for a monthly climatology).
            match = R.match_for_steps(own, p.get("ref_match") or "auto")
            if match != (p.get("ref_match") or "auto"):
                self._put("ref_match", match)
                self.ref_match.blockSignals(True)
                self.ref_match.setCurrentIndex(max(0, self.ref_match.findData(match)))
                self.ref_match.blockSignals(False)
            self._show_ref_note()

    def _on_ref_file(self):
        if self._syncing:
            return
        spec = self._spec()
        if spec is None:
            return
        path = dm.normalize_path(self.ref_file.text())
        self._put("ref_file", "" if path == spec.path else path)
        self._syncing = True
        try:
            self._fill_ref_vars(path or spec.path, spec.variable)
        finally:
            self._syncing = False
        self._on_ref_var(self.ref_var.currentIndex())

    def _on_ref_var(self, _i: int):
        if self._syncing:
            return
        spec = self._spec()
        name = self.ref_var.currentData() or ""
        self._put("ref_var", "" if spec is not None and name == spec.variable
                  and not P.settings(spec.processing).get("ref_file") else name)
        self._show_ref_note()

    def _browse_ref(self):
        from esdtools.app.load_common import FILE_FILTER
        path, _ = QFileDialog.getOpenFileName(self, "The file with the field to subtract", "",
                                              FILE_FILTER)
        if path:
            self.ref_file.setText(path)
            self._on_ref_file()

    def _make_climatology(self):
        """A monthly climatology of this layer's variable, worked out once and
        saved; then used as the field to subtract."""
        from PySide6.QtWidgets import QApplication

        from esdtools.core import reference as R
        spec, var = self._spec(), self._var()
        if spec is None or var is None:
            return
        start = R.climatology_path(spec.path, spec.variable)
        path, _ = QFileDialog.getSaveFileName(self, "Save the monthly climatology", start,
                                              "NetCDF (*.nc)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            R.write_monthly_climatology(self.store.open(spec.path), spec.variable, path)
        except Exception as exc:              # noqa: BLE001 - said on the page
            self.ref_note.setText(f"Couldn't make the climatology: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.ref_file.setText(path)
        self._put("ref_file", path)
        self._syncing = True
        try:
            self._fill_ref_vars(path, spec.variable)
            self.ref_match.setCurrentIndex(max(0, self.ref_match.findData("month")))
        finally:
            self._syncing = False
        self._put("ref_var", spec.variable)
        self._put("ref_match", "month")
        self._show_ref_note()
