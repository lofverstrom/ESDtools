"""Each step's date as xarray's .dt accessor gives it (core/step_dates.py):
months, years, seasons, days in the month, season years; for numpy dates and
cftime-like ones; the time-series windows' climatologies by groupby give
what the per-month loop gave."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as SL  # noqa: E402


class _NoLeap:
    """A cftime-like date of a 365-day calendar."""
    DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

    def __init__(self, year, month):
        self.year, self.month = year, month
        self.daysinmonth = self.DAYS[month - 1]


def test_numpy_dates():
    from esdtools.core import step_dates as SD

    @SL.with_xr
    def go():
        store = SL._Store(SL._years3())
        info, var = store.info, store.info.variables["tas"]
        d = SD.step_dates(info, var)
        assert d.n == 36 and d.months[:13].tolist() == list(range(1, 13)) + [1]
        assert d.years[[0, 12, 35]].tolist() == [2000, 2001, 2002]
        assert d.seasons[[0, 2, 5, 8, 11]].tolist() == ["DJF", "MAM", "JJA", "SON", "DJF"]
        assert d.days[1] == 29 and d.days[13] == 28, "2000 is a leap year"
        # December 2000 and January, February 2001 are the winter of 2000.
        sy = d.season_years([12, 1, 2])
        assert sy[[11, 12, 13, 23]].tolist() == [2000, 2000, 2000, 2001]
        assert d.season_years([6, 7, 8]) is d.years
        assert SD.step_dates(info, var) is d, "remembered"
    go()


def test_cftime_like_and_not_dates():
    from esdtools.core import step_dates as SD
    from esdtools.core import slicing
    d = SD._of_objects([_NoLeap(2001, m) for m in (1, 2, 12)])
    assert d.months.tolist() == [1, 2, 12] and d.days.tolist() == [31, 28, 31]
    assert d.seasons.tolist() == ["DJF", "DJF", "DJF"]
    assert SD._of_objects(np.arange(5.0)) is None
    assert slicing._months(None) is None
    assert slicing._months(np.array(["2001-03-01"], dtype="datetime64[ns]")).tolist() == [3]


def test_groupby_climatology_as_the_loop():
    """The series' climatology (point_series._group_stats, by xarray's
    groupby) against the mean and spread of each month worked out one at a
    time (as before): weighted by days, missing values, seasons."""
    from esdtools.core import point_series as PS
    from esdtools.core import step_dates as SD

    @SL.with_xr
    def go():
        store = SL._Store(SL._years3())
        info, var = store.info, store.info.variables["tas"]
        dates = SD.step_dates(info, var)
        rng = np.random.default_rng(1)
        r = rng.normal(10, 3, 36)
        r[[4, 16]] = np.nan
        base = range(0, 36)
        for keys in (dates.months, dates.seasons):
            for how in ("length", "equal"):
                means, stds = PS._group_stats(info, var, r, keys, base, how)
                for g in set(keys.tolist()):
                    idx = [i for i in base if keys[i] == g]
                    assert np.isclose(means[g], PS._wmean(info, var, r, idx, how)), (g, how)
                    assert np.isclose(stds[g], PS._std(r[idx]), equal_nan=True), g
    go()
