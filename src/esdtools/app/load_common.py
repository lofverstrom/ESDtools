"""
load_common.py

What Load Data's parts share: the path box's Tab completion, the detail bar,
the time-bounds row and small helpers.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from esdtools.core import htmltext as html
from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.ui.widgets import Card, IntField, Switch, icon_label


FILE_FILTER = ("Data files (*.nc *.nc4 *.netcdf *.cdf *.nc3 *.h5 *.hdf5 *.grib *.grb "
               "*.grib2 *.grb2 *.ctl *.bin *.npy *.npz *.csv *.txt *.dat *.tsv *.xlsx *.xls "
               "*.g *.exo);;"
               "NetCDF files (*.nc *.nc4 *.netcdf *.cdf *.nc3 *.h5 *.hdf5);;"
               "Meshes: Exodus, SCRIP (*.g *.exo *.nc *.scrip);;"
               "GRIB (*.grib *.grb *.grib2 *.grb2);;"
               "Binary with a GrADS descriptor (*.ctl *.bin *.dat *.gra *.grd);;"
               "NumPy (*.npy *.npz);;Tables (*.csv *.txt *.dat *.tsv);;Excel (*.xlsx *.xls);;"
               "All files (*)")
#: Load Data's own Open: the first (chosen) filter takes everything the page
#: opens, plots and scripts too (on a Mac, files the chosen filter leaves out
#: are greyed), then each kind on its own.
BROWSE_FILTER = ("Data, plots and scripts (*.nc *.nc4 *.netcdf *.cdf *.nc3 *.h5 *.hdf5 "
                 "*.he5 *.grib *.grb *.grib2 *.grb2 *.ctl *.bin *.npy *.npz *.csv *.txt "
                 "*.dat *.tsv *.xlsx *.xls *.zarr *.g *.exo *.pstudio *.py "
                 "*.ipynb);;"
                 "Plots, scripts and notebooks (*.pstudio *.py *.ipynb);;"
                 + FILE_FILTER)
from esdtools import SETTINGS_ID as SETTINGS  # noqa: E402,F401  (load_datafile.py)
#: How many dimensions the file summary lists before it says "and N more".
MAX_DIMS_SHOWN = 6
#: The Variable filter's buttons, one per dimension count offered (a file
#: with more than this many dimensions on one variable is vanishingly
#: unlikely; "All" always covers it anyway).
DIM_FILTER_KEYS = [f"{n}-D" for n in range(2, 9)]
SPIN_W = 150
#: The 'Or enter variable name' box: long enough for any variable name.
SEARCH_W = 220
SECTION_GAP = 10


def _open_error(exc: BaseException) -> str:
    """How a failed open is told: our own messages as they are, anything
    xarray (or the file) raised with its kind."""
    if isinstance(exc, dm.DataError):
        return str(exc)
    return f"{exc.__class__.__name__}: {exc}"


def esc(text) -> str:
    return html.escape(str(text))


class PathTabCompleter(QObject):
    """Tab in the path field completes the file or folder name as far as
    every matching name agrees, as a terminal does; when it can't go further,
    the names that still match are listed under the field (and a second Tab
    has nothing new to add). Tab in an empty field moves on as usual."""

    def __init__(self, edit: QLineEdit, show_names):
        super().__init__(edit)
        self.edit = edit
        self.show_names = show_names
        edit.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.edit and event.type() == QEvent.KeyPress \
                and event.key() == Qt.Key_Tab and not event.modifiers() & (
                    Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            text = self.edit.text()
            if not text.strip():
                return False
            new, names = dm.complete_path(text)
            if new != text:
                self.edit.setText(new)
                self.edit.setCursorPosition(len(new))
                self.show_names(names if len(names) > 1 else [])
            elif len(names) > 1:
                self.show_names(names)
            else:
                QApplication.beep()
                self.show_names([])
            return True                         # Tab stays in the field
        return False


class DetailBar(QWidget):
    """"Detail: every N-th point", shown above the layer tabs (not part of
    any one layer's editor, since it's the same setting the Plot page's Show
    box has). Wired to it in main.py, both ways: a change here moves the
    Plot page too, so a big field can be thinned out here first, before the
    first full-resolution plot, then explored with several layers on the
    smaller subset before committing to a full-size figure."""

    changed = Signal(bool, int)          # thin, stride

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        card = Card()
        lay = QHBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 10, T.CARD_PAD, 10)
        lay.setSpacing(10)
        lay.addWidget(icon_label("sliders", T.TEXT, 18))
        title = QLabel("Detail")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)
        self.thin_switch = Switch(True)
        self.thin_switch.setToolTip(
            "On the Plot page: draw only the part of each layer that is on screen, and no "
            "finer than the screen can show. Much faster when zoomed in or on fine grids; "
            "looks the same.")
        self.thin_switch.toggled.connect(self._on_change)
        lay.addWidget(self.thin_switch)
        lay.addWidget(QLabel("Fit to screen"))
        lay.addSpacing(12)
        lay.addWidget(QLabel("every"))
        self.stride_spin = IntField(1, 1, 1000, width=56)
        self.stride_spin.setToolTip(
            "Use every N-th grid point, in both directions, while exploring a big field with "
            "several layers. 1 uses them all. The Plot page follows this, and this follows "
            "it back.")
        self.stride_spin.valueEdited.connect(self._on_change)
        lay.addWidget(self.stride_spin)
        lay.addWidget(QLabel("point"))
        lay.addStretch(1)
        note = QLabel("Shared with the Plot page's Show box, and with every layer.")
        note.setObjectName("Muted")
        lay.addWidget(note)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 18, 0)
        outer.addWidget(card)

    def set_value(self, thin: bool, stride: int):
        self._loading = True
        try:
            self.thin_switch.setChecked(bool(thin))
            self.stride_spin.set_value(max(1, int(stride)))
        finally:
            self._loading = False

    def value(self):
        return bool(self.thin_switch.isChecked()), int(self.stride_spin.value())

    def _on_change(self, *_):
        if self._loading:
            return
        thin, stride = self.value()
        self.changed.emit(thin, stride)


def time_bounds_row(on_toggle) -> QWidget:
    """"Time axis from time_bnds": a switch, shown for files that have
    time bounds (show_time_bounds). Shared with Climate Analysis."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 2, 0, 0)
    lay.setSpacing(10)
    row.switch = Switch(True)
    row.switch.toggled.connect(on_toggle)
    lay.addWidget(row.switch)
    row.label = QLabel("")
    row.label.setObjectName("Muted")
    row.label.setWordWrap(True)
    lay.addWidget(row.label, 1)
    row.setVisible(False)
    return row


def show_time_bounds(row: QWidget, info: Optional[dm.DatasetInfo]) -> None:
    names = ", ".join(sorted(set(info.time_bounds.values()))) if info is not None else ""
    row.setVisible(bool(names))
    if not names:
        return
    blocked = row.switch.blockSignals(True)
    row.switch.setChecked(info.time_from_bounds)
    row.switch.blockSignals(blocked)
    tip = (f"On: each time is the middle of its interval in {names} (the mean of each "
           f"row), e.g. the 15th of the month for monthly means stamped at the month's "
           f"end. Off: the times as stored in the time variable.")
    row.switch.setToolTip(tip)
    row.label.setToolTip(tip)
    row.label.setText(f"Time axis from {esc(names)} (the middle of each step)")


class _Clickable(QWidget):
    """A plain widget that reports clicks (the add-layer card's title)."""

    clicked = Signal()

    def mousePressEvent(self, event):
        # Accept the press so the release is delivered here as well.
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def _hint() -> QLabel:
    label = QLabel()
    label.setObjectName("Hint")
    label.setWordWrap(True)
    label.setTextFormat(Qt.RichText)
    label.setVisible(False)
    return label
