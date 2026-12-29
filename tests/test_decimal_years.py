"""Times as decimal years, in the dates' own calendar (xarray's .dt.decimal_year),
the same in Plot Studio's line plots and Climate Analysis's trends."""
import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("cftime")

from esdtools.core import data_model as dm                    # noqa: E402
from esdtools.tools.analysis.compute import fields as F       # noqa: E402


def test_leap_year_and_model_calendars():
    t = np.array(["2000-07-02T12:00", "2001-01-01"], dtype="datetime64[ns]")
    assert np.allclose(dm.decimal_years(t), [2000 + 183.5 / 366, 2001.0])
    d360 = xr.date_range("0401-01-01", periods=2, freq="6MS", calendar="360_day",
                         use_cftime=True).values
    assert np.allclose(dm.decimal_years(d360), [401.0, 401.5])     # July 1: half of 360 days
    noleap = xr.date_range("0404-03-01", periods=1, calendar="noleap", use_cftime=True).values
    assert np.allclose(dm.decimal_years(noleap), 404 + 59 / 365)    # no 29 February
    assert dm.decimal_years(np.arange(3.0)) is None


def test_both_apps_agree():
    t = xr.date_range("0401-01-15", periods=24, freq="MS", calendar="noleap",
                      use_cftime=True).values
    assert np.allclose(F.calendar_of(t).decimal_years, dm.decimal_years(t))
