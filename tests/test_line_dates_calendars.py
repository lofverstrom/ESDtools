"""Dates typed for a line plot (shaded periods, marked dates, a trend's span)
are read in the time axis's own calendar."""
import numpy as np
import pytest

from esdtools.core import line_extras as LE

xr = pytest.importorskip("xarray")
pytest.importorskip("cftime")


def test_a_360_day_axis_reads_its_own_dates():
    t = xr.date_range("0001-01-01", periods=12, freq="MS", calendar="360_day",
                      use_cftime=True).values
    from esdtools.core.time_axis import decimal_years
    axis = decimal_years(t)
    assert np.isclose(LE.when("0001-07", "360_day"), axis[6])          # 1 July: 1.5
    assert np.isclose(LE.when("0001-02-30", "360_day"), 1 + 59 / 360)  # a day only 360-day has
    assert LE.when("0001-02-30", "standard") is None
    assert np.isclose(LE.when("0001-12", "360_day", end=True), 2.0)    # through December
    assert np.isclose(LE.when("0001-06-30", "360_day", end=True), 1.5)


def test_the_standard_calendar_and_numbers_as_before():
    assert np.isclose(LE.when("2000-07-01", "standard"), 2000 + 182 / 366)
    assert LE.when("1991", "noleap") == 1991.0 and LE.when("1991", "noleap", end=True) == 1992
    assert LE.when("12.5", False) == 12.5
    spans, bad = LE.periods("0001-01-01 to 0001-02-30 Spin-up", "360_day")
    assert not bad and np.isclose(spans[0].stop, 1 + 60 / 360) and spans[0].label == "Spin-up"
