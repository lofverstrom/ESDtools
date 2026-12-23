"""
series_dialog.py

Figures in bulk (core/series.py), the windows:

    SeriesDialog    "Make a series…" (Plot page): what varies across (and,
                    optionally, down the rows: a two-way series), which
                    members, differences from a reference, how they share
                    colors and arrows, where each one's name goes, and what
                    comes out (a multi-panel figure, a file per member, or
                    both). Also "Members…" on the Multi-panel page: the same
                    window for a series that exists, its kinds fixed.
    MemberPicker    one "what varies" and its members (used twice).
    FilesDialog     "Save each as a file…": folder, file names, format,
                    resolution.
    SeriesProgress  a small window while a series is worked out (the one
                    color range for all, the files), with Cancel.

Borrowed:
  * SeriesProgress follows Qt's QProgressDialog (a label, a bar and Cancel;
    https://doc.qt.io/qt-6/qprogressdialog.html), made from plain widgets
    so its buttons are the app's; the work itself runs on a thread with
    Plot Studio's own ui/task_runner.TaskRunner, as the Movie page's
    frames do (app/movie_page.py).
  * FilesBox's file names are filled as the Movie page's frame names are
    (core/timeline.frame_file_name), and its folder, format and resolution
    are remembered with QSettings as the other pages remember theirs
    (https://doc.qt.io/qt-6/qsettings.html).
  * Picking files and folders: QFileDialog.getOpenFileNames /
    getExistingDirectory (https://doc.qt.io/qt-6/qfiledialog.html).
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QProgressBar, QSpinBox, QVBoxLayout, QWidget,
)

from esdtools.app.movie_page import BUTTON_GAP, SETTINGS, muted
from esdtools.core import series as SR
from esdtools.ui import theme as T
from esdtools.ui.widgets import (
    DangerButton, GhostButton, InfoPanel, PrimaryButton, SegmentedControl,
)

#: What a series makes.
OUTPUTS = {"figure": "Multi-panel figure", "files": "A file per member", "both": "Both"}
#: Members shown as tick boxes in this many columns.
BOX_COLUMNS = 4


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


class FilesBox(QWidget):
    """Where each member's file goes: folder, names, format, resolution."""

    def __init__(self, parent=None):
        super().__init__(parent)
        settings = QSettings(*SETTINGS)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.folder = QLineEdit(str(settings.value("series/folder", "") or
                                    os.path.join(os.path.expanduser("~"), "series")))
        self.folder.setFixedHeight(T.CTRL_H)
        browse = GhostButton("Choose", "folder")
        browse.setFixedHeight(T.CTRL_H)
        browse.clicked.connect(lambda *_: self._choose())
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        self.pattern = QLineEdit(str(settings.value("series/pattern", "") or SR.FILE_PATTERN))
        self.pattern.setFixedHeight(T.CTRL_H)
        self.pattern.setToolTip("Each file's name: {member} (DJF, Jan, ...), {month}, {season}, "
                                "{var} (the variable) and {series} (the series' name)")
        self.format = SegmentedControl(SR.FILE_FORMATS, spacing=BUTTON_GAP)
        self.format.set_value(str(settings.value("series/format", "png")))
        self.dpi = QSpinBox()
        self.dpi.setRange(50, 1200)
        self.dpi.setValue(int(settings.value("series/dpi", 200) or 200))
        self.dpi.setSuffix(" dpi")
        self.dpi.setFixedHeight(T.CTRL_H)
        self.dpi.setFixedWidth(110)
        self.dpi.setToolTip("A picture's resolution (PNG, JPEG), at a figure 10 inches wide; "
                            "a PDF or SVG is the figure itself, any size")
        for r, (text, w) in enumerate((("Folder", row), ("File names", self.pattern),
                                       ("Format", self.format), ("Resolution", self.dpi))):
            grid.addWidget(_field_label(text), r, 0)
            if isinstance(w, QHBoxLayout):
                grid.addLayout(w, r, 1)
            elif w is self.pattern:
                grid.addWidget(w, r, 1)                 # as wide as there is room
            else:
                grid.addWidget(w, r, 1, Qt.AlignLeft)
        grid.setColumnStretch(1, 1)

    def _choose(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Where the files go", self.folder.text())
        if path:
            self.folder.setText(path)

    def value(self) -> Dict[str, Any]:
        out = {"folder": self.folder.text().strip(),
               "pattern": self.pattern.text().strip() or SR.FILE_PATTERN,
               "format": str(self.format.value() or "png"), "dpi": int(self.dpi.value())}
        settings = QSettings(*SETTINGS)
        for key in ("folder", "pattern", "format", "dpi"):
            settings.setValue(f"series/{key}", out[key])
        return out


class MemberPicker(QWidget):
    """What varies and which members: a kind (only those this plot allows),
    then its members as tick boxes (months, seasons, levels), From / To /
    Every (steps) or a list of files. Used twice by SeriesDialog: across
    (the columns) and, optionally, down the rows."""

    changed = Signal()

    def __init__(self, template: Dict[str, Any], store, available: Dict[str, str],
                 chosen: Optional[List[Dict[str, Any]]] = None, kind: str = "",
                 allow_none: bool = False, parent=None):
        super().__init__(parent)
        self.template, self.store, self.available = template, store, available
        self.allow_none = allow_none
        #: The members a series being changed has (their keys ticked).
        self.chosen = chosen
        self._boxes: List[QCheckBox] = []
        self._choices: List[Dict[str, Any]] = []
        self.files_list: List[str] = []
        self._excluded: Callable[[str], bool] = lambda key: False
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        self.kind = QComboBox()
        self.kind.setFixedHeight(T.CTRL_H)
        self.fixed = kind
        self._fill_kinds()
        self.kind.currentIndexChanged.connect(lambda *_: self._fill_members())
        col.addWidget(self.kind, 0, Qt.AlignLeft)
        self.problem = muted("")
        self.problem.setVisible(False)
        col.addWidget(self.problem)
        self.members_box = QGridLayout()
        self.members_box.setHorizontalSpacing(14)
        self.members_box.setVerticalSpacing(6)
        col.addLayout(self.members_box)
        tick = QHBoxLayout()
        tick.setSpacing(BUTTON_GAP)
        self.all_btn = GhostButton("All")
        # Highlighted (QPushButton#Ghost:checked) while every member is ticked,
        # whether by All or one by one.
        self.all_btn.setCheckable(True)
        self.none_btn = GhostButton("None")
        for b, on in ((self.all_btn, True), (self.none_btn, False)):
            b.setFixedHeight(30)
            b.clicked.connect(lambda *_, v=on: self._tick_all(v))
            tick.addWidget(b)
        tick.addStretch(1)
        self.tick_row = QWidget()
        self.tick_row.setLayout(tick)
        col.addWidget(self.tick_row)
        # Steps: from, to, every.
        self.steps_row = QWidget()
        sr = QHBoxLayout(self.steps_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(BUTTON_GAP)
        self.step_from, self.step_to, self.step_every = QSpinBox(), QSpinBox(), QSpinBox()
        for text, box in (("From step", self.step_from), ("to", self.step_to),
                          ("every", self.step_every)):
            box.setFixedHeight(T.CTRL_H)
            box.setFixedWidth(90)
            box.valueChanged.connect(lambda *_: self.changed.emit())
            sr.addWidget(QLabel(text))
            sr.addWidget(box)
        sr.addStretch(1)
        col.addWidget(self.steps_row)
        # Files: a list, with Add files… and Remove the last.
        self.files_row = QWidget()
        fr = QVBoxLayout(self.files_row)
        fr.setContentsMargins(0, 0, 0, 0)
        fr.setSpacing(6)
        self.files_view = QListWidget()
        self.files_view.setMinimumHeight(90)
        fr.addWidget(self.files_view)
        frb = QHBoxLayout()
        frb.setSpacing(BUTTON_GAP)
        add = GhostButton("Add files", "plus")
        add.clicked.connect(lambda *_: self._add_files())
        drop = GhostButton("Remove the last")
        drop.clicked.connect(lambda *_: self._drop_file())
        frb.addWidget(add)
        frb.addWidget(drop)
        frb.addStretch(1)
        fr.addLayout(frb)
        col.addWidget(self.files_row)
        self._fill_members()

    # -- kinds ----------------------------------------------------------------------
    def _fill_kinds(self) -> None:
        keep = self.kind_key() if self.kind.count() else self.fixed
        self.kind.blockSignals(True)
        self.kind.clear()
        if self.allow_none:
            self.kind.addItem("Nothing: one row", "")
        for key, words in SR.KINDS.items():
            if key == self.fixed or (not self.fixed and not self.available.get(key)
                                     and not self._excluded(key)):
                self.kind.addItem(words, key)
        i = self.kind.findData(keep)
        self.kind.setCurrentIndex(i if i >= 0 else 0)
        # A series being changed keeps its kind (its rows can still go).
        self.kind.setEnabled(not self.fixed or self.allow_none)
        self.kind.blockSignals(False)

    def exclude(self, excluded: Callable[[str], bool]) -> None:
        """Kinds that can't be chosen here (the other picker's, and those
        that change time as it does): taken out of the list."""
        before = self.kind_key()
        self._excluded = excluded
        self._fill_kinds()
        if self.kind_key() != before:
            self._fill_members()

    def kind_key(self) -> str:
        return str(self.kind.currentData() or "")

    # -- members --------------------------------------------------------------------
    def _clear_boxes(self) -> None:
        while self.members_box.count():
            item = self.members_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._boxes, self._choices = [], []

    def _fill_members(self) -> None:
        """The members this kind offers, as tick boxes (or the steps' From /
        To / Every, or the files' list)."""
        kind = self.kind_key()
        self._clear_boxes()
        self.say("")
        self.steps_row.setVisible(kind == "steps")
        self.files_row.setVisible(kind == "files")
        self.tick_row.setVisible(kind in ("months", "seasons", "levels"))
        choices: List[Dict[str, Any]] = []
        try:
            if kind == "months":
                choices = SR.month_members(self.template, self.store)
            elif kind == "seasons":
                choices = SR.season_members(self.template, self.store)
            elif kind == "levels":
                n = self._level_count()
                choices = SR.level_members(self.template, self.store, range(n))
            elif kind == "steps":
                n = self._step_count()
                for box in (self.step_from, self.step_to):
                    box.setRange(1, max(1, n))
                self.step_every.setRange(1, max(1, n))
                self.step_to.setValue(max(1, n))
                self.step_every.setValue(max(1, n // 12) if n > 24 else 1)
                self._steps_from_chosen(n)
            elif kind == "files":
                if self.chosen and self.fixed == "files":
                    self.files_list = [next(iter(m["change"].values()), {}).get("path", "")
                                       for m in self.chosen]
                elif not self.files_list:
                    self.files_list = self._starting_files()
                self._show_files()
        except SR.SeriesError as exc:
            self.say(str(exc))
        keys = {m["key"] for m in self.chosen} if self.chosen is not None else None
        for i, m in enumerate(choices):
            box = QCheckBox(m["label"])
            box.setChecked(keys is None or m["key"] in keys)
            box.toggled.connect(lambda *_: self.changed.emit())
            box.toggled.connect(lambda *_: self._sync_all())
            self.members_box.addWidget(box, i // BOX_COLUMNS, i % BOX_COLUMNS)
            self._boxes.append(box)
        self._choices = choices
        self._sync_all()
        self.changed.emit()

    def _steps_from_chosen(self, n: int) -> None:
        """A series being changed: From / To / Every as its steps were."""
        if not self.chosen or self.fixed != "steps":
            return
        steps = sorted(int(m["key"][1:]) for m in self.chosen
                       if str(m["key"]).startswith("t") and m["key"][1:].isdigit())
        if not steps:
            return
        self.step_from.setValue(steps[0] + 1)
        self.step_to.setValue(steps[-1] + 1)
        self.step_every.setValue(max(1, steps[1] - steps[0]) if len(steps) > 1 else 1)

    def _lead_var(self):
        specs = SR._specs(self.template)
        if not specs:
            return None, None
        return SR._var(self.store, specs[SR._lead(specs)])

    def _step_count(self) -> int:
        info, var = self._lead_var()
        return var.size_of(var.time_dim) if var is not None and var.time_dim else 0

    def _level_count(self) -> int:
        info, var = self._lead_var()
        return var.size_of(var.level_dim) if var is not None and var.level_dim else 0

    def _starting_files(self) -> List[str]:
        specs = SR._specs(self.template)
        lead = specs[SR._lead(specs)].path if specs else ""
        return [lead] if lead else []

    def _show_files(self) -> None:
        self.files_view.clear()
        for path in self.files_list:
            self.files_view.addItem(os.path.basename(path) or path)
        self.changed.emit()

    def _add_files(self) -> None:
        start = os.path.dirname(self.files_list[0]) if self.files_list else ""
        paths, _ = QFileDialog.getOpenFileNames(self, "Files with the same variable", start,
                                                "Data files (*.nc *.nc4 *.cdf *.grib *.grb "
                                                "*.grb2 *.zarr *.h5);;All files (*)")
        self.add_files(paths)

    def add_files(self, paths) -> None:
        for p in paths or []:
            if p and p not in self.files_list:
                self.files_list.append(p)
        self._show_files()

    def _drop_file(self) -> None:
        if len(self.files_list) > 1:
            self.files_list.pop()
        self._show_files()

    def _tick_all(self, on: bool) -> None:
        for box in self._boxes:
            box.setChecked(on)
        self._sync_all()
        self.changed.emit()

    def _sync_all(self) -> None:
        """All highlighted exactly when every member is ticked (clicking it
        again doesn't untick it: None does)."""
        every = bool(self._boxes) and all(box.isChecked() for box in self._boxes)
        self.all_btn.blockSignals(True)
        self.all_btn.setChecked(every)
        self.all_btn.blockSignals(False)

    def say(self, text: str) -> None:
        self.problem.setText(text)
        self.problem.setVisible(bool(text))

    def members(self) -> List[Dict[str, Any]]:
        """The members chosen, in order ([] for "Nothing")."""
        kind = self.kind_key()
        if kind == "steps":
            a, b = self.step_from.value() - 1, self.step_to.value() - 1
            every = max(1, self.step_every.value())
            return SR.step_members(self.template, self.store, range(a, b + 1, every))
        if kind == "files":
            return SR.file_members(self.template, self.files_list) if self.files_list else []
        return [m for m, box in zip(self._choices, self._boxes, strict=True) if box.isChecked()]


class SeriesDialog(QDialog):
    """Make a series from the Plot page's plot (or change one's members)."""

    def __init__(self, template: Dict[str, Any], store, parent=None,
                 series: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.template = template
        self.store = store
        self.editing = series
        self.spec: Optional[Dict[str, Any]] = None
        self.setWindowTitle("Change the series' members" if series else "Make a series")
        self.setModal(True)
        self.resize(680, 760)
        self.available = SR.available(template, store)

        col = QVBoxLayout(self)
        col.setContentsMargins(22, 18, 22, 16)
        col.setSpacing(10)
        head = QLabel(self.windowTitle())
        head.setObjectName("SectionTitle")
        col.addWidget(head)
        col.addWidget(muted(
            "Every member is this plot with one thing changed: colors, levels, titles, "
            "arrows and the map are the plot's. Change the plot later and update them all "
            "at once." if not series else
            "Tick the members the series should have; new ones are added to the figure, "
            "the ones left out are taken out of it."))
        not_here = [f"{SR.KINDS[k]}: {why}" for k, why in self.available.items() if why]
        self.not_here = muted("Not for this plot: " + "; ".join(not_here) + "."
                              if not_here and not series else "")
        self.not_here.setVisible(bool(not_here) and not series)
        col.addWidget(self.not_here)

        # -- across, and down the rows ----------------------------------------------
        col.addWidget(_field_label("What varies (across)"))
        self.cols = MemberPicker(template, store, self.available,
                                 chosen=series.get("members") if series else None,
                                 kind=series["kind"] if series else "")
        col.addWidget(self.cols)
        col.addWidget(_field_label("And down the rows"))
        rows_kind = (series.get("row_kind") or "") if series else ""
        self.rows = MemberPicker(template, store, self.available,
                                 chosen=(series.get("rows") or None) if series else None,
                                 kind=rows_kind, allow_none=True)
        self.rows.setToolTip("A second thing that varies, one row each: seasons × runs, "
                             "months × levels. Two kinds that both change the time shown "
                             "can't be combined.")
        col.addWidget(self.rows)
        self.cols.changed.connect(lambda: self._sync_pickers())
        self.rows.changed.connect(lambda: self._sync_minus())

        # -- differences -----------------------------------------------------------
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.minus = QComboBox()
        self.minus.setFixedHeight(T.CTRL_H)
        self.minus.setToolTip("Show every panel minus a reference: a column (each member "
                              "minus, say, the annual mean or the observations) or a row "
                              "(each column's member minus that row's)")
        self.minus.currentIndexChanged.connect(lambda *_: self._sync_diff())
        self.show_ref = QCheckBox("Show the reference itself")
        self.show_ref.setChecked(series.get("show_reference", True) if series else True)
        self.show_ref.setToolTip("Keep the reference's own panel (its values, not a "
                                 "difference), or leave it out")
        self.show_ref.toggled.connect(lambda *_: self._update_estimate())
        self.diff_colors = SegmentedControl(SR.DIFF_COLORS, spacing=BUTTON_GAP)
        self.diff_colors.set_value(series.get("diff_colors", "diverging") if series
                                   else "diverging")
        self.diff_colors.setToolTip("Differences in a diverging colormap centred on zero "
                                    "(red more, blue less than the reference), or the "
                                    "template's colors")
        minus_row = QHBoxLayout()
        minus_row.setSpacing(BUTTON_GAP + 4)
        minus_row.addWidget(self.minus)
        minus_row.addWidget(self.show_ref)
        minus_row.addStretch(1)
        grid.addWidget(_field_label("Differences"), 0, 0)
        grid.addLayout(minus_row, 0, 1)
        self.diff_label = _field_label("Their colors")
        grid.addWidget(self.diff_label, 1, 0)
        grid.addWidget(self.diff_colors, 1, 1, Qt.AlignLeft)

        # -- shared, names, output ---------------------------------------------------
        self.colors = SegmentedControl(SR.COLOR_MODES, spacing=BUTTON_GAP)
        self.colors.set_value(series.get("colors", "span") if series else "span")
        self.colors.setToolTip("One range for all: the panels can be compared, and one "
                               "colorbar serves them all. The template's: the range the Plot "
                               "page holds. Each its own: every member fits its own range.")
        self.colors.changed.connect(lambda *_: self._update_estimate())
        self.arrows = SegmentedControl(SR.ARROW_MODES, spacing=BUTTON_GAP)
        self.arrows.set_value(series.get("arrows", "span") if series else "span")
        self.arrows.setToolTip("Arrows the same length for the same speed in every member: "
                               "one scale that fits them all, or the Plot page's")
        self.label = QComboBox()
        self.label.setFixedHeight(T.CTRL_H)
        for key, words in SR.LABEL_PLACES.items():
            self.label.addItem(words, key)
        self.label.setCurrentIndex(max(0, self.label.findData(
            series.get("label", "right") if series else "right")))
        self.label.setToolTip("Where each panel says which member it is: in a title (the "
                              "title's own words stay, the name after them), beside the panel "
                              "letter as (a) DJF, the columns' names over the top row and the "
                              "rows' at the left, or nowhere. Titles can also use {member}, "
                              "{month}, {season}, {row}, {column}, {minus}.")
        self.output = SegmentedControl(OUTPUTS, spacing=BUTTON_GAP)
        self.output.set_value(str(QSettings(*SETTINGS).value("series/output", "figure")))
        self.output.changed.connect(lambda *_: self._sync_output())
        rows = [("Colors", self.colors)]
        self.has_vectors = any(d.get("plot_type") == "vector"
                               for d in template.get("layers") or [])
        if self.has_vectors:
            rows.append(("Arrows", self.arrows))
        rows.append(("Member's name", self.label))
        if not series:
            rows.append(("Make", self.output))
        for r, (text, w) in enumerate(rows, start=2):
            grid.addWidget(_field_label(text), r, 0)
            grid.addWidget(w, r, 1, Qt.AlignLeft)
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)
        self.files_box = FilesBox()
        col.addWidget(self.files_box)
        self.estimate = muted("")
        col.addWidget(self.estimate)
        self.problem = InfoPanel()
        self.problem.setVisible(False)
        col.addWidget(self.problem)
        col.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(BUTTON_GAP + 4)
        foot.addStretch(1)
        self.cancel_btn = DangerButton("Cancel")
        self.cancel_btn.setFixedHeight(T.CTRL_H)
        self.cancel_btn.clicked.connect(lambda *_: self.reject())
        self.ok_btn = PrimaryButton("Change the members" if series else "Make the series",
                                    "tiles", "")
        self.ok_btn.setFixedHeight(T.CTRL_H)
        self.ok_btn.clicked.connect(lambda *_: self.make())
        foot.addWidget(self.cancel_btn)
        foot.addWidget(self.ok_btn)
        col.addLayout(foot)

        if self.cols.kind.count() == 0:
            self._say("This plot can't make a series: "
                      + "; ".join(f"{SR.KINDS[k]} {why}" for k, why in self.available.items()
                                  if why) + ".")
            self.ok_btn.setEnabled(False)
        self._minus_wanted = dict(series.get("minus") or {}) if series else {}
        self._sync_pickers()
        self._sync_output()

    # -- the two pickers and the reference ------------------------------------------
    def kind_key(self) -> str:
        return self.cols.kind_key()

    def _sync_pickers(self) -> None:
        """Down the rows: only kinds that combine with the one across."""
        kind = self.cols.kind_key()
        self.rows.exclude(lambda key: key == kind or (kind in SR.TIME_KINDS
                                                      and key in SR.TIME_KINDS))
        self._sync_minus()

    def _sync_minus(self) -> None:
        """The references one can subtract: each column's member, each row's."""
        want = self._minus_now() or self._minus_wanted
        self.minus.blockSignals(True)
        self.minus.clear()
        self.minus.addItem("None", None)
        for axis, picker in (("columns", self.cols), ("rows", self.rows)):
            if axis == "rows" and not picker.kind_key():
                continue
            try:
                members = picker.members()
            except SR.SeriesError:
                members = []
            if len(members) < 2:
                continue
            where = "a column" if axis == "columns" else "a row"
            for m in members:
                self.minus.addItem(f"Minus {m['label']} ({where})",
                                   {"axis": axis, "key": m["key"]})
        i = 0
        for k in range(self.minus.count()):
            if want and self.minus.itemData(k) == want:
                i = k
        self.minus.setCurrentIndex(i)
        self.minus.blockSignals(False)
        self._sync_diff()

    def _minus_now(self) -> Dict[str, Any]:
        if not self.minus.count():
            return {}
        return dict(self.minus.currentData() or {})

    def _sync_diff(self) -> None:
        on = bool(self._minus_now())
        if on:
            self._minus_wanted = self._minus_now()
        for w in (self.show_ref, self.diff_colors, self.diff_label):
            w.setVisible(on)
        self._update_estimate()

    def members(self) -> List[Dict[str, Any]]:
        """The members chosen across (the columns), in order."""
        return self.cols.members()

    # -- the rest ---------------------------------------------------------------------
    def _sync_output(self) -> None:
        out = self.output.value() or "figure"
        self.files_box.setVisible(not self.editing and out in ("files", "both"))
        self._update_estimate()

    def _trial(self) -> Optional[Dict[str, Any]]:
        """The series as chosen so far (None when it can't be made yet)."""
        try:
            spec = self.collect(check_folder=False)
            return SR.make_series(self.template, spec["kind"], spec["members"],
                                  spec["colors"], rows=spec["rows"], row_kind=spec["row_kind"],
                                  minus=spec["minus"], show_reference=spec["show_reference"])
        except SR.SeriesError:
            return None

    def _update_estimate(self) -> None:
        if not hasattr(self, "estimate"):
            return
        files = not self.editing and (self.output.value() or "figure") in ("files", "both")
        trial = self._trial()
        self.estimate.setText(SR.estimate(trial if trial is not None else [], self.kind_key(),
                                          self.colors.value() or "span", files))

    def _say(self, text: str) -> None:
        self.problem.set_text(text, "error")
        self.problem.setVisible(bool(text))

    def collect(self, check_folder: bool = True) -> Dict[str, Any]:
        """What was chosen (raises SeriesError when it can't be made)."""
        members = self.cols.members()
        if not members:
            raise SR.SeriesError("Choose at least one member.")
        row_kind = self.rows.kind_key()
        rows = self.rows.members() if row_kind else []
        if row_kind and not rows:
            raise SR.SeriesError("Choose at least one row, or Nothing: one row.")
        SR.check_kinds(self.kind_key(), row_kind if rows else "")
        out = {"kind": self.kind_key(), "members": members, "rows": rows,
               "row_kind": row_kind if rows else "",
               "minus": self._minus_now(),
               "show_reference": self.show_ref.isChecked(),
               "diff_colors": str(self.diff_colors.value() or "diverging"),
               "colors": str(self.colors.value() or "span"),
               "arrows": str(self.arrows.value() or "span"),
               "label": str(self.label.currentData() or "right"),
               "output": "figure" if self.editing else str(self.output.value() or "figure")}
        if out["output"] in ("files", "both") and check_folder:
            out["files"] = self.files_box.value()
            if not out["files"]["folder"]:
                raise SR.SeriesError("Choose a folder for the files.")
        return out

    def make(self) -> None:
        try:
            self.spec = self.collect()
            # Checked as a whole (a reference that is no longer a member...).
            SR.make_series(self.template, self.spec["kind"], self.spec["members"],
                           rows=self.spec["rows"], row_kind=self.spec["row_kind"],
                           minus=self.spec["minus"])
        except SR.SeriesError as exc:
            self.spec = None
            self._say(str(exc))
            return
        if not self.editing:
            QSettings(*SETTINGS).setValue("series/output", self.spec["output"])
        self.accept()


class FilesDialog(QDialog):
    """Save each member of a series as a file of its own."""

    def __init__(self, series: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.spec: Optional[Dict[str, Any]] = None
        self.setWindowTitle("Save each as a file")
        self.setModal(True)
        col = QVBoxLayout(self)
        col.setContentsMargins(22, 18, 22, 16)
        col.setSpacing(12)
        n = len(SR.cells(series))
        col.addWidget(muted(f"“{series.get('name', 'Series')}”: {n} file"
                            f"{'s' if n != 1 else ''}, one per member, each saved as the "
                            "Plot page's Save figure saves a plot."))
        self.files_box = FilesBox()
        col.addWidget(self.files_box)
        foot = QHBoxLayout()
        foot.setSpacing(BUTTON_GAP + 4)
        foot.addStretch(1)
        cancel = DangerButton("Cancel")
        cancel.setFixedHeight(T.CTRL_H)
        cancel.clicked.connect(lambda *_: self.reject())
        ok = PrimaryButton("Save the files", "export", "")
        ok.setFixedHeight(T.CTRL_H)
        ok.clicked.connect(lambda *_: self.make())
        foot.addWidget(cancel)
        foot.addWidget(ok)
        col.addLayout(foot)

    def make(self) -> None:
        self.spec = self.files_box.value()
        if self.spec["folder"]:
            self.accept()


class SeriesProgress(QDialog):
    """A small window while a series is worked out, with Cancel."""

    def __init__(self, title: str, parent=None, cancel=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(False)
        self.resize(420, 140)
        col = QVBoxLayout(self)
        col.setContentsMargins(20, 16, 20, 14)
        col.setSpacing(10)
        self.what = QLabel(title + "…")
        col.addWidget(self.what)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        col.addWidget(self.bar)
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.cancel_btn = DangerButton("Cancel")
        self.cancel_btn.setFixedHeight(T.CTRL_H)
        if cancel is not None:
            self.cancel_btn.clicked.connect(lambda *_: (cancel(), self.what.setText(
                "Stopping after the one being drawn…")))
        foot.addWidget(self.cancel_btn)
        col.addLayout(foot)

    def show_progress(self, done: int, total: int, what: str) -> None:
        self.bar.setRange(0, max(1, int(total)))
        self.bar.setValue(int(done))
        if what:
            self.what.setText(f"{what}  ({min(done + 1, total)} of {total})" if total else what)
