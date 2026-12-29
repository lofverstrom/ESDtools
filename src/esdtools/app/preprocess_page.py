"""
preprocess_page.py

The Pre-process page (between Load Data and Plot in the sidebar): what to do
to a layer's data before it is drawn: units, masks, averages, anomalies and
dimension units. The steps themselves are registered in core/steps/ (each
with its settings, what it does and its exported code); preprocess.py runs
them, and units.py has the conversions.

This page has a card of its own for each of those; a step registered on
another card (a plug-in's) gets a card made from its fields. Each layer keeps
its own steps (LayerSpec.processing).
"""
from __future__ import annotations

import html
from typing import List, Optional

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.core import steps
from esdtools.ui import theme as T
from esdtools.core import units as U
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, InfoPanel, PrimaryButton, SectionTitle, SegmentedControl,
    Switch, fit_fields, fit_segment_button, icon_label,
)
from esdtools.ui.widgets import (
    StepPicker, add_group_header, flexible_combo, group_delegate, make_dark,
)
# Every helper of the page's, here too as before (from ... import keeps working).
from esdtools.app.preprocess_common import (
    ANOMALY_NOTES, AnomalyChoice, FileCombo, MASK_COMBO_MAX_W, MonthPicker, OPTION_GAP,
    OWN_CARDS, RADIANS, RowsChoice, TIME_MEAN_CHOICES, TIME_MEAN_ROWS,
    TIME_MEAN_TIPS, UNITS_LABEL_TIP, WEIGHT_TIPS, ZONAL_MEAN_TIP, _unit_name,
)
from esdtools.app.preprocess_calendar import CalendarPart
from esdtools.app.preprocess_dims import DimsPart
from esdtools.app.preprocess_averages import AveragesPart
from esdtools.app.preprocess_reference import ReferencePart
from esdtools.app.preprocess_mask import MaskPart
from esdtools.app.preprocess_units import UnitsPart


class PreprocessPage(CalendarPart, DimsPart, AveragesPart, ReferencePart, MaskPart, UnitsPart,
                     QWidget):
    """Emits `changed(index)` when a layer's processing changes, and
    `calculateRequested(index)` for Calculate (the window works the layers
    out on the Plot page's worker and reports back with calc_done)."""

    changed = Signal(int)
    calculateRequested = Signal(int)
    #: A file's dates were moved (Calendar): its path.
    timeAxisChanged = Signal(str)
    #: Analyze: Climate Analysis, with this layer (its position).
    analyseRequested = Signal(int)
    #: Averages › Trend map…: Climate Analysis's Trends page, with this layer.
    trendRequested = Signal(int)
    #: The layer picked in this page's own Layer box.
    layerChosen = Signal(int)
    #: Hatching only (the colormap hidden) was switched for a layer.
    hatchOnlyChanged = Signal(int)
    #: Go to Plot (top right, as on Load Data).
    goToPlot = Signal()
    #: "Copy pre-processing…" (the top bar, as on Load Data): another layer's
    #: steps for this one (the window asks which: copy_steps_dialog.py).
    copyStepsRequested = Signal(int)

    def __init__(self, store: dm.DatasetStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.layers: List[dm.LayerSpec] = []
        self.index = -1
        self._syncing = False
        #: Showing the steps of a field to subtract, in its own window
        #: (for_reference): no layer list, Plot buttons or Anomaly card.
        self._for_reference = False
        #: Whether a layer's data is already worked out (set by the window).
        self.is_calculated = None
        self._calc_rows = []
        self._calc_busy = False
        self._calc_started = 0.0
        self._calc_timer = QTimer(self)
        self._calc_timer.timeout.connect(self._tick_calc)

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
        scroll.setWidget(body)
        outer.addWidget(scroll)

        # -- header: which layer ---------------------------------------------------
        header = Card()
        # One line: the title; Hatching only, Copy pre-processing; Analyze and
        # Go to Plot, each button only as wide as its text (Go to Plot as on
        # Load Data). The layer and its Reset are in the grey box under it.
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 12, 12, 12)
        hl.setSpacing(12)
        hl.addWidget(icon_label("sliders", T.TEXT, 28))
        title = QLabel("Pre-process")
        title.setObjectName("PageTitle")
        self.title_label = title
        hl.addWidget(title)
        hl.addStretch()
        # Which layer: in the grey box under the bar, beside what it says
        # about that layer's variable (see self.info below), with its Reset.
        self.layer_combo = QComboBox()
        self.layer_combo.setFixedHeight(T.CTRL_H)
        flexible_combo(self.layer_combo, 240)
        self.layer_combo.currentIndexChanged.connect(self._on_layer)
        self.layer_combo.setToolTip("The layer whose pre-processing this page shows")
        # Filled and gridded: the colormap hidden, only the hatching drawn (the
        # same switch as on Load Data and the Plot page's Hatching card).
        self.hatch_only_box = QWidget()
        hb = QHBoxLayout(self.hatch_only_box)
        hb.setContentsMargins(0, 0, 6, 0)
        hb.setSpacing(8)
        tip = ("Draw this layer as its hatching only, with no colormap and no colorbar "
               "(p-values hatched where p < 0.05, say). On by itself for a variable named "
               "like a p-value or t-value. The same switch as on Load Data and the Plot "
               "page's Hatching card.")
        self.hatch_only_switch = Switch(False, tip)
        self.hatch_only_switch.toggled.connect(self._on_hatch_only)
        hb.addWidget(self.hatch_only_switch)
        hl_label = QLabel("Hatching only")
        hl_label.setToolTip(tip)
        hb.addWidget(hl_label)
        hl.addWidget(self.hatch_only_box)
        # Copy another layer's steps (as on Load Data), and undo them all (as
        # the Check card's "Reset all pre-processing" at the foot of the page).
        self.copy_steps_btn = GhostButton("Copy pre-processing", "sliders")
        self.copy_steps_btn.setToolTip(
            "Take another layer's Pre-process steps for this one: units, scale and offset, "
            "masks, averages, anomaly. You choose which; a step that may not suit this "
            "variable or file says why.")
        self.copy_steps_btn.clicked.connect(
            lambda _c=False: self.copyStepsRequested.emit(self.index))
        hl.addWidget(self.copy_steps_btn)
        self.reset_top_btn = DangerButton("Reset all pre-processing", "trash")
        self.reset_top_btn.setToolTip("Take every pre-processing step off this layer (each "
                                      "card's own Reset does one card)")
        self.reset_top_btn.clicked.connect(self._reset)
        self.plugin_btn = GhostButton("Analyze", "modes")
        self.plugin_btn.setToolTip(
            "Open Climate Analysis on its Home page (in this window, or its own: Settings > "
            "Studios), with this layer's file and variable on its Data page: EOFs, "
            "regressions, trends, climatologies and more.")
        self.plugin_btn.clicked.connect(lambda: self.analyseRequested.emit(self.index))
        make_dark(self.plugin_btn, "modes")     # the navy of Go to Plot, beside it
        hl.addWidget(self.plugin_btn)
        from esdtools.core import features
        if not features.analysis_enabled():             # (core/features.py)
            self.plugin_btn.setEnabled(False)
            self.plugin_btn.setToolTip(features.ANALYSIS_NOTE)
        self.go_btn = PrimaryButton("Go to Plot", dark=True)
        self.go_btn.setToolTip("Open the Plot page with these steps (they are worked out "
                               "on the way if Calculate hasn't done it yet)  (Ctrl/⌘+Enter)")
        self.go_btn.clicked.connect(lambda _c=False: self.goToPlot.emit())
        hl.addWidget(self.go_btn)
        for b in (self.copy_steps_btn, self.plugin_btn, self.go_btn):
            b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)   # as wide as their text
        col.addWidget(header)

        self.info = InfoPanel("info")
        # The layer chosen here, at the box's top right (its text beside it).
        self.info.layout().addWidget(self.layer_combo, 0, Qt.AlignTop)
        self.info.layout().addWidget(self.reset_top_btn, 0, Qt.AlignTop)
        col.addWidget(self.info)

        # -- detail: every N-th point (Load Data's bar; the window keeps them,
        # and the Plot page's Show box, in step) ------------------------------------
        from esdtools.app.load_common import DetailBar
        self.detail_bar = DetailBar()
        self.detail_bar.layout().setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.detail_bar)

        # -- calendar: move the dates -----------------------------------------------------
        col.addWidget(self._build_calendar_card())

        # -- units --------------------------------------------------------------------
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "datafile", "Units", "(K ↔ °C, cm/s ↔ m/s, g/g ↔ g/kg, "
                                             "Sv ↔ kg/s, m/s ↔ mm/day …)", "units")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(2, 1)            # (no wide label column: Units sits by its list)
        self.src_combo = QComboBox()
        self.src_combo.setFixedHeight(T.CTRL_H)
        flexible_combo(self.src_combo, 260)
        group_delegate(self.src_combo)        # its units grouped under headings
        self.src_combo.currentIndexChanged.connect(self._on_source)
        self.dst_combo = QComboBox()
        self.dst_combo.setFixedHeight(T.CTRL_H)
        flexible_combo(self.dst_combo, 260)
        self.dst_combo.currentIndexChanged.connect(self._on_target)
        self.dst_combo.setToolTip("Only conversions that make sense for the data's units are "
                                  "offered; every one works in both directions.")
        # One row: the data's units (as the file says them, first in the list;
        # the others there when the file's are missing or wrong) and what to
        # convert them to.
        self.src_combo.setToolTip("The data's units: as the file says them, or, when those "
                                  "aren't recognised or are wrong, choose what it is in")
        convert = QHBoxLayout()
        convert.setSpacing(10)
        convert.addWidget(self.src_combo)
        convert.addWidget(QLabel("→  convert to"))
        convert.addWidget(self.dst_combo)
        convert.addStretch(1)
        grid.addWidget(QLabel("Units"), 0, 0)
        grid.addLayout(convert, 0, 1, 1, 2)
        self.density = QDoubleSpinBox()
        self.density.setRange(1.0, 20000.0)
        self.density.setDecimals(1)
        self.density.setSuffix(" kg/m³")
        self.density.setFixedHeight(T.CTRL_H)
        self.density.setFixedWidth(160)
        self.density.valueChanged.connect(self._on_density)
        # Sea water unless switched to fresh water (or another density typed).
        self.fresh_water = Switch(False, f"Fresh water ({U.FRESHWATER_DENSITY:g} kg/m³) "
                                         f"instead of sea water ({U.SEAWATER_DENSITY:g} kg/m³)")
        self.fresh_water.toggled.connect(self._on_fresh_water)
        density_box = QWidget()
        dl = QHBoxLayout(density_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        dl.addWidget(self.density)
        dl.addSpacing(6)
        dl.addWidget(self.fresh_water)
        dl.addWidget(QLabel("Fresh water"))
        density_labels = self._grid_row(
            grid, 2, "Density", density_box,
            f"To turn a volume transport into a mass transport: sea water "
            f"({U.SEAWATER_DENSITY:g}) unless switched to fresh water "
            f"({U.FRESHWATER_DENSITY:g}).")
        self.density_widgets = (density_box, *density_labels)
        cl.addLayout(grid)

        cl.addWidget(QLabel("Anything else: value × scale + offset"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.scale = QLineEdit()
        self.offset = QLineEdit()
        self.units_label = QLineEdit()
        for w, hint, tip, width in (
                (self.scale, "e.g. 86400", "Multiply by (e.g. 1e3, or 86400)", 150),
                (self.offset, "e.g. -273.15", "Then add (e.g. -273.15)", 150),
                (self.units_label, "e.g. mm/month", "New units label, e.g. mm/month", 170)):
            w.setFixedHeight(T.CTRL_H)
            w.setFixedWidth(width)
            w.setPlaceholderText(hint)                 # short: the row fits the card
            w.setToolTip(UNITS_LABEL_TIP if w is self.units_label else tip)
            w.editingFinished.connect(self._on_custom)
        row.addWidget(QLabel("×"))
        row.addWidget(self.scale)
        row.addWidget(QLabel("+"))
        row.addWidget(self.offset)
        row.addWidget(QLabel("units"))
        row.addWidget(self.units_label)
        row.addStretch()
        cl.addLayout(row)
        col.addWidget(card)

        # -- coordinates & dimensions: radians, and the dimensions' units --------------------
        self._step_widgets = {}
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "sliders", "Coordinates & dimensions",
                   "(latitude and longitude in radians; any dimension in other units, "
                   "flipped or cropped)", "coords+dims")
        coords_step = steps.get("coords")
        if coords_step is not None:
            self._step_fields(coords_step, cl)
        # Which latitude and longitude to draw against: the variable's own
        # (found by the file's attributes and names), or any other of the
        # file's on the same grid (core/steps/coords.coordinate_choices): a
        # staggered grid's other points, or the right ones when the automatic
        # choice took the wrong. Hidden when there is no other.
        self.coords_pick_row = QWidget()
        pr = QHBoxLayout(self.coords_pick_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(10)
        pick_name = QLabel("Draw against")
        pick_name.setMinimumWidth(130)
        pr.addWidget(pick_name)
        self.coords_lat = QComboBox()
        self.coords_lon = QComboBox()
        for box, word in ((self.coords_lat, "latitude"), (self.coords_lon, "longitude")):
            box.setFixedHeight(T.CTRL_H)
            box.setMinimumWidth(150)
            box.setToolTip(
                f"The {word} this variable is drawn against: its own (found from the "
                "file's attributes and names) first, then the file's other variables on the "
                f"same grid that can be a {word}. On a staggered grid (CESM's ocean: TLAT, "
                "TLONG and ULAT, ULONG) or when the automatic choice took the wrong one. "
                "Every layer of this variable follows.")
            box.currentIndexChanged.connect(self._on_coords_pick)
        pr.addWidget(QLabel("Latitude"))
        pr.addWidget(self.coords_lat)
        pr.addWidget(QLabel("Longitude"))
        pr.addWidget(self.coords_lon)
        pr.addStretch(1)
        self.coords_pick = self.coords_lat       # (as before: the row's first box)
        cl.addWidget(self.coords_pick_row)
        self.coords_pick_row.setVisible(False)
        self.dims_grid_holder = QWidget()
        self.dims_grid = QGridLayout(self.dims_grid_holder)
        self.dims_grid.setContentsMargins(0, 0, 0, 0)
        self.dims_grid.setHorizontalSpacing(12)
        self.dims_grid.setVerticalSpacing(6)
        cl.addWidget(self.dims_grid_holder)
        note = QLabel("Units: how a dimension's values are shown on the axes of a Section "
                      "or Hovmöller and in the level lists (e.g. depth in cm as m or km). "
                      "Lengths and pressures are recognised from the file's units; others "
                      "take a factor and a units label of your own. Flip: the dimension's "
                      "values and the data along them in the opposite order, so the plot "
                      "runs the other way along that axis. Crop: only the values from .. to "
                      ".. (in the units shown), e.g. a Section from -30 to 60 °N and 0 to "
                      "1000 m deep. Flip and Crop are for Sections, Hovmöllers and lines (a "
                      "map's view is set on the Plot page). The data's values don't change.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        cl.addWidget(note)
        col.addWidget(card)

        # -- mask -----------------------------------------------------------------------
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "layers", "Mask", "(hide part of the data)", "mask")
        row = QHBoxLayout()
        row.setSpacing(10)
        # A range of values, kept (the rest hidden) or hidden itself: "Keep
        # only values from 0 to 50", "Hide values from -1 to 1".
        self.mask_mode = QComboBox()
        self.mask_mode.setFixedHeight(T.CTRL_H)
        self.mask_mode.addItem("Keep only", False)
        self.mask_mode.addItem("Hide", True)
        self.mask_mode.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.mask_mode.setToolTip("Keep only: the values in the range are kept, the rest "
                                  "hidden. Hide: the values in the range are hidden.")
        self.mask_mode.currentIndexChanged.connect(
            lambda _i: self._put("mask_between", bool(self.mask_mode.currentData())))
        self.mask_below = QLineEdit()
        self.mask_above = QLineEdit()
        for w, tip in ((self.mask_below, "The range's lower end (empty: no limit)"),
                       (self.mask_above, "The range's upper end (empty: no limit)")):
            w.setFixedHeight(T.CTRL_H)
            w.setFixedWidth(130)
            w.setPlaceholderText("no limit")
            w.setToolTip(tip)
            w.editingFinished.connect(self._on_cutoffs)
        row.addWidget(self.mask_mode)
        row.addWidget(QLabel("values from"))
        row.addWidget(self.mask_below)
        row.addWidget(QLabel("to"))
        row.addWidget(self.mask_above)
        row.addStretch()
        cl.addLayout(row)
        # Hide one value (or a few): a fill value such as -999, or exact zeros.
        row = QHBoxLayout()
        row.setSpacing(10)
        self.mask_equal = QLineEdit()
        self.mask_equal.setFixedHeight(T.CTRL_H)
        self.mask_equal.setFixedWidth(276)
        self.mask_equal.setPlaceholderText("none (e.g. -999, or 0)")
        self.mask_equal.setToolTip(
            "Hide values equal to these: one number, or several separated by commas "
            "(-999, 1e20). A value matches to within a millionth of itself; 0 matches "
            "exactly. Empty: none.")
        self.mask_equal.editingFinished.connect(self._on_equal)
        row.addWidget(QLabel("Hide values equal to"))
        row.addWidget(self.mask_equal)
        self.mask_equal_note = QLabel("")
        self.mask_equal_note.setObjectName("Muted")
        row.addWidget(self.mask_equal_note, 1)
        cl.addLayout(row)
        note = QLabel("In the units after the conversion above. For vectors, the range "
                      "and values apply to the speed. Masking comes before the anomaly, so "
                      "the means are taken over what is left.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        cl.addWidget(note)

        cl.addWidget(QLabel("Or by another variable, e.g. a land-sea mask"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(3, 1)
        self.mask_file = FileCombo()
        flexible_combo(self.mask_file, 300)    # as wide as the row: long file names
        self.mask_file.setToolTip(
            "The file the mask is in: this layer's own, or any other file open in "
            "Plot Studio (other layers' files). Browse… for another.")
        self.mask_file.editingFinished.connect(self._on_mask_file)
        browse = GhostButton("Browse", "folder")
        browse.clicked.connect(self._browse_mask)
        grid.addWidget(QLabel("File"), 0, 0)
        grid.addWidget(self.mask_file, 0, 1, 1, 3)
        grid.addWidget(browse, 0, 4, Qt.AlignLeft)
        self.mask_var = QComboBox()
        self.mask_var.setFixedHeight(T.CTRL_H)
        self.mask_var.setMinimumWidth(220)
        self.mask_var.currentIndexChanged.connect(self._on_mask_var)
        # Long entries ("sftlf (lat 192 × lon 288) · land.nc"): a row of its own,
        # as wide as the card, never wider (flexible_combo).
        flexible_combo(self.mask_var, 300)
        self.mask_var.setMaximumWidth(MASK_COMBO_MAX_W)     # not the card's whole width
        grid.addWidget(QLabel("Variable"), 1, 0)
        grid.addWidget(self.mask_var, 1, 1, 1, 2)
        self.mask_rule = QComboBox()
        self.mask_rule.setFixedHeight(T.CTRL_H)
        for key, text in P.MASK_RULES.items():
            self.mask_rule.addItem(text, key)
        self.mask_rule.currentIndexChanged.connect(self._on_mask_rule)
        self.mask_rule.setSizeAdjustPolicy(QComboBox.AdjustToContents)   # its words in full
        grid.addWidget(QLabel("Rule"), 2, 0)
        grid.addWidget(self.mask_rule, 2, 1, 1, 2)
        self.mask_threshold = QLineEdit()
        self.mask_threshold.setFixedHeight(T.CTRL_H)
        self.mask_threshold.setFixedWidth(90)
        self.mask_threshold.setToolTip("The threshold the rule compares the mask with")
        self.mask_threshold.editingFinished.connect(self._on_mask_threshold)
        grid.addWidget(self.mask_threshold, 2, 3, Qt.AlignLeft)
        # The mask's timestep: its own, or the layer's (Sync time), as on Load Data.
        self.mask_time_label = QLabel("Timestep")
        grid.addWidget(self.mask_time_label, 3, 0)
        self.mask_time = QComboBox()
        self.mask_time.setFixedHeight(T.CTRL_H)
        flexible_combo(self.mask_time, 220)
        self.mask_time.setMaxVisibleItems(18)
        self.mask_time.currentIndexChanged.connect(self._on_mask_time)
        grid.addWidget(self.mask_time, 3, 1)
        sync = QHBoxLayout()
        sync.setSpacing(8)
        self.mask_sync = Switch(True)
        self.mask_sync.setToolTip("On: the mask uses the layer's own timestep (when its time "
                                  "axis is as long). Off: the timestep chosen here.")
        self.mask_sync.toggled.connect(self._on_mask_sync)
        sync.addWidget(self.mask_sync)
        self.mask_sync_label = QLabel("Sync time")
        self.mask_sync_label.setToolTip(self.mask_sync.toolTip())
        sync.addWidget(self.mask_sync_label)
        sync.addStretch()
        grid.addLayout(sync, 3, 2, 1, 3)
        self.mask_time_note = QLabel()
        self.mask_time_note.setObjectName("Muted")
        self.mask_time_note.setWordWrap(True)
        grid.addWidget(self.mask_time_note, 4, 1, 1, 4)
        cl.addLayout(grid)
        note = QLabel("The mask should be on the data's grid. A mask on a different regular "
                      "grid is matched point by point to the nearest latitude and longitude. "
                      "A mask with a time axis uses the layer's timestep (Sync time) or the "
                      "one chosen here; with levels, the layer's level (same file) or its "
                      "first. Values in a land-sea fraction run 0 (sea) to 1 (land): "
                      "“≥ 0.5” keeps the land.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        cl.addWidget(note)

        # By a latitude/longitude region.
        row = QHBoxLayout()
        row.setSpacing(8)
        self.region_on = Switch(False)
        self.region_on.toggled.connect(lambda on: self._put("region_on", bool(on)))
        self.region_on.toggled.connect(self._show_region_enabled)
        row.addWidget(self.region_on)
        row.addWidget(QLabel("Or by a region:"))
        self.region_keep = SegmentedControl({"inside": "Keep inside", "outside": "Keep outside"},
                                            spacing=OPTION_GAP)
        self.region_keep.changed.connect(lambda v: self._put("region_keep", v))
        row.addWidget(self.region_keep)
        row.addStretch()
        cl.addLayout(row)
        # A box, or standard regions (the AR6 reference regions, the CMIP7
        # domains: core/ref_regions.py), each by its own outline.
        row = QHBoxLayout()
        row.setSpacing(8)
        self.region_kind = SegmentedControl({"box": "A box", "shapes": "Standard regions"},
                                            spacing=OPTION_GAP)
        self.region_kind.setToolTip("A box of latitude and longitude, or standard regions: "
                                    "the IPCC AR6 reference regions (CMIP6) and the CMIP7 "
                                    "domains, each by its own outline")
        self.region_kind.changed.connect(self._on_region_kind)
        row.addWidget(self.region_kind)
        row.addStretch()
        cl.addLayout(row)
        from esdtools.ui.region_picker import RegionPicker
        self.region_picker = RegionPicker()
        self.region_picker.changed.connect(lambda keys: self._put("region_shapes", list(keys)))
        cl.addWidget(self.region_picker)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.region_boxes = {}
        self.region_labels = []
        self.region_box_row = row
        for key, text, lo, hi in (("region_lat0", "Latitudes", -90, 90), ("region_lat1", "to", -90, 90),
                                  ("region_lon0", "Longitudes", -360, 360),
                                  ("region_lon1", "to", -360, 360)):
            label = QLabel(text)
            self.region_labels.append(label)
            row.addWidget(label)
            box = QDoubleSpinBox()
            box.setRange(lo, hi)
            box.setDecimals(2)
            box.setSuffix("°")
            box.setKeyboardTracking(False)
            box.setFixedHeight(T.CTRL_H)
            box.setMinimumWidth(128)
            box.valueChanged.connect(lambda v, k=key: self._put(k, float(v)))
            row.addWidget(box)
            self.region_boxes[key] = box
        row.addStretch()
        cl.addLayout(row)
        note = QLabel("A box of latitude and longitude: longitudes go east from the first to "
                      "the second, so 150 to −120 crosses the date line. Or standard "
                      "regions: the IPCC AR6 reference regions (Iturbide et al. 2020) and "
                      "the CMIP7 domains, each by its own outline (land regions reach into "
                      "the sea: add a land mask above for land only). Works on every grid "
                      "(by each point's own latitude and longitude); in a Section or "
                      "Hovmöller it masks before any averaging.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        cl.addWidget(note)

        # By another layer's filter: whatever that layer's own masks keep.
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel("Or as another layer's filter"))
        self.mask_layer = QComboBox()
        self.mask_layer.setFixedHeight(T.CTRL_H)
        flexible_combo(self.mask_layer, 260)
        self.mask_layer.setMaximumWidth(MASK_COMBO_MAX_W)
        self.mask_layer.setToolTip(
            "Keep this layer's data where another layer's masks keep theirs (its value "
            "range, mask variable and region), worked out on that layer's data at its own "
            "time step. The layers need the same grid.")
        self.mask_layer.currentIndexChanged.connect(self._on_mask_layer)
        row.addWidget(self.mask_layer)
        row.addStretch()
        cl.addLayout(row)
        self.mask_layer_note = QLabel("")
        self.mask_layer_note.setTextFormat(Qt.PlainText)
        self.mask_layer_note.setObjectName("Muted")
        self.mask_layer_note.setWordWrap(True)
        cl.addWidget(self.mask_layer_note)
        col.addWidget(card)

        # -- averages -------------------------------------------------------------------
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "clock", "Averages", "(a time mean, a zonal mean)", "averages")
        # In rows as on the Anomaly card: None; In time (with its from … to, its
        # months and its weights under it); In space (the zonal mean).
        self.tmean_seg = RowsChoice(TIME_MEAN_ROWS, TIME_MEAN_CHOICES, TIME_MEAN_TIPS)
        self.tmean_seg.changed.connect(self._on_tmean)
        cl.addWidget(self.tmean_seg)
        # From and to, each as Load Data's Timestep: a list to type in, and a
        # Step box with arrows beside it (StepPicker); one under the other.
        self.tmean_range = QWidget()
        rl = QGridLayout(self.tmean_range)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setHorizontalSpacing(10)
        rl.setVerticalSpacing(6)
        rl.setColumnStretch(2, 1)
        self.tmean_start = StepPicker()
        self.tmean_stop = StepPicker()
        for w, key, tip in ((self.tmean_start, "time_mean_start",
                             "The first step the mean includes (Monthly climatology: the "
                             "first of the base period). Type a step number to jump to it."),
                            (self.tmean_stop, "time_mean_stop",
                             "The last step the mean includes (Monthly climatology: the last "
                             "of the base period). Type a step number to jump to it.")):
            w.setToolTip(tip)
            w.currentIndexChanged.connect(lambda i, k=key: self._on_tmean_step(k, i))
        self.tmean_from = QLabel("From")
        rl.addWidget(self.tmean_from, 0, 0)
        rl.addWidget(self.tmean_start, 0, 1)
        rl.addWidget(QLabel("to"), 1, 0)
        rl.addWidget(self.tmean_stop, 1, 1)
        self.tmean_seg.add_row("", self.tmean_range)
        self.tmean_months = MonthPicker({"ANN": "Every month: the annual mean (Monthly climatology: "
                                                 "all 12 months)"}, spaced=True)
        self.tmean_months.changed.connect(self._on_months)
        self.tmean_seg.add_row("", self.tmean_months)
        self.tweights_seg = SegmentedControl({"length": "Length of each step",
                                              "equal": "Equal"}, tips=WEIGHT_TIPS,
                                             spacing=OPTION_GAP)
        self.tweights_seg.changed.connect(lambda v: self._put("time_weights", v))
        r = self.tmean_seg.add_row("Weights", self.tweights_seg)
        self.tweights_label = self.tmean_seg.labels[r]
        # Year by year: a season the record has only part of (at its ends, or
        # at from … to): a DJF with no December before the first January.
        self.season_ends = SegmentedControl(
            {"drop": "Leave out", "keep": "Average the months there are"},
            tips={"drop": "Only whole seasons: a winter missing its December (at the start "
                          "of the record) or its January and February (at the end) is left "
                          "out",
                  "keep": "Every year, the months it has: the first and last seasons may be "
                          "an average of fewer months (marked “part” on the time bar)"},
            spacing=OPTION_GAP)
        self.season_ends.changed.connect(lambda v: self._put("season_ends", v))
        r = self.tmean_seg.add_row("Part seasons", self.season_ends)
        self.season_ends_label = self.tmean_seg.labels[r]
        self.tmean_note = QLabel()
        self.tmean_note.setObjectName("Muted")
        self.tmean_note.setWordWrap(True)
        cl.addWidget(self.tmean_note)
        self.tmean_warn = QLabel()
        self.tmean_warn.setWordWrap(True)
        self.tmean_warn.setStyleSheet(f"color: {T.DANGER}; font-weight: 600;")
        self.tmean_warn.hide()
        cl.addWidget(self.tmean_warn)
        zrow = QWidget()
        row = QHBoxLayout(zrow)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.zmean_on = QPushButton("Zonal mean")
        self.zmean_on.setObjectName("Segment")
        self.zmean_on.setProperty("pos", "single")
        self.zmean_on.setCheckable(True)
        self.zmean_on.setCursor(Qt.PointingHandCursor)
        self.zmean_on.setFixedHeight(30)
        fit_segment_button(self.zmean_on)
        self.zmean_on.setToolTip(ZONAL_MEAN_TIP)
        self.zmean_on.toggled.connect(lambda on: self._put("zonal_mean", bool(on)))
        row.addWidget(self.zmean_on)
        zlabel = QLabel("(along longitude, for a Section or Hovmöller; with any time mean)")
        zlabel.setObjectName("Muted")
        zlabel.setWordWrap(True)
        row.addWidget(zlabel, 1)
        self.tmean_seg.add_row("In space", zrow)
        # "Is this a record?": the step's rank among the same time of every
        # year at every point (core/ranks.py).
        rrow = QWidget()
        row = QHBoxLayout(rrow)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.rank_on = QPushButton("Rank among the years")
        self.rank_on.setObjectName("Segment")
        self.rank_on.setProperty("pos", "single")
        self.rank_on.setCheckable(True)
        self.rank_on.setCursor(Qt.PointingHandCursor)
        self.rank_on.setFixedHeight(30)
        fit_segment_button(self.rank_on)
        self.rank_on.setToolTip(
            "Show where the step ranks at every point among the same time of every year: "
            "1 = the highest on record (e.g. the warmest), the last = the lowest. Year by "
            "year: among the years' seasons; every step: among the same month of every year.")
        self.rank_on.toggled.connect(self._on_rank)
        row.addWidget(self.rank_on)

        def toggle(text, key, tip):
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setProperty("pos", "single")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(30)
            fit_segment_button(b)
            b.setToolTip(tip)
            b.toggled.connect(lambda on, k=key: self._put(k, bool(on)))
            row.addWidget(b)
            return b
        self.rank_colors = toggle(
            "Record colours", "rank_colors",
            "Draw the ranks in their own colours: the record high, the next 5, the rest, "
            "the next 5 from the bottom and the record low, with words on the colorbar "
            "(off: the layer's own colours)")
        self.rank_records = toggle(
            "Records only", "rank_records",
            "Only where the step is a record: the highest or the lowest of all the years "
            "(where was this year record-breaking?)")
        self.rank_label = QLabel("(1 = the highest on record: is this a record?)")
        self.rank_label.setObjectName("Muted")
        self.rank_label.setWordWrap(True)
        row.addWidget(self.rank_label, 1)
        r = self.tmean_seg.add_row("Rank", rrow)
        self.rank_row_label = self.tmean_seg.labels[r]
        self.rank_row = rrow
        # A linear trend at every point: Climate Analysis's Trends page, with this
        # layer (its level, units, region and time span) filled in.
        trow = QWidget()
        row = QHBoxLayout(trow)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.trend_btn = GhostButton("Trend map", "modes")
        self.trend_btn.setToolTip(
            "The linear trend at every point (per decade), with where it is significant "
            "(allowing for autocorrelation): Climate Analysis's Trends page opens with "
            "this layer filled in. Send to Plot Studio brings the map back as a layer.")
        self.trend_btn.clicked.connect(lambda: self.trendRequested.emit(self.index))
        row.addWidget(self.trend_btn)
        from esdtools.core import features
        if not features.analysis_enabled():             # (a Climate Analysis page)
            self.trend_btn.setEnabled(False)
            self.trend_btn.setToolTip(features.ANALYSIS_NOTE)
        tlabel = QLabel("(the trend per decade at every point, in Climate Analysis)")
        tlabel.setObjectName("Muted")
        tlabel.setWordWrap(True)
        row.addWidget(tlabel, 1)
        self.tmean_seg.add_row("Trend", trow)
        self.zmean_note = QLabel()
        self.zmean_note.setObjectName("Muted")
        self.zmean_note.setWordWrap(True)
        cl.addWidget(self.zmean_note)
        cl.addLayout(self._calc_row())
        col.addWidget(card)

        # -- anomaly --------------------------------------------------------------------
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "waves", "Anomaly", "(remove a mean)", "anomaly")
        self.anomaly_seg = AnomalyChoice()
        self.anomaly_seg.changed.connect(lambda v: self._put("anomaly", v))
        cl.addWidget(self.anomaly_seg)
        self.anomaly_note = QLabel()
        self.anomaly_note.setObjectName("Muted")
        self.anomaly_note.setWordWrap(True)
        cl.addWidget(self.anomaly_note)
        cl.addWidget(self._build_month_anomaly_box())
        cl.addWidget(self._build_reference_box())
        cl.addLayout(self._calc_row())
        self.anomaly_card = card
        col.addWidget(card)

        # -- steps registered without a card of the page's own ------------------------
        for step in steps.all_steps():
            if step.card not in OWN_CARDS and step.fields:
                col.addWidget(self._step_card(step))

        # -- check -------------------------------------------------------------------------
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(SectionTitle("chart", "Check", "(this layer's timestep and level)"), 1)
        check = GhostButton("Statistics & histogram")
        check.setToolTip("Minimum, maximum, mean, spread, percentiles and % missing, before "
                         "and after these steps, and a histogram of the values (the same "
                         "window as the Plot page's Levels & range card)")
        check.clicked.connect(self._check)
        head.addWidget(check)
        reset = DangerButton("Reset all pre-processing", "trash")
        reset.setToolTip("Take every pre-processing step off this layer (each card's own "
                         "Reset does one card)")
        reset.clicked.connect(self._reset)
        head.addWidget(reset)
        cl.addLayout(head)
        self.check_info = InfoPanel("info")
        self.check_info.set_text("Minimum, mean and maximum, before and after these steps.")
        cl.addWidget(self.check_info)
        col.addWidget(card)
        col.addStretch()
        self._show_empty()
        fit_fields(self)

    # ----------------------------------------------------------------------
    def _head(self, cl, icon: str, title: str, note: str, group: str):
        """A card's title, with its own Reset (in the danger red of Remove layer)."""
        row = QHBoxLayout()
        row.addWidget(SectionTitle(icon, title, note), 1)
        reset = DangerButton("Reset", "trash")
        reset.setFixedHeight(30)
        reset.setToolTip(f"Put everything in {title} back to how it was (for this layer)")
        reset.clicked.connect(lambda _c=False, g=group: self._reset_group(g))
        row.addWidget(reset)
        cl.addLayout(row)
        self._resets = getattr(self, "_resets", [])
        self._resets.append(reset)

    # ======================================================================
    # Which layer
    # ======================================================================
    def set_layers(self, layers: List[dm.LayerSpec], current: int = 0):
        self.layers = layers
        self._syncing = True
        try:
            self.layer_combo.clear()
            for spec in layers:
                what = spec.variable + (f" / {spec.v_variable}" if spec.plot_type == "vector"
                                        else "")
                if spec.combine:                # (pre-process the layers it's made from)
                    what = f"{spec.combine.get('expr', '')}: a formula of layers"
                self.layer_combo.addItem(f"{spec.name}  ·  {what or 'no variable yet'}")
            self.layer_combo.setCurrentIndex(max(0, min(current, len(layers) - 1)))
        finally:
            self._syncing = False
        self._on_layer(self.layer_combo.currentIndex())

    def for_reference(self, title: str) -> None:
        """This page for the steps of a field to subtract (Anomaly > Subtract a
        field > Its own steps…): `title` instead of "Pre-process", and no
        layer list, Analyze, Go to Plot, Hatching only, Calculate or Anomaly
        card (a field to subtract has no anomaly of its own)."""
        self._for_reference = True
        self.title_label.setText(title)
        for w in (self.layer_combo, self.hatch_only_box, self.copy_steps_btn, self.plugin_btn,
                  self.go_btn, self.anomaly_card):
            w.setVisible(False)
        for btn, bar, note in self._calc_rows:
            for w in (btn, bar, note):
                w.setVisible(False)
        self._calc_rows = []

    def _on_layer(self, index: int):
        if self._syncing:
            return
        self.index = index
        self._sync()
        self._sync_hatch_only()
        self.layerChosen.emit(index)

    # -- hatching only ---------------------------------------------------------------
    def _sync_hatch_only(self):
        spec = self._spec()
        field = spec is not None and spec.plot_type in dm.HATCH_ONLY_KINDS \
            and not self._for_reference
        self.hatch_only_box.setVisible(field)
        self.hatch_only_switch.blockSignals(True)
        self.hatch_only_switch.setChecked(field and dm.hatching_only(spec))
        self.hatch_only_switch.blockSignals(False)

    def _on_hatch_only(self, on: bool):
        spec = self._spec()
        if spec is None:
            return
        dm.set_hatching_only(spec, bool(on))
        self.hatchOnlyChanged.emit(self.index)

    def showEvent(self, event):
        self._sync_hatch_only()
        super().showEvent(event)

    def _spec(self) -> Optional[dm.LayerSpec]:
        return self.layers[self.index] if 0 <= self.index < len(self.layers) else None

    def _var(self) -> Optional[dm.VarInfo]:
        spec = self._spec()
        if spec is None or not spec.path or not spec.variable:
            return None
        info = self.store.get(spec.path)
        return info.variables.get(spec.variable) if info is not None else None

    def _hint(self, var: dm.VarInfo) -> str:
        return "precipitation" if U.looks_like_precipitation(
            var.name, var.long_name, var.standard_name) else ""

    # ======================================================================
    # Showing a layer's steps
    # ======================================================================
    def _inputs(self):
        return (self.src_combo, self.dst_combo, self.scale, self.offset, self.units_label,
                self.anomaly_seg, self.density, self.fresh_water, self.mask_mode, self.mask_below, self.mask_above,
                self.mask_equal,
                self.mask_file, self.mask_var, self.mask_rule, self.mask_threshold,
                self.region_on, self.region_keep, self.region_kind, self.region_picker,
                *self.region_boxes.values(),
                self.mask_layer,
                self.tmean_seg, self.tmean_start, self.tmean_stop, self.tmean_months,
                self.anom_start, self.anom_stop, self.anom_months,
                self.tweights_seg, self.season_ends, self.zmean_on, self.rank_on,
                self.rank_colors, self.rank_records,
                self.dims_grid_holder,
                self.shift_box, self.mid_month_btn,
                *(w for _f, w in getattr(self, "_step_widgets", {}).values()),
                *getattr(self, "_resets", []))

    def _show_region_enabled(self, on: bool) -> None:
        """Mask › Or by a region: Keep inside / outside and the latitudes and
        longitudes greyed while the switch is off (they do nothing then)."""
        for w in (self.region_keep, self.region_kind, self.region_picker,
                  *self.region_boxes.values(), *self.region_labels):
            w.setEnabled(bool(on))

    def _on_region_kind(self, kind: str) -> None:
        """A box, or standard regions: the other's controls hidden; back to A box
        forgets the regions (the box is kept as it was)."""
        self._show_region_kind(kind)
        if kind == "box":
            self._put("region_shapes", [])
        elif self.region_picker.keys():
            self._put("region_shapes", self.region_picker.keys())

    def _show_region_kind(self, kind: str) -> None:
        self.region_picker.setVisible(kind == "shapes")
        for w in (*self.region_boxes.values(), *self.region_labels):
            w.setVisible(kind == "box")

    def _show_empty(self):
        self.info.set_text("Choose a file and a variable on the Load Data page first. "
                           "The steps here are then kept with the layer.")
        for w in self._inputs():
            w.setEnabled(False)

    def _sync(self):
        var = self._var()
        spec = self._spec()
        if var is None or spec is None:
            self._show_empty()
            return
        for w in self._inputs():
            w.setEnabled(True)
        p = P.settings(spec.processing)
        hint = self._hint(var)
        recognised = U.recognise(var.units, hint)
        if hasattr(self, "coords_pick"):
            self._sync_coords_pick(spec, var)
        self._syncing = True
        try:
            # What the data is in: the file's units, or a choice.
            self.src_combo.clear()
            file_text = var.units or "no units in the file"
            shown_as = _unit_name(recognised) if recognised else ""
            self.src_combo.addItem(
                f"{file_text}"
                + (f"  ({shown_as})" if shown_as and shown_as != file_text else
                   "" if recognised else "  (not recognised: choose)")
                + "  · as in the file", "")
            # Grouped by what they measure, each group headed (a bold heading
            # with a line above it: widgets.add_group_header).
            for quantity in U.quantities():
                keys = U.keys_for_quantity(quantity)
                add_group_header(self.src_combo, f"{quantity.upper()}  ·  {len(keys)}")
                for key in keys:
                    self.src_combo.addItem(_unit_name(key), key)
                    self.src_combo.setItemData(self.src_combo.count() - 1,
                                               f"{_unit_name(key)} ({quantity})", Qt.ToolTipRole)
            i = self.src_combo.findData(p["unit_from"]) if p["unit_from"] else 0
            self.src_combo.setCurrentIndex(max(0, i))

            self._fill_targets(P.source_unit(var.units, p, hint), p["unit_to"])
            self.density.setValue(float(p["density"]))
            self.fresh_water.setChecked(float(p["density"]) == U.FRESHWATER_DENSITY)
            self.scale.setText("" if p["scale"] == 1.0 else f"{p['scale']:g}")
            self.offset.setText("" if p["offset"] == 0.0 else f"{p['offset']:g}")
            self.units_label.setText(p["units_label"])
            anomaly = p["anomaly"]
            self.anomaly_seg.set_value(anomaly)
            for key in ("time", "monthly", "seasonal"):
                self.anomaly_seg.set_option_enabled(
                    key, bool(var.time_dim),
                    "" if var.time_dim else f"{var.name} has no time axis")
            self.anomaly_note.setText(ANOMALY_NOTES.get(anomaly, ""))
            self._sync_reference(spec, var, p)
            self._sync_month_anomaly(spec, var, p)
            self.mask_mode.setCurrentIndex(1 if p.get("mask_between") else 0)
            self.mask_below.setText("" if p["mask_below"] is None else f"{p['mask_below']:g}")
            self.mask_above.setText("" if p["mask_above"] is None else f"{p['mask_above']:g}")
            if not self.mask_equal.hasFocus():
                self.mask_equal.setText(", ".join(f"{v:g}" for v in P.equal_values(p)))
            self.mask_equal_note.setText("")
            self.mask_file.setText(p["mask_file"])
            self._fill_mask_vars(p["mask_file"] or spec.path, p["mask_var"])
            i = self.mask_rule.findData(p["mask_rule"])
            self.mask_rule.setCurrentIndex(max(0, i))
            self.mask_threshold.setText(f"{float(p['mask_threshold']):g}")
            self.mask_threshold.setEnabled(p["mask_rule"] != "valid")
            self._sync_mask_time(spec, var, p)
            self.region_on.setChecked(bool(p["region_on"]))
            self.region_keep.set_value(p["region_keep"])
            for key, box in self.region_boxes.items():
                box.setValue(float(p[key]))
            shapes = list(p.get("region_shapes") or [])
            self.region_picker.set_keys(shapes)
            kind = "shapes" if shapes else ("shapes" if self.region_kind.value() == "shapes"
                                            and getattr(self, "_region_spec", None) is spec
                                            else "box")
            self._region_spec = spec
            self.region_kind.set_value(kind)
            self._show_region_kind(kind)
            self._show_region_enabled(bool(p["region_on"]))
            self._fill_mask_layers(spec, p)
            self._sync_averages(spec, var, p)
            self._sync_calendar(spec, var, p)
            self._sync_dims(spec, var)
            self._sync_steps(p)
        finally:
            self._syncing = False
        fit_fields(self)
        self._update_info()

    # ======================================================================
    # Changes
    # ======================================================================
    def _put(self, key: str, value):
        if self._syncing:
            return
        spec = self._spec()
        if spec is None:
            return
        if key == RADIANS:
            self._set_radians(bool(value))     # the file's: every layer of it
            self._update_info()
            return
        p = P.settings(spec.processing)
        p[key] = value
        # Keep only what differs from "do nothing", so a reset layer is clean
        # (but "in radians: off" said, so the file's coordinates go back).
        said = (spec.processing or {}).get(RADIANS)
        spec.processing = {k: v for k, v in p.items() if v != P.DEFAULTS[k]}
        if said is not None:
            spec.processing[RADIANS] = said
        if key == "anomaly":
            self.anomaly_note.setText(ANOMALY_NOTES.get(value, ""))
            self.ref_box.setVisible(value == "field")
            self._show_anom_box(value)
            if value == "field":
                self._show_ref_note()
        if key in ("time_mean", "time_mean_months"):
            self._show_anom_box(p.get("anomaly", "none"))   # (Year by year: its own months)
        if key in ("anomaly", "anom_start", "anom_stop", "anom_months", "anom_weights",
                   "time_mean", "time_mean_months", "sig_level", "sig_fdr"):
            var = self._var()
            if var is not None and p.get("anomaly") in ("time", "monthly", "seasonal"):
                self._show_month_anomaly_note(spec, var, p)
        if key in ("time_mean_months", "time_mean_start", "time_mean_stop", "season_ends"):
            var = self._var()
            if var is not None:
                self._check_tmean_steps(spec, var, p.get("time_mean", "none"))
        self._update_info()
        self.changed.emit(self.index)

    def _reset(self):
        spec = self._spec()
        if spec is None:
            return
        radians = (spec.processing or {}).get(RADIANS)
        spec.processing = {}
        if radians is not None:
            # (Coordinates in radians belong to the file: said off, so they go back.)
            self._set_radians(False)
        self._sync()
        self.changed.emit(self.index)

    # ======================================================================
    # Check
    # ======================================================================
    def _check(self):
        spec, var = self._spec(), self._var()
        if spec is None or var is None or dm.layer_problems(spec, self.store):
            self.check_info.set_text("This layer isn't ready yet (see Load Data).", "warning")
            return
        try:
            import dataclasses

            from esdtools.render import map_render
            plain = dataclasses.replace(spec, processing={})
            before, _p1 = map_render.prepare_layers([plain], self.store)
            after, probs = map_render.prepare_layers([spec], self.store)
            if not before or not after:
                raise ValueError("; ".join(_p1 + probs) or "nothing could be read")
            b, a = before[0], after[0]
            vector = b.kind == "vector"
            raw = np.asarray(b.u if vector else b.z, float)
            new = np.asarray(a.u if vector else a.z, float)
            from esdtools.core.unit_text import shown
            label = shown(a.units)
            problem = "; ".join(p.split(": ", 1)[-1] for p in probs)
        except Exception as exc:              # noqa: BLE001 - shown in the panel
            self.check_info.set_text(f"Couldn't compute: {html.escape(str(exc))}", "error")
            return

        def stats(a):
            n = a.size
            a = a[np.isfinite(a)]
            if not a.size:
                return "all missing"
            hidden = f"   ({100 * (1 - a.size / n):.0f}% missing)" if a.size < n else ""
            return f"min {a.min():.5g}   mean {a.mean():.5g}   max {a.max():.5g}{hidden}"
        text = (f"Before: {stats(raw)}  {html.escape(var.units)}<br>"
                f"After: {stats(new)}  {html.escape(label)}")
        if a.steps:
            text += f"<br>Done: {html.escape(a.steps)}"
        if vector:
            text += "<br>(the zonal component, U; V is treated the same way)"
        self.check_info.set_text(text + (f"<br>Problem: {html.escape(problem)}" if problem
                                         else ""), "warning" if problem else "normal")
        self._show_numbers_window(spec, b, a, raw, new, vector)

    def _show_numbers_window(self, spec, b, a, raw, new, vector: bool):
        """The same numbers window as a layer's Levels & range card: the
        numbers after and before the steps, and the histogram (in the layer's
        colors, its levels marked, for a filled or gridded layer)."""
        try:
            import dataclasses

            from esdtools.render import map_render
            from esdtools.ui import data_summary as ds
            lat = a.lat if getattr(a, "view", "map") == "map" else None
            stepped = bool(a.steps or spec.processing)
            fields = [ds.Field("After" if stepped else "Values", new, lat)]
            if stepped:
                fields.append(ds.Field("Before", raw, b.lat if getattr(b, "view", "map") == "map"
                                       else None))
            levels = colors = None
            if a.kind in ("filled", "gridded") and not vector:
                d = dataclasses.replace(a, settings=map_render.settings_for(a.kind,
                                                                             spec.settings))
                levels = map_render.field_levels(d)[0]
                colors = ds.layer_colors(d.settings, levels)
            heading = (a.label or spec.name) + (f"  ·  {a.when}" if a.when else "")
            note = f"Steps: {html.escape(a.steps)}." if a.steps else ""
            if vector:
                note += " The zonal component, U (V is treated the same way)."
            dlg = ds.open_numbers(self, "_numbers_dialog", f"The numbers · {spec.name}")
            from esdtools.core.unit_text import shown
            dlg.show_data(fields, shown(a.units), heading, levels=levels, colors=colors,
                          note=note)
        except Exception:                     # noqa: BLE001 - the panel's numbers stand
            import traceback
            traceback.print_exc()
