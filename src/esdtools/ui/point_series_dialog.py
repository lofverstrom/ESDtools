"""
point_series_dialog.py

The Plot page's "Time series at a point" window (core/point_series.py):
one grid point's record, its climatology and its anomaly, in three plots
one above the other, and a sentence on the step the map shows. Not modal;
each click on the map shows the new point in the same window.

    dlg = PointSeriesDialog(parent)
    dlg.show_series(series)       # a PointSeries
    dlg.show_message(text)        # nothing to show, and why
    dlg.stepRequested.connect(…)  # a timestep clicked (with "Click to show on the map")
    dlg.set_current_step(step)    # the map moved to `step`: marked here

Hovering over the record or the anomaly shows that value, its date and its
anomaly under the plots; with "Click to show on the map" on, a click there
sends that step (or year) to the map. Borrowed: matplotlib's event handling
(FigureCanvasBase.mpl_connect, "motion_notify_event" and
"button_press_event", whose event carries .inaxes and .xdata:
https://matplotlib.org/stable/users/explain/figure/event_handling.html).
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QVBoxLayout

from esdtools.core import point_series as PS

#: Colors: the record, the climatology, the anomaly above and below normal
#: (the blue and red of a diverging colormap, readable for color-blind
#: readers: Okabe and Ito's blue and vermillion), and the step on the map
#: (their bluish green: apart from both the warm and the cool bars).
LINE = "#1B2638"
CLIM = "#0072B2"
WARM = "#D55E00"
COOL = "#0072B2"
NOW = "#009E73"
#: The histogram's boxes: Auto (the spinbox's 0) picks from the number of years.
BINS_MAX = 60


def steady_height(label) -> None:
    """A wrapped label that keeps the tallest height its text has needed so
    far: when its text changes (another year clicked) the window's other
    items don't move up and down with it."""
    try:
        width = max(1, label.width())
        need = label.heightForWidth(width) if label.wordWrap() else label.sizeHint().height()
    except Exception:                          # noqa: BLE001 - as it is
        return
    if need > label.minimumHeight():
        label.setMinimumHeight(need)


def legend_outside(ax):
    """The legend to the right of the plot, clear of the lines (and inside
    the figure: tight_layout makes room for it)."""
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="upper left", bbox_to_anchor=(1.01, 1.0),
                  fontsize=8, frameon=False, borderaxespad=0.0)


class PointSeriesDialog(QDialog):
    #: A step clicked in the record or the anomaly (click mode on): the
    #: timestep (in the layer's file) to show on the map.
    stepRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        from matplotlib.figure import Figure
        from esdtools.ui import studio as studio_ui
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.setWindowTitle("Time series at a point")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.resize(960, 760)
        self.series = None
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(10)
        self.heading = C.label("", T.LABEL_STRONG, wrap=True)
        col.addWidget(self.heading)
        self.sentence = C.label("", T.LABEL, wrap=True)
        self.sentence.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.sentence)
        # How often (core/return_periods.py): the 100-year value, and this year's.
        self.returns = C.label("", T.LABEL, wrap=True)
        self.returns.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.returns)
        self.figure = Figure(figsize=(8, 6.6), facecolor="white")
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setMinimumHeight(420)
        col.addWidget(self.canvas, 1)
        # What the pointer is over in the record or the anomaly.
        self.hover = C.label("", T.LABEL, wrap=False)
        self.hover.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.hover.setMinimumHeight(20)
        # (the texts above and below the plots keep their height: steady_height)
        self._steady = (self.heading, self.sentence, self.returns)
        col.addWidget(self.hover)
        self._axes = ()
        try:
            self.canvas.mpl_connect("motion_notify_event", self._on_motion)
            self.canvas.mpl_connect("button_press_event", self._on_press)
        except Exception:                      # noqa: BLE001 - no events: no readout
            pass
        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.note)
        row = QHBoxLayout()
        # Year by year: how many boxes the middle histogram has (Auto: by the years).
        self.bins_label = QLabel("Histogram boxes")
        # The number of boxes in use, Auto's in muted text until one is typed.
        self.bins = C.FloatField(0, 0, BINS_MAX, decimals=0, width=64)
        self.bins.set_auto(None)
        self.bins.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
        self.bins.setToolTip("How many boxes the histogram of the years' values has. Type "
                             "a number to set it; 0 sets it back to Auto (chosen from the "
                             "number of years, shown in grey)")
        self.bins.valueEdited.connect(self._on_bins)
        row.addWidget(self.bins_label)
        row.addWidget(self.bins)
        row.addSpacing(10)
        from esdtools.ui.widgets import Switch
        tip = ("On: a click on the record or the anomaly shows that step (or year) on "
               "the map")
        self.click_mode = Switch(True, tip)
        self.click_mode.toggled.connect(self._on_click_mode)
        row.addWidget(self.click_mode)
        click_label = QLabel("Click to show on the map")
        click_label.setToolTip(tip)
        row.addWidget(click_label)
        row.addStretch(1)
        self.returns_btn = C.ghost_button(
            "Return periods", self.toggle_return_periods,
            "How a once-in-100-years value is estimated from this record: each year's "
            "highest (or lowest) value, an extreme-value curve fitted to them, and the "
            "value for any return period read off it, with its uncertainty (click again "
            "to close it)")
        row.addWidget(self.returns_btn)
        self.copy_btn = C.ghost_button("Copy as CSV", self._copy,
                                       "The record on the clipboard: date, value, "
                                       "climatology, anomaly (for a spreadsheet)")
        row.addWidget(self.copy_btn)
        self.close_btn = C.danger_button("Close", self.close, "Close this window")
        row.addWidget(self.close_btn)
        col.addLayout(row)

    # -- showing ---------------------------------------------------------------
    def _on_bins(self, n: float):
        if int(n) <= 0:
            self.bins.set_auto(None)          # 0: back to Auto (its number when drawn)
        if self.series is not None and self.series.kind == "yearly":
            self._draw(self.series)

    def bin_count(self, n_values: int) -> int:
        """The histogram's boxes: the number typed, or Auto's (by the years)."""
        chosen = 0 if self.bins.is_auto() else int(self.bins.value())
        return chosen if chosen > 0 else min(20, max(5, n_values // 3))

    # -- hovering and clicking -------------------------------------------------------
    def value_index(self, event) -> int:
        """The value under the pointer in the record or the anomaly (-1: none)."""
        s = self.series
        if s is None or not self._axes or event is None:
            return -1
        if event.inaxes not in (self._axes[0], self._axes[2]) or event.xdata is None:
            return -1
        x = np.asarray(s.x, float)
        if not x.size:
            return -1
        k = int(np.nanargmin(np.abs(x - float(event.xdata))))
        if len(x) > 1:
            step = float(np.nanmedian(np.abs(np.diff(x)))) or 1.0
            if abs(x[k] - float(event.xdata)) > step:
                return -1                      # past the ends
        return k

    def hover_text(self, k: int) -> str:
        s = self.series
        if s is None or not 0 <= k < len(s.values):
            return ""
        from esdtools.core.unit_text import shown
        u = shown(s.units)
        u = f" {u}" if u else ""
        when = s.labels[k] if k < len(s.labels) else f"step {k + 1}"
        v, c, a = float(s.values[k]), float(s.expected[k]), float(s.anomaly[k])
        if not np.isfinite(v):
            return f"{when}: no value"
        text = f"<b>{when}</b>:  {v:.4g}{u}"
        if np.isfinite(c):
            text += f"   ·   compared with {c:.4g}{u}   ·   anomaly <b>{a:+.3g}{u}</b>"
        if self.click_mode.isChecked() and s.step_of(k) is not None:
            text += "   ·   click to show it on the map"
        return text

    # -- the middle panel: what goes into a bar (or a month) ------------------------
    def members_at(self, event) -> tuple:
        """(the values in the histogram bar, or of the month, under the pointer
        in the middle panel, what they are in words, the bar's number or -1)."""
        s = self.series
        if s is None or not self._axes or event is None or event.inaxes is not self._axes[1] \
                or event.xdata is None:
            return [], "", -1
        x = float(event.xdata)
        vals = np.asarray(s.values, float)
        from esdtools.core.unit_text import shown
        u = shown(s.units)
        if s.kind == "yearly" and self._hist is not None:
            edges = self._hist[0]
            b = int(np.searchsorted(edges, x, side="right")) - 1
            if b == len(edges) - 1 and x <= edges[-1]:
                b -= 1                       # the last bar's right edge is in it
            if not 0 <= b < len(edges) - 1:
                return [], "", -1
            lo, hi = edges[b], edges[b + 1]
            last = b == len(edges) - 2
            with np.errstate(invalid="ignore"):
                inside = (vals >= lo) & ((vals <= hi) if last else (vals < hi))
            ks = [int(k) for k in np.flatnonzero(inside)]
            return ks, f"{lo:.4g} to {hi:.4g}{' ' + u if u else ''}", b
        if s.months is not None:
            m = int(round(x))
            if not 1 <= m <= 12:
                return [], "", -1
            ks = [k for k in range(len(vals)) if int(s.months[k]) == m]
            return ks, f"every {PS.MONTHS[m - 1]}", -1
        return [], "", -1

    def show_members(self, ks, words: str):
        """The values in a bar (or of a month) in a table: when, the value, the
        anomaly, the timestep; a row clicked goes there on the map."""
        dlg = getattr(self, "members", None)
        if dlg is None:
            dlg = self.members = MembersDialog(self)
            dlg.stepRequested.connect(self.stepRequested.emit)
        dlg.show_rows(self.series, ks, words)
        return dlg

    def _on_motion(self, event):
        ks, words, _b = self.members_at(event)
        if ks:
            what = "years" if self.series.kind == "yearly" else "values"
            self.hover.setText(f"<b>{words}</b>:  {len(ks)} {what}   ·   click for the list")
            self.canvas.setCursor(Qt.PointingHandCursor)
            return
        k = self.value_index(event)
        self.hover.setText(self.hover_text(k) if k >= 0 else "")
        clickable = k >= 0 and self.click_mode.isChecked() and self.series is not None \
            and self.series.step_of(k) is not None
        self.canvas.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)

    def _on_press(self, event):
        if getattr(event, "button", 1) not in (1, None):
            return
        ks, words, b = self.members_at(event)
        if ks:
            self._picked_bar = b if b >= 0 else None
            if b >= 0 and self._hist is not None:
                for j, patch in enumerate(self._hist[1]):
                    patch.set_facecolor(NOW if j == b else CLIM)
                    patch.set_alpha(0.6 if j == b else 0.35)
                self.canvas.draw_idle()
            self.show_members(ks, words)
            return
        if not self.click_mode.isChecked():
            return
        k = self.value_index(event)
        step = self.series.step_of(k) if self.series is not None and k >= 0 else None
        if step is not None:
            self.stepRequested.emit(int(step))

    def _on_click_mode(self, on: bool):
        if on and self.series is not None and not self.series.steps:
            self.hover.setText("The map shows a time mean: there is no one step to go to.")

    def _hold_heights(self) -> None:
        for label in self._steady:
            steady_height(label)

    def set_current_step(self, step: int) -> None:
        """The map now shows timestep `step`: marked here, and said."""
        s = self.series
        if s is None or not s.steps:
            return
        k = s.value_at_step(int(step))
        if k is None or k == s.current:
            return
        s.current = k
        s.map_value = None                    # (the map's value was the other step's)
        self.sentence.setText(self.sentence_for(s))
        self._show_returns(s)
        self._hold_heights()
        self._draw(s)

    # -- return periods (core/return_periods.py) ---------------------------------
    def _show_returns(self, s) -> None:
        """The once-in-100-years value and how often this year's comes."""
        from esdtools.ui.return_period_dialog import fit_for
        try:
            f = fit_for(s, "max")
        except Exception:                      # noqa: BLE001 - no fit: said why
            f = None
        if f is None:
            from esdtools.core import return_periods as R
            try:
                why = R.why_not(s)
            except Exception:                  # noqa: BLE001
                why = ""
            self.returns.setText(why)
            self.returns_btn.setEnabled(False)
        else:
            self.returns.setText(f.sentence(getattr(self, "returns_where", "here")))
            self.returns_btn.setEnabled(True)
        dlg = getattr(self, "return_dialog", None)
        if dlg is not None and dlg.isVisible():
            dlg.show_series(s)

    def show_return_periods(self):
        """The "Return periods…" window, for this record (its button lit while
        the window is open)."""
        if self.series is None:
            return None
        dlg = getattr(self, "return_dialog", None)
        if dlg is None:
            from esdtools.ui.return_period_dialog import ReturnPeriodDialog
            dlg = self.return_dialog = ReturnPeriodDialog(self)
            dlg.shown.connect(self._light_returns)
        dlg.show_series(self.series)
        self._light_returns(True)
        return dlg

    def toggle_return_periods(self):
        """The button: opens the window, or closes it when it is open."""
        dlg = getattr(self, "return_dialog", None)
        if dlg is not None and dlg.isVisible():
            dlg.close()
            self._light_returns(False)
            return None
        return self.show_return_periods()

    def _light_returns(self, on: bool) -> None:
        """Return periods… highlighted while its window is open."""
        on = bool(on)
        self.returns_btn.setProperty("lit", on)
        self.returns_btn.setStyleSheet(self.T.ghost_qss(checked=on))

    def sentence_for(self, s) -> str:
        """The sentence over the plots: the step on the map, and how unusual."""
        return s.summary()

    def show_message(self, text: str):
        self._picked_bar = None
        self.series = None
        for w in (self.bins_label, self.bins):
            w.setVisible(False)
        self.heading.setText("Time series at a point")
        self.sentence.setText(text)
        self.returns.setText("")
        self.returns_btn.setEnabled(False)
        self.note.setText("")
        self.figure.clear()
        self.canvas.draw_idle()
        self.copy_btn.setEnabled(False)
        self._up()

    def show_series(self, s: PS.PointSeries):
        if s is not self.series:
            self._picked_bar = None
            members = getattr(self, "members", None)
            if members is not None:
                members.hide()
        self.series = s
        self.copy_btn.setEnabled(True)
        self.copy_btn.setText("Copy as CSV")
        if getattr(s, "place", ""):
            self.heading.setText(f"{s.name} at {s.place} ({PS.where_words(s.lon, s.lat)})"
                                 f"  ·  station {int(s.index[0]) + 1}")
        else:
            self.heading.setText(f"{s.name} at {PS.where_words(s.lon, s.lat)}  ·  grid point "
                                 f"[{', '.join(str(i) for i in s.index)}]")
        self.sentence.setText(s.summary())
        self._show_returns(s)
        self._hold_heights()
        for w in (self.bins_label, self.bins):
            w.setVisible(s.kind == "yearly")
        what = {"yearly": "one value per year, the mean of its chosen months (Averages, "
                          "Year by year), as the time bar steps through them",
                "steps": "each step, as the time bar steps through them",
                "mean": "the variable's record (the map shows a time mean of it)"}[s.kind]
        middle = ("the spread of the years' values" if s.kind == "yearly" else
                  f"the climatology, each calendar month's mean over {s.base_words}"
                  if s.months is not None else "the mean over the base period")
        note = (f"The values here are what the map shows at this point: {what}, in the "
                "layer's units. Top: the record, with what it is compared with dashed and the "
                f"step on the map marked. Middle: {middle}. Bottom: the anomaly, the record "
                "minus what it is compared with. The base period is Pre-process › Anomaly's "
                "Years from … to.")
        if s.note:
            note = s.note + "  " + note
        self.note.setText(note)
        self._draw(s)
        self._up()

    def _up(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _draw(self, s: PS.PointSeries):
        fig = self.figure
        fig.clear()
        from esdtools.core.unit_text import shown, wrapped
        units = f" {wrapped(shown(s.units))}" if shown(s.units) else ""
        x, i = s.x, s.current
        ax1 = fig.add_subplot(3, 1, 1)
        ax2 = fig.add_subplot(3, 1, 2)
        ax3 = fig.add_subplot(3, 1, 3, sharex=ax1)
        self._axes = (ax1, ax2, ax3)
        self._hist = None
        # The record, with what it is compared with.
        style = dict(marker="o", ms=3) if s.kind == "yearly" else {}
        ax1.plot(x, s.values, color=LINE, lw=1.0, label="record", **style)
        ax1.plot(x, s.expected, color=CLIM, lw=0.9, ls="--",
                 label=(s.compared if s.kind == "yearly" else "") or "climatology")
        if s.kind == "mean" and s.averaged:
            ax1.plot(x[s.averaged], s.values[s.averaged], "o", color=NOW, ms=3, lw=0,
                     zorder=5, label="the steps the map's mean takes")
        elif i is not None and np.isfinite(s.values[i]):
            # On top of everything and not cut by the plot's edge (the most
            # extreme values sit right on it).
            ax1.plot([x[i]], [s.values[i]], "o", color=NOW, ms=7, mec=LINE, zorder=10,
                     clip_on=False, label="the step on the map")
        ax1.set_ylabel(f"value{units}")
        legend_outside(ax1)
        ax1.set_title("The record" + (" (one value per year)" if s.kind == "yearly" else ""),
                      fontsize=9, loc="left")
        # Middle: the usual values (the cycle through the year), or the years' spread.
        if s.kind == "yearly":
            vals = s.values[np.isfinite(s.values)]
            if vals.size:
                n_bins = self.bin_count(vals.size)
                if self.bins.is_auto():
                    self.bins.set_auto(n_bins)        # Auto's number, in grey
                _n, edges, patches = ax2.hist(vals, bins=n_bins, color=CLIM,
                                              alpha=0.35, edgecolor=CLIM, linewidth=0.6,
                                              label="the years")
                self._hist = (np.asarray(edges, float), list(patches))
                picked = getattr(self, "_picked_bar", None)
                if picked is not None and 0 <= picked < len(patches):
                    patches[picked].set_facecolor(NOW)
                    patches[picked].set_alpha(0.6)
            ref = float(s.expected[0]) if len(s.expected) else np.nan
            if np.isfinite(ref):
                ax2.axvline(ref, color=CLIM, lw=1.6, ls="--", label=s.compared)
            if i is not None and np.isfinite(s.values[i]):
                ax2.axvline(float(s.values[i]), color=NOW, lw=2.0, label="the year on the map")
            ax2.set_xlabel(f"value{units}", fontsize=8)
            ax2.set_ylabel("years")
            legend_outside(ax2)
            ax2.set_title("The years' values", fontsize=9, loc="left")
        elif s.months is not None and np.isfinite(s.clim).any():
            m = np.arange(1, 13)
            ax2.fill_between(m, s.clim - s.clim_std, s.clim + s.clim_std, color=CLIM,
                             alpha=0.18, lw=0, label="± 1 standard deviation")
            ax2.plot(m, s.clim, color=CLIM, lw=1.6, marker="o", ms=3, label="mean")
            if i is not None and np.isfinite(s.values[i]):
                ax2.plot([int(s.months[i])], [s.values[i]], "o", color=NOW, ms=7, mec=LINE,
                         zorder=10, clip_on=False, label="the step on the map")
            ax2.set_xticks(m)
            ax2.set_xticklabels(PS.MONTHS, fontsize=8)
            ax2.set_xlim(0.5, 12.5)
            legend_outside(ax2)
            ax2.set_ylabel(f"climatology{units}")
            ax2.set_title(f"The climatology ({s.base_words})", fontsize=9, loc="left")
        else:
            ref = float(np.nanmean(s.expected)) if len(s.expected) else np.nan
            if np.isfinite(ref):
                ax2.axhline(ref, color=CLIM, lw=1.6)
            ax2.text(0.5, 0.5, f"One mean over the base period ({s.base_words})",
                     ha="center", va="center", transform=ax2.transAxes, fontsize=9,
                     color="#555555")
            ax2.set_xticks([])
            ax2.set_title("The climatology", fontsize=9, loc="left")
        # The anomaly: above normal in red, below in blue.
        a = s.anomaly
        width = float(np.median(np.diff(x))) * 0.9 if len(x) > 1 else 0.8
        colors = np.where(np.nan_to_num(a) >= 0, WARM, COOL)
        ax3.bar(x, np.nan_to_num(a), width=width, color=colors, lw=0)
        ax3.axhline(0, color=LINE, lw=0.8)
        if i is not None and np.isfinite(a[i]):
            ax3.bar([x[i]], [a[i]], width=max(width, 0.05), color=NOW, ec=LINE, lw=0.8,
                    zorder=5)
        ax3.set_ylabel(f"anomaly{units}")
        ax3.set_xlabel("year" if s.dated else "timestep")
        ax3.set_title("The anomaly" + (" (as on the map)" if s.map_anomaly else ""),
                      fontsize=9, loc="left")
        for ax in (ax1, ax2, ax3):
            ax.tick_params(labelsize=8)
            ax.grid(True, color="#E3E6EC", lw=0.6)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        fig.tight_layout(h_pad=1.2)
        # The three plots the same width (one has no legend beside it): the
        # years line up from top to bottom.
        axes = (ax1, ax2, ax3)
        left = max(ax.get_position().x0 for ax in axes)
        right = min(ax.get_position().x1 for ax in axes)
        for ax in axes:
            box = ax.get_position()
            ax.set_position([left, box.y0, right - left, box.height])
        self.canvas.draw_idle()

    def _copy(self):
        if self.series is None:
            return
        QApplication.clipboard().setText(self.series.csv())
        self.copy_btn.setText("✓  Copied")



class MembersDialog(QDialog):
    """What goes into a histogram bar (or a month of the climatology): each
    value's date, the value, its anomaly and its timestep, highest first. A
    row clicked takes the map there (stepRequested)."""

    stepRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QAbstractItemView, QLabel, QTableWidget
        self.setWindowTitle("In this bar")
        self.setModal(False)
        self.resize(460, 420)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        self.heading = QLabel("")
        self.heading.setWordWrap(True)
        col.addWidget(self.heading)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["When", "Value", "Anomaly", "Timestep"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.cellClicked.connect(self._on_row)
        col.addWidget(self.table, 1)
        note = QLabel("Click a row to show it on the map.")
        note.setObjectName("Muted")
        foot = QHBoxLayout()
        foot.addWidget(note, 1)
        from esdtools.ui import studio as studio_ui
        self.close_btn = studio_ui.studio().C.danger_button("Close", self.close,
                                                            "Close this list")
        foot.addWidget(self.close_btn)
        col.addLayout(foot)
        self.rows = []                       # (when, value, anomaly, step) as shown

    def show_rows(self, s, ks, words: str):
        from PySide6.QtWidgets import QTableWidgetItem
        from esdtools.core.unit_text import shown
        u = shown(s.units)
        u = f" {u}" if u else ""
        order = sorted(ks, key=lambda k: -float(s.values[k]) if np.isfinite(s.values[k])
                       else np.inf)
        self.rows = []
        for k in order:
            step = s.step_of(k)
            when = s.labels[k] if k < len(s.labels) else f"step {k + 1}"
            self.rows.append((when, float(s.values[k]), float(s.anomaly[k]), step))
        what = "years" if s.kind == "yearly" else "values"
        self.heading.setText(f"<b>{words}</b>: {len(self.rows)} {what}, highest first")
        self.table.setRowCount(len(self.rows))
        for r, (when, v, a, step) in enumerate(self.rows):
            cells = (when, f"{v:.4g}{u}", f"{a:+.3g}{u}" if np.isfinite(a) else "",
                     "" if step is None else str(step + 1))
            for c, text in enumerate(cells):
                self.table.setItem(r, c, QTableWidgetItem(text))
        try:
            self.table.resizeColumnsToContents()
        except Exception:                    # noqa: BLE001 - as it is
            pass
        self.show()
        self.raise_()

    def _on_row(self, row: int, _col: int = 0):
        if 0 <= row < len(self.rows) and self.rows[row][3] is not None:
            self.stepRequested.emit(int(self.rows[row][3]))
