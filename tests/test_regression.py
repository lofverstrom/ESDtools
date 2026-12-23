"""Climate Analysis: a field regressed on a time series (compute/regression.py)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from esdtools.tools.analysis.compute import regression as R  # noqa: E402


def _data(nt=240, seed=2):
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 2.0, nt)
    slope = np.array([[1.5, 0.0, -0.7], [0.3, 2.0, 0.0]])
    noise = rng.normal(0, 0.5, (nt, 2, 3))
    months = np.tile(np.arange(1, 13), nt // 12)
    cycle = 5 * np.cos(2 * np.pi * months / 12)[:, None, None]
    return x, slope, x[:, None, None] * slope + noise + cycle, months


def test_slopes_and_p_values():
    x, slope, y, months = _data()
    res = R.solve(y, x, R.RegressionOptions(per="unit", autocorr=False), months)
    xa = R.remove_climatology(x[:, None], months, "monthly")[:, 0]
    assert np.allclose(res.slope, slope, atol=0.05), res.slope
    assert (res.pvalue[slope != 0] < 1e-10).all()
    assert (res.pvalue[slope == 0] > 0.001).all(), res.pvalue
    # Against an ordinary least squares fit at one point.
    ya = R.remove_climatology(y.reshape(240, -1), months, "monthly")[:, 0]
    b = np.polyfit(xa, ya, 1)[0]
    assert np.isclose(res.slope[0, 0], b)
    r = np.corrcoef(xa, ya)[0, 1]
    assert np.isclose(res.corr[0, 0], r)
    # Per standard deviation: times the predictor's spread.
    per_std = R.solve(y, x, R.RegressionOptions(per="std", autocorr=False), months)
    assert np.allclose(per_std.slope, res.slope * np.std(xa, ddof=1))
    assert "significant" in per_std.summary()


def test_p_values_match_students_t():
    t = np.array([0.0, 0.7, 2.1, -3.3, 8.0])
    df = np.array([5.0, 12.0, 30.0, 8.0, 100.0])
    p = R.betainc(df / 2, 0.5, df / (df + t * t))
    from scipy import stats
    assert np.allclose(p, 2 * stats.t.sf(np.abs(t), df), atol=1e-12)
    assert np.allclose(R.t_pvalue(t, df), p, atol=1e-12)


def test_lag_missing_values_and_autocorrelation():
    x, slope, y, months = _data(seed=4)
    y_lagged = np.roll(y, 2, axis=0)            # the field follows x by 2 steps
    lead = R.solve(y_lagged, x, R.RegressionOptions(per="unit", lag=2), months)
    assert lead.steps[0] == 2 and np.allclose(lead.slope, slope, atol=0.08)
    y2 = y.copy()
    y2[:10, 0, 0] = np.nan                      # a few steps missing at one point
    y2[:, 1, 1] = np.nan                        # a point with nothing
    res = R.solve(y2, x, R.RegressionOptions(per="unit"), months)
    assert np.isfinite(res.slope[0, 0]) and np.isnan(res.slope[1, 1])
    # A slowly varying predictor: fewer effective samples, larger p-values.
    smooth = np.convolve(np.random.default_rng(1).normal(size=260), np.ones(20) / 20, "valid")[:240]
    ys = smooth[:, None] * 0.3 + np.random.default_rng(2).normal(0, 1, (240, 1))
    ys = np.convolve(ys[:, 0], np.ones(5) / 5, "same")[:, None]
    with_ac = R.solve(ys, smooth, R.RegressionOptions(anomalies="none", autocorr=True))
    without = R.solve(ys, smooth, R.RegressionOptions(anomalies="none", autocorr=False))
    assert with_ac.n_eff[0] < without.n_eff[0] and with_ac.pvalue[0] > without.pvalue[0]


def test_alignment_by_date():
    f = np.array([f"2000-{m:02d}-15" for m in range(1, 13)], dtype="datetime64[ns]")
    x = np.array([f"2000-{m:02d}-16" for m in range(3, 13)] + ["2001-01-16"],
                 dtype="datetime64[ns]")
    fi, xi, how = R.align(f, x)
    assert how == "by month" and list(fi) == list(range(2, 12)) and list(xi) == list(range(10))
    fi, xi, how = R.align(None, np.arange(5.0))
    assert how == "by position" and len(fi) == 5
    try:
        R.align(f, x[:2].astype("datetime64[ns]") + np.timedelta64(3650, "D"))
        raise AssertionError("no dates in common")
    except ValueError:
        pass


def test_problems_said():
    x, _slope, y, months = _data()
    for bad, why in ((dict(lag=500), "lag"),):
        try:
            R.solve(y, x, R.RegressionOptions(**bad), months)
            raise AssertionError(why)
        except ValueError as exc:
            assert why in str(exc)
    try:
        R.solve(y, np.ones(240), R.RegressionOptions(anomalies="none"))
        raise AssertionError("constant")
    except ValueError as exc:
        assert "doesn't vary" in str(exc)
