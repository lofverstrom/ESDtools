"""
preprocess_calendar.py

The Pre-process page's Calendar card (moving the dates, mid-month) and its
Calculate row (working a layer out before going to Plot).
"""
from __future__ import annotations

import html
from typing import List, Optional

from PySide6.QtWidgets import (
    QDoubleSpinBox, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget,
)

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.ui import theme as T
from esdtools.ui.widgets import Card, GhostButton
from esdtools.app.preprocess_common import CALC_LABEL, CALC_TICK_MS, CALC_TIP, SHIFT_TIP


class CalendarPart:
    """PreprocessPage's Calendar card and Calculate row."""

    # -- Calendar: move the dates ---------------------------------------------------------
    def _build_calendar_card(self) -> QWidget:
        from esdtools.core.steps import calendar as cal
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        cl.setSpacing(10)
        self._head(cl, "calendar", "Calendar", "(move the dates, e.g. month-end stamps to "
                                               "mid-month)", "calendar")
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel("Move the dates by"))
        self.shift_box = QDoubleSpinBox()
        self.shift_box.setRange(cal.SHIFT_MIN, cal.SHIFT_MAX)
        self.shift_box.setDecimals(1)
        self.shift_box.setSingleStep(1.0)
        self.shift_box.setSuffix(" days")
        self.shift_box.setKeyboardTracking(False)
        self.shift_box.setFixedHeight(T.CTRL_H)
        self.shift_box.setMinimumWidth(130)
        self.shift_box.setToolTip(SHIFT_TIP)
        self.shift_box.valueChanged.connect(lambda v: self._set_shift(float(v)))
        row.addWidget(self.shift_box)
        self.mid_month_btn = GhostButton(f"{cal.MID_MONTH_DAYS:+.0f} days: to mid-month",
                                         "calendar")
        self.mid_month_btn.setToolTip(
            "For monthly means stamped at midnight on the 1st of the next month (January's "
            "mean on 1 February): back 15 days, to the middle of their own month. Lit while "
            "the dates are moved by exactly that; click again to put them back.")
        self.mid_month_btn.setCheckable(True)
        self.mid_month_btn.clicked.connect(
            lambda on=False: self._set_shift(cal.MID_MONTH_DAYS if on else 0.0))
        row.addWidget(self.mid_month_btn)
        row.addStretch()
        cl.addLayout(row)
        # "Time axis from time bounds", as on Load Data (the same switch: the
        # file's own setting, so both show it), for files that have bounds.
        from esdtools.app.load_common import time_bounds_row
        self.bounds_row = time_bounds_row(self._on_time_bounds)
        cl.addWidget(self.bounds_row)
        self.shift_note = QLabel("")
        self.shift_note.setObjectName("Muted")
        self.shift_note.setWordWrap(True)
        cl.addWidget(self.shift_note)
        return card

    def _set_shift(self, days: float):
        """Move the dates of the layer's file (and so of every layer from it)."""
        if self._syncing:
            return
        spec = self._spec()
        info = self.store.get(spec.path) if spec is not None and spec.path else None
        if spec is None or info is None:
            return
        used = info.set_time_shift(days)
        for i, layer in enumerate(self.layers):
            if dm.normalize_path(layer.path) != dm.normalize_path(info.path):
                continue
            proc = {k: v for k, v in (layer.processing or {}).items() if k != "time_shift_days"}
            if used:
                proc["time_shift_days"] = used
            layer.processing = proc
            if i != self.index:
                self.changed.emit(i)
        self.timeAxisChanged.emit(info.path)
        self._sync()                       # the months, steps and notes, on the new dates
        self.changed.emit(self.index)

    def _light_mid_month(self, shift: float):
        """"−15 days: to mid-month" lit while the dates are moved by exactly
        that; any other value (typed in the box afterwards) puts it out."""
        from esdtools.core.steps import calendar as cal
        from esdtools.ui import icons
        on = shift == cal.MID_MONTH_DAYS
        self.mid_month_btn.blockSignals(True)
        self.mid_month_btn.setChecked(on)
        self.mid_month_btn.blockSignals(False)
        self.mid_month_btn.setIcon(icons.icon("calendar", T.ON_ACCENT if on else T.TEXT, 18))

    def _on_time_bounds(self, on: bool):
        """The time axis from the file's time bounds, or from its time
        variable: for every layer of the file (Load Data shows it too)."""
        from esdtools.app.load_common import show_time_bounds
        spec = self._spec()
        info = self.store.get(spec.path) if spec is not None and spec.path else None
        if info is None or self._syncing:
            return
        info.set_time_from_bounds(bool(on))
        show_time_bounds(self.bounds_row, info)
        self.timeAxisChanged.emit(info.path)
        self._sync()                       # the months, steps and notes, on the new times
        self.changed.emit(self.index)

    def time_axis_changed(self):
        """A file's time axis changed elsewhere (Load Data): shown again."""
        if self._spec() is not None:
            self._sync()

    def _sync_calendar(self, spec, var, p):
        info = self.store.get(spec.path) if spec.path else None
        from esdtools.app.load_common import show_time_bounds
        show_time_bounds(self.bounds_row, info)
        shift = float(getattr(info, "time_shift_days", 0.0) or 0.0) if info is not None else 0.0
        self.shift_box.blockSignals(True)
        self.shift_box.setValue(shift)
        self.shift_box.blockSignals(False)
        self._light_mid_month(shift)
        has_time = bool(var.time_dim) and info is not None
        for w in (self.shift_box, self.mid_month_btn):
            w.setEnabled(has_time)
        if not has_time:
            self.shift_note.setText(f"{var.name} has no time axis: there are no dates to move.")
            return
        labels = info.time_labels(var.time_dim)
        parts = []
        if labels:
            first = labels[0].text
            if shift:
                try:
                    coord = info.dataset[var.time_dim]
                    stored = dm.format_time_values(
                        dm.shift_times(coord.values[:1], -shift,
                                       str(coord.attrs.get("units", ""))),
                        str(coord.attrs.get("units", "")))[0].text
                    parts.append(f"The first step is now {first} (was {stored}).")
                except Exception:              # noqa: BLE001 - a note only
                    parts.append(f"The first step is now {first}.")
            else:
                parts.append(f"The first step is {first}.")
        bounds = ", ".join(sorted(set(info.time_bounds.values())))
        if bounds and info.time_from_bounds:
            parts.append(f"This file's times come from {bounds} (the middle of each step), "
                         "so they're most likely right already.")
        elif bounds:
            parts.append(f"This file has {bounds}: switching Load Data's “Time axis from "
                         f"{bounds}” on puts each time in the middle of its step instead.")
        else:
            parts.append("This file has no time bounds, so each time is as the model wrote "
                         "it: often the end of the step.")
        parts.append("Every layer from this file moves with it.")
        self.shift_note.setText(" ".join(parts))

    # -- Calculate (Averages and Anomaly) ------------------------------------------
    def _calc_row(self) -> QHBoxLayout:
        """Calculate, a busy bar while it works and what it did: one in the
        Averages card and one in the Anomaly card, showing the same."""
        row = QHBoxLayout()
        row.setSpacing(10)
        btn = GhostButton(CALC_LABEL, "sigma")
        btn.setToolTip(CALC_TIP)
        btn.clicked.connect(self.calculate)
        row.addWidget(btn)
        bar = QProgressBar()
        bar.setRange(0, 0)                       # busy: no end known
        bar.setTextVisible(False)
        bar.setFixedSize(140, 8)
        bar.setStyleSheet(f"QProgressBar {{ border: none; border-radius: 4px; "
                          f"background: {T.FIELD_BORDER}; }} QProgressBar::chunk "
                          f"{{ background: {T.ACCENT}; border-radius: 4px; }}")
        bar.setVisible(False)
        row.addWidget(bar)
        note = QLabel("")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        row.addWidget(note, 1)
        self._calc_rows.append((btn, bar, note))
        return row

    @staticmethod
    def _calc_needed(p) -> bool:
        """Whether the layer has averages or an anomaly to work out."""
        return p.get("time_mean", "none") != "none" or p.get("anomaly", "none") != "none" \
            or bool(p.get("zonal_mean"))

    def calculate(self):
        """Work out this layer's averages and anomalies now (see calculateRequested)."""
        spec, var = self._spec(), self._var()
        if spec is None or var is None or self._calc_busy:
            return
        problems = dm.layer_problems(spec, self.store)
        if problems:
            self._calc_text(f"Not ready: {problems[0]}", "warning")
            return
        self.calculateRequested.emit(self.index)

    def set_calculating(self, on: bool):
        """Show (or stop showing) that the data is being worked out: Calculate
        greyed as "Calculating…", the busy bar and the time it has taken."""
        import time
        self._calc_busy = on
        for btn, bar, _note in self._calc_rows:
            btn.setEnabled(not on)
            btn.setText("Calculating" if on else CALC_LABEL)
            bar.setVisible(on)
        if on:
            self._calc_started = time.monotonic()
            self._tick_calc()
            self._calc_timer.start(CALC_TICK_MS)
        else:
            self._calc_timer.stop()

    def _tick_calc(self):
        import time
        if not self._calc_busy:
            return
        spent = time.monotonic() - self._calc_started
        self._calc_text(f"Working out the averages and anomalies… {spent:.0f} s")

    def calc_done(self, error: str = "", problems: Optional[List[str]] = None):
        """The calculation finished: what came of it."""
        import time
        spent = time.monotonic() - self._calc_started if self._calc_started else 0.0
        self.set_calculating(False)
        spec = self._spec()
        mine = [x.split(": ", 1)[-1] for x in (problems or [])
                if spec is not None and x.startswith(f"{spec.name}: ")]
        if error:
            self._calc_text(f"Couldn't calculate: {html.escape(error)}", "error")
        elif mine:
            self._calc_text(f"Calculated in {spent:.1f} s, with a problem: "
                            f"{html.escape(mine[0])}", "warning")
        else:
            self._calc_text(f"Calculated in {spent:.1f} s: the Plot page shows it at once.",
                            "done")

    def _calc_text(self, text: str, state: str = ""):
        color = {"error": T.DANGER, "warning": getattr(T, "WARNING", T.DANGER),
                 "done": getattr(T, "SUCCESS", T.ACCENT)}.get(state)
        for _btn, _bar, note in self._calc_rows:
            note.setText(text)
            note.setStyleSheet(f"color: {color};" if color else "")

    def _show_calc_state(self):
        """Calculate's note when nothing is running: needed, done or not."""
        if self._calc_busy or not self._calc_rows:
            return
        spec = self._spec()
        if spec is None or self._var() is None:
            self._calc_text("")
            return
        needed = self._calc_needed(P.settings(spec.processing))
        for btn, _bar, _note in self._calc_rows:
            btn.setEnabled(needed)
        done = False
        if needed and callable(self.is_calculated):
            try:
                done = bool(self.is_calculated(spec))
            except Exception:                  # noqa: BLE001 - just not known
                done = False
        if not needed:
            self._calc_text("No time mean, zonal mean or anomaly to work out.")
        elif done:
            self._calc_text("Worked out for this step and level: the Plot page shows it at "
                            "once.", "done")
        else:
            self._calc_text("Not worked out yet: Calculate, or go to Plot (which works it "
                            "out then).")

    def _on_rank(self, on: bool):
        """Rank among the years on or off; its colours and records with it."""
        self._put("rank", bool(on))
        for w in (self.rank_colors, self.rank_records):
            w.setEnabled(bool(on))
