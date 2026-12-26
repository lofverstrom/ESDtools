"""
preprocess_averages.py

The Pre-process page's Averages and Anomaly cards: the time mean and its
months, the anomaly's months and years, and its significance.
"""
from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from esdtools.core import preprocess as P
from esdtools.core import slicing
from esdtools.ui.widgets import SegmentedControl, Switch
from esdtools.ui.widgets import StepPicker
from esdtools.app.preprocess_common import MonthPicker, OPTION_GAP, WEIGHT_TIPS


class AveragesPart:
    """PreprocessPage's Averages and Anomaly cards."""

    # -- averages ----------------------------------------------------------------
    def _sync_averages(self, spec, var, p):
        has_time = bool(var.time_dim) and var.size_of(var.time_dim) > 1
        mode = p["time_mean"] if has_time else "none"
        self.tmean_seg.set_value("range" if mode == "all" else mode)   # (old "Every step")
        for key in ("range", "months", "monthly", "yearly"):
            self.tmean_seg.set_option_enabled(key, has_time,
                                              "" if has_time else f"{var.name} has no time axis")
        labels = []
        if has_time:
            info = self.store.open(spec.path)
            labels = [f"Step {i + 1} – {t.text}" for i, t in
                      enumerate(info.time_labels(var.time_dim))]
        for box, key, default in ((self.tmean_start, "time_mean_start", 0),
                                  (self.tmean_stop, "time_mean_stop", len(labels) - 1)):
            box.blockSignals(True)
            box.clear()
            box.addItems(labels)
            value = int(p[key]) if int(p[key]) >= 0 else default
            box.setCurrentIndex(min(max(value, 0), len(labels) - 1) if labels else -1)
            box.blockSignals(False)
            box.fit_to_items()
        self.tmean_months.set_months(p["time_mean_months"] or [])
        self.tweights_seg.set_value(p["time_weights"])
        self.season_ends.set_value(p.get("season_ends") or "drop")
        self.zmean_on.setChecked(bool(p["zonal_mean"]))
        for w, key, default in ((self.rank_on, "rank", False),
                                (self.rank_colors, "rank_colors", True),
                                (self.rank_records, "rank_records", False)):
            w.blockSignals(True)
            w.setChecked(bool(p.get(key, default)))
            w.blockSignals(False)
        for w in (self.rank_colors, self.rank_records):
            w.setEnabled(bool(p.get("rank")))
        self._show_averages(spec, var, p)

    def _show_averages(self, spec, var, p):
        mode = p["time_mean"]
        self.tmean_range.setVisible(mode in ("all", "range", "months", "monthly", "yearly"))
        self.tmean_months.setVisible(mode in ("months", "monthly", "yearly"))
        self.tmean_from.setText("Years from" if mode in ("months", "monthly", "yearly")
                                else "From")
        for w in (self.season_ends, self.season_ends_label):
            w.setVisible(mode == "yearly")
        # A rank is of one step, or of a year's season (Year by year).
        for w in (self.rank_row, self.rank_row_label):
            w.setVisible(mode in ("none", "yearly"))
        # Weights mean nothing without a time mean: greyed out then.
        for w in (self.tweights_seg, self.tweights_label):
            w.setEnabled(mode != "none")
        notes = {
            "none": "Each step on its own (the Load Data page's step, and the time bar).",
            "all": "The mean over every step.",
            "range": "The mean over the steps from … to (both included); from the first to "
                     "the last step, every step.",
            "months": "A seasonal climatology: the mean over every step in the chosen months "
                      "from … to: pick a season (it sets the months after it) or the months "
                      "one by one. DJF takes all the Decembers, Januaries and Februaries; ANN "
                      "every month.",
            "monthly": "A monthly climatology: each month's mean over the years from … to "
                       "(the base period), one step per month for the time bar to step "
                       "through. ANN (every month) gives 12 steps, January to December; a "
                       "season gives its months, e.g. DJF: December, January and February, "
                       "each still a month of its own (not averaged together).",
            "yearly": "Year by year: each year's chosen months on their own, from … to. One "
                      "month (Jan): only the Januaries, one step per year. A season (DJF): "
                      "each winter's mean of December, January and February, one per year; a "
                      "winter belongs to the year it starts in (DJF 1990/91 is December 1990 "
                      "to February 1991). With an anomaly from the monthly or seasonal "
                      "climatology, each year minus the climatology of the same months.",
        }
        text = notes.get(mode, "")
        if mode != "none":
            text += (" Weighted by the length of each step: from the time bounds when the "
                     "file has them, else by the days in each month (in the file's own "
                     "calendar) for monthly data; equal otherwise. "
                     + ("The time bar steps through the months. " if mode == "monthly" else
                        "The time bar steps through the years. " if mode == "yearly" else
                        "The time bar has nothing to step through while it's on. ")
                     + "Each mean reads every step it uses, which can take a while for a "
                     "big file.")
        self.tmean_note.setText(text)
        self._check_tmean_steps(spec, var, mode)
        view = getattr(spec, "view", "map")
        self.zmean_note.setText(
            "Averages along longitude before drawing (equally weighted: the cells along a "
            "latitude circle are the same size). For a Section or Hovmöller whose axes "
            "don't include longitude, e.g. latitude × depth for a zonal-mean section, or "
            "latitude × time. A map needs longitude, so it isn't used there: for the "
            "departure from the zonal mean on a map, use the Anomaly below."
            + ("  (This layer is a map now: choose Plot as: Section on Load Data.)"
               if view == "map" and p["zonal_mean"] else ""))

    def _check_tmean_steps(self, spec, var, mode: str):
        """Red warning, right under the control, when the current Time mean
        choice actually matches no steps in this variable's time axis — e.g.
        a DJF average asked of a file that only has April in it. Without
        this, the layer just quietly has nothing to plot: Plot as a map or
        section disappears with no clue why."""
        if mode not in ("months", "monthly", "yearly"):
            self.tmean_warn.hide()
            return
        info = self.store.get(spec.path) if spec.path else None
        if info is None:
            self.tmean_warn.hide()
            return
        try:
            if mode == "yearly":
                blocks, _labels, left = slicing.season_blocks(info, var,
                                                              P.settings(spec.processing))
                if not blocks:
                    self.tmean_warn.setText(
                        "No year has all of the chosen months from … to"
                        + (f" ({left} with only some of them: Part seasons › Average the "
                           "months there are keeps those)" if left else "")
                        + ": this layer has nothing to plot.")
                    self.tmean_warn.show()
                    return
                self.tmean_warn.hide()
                return
            if mode == "monthly":
                shown = slicing.shown_steps(spec, var, info)
                if shown is None:
                    self.tmean_warn.setText("This file's times aren't dates, so its months "
                                            "aren't known: there's no monthly climatology.")
                    self.tmean_warn.show()
                    return
                idx = shown[0]
            else:
                idx, _what = slicing.time_steps(spec, var, info)
        except Exception:                      # noqa: BLE001 - a warning only
            self.tmean_warn.hide()
            return
        if idx:
            self.tmean_warn.hide()
        else:
            self.tmean_warn.setText(
                "None of this file's time steps fall in the chosen months — there's "
                "nothing to average, so this layer has nothing to plot. Pick different "
                "months, or check the file's actual date range.")
            self.tmean_warn.show()

    def _on_tmean(self, mode: str):
        spec = self._spec()
        if mode == "monthly" and spec is not None and not self._syncing \
                and "time_mean_months" not in (spec.processing or {}):
            # A monthly climatology starts with all 12 months (the seasonal one with DJF).
            self._put("time_mean_months", list(range(1, 13)))
            self.tmean_months.set_months(range(1, 13))
        self._put("time_mean", mode)
        spec, var = self._spec(), self._var()
        if spec is not None and var is not None:
            self._show_averages(spec, var, P.settings(spec.processing))

    def _on_tmean_step(self, key: str, i: int) -> None:
        """From / to picked. A layer with the old "Every step" becomes A range."""
        if i < 0 or self._syncing:
            return
        spec = self._spec()
        if spec is not None and P.settings(spec.processing)["time_mean"] == "all":
            self._put("time_mean", "range")
        self._put(key, int(i))

    def _on_months(self, months):
        if self._syncing:
            return
        self._put("time_mean_months", list(months))

    # -- Anomaly: A field -------------------------------------------------------------
    def _build_month_anomaly_box(self) -> QWidget:
        """The monthly climatology's base period, and which months to show."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)
        rows = QGridLayout()
        rows.setHorizontalSpacing(10)
        rows.setVerticalSpacing(6)
        rows.setColumnStretch(2, 1)
        rows.addWidget(QLabel("Years from"), 0, 0)
        self.anom_start = StepPicker()
        self.anom_stop = StepPicker()
        for w, key in ((self.anom_start, "anom_start"), (self.anom_stop, "anom_stop")):
            w.setToolTip("The base period: each month's mean is over its steps from … to "
                         "(both included), e.g. 1981–2010. Type a step number to jump to it.")
            w.currentIndexChanged.connect(lambda i, k=key: self._put(k, int(i)) if i >= 0
                                          else None)
        rows.addWidget(self.anom_start, 0, 1)
        rows.addWidget(QLabel("to"), 1, 0)
        rows.addWidget(self.anom_stop, 1, 1)
        lay.addLayout(rows)
        # How the climatology's steps are weighed (the time mean's, the
        # monthly and the seasonal one), as on Averages.
        self.anom_weights_row = QWidget()
        wl = QHBoxLayout(self.anom_weights_row)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(10)
        wl.addWidget(QLabel("Weights"))
        self.anom_weights = SegmentedControl({"length": "Length of each step",
                                              "equal": "Equal"}, tips=WEIGHT_TIPS,
                                             spacing=OPTION_GAP)
        self.anom_weights.changed.connect(lambda v: self._put("anom_weights", v))
        wl.addWidget(self.anom_weights)
        wl.addStretch()
        lay.addWidget(self.anom_weights_row)
        # Is the anomaly significant? (core/significance.py; dots on the Plot page.)
        self.sig_row = QWidget()
        sl = QHBoxLayout(self.sig_row)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(10)
        sl.addWidget(QLabel("Significance"))
        from esdtools.core import significance as SIG
        self.sig_level = SegmentedControl(dict(SIG.LEVELS), tips={
            "off": "No test",
            "90": "Dots where the anomaly is significant at 90% confidence (p ≤ 0.10)",
            "95": "Dots where the anomaly is significant at 95% confidence (p ≤ 0.05)",
            "99": "Dots where the anomaly is significant at 99% confidence (p ≤ 0.01)"},
            spacing=OPTION_GAP)
        self.sig_level.changed.connect(lambda v: self._put("sig_level", v))
        sl.addWidget(self.sig_level)
        self.sig_fdr = Switch(False, "On: allow for testing every point of the map at once "
                                     "(the false discovery rate, Wilks 2016), so fewer points "
                                     "pass by chance alone. Off: each point tested alone.")
        self.sig_fdr.toggled.connect(lambda on: self._put("sig_fdr", bool(on)))
        sl.addWidget(self.sig_fdr)
        self.sig_fdr_label = QLabel("Field significance")
        self.sig_fdr_label.setToolTip(self.sig_fdr.toolTip())
        sl.addWidget(self.sig_fdr_label)
        sl.addStretch()
        lay.addWidget(self.sig_row)
        self.sig_note = QLabel("")
        self.sig_note.setObjectName("Muted")
        self.sig_note.setWordWrap(True)
        lay.addWidget(self.sig_note)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.anom_months_label = QLabel("Show")
        row.addWidget(self.anom_months_label)
        self.anom_months = MonthPicker({"ANN": "Every step (every month)"}, spaced=True)
        self.anom_months.setToolTip("The months whose steps the time bar goes through")
        self.anom_months.changed.connect(
            lambda months: self._put("anom_months", list(months) or list(range(1, 13))))
        row.addWidget(self.anom_months, 1)
        # (A widget, so the time mean's anomaly can show the years without it.)
        self.anom_months_row = QWidget()
        self.anom_months_row.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.anom_months_row)
        self.anom_note = QLabel("")
        self.anom_note.setObjectName("Muted")
        self.anom_note.setWordWrap(True)
        lay.addWidget(self.anom_note)
        self.anom_box = box
        box.setVisible(False)
        return box

    def _show_anom_box(self, anomaly: str) -> None:
        """The base period (Years from … to) and the Weights for the
        anomalies in time: the time mean's, the monthly and the seasonal
        climatology's; the months to show for the climatologies only."""
        self.anom_box.setVisible(anomaly in ("time", "monthly", "seasonal"))
        spec = self._spec()
        yearly = spec is not None and P.settings(spec.processing).get("time_mean") == "yearly"
        # (Year by year: the climatology of its own months, so no choice here.)
        self.anom_months_row.setVisible(anomaly in ("monthly", "seasonal") and not yearly)
        self.anom_weights_row.setVisible(anomaly in ("time", "monthly", "seasonal"))
        self.sig_row.setVisible(anomaly in ("time", "monthly", "seasonal"))
        self.sig_note.setVisible(anomaly in ("time", "monthly", "seasonal"))

    def _sync_month_anomaly(self, spec, var, p):
        self._show_anom_box(p["anomaly"])
        labels = []
        if var.time_dim and var.size_of(var.time_dim) > 1:
            info = self.store.open(spec.path)
            labels = [f"Step {i + 1} – {t.text}" for i, t in
                      enumerate(info.time_labels(var.time_dim))]
        for box, key, default in ((self.anom_start, "anom_start", 0),
                                  (self.anom_stop, "anom_stop", len(labels) - 1)):
            box.blockSignals(True)
            box.clear()
            box.addItems(labels)
            value = int(p[key]) if int(p[key]) >= 0 else default
            box.setCurrentIndex(min(max(value, 0), len(labels) - 1) if labels else -1)
            box.blockSignals(False)
            box.fit_to_items()
        self.anom_months.set_months(p["anom_months"] or range(1, 13))
        self.anom_weights.set_value(p.get("anom_weights") or "length")
        self.sig_level.set_value(str(p.get("sig_level") or "off"))
        self.sig_fdr.blockSignals(True)
        self.sig_fdr.setChecked(bool(p.get("sig_fdr")))
        self.sig_fdr.blockSignals(False)
        self._show_month_anomaly_note(spec, var, p)

    def _show_month_anomaly_note(self, spec, var, p):
        text = ""
        clim = p.get("time_mean", "none") != "none"
        weighed = ("each step weighed by its length"
                   if (p.get("anom_weights") or "length") == "length"
                   else "every step weighing the same")
        # With a time mean, the months say which climatology is taken away;
        # without, which steps the time bar visits.
        self.anom_months_label.setText("Climatology of" if clim else "Show")
        self.anom_months.setToolTip(
            "The months whose mean over the base period is taken from the time mean "
            "(e.g. JJA: the June–August climatology)" if clim else
            "The months whose steps the time bar goes through")
        if p["anomaly"] == "time":
            try:
                info = self.store.get(spec.path)
                n = var.size_of(var.time_dim)
                a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
                labels = info.time_labels(var.time_dim) if info is not None else []
                span = (f"{labels[a].text} to {labels[b].text}" if labels else
                        f"steps {a + 1} to {b + 1}")
                text = (f"Minus the mean of steps {a + 1}–{b + 1} ({span}"
                        f"{', every step' if (a, b) == (0, n - 1) else ''}), at each point, "
                        f"{weighed}.")
            except Exception:                  # noqa: BLE001 - a note only
                text = ""
        elif p["anomaly"] in ("monthly", "seasonal"):
            if clim:
                try:
                    info = self.store.get(spec.path)
                    idx, words = slicing.time_steps(spec, var, info,
                                                    slicing.clim_settings(p))
                    tidx, twords = slicing.time_steps(spec, var, info, p)
                    text = (f"The time mean ({twords}) minus the climatology: the mean of "
                            f"{words}, {weighed}." if idx else
                            "None of the steps in the base period fall in the chosen months: "
                            "there's no climatology to take away.")
                except Exception as exc:           # noqa: BLE001 - a note only
                    text = f"The climatology can't be worked out: {exc}"
            else:
                try:
                    info = self.store.get(spec.path)
                    months = slicing.step_months(info, var) if info is not None else None
                    if months is None:
                        text = ("This file's times aren't dates, so the months aren't "
                                "known.")
                    else:
                        idx, words = slicing.time_steps(
                            spec, var, info, dict(p, time_mean="month_anomaly"))
                        shown = slicing.shown_steps(spec, var, info)
                        text = (f"This step: minus the mean of {words}, {weighed}. "
                                "The time bar goes "
                                + (f"through the {len(shown[0])} steps in the chosen months."
                                   if shown is not None else "through every step."))
                except Exception:                  # noqa: BLE001 - a note only
                    text = ""
        self.anom_note.setText(text)
        self._show_sig_note(p)

    def _show_sig_note(self, p) -> None:
        """Which test Significance does, in a sentence (core/significance.py)."""
        on = str(p.get("sig_level") or "off") != "off"
        for w in (self.sig_fdr, self.sig_fdr_label):
            w.setEnabled(on)
        if not on:
            text = ("Off. A test marks with dots, on the Plot page, where the anomaly is "
                    "unlikely to be chance.")
        elif p.get("time_mean", "none") != "none":
            text = ("Welch's t-test: the time mean's years against the climatology's years "
                    "(each year averaged first). Dots on the Plot page where they differ.")
        else:
            text = ("A t-test for one step: dots on the Plot page where this step lies "
                    "outside the spread of the climatology's steps.")
        if on:
            text += (" It assumes the years are independent (a trend or persistence makes it "
                     "too generous).")
        self.sig_note.setText(text)
