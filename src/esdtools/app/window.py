"""
Plot Studio
Map NetCDF climate data in layers: filled contours, gridded fields, line
contours and vectors, drawn with matplotlib and cartopy.

Run with:  python main.py [FILE] [-v VAR] [-t STEP] [-l LEVEL] [-p TYPE] [+ ...]
           python main.py --help      (every option, with examples)
Requires:  PySide6, xarray, netCDF4, matplotlib, numpy
           (cftime for noleap / 360-day calendars; dask to open a glob of
            files; cartopy for the Plot page)
"""
from __future__ import annotations

import dataclasses
import os
import sys
import time
from typing import Any, List, Optional, Tuple

# When the program started (the `esdtools` command comes in here first;
# main.py notes it earlier): for the startup report, app/startup.py.
os.environ.setdefault("ESDTOOLS_T0", repr(time.time()))

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import (
    QGuiApplication, QIcon, QKeySequence, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.core import settings as prefs

# Forget last session's settings unless the user opted in to keeping them
# (Settings page, "Remember settings"). Must run before theme.py (imported
# below) reads the saved interface theme, so a forgotten theme applies from
# the very first frame.
prefs.apply_startup_policy()

from esdtools.core import cli                              # noqa: E402
from esdtools.core import data_model as dm                 # noqa: E402
from esdtools.core import opening
from esdtools.ui import icons                            # noqa: E402
from esdtools.core import perf                             # noqa: E402
from esdtools.core import plot_state                       # noqa: E402
from esdtools.ui import theme as T                       # noqa: E402
from esdtools.ui import zoom                             # noqa: E402
from esdtools.app.load_common import FILE_FILTER, SETTINGS      # noqa: E402
from esdtools.app.load_page import LayerEditor      # noqa: E402
from esdtools.tools import registry                                          # noqa: E402
from esdtools.ui.shell import AppShell, prepare_application               # noqa: E402
from esdtools.app import pages  # noqa: E402,F401  (registers the window's own pages)
from esdtools.ui.widgets import (                                          # noqa: E402
    Card, LayerList, LayerListItem, confirm, icon_label,
)
from esdtools.app.loading_plot import (  # noqa: F401
    _esc, LoadingPlot,
)
from esdtools.app.window_plots import (  # noqa: F401
    WindowPlots,
)
from esdtools.app.window_layers import (  # noqa: F401
    WindowLayers,
)
from esdtools.app.window_figures import (  # noqa: F401
    WindowFigures,
)
from esdtools.app.window_exercises import (  # noqa: F401
    WindowExercises,
)

APP_NAME = "Plot Studio"
#: Files on the command line open this long after the window is made, so it
#: is drawn first (milliseconds).
WINDOW_FIRST_MS = 30
from esdtools import __version__ as _release  # noqa: E402
APP_VERSION = _release
#: Analyze: how often the button checks that Climate Analysis is up, how long
#: it waits at most, and how long "Climate Analysis ✓" stays.
OPENING_TICK_MS, OPENING_TIMEOUT_MS, OPENING_DONE_MS = 400, 45000, 2000


def _next_plot_type(current: str) -> str:
    """What a layer added 'from the same file' starts as.

    The usual reason to add a second layer from the same file is an overlay:
    contour lines over a filled field. So a filled or gridded layer is
    followed by contours, and anything else by a filled contour.
    """
    return "contour" if current in ("filled", "gridded") else "filled"


class MainWindow(WindowPlots, WindowLayers, WindowFigures, WindowExercises, AppShell):
    APP_VERSION = APP_VERSION
    APP_KEY = "esdtools"

    #: The pages made the first time they are needed (app/pages.py: lazy):
    #: the attribute each page's builder sets, and the page's key.
    LAZY_PAGES = {"plot_page": "plot", "pre_page": "preprocess", "settings_page": "settings",
                  "figure_page": "figure", "movie_page": "movie", "export_page": "export",
                  "howto_page": "howto", "cite_page": "cite", "about_page": "about"}

    def __getattr__(self, name):
        """self.plot_page and the like before their page was made: make it now
        (its builder sets the attribute), and hand it back. Asked for only
        when the attribute isn't there yet, so it costs nothing after."""
        key = MainWindow.LAZY_PAGES.get(name)
        if key is None or "_tool_pages" not in self.__dict__:
            parent = getattr(super(), "__getattr__", None)
            if parent is not None:              # (a base class's own, if it has one)
                return parent(name)
            raise AttributeError(name)
        page = self.page(key)
        if page is None:
            raise AttributeError(name)
        return self.__dict__.get(name, page)

    def __init__(self, request: Optional[cli.CliRequest] = None):
        super().__init__()
        from esdtools import SUITE_NAME
        self.setWindowTitle(f"{APP_NAME} · {SUITE_NAME}")
        self.setWindowIcon(QIcon(icons.pixmap("waves", T.ACCENT, 64)))
        self.setMinimumSize(1000, 640)
        self._fit_to_screen()
        # Files and folders dropped on the window open (open_dropped).
        self.setAcceptDrops(True)

        self.store = dm.DatasetStore()
        self.layers: List[dm.LayerSpec] = []
        self.editors: List[LayerEditor] = []
        self.items: List[LayerListItem] = []
        self.current = -1
        self._apply_layer_defaults()

        # Every page is a registered tool (tools/registry.py): the window's own
        # (app/pages.py) and the Studios (tools/*_tool.py). The sidebar and the
        # pages are the shell's (ui/shell.py); the layer list under the buttons
        # is this window's own (_build_sidebar_bottom).
        self._tool_problems = registry.discover()
        registry.set_host(self)
        self.build_shell(APP_NAME, registry.tools(), logo="waves")
        # (The Plot page is made later, the first time it's needed: it starts
        # from the Detail shown here, Fit to screen and every point.)
        self.detail_bar.set_value(True, 1)

        #: The window's shortcuts, off while a Studio (which has its own) shows.
        self._shortcuts = [
            QShortcut(QKeySequence(QKeySequence.Open), self, activated=self._open_for_current),
            QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.go_to_plot),
            QShortcut(QKeySequence.Save, self, activated=self.save_plot_state),
            QShortcut(QKeySequence("Ctrl+Shift+O"), self, activated=self.open_plot_state),
        ]
        # Interface zoom (ui/zoom.py): always on, whatever page shows.
        # Ctrl is ⌘ on a Mac; Ctrl+= is the + key without Shift.
        self._zoom_shortcuts = [
            QShortcut(QKeySequence(seq), self, activated=lambda d=d: self.zoom_ui(d))
            for seq, d in (("Ctrl++", 1), ("Ctrl+=", 1), ("Ctrl+-", -1), ("Ctrl+0", 0))]
        self._build_zoom_bar()

        self._startup_warnings: List[str] = []
        self._timing_flag = False             # --timing on the command line
        self._startup_warnings += [f"A tool couldn't be loaded: {p}" for p in self._tool_problems]
        request = request or cli.CliRequest()
        if any(a.file for a in request.layers):
            # Files on the command line: the window first, with their names
            # and "Loading…", the files opened on a thread (_open_request).
            self._build_waiting_layers(request)
            self.show_load()
            QTimer.singleShot(WINDOW_FIRST_MS, lambda: self._open_request(request))
        else:
            self._build_layers(request)
            self.show_load()
            self._finish_request(request)
        # Results sent from Climate Analysis (core/bridge.py).
        from esdtools.core import bridge
        self.bridge = bridge.listener(self)
        if self.bridge is not None:
            self.bridge.received.connect(self.receive_message)
            self.bridge.start(bridge.PLOTTER)

    def _fit_to_screen(self):
        """As tall as the screen allows, and a comfortable width, centred."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1360, 900)
            return
        geo = screen.availableGeometry()
        # The title bar is outside the size we set, so leave room for it.
        height = max(self.minimumHeight(), geo.height() - 36)
        width = max(self.minimumWidth(), min(1480, int(geo.width() * 0.92)))
        self.resize(width, height)
        self.move(geo.left() + (geo.width() - width) // 2, geo.top())

    # ======================================================================
    # Preferences
    # ======================================================================
    @staticmethod
    def _apply_layer_defaults():
        """The Settings page's starting colormap for new filled / gridded layers."""
        from esdtools.render.defaults import DEFAULTS   # (not the drawing code)
        cmap = prefs.get("field_cmap")
        for kind in ("filled", "gridded"):
            DEFAULTS[kind]["cmap"] = cmap

    @staticmethod
    def _new_spec(**values) -> dm.LayerSpec:
        values.setdefault("vector_style", prefs.get("vector_style"))
        return dm.LayerSpec(**values)

    def _on_preference(self, key: str, value):
        if key == "field_cmap":
            self._apply_layer_defaults()
        elif key.startswith("map_") or key.startswith("plot_") or key in (
                "font_family", "vector_correct", "layered_redraw", "screen_fine",
                "read_ahead", "show_resources"):
            if self.built("plot"):              # (one made later reads the settings)
                self.plot_page.apply_preference(key, value)
        elif key == "time_align":
            from esdtools.core import timeline
            timeline.ALIGN = str(value)
            if self.built("plot"):
                self.plot_page.apply_preference(key, value)
        elif key == "timing_log":
            perf.enable(bool(value) or self._timing_flag)
        elif key == "read_in_pieces":
            opening.IN_PIECES = bool(value)          # (files opened from now on)
        elif key in ("unit_brackets", "tidy_units"):
            from esdtools.core import unit_text
            if key == "unit_brackets":
                unit_text.BRACKETS = str(value)
            else:
                unit_text.ENABLED = bool(value)
            if self.built("plot"):              # the map's labels redrawn at once
                self.plot_page.apply_preference(key, value)
        elif key == "hdf5_file_locking":
            dm.set_file_locking(bool(value))    # (files opened from now on)
        elif key == "ui_zoom":
            self.show_zoom_pending()
        elif key == "problem_log":
            from esdtools.core import problem_log
            problem_log.install(APP_VERSION, on=bool(value))
        elif key == "cards":
            from esdtools.ui import folding
            folding.set_mode(str(value))        # every tab's boxes follow

    def _on_load_detail(self, thin: bool, stride: int):
        """Detail set on the Load Data page (or Pre-process's): the Plot page
        follows it too (one made later takes it from the Detail bar), and
        the other page's bar."""
        if self.built("plot"):
            self.plot_page.set_detail(thin, stride)
        if self.built("preprocess"):
            self.pre_page.detail_bar.set_value(thin, stride)

    def _on_plot_time_changed(self):
        """The Plot page's time bar moved the layers: show their new steps."""
        for editor in self.editors:
            editor.sync_from_layer()
            self._refresh_item(editor)

    def _on_plot_style_changed(self, index: int):
        """The Plot page changed a vector layer's style: keep the form in step."""
        if 0 <= index < len(self.editors):
            self.editors[index].sync_from_layer()
            self._refresh_item(self.editors[index])

    def _build_layers(self, request: cli.CliRequest):
        """The layers asked for on the command line, or one empty layer."""
        for args in request.layers:
            spec, warnings = cli.resolve_layer(args, self.store)
            label = args.name or f"layer {len(self.layers) + 1}"
            self._startup_warnings += [f"{label}: {w}" for w in warnings]
            self._add_layer(spec, select=False)
        if not self.layers:
            self._add_layer(self._new_spec(name="Layer 1"), select=False)
        for editor in self.editors:            # layers with Sync time on agree
            self._sync_times(joining=editor)
        self.select_layer(0)

    # -- files given on the command line: the window first --------------------------
    # Opening a file imports xarray and reads the file's description, which
    # can take seconds. Done before the window showed, the program seemed to
    # hang; now each layer shows its file's name and "Loading…" at once, the
    # files open on a thread (ui/background.py, as Load Data opens a file
    # picked by hand), and the rest of the command line (variable, time,
    # level, projection, --plot) follows when they are open.
    def _build_waiting_layers(self, request: cli.CliRequest):
        """A layer per command-line layer, its file named and shown loading."""
        for args in request.layers:
            spec = cli.layer_shell(args)
            path, spec.path = spec.path, ""          # (opened later, not here)
            self._add_layer(spec, select=False)
            if path:
                self.editors[-1].show_opening(path)
        self.select_layer(0)

    def _open_request(self, request: cli.CliRequest, wait: bool = False):
        """The command line's files opened on a thread, then _finish_request.
        `wait`: here and now (tests)."""
        files = list(dict.fromkeys(dm.normalize_path(a.file) for a in request.layers if a.file))

        def work():
            for path in files:
                try:
                    self.store.open(path)
                except Exception:                  # noqa: BLE001 - said by resolve_layer
                    pass

        if wait:
            work()
            self._finish_request(request, waiting=True)
            return
        from esdtools.ui import background
        background.run(work, lambda _r, _e: self._finish_request(request, waiting=True),
                       name="open-command-line")

    def _finish_request(self, request: cli.CliRequest, waiting: bool = False):
        """The rest of the command line, once its files are open: each layer's
        variable, time and level (cli.resolve_layer, the files now open),
        then the projection, the region and --plot."""
        if waiting:
            for i, args in enumerate(request.layers):
                if not args.file or i >= len(self.editors):
                    continue
                editor, layer = self.editors[i], self.layers[i]
                editor.show_opening("")
                if layer.path:                     # (a file picked meanwhile: kept)
                    continue
                spec, warnings = cli.resolve_layer(args, self.store)
                label = args.name or f"layer {i + 1}"
                self._startup_warnings += [f"{label}: {w}" for w in warnings]
                # (Its name stays: "Layer 1", "Layer 2" ... from its place,
                # unless the command line named it. Copying the bare
                # "Layer" over it lost the numbers.)
                keep = {"uid"} | ({"name", "auto_named"} if layer.auto_named and not args.name
                                  else set())
                for f in dataclasses.fields(spec):
                    if f.name not in keep:
                        setattr(layer, f.name, getattr(spec, f.name))
                self.__dict__.setdefault("_files_seen", {})[layer.uid] = layer.path
                editor.load_file(layer.path)       # (open already: at once)
                self._refresh_item(editor)
            for editor in self.editors:            # layers with Sync time on agree
                self._sync_times(joining=editor)
            self._renumber()
            self.select_layer(max(0, self.current))
        if request.projection or request.region:
            # A projection or region on the command line: the Plot page now.
            self._startup_warnings += self.plot_page.apply_map_options(
                request.projection, request.region)
            if request.go_to_plot:
                QTimer.singleShot(0, self.go_to_plot)
        if self._startup_warnings:
            QTimer.singleShot(0, self._show_startup_warnings)

    # -- files and folders dropped on the window ----------------------------------
    # Borrowed: Qt's drag and drop (QWidget.dragEnterEvent / dropEvent with the
    # dropped files as QMimeData.urls(): https://doc.qt.io/qt-6/dnd.html).
    @staticmethod
    def _dropped_paths(mime) -> List[str]:
        try:
            return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
        except Exception:                          # noqa: BLE001 - nothing usable
            return []

    def dragEnterEvent(self, event):              # noqa: N802 (Qt's name)
        from esdtools.core import dropped
        what = dropped.what_to_open(self._dropped_paths(event.mimeData()))
        if not what:
            event.ignore()
            return
        event.acceptProposedAction()
        n = sum(1 for k, _p in what if k == "data")
        self.statusBar().showMessage(
            "Drop to open the plot" if what[0][0] == "plot" else
            f"Drop to open {n} layer{'s' if n != 1 else ''} of data", 3000)

    def dragMoveEvent(self, event):               # noqa: N802 (Qt's name)
        event.acceptProposedAction()

    def dropEvent(self, event):                   # noqa: N802 (Qt's name)
        from esdtools.core import dropped
        what = dropped.what_to_open(self._dropped_paths(event.mimeData()))
        if not what:
            event.ignore()
            return
        event.acceptProposedAction()
        # (after the drop has finished: a window may open, or files load)
        QTimer.singleShot(0, lambda: self.open_dropped(what))

    def open_dropped(self, what) -> None:
        """Dropped files (core/dropped.what_to_open): a saved plot opens as
        the plot; data files and folders each become a layer (the empty
        layer first, if there is one), opened in the background as Load
        Data opens a file chosen by hand."""
        plots = [p for kind, p in what if kind == "plot"]
        if plots:
            self.load_plot_state(plots[0])
            return
        first = None
        for path in [p for kind, p in what if kind == "data"]:
            cur = self.layers[self.current] if 0 <= self.current < len(self.layers) else None
            if first is None and cur is not None and cur.is_empty():
                editor = self.editors[self.current]
            else:
                self._add_layer(self._new_spec(), select=False)
                editor = self.editors[-1]
            editor.load_file(path, wait=False)
            if first is None:
                first = self.editors.index(editor)
        if first is not None:
            self.select_layer(first)
            self.show_load()

    def _show_startup_warnings(self):
        text = "\n".join(f"\u2022 {w}" for w in self._startup_warnings)
        print("Plot Studio: some command-line options couldn't be used:\n" + text,
              file=sys.stderr)
        box = QMessageBox(self)
        box.setWindowTitle("Command-line options")
        box.setIcon(QMessageBox.NoIcon)
        box.setText("Some command-line options couldn't be used. Everything else is "
                    "filled in.\n\n" + text)
        box.exec()

    # ======================================================================
    # Sidebar
    # ======================================================================
    # -- the sidebar's own part: the layers -----------------------------------------
    def _build_sidebar_bottom(self, col: QVBoxLayout) -> None:
        col.addSpacing(8)
        line = QFrame()
        line.setObjectName("SidebarDivider")
        line.setFixedHeight(1)
        col.addWidget(line)
        col.addSpacing(8)

        heading = QLabel("LAYERS")
        heading.setObjectName("SidebarHeading")
        heading.setContentsMargins(14, 0, 0, 6)
        col.addWidget(heading)
        self.layers_heading = heading

        scroll = QScrollArea()
        scroll.setObjectName("LayerScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        holder = LayerList()
        holder.setObjectName("LayerList")
        holder.moveRequested.connect(self._move)
        self.layer_list = holder.rows
        self.layer_list.setContentsMargins(0, 0, 0, 0)
        self.layer_list.setSpacing(4)
        self.layer_list.addStretch()
        scroll.setWidget(holder)
        # The viewport paints its own background unless told not to, which
        # would put a grey slab over the sidebar's gradient.
        scroll.viewport().setAutoFillBackground(False)
        holder.setAutoFillBackground(False)
        col.addWidget(scroll, 1)
        self.layer_scroll = scroll

    def _on_folded(self, folded: bool) -> None:
        # Folded, the layers stay as small L1, L2, … badges (click, drag, right-click
        # all still work); the heading goes.
        self.layers_heading.setVisible(not folded)
        self._tag_items()

    def _tag_items(self):
        for i, item in enumerate(self.items):
            item.set_compact(f"L{i + 1}" if self._folded else "")

    def _keep_folded(self, key: str) -> bool:
        """After a Studio, the Plot page keeps the sidebar folded if Settings says so."""
        return key == "plot" and bool(prefs.get("collapse_on_plot"))

    # ======================================================================
    # Pages
    # ======================================================================
    def _placeholder_page(self, icon_name: str, title: str, text: str) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(18, 16, 22, 22)
        col.setSpacing(14)
        header = Card()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 18, 18, 18)
        hl.setSpacing(16)
        hl.addWidget(icon_label(icon_name, T.TEXT, 36))
        label = QLabel(title)
        label.setObjectName("PageTitle")
        hl.addWidget(label)
        hl.addStretch()
        col.addWidget(header)
        body = Card()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(22, 20, 22, 22)
        msg = QLabel(text)
        msg.setWordWrap(True)
        msg.setObjectName("SectionNote")
        bl.addWidget(msg)
        col.addWidget(body)
        col.addStretch()
        return page

    def _about_page(self) -> QWidget:
        # Python and every library, needed and optional, with the version in
        # use (core/requirements.py: the same list as pyproject.toml).
        from esdtools.core import requirements
        page = self._placeholder_page(
            "info", "About",
            f"{APP_NAME} {APP_VERSION}\n\nMap NetCDF climate data in layers: filled "
            "contours, gridded fields, line contours and vectors, drawn with "
            "matplotlib and cartopy.\n\n" + requirements.about_text())
        # Report a problem…: the versions and the problem log, to copy into a
        # message (app/report_dialog.py; core/problem_log.py).
        row = QHBoxLayout()
        row.setContentsMargins(4, 0, 0, 0)
        from esdtools.ui.widgets import GhostButton
        btn = GhostButton("Report a problem…", "info")
        btn.setToolTip("What to send with a problem: the versions and the end of the "
                       "problem log kept on this computer, to copy into a message")
        btn.clicked.connect(self.report_problem)
        row.addWidget(btn)
        row.addStretch(1)
        page.layout().insertLayout(page.layout().count() - 1, row)
        self.report_btn = btn
        return page

    def report_problem(self):
        """About › Report a problem…"""
        from esdtools.app.report_dialog import ReportDialog
        ReportDialog(APP_VERSION, self).exec()


    def _on_pre_layer(self, index: int):
        """The Pre-process page's Layer box: follow it in the sidebar."""
        if 0 <= index < len(self.editors) and index != self.current:
            self.current = index
            self.editor_stack.setCurrentIndex(index)
            for i, item in enumerate(self.items):
                item.set_active(i == index)

    def copy_steps(self, index: int) -> bool:
        """Load Data's "Copy pre-processing…": pick a layer and which of its
        Pre-process steps this one takes (copy_steps_dialog.py). Returns
        whether anything was copied."""
        from esdtools.app.copy_steps_dialog import CopyStepsDialog
        if not 0 <= index < len(self.layers):
            return False

        def units(spec):
            try:
                info = self.store.open(spec.path) if spec.path else None
                var = info.variables.get(spec.variable) if info is not None else None
                return getattr(var, "units", "") or ""
            except Exception:                  # noqa: BLE001 - units unknown: a caution
                return ""

        dlg = CopyStepsDialog(index, self.layers, units, self)
        if not dlg.exec() or dlg.chosen() is None:
            return False
        source, keys = dlg.chosen()
        self.apply_copied_steps(source, index, keys)
        return True

    def apply_copied_steps(self, source: int, target: int, keys) -> None:
        """Copy the Pre-process steps `keys` of layer `source` to `target`."""
        from esdtools.core import copy_steps as CS
        spec = self.layers[target]
        spec.processing = CS.copy_steps(self.layers[source].processing, spec.processing, keys)
        self._on_processing_changed(target)
        page = getattr(self, "pre_page", None)
        if page is not None:
            try:
                page.set_layers(self.layers, target)
            except Exception:                  # noqa: BLE001 - shown afresh when opened
                pass
        from esdtools.core import steps as _steps
        names = ", ".join((_steps.get(k).title if _steps.get(k) else k) for k in keys)
        self.statusBar().showMessage(
            f"Copied from {self.layers[source].name} to {spec.name}: {names}.", 6000)

    def _on_steps_taken(self, editor) -> None:
        """From a layer ▾ copied another layer's Pre-process steps to `editor`'s."""
        if editor not in self.editors:
            return
        target = self.editors.index(editor)
        self._on_processing_changed(target)
        page = getattr(self, "pre_page", None)
        if page is not None:
            try:
                page.set_layers(self.layers, target)
            except Exception:                  # noqa: BLE001 - shown afresh when opened
                pass

    def _on_processing_changed(self, index: int):
        if 0 <= index < len(self.editors):
            editor = self.editors[index]
            self._refresh_item(editor)
            editor.processing_changed()     # level lists in new units, averaged time...

    def _on_hatch_only(self, index: int):
        """Pre-process: Hatching only switched: Load Data's switch and card follow."""
        if 0 <= index < len(self.editors):
            self.editors[index].refresh_hatch_only()
            self._refresh_item(self.editors[index])

    def _on_pre_calculate(self, index: int):
        """Pre-process: Calculate. Every layer is worked out on the Plot
        page's worker into the data it draws from (so going to Plot then
        shows it at once), while the Pre-process page shows it's busy."""
        page = self.pre_page
        page.set_calculating(True)

        def done(problems, error):
            page.calc_done(str(error) if error is not None else "", problems)

        self.plot_page.prefetch(self.layers, self.store, done)

    def show_load(self):
        self.show_tool("load")

    # ======================================================================
    # Layers
    # ======================================================================
    def _on_time_axis(self, path: str):
        """A file's time axis switched between its bounds and its time variable."""
        for editor in self.editors:
            if dm.normalize_path(editor.layer.path) == path:
                editor.time_axis_changed()
                self._refresh_item(editor)
        if self.built("preprocess") and hasattr(self.pre_page, "time_axis_changed"):
            self.pre_page.time_axis_changed()

    def _keep_formulas(self, spec: dm.LayerSpec):
        """The layer keeps its file's formulas (core/formula.py), so a saved
        plot, a panel or a script makes them again."""
        get = getattr(self.store, "formulas_for", None)
        if get is not None and spec.path:
            spec.formulas = get(spec.path)

    def _on_formulas(self, path: str, sender=None):
        """A formula of the file at `path` was made, changed or removed: every
        layer on it sees the variables again and keeps the formulas."""
        key = dm.normalize_path(path)
        for editor in self.editors:
            if dm.normalize_path(editor.layer.path) != key:
                continue
            self._keep_formulas(editor.layer)
            if editor is not sender:
                editor.variables_changed()
            self._refresh_item(editor)

    def _add_layer(self, spec: dm.LayerSpec, at: Optional[int] = None, select: bool = True):
        at = len(self.layers) if at is None else at
        if spec.combine:
            # A formula of layers (app/combine_editor.py): its own form.
            from esdtools.app.combine_editor import CombineEditor
            editor = CombineEditor(spec, self.store, lambda: self.layers)
        else:
            editor = LayerEditor(spec, self.store)
            editor.others_source = lambda: self.layers      # (From a layer ▾)
        editor.changed.connect(lambda e=editor: self._refresh_item(e))
        editor.goToPlot.connect(self.go_to_plot)
        editor.addLayerRequested.connect(lambda source, e=editor: self._on_add_requested(e, source))
        editor.removeRequested.connect(lambda e=editor: self._remove(self.editors.index(e)))
        editor.analyseRequested.connect(lambda e=editor: self.show_opening(
            e.analyse_btn, self.send_to_analysis(self.editors.index(e))))
        editor.timeChanged.connect(lambda e=editor: self._sync_times(leader=e))
        editor.openStateRequested.connect(self.open_plot_state)
        editor.copyStepsRequested.connect(lambda e=editor: self.copy_steps(self.editors.index(e)))
        editor.timeAxisChanged.connect(self._on_time_axis)
        copied = getattr(editor, "processingCopied", None)
        if hasattr(copied, "connect"):
            copied.connect(lambda e=editor: self._on_steps_taken(e))
        editor.formulasChanged.connect(lambda path, e=editor: self._on_formulas(path, e))
        editor.changed.connect(lambda e=editor: self._keep_formulas(e.layer))
        editor.syncToggled.connect(lambda on, e=editor: self._sync_times(joining=e) if on else None)
        editor.changed.connect(lambda e=editor: self._sync_times(joining=e))
        editor.changed.connect(lambda e=editor: self._follow_file(e))
        # Its file as added (or opened from a saved plot): a change from it is
        # followed by the layers added "From same file" (_follow_file).
        self.__dict__.setdefault("_files_seen", {})[spec.uid] = spec.path

        item = LayerListItem(spec.name, spec.summary())
        item.clicked.connect(lambda e=editor: self.select_layer(self.editors.index(e)))
        item.menuRequested.connect(lambda pos, e=editor: self._layer_menu(self.editors.index(e), pos))

        self.layers.insert(at, spec)
        self.editors.insert(at, editor)
        self.items.insert(at, item)
        self.editor_stack.insertWidget(at, editor)
        self.layer_list.insertWidget(at, item)
        self._renumber()
        if select:
            self.select_layer(at)

    # -- Sync time: layers from one file share their timestep ------------------------
    def _time_group(self, editor: LayerEditor) -> List[LayerEditor]:
        """The other synced layers from the same file (with the same number of steps)."""
        spec = editor.layer
        if not (spec.sync_time and spec.path):
            return []
        n = editor.time_count()
        return [e for e in self.editors if e is not editor and e.layer.sync_time
                and e.layer.path == spec.path and (not n or not e.time_count()
                                                   or e.time_count() == n)]

    def _sync_times(self, leader: Optional[LayerEditor] = None,
                    joining: Optional[LayerEditor] = None):
        """`leader` changed its timestep: the rest of its group follows.
        `joining` switched Sync on or changed file/variable: it takes the group's."""
        if getattr(self, "_syncing_times", False):
            return
        self._syncing_times = True
        try:
            if leader is not None:
                for other in self._time_group(leader):
                    if other.apply_time(leader.layer.time_index):
                        self._refresh_item(other)
            elif joining is not None:
                group = [e for e in self._time_group(joining) if e.time_count()]
                if group and joining.apply_time(group[0].layer.time_index):
                    self._refresh_item(joining)
        finally:
            self._syncing_times = False

    def _refresh_item(self, editor: LayerEditor):
        if editor not in self.editors:
            return
        i = self.editors.index(editor)
        spec = self.layers[i]
        problems = editor.problems()
        self.items[i].set_content(spec.name, spec.summary(), problems[0] if problems else "")
        editor.set_title(spec.name)
        for e in self.editors:                  # From a layer ▾: greyed with no other file
            if hasattr(e, "refresh_from_layer"):
                e.refresh_from_layer()

    def _renumber(self):
        """Keep automatic names in step with position: Layer 1, Layer 2, …"""
        dm.rename_layers(self.layers, {i: f"Layer {i + 1}" for i, spec in enumerate(self.layers)
                                       if spec.auto_named}, by_hand=False)
        for editor in self.editors:
            self._refresh_item(editor)
        if getattr(self, "_folded", False):
            self._tag_items()

    def select_layer(self, index: int):
        if not (0 <= index < len(self.editors)):
            return
        self.current = index
        self.editor_stack.setCurrentIndex(index)
        for i, item in enumerate(self.items):
            item.set_active(i == index)
        if self._current_tool == "preprocess":
            self.pre_page.set_layers(self.layers, index)   # stay, on the chosen layer
        else:
            self.show_load()

    def _ask_for_file(self, near: str = "") -> str:
        settings = QSettings(*SETTINGS)
        start = settings.value("last_dir", "") or ""
        path, _ = QFileDialog.getOpenFileName(self, "Open data file for the new layer",
                                              str(start), FILE_FILTER)
        return path

    # ======================================================================
    # Climate Analysis (core/bridge.py)
    # ======================================================================
    def send_to_analysis(self, index: int, analysis: str = "",
                         region: Optional[Tuple[Any, str]] = None) -> str:
        """The layer's file and variable to Climate Analysis's Data page, with
        what of it to use (its level, units, region, time span and dates);
        with `analysis` (e.g. "trends"), that analysis's page opens with it;
        with `region` ((lon0, lon1, lat0, lat1), name), its region picker
        set to that box (the Plot page's region series)."""
        from esdtools.core import bridge, features
        if not features.analysis_enabled():
            self.statusBar().showMessage(features.ANALYSIS_NOTE, 8000)
            return ""
        if not 0 <= index < len(self.layers):
            return ""
        spec = self.layers[index]
        if spec.is_formula():
            self.statusBar().showMessage(f"{spec.name} is a formula of layers: send the "
                                         "layers it is made from instead.", 8000)
            return ""
        problems = dm.layer_problems(spec, self.store)
        if problems:
            self.statusBar().showMessage(f"{spec.name} isn't ready: {problems[0]}", 8000)
            return ""
        try:
            msg = bridge.dataset_message(spec, self.store)
            if analysis:
                msg["analysis"] = analysis
            if region is not None:
                # For the page's region picker; "region" is the dataset's own
                # (a Pre-process region mask: four numbers).
                msg["series_region"] = [list(region[0]), str(region[1] or "")]
        except Exception as exc:              # noqa: BLE001 - said in the status bar
            self.statusBar().showMessage(f"Couldn't send {spec.name}: {exc}", 8000)
            return ""
        how = self._to_analysis(msg)
        self.statusBar().showMessage(
            {"sent": f"{spec.name} sent to Climate Analysis (its Data page).",
             "started": f"Starting Climate Analysis with {spec.name}…",
             "": "Couldn't reach or start Climate Analysis."}[how], 8000)
        return how

    def _to_analysis(self, msg) -> str:
        """A message for Climate Analysis: its page in this window (Settings >
        Studios open "In this window"; tools/analysis_tool.py), else the
        program of its own over the bridge. "sent", "started" or ""."""
        from esdtools.core import bridge
        from esdtools.tools import analysis_tool
        if analysis_tool.embedded():
            back = self.current_tool() or "load"
            if self.show_tool(analysis_tool.KEY, payload=msg,
                              back=back if back != analysis_tool.KEY else "load"):
                return "sent"
            # Its page couldn't open (said there): the program of its own instead.
        return bridge.deliver(bridge.ANALYSIS, msg)

    def show_opening(self, button, how: str) -> None:
        """Analyze / Analyse…: show on the button that Climate Analysis is on its
        way ("started": until its window is up), or that it got the data."""
        from PySide6.QtCore import QTimer

        from esdtools.core import bridge
        if button is None or not how:
            return
        old = getattr(button, "_opening", None)
        if old is not None:
            old["timer"].stop()
        text = old["text"] if old is not None else button.text()
        state = {"text": text, "ticks": 0, "timer": QTimer(self), "up": 0}
        button._opening = state

        def done(final: str):
            state["timer"].stop()
            button.setText(final)
            QTimer.singleShot(OPENING_DONE_MS, lambda: (button.setText(text),
                                                        button.setEnabled(True)))
            button._opening = None

        try:                                      # the same width throughout
            from PySide6.QtGui import QFontMetrics
            fm = QFontMetrics(button.font())
            need = max(fm.horizontalAdvance(t) for t in (text, "Opening...",
                                                         "Climate Analysis ✓"))
            button.setMinimumWidth(int(need) + 56)
        except Exception:                          # noqa: BLE001
            pass
        button.setEnabled(False)
        if how == "sent":
            done("Climate Analysis ✓")
            return

        def tick():
            state["ticks"] += 1
            dots = "." * (1 + state["ticks"] % 3)
            button.setText(f"Opening{dots}")
            if bridge.is_running(bridge.ANALYSIS):
                state["up"] += 1
                if state["up"] >= 2:              # its window is drawing by now
                    self.statusBar().showMessage("Climate Analysis is open.", 5000)
                    done("Climate Analysis ✓")
            elif state["ticks"] * OPENING_TICK_MS > OPENING_TIMEOUT_MS:
                self.statusBar().showMessage(
                    "Climate Analysis is taking long to start: it may still open, or check "
                    "the terminal for errors.", 10000)
                done(text)

        button.setText("Opening.")
        state["timer"].timeout.connect(tick)
        state["timer"].start(OPENING_TICK_MS)

    def open_analysis(self, index: int = -1) -> str:
        """Pre-process: Analyze. Climate Analysis on its Home page: with the
        layer's data (as Load Data's Analyse… sends it) when the layer is
        ready, else just opened (or brought forward)."""
        from esdtools.core import bridge, features
        if not features.analysis_enabled():
            self.statusBar().showMessage(features.ANALYSIS_NOTE, 8000)
            return ""
        if 0 <= index < len(self.layers) and not self.layers[index].is_empty() \
                and not dm.layer_problems(self.layers[index], self.store):
            return self.send_to_analysis(index)
        how = self._to_analysis(bridge.message("open", sender="Plot Studio"))
        self.statusBar().showMessage(
            {"sent": "Climate Analysis is open (its Home page).",
             "started": "Starting Climate Analysis…",
             "": "Couldn't reach or start Climate Analysis."}[how], 8000)
        return how

    def receive_message(self, msg) -> List[int]:
        """A message from Climate Analysis: its results as new layers.
        Returns the new layers' positions."""
        from esdtools.core import bridge
        msg = bridge.check(msg)
        if msg is not None and msg.get("kind") == "open":
            # Climate Analysis's Plot Studio button: this window to the front.
            if self.isMinimized():
                self.showNormal()
            self.raise_()
            self.activateWindow()
            return []
        if msg is None or msg.get("kind") != "layer":
            return []
        only_blank = len(self.layers) == 1 and self.layers[0].is_empty()
        added = []
        for spec in bridge.layer_specs(msg, self._new_spec):
            self._add_layer(spec, select=False)
            added.append(len(self.layers) - 1)
        if not added:
            return []
        if only_blank:
            self._remove(0, ask=False)          # the empty Layer 1 makes way
            added = [i - 1 for i in added]
        self.select_layer(added[0])
        self.show_load()
        self.raise_()
        self.activateWindow()
        names = ", ".join(self.layers[i].name for i in added)
        self.statusBar().showMessage(f"From Climate Analysis: {names}.", 10000)
        return added

    def _on_add_requested(self, editor: LayerEditor, source: str):
        src = editor.layer
        if source == "formula":
            from esdtools.app.combine_editor import new_spec
            spec = new_spec(self.layers, vector_style=prefs.get("vector_style"))
            self._add_layer(spec)
            return
        if source == "same" and src.path:
            spec = self._new_spec(path=src.path, variable=src.variable,
                                  time_index=src.time_index, level_index=src.level_index,
                                  plot_type=_next_plot_type(src.plot_type))
            # Its file follows that layer's (_follow_file).
            spec.file_from = src.uid
        else:
            path = self._ask_for_file(src.path)
            if not path:
                return
            spec = self._new_spec(path=path)
        self._add_layer(spec)

    def _follow_file(self, editor) -> List[int]:
        """`editor`'s layer has another file: the layers added "From same file"
        from it (file_from) open that file too, if they still had the old one;
        one that chose a file of its own lets go. And a follower that chose
        another file itself lets go. Returns the positions that followed."""
        spec = editor.layer
        seen = self.__dict__.setdefault("_files_seen", {})
        old, new = seen.get(spec.uid), spec.path
        seen[spec.uid] = new
        if spec.file_from:
            source = next((s for s in self.layers if s.uid == spec.file_from), None)
            if source is None or (new and source.path and new != source.path
                                  and seen.get(source.uid) == source.path):
                spec.file_from = ""            # its own file now (or its source is gone)
        if not old or old == new or not new:
            return []
        moved = []
        for i, (other, e) in enumerate(zip(self.layers, self.editors, strict=False)):
            if other is spec or other.file_from != spec.uid:
                continue
            if other.path != old:
                other.file_from = ""           # it has a file of its own
                continue
            seen[other.uid] = new
            e.load_file(new, wait=False)
            moved.append(i)
        if moved:
            names = ", ".join(self.layers[i].name for i in moved)
            self.statusBar().showMessage(
                f"{names} opened {os.path.basename(new)} too (added from {spec.name}'s "
                "file).", 8000)
        return moved

    def _open_for_current(self):
        if 0 <= self.current < len(self.editors):
            self.show_load()
            self.editors[self.current]._browse()

    # ======================================================================
    # Moving on to the plot
    # ======================================================================
    def go_to_plot(self):
        """Show the Plot page (see _ready_to_plot)."""
        return self.show_tool("plot")

    def _ready_to_plot(self) -> bool:
        """Get the Plot page ready to show (False: stay where we are).

        Empty layers (no file chosen) are simply left off, so the map can be
        set up before any data is loaded. Layers that are started but not
        finished are listed, with the choice of plotting the rest or going
        back to fix them.
        """
        not_ready = [(i, probs) for i, e in enumerate(self.editors)
                     if not self.layers[i].is_empty() and (probs := e.problems())]
        if not_ready:
            blocks = []
            for i, probs in not_ready:
                items = "".join(f"<li>{_esc(p)}</li>" for p in probs)
                blocks.append(f"<p><b>{_esc(self.layers[i].name)}</b></p><ul>{items}</ul>")
            n_ready = sum(1 for i, spec in enumerate(self.layers)
                          if not spec.is_empty() and i not in dict(not_ready))
            box = QMessageBox(self)
            box.setWindowTitle("Not ready to plot")
            box.setIcon(QMessageBox.NoIcon)
            box.setTextFormat(Qt.RichText)
            box.setText("These layers need attention:" + "".join(blocks))
            fix = box.addButton("Fix them first", QMessageBox.RejectRole)
            go = box.addButton(f"Plot the {n_ready} ready layer{'s' if n_ready != 1 else ''}"
                               if n_ready else "Show the map without them",
                               QMessageBox.AcceptRole)
            from esdtools.ui.widgets import fit_message_buttons
            fit_message_buttons(box)          # the longer button's text not cut off
            box.setDefaultButton(fix)
            box.exec()
            if box.clickedButton() is not go:
                first = not_ready[0][0]
                self.select_layer(first)
                self.editors[first].focus_first_problem()
                return False
        self.plot_page.set_layers(self.layers, self.store)
        if prefs.get("collapse_on_plot") and not self._folded:
            self.set_sidebar_folded(True, auto=True)
        return True

    def restart_keeping_plot(self) -> bool:
        """Start Plot Studio again (a new theme, say) with the plot as it is:
        the layers, map and figure go to a temporary plot file, which the new
        window opens (and then deletes), on the page that was showing."""
        import tempfile

        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication
        args = [a for a in sys.argv[1:] if not plot_state.opens_as_plot(a)]
        if any(not spec.is_empty() for spec in self.layers):
            try:
                fd, path = tempfile.mkstemp(prefix="esdtools_resume_",
                                            suffix="." + plot_state.EXTENSION)
                os.close(fd)
                doc = plot_state.make(self.layers, self.plot_page.map_state() or {},
                                      self.plot_page.figure_state(), path, APP_VERSION,
                                      tools=self.tool_states())
                plot_state.write(path, doc)
                args.append(path)
                settings = QSettings(*SETTINGS)
                settings.setValue("resume/file", path)
                settings.setValue("resume/page", self.current_tool())
            except Exception as exc:              # noqa: BLE001 - asked before losing it
                if not confirm(self, "Restart", f"The plot couldn't be kept ({exc}). "
                               "Restart anyway?", yes="Restart"):
                    return False
        zoom.for_restart()                        # the new run reads the zoom afresh
        if not QProcess.startDetached(sys.executable, sys.argv[:1] + args):
            self.statusBar().showMessage("Couldn't start Plot Studio again.", 8000)
            return False
        QApplication.instance().closeAllWindows()
        QApplication.instance().quit()
        return True

    def resume(self, path: str):
        """Open the plot a restart kept (restart_keeping_plot), on its page."""
        settings = QSettings(*SETTINGS)
        kept = str(settings.value("resume/file", "") or "")
        page = str(settings.value("resume/page", "") or "")
        self.load_plot_state(path)
        if kept and os.path.abspath(kept) == os.path.abspath(path):
            settings.remove("resume/file")
            settings.remove("resume/page")
            try:
                os.remove(path)
            except OSError:
                pass
            if page in ("theme_builder", "colormap_studio", "projection_studio",
                        "climate_analysis"):
                page = {"theme_builder": "settings"}.get(page, "plot")
            if page and page in self.nav:
                self.show_tool(page)

    # -- interface zoom ----------------------------------------------------------------
    def _build_zoom_bar(self):
        """A note at the bottom of the window while a new zoom waits for a
        restart: the zoom, Restart now, and Keep (the zoom in use)."""
        from esdtools.ui.widgets import GhostButton
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(8)
        self.zoom_label = QLabel("")
        lay.addWidget(self.zoom_label)
        self.zoom_restart_btn = GhostButton("Restart now")
        self.zoom_restart_btn.setToolTip("Close and open Plot Studio again at the new zoom. "
                                         "Your plot comes back as it is now.")
        self.zoom_restart_btn.clicked.connect(lambda *_: self.restart_keeping_plot())
        lay.addWidget(self.zoom_restart_btn)
        self.zoom_keep_btn = GhostButton("Keep")
        self.zoom_keep_btn.clicked.connect(lambda *_: self.set_ui_zoom(zoom.in_effect()))
        lay.addWidget(self.zoom_keep_btn)
        self.zoom_bar = bar
        status = self.statusBar()
        status.addPermanentWidget(bar)
        # The status bar is a strip across the whole bottom of the window:
        # shown only while it has something to say (a message, or the zoom
        # note), not as an empty grey band under the sidebar and the deck.
        status.messageChanged.connect(lambda *_: self._sync_status_bar())
        self.show_zoom_pending()
        self._sync_status_bar()

    def _sync_status_bar(self):
        status = self.statusBar()
        pending = bool(getattr(self, "zoom_bar", None) is not None
                       and zoom.saved() != zoom.in_effect())
        status.setVisible(bool(status.currentMessage()) or pending)

    def zoom_ui(self, direction: int):
        """Ctrl/⌘ + (1), − (-1) or 0 (back to 100 %)."""
        self.set_ui_zoom(zoom.step(zoom.saved(), direction))

    def set_ui_zoom(self, percent: int):
        zoom.save(percent)
        self.show_zoom_pending()
        settings = getattr(self, "settings_page", None)
        if settings is not None and hasattr(settings, "load"):
            try:
                settings.load()                   # its Interface zoom box follows
            except Exception:                     # noqa: BLE001 - only a display
                pass

    def show_zoom_pending(self):
        """Show (or hide) the zoom note: the saved zoom differs from this run's."""
        want, now = zoom.saved(), zoom.in_effect()
        pending = want != now
        if pending:
            self.zoom_label.setText(f"Interface zoom {zoom.label(want)} (now {zoom.label(now)}): "
                                    "takes effect after a restart.")
            self.zoom_keep_btn.setText(f"Keep {zoom.label(now)}")
        self.zoom_bar.setVisible(pending)
        if not pending and want != zoom.DEFAULT:
            self.statusBar().showMessage(f"Interface zoom {zoom.label(want)}.", 3000)
        if hasattr(self, "_sync_status_bar"):
            self._sync_status_bar()

    # -- closing: offer to save first --------------------------------------------------
    def _plot_fingerprint(self) -> Optional[str]:
        """The plot as it would be saved (layers, map, figure), as text, to
        tell whether it changed since it was last saved or opened."""
        import json
        try:
            doc = plot_state.make(self.layers, self.plot_page.map_state() or {},
                                  self.plot_page.figure_state(), "plot.pstudio", APP_VERSION)
            doc.pop("saved", None)
            return json.dumps(doc, sort_keys=True, default=str)
        except Exception:                      # noqa: BLE001 - "not saved", to be safe
            return None

    def _mark_saved(self, path: str = "") -> None:
        """The plot as it is now is in a file (just saved, or just opened)."""
        self._saved_fp = self._plot_fingerprint()
        if path:
            self._saved_path = path

    def is_saved(self) -> bool:
        fp = self._plot_fingerprint()
        return fp is not None and fp == getattr(self, "_saved_fp", None)

    def confirm_close(self) -> bool:
        """Before Plot Studio closes: True to close. With layers of data, it
        asks: saved already, "Close?"; changed since, "Save first?" (Exit
        without saving, in red at the left; Cancel and Save plot at the
        right). An empty plot closes without asking."""
        if not any(spec.path or spec.combine for spec in self.layers):
            return True
        if self.is_saved():
            name = os.path.basename(getattr(self, "_saved_path", "") or "")
            return self._ask_close(True, name) == "close"
        answer = self._ask_close(False, "")
        if answer == "leave":
            return True
        if answer == "save":
            self.save_plot_state("pstudio")
            return self.is_saved()             # (the file window cancelled: stay)
        return False

    def _ask_close(self, saved: bool, name: str) -> str:
        """The closing question (widgets.ask: the buttons where they should
        be on every system): "close" or "cancel" when the plot is saved;
        "save", "leave" or "cancel" when it isn't. The buttons stand apart,
        so a slip of the mouse can't close."""
        from esdtools.ui.widgets import ask
        if saved:
            text = "Your plot is saved" + (f" ({name})" if name else "") + \
                ". Close Plot Studio?"
            buttons = [("Cancel", "cancel", "Ghost"), None, ("Close", "close", "Primary")]
            default = "close"
        else:
            text = ("<b>Save your plot before closing?</b><br><br>Its layers, map and "
                    "figure settings are lost if it isn't saved.")
            # The one that throws work away: red, at the left, apart from the others.
            buttons = [("Exit without saving", "leave", "Danger"), None,
                       ("Cancel", "cancel", "Ghost"), None, ("Save plot", "save", "Primary")]
            default = "save"
        answer = ask(self, "Close Plot Studio", text, buttons, default=default)
        self._close_dialog = getattr(self, "_ask_dialog", None)     # (for the checks)
        return answer or "cancel"

    def closeEvent(self, event):
        if not getattr(self, "_close_confirmed", False) and not self.confirm_close():
            event.ignore()
            return
        self.close_tools()
        self.store.close_all()
        super().closeEvent(event)


#: Plot Studio's buttons (Load Data, Pre-process, Movie, Export data,
#: Settings ...): their text a step larger than the theme's defaults, to read
#: easily. Buttons size themselves to their text at these (theme.py).
BUTTON_LOOK = {"BUTTON_FS": 16, "SEGMENT_FS": 14}



def apply_button_look() -> None:
    """The larger button text, set before the style sheet is made and any
    page is built (so every button is sized for it)."""
    from esdtools.ui import theme as T
    for key, value in BUTTON_LOOK.items():
        setattr(T, key, value)


#: Qt's messages that say nothing is wrong for us, kept off the terminal:
#: a text box's cursor asked for a place beyond its text for a moment, as
#: the text is put in (macOS's text input services ask for it while a box's
#: text is replaced; Qt clamps it); accessibility's list of a view changing
#: under it (as in Projection Studio's own list).
QUIET_QT = (
    "QTextCursor::setPosition: Position",
    "QAccessibleList::child: Invalid index",
    "Invalid child in QAccessibleEvent",
    "QCocoaAccessibility::notifyAccessibilityUpdate: invalid element",
)


def _log_qt_messages():
    """Qt's warnings and errors in the problem log (and on the terminal, as
    Qt shows them)."""
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
        from esdtools.core import problem_log
        levels = {QtMsgType.QtWarningMsg: "Qt warning", QtMsgType.QtCriticalMsg: "Qt error",
                  QtMsgType.QtFatalMsg: "Qt fatal error"}

        seen = set()

        def handler(kind, _context, message):
            what = levels.get(kind)
            quiet = next((q for q in QUIET_QT if q in str(message)), None)
            if quiet is not None:
                # Harmless (see QUIET_QT): kept once in the problem log, never
                # on the terminal.
                if quiet not in seen:
                    seen.add(quiet)
                    problem_log.note(f"{what or 'Qt'} (shown once, then quiet): {message}")
                return
            if what:
                problem_log.note(f"{what}: {message}")
                try:
                    print(message, file=sys.stderr)
                except Exception:              # noqa: BLE001 - (no terminal)
                    pass
        qInstallMessageHandler(handler)
    except Exception:                          # noqa: BLE001 - Qt's own way then
        pass


def main():
    # A crash inside Qt (a segmentation fault) says where Python was.
    import faulthandler
    if not faulthandler.is_enabled():
        try:
            faulthandler.enable()
        except Exception:                      # noqa: BLE001 - (no stderr)
            pass
    # The command line is read before Qt starts, so --help and --list work
    # without opening a window, and a typo is reported in the terminal.
    # A saved plot opens directly:  python main.py figure1.pstudio
    from esdtools.core import bridge
    args, received = bridge.pop_receive_arg(sys.argv[1:])
    # (and an advanced script exported from it: python main.py advanced.py)
    state_files = [a for a in args if plot_state.opens_as_plot(a)]
    args = [a for a in args if a not in state_files]
    request = cli.parse(args)
    if request.list_projections:
        return _list_projections()
    if request.list_only:
        store = dm.DatasetStore()
        files = [layer.file for layer in request.layers if layer.file]
        if not files:
            print("--list needs a FILE", file=sys.stderr)
            return 2
        status = max(cli.list_variables(f, store) for f in dict.fromkeys(files))
        store.close_all()
        return status

    # Only the program name goes to Qt, which would otherwise try to read
    # options of its own out of ours.
    zoom.apply_at_startup()                       # QT_SCALE_FACTOR, before Qt starts
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(prefs.ORG)
    apply_button_look()
    prepare_application(app)
    from esdtools.ui.scroll_guard import ScrollGuard
    ScrollGuard.install(app)

    perf.enable(request.timing or bool(prefs.get("timing_log")))
    # Settings › Problem log: what went wrong, kept on this computer, for
    # About › Report a problem… (core/problem_log.py); Qt's warnings too.
    from esdtools.core import problem_log
    if problem_log.install(APP_VERSION, on=bool(prefs.get("problem_log"))):
        _log_qt_messages()
    opening.IN_PIECES = bool(prefs.get("read_in_pieces"))
    dm.set_file_locking(bool(prefs.get("hdf5_file_locking")))
    from esdtools.core import unit_text
    unit_text.ENABLED = bool(prefs.get("tidy_units"))
    unit_text.BRACKETS = str(prefs.get("unit_brackets") or "parens")
    from esdtools.core import timeline
    timeline.ALIGN = str(prefs.get("time_align") or "hold")
    if request.teacher:
        from esdtools.core import exercise as EX
        EX.set_teacher_mode(True)
    window = MainWindow(request)
    window._timing_flag = request.timing
    window.show()
    # The heavy libraries on a thread once the window is up, and the startup
    # report when asked for (app/startup.py).
    from esdtools.app import startup
    startup.schedule(app)
    if state_files:
        QTimer.singleShot(0, lambda w=window: w.resume(os.path.abspath(state_files[0])))
    if received:
        # Started by Climate Analysis, with a result to open.
        QTimer.singleShot(0, lambda w=window: w.receive_message(bridge.read_payload(received)))
    code = app.exec()
    # Nothing of the program stays behind (app/quitting.py).
    from esdtools.app import quitting
    window.deleteLater()
    del window
    return quitting.finish(code)


def _list_projections() -> int:
    from esdtools.core import map_bridge as mb
    try:
        names = mb.projection_names()
        regions = list(mb.load()[0].REGIONS)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Projections (--projection accepts the name or the key):")
    for category, key, label in names:
        print(f"  {label:<28} {key:<26} {category}")
    print("\nRegions (--region):")
    print("  " + ", ".join(regions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
