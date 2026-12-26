"""
step_dates.py

What each time step is, as a calendar date: its month, year, meteorological
season (DJF, MAM, JJA, SON) and the days in its month. Taken from xarray's
own .dt accessor on the file's time coordinate, so every calendar a file
can have (standard, noleap, 360_day ... through cftime) is read the same
way, and the app and its exported scripts (export/time_code.py, which says
the same things as times.dt.month, times.dt.season ...) agree by
construction. No Qt.

    d = step_dates(info, var)      # None: the times aren't dates
    d.months, d.years, d.seasons, d.days
    d.season_years([12, 1, 2])     # DJF 1990/91 belongs to 1990

xarray's time accessors:
https://docs.xarray.dev/en/stable/user-guide/time-series.html#datetime-components
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py): not at startup

#: The meteorological season of each month, as xarray's .dt.season names them.
SEASON_OF = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM",
             6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}


@dataclass(frozen=True)
class StepDates:
    months: np.ndarray                 # 1-12
    years: np.ndarray                  # the calendar year
    seasons: np.ndarray                # "DJF", "MAM", "JJA", "SON"
    days: Optional[np.ndarray]         # days in the step's month (None: unknown)

    @property
    def n(self) -> int:
        return int(self.months.size)

    def season_years(self, months: Sequence[int]) -> np.ndarray:
        """Each step's year for a set of months: the calendar year, or, for a
        set across New Year (DJF, NDJFM), the year its first month falls in
        (the year of December for DJF 1990/91)."""
        from esdtools.core.slicing import season_order, wraps
        if not wraps(months):
            return self.years
        first = season_order(months)[0]
        return self.years - (self.months < first)


_CACHE: Dict[tuple, Optional[StepDates]] = {}


def step_dates(info, var) -> Optional[StepDates]:
    """The dates of `var`'s time steps (None: no time axis, or its times
    aren't dates). Remembered per file and time axis."""
    dim = getattr(var, "time_dim", None)
    if not dim:
        return None
    n = var.size_of(dim)
    key = (id(info.dataset), getattr(info, "path", ""), dim, n)
    if key not in _CACHE:
        if len(_CACHE) > 64:
            _CACHE.clear()
        got = of_times(info.dataset[dim]) if dim in info.dataset.variables else None
        _CACHE[key] = got if got is not None and got.n == n else None
    return _CACHE[key]


def of_times(times) -> Optional[StepDates]:
    """The dates of a time coordinate (an xarray DataArray), by its .dt
    accessor; None when its values aren't dates."""
    try:
        dt = times.dt
        months = np.asarray(dt.month.values, dtype=int).ravel()
        years = np.asarray(dt.year.values, dtype=int).ravel()
    except (AttributeError, TypeError, ValueError):
        return _of_objects(getattr(times, "values", times))
    try:
        seasons = np.asarray(dt.season.values).astype(str).ravel()
    except (AttributeError, TypeError, ValueError):
        seasons = np.array([SEASON_OF[int(m)] for m in months])
    try:
        days = np.asarray(dt.days_in_month.values, dtype=float).ravel()
    except (AttributeError, TypeError, ValueError):
        days = None
    return StepDates(months, years, seasons, days)


def of_values(values) -> Optional[StepDates]:
    """The dates of bare time values (an analysis tool's): through an
    xarray coordinate when xarray is there, as the files' are."""
    try:
        import xarray as xr
        arr = np.asarray(values)
        return of_times(xr.DataArray(arr, dims=("time",), name="time"))
    except ImportError:
        return _of_objects(values)


def _of_objects(values) -> Optional[StepDates]:
    """Dates as objects with .year and .month (what .dt doesn't take)."""
    try:
        arr = np.asarray(values).ravel()
        if np.issubdtype(arr.dtype, np.datetime64):
            months = arr.astype("datetime64[M]").astype(int) % 12 + 1
            years = arr.astype("datetime64[Y]").astype(int) + 1970
        else:
            months = np.array([int(v.month) for v in arr])
            years = np.array([int(v.year) for v in arr])
    except (AttributeError, TypeError, ValueError):
        return None
    days = None
    try:
        days = np.array([float(v.daysinmonth) for v in arr])
    except (AttributeError, TypeError, ValueError):
        pass
    return StepDates(months, years, np.array([SEASON_OF[int(m)] for m in months]), days)
