"""
data_page.py

The Data page: the session's datasets on the left, the one picked on the
right. A dataset is a file (or pattern of files, or OPeNDAP URL, opened as
Plot Studio opens them), one variable or several, and what of them the
analyses use: all time steps or a range (shared with other datasets while
"Sync time" is on), a level, the units, and a region.

The variable picker is Plot Studio's: a filter by number of dimensions
(All, 2D, 3D, 4D, ...), the list, and a box to type a name into.
"""
from __future__ import annotations

import html
import os
from typing import List, Optional, Set

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QCompleter, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from esdtools.app.load_common import (
    DIM_FILTER_KEYS, FILE_FILTER, PathTabCompleter, _open_error, show_time_bounds,
    time_bounds_row,
)
from esdtools.core import data_model as dm
from esdtools.core import units as U
from esdtools.tools.analysis import memory
from esdtools.tools.analysis.region import RegionPicker
from esdtools.tools.analysis.session import Input, Session
from esdtools.tools.analysis.timesteps import find_step, item_text
from esdtools.tools.analysis.widgets import BUTTON_GAP, ROW_GAP, ToggleRow
from esdtools.ui import icons
from esdtools.ui import theme as T
from esdtools.ui.pages import page_header
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, IconButton, InfoPanel, PrimaryButton, SectionTitle,
    SegmentedControl, VariableCombo, divider, set_state,
)

SEARCH_W = 220
TIME_MODES = {"all": "All steps", "range": "Range"}
VAR_MODES = {"one": "One variable", "several": "Several"}


def esc(text) -> str:
    return html.escape(str(text))


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


class StepBox(QComboBox):
    """A time step, by picking it from the list (each shows its number and
    date) or by typing a step number (19) or a date (1996-01-15) and Enter.
    `side` is "start" or "stop": which way a date between steps goes."""

    picked = Signal(int)
    note = Signal(str)

    def __init__(self, side: str, parent=None):
        super().__init__(parent)
        self.side = side
        self._labels: List[str] = []
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setFixedHeight(T.CTRL_H)
        self.setMinimumWidth(230)
        self.setMaxVisibleItems(20)
        self.setToolTip("Pick a step, or type its number (19) or a date (1996-01-15, 1996-01, "
                        "1996) and press Enter. A date between steps goes to the nearest "
                        "step inside the range.")
        edit = self.lineEdit()
        if edit is not None:
            edit.setPlaceholderText("Step number or date")
            edit.editingFinished.connect(self._typed)
        completer = self.completer()
        if completer is not None:
            completer.setFilterMode(Qt.MatchContains)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.activated.connect(self.picked.emit)

    def set_labels(self, labels: List[str]):
        self._labels = [str(t) for t in labels]
        width = len(str(len(self._labels)))
        blocked = self.blockSignals(True)
        self.clear()
        self.addItems([item_text(i, t, width) for i, t in enumerate(self._labels)])
        self.blockSignals(blocked)

    def label(self, index: int) -> str:
        return self._labels[index].strip() if 0 <= index < len(self._labels) else ""

    def pick(self, text: str) -> bool:
        """What was typed: a step number or a date. False (and why, on
        `note`) if it's neither, or outside the steps."""
        text = (text or "").strip()
        for i in range(self.count()):                  # an entry of the list, as is
            if self.itemText(i).strip() == text:
                return self._choose(i, "")
        index, why = find_step(self._labels, text, self.side)
        if index is None:
            self.note.emit(why)
            self.setCurrentIndex(self.currentIndex())     # back to the step in use
            return False
        return self._choose(index, why)

    def _choose(self, index: int, why: str) -> bool:
        self.setCurrentIndex(index)
        self.note.emit(why)
        self.picked.emit(index)
        return True

    def _typed(self):
        edit = self.lineEdit()
        text = edit.text() if edit is not None else ""
        if isinstance(text, str) and text.strip() != self.itemText(self.currentIndex()).strip():
            self.pick(text)


def usable(info: Optional[dm.DatasetInfo], var: dm.VarInfo):
    """(ok, why not): can an analysis take this variable? Numbers with at
    least one dimension, and not a bounds variable."""
    if var.reason.startswith("unreadable"):
        return False, var.reason
    if not var.dims:
        return False, "a single value"
    low = var.name.lower()
    if "bnds" in low or "bounds" in low or low.endswith("_bnd"):
        return False, "cell bounds"
    try:
        kind = info.dataset[var.name].dtype.kind if info is not None else "f"
    except Exception:                          # noqa: BLE001
        kind = "f"
    if kind not in "iufc":
        return False, "not numbers"
    return True, ""


class DatasetEditor(QWidget):
    """The form for one dataset."""

    changed = Signal()
    removeRequested = Signal()
    analyseRequested = Signal()
    #: The time steps were changed here (synced datasets follow).
    spanChanged = Signal()
    #: "Sync time" was switched (on: take the other synced datasets' range).
    syncToggled = Signal(bool)
    #: The file's time axis switched between its bounds and its time variable.
    timeAxisChanged = Signal(str)

    def __init__(self, item: Input, session: Session, parent=None):
        super().__init__(parent)
        self.item = item
        self.session = session
        self.info: Optional[dm.DatasetInfo] = None
        self._loading = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(10)
        col.addWidget(self._build_name_card())
        # Where the dataset came from (sent from Plot Studio), when it says.
        self.origin = InfoPanel("info")
        self.origin.setVisible(bool(item.note))
        if item.note:
            self.origin.set_text(esc(item.note).replace("\n", "<br>"))
        col.addWidget(self.origin)
        col.addWidget(self._build_file_card())
        col.addWidget(self._build_variable_card())
        col.addWidget(self._build_subset_card())
        col.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        if item.variables:                     # restored with several variables
            self.var_mode.set_value("several")
            self._show_var_mode(True)
        if item.path:
            self.load_file(item.path)
        else:
            self._refresh()

    # ======================================================================
    # Building
    # ======================================================================
    def _build_name_card(self) -> QWidget:
        card = Card()
        lay = QHBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 10, 12, 10)
        lay.setSpacing(ROW_GAP)
        lay.addWidget(_field_label("Name"))
        self.name_edit = QLineEdit(self.item.name)
        self.name_edit.setFixedHeight(T.CTRL_H)
        self.name_edit.setMaximumWidth(320)
        self.name_edit.setToolTip("What the analysis pages and results call this dataset")
        self.name_edit.editingFinished.connect(self._on_name)
        lay.addWidget(self.name_edit)
        lay.addStretch()
        remove = DangerButton("Remove", "trash")
        remove.setToolTip("Take this dataset out of the session (the file is untouched)")
        remove.clicked.connect(self.removeRequested.emit)
        lay.addWidget(remove)
        self.preview_btn = GhostButton("Preview", "chart")
        self.preview_btn.setToolTip("A quick look: the time mean, or the area-mean series")
        self.preview_btn.clicked.connect(self.preview)
        lay.addWidget(self.preview_btn)
        self.go_btn = PrimaryButton("Analyse", "sliders")
        self.go_btn.setToolTip("Choose an analysis for this dataset")
        self.go_btn.clicked.connect(self.analyseRequested.emit)
        lay.addWidget(self.go_btn)
        return card

    def _build_file_card(self) -> QWidget:
        card = Card()
        lay = QHBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, 12, 12)
        lay.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(SectionTitle("datafile", "Data file"))
        row = QHBoxLayout()
        row.setSpacing(ROW_GAP)
        self.path_edit = QLineEdit()
        self.path_edit.setFixedHeight(T.CTRL_H)
        self.path_edit.setPlaceholderText(
            "Path to a NetCDF file, a pattern such as atm_*.nc, or an OPeNDAP URL")
        self.path_edit.setToolTip(
            "Press Enter to open. Tab completes a file or folder name.\n\n"
            "Several files open as one dataset: tas_*.nc, tas_{1990..1999}.nc, or "
            "re:tas_\\d{4}\\.nc. A URL opens a remote OPeNDAP dataset.")
        self.path_edit.returnPressed.connect(
            lambda: self.load_file(self.path_edit.text(), wait=False))
        row.addWidget(self.path_edit, 1)
        browse = IconButton("folder", "Browse for a file  (Ctrl/⌘+O)")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)
        left.addLayout(row)
        self.path_note = QLabel()
        self.path_note.setObjectName("Muted")
        self.path_note.setWordWrap(True)
        self.path_note.setVisible(False)
        left.addWidget(self.path_note)
        # Time bounds: Plot Studio's switch (load_common.time_bounds_row).
        self.bounds_row = time_bounds_row(self._on_time_bounds)
        left.addWidget(self.bounds_row)
        # The dates moved, as Plot Studio's Pre-process: Calendar does.
        from PySide6.QtWidgets import QDoubleSpinBox
        self.shift_row = QWidget()
        sr = QHBoxLayout(self.shift_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(ROW_GAP)
        sr.addWidget(_field_label("Move the dates by"))
        self.shift_box = QDoubleSpinBox()
        self.shift_box.setRange(-400.0, 400.0)
        self.shift_box.setDecimals(1)
        self.shift_box.setSuffix(" days")
        self.shift_box.setKeyboardTracking(False)
        self.shift_box.setFixedHeight(T.CTRL_H)
        self.shift_box.setMinimumWidth(120)
        self.shift_box.setToolTip(
            "Move every date of the file (negative: earlier), e.g. −15 for monthly means "
            "stamped at midnight on the 1st of the next month, so each falls in its own "
            "month. Matters most without time bounds. As Plot Studio's Pre-process: "
            "Calendar.")
        self.shift_box.valueChanged.connect(lambda v: self._on_shift(float(v)))
        sr.addWidget(self.shift_box)
        sr.addStretch()
        self.shift_row.setVisible(False)
        left.addWidget(self.shift_row)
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

    def _build_variable_card(self) -> QWidget:
        card = Card()
        row = QHBoxLayout(card)
        row.setContentsMargins(T.CARD_PAD, 12, 12, 12)
        row.setSpacing(16)
        col = QVBoxLayout()
        col.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(SectionTitle("database", "Variable"))
        # As on Plot Studio's Load Data page: the list by number of dimensions.
        self.dim_filter = SegmentedControl({"all": "All", **{k: k for k in DIM_FILTER_KEYS}},
                                           spacing=BUTTON_GAP)
        self.dim_filter.setToolTip("Show only the variables with this many dimensions")
        self.dim_filter.changed.connect(self._on_dim_filter)
        head.addWidget(self.dim_filter)
        head.addStretch()
        self.var_mode = SegmentedControl(VAR_MODES, spacing=BUTTON_GAP)
        self.var_mode.setToolTip("Several: analyses that can run on many variables run on "
                                 "each of those picked here")
        self.var_mode.changed.connect(self._on_var_mode)
        head.addWidget(self.var_mode)
        col.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self.combo_label = _field_label("Choose from the list")
        grid.addWidget(self.combo_label, 0, 0)
        grid.addWidget(_field_label("Or enter variable name"), 0, 1)
        self.var_combo = VariableCombo()
        self.var_combo.currentIndexChanged.connect(self._on_variable)
        grid.addWidget(self.var_combo, 1, 0)
        self.search_edit = QLineEdit()
        self.search_edit.setFixedHeight(T.CTRL_H)
        self.search_edit.setFixedWidth(SEARCH_W)
        self.search_edit.setPlaceholderText("Type a name, e.g. tas")
        self.search_edit.addAction(icons.icon("search", T.TEXT_MUTED, 16),
                                   QLineEdit.LeadingPosition)
        self.search_edit.returnPressed.connect(
            lambda: self.select_by_name(self.search_edit.text()))
        self.search_edit.textEdited.connect(lambda _t: self._set_hint(""))
        self.completer = QCompleter([], self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.activated.connect(
            lambda v: self.select_by_name(v if isinstance(v, str) else v.data()))
        self.search_edit.setCompleter(self.completer)
        grid.addWidget(self.search_edit, 1, 1)
        grid.setColumnStretch(0, 1)
        col.addLayout(grid)

        # Several variables: a list to tick, with All / None for what's shown.
        self.multi = QWidget()
        ml = QVBoxLayout(self.multi)
        ml.setContentsMargins(0, 4, 0, 0)
        ml.setSpacing(6)
        bar = QHBoxLayout()
        bar.setSpacing(ROW_GAP)
        self.all_btn = GhostButton("Select all usable", "check")
        self.all_btn.setToolTip("Every variable in the list that an analysis can take "
                                "(with the dimension filter above)")
        self.all_btn.clicked.connect(self.select_all)
        bar.addWidget(self.all_btn)
        none_btn = GhostButton("None")
        none_btn.clicked.connect(self.select_none)
        bar.addWidget(none_btn)
        self.multi_note = QLabel("")
        self.multi_note.setObjectName("Muted")
        bar.addWidget(self.multi_note, 1)
        ml.addLayout(bar)
        self.var_list = QListWidget()
        self.var_list.setMinimumHeight(180)
        self.var_list.itemChanged.connect(self._on_list_item)
        ml.addWidget(self.var_list)
        self.multi.setVisible(False)
        col.addWidget(self.multi)

        self.var_hint = QLabel("")
        self.var_hint.setObjectName("Hint")
        self.var_hint.setWordWrap(True)
        self.var_hint.setVisible(False)
        col.addWidget(self.var_hint)
        row.addLayout(col, 1)
        row.addWidget(divider(vertical=True))
        self.var_info = InfoPanel("info")
        self.var_info.setFixedWidth(T.INFO_W)
        row.addWidget(self.var_info, 0, Qt.AlignTop)
        return card

    def _build_subset_card(self) -> QWidget:
        card = Card()
        col = QVBoxLayout(card)
        col.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        col.setSpacing(10)

        # -- time --------------------------------------------------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(SectionTitle("clock", "Time steps"))
        self.time_mode = SegmentedControl(TIME_MODES, spacing=BUTTON_GAP)
        self.time_mode.set_value(self.item.time_mode)
        self.time_mode.changed.connect(self._on_time_mode)
        head.addWidget(self.time_mode)
        self.span_note = QLabel("")
        self.span_note.setObjectName("Muted")
        head.addWidget(self.span_note, 1)
        self.sync = ToggleRow("Sync time", self.item.sync_time,
                              "Datasets with this on share the same time range, matched "
                              "by date (so files with different time axes line up)")
        self.sync.toggled.connect(self._on_sync)
        head.addWidget(self.sync)
        col.addLayout(head)
        self.range_row = QWidget()
        rr = QHBoxLayout(self.range_row)
        rr.setContentsMargins(0, 0, 0, 0)
        rr.setSpacing(10)
        self.start_combo, self.stop_combo = StepBox("start"), StepBox("stop")
        for box in (self.start_combo, self.stop_combo):
            box.picked.connect(self._on_span)
            box.note.connect(self._on_step_note)
        rr.addWidget(_field_label("From"))
        rr.addWidget(self.start_combo)
        rr.addWidget(_field_label("to"))
        rr.addWidget(self.stop_combo)
        self.step_note = QLabel("")
        self.step_note.setObjectName("Muted")
        rr.addWidget(self.step_note, 1)
        col.addWidget(self.range_row)

        # -- level and units -------------------------------------------------------
        col.addWidget(divider())
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, T.FORM_LABEL_W)
        self.level_label = _field_label("Level")
        self.level_combo = QComboBox()
        self.level_combo.setFixedHeight(T.CTRL_H)
        self.level_combo.setMinimumWidth(210)
        self.level_combo.activated.connect(self._on_level)
        grid.addWidget(self.level_label, 0, 0)
        grid.addWidget(self.level_combo, 0, 1, 1, 3)
        grid.addWidget(_field_label("Units"), 1, 0)
        self.units_from = QComboBox()
        self.units_from.setFixedHeight(T.CTRL_H)
        self.units_from.setToolTip("What the data is in, when the file's units "
                                   "aren't recognised")
        self.units_from.activated.connect(self._on_units_from)
        grid.addWidget(self.units_from, 1, 1)
        self.units_arrow = QLabel("→")
        grid.addWidget(self.units_arrow, 1, 2)
        self.units_to = QComboBox()
        self.units_to.setFixedHeight(T.CTRL_H)
        self.units_to.setMinimumWidth(180)
        self.units_to.setToolTip("Convert on the fly: the analyses see the data in these "
                                 "units (the file is untouched)")
        self.units_to.activated.connect(self._on_units_to)
        grid.addWidget(self.units_to, 1, 3)
        self.units_note = QLabel("")
        self.units_note.setObjectName("Muted")
        self.units_note.setWordWrap(True)
        grid.addWidget(self.units_note, 1, 4)
        grid.setColumnStretch(4, 1)
        col.addLayout(grid)

        # -- region -------------------------------------------------------------------
        col.addWidget(divider())
        col.addWidget(SectionTitle("map", "Region"))
        self.region = RegionPicker("region")
        self.region.set_value(self.item.region, self.item.region_name)
        self.region.changed.connect(self._on_region)
        col.addWidget(self.region)
        return card

    # ======================================================================
    # File
    # ======================================================================
    def browse(self):
        start = (os.path.dirname(self.item.path)
                 if self.item.path and os.path.exists(self.item.path)
                 else memory.last_dir())
        path, _ = QFileDialog.getOpenFileName(self, "Open data file", str(start), FILE_FILTER)
        if path:
            self.load_file(path, wait=False)

    def load_file(self, path: str, wait: bool = True):
        """Open `path` for this input; with `wait` off, a file not opened yet
        is opened on a thread (as the Load Data page does, ui/background.py)."""
        path = dm.normalize_path(path)
        self.path_edit.setText(path)
        self.item.path = path
        self.path_note.setVisible(False)
        if not path:
            self.info = None
            self._refresh()
            return
        store = self.session.store
        if getattr(self.item, "formulas", None):
            store.register_formulas(path, self.item.formulas)   # (Plot Studio's)
        if not wait and store.get(path) is None:
            if getattr(self, "opening", "") == path:
                return
            from esdtools.ui import background
            self.opening = path
            self.file_info.set_text(f"<b>Opening {esc(os.path.basename(path) or path)}…</b>")

            def done(info, exc):
                self.opening = ""
                if dm.normalize_path(self.item.path) != path:
                    return                        # another file was asked for since
                self._file_opened(path, info, _open_error(exc) if exc is not None else "")

            background.run(lambda: store.open(path), done, name="open-file")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            info, error = store.open(path), ""
        except Exception as exc:              # noqa: BLE001 - anything xarray raises
            info, error = None, _open_error(exc)
        finally:
            QApplication.restoreOverrideCursor()
        self._file_opened(path, info, error)

    def _file_opened(self, path: str, info: Optional[dm.DatasetInfo], error: str):
        self.info = info
        set_state(self.path_edit, "invalid", info is None)
        if info is not None:
            self._match_time_axis(info)
        show_time_bounds(self.bounds_row, info)
        if info is None:
            self.file_info.set_text(f"<b>Could not open this file</b><br>{esc(error)}", "error")
        else:
            memory.set_last_dir(os.path.dirname(path))
            dims = ", ".join(f"{esc(k)}: {v}" for k, v in list(info.dims.items())[:6])
            files = f"Files: {info.n_files}<br>" if info.n_files > 1 else ""
            self.file_info.set_text(f"{files}Variables: {info.n_vars}<br>Dimensions: {dims}"
                                    f"<br>Format: {esc(info.format)}")
            self.completer.model().setStringList(list(info.variables))
            known = set(info.variables)
            self.item.variables = [v for v in self.item.variables if v in known]
            if self.item.variable not in known:
                self.item.variable = ""
        self._update_dim_filter()
        self._fill_variables()
        self._refresh()

    def _match_time_axis(self, info: dm.DatasetInfo):
        """The file's time axis as the dataset says (sent from Plot Studio:
        from its time bounds or not, the dates moved), else as the file is."""
        changed = False
        if self.item.time_from_bounds is not None \
                and bool(self.item.time_from_bounds) != info.time_from_bounds:
            info.set_time_from_bounds(bool(self.item.time_from_bounds))
            changed = True
        shift = float(self.item.time_shift_days or 0.0)
        if shift != info.time_shift_days:
            if shift:
                info.set_time_shift(shift)
                changed = True
            else:
                self.item.time_shift_days = info.time_shift_days
        self._show_shift(info)
        if changed:
            self.timeAxisChanged.emit(info.path)

    def _on_shift(self, days: float):
        if self.info is None or self._loading:
            return
        self.item.time_shift_days = self.info.set_time_shift(days)
        self.timeAxisChanged.emit(self.info.path)
        self._refresh()

    def _show_shift(self, info: Optional[dm.DatasetInfo]):
        has_time = info is not None and bool(info.time_dims())
        self.shift_row.setVisible(has_time)
        if has_time:
            blocked = self.shift_box.blockSignals(True)
            self.shift_box.setValue(float(info.time_shift_days or 0.0))
            self.shift_box.blockSignals(blocked)

    def _on_time_bounds(self, on: bool):
        if self.info is None:
            return
        self.item.time_from_bounds = self.info.set_time_from_bounds(on)
        self.timeAxisChanged.emit(self.info.path)

    def time_axis_changed(self):
        """The file's time axis changed (here or on another dataset of the file)."""
        show_time_bounds(self.bounds_row, self.info)
        if self.info is not None:
            self.item.time_from_bounds = self.info.time_from_bounds
            self.item.time_shift_days = self.info.time_shift_days
        self._show_shift(self.info)
        self._refresh()

    def _show_completions(self, names: List[str]):
        if not names:
            self.path_note.setVisible(False)
            return
        self.path_note.setText(f"{len(names)} match: " + "   ".join(names[:40]))
        self.path_note.setVisible(True)

    def _show_matches(self):
        text = self.path_edit.text().strip()
        if not text or not dm.is_pattern(text):
            self.path_note.setVisible(False)
            return
        try:
            files = dm.expand_pattern(dm.normalize_path(text))
            note = f"{len(files)} files match." if files else "No files match this pattern yet."
        except dm.DataError as exc:
            note = str(exc)
        self.path_note.setText(note)
        self.path_note.setVisible(True)

    # ======================================================================
    # Variables
    # ======================================================================
    def _usable(self, var):
        return usable(self.info, var)

    def _shown_variables(self) -> List[dm.VarInfo]:
        """The file's variables that the dimension filter lets through."""
        if self.info is None:
            return []
        group = self.dim_filter.value() or "all"
        return [v for v in self.info.variables.values() if group == "all" or v.dim_group == group]

    def _update_dim_filter(self):
        counts = {}
        for var in (self.info.variables.values() if self.info is not None else ()):
            counts[var.dim_group] = counts.get(var.dim_group, 0) + 1
        for key in DIM_FILTER_KEYS:
            n = counts.get(key, 0)
            label = key.replace("-D", "D")
            self.dim_filter.set_option_text(key, f"{label} ({n})" if n else label)
            self.dim_filter.set_option_visible(key, n > 0)
        groups = [k for k in DIM_FILTER_KEYS if counts.get(k)]
        self.dim_filter.setVisible(bool(groups))
        if self.dim_filter.value() not in ["all"] + groups:
            self.dim_filter.set_value("all")

    def _fill_variables(self):
        if self.info is None:
            blocked = self.var_combo.blockSignals(True)
            self.var_combo.clear()
            self.var_combo.blockSignals(blocked)
            self.var_list.clear()
            return
        group = self.dim_filter.value() or "all"
        variables = list(self.info.variables.values())
        only = None if group == "all" else [v.name for v in variables if v.dim_group == group]
        blocked = self.var_combo.blockSignals(True)
        chosen = self.var_combo.set_variables(variables, current=self.item.variable or None,
                                              only=only, grouped=(group == "all"),
                                              usable=self._usable)
        self.var_combo.blockSignals(blocked)
        if not self.item.variable and chosen and not self.item.variables:
            self.item.variable = chosen
        self._fill_list()

    def _fill_list(self):
        self._loading = True
        try:
            self.var_list.clear()
            picked = set(self.item.variables)
            for var in self._shown_variables():
                ok, why = self._usable(var)
                text = var.name + (f"   ({var.long_name})" if var.long_name else "")
                it = QListWidgetItem(text if ok else f"{text}  — {why}")
                it.setData(Qt.UserRole, var.name)
                flags = Qt.ItemIsUserCheckable | (Qt.ItemIsEnabled if ok else Qt.NoItemFlags)
                it.setFlags(flags)
                it.setCheckState(Qt.Checked if var.name in picked else Qt.Unchecked)
                self.var_list.addItem(it)
        finally:
            self._loading = False
        self._show_multi_note()

    def _on_dim_filter(self, group: str):
        self.dim_filter.set_value(group)
        self._fill_variables()

    def _show_var_mode(self, several: bool):
        self.multi.setVisible(several)
        self.var_combo.setVisible(not several)
        self.combo_label.setVisible(not several)

    def _on_var_mode(self, mode: str):
        several = mode == "several"
        self._show_var_mode(several)
        if several and not self.item.variables and self.item.variable:
            self.item.variables = [self.item.variable]
        elif not several and self.item.variables:
            self.item.variable = self.item.variables[0]
            self.item.variables = []
            self.var_combo.select_name(self.item.variable)
        self._fill_list()
        self._refresh()

    def _on_variable(self, _index: int):
        name = self.var_combo.current_name() or ""
        if name == self.item.variable:
            return
        self.item.variable = name
        self.search_edit.setText(name)
        self._reset_for_variable()

    def _reset_for_variable(self):
        self.item.level_index = None
        self._refresh()

    def select_by_name(self, text: str) -> bool:
        """The name typed in the box: pick it (or, with several, tick it)."""
        text = (text or "").strip()
        if not text or self.info is None:
            return False
        names = list(self.info.variables)
        match = text if text in names else next(
            (n for n in names if n.lower() == text.lower()), None)
        if match is None:
            self._set_hint(f"No variable named “{esc(text)}” in this file.", "error")
            return False
        ok, why = self._usable(self.info.variables[match])
        if not ok:
            self._set_hint(f"{esc(match)} can't be analysed ({esc(why)}).", "error")
            return False
        self._set_hint("")
        if match not in [v.name for v in self._shown_variables()]:
            self.dim_filter.set_value("all")           # filtered out: show them all
            self._fill_variables()
        if self.var_mode.value() == "several":
            if match not in self.item.variables:
                self.set_picked(self.item.variables + [match])
            self.search_edit.clear()
            return True
        self.var_combo.select_name(match)
        self.search_edit.setText(match)
        if self.item.variable != match:
            self.item.variable = match
            self._reset_for_variable()
        return True

    def set_picked(self, names: List[str]):
        """Several variables: these, in this order."""
        known = self.info.variables if self.info is not None else {}
        seen: Set[str] = set()
        self.item.variables = [n for n in names if n in known and not (n in seen or seen.add(n))]
        self.item.variable = self.item.variables[0] if self.item.variables else ""
        self._fill_list()
        self._refresh()

    def select_all(self):
        shown = [v.name for v in self._shown_variables() if self._usable(v)[0]]
        self.set_picked(self.item.variables + shown)

    def select_none(self):
        shown = {v.name for v in self._shown_variables()}
        self.set_picked([n for n in self.item.variables if n not in shown])

    def _on_list_item(self, it: QListWidgetItem):
        if self._loading:
            return
        name = it.data(Qt.UserRole)
        on = it.checkState() == Qt.Checked
        names = [n for n in self.item.variables if n != name] + ([name] if on else [])
        self.set_picked(names)

    def _show_multi_note(self):
        n = len(self.item.variables)
        usable_n = sum(1 for v in self._shown_variables() if self._usable(v)[0])
        self.multi_note.setText(f"{n} picked · {usable_n} usable in this list")

    def _set_hint(self, text: str, state: str = "normal"):
        self.var_hint.setText(text)
        self.var_hint.setVisible(bool(text))
        set_state(self.var_hint, "state", state)
        set_state(self.search_edit, "invalid", state == "error")

    def _var(self) -> Optional[dm.VarInfo]:
        if self.info is None:
            return None
        return self.info.variables.get(self.item.variable)

    # ======================================================================
    # Time, level, units, region
    # ======================================================================
    def time_values(self) -> List[Optional[float]]:
        var = self._var()
        if var is None or not var.time_dim or self.info is None:
            return []
        return self.info.time_values(var.time_dim)

    def _on_time_mode(self, mode: str):
        self.item.time_mode = mode
        if mode == "range" and self.item.time_stop is None:
            self.item.time_start = 0
        self._show_time()
        self.spanChanged.emit()
        self.changed.emit()

    def _on_span(self, _index: int = 0):
        start, stop = self.start_combo.currentIndex(), self.stop_combo.currentIndex()
        if stop < start:
            stop = start
            self.stop_combo.setCurrentIndex(stop)
        last = self.stop_combo.count() - 1
        self.item.time_start = max(0, start)
        self.item.time_stop = None if stop >= last else stop
        self._show_time()
        self.spanChanged.emit()
        self.changed.emit()

    def _on_step_note(self, text: str):
        self.step_note.setText(text)

    def set_span(self, mode: str, start: int, stop: Optional[int]):
        """From a synced dataset (indices into this dataset's own times)."""
        self.item.time_mode = mode
        self.item.time_start, self.item.time_stop = start, stop
        self.time_mode.set_value(mode)
        self._show_time()
        self.changed.emit()

    def _on_sync(self, on: bool):
        self.item.sync_time = on
        self.syncToggled.emit(on)

    def _show_time(self):
        n = self.stop_combo.count()
        is_range = self.item.time_mode == "range" and n > 0
        self.range_row.setVisible(is_range)
        if n:
            first, last = self.item.span(n)
            self.start_combo.setCurrentIndex(first)
            self.stop_combo.setCurrentIndex(last)
            dates = f"{self.start_combo.label(first)} to {self.stop_combo.label(last)}"
            self.span_note.setText(
                f"Steps {first + 1}–{last + 1} of {n}: {dates}" if is_range
                else f"{n} steps: {dates}")
        self.time_mode.setEnabled(n > 1)
        self.sync.setEnabled(n > 0)

    def _on_level(self, index: int):
        self.item.level_index = None if index <= 0 else index - 1
        self.changed.emit()

    def _fill_units(self, var: Optional[dm.VarInfo]):
        for box in (self.units_from, self.units_to):
            box.clear()
        if var is None:
            self.units_from.setVisible(False)
            self.units_arrow.setVisible(False)
            self.units_to.setEnabled(False)
            self.units_note.setText("")
            return
        hint = "precipitation" if U.looks_like_precipitation(
            var.name, var.long_name, var.standard_name) else ""
        known = U.recognise(var.units or "", hint)
        # Units the file doesn't name clearly: say what they are first.
        self.units_from.setVisible(not known)
        self.units_arrow.setVisible(not known)
        if not known:
            self.units_from.addItem(f"As stored ({var.units or 'no units'})", "")
            for q in U.quantities():
                for key in U.keys_for_quantity(q):
                    self.units_from.addItem(f"{U.label(key)}   ({q})", key)
            self.units_from.setCurrentIndex(max(0, self.units_from.findData(self.item.unit_from)))
        src = known or self.item.unit_from
        self.units_to.addItem(f"As stored ({var.units or 'no units'})", "")
        for key in (U.targets(src) if src else []):
            if key != src:
                self.units_to.addItem(U.label(key), key)
        i = self.units_to.findData(self.item.unit_to)
        if i < 0:
            self.item.unit_to = ""
        self.units_to.setCurrentIndex(max(0, i))
        self.units_to.setEnabled(self.units_to.count() > 1)
        if self.units_to.count() <= 1:
            self.units_note.setText("These units aren't recognised: say what they are "
                                    "to convert them." if not known else
                                    "Nothing to convert these units to.")
        elif len(self.item.variables) > 1:
            self.units_note.setText("Applies to each variable in units that convert.")
        else:
            self.units_note.setText("")

    def _on_units_from(self, _index: int):
        self.item.unit_from = self.units_from.currentData() or ""
        self._fill_units(self._var())
        self.changed.emit()

    def _on_units_to(self, _index: int):
        self.item.unit_to = self.units_to.currentData() or ""
        self.changed.emit()

    def _on_region(self, box, name: str):
        self.item.region, self.item.region_name = box, name
        self.changed.emit()

    def _on_name(self):
        name = self.name_edit.text().strip()
        if name and name != self.item.name:
            if self.session.find(name) is not None:
                self.name_edit.setText(self.item.name)
                return
            self.item.name = name
            self.changed.emit()

    def preview(self):
        from esdtools.tools.analysis.preview import preview
        preview(self.session, self.item, self)

    # ======================================================================
    def _refresh(self):
        var = self._var()
        if self.info is None and not self.item.path:
            self.file_info.set_text("No file loaded yet.<br>Pick one with the folder "
                                    "button, or type a path and press Enter.")
        names = self.item.names()
        if var is None:
            self.var_info.set_text("Choose a variable." if self.info is not None else "")
        else:
            dims = " × ".join(f"{d} ({n})" for d, n in zip(var.dims, var.shape, strict=True))
            more = f"<br><i>and {len(names) - 1} more</i>" if len(names) > 1 else ""
            self.var_info.set_text(f"<b>{esc(var.long_name or var.name)}</b><br>"
                                   f"{esc(var.units) or 'no units'}<br>{esc(dims)}{more}")
        for box in (self.start_combo, self.stop_combo, self.level_combo):
            box.clear()
        labels = self.info.time_labels(var.time_dim) if var is not None and var.time_dim \
            and self.info is not None else []
        texts = [lab.text for lab in labels]
        self.start_combo.set_labels(texts)
        self.stop_combo.set_labels(texts)
        self.step_note.setText("")
        self._show_time()
        if not texts:
            self.span_note.setText("No time axis" if var is not None else "")
        levels = self.info.level_labels(var.level_dim) if var is not None and var.level_dim \
            and self.info is not None else []
        self.level_label.setVisible(bool(levels))
        self.level_combo.setVisible(bool(levels))
        if levels:
            self.level_combo.addItem("All levels")
            self.level_combo.addItems(levels)
            li = self.item.level_index
            self.level_combo.setCurrentIndex(0 if li is None else min(li + 1, len(levels)))
        self._fill_units(var)
        self.go_btn.setEnabled(var is not None)
        self.preview_btn.setEnabled(var is not None)
        self.changed.emit()


def match_span(leader: DatasetEditor, follower: DatasetEditor):
    """The follower's (mode, start, stop) for the leader's range, by date:
    the first of its steps at or after the leader's first, the last at or
    before its last. None when their times don't overlap."""
    item = leader.item
    if item.time_mode != "range":
        return "all", 0, None
    lv, fv = leader.time_values(), follower.time_values()
    if not lv or not fv:
        return None
    first, last = item.span(len(lv))
    t0, t1 = lv[first], lv[last]
    if t0 is None or t1 is None or any(v is None for v in fv):
        # Times that aren't numbers: the same step numbers, if they fit.
        if last < len(fv):
            return "range", first, (None if last >= len(fv) - 1 else last)
        return None
    inside = [i for i, v in enumerate(fv) if t0 - 1e-9 <= v <= t1 + 1e-9]
    if not inside:
        return None
    start, stop = inside[0], inside[-1]
    return "range", start, (None if stop >= len(fv) - 1 else stop)


class DataPage(QWidget):
    """The datasets of the session, and the form for the one picked."""

    analyseRequested = Signal(str)          # the dataset's name

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.editors: List[DatasetEditor] = []
        self._syncing = False
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header("database", "Data",
                                  "The files and variables to analyse. Load as many as "
                                  "you like; every analysis can use any of them."))
        row = QHBoxLayout()
        row.setSpacing(12)

        side = Card()
        side.setFixedWidth(260)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.setSpacing(ROW_GAP)
        sl.addWidget(SectionTitle("layers", "Datasets"))
        self.list = QListWidget()
        self.list.setObjectName("DatasetList")
        self.list.setFrameShape(QListWidget.NoFrame)
        self.list.setWordWrap(True)
        self.list.currentRowChanged.connect(self._on_row)
        sl.addWidget(self.list, 1)
        add = GhostButton("Add dataset", "plus")
        add.setToolTip("Another file, or another variable of the same file  (Ctrl/⌘+N)")
        add.clicked.connect(lambda: self.add_dataset())
        sl.addWidget(add)
        same = GhostButton("Same file, another variable", "file")
        same.clicked.connect(self._add_same)
        sl.addWidget(same)
        row.addWidget(side)

        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        col.addLayout(row, 1)
        self.add_dataset()

    # ------------------------------------------------------------------
    def current(self) -> Optional[DatasetEditor]:
        i = self.list.currentRow()
        return self.editors[i] if 0 <= i < len(self.editors) else None

    def receive(self, item: Input) -> DatasetEditor:
        """A dataset sent from Plot Studio: added (in place of an empty
        first one) and shown."""
        blank = [e for e in self.editors if not e.item.path]
        editor = self.add_dataset(item=item)
        if len(self.editors) == 2 and blank and blank[0] is self.editors[0]:
            self._remove(blank[0])
        self.list.setCurrentRow(self.editors.index(editor))
        return editor

    def add_dataset(self, path: str = "", variable: str = "",
                    item: Optional[Input] = None) -> DatasetEditor:
        """A new dataset (on `path`), or `item` as it was (restored)."""
        if item is None:
            item = self.session.new_input(path="", variable=variable)
        else:
            self.session.add_input(item)
            path = ""                              # the editor opens item.path itself
        editor = DatasetEditor(item, self.session)
        editor.changed.connect(lambda e=editor: self._refresh_row(e))
        editor.removeRequested.connect(lambda e=editor: self._remove(e))
        editor.analyseRequested.connect(lambda e=editor: self.analyseRequested.emit(e.item.name))
        editor.spanChanged.connect(lambda e=editor: self.sync_times(leader=e))
        editor.syncToggled.connect(lambda on, e=editor: self.sync_times(joining=e) if on else None)
        editor.timeAxisChanged.connect(self._on_time_axis)
        self.editors.append(editor)
        self.stack.addWidget(editor)
        self.list.addItem(QListWidgetItem(item.name))
        self.list.setCurrentRow(len(self.editors) - 1)
        if path:
            editor.load_file(path)
            self.sync_times(joining=editor)
        self._refresh_row(editor)
        return editor

    def _add_same(self):
        cur = self.current()
        self.add_dataset(cur.item.path if cur is not None else "")

    def browse(self):
        cur = self.current()
        if cur is not None:
            cur.browse()
            self.sync_times(joining=cur)

    def _remove(self, editor: DatasetEditor):
        i = self.editors.index(editor)
        self.editors.pop(i)
        self.stack.removeWidget(editor)
        self.list.takeItem(i)
        self.session.remove_input(editor.item)
        editor.deleteLater()
        if not self.editors:
            self.add_dataset()

    # -- reset and restore --------------------------------------------------------
    def has_data(self) -> bool:
        return any(e.item.path for e in self.editors)

    def reset_settings(self):
        """Back to the start: one empty dataset."""
        for editor in list(self.editors):
            self.stack.removeWidget(editor)
            editor.deleteLater()
        self.editors.clear()
        self.list.clear()
        for item in list(self.session.inputs):
            self.session.remove_input(item)
        self.add_dataset()

    def state(self) -> list:
        return [e.item.to_json() for e in self.editors if e.item.path]

    def restore(self, saved) -> List[str]:
        """The datasets kept from last time; returns what couldn't be opened."""
        items = []
        for data in saved or []:
            try:
                items.append(Input.from_json(data))
            except (TypeError, ValueError):
                continue
        if not items:
            return []
        self.reset_settings()
        blank = self.editors[0]
        problems = []
        for item in items:
            editor = self.add_dataset(item=item)
            if editor.info is None:
                problems.append(item.path)
        self._remove(blank)
        return problems

    def _on_row(self, row: int):
        if 0 <= row < len(self.editors):
            self.stack.setCurrentWidget(self.editors[row])

    def _on_time_axis(self, path: str):
        for e in self.editors:
            if e.info is not None and e.info.path == path:
                e.time_axis_changed()

    # -- Sync time ------------------------------------------------------------------
    def sync_times(self, leader: Optional[DatasetEditor] = None,
                   joining: Optional[DatasetEditor] = None):
        """Synced datasets share a time range: `leader`'s goes to the others;
        a dataset `joining` the group takes the group's."""
        if self._syncing:
            return
        group = [e for e in self.editors if e.item.sync_time and e.time_values()]
        if joining is not None:
            if joining not in group:
                return
            others = [e for e in group if e is not joining]
            if not others:
                return
            leader, group = others[0], [joining]
        elif leader is None or leader not in group:
            return
        self._syncing = True
        try:
            for e in group:
                if e is leader:
                    continue
                span = match_span(leader, e)
                if span is None:
                    e.span_note.setText("No steps in the synced range")
                    continue
                e.set_span(*span)
        finally:
            self._syncing = False

    def _refresh_row(self, editor: DatasetEditor):
        if editor not in self.editors:
            return
        row = self.list.item(self.editors.index(editor))
        if row is not None:
            row.setText(f"{editor.item.name}\n{self.session.describe(editor.item)}"
                        if editor.item.path else f"{editor.item.name}\nno file yet")
        self.session.datasetsChanged.emit()
