"""
window_plots.py

MainWindow's plots (a mixin): Save and Load a whole plot (.pstudio), the
examples, scripts written and read back, and data that is only a temporary
copy (from Climate Analysis).
"""
from __future__ import annotations

import copy
import os
from typing import Dict, List

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import (QFileDialog, QMessageBox)

from esdtools import __version__ as APP_VERSION  # (window.APP_VERSION)
from esdtools.core import settings as prefs

from esdtools.core import cli
from esdtools.core import perf
from esdtools.core import plot_state
from esdtools.app.load_common import SETTINGS
from esdtools.ui.widgets import confirm

from esdtools.app.loading_plot import LoadingPlot, _esc


class WindowPlots:
    """Saving and opening whole plots, scripts, examples and temporary data."""

    # -- Plot states: save and open a whole plot -----------------------------------------
    def save_plot_state(self, kind: str = "pstudio", path: str = ""):
        """Save the plot as `kind`: "pstudio" (the plot file), "py_simple" (a
        short Python script, for learning), "ipynb" (the short script as a
        Jupyter notebook, a cell per step) or "py" (an advanced script: an
        exact copy, which Load… opens again). `path` skips the file window."""
        kind = kind if kind in plot_state.KINDS else "pstudio"
        words, filt, ext = plot_state.KINDS[kind]
        as_script = kind in ("py", "py_simple", "ipynb", "py_esd", "ipynb_esd")
        if not self.keep_temporary_data("script" if as_script else "plot"):
            return
        settings = QSettings(*SETTINGS)
        folder = str(settings.value("state_dir", "") or settings.value("last_dir", "") or "")
        if not path:
            name = {"py_simple": "plot_simple", "ipynb": "plot_notebook", "py_esd": "plot_esd",
                    "ipynb_esd": "plot_esd_notebook"}.get(kind, "plot")
            path, _ = QFileDialog.getSaveFileName(
                self, f"Save plot as {words}", os.path.join(folder, f"{name}.{ext}"), filt)
        if not path:
            return
        if not path.lower().endswith("." + ext):
            path += "." + ext
        settings.setValue("state_dir", os.path.dirname(path))
        tools = self.tool_states()
        if as_script:                            # (pictures: in the .pstudio only)
            tools.pop("snapshots", None)
        doc = plot_state.make(self.layers, self.plot_page.map_state() or {},
                              self.plot_page.figure_state(), path, APP_VERSION,
                              tools=tools,
                              private=bool(prefs.get("private_paths")))
        try:
            if as_script:
                # finishes on a worker thread
                self._write_script(path, doc, simple=kind == "py_simple",
                                   notebook=kind in ("ipynb", "ipynb_esd"),
                                   esd=kind in ("py_esd", "ipynb_esd"))
                return
            plot_state.write(path, doc)
        except Exception as exc:                  # noqa: BLE001 - shown to the user
            QMessageBox.warning(self, "Save plot", f"Couldn't save the plot:\n{exc}")
            return
        self._mark_saved(path)
        self._last_save_ok = True
        self.statusBar().showMessage(f"Plot saved to {path}", 6000)

    # -- data that is only a temporary copy (from Climate Analysis) -----------------
    def temporary_layers(self) -> Dict[str, List[int]]:
        """{temporary file: the layers using it}: results from Climate Analysis
        that came across as hand-over copies (core/bridge.is_handover)."""
        from esdtools.core import bridge
        out: Dict[str, List[int]] = {}
        for i, spec in enumerate(self.layers):
            if spec.path and bridge.is_handover(spec.path):
                out.setdefault(spec.path, []).append(i)
        return out

    def ask_temporary(self, what: str, names: List[str]) -> str:
        """Saving a plot or script whose data is a temporary copy: "keep" (save
        the data as NetCDF first), "anyway" (save it as it is) or "cancel"."""
        box = QMessageBox(self)
        box.setWindowTitle(f"Save {what}: some data is temporary")
        box.setIcon(QMessageBox.Warning)
        listed = "".join(f"<li>{_esc(n)}</li>" for n in names)
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"These layers show results from Climate Analysis that came across as "
            f"<b>temporary copies</b>:<ul>{listed}</ul>The system may delete temporary "
            f"files at any time; the saved {what} would then not find its data.<br><br>"
            "Save the data as a NetCDF file of yours first?")
        keep = box.addButton("Save data as NetCDF, then " + what, QMessageBox.AcceptRole)
        anyway = box.addButton(f"Save {what} only", QMessageBox.DestructiveRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        keep.setToolTip("Choose where the data goes (a NetCDF file); the layers then use "
                        f"that file, and the {what} points to it")
        anyway.setToolTip(f"Save the {what} pointing at the temporary copy: fine for now, "
                          "but it may stop working once the system clears its temporary files")
        box.setDefaultButton(keep)
        box.exec()
        clicked = box.clickedButton()
        return "keep" if clicked is keep else "anyway" if clicked is anyway else "cancel"

    def keep_temporary_data(self, what: str = "plot", choose=None) -> bool:
        """Before a plot or script is saved: data that is only a temporary copy
        is, if the user agrees, saved as NetCDF and the layers moved onto it.
        False: don't save (cancelled). `choose(temp_path) -> new path or ""`
        picks where each goes (a save dialog by default)."""
        import shutil
        temporary = self.temporary_layers()
        if not temporary:
            return True
        names = [f"{self.layers[i].name} ({os.path.basename(path)})"
                 for path, idx in temporary.items() for i in idx]
        answer = self.ask_temporary(what, names)
        if answer == "cancel":
            return False
        if answer == "anyway":
            return True
        from esdtools.core import bridge
        settings = QSettings(*SETTINGS)
        folder = str(settings.value("last_dir", "") or os.path.expanduser("~"))
        if choose is None:
            def choose(temp):
                path, _ = QFileDialog.getSaveFileName(
                    self, "Save the data as NetCDF",
                    os.path.join(folder, bridge.keep_name(temp)), "NetCDF (*.nc)")
                return path
        for temp, idx in temporary.items():
            target = choose(temp)
            if not target:
                return False                      # cancelled: nothing is saved
            if not target.lower().endswith(".nc"):
                target += ".nc"
            try:
                shutil.copy2(temp, target)
            except OSError as exc:
                QMessageBox.warning(self, "Save the data", f"Couldn't save {target}:\n{exc}")
                return False
            for i in idx:
                self.layers[i].path = target
                self.editors[i].load_file(target)
                self._refresh_item(self.editors[i])
        self.statusBar().showMessage("The data is saved as NetCDF; the layers use it now.",
                                     8000)
        return True

    def _write_script(self, path: str, doc, simple: bool = False, notebook: bool = False,
                      esd: bool = False):
        """The plot as a runnable Python script: the advanced one
        (export_code.py), with `simple` the short one for learning
        (simple_code.py), or with `notebook` that one as a Jupyter notebook
        (notebook_code.py); with `esd` the plot as calls to ESD tools itself
        (esd_code.py), a script or (with `notebook`) a notebook. Drawing the figure once to record it takes a
        moment, so that happens on the Plot page's worker thread; the window
        stays responsive."""
        from esdtools.export import export_code, notebook_code, simple_code
        page = self.plot_page
        if page.map_panel is None:
            raise RuntimeError("the map isn't available (Cartopy or Projection Studio missing)")
        page.set_layers(self.layers, self.store, wait=True)   # the data exactly as it stands
        # A Section, Hovmöller or line: the script using ESD tools draws it
        # exactly; the others are written by export/section_code.py (xarray
        # and matplotlib, close to the plot), the advanced one with the plot's
        # settings at its end so Load opens it again.
        section = page._kind != "map"
        size = page.view.canvas.size() if page.view is not None else None
        aspect = size.height() / max(1, size.width()) if size is not None else 0.65
        # Everything the script needs is taken now; the worker only reads it.
        args = (copy.deepcopy(page.map_state()), list(self.layers), list(page._shown()),
                copy.deepcopy(page.figure_options()), self.store, doc, 10.0,
                round(10.0 * aspect, 2), APP_VERSION)
        panel = page.panel_snapshot() if esd else None
        if esd and panel is None:
            raise RuntimeError("there is nothing on the map to write yet")

        private = bool(prefs.get("private_paths"))

        def work():
            from esdtools.core import private_paths
            with perf.job(f"export script {os.path.basename(path)}"), \
                    private_paths.writing(path, on=private, notebook=notebook):
                if esd:
                    from esdtools.export import esd_code
                    from esdtools.render import map_render as mr
                    title = " · ".join(mr.title_texts(args[3]))
                    text = (esd_code.notebook(panel, APP_VERSION, title) if notebook
                            else esd_code.script(panel, doc, APP_VERSION, title))
                elif section:
                    from esdtools.export import section_code
                    _state, layers, shown, opts, store, _doc, w_in, h_in, version = args
                    if notebook:
                        text = section_code.notebook(layers, shown, opts, store, version,
                                                     w_in, h_in)
                    else:
                        text = section_code.script(
                            layers, shown, opts, store, version, w_in, h_in,
                            state_lines=None if simple else plot_state.state_block(doc))
                elif simple or notebook:
                    state, layers, shown, opts, store, _doc, w_in, h_in, version = args
                    make = notebook_code.notebook if notebook else simple_code.script
                    text = make(state, layers, shown, opts, store, w_in, h_in, version)
                else:
                    text = export_code.script(*args)
            if not notebook:
                text = private_paths.finish(text)   # HERE: the script's folder, when used
            tmp = path + ".part"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, path)

        def done(_result, error):
            page.saving_done(os.path.basename(path))
            if error is not None:
                QMessageBox.warning(self, "Save plot", f"Couldn't write the script:\n{error}")
            else:
                what = ("Jupyter notebook" if notebook else
                        "Simple Python script" if simple else "Python script") + \
                    (" using ESD tools" if esd else "")
                self.statusBar().showMessage(f"{what} saved to {path}", 6000)

        page.saving_started(os.path.basename(path))
        page.jobs.submit(work, done)

    def open_plot_state(self, kind: str = ""):
        """Open a plot file: "pstudio", "py", or "" for either; "example":
        one of the examples (open_example)."""
        if kind == "example":
            return self.open_example()
        settings = QSettings(*SETTINGS)
        folder = str(settings.value("state_dir", "") or settings.value("last_dir", "") or "")
        if kind in plot_state.KINDS:
            words, filt, _ext = plot_state.KINDS[kind]
            title, filters = f"Load {words}", filt + ";;All files (*)"
        else:
            title, filters = "Load plot", plot_state.FILE_FILTER
        path, _ = QFileDialog.getOpenFileName(self, title, folder, filters)
        if path:
            self.load_plot_state(path)

    def open_example(self):
        """Start from an example (app/example_gallery.py): loaded as a saved
        plot is, but Save and Export still start in the folder they did (not
        the examples'). True once loaded."""
        from esdtools.app.example_gallery import ExampleGallery
        dlg = ExampleGallery(self)
        if not dlg.exec() or not dlg.chosen:
            return None
        settings = QSettings(*SETTINGS)
        kept = settings.value("state_dir", "")
        try:
            return self.load_plot_state(dlg.chosen)
        finally:
            settings.setValue("state_dir", kept or "")

    def load_plot_state(self, path: str):
        """Open a saved plot; True once it is loaded (None if not). A window
        says what is being restored meanwhile (LoadingPlot)."""
        tool_states: dict = {}
        name = os.path.basename(path)
        from esdtools.core import script_import
        if script_import.is_script(path) and not plot_state.is_plot_script(path):
            # A script or notebook made elsewhere: read (never run) for the
            # plot it makes (core/script_import.py).
            return self.import_script(path)
        with LoadingPlot(self, name) as busy:
            busy.step(f"Reading {name}…")
            try:
                layers, map_state, figure, warnings = plot_state.read(path, tools=tool_states)
            except plot_state.StateError as exc:
                busy.close()
                QMessageBox.warning(self, "Load plot", str(exc))
                return
        if not layers:
            layers = [self._new_spec(name="Layer 1")]
        if any(not spec.is_empty() for spec in self.layers) and not confirm(
                self, "Load plot", "Loading a plot replaces the layers you have now.",
                yes="Load plot", kind="Dark"):
            return
        with LoadingPlot(self, name, steps=len(layers) + 3) as busy:
            return self._restore_plot(path, layers, map_state, figure, warnings,
                                      tool_states, busy)

    def import_script(self, path: str):
        """A Python script or notebook made outside ESD tools: what it draws,
        read without running it, shown first (ScriptImportDialog); then
        built as layers, map and titles. True once built."""
        from PySide6.QtWidgets import QDialog
        from esdtools.core import script_import as SI
        from esdtools.app.script_import_dialog import ScriptImportDialog
        name = os.path.basename(path)
        try:
            reading = SI.read_file(path)
        except Exception as exc:               # noqa: BLE001 - said, never a crash
            QMessageBox.warning(self, "Load", f"Couldn't read {name}: {exc}")
            return None
        dlg = ScriptImportDialog(reading, name, self)
        if dlg.exec() != QDialog.Accepted or not reading.layers:
            return None
        if any(not spec.is_empty() for spec in self.layers) and not confirm(
                self, "Build the plot", "Building this plot replaces the layers you have now.",
                yes="Build the plot", kind="Dark"):
            return None
        with LoadingPlot(self, name, steps=2 * len(reading.layers) + 3) as busy:
            layers, warnings = [], []
            for i, read in enumerate(reading.layers, 1):
                busy.step(f"Opening layer {i}: {read.describe()}…")
                spec, warn = cli.resolve_layer(SI.layer_args(read), self.store)
                warnings += [f"Layer {i}: {w}" for w in warn]
                info = None
                if spec.path:
                    try:
                        info = self.store.open(spec.path)
                    except Exception:          # noqa: BLE001 - said by resolve_layer
                        info = None
                warnings += SI.apply_to_spec(spec, read, info)
                layers.append(spec)
            return self._restore_plot(path, layers, SI.map_state(reading),
                                      SI.figure_options(reading), warnings, {}, busy,
                                      mark=False)

    def _restore_plot(self, path, layers, map_state, figure, warnings, tool_states, busy,
                      mark: bool = True):
        """load_plot_state, once read and confirmed: the layers, map, figure
        and tools put back, each step said in the loading window."""
        busy.step("Clearing the current layers…")
        QSettings(*SETTINGS).setValue("state_dir", os.path.dirname(path))
        # Out with the old layers, in with the saved ones.
        for editor, item in zip(self.editors, self.items, strict=False):
            self.editor_stack.removeWidget(editor)
            self.layer_list.removeWidget(item)
            editor.deleteLater()
            item.deleteLater()
        self.layers, self.editors, self.items = [], [], []
        self.current = -1
        for spec in layers:
            # Formulas kept with the layers: made before their files are opened.
            for problem in self.store.register_formulas(spec.path, spec.formulas):
                warnings.append(f"{spec.name}: the formula {problem}")
        for i, spec in enumerate(layers, 1):
            busy.step(f"Opening layer {i} of {len(layers)}: {spec.name}"
                      + (f" ({os.path.basename(spec.path)})" if spec.path else "") + "…")
            self._add_layer(spec, select=False)
        self.store.release_unused([spec.path for spec in self.layers])
        self.select_layer(0)
        busy.step("Restoring the map and the figure…")
        self.plot_page.apply_state(map_state, figure)
        busy.step("Restoring the Studios and tools…")
        warnings = list(warnings) + self.restore_tool_states(tool_states)
        busy.close()
        if warnings:
            QMessageBox.information(self, "Load plot", "Loaded, with notes:\n\n"
                                    + "\n".join(f"\u2022 {w}" for w in warnings))
        self.go_to_plot()
        # Just opened: as saved (asked about on closing only once changed).
        # (Built from someone's script: not saved anywhere yet.)
        if mark:
            QTimer.singleShot(0, lambda p=path: self._mark_saved(p))
        return True
