"""
return_period_dialog.py

The time-series windows' "Return periods…" (core/return_periods.py): how a
"once-in-100-years" value is estimated, shown step by step on the record at
the point (or region): each year's highest (or lowest) value, the extreme-
value curve fitted to them, and the value for any return period read off
it, with how uncertain it is. For students who meet the "100-year flood" in
the news. Not modal.

    dlg = ReturnPeriodDialog(parent)
    dlg.show_series(series)     # a PointSeries or RegionSeries

The plot is the usual return-level plot: return period (years, on a log
scale) across, the value up; the observed yearly extremes as dots at their
empirical return periods, the fitted GEV as a line, and the middle 90 % of
the bootstrap refits shaded (Coles 2001, section 3.4).
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout

from esdtools.core import return_periods as R

FIT = "#0072B2"
DOTS = "#1B2638"
NOW = "#009E73"
BAND = "#0072B2"
#: The share of the figure's height a row of the legend takes (8 pt text in
#: a figure about 4 inches tall), kept free for it under the plot.
LEGEND_ROW = 0.055


class ReturnPeriodDialog(QDialog):
    #: Shown (True) or closed (False): the time-series window lights its
    #: "Return periods…" button while this is open.
    shown = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        from matplotlib.figure import Figure
        from esdtools.ui import studio as studio_ui
        from esdtools.ui.widgets import SegmentedControl
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.setWindowTitle("Return periods")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.resize(820, 720)
        self.series = None
        self.fit: Optional[R.ReturnFit] = None
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(10)
        self.heading = C.label("", T.LABEL_STRONG, wrap=True)
        col.addWidget(self.heading)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.side = SegmentedControl({"max": "Highest", "min": "Lowest"})
        self.side.set_value("max")
        self.side.setToolTip("Each year's highest value (heat, heavy rain, strong wind) or "
                             "lowest (cold, drought)")
        self.side.changed.connect(lambda _v: self._refresh())
        row.addWidget(self.side)
        row.addSpacing(16)
        row.addWidget(QLabel("Once in"))
        self.period = QSpinBox()
        self.period.setRange(2, 1000)
        self.period.setValue(100)
        self.period.setSuffix(" years")
        self.period.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
        self.period.valueChanged.connect(lambda _v: self._say())
        row.addWidget(self.period)
        self.answer = C.label("", T.LABEL, wrap=True)
        self.answer.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.answer, 1)
        col.addLayout(row)
        self.figure = Figure(figsize=(7, 4.2), facecolor="white")
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setMinimumHeight(320)
        col.addWidget(self.canvas, 1)
        self.how = C.label("", T.LABEL_SMALL, wrap=True)
        self.how.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.how)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.close_btn = C.danger_button("Close", self.close, "Close this window")
        bottom.addWidget(self.close_btn)
        col.addLayout(bottom)

    def showEvent(self, event):
        super().showEvent(event)
        self.shown.emit(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.shown.emit(False)

    # -- showing -------------------------------------------------------------------
    def show_series(self, s) -> None:
        self.series = s
        self._refresh()
        self.show()
        self.raise_()


    def _refresh(self) -> None:
        s = self.series
        side = self.side.value() if hasattr(self.side, "value") else "max"
        self.fit = fit_for(s, side) if s is not None else None
        name = getattr(s, "name", "") if s is not None else ""
        self.heading.setText(f"How often? {name}".strip())
        if self.fit is None:
            why = R.why_not(s) if s is not None else ""
            self.answer.setText("")
            self.how.setText(why or "No return periods for this record.")
            self.figure.clear()
            self.canvas.draw_idle()
            return
        self._say()
        self._draw()
        self.how.setText(explain(self.fit))

    def _units(self) -> str:
        from esdtools.core.unit_text import shown
        u = shown(self.fit.units) if self.fit else ""
        return f" {u}" if u else ""

    def _say(self) -> None:
        f = self.fit
        if f is None:
            return
        T = int(self.period.value())
        u = self._units()
        text = f"<b>{_fmt(f.level(T))}{u}</b>"
        lo, hi = f.band.get(T, (math.nan, math.nan))
        if not (np.isfinite(lo) and np.isfinite(hi)):
            lo, hi = _band_at(f, T)
        if np.isfinite(lo) and np.isfinite(hi):
            text += f"  (likely {_fmt(lo)} to {_fmt(hi)}{u})"
        self.answer.setText(text)

    def _draw(self) -> None:
        f = self.fit
        fig = self.figure
        fig.clear()
        ax = fig.add_subplot(1, 1, 1)
        T, lev = f.curve()
        ax.plot(T, lev, color=FIT, lw=1.8, label=f"fitted curve (GEV, {f.method})")
        bt = sorted(t for t, (a, b) in f.band.items() if np.isfinite(a) and np.isfinite(b))
        if bt:
            ax.fill_between(bt, [f.band[t][0] for t in bt], [f.band[t][1] for t in bt],
                            color=BAND, alpha=0.15, lw=0, label="likely range (90 %)")
        et, ev = f.empirical()
        ax.plot(et, ev, "o", color=DOTS, ms=4, label=f"the {len(ev)} years' "
                + ("values" if f.per_year == "yearly values" else
                   "highest" if f.side == "max" else "lowest"))
        if f.current_value is not None and np.isfinite(f.current_value):
            p = f.period(f.current_value)
            ax.axhline(f.current_value, color=NOW, lw=1.4, ls="--",
                       label=f"{f.current_year}: about every "
                             f"{p:.0f} years" if np.isfinite(p) and p < 1000 else
                       f"{f.current_year}")
        ax.set_xscale("log")
        ax.set_xlim(1, max(R.PERIODS))
        ax.set_xticks(list(R.PERIODS))
        ax.set_xticklabels([str(t) for t in R.PERIODS])
        ax.set_xlabel("return period (years): how often, on average")
        what = ("the year's value" if f.per_year == "yearly values" else
                f"{'highest' if f.side == 'max' else 'lowest'} of the year")
        ax.set_ylabel(f"{what}{self._units()}")
        ax.grid(True, which="major", color="#DDDDDD", lw=0.6)
        # The legend in a strip of its own under the plot (two columns): never
        # over the dots, the curve or this year's line, nor the axis' words.
        handles, labels = ax.get_legend_handles_labels()
        fig.legend(handles, labels, fontsize=8, frameon=False, loc="lower center", ncol=2,
                   bbox_to_anchor=(0.5, 0.01), borderaxespad=0.0)
        rows = (len(labels) + 1) // 2
        try:
            fig.tight_layout(rect=(0, LEGEND_ROW * rows + 0.02, 1, 1))
        except Exception:                      # noqa: BLE001 - as drawn
            pass
        self.canvas.draw_idle()


def fit_for(series, side: str = "max") -> Optional[R.ReturnFit]:
    """The fit of a series (kept with it, so it is made once per side), with
    the map's year as it is now."""
    if series is None:
        return None
    fits = series.__dict__.setdefault("_return_fits", {})
    if side not in fits:
        fits[side] = R.fit_record(series, side)
    f = fits[side]
    if f is not None:
        _years, _m, cy, cv, _w = R.yearly_blocks(series, side)
        f.current_year, f.current_value = cy, cv
    return f


def _band_at(f: R.ReturnFit, T: float):
    """The likely range at T, from the PERIODS' (log-interpolated)."""
    ts = sorted(t for t, (a, b) in f.band.items() if np.isfinite(a) and np.isfinite(b))
    if len(ts) < 2:
        return math.nan, math.nan
    lx = np.log(ts)
    lo = np.interp(math.log(T), lx, [f.band[t][0] for t in ts])
    hi = np.interp(math.log(T), lx, [f.band[t][1] for t in ts])
    return float(lo), float(hi)


def _fmt(v: float) -> str:
    return R._fmt(v)


def explain(f: R.ReturnFit) -> str:
    """How the numbers were made, in steps (for the window's foot)."""
    n = len(f.maxima)
    first, last = (min(f.years), max(f.years)) if f.years else ("", "")
    limit = "an upper" if f.side == "max" else "a lower"
    shape = (f"a tail with {limit} limit" if f.c > 0.05 else
             "a heavy tail: rare values can be much more extreme" if f.c < -0.05 else
             "close to a Gumbel curve")
    text = (f"How it's worked out: (1) take the {f.per_year}, {first}–{last} ({n} values, "
            f"the dots); (2) fit a generalized extreme value (GEV) curve to them by "
            f"{f.method} ({shape}); (3) read the value for a return period off the curve. "
            "“Once in 100 years” means a 1 % chance in any one year, not once a "
            "century on schedule. The shading is how far the curve could be off, from "
            f"{R.BOOTSTRAP} refits to records like this one: a 100-year value from {n} years "
            "of data is an extrapolation, so it is uncertain.")
    if f.what == "anomaly":
        text += " The values are the anomaly, as the map shows it."
    if n < R.FEW_YEARS:
        text += f" Only {n} years: a rough guide."
    return text
