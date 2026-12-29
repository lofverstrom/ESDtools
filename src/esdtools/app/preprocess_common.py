"""
preprocess_common.py

What the Pre-process page's parts share: the lists of choices and their notes,
and its small widgets (MonthPicker, RowsChoice, AnomalyChoice, FileCombo).
"""
from __future__ import annotations

import html
import os
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.core import units as U
from esdtools.ui.widgets import SegmentedControl, fit_segment_button


#: How units show in the lists (the precipitation m/s needs telling apart).
UNIT_NAMES = {"m/s precip": "m/s (of water, a precipitation rate)",
              "kg/m2/s": "kg m⁻² s⁻¹ (= mm/s of water)"}
ANOMALY_CHOICES = {"none": "None", "zonal": "Zonal mean", "meridional": "Meridional mean",
                   "global": "Global mean", "time": "Time mean",
                   "monthly": "Monthly climatology", "seasonal": "Seasonal climatology",
                   "field": "Field"}
#: The Averages card's rows: a time mean (one of these), then (rows of their
#: own) its weights and the zonal mean, which goes with any of them.
TIME_MEAN_ROWS = (("", ("none",)), ("In time", ("range", "months", "monthly", "yearly")))
#: The Anomaly card's rows (one choice among them all): (row label, keys).
ANOMALY_ROWS = (("", ("none",)),
                ("In time", ("time", "seasonal", "monthly")),
                ("In space", ("zonal", "meridional", "global")),
                ("From a file", ("field",)))
ANOMALY_NOTES = {
    "none": "The data as it is (after any change of units).",
    "zonal": "At each latitude, the mean around the latitude circle is taken away: what "
             "is left is the departure from the zonal mean. On curvilinear grids and "
             "meshes the mean is over 1° latitude bands.",
    "meridional": "At each longitude, the area-weighted mean along the meridian is taken "
                  "away.",
    "global": "The area-weighted mean of the whole field is taken away, leaving the "
              "departure from the global mean. Yes, area-weighted: on a regular grid each "
              "row counts by the area of its latitude band, sin(north edge) − sin(south "
              "edge) (exact for any row spacing); on a curvilinear grid by the file's cell areas (cell_measures, "
              "areacella, TAREA…) or, without them, cell areas worked out from its 2-D "
              "latitudes and longitudes; on a mesh by the file's cell areas, else "
              "cos(latitude). Missing values are left out.",
    "time": "The mean over the base period (Years from … to; every step unless set), at "
            "the chosen level, is taken away point by point: the anomaly of this timestep. "
            "The first time reads those steps, which can take a while for a big file.",
    "monthly": "From each step, the mean of its own month over the years of the base "
               "period is taken away: every January minus the January mean, every February "
               "minus the February mean, and so on. The mean of each month is worked out "
               "once (the first time a step of that month is drawn). Pick a season's "
               "months to step through those months only (e.g. DJF: every December, "
               "January and February, each minus its own month's mean).",
    "seasonal": "From each step, the mean of its own season over the years of the base "
                "period is taken away: every December, January and February minus the mean "
                "of all the DJF months, and likewise MAM, JJA and SON. Each season's mean is "
                "worked out once. Pick months to step through those only.",
    "field": "A field from a file is subtracted: a monthly climatology (the step of this "
             "timestep's month), another time series (the step nearest this date), or one "
             "field for every step. It is read, not worked out, so it's quick every time. "
             "No climatology file yet? Make one from this data, once, with the button.",
}


#: The mask's File and Variable lists: as wide as a name and its dimensions
#: need, not the whole card.
MASK_COMBO_MAX_W = 440
#: The gap between the buttons of the Averages and Anomaly choices.
OPTION_GAP = 6
#: ("all", every step, is still understood: it is A range over every step,
#: and shows as that.)
TIME_MEAN_CHOICES = {"none": "None", "range": "Time mean",
                     "months": "Seasonal climatology", "monthly": "Monthly climatology",
                     "yearly": "Year by year"}
TIME_MEAN_TIPS = {
    "none": "No time mean: the layer shows one step at a time (the step chosen on Load "
            "Data, and the Plot page's time bar).",
    "all": "The mean over every step in the file, weighted as set under Weights.",
    "range": "The mean over a range of steps, from … to (both included), e.g. 1981–2010. "
             "From the first to the last step: the mean over every step.",
    "months": "A seasonal climatology: the mean over every step in the chosen months, from … "
              "to, all years together: a season (DJF, MAM, JJA, SON), ANN (every month: the "
              "annual mean) or any months you pick.",
    "monthly": "A monthly climatology: each month's mean over the years from … to, one step "
               "per month (12, or a season's months) for the time bar to step through.",
    "yearly": "Year by year: the chosen months of each year, from … to: one month (only the "
              "Januaries, one step per year) or a season averaged (each winter's DJF mean), "
              "the time bar stepping through the years.",
}
WEIGHT_TIPS = {
    "length": "Each step counts by its length: from the time bounds when the file has them, "
              "else by the days in each month (in the file's own calendar) for monthly "
              "data. A 31-day January counts more than a 28-day February.",
    "equal": "Every step counts the same, whatever its length.",
}
ANOMALY_TIPS = {
    "none": "No anomaly: the values as they are (after any change of units and masks).",
    "zonal": "Take away the zonal mean: at each latitude, the mean around the latitude "
             "circle. Maps only.",
    "meridional": "Take away the meridional mean: at each longitude, the area-weighted mean "
                  "along the meridian. Maps only.",
    "global": "Take away the area-weighted mean of the whole field (the global mean). "
              "Maps only.",
    "time": "Take away the mean over the base period (Years from … to; every step unless "
            "set), point by point. With a time mean on Averages: that mean minus this one.",
    "monthly": "Take away a climatology over the base period (Years from … to). Without a "
               "time mean: each step minus the mean of its own month. With a time mean on "
               "Averages: the mean minus the climatology of the months chosen below, e.g. "
               "a DJF or ANN mean minus the JJA climatology.",
    "seasonal": "Take away a seasonal climatology over the base period (Years from … to): "
                "each step minus the mean of its own season (DJF, MAM, JJA or SON). With a "
                "time mean on Averages: the mean minus the climatology of the months chosen "
                "below.",
    "field": "Subtract a field read from a file: a climatology, another run, or one field "
             "for every step.",
}
ZONAL_MEAN_TIP = ("Average along longitude before drawing, for a Section or Hovmöller whose "
                  "axes don't include longitude (latitude × depth, latitude × time). Not used "
                  "on maps: for the departure from the zonal mean on a map, use Anomaly.")
SHIFT_TIP = ("Move every date of the layer's file by this many days (negative: earlier). "
             "Many models stamp a monthly mean when the month is over, so January's mean "
             "reads 1 February: −15 days puts it mid-January, and the months, seasons and "
             "climatologies follow. Every layer from this file moves with it.")
UNITS_LABEL_TIP = ("The units label shown on the colorbar and in the labels, e.g. mm/month. "
                   "It replaces the units even when × and + are left empty (and after a "
                   "Convert to); only × and + change the values themselves.")
CALC_LABEL = "Calculate"
CALC_TIP = ("Work out the averages and anomalies now, for this layer's step and level, so "
            "the Plot page shows them at once. Going to Plot without it works them out "
            "too. Big files can take a while: the bar shows it's busy.")
#: How often the elapsed time under Calculate is updated (ms).
CALC_TICK_MS = 500


#: The cards this page builds itself; a registered step on another card gets
#: one made from its fields (_step_card).
#: Pre-process › Coordinates & dimensions › In radians (core/steps/coords.py).
RADIANS = "coords_radians"
#: Steps whose card is the page's own (not made from their fields alone);
#: "coords" (radians) shares the "Coordinates & dimensions" card with "dims".
OWN_CARDS = ("calendar", "units", "mask", "averages", "anomaly", "dims", "coords")


def _unit_name(key: str) -> str:
    return UNIT_NAMES.get(key, U.label(key))


MONTH_TIPS = ("January", "February", "March", "April", "May", "June", "July", "August",
              "September", "October", "November", "December")


class MonthPicker(QWidget):
    """Season buttons (DJF, MAM, JJA, SON, ANN: each sets the months after
    it, and stays lit while the months are exactly its own) and a button per
    month. `changed(months)` when the user changes them."""

    changed = Signal(list)

    def __init__(self, season_tips: Optional[dict] = None, parent=None,
                 spaced: bool = False):
        super().__init__(parent)
        ml = QHBoxLayout(self)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        tips = {"DJF": "December, January, February", "MAM": "March, April, May",
                "JJA": "June, July, August", "SON": "September, October, November",
                "ANN": "Every month"}
        tips.update(season_tips or {})
        self._quiet = False
        self.season_btns = {}
        for i, season in enumerate(P.SEASONS):
            b = QPushButton(season)
            b.setObjectName("Segment")
            b.setProperty("pos", "single" if spaced else "first" if i == 0 else
                          ("last" if i == len(P.SEASONS) - 1 else "mid"))
            b.setCheckable(True)
            b.setFixedHeight(30)
            b.setMinimumWidth(48)
            fit_segment_button(b)
            b.setToolTip(tips.get(season, season))
            b.clicked.connect(lambda _c=False, ss=season: self.set_months(P.SEASONS[ss], True))
            ml.addWidget(b)
            self.season_btns[season] = b
        ml.addSpacing(18)
        months_label = QLabel("months:")
        months_label.setObjectName("Muted")
        ml.addWidget(months_label)
        ml.addSpacing(4)
        self.month_btns = []
        for m, name in enumerate("JFMAMJJASOND", start=1):
            b = QPushButton(name)
            b.setObjectName("Segment")
            b.setProperty("pos", "single" if spaced else
                          "first" if m == 1 else ("last" if m == 12 else "mid"))
            b.setCheckable(True)
            b.setFixedHeight(30)
            b.setMinimumWidth(32)
            fit_segment_button(b)
            b.setToolTip(MONTH_TIPS[m - 1])
            b.toggled.connect(lambda _on: self._on_toggle())
            ml.addWidget(b)
            self.month_btns.append(b)
        ml.addStretch()

    def months(self) -> List[int]:
        return [m for m, b in enumerate(self.month_btns, start=1) if b.isChecked()]

    def set_months(self, months, notify: bool = False):
        self._quiet = True
        try:
            for m, b in enumerate(self.month_btns, start=1):
                b.blockSignals(True)
                b.setChecked(m in {int(x) for x in months})
                b.blockSignals(False)
        finally:
            self._quiet = False
        self._light()
        if notify:
            self.changed.emit(self.months())

    def _on_toggle(self):
        self._light()
        if not self._quiet:
            self.changed.emit(self.months())

    def _light(self):
        chosen = set(self.months())
        for season, b in self.season_btns.items():
            b.blockSignals(True)
            b.setChecked(set(P.SEASONS[season]) == chosen)
            b.blockSignals(False)


class RowsChoice(QWidget):
    """Choices in labelled rows (`rows`: (label, keys) each; `choices`: key ->
    text; `tips`: key -> tooltip), one chosen among them all: the Averages
    and Anomaly cards (none; in time; in space ...). Other widgets can be put
    in rows of their own between or after them (add_row). Has a
    SegmentedControl's API (changed, value, set_value, set_option_enabled,
    option_tip)."""

    changed = Signal(str)

    def __init__(self, rows, choices, tips=None, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        self.grid = grid
        self.rows = []
        self._buttons = {}
        self._next = 0
        #: Each row's label (QLabel), by row.
        self.labels = {}
        tips = tips or {}
        for label, keys in rows:
            seg = SegmentedControl({k: choices[k] for k in keys},
                                   tips={k: tips[k] for k in keys if k in tips},
                                   spacing=OPTION_GAP)
            seg.changed.connect(lambda key, sg=seg: self._picked(sg, key))
            self.add_row(label, seg)
            self.rows.append(seg)
            self._buttons.update(seg._buttons)
        self.set_value(next(iter(rows))[1][0] if rows else "")

    def add_row(self, label: str, widget) -> int:
        """`widget` in the next row, under `label` (muted; none for "")."""
        r = self._next
        if label:
            name = QLabel(label)
            name.setObjectName("Muted")
            self.grid.addWidget(name, r, 0, Qt.AlignVCenter)
            self.labels[r] = name
        self.grid.addWidget(widget, r, 1)
        self._next += 1
        return r

    @staticmethod
    def _clear(seg) -> None:
        """No choice showing in `seg` (an exclusive group can't uncheck its last)."""
        group = getattr(seg, "_group", None)
        if group is not None:
            group.setExclusive(False)
        for b in seg._buttons.values():
            b.setChecked(False)
        if group is not None:
            group.setExclusive(True)

    def _seg_of(self, key: str):
        return next((sg for sg in self.rows if key in sg._buttons), None)

    def _picked(self, seg, key: str) -> None:
        for other in self.rows:
            if other is not seg:
                self._clear(other)
        self.changed.emit(key)

    def value(self) -> str:
        for seg in self.rows:
            v = seg.value()
            if v:
                return v
        return "none"

    def set_value(self, key: str) -> None:
        if not self.rows:
            return
        seg = self._seg_of(key) or self.rows[0]
        for other in self.rows:
            if other is not seg:
                self._clear(other)
        seg.set_value(key if key in seg._buttons else next(iter(seg._buttons)))



    def set_option_enabled(self, key: str, enabled: bool, tip: str = "") -> None:
        seg = self._seg_of(key)
        if seg is not None:
            seg.set_option_enabled(key, enabled, tip)

    def option_tip(self, key: str) -> str:
        seg = self._seg_of(key)
        return seg.option_tip(key) if seg is not None else ""


class AnomalyChoice(RowsChoice):
    """The Anomaly card's choices in rows (ANOMALY_ROWS: none; in time; in
    space; from a file)."""

    def __init__(self, parent=None):
        super().__init__(ANOMALY_ROWS, ANOMALY_CHOICES, ANOMALY_TIPS, parent)


class FileCombo(QComboBox):
    """The files a mask can come from, as a dropdown: this layer's own first
    (its data ""), then every other file open in Plot Studio, by name (the
    path in the tooltip). With a QLineEdit's text() / setText(path) and
    editingFinished, so the page reads it as it read the File box."""

    editingFinished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._own = ""
        self.currentIndexChanged.connect(lambda _i: self._changed())
        self._quiet = False

    def _changed(self) -> None:
        i = self.currentIndex()
        if 0 <= i < self.count():
            self.setToolTip(self.itemData(i) or self._own or "This layer's file")
        if not self._quiet:
            self.editingFinished.emit()

    def set_files(self, files: List[str], own: str, current: str = "") -> None:
        """List `files` (this layer's `own` first) and show `current` ("" own)."""
        self._quiet = True
        try:
            self._own = own
            self.clear()
            own_key = dm.normalize_path(own) if own else ""
            self.addItem(f"This layer's file ({os.path.basename(own) or 'none yet'})", "")
            for f in files:
                if f and dm.normalize_path(f) != own_key:
                    self.addItem(os.path.basename(f) or f, f)
            self.setText(current)
        finally:
            self._quiet = False

    def text(self) -> str:
        data = self.currentData()
        return data if isinstance(data, str) else ""

    def setText(self, path: str) -> None:            # noqa: N802 - QLineEdit's name
        quiet, self._quiet = self._quiet, True
        try:
            key = dm.normalize_path(path) if path else ""
            if not key or (self._own and key == dm.normalize_path(self._own)):
                self.setCurrentIndex(0)
                return
            for i in range(self.count()):
                d = self.itemData(i)
                if d and dm.normalize_path(d) == key:
                    self.setCurrentIndex(i)
                    return
            self.addItem(os.path.basename(path) or path, path)
            self.setCurrentIndex(self.count() - 1)
        finally:
            self._quiet = quiet


def _rows_html(rows) -> str:
    """(label, text) rows as a two-column table for an InfoPanel; a row with no
    label is a heading across both columns (its text is HTML already)."""
    out = []
    for label, text in rows:
        if not label:
            out.append(f"<tr><td colspan='2' style='padding-top:4px'>{text}</td></tr>")
        else:
            out.append(f"<tr><td style='padding-right:12px; white-space:nowrap'>"
                       f"{html.escape(label)}</td><td>{html.escape(str(text))}</td></tr>")
    return "<table cellspacing='0' cellpadding='1'>" + "".join(out) + "</table>"
