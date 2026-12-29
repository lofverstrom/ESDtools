"""Climate Analysis, Mean state & variability: climatologies, anomalies,
statistics and bootstrapping (numpy cores)."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import bootstrap as B  # noqa: E402
from esdtools.tools.analysis.compute import fields as F  # noqa: E402
from esdtools.tools.analysis.compute import meanstate as M  # noqa: E402


def cal_of(n_years=3, start=2000):
    years = np.repeat(np.arange(start, start + n_years), 12)
    months = np.tile(np.arange(1, 13), n_years)
    return F.calendar_of(np.array([f"{y}-{m:02d}-15" for y, m in
                                   zip(years, months, strict=True)], dtype="datetime64[ns]"))


def years3():
    cal = cal_of()
    lat = np.array([-45.0, 45.0])
    vals = (10.0 * (cal.years - 2000) + cal.months)[:, None, None] + lat[None, :, None] \
        + np.zeros((1, 1, 3))
    sp = F.Space(["lat", "lon"], (2, 3), lat=np.repeat(lat[:, None], 3, 1),
                 lon=np.repeat(np.array([[0.0, 90.0, 180.0]]), 2, 0))
    return vals, cal, sp


def test_reduce_weighted_and_plain():
    x = np.array([[1.0, 2.0], [3.0, np.nan], [5.0, 6.0]])
    assert np.allclose(F.reduce(x, "mean"), [3.0, 4.0])
    assert np.allclose(F.reduce(x, "count"), [3, 2])
    assert np.allclose(F.reduce(x, "std"), [2.0, np.sqrt(8.0)])
    assert np.isnan(F.reduce(x, "mean", skipna=False)[1])
    assert np.allclose(F.reduce(x, "median"), [3.0, 4.0])
    assert np.allclose(F.reduce(x, "range"), [4.0, 4.0])
    w = np.array([1.0, 1.0, 2.0])
    assert np.allclose(F.reduce(x[:, :1], "mean", w), [3.5])
    assert np.isclose(F.reduce(np.arange(10.0)[:, None], "percentile", q=50)[0], 4.5)
    # The mode: the fullest bin's middle.
    v = np.r_[np.full(20, 3.0), np.linspace(0, 10, 11)][:, None]
    assert abs(F.reduce(v, "mode", bins=10)[0] - 3.5) < 0.6
    s = F.reduce(np.r_[np.zeros(9), 10.0][:, None], "skew")
    assert s[0] > 2


def test_climatology_months_seasons_years():
    vals, cal, _sp = years3()
    clim, labels, dim, counts, _n = M.climatology(vals, cal, M.ClimatologyOptions())
    assert dim == "month" and labels[0] == "Jan" and counts == [3] * 12
    assert np.allclose(clim[:, 0, 0], 10 + np.arange(1, 13) - 45)
    # Seasons: DJF takes the December before; complete ones only (2001, 2002).
    o = M.ClimatologyOptions(period="seasonal", weights=False)
    clim, labels, dim, counts, notes = M.climatology(vals, cal, o)
    assert labels == ["DJF", "MAM", "JJA", "SON"] and counts[0] == 2
    djf = np.mean([np.mean([0 + 12, 10 + 1, 10 + 2]), np.mean([10 + 12, 20 + 1, 20 + 2])])
    assert np.isclose(clim[0, 1, 0], djf + 45) and "incomplete" in notes[0]
    assert np.isclose(clim[1, 0, 0], 10 + 4 - 45)
    # Weighted by month length: February counts less.
    ow = M.ClimatologyOptions(period="seasonal", weights=True)
    climw = M.climatology(vals, cal, ow)[0]
    assert climw[0, 1, 0] != clim[0, 1, 0]
    # Annual: three complete years, the standard deviation across them.
    o = M.ClimatologyOptions(period="annual", stat="std", weights=False)
    clim, labels, dim, counts, _n = M.climatology(vals, cal, o)
    assert dim == "" and labels == ["Annual"] and np.allclose(clim, 10.0)
    with pytest.raises(ValueError):
        half = np.array([f"2000-{m:02d}-15" for m in range(1, 7)], dtype="datetime64[ns]")
        M.climatology(vals[:6], F.calendar_of(half),
                      M.ClimatologyOptions(period="annual"))


def test_anomalies_time_and_space():
    vals, cal, sp = years3()
    a, _ = M.anomalies(vals, cal, M.AnomalyOptions(), sp, "lon", "lat")
    assert np.allclose(a[:12], -10) and np.allclose(a[12:24], 0) and np.allclose(a[24:], 10)
    a, _ = M.anomalies(vals, cal, M.AnomalyOptions(standardize=True), sp, "lon", "lat")
    assert np.allclose(a[:12], -1.0)
    a, _ = M.anomalies(vals, cal, M.AnomalyOptions(clim="total"), sp, "lon", "lat")
    assert np.isclose(np.mean(a), 0.0)
    # Zonal: every row is the same along longitude, so nothing is left.
    a, _ = M.anomalies(vals, cal, M.AnomalyOptions(kind="zonal"), sp, "lon", "lat")
    assert np.allclose(a, 0.0)
    a, _ = M.anomalies(vals, cal, M.AnomalyOptions(kind="meridional"), sp, "lon", "lat")
    assert np.allclose(a[:, 0], -45) and np.allclose(a[:, 1], 45)
    a, _ = M.anomalies(vals, cal, M.AnomalyOptions(kind="global"), sp, "lon", "lat")
    assert np.allclose(a[:, 1] - a[:, 0], 90)
    with pytest.raises(ValueError):
        M.anomalies(vals, cal, M.AnomalyOptions(kind="zonal"), sp, "cell", "cell")


def test_statistics_over_each_way():
    vals, cal, sp = years3()
    out, keep = M.statistics(vals, M.StatisticsOptions(), sp, "lon", "lat")
    assert keep == ["lat", "lon"] and np.allclose(out[0], 10 + 6.5 - 45)
    out, keep = M.statistics(vals, M.StatisticsOptions(over="area"), sp, "lon", "lat")
    assert keep == ["time"] and out.shape == (36,)
    assert np.allclose(out, 10.0 * (cal.years - 2000) + cal.months), "cos-weighted: ±45 cancel"
    out, keep = M.statistics(vals, M.StatisticsOptions(over="zonal", stat="max"), sp,
                             "lon", "lat")
    assert keep == ["time", "lat"] and out.shape == (36, 2)
    out, keep = M.statistics(vals, M.StatisticsOptions(over="all", stat="count"), sp,
                             "lon", "lat")
    assert keep == [] and float(out) == vals.size
    rows = M.season_rows(cal, "JJA", 36)
    assert rows.sum() == 9
    with pytest.raises(ValueError):
        M.statistics(vals, M.StatisticsOptions(stat="cov"), sp, "lon", "lat")
    out, _ = M.statistics(vals, M.StatisticsOptions(stat="cov"), sp, "lon", "lat", vals)
    var, _ = M.statistics(vals, M.StatisticsOptions(stat="var"), sp, "lon", "lat")
    assert np.allclose(out, var)


def test_bootstrap_intervals():
    rng = np.random.default_rng(1)
    n = 200
    y = (rng.normal(5.0, 1.0, n))[:, None]
    for interval in ("percentile", "basic", "bca"):
        o = B.BootstrapOptions(statistic="mean", scheme="iid", samples=400, seed=7,
                               interval=interval)
        r = B.solve(y, o)
        assert r.lower[0] < 5.0 < r.upper[0] or abs(r.estimate[0] - 5) > 0.15
        width = r.upper[0] - r.lower[0]
        assert 0.15 < width < 0.45, (interval, width)     # ~ 2·1.96·1/√200 = 0.28
    assert r.samples is not None and r.samples.size == 400
    # Same seed, same answer.
    o = B.BootstrapOptions(statistic="mean", scheme="moving", samples=300, seed=3)
    assert np.allclose(B.solve(y, o).lower, B.solve(y, o).lower)
    # Trend: a clear one is significant, at every point at once.
    t = np.arange(n) / 120.0
    yy = 2.0 * t[:, None] + rng.normal(0, 0.5, (n, 3))
    r = B.solve(yy, B.BootstrapOptions(statistic="trend", scheme="moving", samples=300,
                                       seed=2), t=t)
    assert np.all(r.lower > 0) and np.allclose(r.estimate, 2.0, atol=0.4)
    # Correlation with a series.
    x = rng.normal(size=n)
    yy = np.column_stack([x + 0.3 * rng.normal(size=n), rng.normal(size=n)])
    r = B.solve(yy, B.BootstrapOptions(statistic="correlation", scheme="iid", samples=300,
                                       seed=4), x=x)
    assert r.lower[0] > 0.8 and r.lower[1] < 0 < r.upper[1]
    # Block lengths.
    assert B.auto_block_length(500, 0.0) == 1
    assert B.auto_block_length(500, 0.7) > 3
    ar = np.zeros(400)
    for i in range(1, 400):
        ar[i] = 0.8 * ar[i - 1] + rng.normal()
    assert 0.6 < B.lag1(ar[:, None]) < 0.95
    for scheme in ("iid", "block", "moving", "stationary"):
        ix = B.resample_indices(50, scheme, 5, rng)
        assert ix.size == 50 and ix.min() >= 0 and ix.max() < 50
