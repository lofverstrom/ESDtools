"""
line_extras.py

What a line plot can carry besides its lines (render/section_render.py
draws them; the Figure tab and a line layer's Trend card set them). No Qt.

* Shaded periods and marked dates, typed one per line on the Figure tab:

      1991-2020 Reference period
      1940 to 1945  War years
      1991-06-15  Pinatubo
      1982-04 El Chichón

  A time axis takes a year (1991), a year and month (1991-06) or a day
  (1991-06-15), and a decimal year (1991.46); another axis, its numbers. A
  period's end counts whole (1991-2020 shades through the end of 2020);
  the words after the dates are its label (none: no label). A line that
  can't be read is said, and left out.

* A trend: the straight line that fits a layer's values best (least
  squares, the missing ones left out), over all of it or from one date to
  another; its slope per decade on a time axis ("+0.19 °C per decade").

Times here are decimal years, as the time axis of a line plot has them
(core/time_axis.decimal_years: the year and the share of it gone).
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

#: Between two dates of a period: "-" between two plain years, a dash with
#: spaces (or none: 1991–2020), or "to".
_RANGE = re.compile(r"^\s*(?P<a>\S+?)\s*(?:(?<=\d)[–—](?=\d)|\s[-–—]\s|\s+to\s+|(?<=\d{4})-(?=\d{4}\b))"
                    r"\s*(?P<b>\S+)\s*(?P<label>.*)$", re.IGNORECASE)
_DATE = re.compile(r"^(?P<y>-?\d{1,5})(?:-(?P<m>\d{1,2})(?:-(?P<d>\d{1,2}))?)?$")


def _day_of_year(y: int, m: int, d: int) -> Tuple[int, int]:
    """(day of the year, 0-based; days in the year) in the Gregorian calendar
    (a year datetime can't hold: 365 days, by months of the common year)."""
    try:
        start = _dt.date(y, 1, 1)
        day = (_dt.date(y, m, d) - start).days
        length = (_dt.date(y + 1, 1, 1) - start).days if y < 9999 else 365
        return day, length
    except ValueError:
        months = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        return sum(months[:max(0, m - 1)]) + d - 1, 365


def _month_days(y: int, m: int) -> int:
    try:
        nxt = _dt.date(y + (m == 12), m % 12 + 1, 1)
        return (nxt - _dt.date(y, m, 1)).days
    except ValueError:
        return [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]


#: Calendars read as the usual one (Python's dates).
_STANDARD = ("", "standard", "gregorian", "proleptic_gregorian")


def axis_time(axis):
    """What `time` is for an axis (render/section_render's x axis): its
    calendar ("standard", "noleap", "360_day" ...) for a time axis, else False."""
    if axis is None or not getattr(axis, "is_time", False):
        return False
    return str(getattr(axis, "calendar", "") or "standard")


def _in_calendar(y: int, mo: int, dd: Optional[int], end: bool, calendar: str
                 ) -> Optional[float]:
    """A date of a model calendar (noleap, 360_day ...) as a decimal year, as
    the axis has its own dates. Borrowed: cftime's dates and xarray's
    .dt.decimal_year (core/time_axis.decimal_years)."""
    import cftime
    from esdtools.core.time_axis import decimal_years
    try:
        if dd is None:                                 # a month: its first day, or the next's
            date = cftime.datetime(y + (end and mo == 12), (mo % 12) + 1 if end else mo, 1,
                                   calendar=calendar)
        else:
            date = cftime.datetime(y, mo, dd, calendar=calendar)
            if end:
                date = date + _dt.timedelta(days=1)
    except ValueError:                                 # (no such day in that calendar)
        return None
    out = decimal_years(np.array([date], dtype=object))
    return None if out is None else float(out[0])


def when(text: str, time=True, end: bool = False) -> Optional[float]:
    """A typed date (or number) as the axis has it; None if it can't be read.
    `time`: False for an axis of numbers, True or the axis's calendar for a
    time axis (axis_time). `end`: the end of that year, month or day (a
    period's end)."""
    text = str(text or "").strip()
    if not text:
        return None
    if time:
        m = _DATE.match(text)
        cal = time if isinstance(time, str) and time not in _STANDARD else ""
        if m and cal and m.group("m") is not None:
            mo = int(m.group("m"))
            dd = None if m.group("d") is None else int(m.group("d"))
            if not 1 <= mo <= 12:
                return None
            try:
                return _in_calendar(int(m.group("y")), mo, dd, end, cal)
            except ImportError:                        # no cftime: the usual calendar
                pass
        if m:
            y = int(m.group("y"))
            if m.group("m") is None:
                return float(y + (1 if end else 0))
            mo = int(m.group("m"))
            if not 1 <= mo <= 12:
                return None
            if m.group("d") is None:
                day, length = _day_of_year(y, mo, 1)
                return y + (day + (_month_days(y, mo) if end else 0)) / length
            dd = int(m.group("d"))
            if not 1 <= dd <= _month_days(y, mo):
                return None
            day, length = _day_of_year(y, mo, dd)
            return y + (day + (1 if end else 0)) / length
    try:
        return float(text.replace("−", "-"))
    except ValueError:
        return None


@dataclass
class Period:
    start: float
    stop: float
    label: str = ""


@dataclass
class Mark:
    at: float
    label: str = ""


def _lines(text: str) -> List[str]:
    return [ln.strip() for ln in str(text or "").replace(";", "\n").splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def periods(text: str, time: bool = True) -> Tuple[List[Period], List[str]]:
    """The shaded periods typed (one per line) and what couldn't be read."""
    out, bad = [], []
    for ln in _lines(text):
        m = _RANGE.match(ln)
        a = when(m.group("a"), time) if m else None
        b = when(m.group("b"), time) if m else None
        if a is None or b is None:
            bad.append(f"“{ln}”: two dates (or numbers) first, as 1991-2020 or "
                       "1991-06 to 1993-12")
            continue
        first, last = (m.group("a"), m.group("b")) if a <= b else (m.group("b"), m.group("a"))
        out.append(Period(when(first, time), when(last, time, end=True),
                          m.group("label").strip()))
    return out, bad


def marks(text: str, time: bool = True) -> Tuple[List[Mark], List[str]]:
    """The marked dates typed (one per line) and what couldn't be read."""
    out, bad = [], []
    for ln in _lines(text):
        first, _sp, rest = ln.partition(" ")
        at = when(first, time)
        if at is None:
            bad.append(f"“{ln}”: a date (or number) first, as 1991-06-15 Pinatubo")
            continue
        out.append(Mark(at, rest.strip()))
    return out, bad


# ---------------------------------------------------------------------------
# A trend
# ---------------------------------------------------------------------------
@dataclass
class Trend:
    slope: float                     # per unit of x (per year on a time axis)
    intercept: float
    start: float                     # the x it is fitted from and to
    stop: float
    n: int                           # values used

    def at(self, x):
        return self.intercept + self.slope * np.asarray(x, float)


def fit(x: Sequence[float], y: Sequence[float], start: Optional[float] = None,
        stop: Optional[float] = None) -> Optional[Trend]:
    """The least-squares straight line through the finite (x, y) between
    start and stop (None: from the first, to the last); None with under 3
    values. Borrowed: numpy.polyfit (deg=1),
    https://numpy.org/doc/stable/reference/generated/numpy.polyfit.html."""
    x = np.asarray(x, float).ravel()
    y = np.asarray(y, float).ravel()
    if x.size != y.size:
        return None
    keep = np.isfinite(x) & np.isfinite(y)
    if start is not None:
        keep &= x >= start
    if stop is not None:
        keep &= x <= stop
    if keep.sum() < 3 or np.ptp(x[keep]) == 0:
        return None
    slope, intercept = np.polyfit(x[keep], y[keep], 1)
    return Trend(float(slope), float(intercept), float(x[keep].min()), float(x[keep].max()),
                 int(keep.sum()))


def _nice(v: float) -> str:
    a = abs(v)
    digits = 2 if a >= 0.1 or a == 0 else max(2, int(-np.floor(np.log10(a))) + 1)
    s = f"{v:+.{digits}f}"
    return s.replace("-", "−")


def words(t: Optional[Trend], units: str = "", time: bool = True) -> str:
    """The slope said: "+0.19 °C per decade" (a time axis), else per unit."""
    if t is None:
        return ""
    unit = f" {units}" if units else ""
    if time:
        span = t.stop - t.start
        per, scale = ("per century", 100.0) if span >= 300 else \
            ("per decade", 10.0) if span >= 15 else ("per year", 1.0)
        return f"{_nice(t.slope * scale)}{unit} {per}"
    return f"{_nice(t.slope)}{unit} per unit along the axis"


def period_words(t: Optional[Trend], time: bool = True) -> str:
    """The span fitted: "1979–2023"."""
    if t is None:
        return ""
    if time:
        return f"{int(np.floor(t.start))}–{int(np.floor(t.stop - 1e-9))}" \
            if t.stop - t.start >= 1 else f"{t.start:.2f}–{t.stop:.2f}"
    return f"{t.start:g}–{t.stop:g}"
