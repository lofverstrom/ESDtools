"""
load_page.py

The Load Data page: one LayerEditor per layer. Each editor owns a LayerSpec
and keeps it in step with the form: data file, variable (or, for a vector
layer, the zonal and meridional components side by side), timestep, level
and plot type.

The layout is the mockup's: a header card, a data-file card, one card with a
section per choice, and the add-layer card. It is budgeted to fit on a
laptop screen without scrolling, at the default window size:

    margins 12 + header 62 + file 92 + form 440 + add 108 + button 38
    + spacing 5 x 10  ~= 800 px

The scroll area stays only as a fallback for small screens. The main window
keeps one editor per layer in a stack, so switching layers is instant.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox, QButtonGroup, QComboBox, QCompleter, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QScrollArea, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from esdtools.core import data_model as dm
from esdtools.ui import icons
from esdtools.ui import theme as T
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, InfoPanel, PlotTypeCard, PrimaryButton, RoundAddButton,
    SectionTitle, SegmentedControl, SourceCard, Switch, VariableCombo, add_leading_icon,
    divider, icon_label, set_state,
)
from esdtools.ui.widgets import StepCombo, make_dark
# Every helper of the page's, here too as before (from ... import keeps working).
from esdtools.app.load_common import (
    DIM_FILTER_KEYS, PathTabCompleter,
    SEARCH_W, SECTION_GAP, SPIN_W, _Clickable, _hint, esc,
    time_bounds_row,
)
from esdtools.app.load_datafile import DataFilePart
from esdtools.app.load_variable import VariablePart
from esdtools.app.load_view import ViewPart
from esdtools.app.load_time_level import TimeLevelPart


class LayerEditor(DataFilePart, VariablePart, ViewPart, TimeLevelPart, QWidget):
    """The form for one layer."""

    #: Something about the layer changed (the sidebar row redraws).
    changed = Signal()
    goToPlot = Signal()
    #: "same" or "new": where the requested layer's data should come from.
    addLayerRequested = Signal(str)
    #: The Delete layer button (the window asks before removing).
    removeRequested = Signal()
    #: The timestep was changed here (by hand); synced layers follow.
    timeChanged = Signal()
    #: "Sync time" was switched (on: take the other synced layers' timestep).
    syncToggled = Signal(bool)
    #: "Load plot…": load a saved plot (the window does it).
    openStateRequested = Signal(str)       # "pstudio", "py", "" (either) or "example"
    #: Send this layer's data to Climate Analysis.
    analyseRequested = Signal()
    #: "Copy pre-processing…": take another layer's Pre-process steps (the
    #: window asks which, copy_steps_dialog.py).
    copyStepsRequested = Signal()
    #: From a layer ▾ copied another layer's Pre-process steps here (the
    #: Pre-process page shows them).
    processingCopied = Signal()
    #: The file's time axis was switched between time_bnds and time (every
    #: layer on the file shows the new times).
    timeAxisChanged = Signal(str)          # the file's path
    #: A formula of the file was made, changed or removed ("Formula…"): every
    #: layer on the file sees its variables again, and keeps the formulas.
    formulasChanged = Signal(str)          # the file's path

    def __init__(self, layer: dm.LayerSpec, store: dm.DatasetStore, parent=None):
        super().__init__(parent)
        self.layer = layer
        self.store = store
        self.info: Optional[dm.DatasetInfo] = None
        self.opening = ""                         # the file being opened on a thread, if any
        self._attempted_path = None
        # Which (dataset, dimension) each dropdown was last filled for, so a
        # variable change on the same axis does not rebuild 1200 entries.
        self._time_filled_for = None
        self._level_filled_for = None
        #: True while the V component is our guess rather than a choice. A
        #: layer that arrives with one (from the command line) keeps it.
        self._v_auto = not layer.v_variable
        self._vector_note = None              # (the vector pairing's note: _show_vector_note)
        self._add_open = True

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(self._build_header())
        col.addWidget(self._build_file_card())
        col.addWidget(self._build_main_card())
        col.addWidget(self._build_add_card())
        bottom = QHBoxLayout()
        bottom.addStretch()
        self.bottom_go = PrimaryButton("Go to Plot", dark=True)
        self.bottom_go.clicked.connect(self.goToPlot)
        # As wide as the one at the top (both as wide as their text).
        go_w = max(self.top_go.minimumWidth(), self.bottom_go.minimumWidth())
        for b in (self.top_go, self.bottom_go):
            b.setFixedWidth(go_w)
        bottom.addWidget(self.bottom_go)
        col.addLayout(bottom)
        col.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

        self._show_no_file()
        if layer.path:
            self.load_file(layer.path)
        else:
            self._refresh_all()
        self._refresh_hatch_only()

    def refresh_hatch_only(self):
        """Hatching only was switched elsewhere (Pre-process, the Plot page)."""
        self._refresh_hatch_only()

    def showEvent(self, event):
        self._refresh_hatch_only()
        super().showEvent(event)

    # ======================================================================
    # Construction
    # ======================================================================
    def _build_header(self) -> QWidget:
        card = Card()
        lay = QHBoxLayout(card)
        lay.setContentsMargins(18, 12, 12, 12)
        lay.setSpacing(12)
        lay.addWidget(icon_label("layers", T.TEXT, 28))
        self.title = QLabel(self.layer.name)
        self.title.setObjectName("PageTitle")
        lay.addWidget(self.title)
        lay.addStretch()
        self.remove_btn = DangerButton("Delete layer", "trash")
        self.remove_btn.setToolTip("Delete this layer. You'll be asked to confirm.")
        self.remove_btn.clicked.connect(lambda: self.removeRequested.emit())
        lay.addWidget(self.remove_btn)
        from PySide6.QtWidgets import QMenu
        open_btn = GhostButton("Load plot ▾", "folder")
        open_btn.setToolTip("Load a saved plot (a Plot Studio plot, .pstudio, or a Python "
                            "script exported from Plot Studio: its layers, map and figure), "
                            "or start from an example")
        open_btn.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0px; }")
        menu = QMenu(open_btn)
        menu.setToolTipsVisible(True)
        menu.addAction("A plot file…", lambda: self.openStateRequested.emit(""))
        act = menu.addAction("An example…", lambda: self.openStateRequested.emit("example"))
        act.setToolTip("Start from one of the example plots: pick it by its picture")
        open_btn.setMenu(menu)
        self.open_btn = open_btn
        lay.addWidget(open_btn)
        self.copy_steps_btn = GhostButton("Copy pre-processing", "sliders")
        self.copy_steps_btn.setToolTip(
            "Take another layer's Pre-process steps for this one: units, scale and "
            "offset, masks, averages, anomaly. You choose which; a step that may not suit "
            "this variable or file (units set for another variable, say) says why.")
        self.copy_steps_btn.clicked.connect(lambda: self.copyStepsRequested.emit())
        lay.addWidget(self.copy_steps_btn)
        self.analyse_btn = GhostButton("Analyze", "modes")
        self.analyse_btn.setToolTip(
            "Send this layer's file and variable to Climate Analysis (in this window, or "
            "its own: Settings > Studios), filled in on its Data page with the level, "
            "units, region, time span and dates used here: for EOFs, trends, "
            "climatologies and more.")
        self.analyse_btn.clicked.connect(lambda: self.analyseRequested.emit())
        make_dark(self.analyse_btn, "modes")    # the navy of Go to Plot, beside it
        lay.addWidget(self.analyse_btn)
        self.top_go = PrimaryButton("Go to Plot", dark=True)
        self.top_go.setToolTip("Open the Plot page  (Ctrl/⌘+Enter). Layers without a file "
                               "are left out, so the map can be set up first.")
        self.top_go.clicked.connect(self.goToPlot)
        lay.addWidget(self.top_go)
        return card

    def _build_file_card(self) -> QWidget:
        card = Card()
        lay = QHBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, 12, 12)
        lay.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(8)
        # The title, with the file's state at the right of its line ("◐ Loading…",
        # "✓ Loaded", "✕ Not opened"): room of its own, nothing else moves.
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(SectionTitle("datafile", "Data file"), 1)
        self._title_row = title_row
        left.addLayout(title_row)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setAcceptDrops(False)      # (a dropped file: the window opens it)
        self.path_edit.setFixedHeight(T.CTRL_H)
        self.path_edit.setPlaceholderText(
            "Path to a NetCDF file, a pattern such as atm_*.nc, or an OPeNDAP URL")
        self.path_edit.setToolTip(
            "Press Enter to open. Tab completes a file or folder name, as in a "
            "terminal.\n\nSeveral files open as one dataset (a time series split "
            "into files):\n"
            "  tas_*.nc              wildcards: * any text, ? one character, [0-9] a set\n"
            "  tas_{1990..1999}.nc   a range of numbers, or a list: tas_{1990,1995}.nc\n"
            "  re:tas_\\d{4}\\.nc      a regular expression on the file name (after re:)\n"
            "They are joined by their coordinates (usually time). With dask installed "
            "they are read as needed; without it, all at once.\n\n"
            "A URL opens a remote OPeNDAP dataset.")
        # Enter always (re)opens, so a file fixed on disk can be retried;
        # leaving the field opens it only if the text actually changed.
        self.path_edit.returnPressed.connect(self._on_path_entered)
        self.path_edit.editingFinished.connect(self._on_path_committed)
        row.addWidget(self.path_edit, 1)
        left.addLayout(row)
        # What Tab found, or how many files a pattern matches.
        self.path_note = QLabel()
        self.path_note.setObjectName("Muted")
        self.path_note.setWordWrap(True)
        self.path_note.setTextFormat(Qt.RichText)
        self.path_note.setVisible(False)
        left.addWidget(self.path_note)
        # Under the path, one row: the grid file (an unstructured mesh's
        # cells, core/grid_file.py) on the left, Browse… at the right end.
        # (The time-bounds switch is in the Timestep box.)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.bounds_row = time_bounds_row(self._on_time_bounds)
        self.grid_row = QWidget()
        gl = QHBoxLayout(self.grid_row)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(8)
        self.grid_btn = GhostButton("Grid file", "tiles")
        self.grid_btn.setToolTip(
            "A file with the mesh's cells: their corners, so each cell is drawn as itself "
            "(a cubed sphere's squares, MPAS's hexagons) instead of triangles between their "
            "centres. SCRIP (grid_corner_lat/lon), an ESMF mesh, UGRID, MPAS, or latitude "
            "and longitude bounds. It goes with the data's dimension of as many cells (ncol "
            "and grid_size); data without latitudes and longitudes takes the grid's centres.")
        self.grid_btn.clicked.connect(self._pick_grid_file)
        gl.addWidget(self.grid_btn)
        self.grid_note = QLabel("")
        self.grid_note.setObjectName("Muted")
        self.grid_note.setWordWrap(True)
        gl.addWidget(self.grid_note, 1)
        self.grid_clear = GhostButton("No grid file", "")
        self.grid_clear.setToolTip("Draw without the grid file again")
        self.grid_clear.clicked.connect(lambda: self._set_grid_file(""))
        gl.addWidget(self.grid_clear)
        self.grid_row.setVisible(False)
        row.addWidget(self.grid_row, 3)
        # While a file is being opened (a big one, or one read over the
        # internet: THREDDS, OPeNDAP): a turning sign and the seconds so far.
        self.busy_note = QLabel("")
        self.busy_note.setObjectName("Muted")
        self.busy_note.setVisible(False)
        # Short ("◐  Loading…  12 s", the file's name in its tooltip) and of a
        # fixed width, so nothing on the page moves or widens when it shows.
        self.busy_note.setFixedWidth(self._busy_width())
        self.busy_note.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self.busy_note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._title_row.addWidget(self.busy_note)
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(250)
        self._busy_timer.timeout.connect(self._tick_busy)
        self._busy_since = 0.0
        self._busy_name = ""
        row.addStretch(1)
        browse = GhostButton("Browse", "folder")
        browse.setToolTip("Browse for a file  (Ctrl/⌘+O)")
        browse.clicked.connect(self._browse)
        self.browse_btn = browse
        web = GhostButton("From the web", "waves")
        web.setToolTip("A public dataset from a list (sea surface temperature, reanalyses, "
                       "precipitation …), or any OPeNDAP address: read over the internet, "
                       "only the parts you plot")
        web.clicked.connect(self._from_web)
        self.web_btn = web
        # From a layer ▾: another layer's file (this variable kept) or its
        # variable, and whether the plot style comes along (_fill_from_layer).
        from PySide6.QtWidgets import QMenu
        from_layer = GhostButton("From a layer ▾", "layers")
        from_layer.setToolTip("Open the file of another layer here, or its variable too, "
                              "and choose whether the plot style (colors, levels …) "
                              "comes along. Greyed until another layer has a file.")
        # (Qt's own menu arrow hidden: the ▾ says it. Borrowed from Qt's style
        # sheet examples: https://doc.qt.io/qt-6/stylesheet-examples.html)
        from_layer.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0px; }")
        self.from_layer_menu = QMenu(from_layer)
        self.from_layer_menu.aboutToShow.connect(self._fill_from_layer)
        from_layer.setMenu(self.from_layer_menu)
        self.from_layer_btn = from_layer
        #: The other layers (dm.LayerSpec), set by the window; None: none known.
        self.others_source = None
        from_layer.setEnabled(False)
        # Find files: in a folder, by what the files hold (find_files_dialog.py).
        find = GhostButton("Find files", "search")
        find.setToolTip("Find netCDF files in a folder by what they hold (the variable, "
                        "monthly or daily, the experiment, the model), not by their names")
        find.clicked.connect(self._find_files)
        self.find_btn = find
        row.addWidget(from_layer, 0, Qt.AlignRight)
        row.addWidget(web, 0, Qt.AlignRight)
        row.addWidget(find, 0, Qt.AlignRight)
        row.addWidget(browse, 0, Qt.AlignRight)
        left.addLayout(row)
        self._tab = PathTabCompleter(self.path_edit, self._show_completions)
        self._match_timer = QTimer(self)
        self._match_timer.setSingleShot(True)
        self._match_timer.setInterval(350)
        self._match_timer.timeout.connect(self._show_matches)
        self.path_edit.textEdited.connect(lambda _t: self._match_timer.start())
        left.addStretch()
        lay.addLayout(left, 1)
        lay.addWidget(divider(vertical=True))
        self.file_info = InfoPanel("file")
        self.file_info.setFixedWidth(T.INFO_W)
        lay.addWidget(self.file_info)
        return card

    def _build_main_card(self) -> QWidget:
        card = Card()
        col = QVBoxLayout(card)
        col.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        col.setSpacing(SECTION_GAP)

        # -- what to plot against: a map, a section, a Hovmöller ------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(SectionTitle("chart", "Plot as"))
        # Line plot and Markers show for a variable with one dimension only
        # (_show_series_views).
        self.view_seg = SegmentedControl({**dm.VIEWS, **dm.SERIES_VIEWS}, spacing=6, tips={
            "line": "Its values along its one dimension (a time series, a profile), "
                    "joined by a line",
            "markers": "Its values along its one dimension, a marker at each"})
        self.view_seg.set_value(self.layer.view if self.layer.view in dm.VIEWS else "map")
        for key in dm.SERIES_VIEWS:
            self.view_seg.set_option_visible(key, False)
        self.view_seg.changed.connect(self._on_view)
        head.addWidget(self.view_seg)
        self.view_note = QLabel(dm.VIEW_NOTES.get(self.layer.view, ""))
        self.view_note.setObjectName("Muted")
        self.view_note.setWordWrap(True)
        head.addWidget(self.view_note, 1)
        col.addLayout(head)
        col.addWidget(divider())

        # -- variable, or the two components of a vector ------------------------
        var_row = QHBoxLayout()
        var_row.setSpacing(16)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self.var_title = SectionTitle("database", "Variable")
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.addWidget(self.var_title)
        # A new variable from a typed formula (ui/formula_dialog.py).
        self.formula_btn = GhostButton("Formula", "sigma")
        self.formula_btn.setToolTip(
            "A new variable worked out from this file's variables with a formula: "
            "sqrt(u**2 + v**2), tas - 273.15, pr * 86400 … Used like the file's own, and "
            "in the exported scripts")
        self.formula_btn.clicked.connect(self._formula)
        title_row.addStretch()
        # (next to All, the list's buttons: what the list shows, and one more)
        title_row.addWidget(self.formula_btn)
        # Which variables the list shows, by their number of dimensions. One
        # button per dimension count actually in the file (only 4-D shows if
        # that's all there is; a 5-D field like MOC gets its own 5-D button
        # rather than being lumped into a single catch-all with 4-D ones).
        self.dim_filter = SegmentedControl(
            {"all": "All", **{k: k for k in DIM_FILTER_KEYS}}, spacing=6)
        self.dim_filter.setToolTip(
            "Show only the variables with this many dimensions. 2-D: one map (lat × lon). "
            "3-D: adds time or a level. Higher counts add more, like MOC's 5.")
        self.dim_filter.changed.connect(self._on_dim_filter)
        title_row.addWidget(self.dim_filter)
        grid.addLayout(title_row, 0, 0)
        self.right_label = QLabel("Or enter variable name")
        self.right_label.setObjectName("FieldLabel")
        grid.addWidget(self.right_label, 0, 1, Qt.AlignLeft | Qt.AlignBottom)
        self.var_combo = VariableCombo()
        self.var_combo.currentIndexChanged.connect(self._on_variable_changed)
        grid.addWidget(self.var_combo, 1, 0)
        self.search_edit = QLineEdit()
        self.search_edit.setFixedHeight(T.CTRL_H)
        self.search_edit.setFixedWidth(SEARCH_W)
        self.search_edit.setPlaceholderText("Type a name, e.g. tas")
        self.search_edit.addAction(icons.icon("search", T.TEXT_MUTED, 16), QLineEdit.LeadingPosition)
        self.search_edit.returnPressed.connect(lambda: self._select_by_name(self.search_edit.text()))
        self.search_edit.textEdited.connect(lambda _t: self._set_var_hint(""))
        self.completer = QCompleter([], self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.activated.connect(self._on_completer)
        self.search_edit.setCompleter(self.completer)
        grid.addWidget(self.search_edit, 1, 1)
        # A vector layer swaps the search box for the meridional component, so
        # both components are chosen side by side, in the same place.
        self.v_combo = VariableCombo("Meridional (northward) component…")
        self.v_combo.set_badge("V")
        self.v_combo.setToolTip("The meridional (northward, V) component")
        self.v_combo.currentIndexChanged.connect(self._on_v_changed)
        self.v_combo.setVisible(False)
        grid.addWidget(self.v_combo, 1, 1)
        self.var_grid = grid
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 0)
        self.var_hint = _hint()
        grid.addWidget(self.var_hint, 2, 0, 1, 2)
        grid.addWidget(self._build_coords_row(), 3, 0, 1, 2)
        var_row.addLayout(grid, 1)
        # What the chosen variable is: its dimensions and their sizes.
        self.var_info = InfoPanel("info")
        self.var_info.setFixedWidth(T.INFO_W)
        var_row.addWidget(self.var_info, 0, Qt.AlignTop)
        col.addLayout(var_row)
        # What looks wrong with the variable (core/data_check.py), with fixes.
        from esdtools.ui.data_check_panel import DataCheckPanel
        self.check_panel = DataCheckPanel()
        self.check_panel.fixRequested.connect(self._apply_check_fix)
        self.check_panel.fixAllRequested.connect(self._apply_check_fixes)
        col.addWidget(self.check_panel)
        self._check_for = None
        col.addWidget(divider())

        # -- timestep --------------------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(SectionTitle("clock", "Timestep"))
        pick = QHBoxLayout()
        pick.setSpacing(12)
        # Typed in as on Pre-process: a step number (1000) or a date (1981-01)
        # jumps there (StepCombo); the Step box beside it, as before.
        self.time_combo = StepCombo()
        self.time_combo.setMinimumWidth(0)
        self.time_combo.setFixedHeight(T.CTRL_H)
        self.time_combo.setMaxVisibleItems(18)
        self.time_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.time_combo.setMinimumContentsLength(16)
        self.time_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        add_leading_icon(self.time_combo, "calendar", 16)
        self.time_combo.currentIndexChanged.connect(self._on_time_combo)
        pick.addWidget(self.time_combo, 1)
        self.time_spin = QSpinBox()
        self.time_spin.setFixedHeight(T.CTRL_H)
        self.time_spin.setMinimumWidth(SPIN_W)
        self.time_spin.setPrefix("Step ")
        self.time_spin.setKeyboardTracking(False)   # typing 150 must not visit 1 and 15
        self.time_spin.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.time_spin.setToolTip("Type a step number and press Enter, or use the arrows")
        self.time_spin.valueChanged.connect(self._on_time_spin)
        pick.addWidget(self.time_spin)
        self.sync_switch = Switch(self.layer.sync_time)
        self.sync_switch.setToolTip(
            "On: every layer from this file with Sync time on shows the same timestep, "
            "and changing it on one changes them all. Off: this layer keeps its own.")
        self.sync_switch.toggled.connect(self._on_sync)
        pick.addWidget(self.sync_switch)
        sync_label = QLabel("Sync time")
        sync_label.setObjectName("FieldLabel")
        sync_label.setToolTip(self.sync_switch.toolTip())
        pick.addWidget(sync_label)
        left.addLayout(pick)
        # Time axis from time_bnds (files that have time bounds).
        left.addWidget(self.bounds_row)
        row.addLayout(left, 1)
        self.time_info = InfoPanel("info")
        self.time_info.setFixedWidth(T.INFO_W)
        row.addWidget(self.time_info)
        self.time_box = self._boxed(col, row)

        # -- level ---------------------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.level_title = SectionTitle("layers", "Level", "(optional)")
        left.addWidget(self.level_title)
        self.level_combo = QComboBox()
        self.level_combo.setFixedHeight(T.CTRL_H)
        self.level_combo.setMaxVisibleItems(18)
        self.level_combo.setPlaceholderText("Select level…")
        self.level_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.level_combo.currentIndexChanged.connect(self._on_level_changed)
        left.addWidget(self.level_combo)
        row.addLayout(left, 1)
        self.level_info = InfoPanel("info")
        self.level_info.setFixedWidth(T.INFO_W)
        row.addWidget(self.level_info)
        self.level_box = self._boxed(col, row)

        # -- dimensions: a Section's axes, and how the others are taken --------------
        from esdtools.app.dims_panel import DimsPanel
        row = QHBoxLayout()
        row.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.dims_title = SectionTitle("sliders", "Dimensions")
        left.addWidget(self.dims_title)
        self.dims_panel = DimsPanel()
        self.dims_panel.changed.connect(self._on_dims_changed)
        left.addWidget(self.dims_panel)
        row.addLayout(left, 1)
        self.dims_info = InfoPanel("info")
        self.dims_info.setFixedWidth(T.INFO_W)
        row.addWidget(self.dims_info, 0, Qt.AlignTop)
        self.dims_box = self._boxed(col, row)

        # -- plot type -------------------------------------------------------------
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(SectionTitle("palette", "Plot type"), 1)
        col.addLayout(head)
        self.draw_as = QLabel("Draw as")
        self.draw_as.setObjectName("FieldLabel")
        self.style_seg = SegmentedControl(dm.VECTOR_STYLES, spacing=10)
        self.style_seg.setToolTip("How the vector layer is drawn")
        self.style_seg.changed.connect(self._on_vector_style)
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.type_group = QButtonGroup(self)
        self.type_group.setExclusive(True)
        self.type_cards = {}
        for key in dm.PLOT_TYPE_ORDER:
            kind = dm.PLOT_TYPES[key]
            card_btn = PlotTypeCard(key, kind.title, kind.subtitle)
            card_btn.clicked.connect(lambda _c=False, k=key: self._on_plot_type(k))
            self.type_group.addButton(card_btn)
            self.type_cards[key] = card_btn
            cards.addWidget(card_btn)
        col.addLayout(cards)
        # Filled and gridded: drawn as hatching only (the colormap hidden), the
        # same switch as Pre-process's and the Plot page's Hatching card.
        self.hatch_only_row = QWidget()
        hrow = QHBoxLayout(self.hatch_only_row)
        hrow.setContentsMargins(0, 0, 0, 0)
        hrow.setSpacing(10)
        tip = ("Draw this layer as its hatching only, with no colormap and no colorbar: "
               "e.g. p-values hatched where p < 0.05 over another layer's colors (set the "
               "hatching on the Plot page). On by itself for a variable named like a "
               "p-value or t-value. The same switch is on the Pre-process page and the "
               "Plot page's Hatching card.")
        self.hatch_only_switch = Switch(False, tip)
        self.hatch_only_switch.toggled.connect(self._on_hatch_only)
        hrow.addWidget(self.hatch_only_switch)
        label = QLabel("Hatching only: hide the colormap")
        label.setObjectName("FieldLabel")
        label.setToolTip(tip)
        hrow.addWidget(label)
        self.hatch_only_note = QLabel("")
        self.hatch_only_note.setObjectName("Muted")
        hrow.addWidget(self.hatch_only_note, 1)
        # One row of a fixed height under the plot types, whatever is chosen:
        # Draw as (a vector), Hatching only (filled, gridded), or empty
        # (contour), so nothing on the page moves when the type changes.
        self.type_options = QWidget()
        orow = QHBoxLayout(self.type_options)
        orow.setContentsMargins(0, 0, 0, 0)
        orow.setSpacing(10)
        # (Draw as at the right end, under the Vector card it belongs to.)
        orow.addWidget(self.hatch_only_row, 1)
        orow.addStretch(1)
        orow.addWidget(self.draw_as)
        orow.addWidget(self.style_seg)
        self.type_options.setFixedHeight(T.CTRL_H + 4)
        col.addWidget(self.type_options)
        return card

    # -- hatching only -----------------------------------------------------------------
    def _on_hatch_only(self, on: bool):
        dm.set_hatching_only(self.layer, bool(on))
        self._refresh_hatch_only()
        self.changed.emit()

    def _auto_hatch_only(self, var: Optional[dm.VarInfo] = None):
        """A p-value or t-value (by its name): hatching only, unless chosen."""
        var = var if var is not None else self._current_var()
        names = (self.layer.variable,) + ((var.name, var.long_name) if var is not None else ())
        dm.auto_hatching_only(self.layer, *names)
        self._refresh_hatch_only()

    def _refresh_hatch_only(self):
        field = self.layer.plot_type in dm.HATCH_ONLY_KINDS
        on = dm.hatching_only(self.layer)
        self.hatch_only_row.setVisible(field)
        self.hatch_only_switch.blockSignals(True)
        self.hatch_only_switch.setChecked(on)
        self.hatch_only_switch.blockSignals(False)
        self.hatch_only_note.setText(
            "(set by itself: the variable looks like a p-value or t-value)"
            if on and self.layer.settings.get("shading_auto") else "")
        for key, card in self.type_cards.items():
            if hasattr(card, "set_hatched"):
                card.set_hatched(key in dm.HATCH_ONLY_KINDS
                                 and self.layer.settings.get("shading", True) is False)

    @staticmethod
    def _boxed(col: QVBoxLayout, row) -> QWidget:
        """A section (and the divider under it) in a widget, to show or hide."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SECTION_GAP)
        lay.addLayout(row)
        lay.addWidget(divider())
        col.addWidget(box)
        return box

    def _build_add_card(self) -> QWidget:
        card = Card("AddCard")
        col = QVBoxLayout(card)
        col.setContentsMargins(14, 10, 14, 12)
        col.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        add_btn = RoundAddButton("Add a layer")
        add_btn.clicked.connect(self._request_add)
        head.addWidget(add_btn)
        title_box = _Clickable()
        title_box.setCursor(Qt.PointingHandCursor)
        title_box.clicked.connect(self._request_add)
        tl = QVBoxLayout(title_box)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        title = QLabel("Add another layer")
        title.setObjectName("AddTitle")
        tl.addWidget(title)
        sub = QLabel("Add a layer from the same file, a different file, or other layers.")
        sub.setObjectName("Muted")
        tl.addWidget(sub)
        head.addWidget(title_box)
        head.addStretch()
        self.collapse_btn = QToolButton()
        self.collapse_btn.setObjectName("Flat")
        self.collapse_btn.setCursor(Qt.PointingHandCursor)
        self.collapse_btn.setIconSize(QSize(20, 20))
        self.collapse_btn.setFixedSize(32, 32)
        self.collapse_btn.clicked.connect(lambda: self._set_add_open(not self._add_open))
        head.addWidget(self.collapse_btn)
        col.addLayout(head)

        self.add_body = QWidget()
        body = QHBoxLayout(self.add_body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        self.source_group = QButtonGroup(self)
        self.same_card = SourceCard("database", "From same file",
                                    "Open another variable from this file")
        self.new_card = SourceCard("", "From new file", "Select a different NetCDF file")
        # A layer worked out from the others (app/combine_editor.py): A - B …
        self.formula_card = SourceCard("sigma", "From other layers",
                                       "A formula of layers: A − B, (A + B) / 2 …")
        self.formula_card.setToolTip(
            "A layer worked out from other layers as their maps show them (after each "
            "one's Pre-process): a difference, a mean, a ratio … on the same grid")
        for c in (self.same_card, self.new_card, self.formula_card):
            self.source_group.addButton(c)
            body.addWidget(c)
        self.same_card.setChecked(True)
        col.addWidget(self.add_body)
        self._set_add_open(True)
        return card

    # ======================================================================
    # Public
    # ======================================================================
    def set_title(self, name: str):
        self.title.setText(name)

    def problems(self):
        return dm.layer_problems(self.layer, self.store)

    def focus_first_problem(self):
        """Put the cursor where the first problem can be fixed."""
        if not self.info:
            self.path_edit.setFocus()
        elif self.layer.plot_type == "vector" and not self.layer.v_variable:
            self.v_combo.setFocus()
        elif self.level_combo.isEnabled() and self.layer.level_index is None:
            self.level_combo.setFocus()
        else:
            self.var_combo.setFocus()

    def browse(self):
        self._browse()

    def processing_changed(self):
        """The Pre-process page changed this layer: dimensions shown in other
        units, a time mean (the Dimensions rows say time is averaged)."""
        var = self._current_var()
        self._refresh_level(var)
        self._refresh_dims(var)

    def sync_from_layer(self):
        """The Plot page changed something this form shows (the vector style,
        or the timestep from its time bar)."""
        self.style_seg.set_value(self.layer.vector_style)
        card = self.type_cards.get(self.layer.plot_type)   # (the Plot page's type chips)
        if card is not None and not card.isChecked():
            blocked = card.blockSignals(True)
            card.setChecked(True)
            card.blockSignals(blocked)
        self.sync_switch.setChecked(self.layer.sync_time)
        n = self.time_count()
        if n and 0 <= self.layer.time_index < n \
                and self.time_combo.currentIndex() != self.layer.time_index:
            self._set_time_index(self.layer.time_index)     # quietly: no signals
        if self.layer.view != "map" and self.dims_panel.needed():
            self.dims_panel.rebuild()

    #: The busy sign's frames (a quarter turn each tick).
    BUSY_FRAMES = "◐◓◑◒"

    #: The colors of the vector pairing's note in the Variable panel.
    NOTE_COLORS = {"warning": "WARNING", "error": "DANGER"}

    # ======================================================================
    # Plot type
    # ======================================================================
    def _refresh_plot_types(self, var: Optional[dm.VarInfo]):
        ok = var is not None and self._usable(var)[0]
        for key, card in self.type_cards.items():
            card.setEnabled(ok and not (key == "vector" and self.layer.view != "map"))
            card.setToolTip("Vectors are drawn on maps only" if key == "vector"
                            and self.layer.view != "map" else "")
        card = self.type_cards.get(self.layer.plot_type)
        if card is not None and not card.isChecked():
            card.setChecked(True)

    def _on_plot_type(self, key: str):
        if key == self.layer.plot_type:
            return
        self.layer.plot_type = key
        self._set_var_hint("")
        self._refresh_vector(self._current_var())
        self._auto_hatch_only()
        self.changed.emit()

    # ======================================================================
    # Vector: both components in the Variable section
    # ======================================================================
    def _refresh_vector(self, var: Optional[dm.VarInfo]):
        vector = self.layer.plot_type == "vector"
        self.search_edit.setVisible(not vector)
        self.v_combo.setVisible(vector)
        # The search box is short; the V box shares the row equally with U.
        self.var_grid.setColumnStretch(1, 1 if vector else 0)
        self.draw_as.setVisible(vector)
        self.style_seg.setVisible(vector)
        self.var_combo.set_badge("U" if vector else "")
        self.var_combo.setToolTip("The zonal (eastward, U) component" if vector else "")
        self.var_title.label.setText("Vector components" if vector else "Variable")
        self.right_label.setText("Meridional component (V)" if vector else "Or enter variable name")
        if not vector:
            if self._vector_note:
                self._vector_note = None
                self._update_var_info(var)
            return
        self.style_seg.set_value(self.layer.vector_style)
        if var is None or not var.plottable or self.info is None:
            self.v_combo.set_variables([], None, auto_first=False)
            self._show_vector_note(var, "Choose the zonal (U) component on the left and "
                                   "the meridional (V) component on the right.")
            return

        same_grid = [n for n, v in self.info.variables.items()
                     if n != var.name and v.plottable and v.dims == var.dims]
        keep = (not self._v_auto) and self.layer.v_variable in same_grid
        partner = self.layer.v_variable if keep else dm.find_vector_partner(var.name, self.info.variables)
        if not keep:
            self._v_auto = True
        chosen = self.v_combo.set_variables(list(self.info.variables.values()), partner,
                                            only=same_grid, auto_first=False)
        self.layer.v_variable = chosen
        self._update_vector_hint(var, guessed=not keep)

    def _update_vector_hint(self, var: dm.VarInfo, guessed: bool):
        v = self.layer.v_variable
        if not self.v_combo.count():
            self._show_vector_note(var, f"No other variable shares {esc(var.name)}'s grid, "
                                   "so there is nothing to pair it with.", "error")
        elif dm.vector_role(var) == "v":
            self._show_vector_note(var, f"{esc(var.name)} looks like a meridional component. "
                                   "The left box is the zonal (U) one.", "warning")
        elif not v:
            self._show_vector_note(var, f"No obvious meridional partner for {esc(var.name)}. "
                                   "Choose one on the right.", "warning")
        elif guessed:
            self._show_vector_note(var, f"Paired {esc(var.name)} with {esc(v)} automatically.")
        else:
            self._show_vector_note(var, "")

    def _show_vector_note(self, var, text: str, state: str = "normal") -> None:
        """How the vector's components were paired, in the Variable section's
        panel on the right (not under the boxes: the page doesn't move)."""
        self._vector_note = (text, state) if text else None
        set_state(self.search_edit, "invalid", state == "error")
        self._update_var_info(var)

    def _on_v_changed(self, *_):
        self.layer.v_variable = self.v_combo.current_name()
        self._v_auto = False
        var = self._current_var()
        if var is not None:
            self._update_vector_hint(var, guessed=False)
        self.changed.emit()

    def _on_vector_style(self, key: str):
        self.layer.vector_style = key
        self.changed.emit()

    # ======================================================================
    # Add layer
    # ======================================================================
    def _request_add(self):
        if self.formula_card.isChecked():
            self.addLayerRequested.emit("formula")
            return
        source = "same" if (self.same_card.isChecked() and self.info is not None) else "new"
        self.addLayerRequested.emit(source)

    def _set_add_open(self, is_open: bool):
        # A flag, not add_body.isVisible(): that is False for every editor
        # that is not the one on screen, which would make the toggle lie.
        self._add_open = is_open
        self.add_body.setVisible(is_open)
        self.collapse_btn.setIcon(icons.icon("chevron_up" if is_open else "chevron_down", T.TEXT, 20))
        self.collapse_btn.setToolTip("Hide options" if is_open else "Show options")
