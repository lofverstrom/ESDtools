"""Climate Analysis: time series (resampling, running means) and trends."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import fields as F  # noqa: E402
from esdtools.tools.analysis.compute import timeseries as TS  # noqa: E402


def cal(n_years=3, start=2000):
    years = np.repeat(np.arange(start, start + n_years), 12)
    months = np.tile(np.arange(1, 13), n_years)
    return F.calendar_of(np.array([f"{y}-{m:02d}-15" for y, m in
                                   zip(years, months, strict=True)], dtype="datetime64[ns]"))


def test_running_mean():
    x = np.arange(10.0)
    r = TS.running_mean(x, 3)
    assert np.isnan(r[0]) and np.isnan(r[-1]) and np.allclose(r[1:-1], x[1:-1])
    x[4] = np.nan
    assert np.isnan(TS.running_mean(x, 3)[4]) and np.isnan(TS.running_mean(x, 3)[5])
    assert np.allclose(TS.running_mean(np.arange(5.0), 1), np.arange(5.0))


def test_resample_monthly_seasons_years():
    c = cal()
    s = (10.0 * (c.years - 2000) + c.months).astype(float)
    v, labels, dates = TS.resample(s, c, TS.SeriesOptions(resample="monthly"))
    assert v.size == 36 and labels[0] == "2000-01" and dates[0] == "2000-01-15"
    v, labels, _d = TS.resample(s, c, TS.SeriesOptions(resample="annual"))
    assert labels == ["2000", "2001", "2002"] and np.allclose(np.diff(v), 10.0, atol=0.05)
    v, labels, _d = TS.resample(s, c, TS.SeriesOptions(resample="seasonal"))
    # DJF by its December's year (as xarray): Dec 2000 - Feb 2001 is "2000 DJF".
    assert labels[0] == "2000 MAM" and "2000 DJF" in labels and "2002 DJF" not in labels
    i = labels.index("2000 DJF")
    assert _d[i] == "2001-01-15"
    w = np.array([31, 31, 28.0])
    assert np.isclose(v[i], (w * [12, 11, 12]).sum() / w.sum())
    v, labels, _d = TS.resample(s, c, TS.SeriesOptions(resample="seasonal", season="JJA"))
    assert labels == ["2000 JJA", "2001 JJA", "2002 JJA"]
    v, labels, _d = TS.resample(s, c, TS.SeriesOptions(resample="native", season="DJF"))
    assert v.size == 9
    with pytest.raises(ValueError):
        TS.resample(s, None, TS.SeriesOptions(resample="annual"))


def test_trends_three_ways():
    rng = np.random.default_rng(0)
    t = 2000 + np.arange(240) / 12.0
    y = np.column_stack([0.3 * (t - 2000) + rng.normal(0, 0.5, t.size),
                         rng.normal(0, 0.5, t.size)])
    for method in ("ols", "theilsen"):
        r = TS.solve(y, t, TS.TrendOptions(method=method, per="decade"))
        assert abs(r.trend[0] - 3.0) < 0.3, (method, r.trend)
        assert r.pvalue[0] < 1e-6 and r.pvalue[1] > 0.01
    # An outlier moves least squares more than Theil–Sen.
    yo = y.copy()
    yo[-5:, 0] += 50
    ols = TS.solve(yo, t, TS.TrendOptions(method="ols")).trend[0]
    sen = TS.solve(yo, t, TS.TrendOptions(method="theilsen")).trend[0]
    assert abs(sen - 3.0) < abs(ols - 3.0)
    # Autocorrelated noise: fewer independent steps, larger p.
    red = np.cumsum(rng.normal(0, 0.3, t.size))
    yr = (0.05 * (t - 2000) + red)[:, None]
    a = TS.solve(yr, t, TS.TrendOptions(autocorr=False)).pvalue[0]
    b = TS.solve(yr, t, TS.TrendOptions(autocorr=True)).pvalue[0]
    assert b > a
    # A polynomial: its mean rate; detrending takes the curve away.
    q = (0.02 * (t - 2000) ** 2)[:, None]
    r = TS.solve(q, t, TS.TrendOptions(method="poly", degree=2, per="year"))
    assert np.isclose(r.trend[0], (q[-1, 0] - q[0, 0]) / (t[-1] - t[0]), rtol=1e-6)
    assert np.allclose(q - r.fitted, 0, atol=1e-8) and r.pvalue[0] < 1e-10
    # Missing values: left out point by point.
    y2 = y.copy()
    y2[:30, 0] = np.nan
    assert abs(TS.solve(y2, t, TS.TrendOptions()).trend[0] - 3.0) < 0.4
