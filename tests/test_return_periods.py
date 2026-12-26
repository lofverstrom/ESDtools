"""Return periods at a point (core/return_periods.py): yearly maxima (or
minima) of a record, a GEV fit with its likely range, the T-year value and a
value's return period, in words for the time-series window."""
import math
import os
import sys
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from esdtools.core import return_periods as R  # noqa: E402


def _yearly(values, current=None, first=1960, units="degC"):
    n = len(values)
    return types.SimpleNamespace(
        kind="yearly", x=np.arange(first, first + n, dtype=float), values=np.asarray(values),
        anomaly=np.asarray(values) - np.mean(values), map_anomaly=False, current=current,
        dated=True, units=units, name="T")


def test_gev_recovered_and_its_range():
    from scipy.stats import genextreme
    rng = np.random.default_rng(1)
    x = genextreme.rvs(0.1, loc=30, scale=2, size=4000, random_state=rng)
    c, loc, scale, method, band = R.fit(x)
    assert abs(c - 0.1) < 0.05 and abs(loc - 30) < 0.15 and abs(scale - 2) < 0.15
    true100 = genextreme.isf(0.01, 0.1, 30, 2)
    lo, hi = band[100]
    assert lo < true100 < hi and hi - lo < 1.0, (lo, true100, hi)
    # L-moments alone: close as well (they start the fit, and do the bootstrap).
    k, loc0, s = R.lmoments_gev(x)
    assert abs(k - 0.1) < 0.05 and abs(loc0 - 30) < 0.2 and abs(s - 2) < 0.2


def test_sentence_for_a_yearly_record():
    from scipy.stats import genextreme
    rng = np.random.default_rng(2)
    vals = genextreme.rvs(0.0, loc=30, scale=2, size=60, random_state=rng)
    vals[-1] = 38.0
    f = R.fit_record(_yearly(vals, current=59))
    assert f is not None and f.side == "max" and len(f.maxima) == 60
    L100 = f.level(100)
    assert 35 < L100 < 45, L100
    assert abs(f.period(L100) - 100) < 1e-6
    assert f.level(2) < f.level(10) < f.level(100)
    text = f.sentence()
    assert text.startswith("A once-in-100-years high here is "), text
    assert "°C" in text and "likely" in text and "from the 60 yearly values" in text, text
    assert "2019's value (38 °C) comes about once every" in text, text
    # The empirical return periods: the largest of n at n + 1 years.
    T, v = f.empirical()
    assert T[0] == 61 and v[0] == max(vals)


def test_lowest_of_each_year_from_monthly_steps():
    rng = np.random.default_rng(3)
    years = 40
    x = np.repeat(np.arange(1980, 1980 + years), 12) + (np.tile(np.arange(12), years) + 0.5) / 12
    vals = 10 + 8 * np.cos(2 * np.pi * (x % 1)) + rng.normal(0, 1, x.size)
    s = types.SimpleNamespace(kind="steps", x=x, values=vals, anomaly=vals * 0,
                              map_anomaly=False, current=12 * 39 + 6, dated=True,
                              units="degC", name="T")
    years_, mins, cy, cv, words = R.yearly_blocks(s, "min")
    assert len(mins) == years and cy == 2019 and words == "lowest step of each year"
    assert cv == min(vals[-12:])
    f = R.fit_record(s, "min")
    assert f.level(100) < f.level(10) < f.level(2), "lower for rarer"
    assert f.period(f.level(50)) == min(f.period(f.level(50)), 51)
    assert "low here" in f.sentence() and "lowest step of each of 40 years" in f.sentence()
    # A short year at the end isn't a year's extreme.
    s.x, s.values, s.anomaly = x[:-6], vals[:-6], vals[:-6] * 0
    s.current = None
    assert len(R.yearly_blocks(s, "min")[1]) == years - 1


def test_too_short_or_no_record():
    s = _yearly(np.arange(10.0))
    assert R.fit_record(s) is None and "at least 15 years" in R.why_not(s)
    s.kind = "mean"
    assert "time mean" in R.why_not(s)
    assert R._often(1.2) == "is reached in most years"
    assert R._often(math.inf).startswith("would come less than once in 1000")
    assert R._often(143.0) == "comes about once every 140 years"


def test_a_point_with_no_values_is_quiet():
    """A point over land in an ocean file (every year missing): no fit, and no
    "Degrees of freedom <= 0" warning from numpy."""
    import warnings
    s = _yearly(np.full(40, np.nan))
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        assert R.fit_record(s, "max") is None and R.fit_record(s, "min") is None
