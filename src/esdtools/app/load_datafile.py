"""
load_datafile.py

Load Data's Data file: browsing, typing a path (matches, completion), from
the web or another layer, opening the file in the background, the grid file
of an unstructured mesh, and what the file holds.
"""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.ui.widgets import set_state
from esdtools.app.load_common import (
    BROWSE_FILTER, MAX_DIMS_SHOWN, SETTINGS, _open_error, esc, show_time_bounds,
)


class DataFilePart:
    """LayerEditor's Data file section."""

    # ======================================================================
    # Data file
    # ======================================================================
    def _browse(self):
        settings = QSettings(*SETTINGS)
        start = (os.path.dirname(self.layer.path) if self.layer.path and os.path.exists(self.layer.path)
                 else settings.value("last_dir", os.path.expanduser("~")))
        path, _ = QFileDialog.getOpenFileName(self, "Open data file", str(start),
                                              BROWSE_FILTER)
        if not path:
            return
        settings.setValue("last_dir", os.path.dirname(path))
        from esdtools.core import plot_state
        if plot_state.opens_as_plot(path):
            # A plot, script or notebook: opened as the plot (its layers,
            # map and titles), as Load plot does.
            load = getattr(self.window(), "load_plot_state", None)
            if callable(load):
                load(path)
                return
        self.load_file(path, wait=False)

    # -- From a layer ▾ ------------------------------------------------------------------
    def _others(self) -> list:
        """The other layers read from a file (not formulas of layers)."""
        try:
            layers = list(self.others_source()) if self.others_source is not None else []
        except Exception:                      # noqa: BLE001 - none
            layers = []
        return [o for o in layers if o is not self.layer and o.path and not o.combine]

    def refresh_from_layer(self) -> None:
        """From a layer ▾ greyed while no other layer has a file open."""
        self.from_layer_btn.setEnabled(bool(self._others()))

    @staticmethod
    def _file_name(path: str) -> str:
        return os.path.basename(path.rstrip("/")) or path

    def _fill_from_layer(self):
        """For each other layer with a file, under its name, three choices:
        its file; its file and variable; its file, variable and pre-processing.
        Each also takes that layer's timestep (and keeps in step with it)."""
        menu = self.from_layer_menu
        menu.clear()
        for n, o in enumerate(self._others()):
            if n:
                menu.addSeparator()
            what = f"{o.variable} in {self._file_name(o.path)}" if o.variable \
                else self._file_name(o.path)
            menu.addAction(f"{o.name}  ({what})").setEnabled(False)
            act = menu.addAction("    Open its file")
            act.setToolTip("The same file; choose the variable yourself (this layer's "
                           "stays if the file has it)")
            act.triggered.connect(lambda _c=False, k=o: self.take_file_of(k))
            if o.variable:
                act = menu.addAction(f"    Open its file and variable ({o.variable})")
                act.setToolTip("The same file and variable, at the same timestep, level "
                               "and dimensions")
                act.triggered.connect(lambda _c=False, k=o: self.take_variable_of(k))
                act = menu.addAction("    Open its file and variable, with its pre-processing "
                                     "and plot style")
                act.setToolTip("An exact copy of that layer: also its Pre-process steps "
                               "(units, masks, averages, anomaly …) and its plot style "
                               "(colors, levels …)")
                act.triggered.connect(lambda _c=False, k=o: self.take_variable_of(k, True))

    def _same_time_as(self, other: dm.LayerSpec) -> None:
        """At `other`'s timestep, and kept in step with it (Sync time on)."""
        self.layer.sync_time = True
        blocked = self.sync_switch.blockSignals(True)
        self.sync_switch.setChecked(True)
        self.sync_switch.blockSignals(blocked)
        self.layer.time_index = int(other.time_index)

    def _after_taken(self, other: dm.LayerSpec) -> None:
        """Once the file is open: `other`'s timestep shown, and the layers in
        step with this one told (timeChanged)."""
        # (no variable chosen yet: kept, and used once one is)
        self.apply_time(int(other.time_index))
        self.timeChanged.emit()

    def take_file_of(self, other: dm.LayerSpec) -> None:
        """Open its file: `other`'s file here (this layer's variable stays when
        the file has it), at `other`'s timestep."""
        if not other.path:
            return
        self._same_time_as(other)
        self.load_file(other.path, wait=False)
        self._after_taken(other)

    def take_variable_of(self, other: dm.LayerSpec, everything: bool = False) -> None:
        """Open its file and variable: picked the same way (Plot as, its axes,
        level and other dimensions; a vector's two components), at the same
        timestep. With `everything`, also its Pre-process steps, plot type and
        plot style: an exact copy of `other`."""
        import copy as _copy
        if not other.path or not other.variable:
            return
        lay = self.layer
        lay.variable, lay.v_variable = other.variable, other.v_variable
        lay.view, lay.axes = other.view, _copy.deepcopy(other.axes)
        lay.picks, lay.where = _copy.deepcopy(other.picks), _copy.deepcopy(other.where)
        lay.level_index = other.level_index
        if other.plot_type == "vector" or everything:
            lay.plot_type, lay.vector_style = other.plot_type, other.vector_style
        if everything:
            lay.processing = _copy.deepcopy(other.processing)
            lay.settings.clear()
            lay.settings.update(_copy.deepcopy(other.settings))
            lay.settings.pop("cbar_auto", None)
        self._v_auto = not lay.v_variable
        self.view_seg.set_value(lay.view if lay.view in dm.VIEWS else "map")
        self.view_note.setText(dm.VIEW_NOTES.get(lay.view, ""))
        self.style_seg.set_value(lay.vector_style)
        self._same_time_as(other)
        self.load_file(other.path, wait=False)
        self._after_taken(other)
        if everything:
            self.processingCopied.emit()

    def _find_files(self):
        """Find files…: a file found by what it holds (find_files_dialog.py)."""
        from esdtools.app.find_files_dialog import FindFilesDialog
        folder = os.path.dirname(self.layer.path) if self.layer.path and \
            os.path.exists(self.layer.path) else ""
        dlg = FindFilesDialog(self)
        if folder and not dlg._folder:
            dlg.set_folder(folder)
        if dlg.exec() and dlg.path():
            QSettings(*SETTINGS).setValue("last_dir", os.path.dirname(dlg.path()))
            self.load_file(dlg.path(), wait=False)

    def _from_web(self):
        """From the web…: a listed dataset or an OPeNDAP address (web_data_dialog.py)."""
        from esdtools.app.web_data_dialog import WebDataDialog
        dlg = WebDataDialog(self.layer.path or "", self)
        if dlg.exec() and dlg.address():
            self.load_file(dlg.address(), wait=False)

    def _show_completions(self, names):
        if not names:
            self.path_note.setVisible(False)
            return
        shown = names[:40]
        more = f" … and {len(names) - len(shown)} more" if len(names) > len(shown) else ""
        self.path_note.setText(f"<b>{len(names)} match:</b> "
                               + esc("   ".join(shown)) + esc(more))
        self.path_note.setVisible(True)

    def _show_matches(self):
        """While a pattern is typed: how many files it matches."""
        text = self.path_edit.text().strip()
        if not text or not dm.is_pattern(text):
            self.path_note.setVisible(False)
            return
        try:
            files = dm.expand_pattern(dm.normalize_path(text))
        except dm.DataError as exc:
            self.path_note.setText(esc(str(exc)))
            self.path_note.setVisible(True)
            return
        if not files:
            note = "No files match this pattern yet."
        else:
            names = [os.path.basename(f) for f in files]
            note = (f"<b>{len(files)} file{'s' if len(files) != 1 else ''} match</b>: "
                    + esc(names[0]) + (f" … {esc(names[-1])}" if len(names) > 1 else "")
                    + ". Press Enter to open them as one dataset.")
        self.path_note.setText(note)
        self.path_note.setVisible(True)

    def _on_path_entered(self):
        self.load_file(dm.normalize_path(self.path_edit.text()), wait=False)

    def _on_path_committed(self):
        text = dm.normalize_path(self.path_edit.text())
        # editingFinished fires on every focus change; only act on real edits.
        if text == self._attempted_path:
            return
        self.load_file(text, wait=False)

    def load_file(self, path: str, wait: bool = True):
        """Open `path` for this layer. With `wait` off (a file the user just
        picked or typed), a file not opened yet is opened on a thread of its
        own (ui/background.py), so the window keeps answering meanwhile."""
        path = dm.normalize_path(path)
        self._attempted_path = path
        self.path_edit.setText(path)
        self._show_matches()
        self.layer.path = path
        if not path:
            self.info = None
            self._show_no_file()
            self._refresh_all()
            return
        if not wait and self.store.get(path) is None:
            if self.opening != path:              # (Enter and leaving the box both ask)
                self._open_in_background(path)
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            info, error = self.store.open(path), ""
        except Exception as exc:              # noqa: BLE001 - anything xarray raises
            info, error = None, _open_error(exc)
        finally:
            QApplication.restoreOverrideCursor()
        self._file_opened(path, info, error)

    def _show_busy(self, name: str):
        """Loading `name`: shown at the right of the Data file title until _hide_busy."""
        import time
        self._busy_name = name
        self._busy_since = time.monotonic()
        self.busy_note.setStyleSheet("")          # (the muted look while loading)
        self._tick_busy()
        self.busy_note.setVisible(True)
        self._busy_timer.start()

    def show_file_state(self, state: str, tip: str = "") -> None:
        """Where "Loading…" was: "✓ Loaded" in green once the file is open,
        "✕ Not opened" in red when it couldn't be; nothing without a file.
        The same place and width as the loading note, so nothing moves."""
        if state not in ("loaded", "failed"):
            self.busy_note.setVisible(False)
            return
        ok = state == "loaded"
        color = getattr(T, "SUCCESS" if ok else "DANGER", T.TEXT)
        self.busy_note.setText("\u2713  Loaded" if ok else "\u2715  Not opened")
        self.busy_note.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.busy_note.setToolTip(tip)
        self.busy_note.setVisible(True)

    def _hide_busy(self):
        self._busy_timer.stop()
        self.busy_note.setVisible(False)

    def _busy_width(self) -> int:
        """Room for the longest busy text ("◐  Loading…  999 s")."""
        from PySide6.QtGui import QFontMetrics
        try:
            w = int(QFontMetrics(self.busy_note.font()).horizontalAdvance("◐  Loading…  999 s"))
        except Exception:                      # noqa: BLE001 - a rough width
            w = 0
        return max(w, 0) + 12 if w > 0 else 140

    def _tick_busy(self):
        import time
        secs = int(time.monotonic() - self._busy_since)
        frame = self.BUSY_FRAMES[int(time.monotonic() * 4) % len(self.BUSY_FRAMES)]
        self.busy_note.setText(f"{frame}  Loading…" + (f"  {secs} s" if secs >= 1 else ""))
        self.busy_note.setToolTip(f"Opening {self._busy_name}")

    def show_opening(self, path: str) -> None:
        """`path` being opened (its name in the box, "Loading…" by the title,
        the variables greyed until it is open); "": done."""
        if not path:
            self._hide_busy()
            self.var_combo.setEnabled(True)
            return
        self.path_edit.setText(path)
        self._show_busy(os.path.basename(path.rstrip("/")) or path)
        self.file_info.set_text(f"<b>Opening {esc(os.path.basename(path) or path)}…</b><br>"
                                "Large files and sets of files can take a moment; the "
                                "window keeps working meanwhile.")
        self.var_combo.setEnabled(False)

    def _open_in_background(self, path: str):
        from esdtools.ui import background
        self.opening = path
        self.show_opening(path)

        def done(info, exc):
            if self.opening == path:
                self.opening = ""
                self._hide_busy()
            self.var_combo.setEnabled(True)
            if path != self._attempted_path:
                return                        # another file was asked for since
            self._file_opened(path, info, _open_error(exc) if exc is not None else "")

        background.run(lambda: self.store.open(path), done, name="open-file")

    def _file_opened(self, path: str, info: Optional[dm.DatasetInfo], error: str):
        """What follows opening `path` (or failing to): the summary, the variables."""
        self.info = info
        set_state(self.path_edit, "invalid", info is None)
        name = os.path.basename(path.rstrip("/")) or path
        if info is None:
            self.show_file_state("failed", f"{name} couldn't be opened: {error}")
        else:
            self.show_file_state("loaded", f"{name} is open: {info.n_vars} variables")
        if info is None:
            self.file_info.set_text(f"<b>Could not open this file</b><br>{esc(error)}", "error")
            self._refresh_all()
            if "GrADS descriptor" in error and os.path.isfile(path):
                # Raw binary: describe it once (a .ctl beside it), then open that.
                QTimer.singleShot(0, lambda p=path: self.describe_binary(p))
            return

        QSettings(*SETTINGS).setValue("last_dir", os.path.dirname(path))
        # The dates moved as the layer says (a saved plot), or as the file's are.
        from esdtools.core.steps import calendar
        if calendar.match_file(self.layer, info):
            self.timeAxisChanged.emit(info.path)
        from esdtools.core.steps import coords
        coords.match_file(self.layer, info)
        if coords.picked(self.layer.processing or {}):
            coords.match_coords(self.layer, info)
        self._show_file_summary(info)
        show_time_bounds(self.bounds_row, info)
        self._match_grid_file(info)
        self._show_grid_file(info)
        self._update_dim_filter(info)
        self._fill_var_combo(current=self.layer.variable)
        self.completer.model().setStringList(list(info.variables))
        self._refresh_all()

    # -- the grid file: an unstructured mesh's cells (core/grid_file.py) -------------
    def _match_grid_file(self, info) -> None:
        """The grid file the layer says (a saved plot), or the file's own."""
        if info is None:
            return
        want = str(self.layer.grid_file or "")
        if not want:
            if info.grid_file:                 # (another layer of the file gave it one)
                self.layer.grid_file = info.grid_file
            return
        if want == (info.grid_file or ""):
            return
        from esdtools.core import grid_file as GF
        try:
            GF.attach(info, want)
        except Exception:                      # noqa: BLE001 - as the file is, then
            pass

    def _show_grid_file(self, info) -> None:
        """The grid row: for a file with a dimension that could be a mesh's
        cells (more than one variable on it, or a mesh already)."""
        from esdtools.core import grid_file as GF
        if info is None:
            self.grid_row.setVisible(False)
            return
        mesh = any(v.grid == "unstructured" for v in info.variables.values())
        long_1d = any(len(v.dims) >= 1 and v.time_dim != v.dims[-1]
                      and not v.plottable and v.size_of(v.dims[-1]) >= 100
                      for v in info.variables.values())
        self.grid_row.setVisible(bool(mesh or long_1d or info.grid_file))
        if info.grid_file:
            words = GF.describe(info)
        elif getattr(info, "mesh_note", ""):
            words = "This file is a mesh: " + info.mesh_note
        else:
            own = next((v for v in info.variables.values() if v.grid == "unstructured"), None)
            corners = GF.corners_for(info, own) if own is not None else None
            words = ("Cells: their corners from this file" if corners is not None else
                     "Cells drawn as triangles between their centres: a grid file gives "
                     "their real shapes" if mesh else
                     "No latitude and longitude for the cells: a grid file can give them")
        self.grid_note.setText(words)
        self.grid_clear.setVisible(bool(info.grid_file))

    def _pick_grid_file(self):
        settings = QSettings(*SETTINGS)
        start = (os.path.dirname(self.layer.path) if self.layer.path
                 and os.path.exists(self.layer.path)
                 else settings.value("last_dir", os.path.expanduser("~")))
        path, _ = QFileDialog.getOpenFileName(
            self, "Grid file (the mesh's cells)", str(start),
            "Grid files (*.nc *.nc4 *.cdf *.h5 *.g *.exo *.grid *.scrip);;All files (*)")
        if path:
            self._set_grid_file(path)

    def _set_grid_file(self, path: str) -> bool:
        """Draw this file's mesh with the cells of `path` ("": its own)."""
        if self.info is None:
            return False
        from esdtools.core import grid_file as GF
        try:
            if path:
                note = GF.attach(self.info, path)
            else:
                GF.detach(self.info)
                note = ""
        except GF.GridError as exc:
            self.grid_note.setText(f"<span style='color:{T.DANGER}'>{esc(str(exc))}</span>")
            return False
        # Every layer of the file: the same grid file (kept with each, for a
        # saved plot).
        layers = [self.layer]
        try:
            layers += [o for o in self._others() if o.path == self.layer.path]
        except Exception:                      # noqa: BLE001
            pass
        for layer in layers:
            layer.grid_file = path
        self._show_grid_file(self.info)
        if note:
            self.grid_note.setText(note)
        self._fill_var_combo(current=self.layer.variable)
        self._on_variable_changed()
        self.timeAxisChanged.emit(self.info.path)       # (the other layers of the file)
        return True

    def describe_binary(self, path: str) -> bool:
        """Raw binary: its layout described (app/binary_dialog.py) and saved as
        a GrADS descriptor beside it, which is then opened."""
        from esdtools.app.binary_dialog import BinaryDialog
        dlg = BinaryDialog(path, self)
        if dlg.exec() and dlg.ctl_path:
            self.load_file(dlg.ctl_path, wait=False)
            return True
        return False

    def _on_time_bounds(self, on: bool):
        if self.info is None:
            return
        self.info.set_time_from_bounds(on)
        show_time_bounds(self.bounds_row, self.info)
        self.timeAxisChanged.emit(self.info.path)

    def time_axis_changed(self):
        """The file's time axis changed (here or on another layer of the file)."""
        if self.info is not None:
            show_time_bounds(self.bounds_row, self.info)
        self._time_filled_for = None
        self._refresh_all()

    def _show_no_file(self):
        self.show_file_state("")
        self.file_info.set_text("No file loaded yet.<br>Pick one with the folder button, "
                                "or type a path and press Enter.")

    def _show_file_summary(self, info: dm.DatasetInfo):
        dims = list(info.dims.items())
        shown = ", ".join(f"{esc(k)}: {v}" for k, v in dims[:MAX_DIMS_SHOWN])
        if len(dims) > MAX_DIMS_SHOWN:
            shown += f", and {len(dims) - MAX_DIMS_SHOWN} more"
        lines = [f"Variables: {info.n_vars}", f"Dimensions: {shown}",
                 f"Format: {esc(info.format)}"]
        note = ""
        try:
            note = str(info.dataset.attrs.get("reader_note", "") or "")
        except Exception:                     # noqa: BLE001 - only a note
            pass
        from esdtools.core.web_data import is_web
        if is_web(info.path):
            lines.append("On the web: only what you plot is downloaded (a time mean reads "
                         "every step it covers).")
        if dm.in_pieces(info.dataset):
            lines.append("Read in pieces (dask): time means use several cores.")
        state = "normal"
        if not info.times_decoded:
            lines.append("Times could not be decoded, so raw values are shown.")
            state = "warning"
        if not info.plottable_names():
            lines.append("Nothing in this file can be drawn as a map.")
            state = "warning"
        if note:
            lines.append(esc(note))
            state = "warning"
        self.file_info.set_text("<br>".join(lines), state)
