"""
data_summary.py

"Statistics & histogram": a window with a field's numbers (values, missing,
minimum, maximum, mean, spread, percentiles, area-weighted where latitudes
are known) and a histogram of its values, to help choose levels. The same
window opens from a filled or gridded layer's Levels & range card (colored
as the layer draws them, its levels marked) and from the Pre-process page
(before and after the steps).

Controls: the horizontal axis's range (the whole data, between two
percentiles, the mean ± 1, 2 or 3 standard deviations, or typed in: some
fields have a few outliers far from the rest), the number of bins (a
slider and a box, or Auto), the histogram
counted per value or area-weighted (each bar the % of the area, when the
latitudes are known), a fitted curve (a normal distribution or a smoothed
histogram), the mean with ±1 and ±2 standard deviations, the levels, and
counts on a log scale.

The table is a grid of labels (not rich text), so it always takes the room
it needs and never runs into the text below it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout,
    QWidget,
)

from esdtools.core import stats


@dataclass
class Field:
    """One field to show: its name ("After", "This layer"), values and, for
    area weighting, their latitudes."""
    name: str
    values: Any
    lat: Any = None


#: The fitted curve choices.
RANGE_TIP = ("The horizontal axis: the whole range of the data, between two percentiles, "
             "the mean ± 1, 2 or 3 standard deviations (area-weighted when the histogram "
             "is), or Manual: the numbers typed in From and To. Values outside are left "
             "out of the bars, and the note below says how many.")
RANGE_BOX_W = 96
FITS = (("None", "none"), ("Normal", "normal"), ("Smoothed", "smooth"))
#: The switch between the numbers after the steps (shown) and before them.
RAW_TIP = ("Off: the numbers and the histogram after the pre-processing steps. On: those "
           "of the data as it is in the file, before the steps.")
#: The area-weighted switch.
AREA_LABEL = "Area-weighted"
AREA_TIP = ("Off: each bar counts grid values, every one alike. On: each value counts by "
            "the area it stands for (cos latitude), and each bar is the % of the area — "
            "so the many small cells near the poles no longer weigh as much as the "
            "tropics. The mean ± σ and the levels' percentages are area-weighted too.")
#: The histogram's smallest height: room for its bars, ticks and axis labels.
CANVAS_MIN_H = 240
#: The histogram's look: black text on white (whatever the theme), so every
#: label reads clearly; the levels' lines grey.
FIG_BG = "#FFFFFF"
FIG_TEXT = "#000000"
FIG_FRAME = "#000000"
LEVEL_GREY = "#8A8A8A"
#: A faint dark outline round each bar, so pale colors still show.
BAR_EDGE = (0.0, 0.0, 0.0, 0.4)
#: The mean and ±1σ, ±2σ lines.
MEAN_LW, SIGMA1_LW, SIGMA2_LW = 2.4, 2.0, 2.0

#: The table's bands: alternating shades (they read on light and dark themes
#: alike), a line between groups, and room above and below each number.
BAND_DARK = "rgba(128, 128, 128, 0.13)"
BAND_LIGHT = "rgba(128, 128, 128, 0.03)"
BAND_LINE = "rgba(128, 128, 128, 0.45)"
ROW_PAD = 3
#: The histogram's text: tick labels, axis titles, the mean and σ labels.
TICK_FS, AXIS_FS, MARK_FS = 10, 11, 10

#: The histogram's margins (left, right, bottom, top) in inches: the same
#: whatever is switched on, so the plot never changes size or shape.
PLOT_MARGINS_IN = (0.85, 0.2, 0.62, 0.42)
#: Under the histogram while the cursor is elsewhere.
HOVER_IDLE = "Point at the histogram to read the value, the height and the bar there."

#: The window's size to start with (then fitted to the screen), and the
#: width of the numbers column beside the histogram.
DIALOG_W, DIALOG_H = 1080, 640
SIDE_W = 360
#: Room kept free around the window on the screen (its title bar, the Dock).
SCREEN_MARGIN = 48


class NumbersTable(QWidget):
    """The numbers as a grid of labels: a row per number, a column per field."""

    def __init__(self, T, parent=None):
        super().__init__(parent)
        self.T = T
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._grid_host: Optional[QWidget] = None
        self._lines: List[str] = []

    def set_rows(self, columns: Sequence[str], rows: Sequence[Tuple[str, Sequence[str]]]):
        """`columns`: the fields' names (no header row when there's one);
        `rows`: (name, a value per field)."""
        T = self.T
        if self._grid_host is not None:
            self._outer.removeWidget(self._grid_host)
            self._grid_host.setParent(None)
            self._grid_host.deleteLater()
        host = self._grid_host = QWidget(self)
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(0)
        value_style = (f"color: {T.TEXT}; font-size: {T.UI_FS}px; background: transparent; "
                       f"padding: {ROW_PAD}px 0px;")
        key_style = T.LABEL + f" background: transparent; padding: {ROW_PAD}px 0px {ROW_PAD}px 8px;"
        r = 0
        self._lines = []
        if len(columns) > 1:
            for c, name in enumerate(columns):
                head = QLabel(name)
                head.setStyleSheet(T.LABEL_STRONG)
                head.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                grid.addWidget(head, 0, c + 1)
            self._lines.append("\t" + "\t".join(columns))
            r = 1
        # Bands behind the rows: a group of numbers (how many, the range, the
        # middle and spread, percentiles, the shape) each on its own shade,
        # alternating, with a line between groups.
        self.bands: List[QWidget] = []
        groups = [stats.row_group(name) for name, _v in rows]
        start = 0
        for i in range(1, len(rows) + 1):
            if i == len(rows) or groups[i] != groups[start]:
                band = QFrame(host)
                band.setObjectName("NumbersBand")
                shade = BAND_DARK if len(self.bands) % 2 == 0 else BAND_LIGHT
                band.setStyleSheet(f"QFrame#NumbersBand {{ background: {shade}; "
                                   f"border: none; border-top: 1px solid {BAND_LINE}; }}")
                grid.addWidget(band, r + start, 0, i - start, len(columns) + 2)
                self.bands.append(band)
                start = i
        for name, values in rows:
            key = QLabel(name)
            key.setStyleSheet(key_style)
            grid.addWidget(key, r, 0)
            for c, value in enumerate(values):
                cell = QLabel(value)
                cell.setStyleSheet(value_style)
                cell.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                cell.setTextInteractionFlags(Qt.TextSelectableByMouse)
                grid.addWidget(cell, r, c + 1)
            pad = QLabel("")                    # the band's right margin
            pad.setFixedWidth(2)
            pad.setStyleSheet("background: transparent;")
            grid.addWidget(pad, r, len(values) + 1)
            self._lines.append(name + "\t" + "\t".join(values))
            r += 1
        grid.setColumnStretch(len(columns) + 2, 1)
        self._outer.addWidget(host)
        self.updateGeometry()

    def text(self) -> str:
        """The table as plain text (tab-separated)."""
        return "\n".join(self._lines)


class NumbersDialog(QDialog):
    """The numbers of one field (or two: after and before), and their
    histogram. Not modal; show_data() refreshes it."""

    def __init__(self, parent=None, title: str = "The numbers"):
        super().__init__(parent)
        from esdtools.ui import studio as studio_ui
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.setWindowTitle(title)
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.resize(DIALOG_W, DIALOG_H)
        self._fields: List[Field] = []
        self._values: List[np.ndarray] = []
        self._weights: List[Optional[np.ndarray]] = []
        self._summaries: List[stats.Summary] = []
        self._units = ""
        self._levels: Optional[np.ndarray] = None
        self._colors: Optional[Callable[[np.ndarray], np.ndarray]] = None
        self._bins = stats.BINS_DEFAULT
        #: Bins set by hand (the slider or box); until then, and after Auto,
        #: they follow the data (stats.auto_bins, as the Auto button picks).
        self._bins_chosen = False

        col = QVBoxLayout(self)
        col.setContentsMargins(20, 18, 20, 16)
        col.setSpacing(14)
        self.heading = C.label("", T.LABEL_STRONG, wrap=True)
        col.addWidget(self.heading)
        # The numbers on the left, the histogram and its controls on the right:
        # side by side, so the window isn't taller than a laptop screen.
        body = QHBoxLayout()
        body.setSpacing(22)
        self.side = QWidget()
        self.side.setFixedWidth(SIDE_W)
        left = QVBoxLayout(self.side)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(10)
        body.addWidget(self.side)
        body.addLayout(right, 1)
        col.addLayout(body, 1)
        # Processed or not: the numbers after the steps; this shows those before.
        from esdtools.ui.widgets import Switch as _Switch
        self.raw_box = QWidget()
        rb = QHBoxLayout(self.raw_box)
        rb.setContentsMargins(0, 0, 0, 0)
        rb.setSpacing(8)
        self.raw_switch = _Switch(False, RAW_TIP)
        self.raw_switch.toggled.connect(lambda _on: self._on_raw())
        rb.addWidget(self.raw_switch)
        raw_label = C.label("The numbers before the steps", T.LABEL)
        raw_label.setToolTip(RAW_TIP)
        rb.addWidget(raw_label)
        rb.addStretch(1)
        self.raw_box.setVisible(False)
        left.addWidget(self.raw_box)
        self.table = NumbersTable(T)
        left.addWidget(self.table)
        self.table_note = C.label("", T.LABEL_SMALL, wrap=True)
        left.addWidget(self.table_note)
        self.levels_note = C.label("", T.LABEL_SMALL, wrap=True)
        left.addWidget(self.levels_note)
        left.addStretch(1)
        for w in (self.heading, self.table_note, self.levels_note):
            w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

        # -- the histogram's controls -----------------------------------------
        bins = QHBoxLayout()
        bins.setSpacing(10)
        self.bins_field = C.SliderField("Bins", float(stats.BINS_DEFAULT), stats.BINS_MIN,
                                        stats.BINS_MAX, decimals=0, inline=True,
                                        tip="How many bars the values are counted in")
        self.bins_field.valueChanged.connect(lambda v: self._on_bins(v, draw=True, by_hand=True))
        self.bins_field.committed.connect(lambda v: self._on_bins(v, draw=True, by_hand=True))
        bins.addWidget(self.bins_field, 1)
        self.auto_bins_btn = C.ghost_button(
            "Auto", self._auto_bins,
            "A number of bins suited to how the values spread (Freedman–Diaconis)",
            height=30, pad_x=12)
        bins.addWidget(self.auto_bins_btn)
        from esdtools.ui.widgets import Switch
        self.area_box = QWidget()
        area = QHBoxLayout(self.area_box)
        area.setContentsMargins(12, 0, 0, 0)
        area.setSpacing(8)
        self.area_switch = Switch(False, AREA_TIP)
        self.area_switch.toggled.connect(lambda _on: self._on_area())
        area.addWidget(self.area_switch)
        area_label = C.label(AREA_LABEL, T.LABEL)
        area_label.setToolTip(AREA_TIP)
        area.addWidget(area_label)
        self.area_box.setVisible(False)
        bins.addWidget(self.area_box)
        right.addLayout(bins)

        # -- the horizontal axis: from where to where ----------------------------
        span = QHBoxLayout()
        span.setSpacing(8)
        span.addWidget(C.label("Range", T.LABEL))
        self.range_combo = C.combo(list(stats.RANGE_MODES), "full")
        self.range_combo.setToolTip(RANGE_TIP)
        self.range_combo.currentIndexChanged.connect(lambda _i: self._on_range_mode())
        span.addWidget(self.range_combo)
        from PySide6.QtGui import QDoubleValidator
        from PySide6.QtWidgets import QLineEdit
        self.range_lo = QLineEdit()
        self.range_hi = QLineEdit()
        for box, text, tip in ((self.range_lo, "From", "Where the horizontal axis starts"),
                               (self.range_hi, "To", "Where the horizontal axis ends")):
            box.setValidator(QDoubleValidator())
            box.setStyleSheet(T.EDIT)
            box.setFixedHeight(30)
            box.setFixedWidth(RANGE_BOX_W)
            box.setToolTip(tip + ". Typing a number here makes the range Manual; "
                           "empty: the data's own end.")
            box.setPlaceholderText("auto")
            box.editingFinished.connect(self._on_range_typed)
            span.addWidget(C.label(text, T.LABEL))
            span.addWidget(box)
        span.addStretch(1)
        right.addLayout(span)
        self.range_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.range_note.setVisible(False)
        right.addWidget(self.range_note)

        shows = QHBoxLayout()
        shows.setSpacing(8)
        shows.addWidget(C.label("Fit", T.LABEL))
        self.fit_combo = C.combo(list(FITS), "none")
        self.fit_combo.setToolTip("A curve over the bars: a normal distribution with the "
                                  "data's mean and spread, or the bars smoothed (a kernel "
                                  "density)")
        self.fit_combo.currentIndexChanged.connect(lambda _i: self.draw())
        shows.addWidget(self.fit_combo)
        self.sigma_chip = C.ToggleChip("Mean ± σ", True, "The mean, and one and two standard "
                                       "deviations either side of it", height=30)
        self.levels_chip = C.ToggleChip("Levels", True, "The levels the layer is drawn with",
                                        height=30)
        self.log_chip = C.ToggleChip("Log counts", False, "Counts on a log scale: shows the "
                                     "rare values in a long tail", height=30)
        self.before_chip = C.ToggleChip("Before", False, "The values before the steps, as an "
                                        "outline", height=30)
        for chip in (self.sigma_chip, self.levels_chip, self.log_chip, self.before_chip):
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            chip.toggled.connect(lambda _on: self.draw())
            shows.addWidget(chip)
        shows.addStretch(1)
        right.addLayout(shows)

        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        from matplotlib.figure import Figure
        self.figure = Figure(figsize=(7, 3.8), facecolor=FIG_BG)
        # Fixed margins (see _place_axes), not a layout engine: the plot keeps
        # its size and shape whatever is switched on (levels, mean ± σ, a legend).
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setMinimumHeight(CANVAS_MIN_H)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        right.addWidget(self.canvas, 1)
        # What is under the cursor, as on the map: the value, the height there,
        # and the bar's own range and count.
        self.hover = C.label(HOVER_IDLE, T.LABEL_SMALL)
        self.hover.setTextFormat(Qt.PlainText)
        right.addWidget(self.hover)
        self._hist = None
        try:
            self.canvas.mpl_connect("motion_notify_event", self._on_motion)
            self.canvas.mpl_connect("axes_leave_event", lambda _e: self.hover.setText(HOVER_IDLE))
            # The margins stay the same in inches as the window is resized.
            self.canvas.mpl_connect("resize_event", lambda _e: self._place_axes())
        except Exception:                      # noqa: BLE001 - no readout then
            pass

        foot = QHBoxLayout()
        self.copy_btn = C.ghost_button("Copy the numbers", self.copy_numbers,
                                       "Copy the table as text", height=32, pad_x=12)
        foot.addWidget(self.copy_btn)
        self.save_btn = C.ghost_button("Save…", self.save_numbers,
                                       "Save the statistics as a CSV, text or Excel file",
                                       height=32, pad_x=12)
        foot.addWidget(self.save_btn)
        foot.addStretch(1)
        foot.addWidget(C.danger_button("Close", self.close, "Close this window"))
        col.addLayout(foot)

    def _place_axes(self):
        """The plot's margins in inches (room for the tick labels, the axis
        titles and the legend above), the same whatever is drawn."""
        try:
            w, h = (float(v) for v in self.figure.get_size_inches())
        except Exception:                      # noqa: BLE001
            w, h = 7.0, 3.8
        left, right, bottom, top = PLOT_MARGINS_IN
        self.figure.subplots_adjust(left=min(0.3, left / w), right=1 - min(0.2, right / w),
                                    bottom=min(0.35, bottom / h), top=1 - min(0.3, top / h))

    def _on_motion(self, event):
        if (self._hist is None or event is None or event.inaxes is None
                or event.xdata is None or event.ydata is None):
            self.hover.setText(HOVER_IDLE)
            return
        self.hover.setText(hover_text(self._hist, float(event.xdata), float(event.ydata)))

    def showEvent(self, event):
        # Enter in the Bins box only sets the bins (see controls.enter_stays_in_fields).
        self.C.enter_stays_in_fields(self)
        super().showEvent(event)
        self._fit_to_screen()

    # -- what to show ------------------------------------------------------
    def show_data(self, fields: Sequence[Field], units: str = "", heading: str = "",
                  levels=None, colors: Optional[Callable[[np.ndarray], np.ndarray]] = None,
                  note: str = ""):
        """`fields`: the first is the one the histogram shows (the rest are
        outlines over it and columns in the table). `levels`: the levels the
        layer is drawn with; `colors`: values -> RGBA rows, as the layer
        colors them (the bars are painted with it)."""
        self._all = [(f, stats.valid_values(f.values), stats.valid_weights(f.values, f.lat),
                      stats.summarize(f.values, f.lat)) for f in fields]
        self._order()
        self._note = note
        self._units = units or ""
        self._levels = (np.asarray(levels, dtype=float)
                        if levels is not None and len(levels) >= 2 else None)
        self._colors = colors
        self.heading.setText(heading or (self._fields[0].name if self._fields else ""))
        self.before_chip.setVisible(len(self._fields) > 1)
        self.raw_box.setVisible(len(self._fields) > 1)
        self.levels_chip.setVisible(self._levels is not None)
        self.area_box.setVisible(self._area_known())
        self._fill_table(note)
        self._show_levels_note()
        self._show_range_ends()
        if not self._bins_chosen:
            self._set_auto_bins()                 # what Auto picks, from the start
        self.draw()
        self._fit_to_screen()

    def _order(self):
        """The field shown first (its numbers, its bars): after the steps, or
        before them with "The numbers before the steps" on; the other is the
        outline (the Before / After chip)."""
        items = list(getattr(self, "_all", []))
        if len(items) > 1 and self.raw_switch.isChecked():
            items = [items[1], items[0]] + items[2:]
        self._fields = [i[0] for i in items]
        self._values = [i[1] for i in items]
        self._weights = [i[2] for i in items]
        self._summaries = [i[3] for i in items]
        if len(items) > 1:
            self.before_chip.setText(items[1][0].name)
            self.before_chip.setToolTip(f"The values {items[1][0].name.lower()} the steps, "
                                        "as an outline")

    def _on_raw(self):
        self._order()
        self._fill_table(getattr(self, "_note", ""))
        self._show_levels_note()
        self._show_range_ends()
        self.draw()

    def _fill_table(self, note: str = ""):
        if not self._summaries:
            self.table.set_rows([], [])
            self.table_note.setVisible(False)
            return
        # Only the numbers shown (after the steps, or before with the switch).
        rows = [dict(self._summaries[0].rows())]
        names = [name for name, _v in self._summaries[0].rows()]
        self.table.set_rows([self._fields[0].name],
                            [(name, [r.get(name, "") for r in rows]) for name in names])
        parts = []
        if self._units:
            parts.append(f"In {self._units}. Minimum to maximum, mean and spread count every "
                         f"grid value alike; the area-weighted ones weigh each by "
                         f"its area (its latitude band's).")
        if note:
            parts.append(note)
        self.table_note.setText(" ".join(parts))
        self.table_note.setVisible(bool(parts))

    def _screen_rect(self):
        """The screen's free area (without the menu bar and Dock), or None."""
        try:
            parent = self.parentWidget()
            screen = (parent.screen() if parent is not None else None) or self.screen()
            return screen.availableGeometry() if screen is not None else None
        except Exception:                      # noqa: BLE001 - not known
            return None

    def _fit_to_screen(self):
        """Big enough for the numbers and the histogram's labels, never bigger
        than the screen, and wholly on it (the histogram shrinks to fit)."""
        lay = self.layout()
        try:
            need = lay.sizeHint() if lay is not None else None
            need_w = int(need.width()) if need is not None else DIALOG_W
            need_h = int(need.height()) if need is not None else DIALOG_H
        except Exception:                      # noqa: BLE001
            need_w, need_h = DIALOG_W, DIALOG_H
        w = max(self.width(), need_w)
        h = max(self.height(), need_h)
        area = self._screen_rect()
        if area is None:
            if (w, h) != (self.width(), self.height()):
                self.resize(w, h)
            return
        w = min(w, int(area.width()) - SCREEN_MARGIN)
        h = min(h, int(area.height()) - SCREEN_MARGIN)
        if (w, h) != (self.width(), self.height()):
            self.resize(w, h)
        try:
            # On the screen: the title bar's height counts too.
            frame = self.frameGeometry()
            extra = max(0, int(frame.height()) - int(self.height()))
            x = min(max(int(frame.x()), int(area.x())),
                    int(area.x() + area.width()) - int(frame.width()))
            y = min(max(int(frame.y()), int(area.y())),
                    int(area.y() + area.height()) - h - extra)
            if (x, y) != (int(frame.x()), int(frame.y())):
                self.move(max(x, int(area.x())), max(y, int(area.y())))
        except Exception:                      # noqa: BLE001 - where it is, then
            pass

    def _area_known(self) -> bool:
        return bool(self._weights) and self._weights[0] is not None

    def area_on(self) -> bool:
        """The histogram is area-weighted: switched on, and latitudes known."""
        return self._area_known() and self.area_switch.isChecked()

    def _on_area(self):
        self._show_levels_note()
        self._show_range_ends()                  # area-weighted percentiles, mean, σ
        self.draw()

    def _show_levels_note(self):
        if self._levels is None or not self._values or not self._values[0].size:
            self.levels_note.setVisible(False)
            return
        lv = self._levels
        s = self._summaries[0]
        area = self.area_on()
        got = stats.in_levels(self._values[0], lv, self._weights[0] if area else None)
        what, is_ = ("the area", "is") if area else ("the values", "are")
        text = (f"Levels: {len(lv)} from {stats.fmt(lv.min())} to {stats.fmt(lv.max())}. "
                f"{got['below']:.1f}% of {what} {is_} below the first and "
                f"{got['above']:.1f}% above the last (the colorbar's end arrows).")
        pct = s.wpct if area else s.pct
        if pct:
            text += (f" 96% of {'it lies' if area else 'them lie'} between {stats.fmt(pct[2])} and "
                     f"{stats.fmt(pct[98])} (2% – 98%).")
        self.levels_note.setText(text)
        self.levels_note.setVisible(True)

    # -- the horizontal axis ----------------------------------------------------
    def _manual_ends(self):
        def num(box):
            text = box.text().strip().replace(",", ".").replace("−", "-")
            try:
                return float(text) if text else None
            except ValueError:
                return None
        return num(self.range_lo), num(self.range_hi)

    def x_range(self) -> Tuple[float, float]:
        """The horizontal axis's ends, as the Range control says."""
        if not self._summaries:
            return (0.0, 1.0)
        mode = self.range_combo.currentData() or "full"
        return stats.x_range(mode, self._summaries[0], self.area_on(), self._manual_ends())

    def _show_range_ends(self):
        """The boxes show the ends in use (a preset's numbers, to start from)."""
        if (self.range_combo.currentData() or "full") == "manual" or not self._summaries:
            return
        lo, hi = self.x_range()
        for box, v in ((self.range_lo, lo), (self.range_hi, hi)):
            box.blockSignals(True)
            box.setText(stats.fmt(v))
            box.blockSignals(False)

    def _on_range_mode(self):
        self._show_range_ends()
        if not self._bins_chosen:
            self._set_auto_bins()
        self.draw()

    def _on_range_typed(self):
        """A number typed in From or To: the range is Manual from then on."""
        if (self.range_combo.currentData() or "full") != "manual":
            i = self.range_combo.findData("manual")
            self.range_combo.blockSignals(True)
            self.range_combo.setCurrentIndex(i)
            self.range_combo.blockSignals(False)
        if not self._bins_chosen:
            self._set_auto_bins()
        self.draw()

    # -- controls ------------------------------------------------------------
    def _on_bins(self, v, draw: bool = True, by_hand: bool = False):
        n = int(round(float(v)))
        if by_hand and n != self._bins:
            self._bins_chosen = True
        if n != self._bins:
            self._bins = n
            if draw:
                self.draw()

    def _set_auto_bins(self) -> bool:
        """The bins Auto picks for the values shown (no drawing)."""
        if self._values and self._values[0].size:
            v = self._values[0]
            if self._summaries:
                # Suited to the values on the axis (the range may leave outliers out).
                lo, hi = self.x_range()
                inside = v[(v >= lo) & (v <= hi)]
                v = inside if inside.size >= 2 else v
            n = int(stats.auto_bins(v))
            self._bins = n
            self.bins_field.set_value(float(n))
            return True
        return False

    def _auto_bins(self):
        self._bins_chosen = False                 # follow the data again
        if self._set_auto_bins():
            self.draw()

    def copy_numbers(self):
        lines = []
        for f, s in zip(self._fields, self._summaries, strict=False):
            lines.append(f.name + (f" ({self._units})" if self._units else ""))
            lines += [f"  {name}: {value}" for name, value in s.rows()]
        text = "\n".join(lines)
        board = QApplication.clipboard() if hasattr(QApplication, "clipboard") else None
        if board is not None:
            board.setText(text)
        return text

    def save_numbers(self, path: str = "") -> str:
        """Save… : the statistics (every field shown) to a CSV, text or Excel
        file (core/stats.save_numbers). Returns the file written, or ""."""
        if not self._summaries:
            return ""
        if not path:
            from PySide6.QtWidgets import QFileDialog
            name = (self._fields[0].name if self._fields else "data") or "data"
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name).strip("_")
            filters = ";;".join(f"{words} (*{ext})" for ext, words in stats.SAVE_KINDS)
            path, chosen = QFileDialog.getSaveFileName(self, "Save the statistics",
                                                       f"{safe or 'data'}_statistics.csv",
                                                       filters)
            if not path:
                return ""
            import os
            if not os.path.splitext(path)[1]:
                ext = next((e for e, w in stats.SAVE_KINDS if chosen.startswith(w)), ".csv")
                path += ext
        try:
            kind = stats.save_numbers(path, [f.name for f in self._fields],
                                      list(self._summaries), self._units)
        except Exception as exc:               # noqa: BLE001 - said, not raised
            self.table_note.setText(f"Couldn't save the statistics: {exc}")
            self.table_note.setVisible(True)
            return ""
        self.table_note.setText(f"Saved as {kind}: {path.rsplit('/', 1)[-1]}")
        self.table_note.setVisible(True)
        return path

    # -- the histogram -------------------------------------------------------
    def draw(self):
        T = self.T
        fig = self.figure
        fig.clear()
        self._place_axes()
        self._hist = None
        ax = fig.add_subplot(111)
        fig.set_facecolor(FIG_BG)
        ax.set_facecolor(FIG_BG)
        for sp in ax.spines.values():
            sp.set_color(FIG_FRAME)
        ax.tick_params(colors=FIG_TEXT, labelcolor=FIG_TEXT, labelsize=TICK_FS)
        if not self._values or not self._values[0].size:
            ax.text(0.5, 0.5, "No values to show", ha="center", va="center",
                    color=FIG_TEXT, transform=ax.transAxes)
            self.canvas.draw_idle()
            return
        v = self._values[0]
        s = self._summaries[0]
        area = self.area_on()
        w = self._weights[0] if area else None
        mode = self.range_combo.currentData() or "full"
        lo, hi = self.x_range()
        levels = self._levels if self.levels_chip.isChecked() else None
        others = [(x, (wx if wx is not None else np.ones_like(x)) if area else None, f.name)
                  for x, wx, f in zip(self._values[1:], self._weights[1:], self._fields[1:], strict=False)
                  if x.size] if self.before_chip.isChecked() else []
        if mode == "full":                       # the whole of both, then
            for x, _wx, _n in others:
                lo, hi = min(lo, float(x.min())), max(hi, float(x.max()))
        below, above = stats.outside(v, lo, hi, w)
        if below > 0 or above > 0:
            what = "of the area" if area else "of the values"
            self.range_note.setText(
                f"Showing {stats.fmt(lo)} to {stats.fmt(hi)}: {below:.1f}% {what} below "
                f"and {above:.1f}% above are left out of the bars (the numbers on the left "
                "count them all).")
            self.range_note.setVisible(True)
        else:
            self.range_note.setVisible(False)
        counts, edges = stats.histogram(v, self._bins, lo, hi, weights=w)
        self._hist = (np.asarray(counts, dtype=float), np.asarray(edges, dtype=float),
                      float(v.size), bool(area), self._units or "")
        centers = (edges[:-1] + edges[1:]) / 2
        colors = None
        if self._colors is not None:
            try:
                colors = self._colors(centers)
            except Exception:                  # noqa: BLE001 - plain bars instead
                colors = None
        ax.bar(centers, counts, width=np.diff(edges), align="center",
               color=colors if colors is not None else T.ACCENT,
               edgecolor=BAR_EDGE, linewidth=0.6, zorder=2)
        for x, wx, name in others:
            c2, _e = stats.histogram(x, self._bins, lo, hi, weights=wx)
            ax.stairs(c2, edges, color=FIG_TEXT, lw=1.4, ls="--", zorder=4, label=name)
        total = 100.0 if area else v.size
        fit = self.fit_combo.currentData() or "none"
        if fit == "normal":
            fx, fy = stats.normal_curve(s, edges, total, weighted=area)
            ax.plot(fx, fy, color=FIG_TEXT, lw=1.6, zorder=5, label="Normal fit")
        elif fit == "smooth":
            fx, fy = stats.smooth_curve(v, edges, weights=w, count=total)
            ax.plot(fx, fy, color=FIG_TEXT, lw=1.6, zorder=5, label="Smoothed")
        if self.log_chip.isChecked():
            ax.set_yscale("log")
            if area:
                pos = counts[counts > 0]
                ax.set_ylim(bottom=float(pos.min()) * 0.5 if pos.size else 1e-3)
            else:
                ax.set_ylim(bottom=0.8)
        mean, std = (s.wmean, s.wstd) if area else (s.mean, s.std)
        if self.sigma_chip.isChecked() and std:
            ax.axvline(mean, color=FIG_TEXT, lw=MEAN_LW, zorder=6)
            for k, style in ((1, (0, (5, 3))), (2, (0, (1, 2)))):
                for sign in (-1, 1):
                    xk = mean + sign * k * std
                    if lo <= xk <= hi:
                        ax.axvline(xk, color=FIG_TEXT, lw=SIGMA1_LW if k == 1 else SIGMA2_LW,
                                   ls=style, zorder=6)
            # Just under the top edge (clear of the frame), with a white halo,
            # and headroom above the bars so they rarely meet.
            if not self.log_chip.isChecked():
                ax.set_ylim(top=ax.get_ylim()[1] * 1.12)
            import matplotlib.patheffects as pe
            halo = [pe.withStroke(linewidth=3, foreground=FIG_BG)]
            at = ax.get_xaxis_transform()        # x in data, y in the axes (0..1)

            def mark(x, text):
                ax.annotate(text, (x, 1.0), xycoords=at, xytext=(3, -6),
                            textcoords="offset points", color=FIG_TEXT, fontsize=MARK_FS,
                            va="top", ha="left", zorder=7, path_effects=halo)
            mark(mean, "area mean" if area else "mean")
            for k in (1, 2):
                xk = mean + k * std
                if lo <= xk <= hi:
                    mark(xk, f"+{k}σ")
                xk = mean - k * std
                if lo <= xk <= hi:
                    mark(xk, f"−{k}σ")
        if levels is not None:
            # The levels as ticks along the top and faint lines behind the bars.
            for lv in levels:
                if lo <= lv <= hi:
                    ax.axvline(lv, color=LEVEL_GREY, lw=0.6, alpha=0.6, zorder=1)
            sec = ax.secondary_xaxis("top")
            sec.set_xticks([lv for lv in levels if lo <= lv <= hi])
            # Inside the frame, like the lines they mark: nothing above the spine.
            sec.tick_params(colors=LEVEL_GREY, labelsize=TICK_FS - 1, length=4,
                            direction="in")
            sec.set_xticklabels([])
            for sp in sec.spines.values():
                sp.set_color(FIG_FRAME)
        if hi > lo:
            ax.set_xlim(lo, hi)
        ax.set_xlabel(self._units or "Value", color=FIG_TEXT, fontsize=AXIS_FS)
        ax.set_ylabel("% of the area" if area else "Number of values", color=FIG_TEXT,
                      fontsize=AXIS_FS)
        if ax.get_legend_handles_labels()[0]:
            # Above the plot, so it never covers the mean and σ labels.
            leg = ax.legend(fontsize=MARK_FS - 1, frameon=False, loc="lower right",
                            bbox_to_anchor=(1.0, 1.0), ncol=3, borderaxespad=0.2)
            for t in leg.get_texts():
                t.set_color(FIG_TEXT)
        self.canvas.draw_idle()


def hover_text(hist, x: float, y: float) -> str:
    """The readout for the cursor at (x, y) on a histogram `hist`: (counts,
    edges, total, area, units) as drawn."""
    counts, edges, total, area, units = hist
    u = f" {units}" if units else ""
    parts = [f"Value {stats.fmt(x)}{u}",
             f"height {stats.fmt(y, 4)}{'%' if area else ''}"]
    i = int(np.searchsorted(edges, x, side="right") - 1)
    if 0 <= i < len(counts):
        c = float(counts[i])
        share = c if area else (100.0 * c / total if total else 0.0)
        what = f"{share:.3g}% of the area" if area else f"{int(round(c)):,} values ({share:.3g}%)"
        parts.append(f"bar {stats.fmt(edges[i])} to {stats.fmt(edges[i + 1])}{u}: {what}")
        below = float(np.sum(counts[:i])) + c * (x - edges[i]) / max(edges[i + 1] - edges[i],
                                                                     1e-300)
        below = below if area else (100.0 * below / total if total else 0.0)
        parts.append(f"about {below:.3g}% below")
    return "   ·   ".join(parts)


def layer_colors(settings: dict, levels) -> Optional[Callable[[np.ndarray], np.ndarray]]:
    """values -> RGBA rows, colored as a filled or gridded layer with these
    `settings` colors them with `levels` (a band's color for discrete colors,
    the colormap itself for continuous ones)."""
    from esdtools.render import map_render as mr
    if levels is None or len(levels) < 2:
        return None
    levels = np.asarray(levels, dtype=float)
    cmap = mr.make_cmap(settings.get("cmap"), bool(settings.get("reverse")))
    try:
        norm = mr.make_norm(settings, float(levels[0]), float(levels[-1]))
    except Exception:                          # noqa: BLE001
        return None
    continuous = settings.get("cbar_style") == "continuous"

    def colors(values: np.ndarray) -> np.ndarray:
        values = np.asarray(values, dtype=float)
        if continuous:
            return cmap(norm(values))
        # As contourf: each band takes the color of its middle.
        band = np.clip(np.searchsorted(levels, values, side="right") - 1, 0, len(levels) - 2)
        mids = (levels[band] + levels[band + 1]) / 2
        out = cmap(norm(mids))
        out[values < levels[0]] = cmap(norm(levels[0] - 1e-12 * max(1, abs(levels[0]))))
        out[values > levels[-1]] = cmap(norm(levels[-1] + 1e-12 * max(1, abs(levels[-1]))))
        return out
    return colors


def open_numbers(parent: QWidget, attr: str, title: str) -> NumbersDialog:
    """The NumbersDialog kept on `parent` as `attr` (made once, then brought back)."""
    dlg = getattr(parent, attr, None)
    if dlg is None:
        dlg = NumbersDialog(parent.window() if hasattr(parent, "window") else parent, title)
        setattr(parent, attr, dlg)
    dlg.show()
    dlg.raise_()
    return dlg
