"""Climate Analysis reads each file's own calendar: month lengths and days of
the year for noleap and 360-day model data, and the weighted means built on them."""
import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("cftime")

from esdtools.tools.analysis.compute import fields as F       # noqa: E402
from esdtools.tools.analysis.compute import timeseries as TS  # noqa: E402


def _monthly(calendar, start="0401-01-15", years=2):
    return xr.date_range(start, periods=12 * years, freq="MS", calendar=calendar,
                         use_cftime=True).values


def test_month_lengths_follow_the_calendar():
    noleap = F.calendar_of(_monthly("noleap", "0404-01-01"))
    assert noleap.days_of(404, 2) == 28                  # (404 would be a leap year)
    assert noleap.doy[2] == 60                           # 1 March: day 60 in a 365-day year
    d360 = F.calendar_of(_monthly("360_day", "0001-01-01"))
    assert set(d360.month_lengths) == {30} and d360.doy[11] == 331
    std = F.calendar_of(_monthly("standard", "2000-01-01"))
    assert std.days_of(2000, 2) == 29 and std.days_of(2001, 2) == 28


def test_annual_mean_weights_months_by_their_length():
    times = _monthly("noleap", "0404-01-01", years=1)
    series = np.arange(12.0)
    vals, labels, _dates = TS.resample(series, F.calendar_of(times),
                                       TS.SeriesOptions(resample="annual"))
    days = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
    assert labels == ["0404"] and np.isclose(vals[0], (series * days).sum() / days.sum())


def test_group_means_leave_out_missing_values_and_short_groups():
    x = np.array([[1.0], [np.nan], [3.0], [4.0]])
    groups, means, counts = F.group_means(x, ["a", "a", "a", "b"], [1, 1, 3, 1], need=2)
    assert groups == ["a"] and counts == [3] and np.isclose(means[0, 0], 2.5)
