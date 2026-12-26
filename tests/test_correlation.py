"""Climate Analysis: correlation of a field with an index, or of two fields."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import correlation as C  # noqa: E402


def test_ranks_share_ties():
    assert np.allclose(C.ranks(np.array([10.0, 20.0, 20.0, 5.0])), [2, 3.5, 3.5, 1])


def test_pearson_spearman_and_pvalues():
    rng = np.random.default_rng(0)
    n = 120
    x = rng.normal(size=n)
    y = np.column_stack([2 * x + 0.1 * rng.normal(size=n), -x ** 3, rng.normal(size=n)])
    o = C.CorrelationOptions(anomalies="none", autocorr=False)
    r = C.solve(y, x, o)
    assert r.corr[0] > 0.99 and r.corr[1] < -0.8 and abs(r.corr[2]) < 0.3
    assert r.pvalue[0] < 1e-10 and r.pvalue[2] > 0.01
    assert np.allclose(r.n_eff, n)
    # Spearman: a monotonic (but bent) relation is perfect.
    rs = C.solve(y, x, C.CorrelationOptions(method="spearman", anomalies="none",
                                            autocorr=False))
    assert np.isclose(rs.corr[1], -1.0) and rs.corr[1] < r.corr[1]
    # Missing values left out point by point.
    y2 = y.copy()
    y2[:10, 0] = np.nan
    assert C.solve(y2, x, o).corr[0] > 0.99


def test_lag_two_fields_autocorr_and_errors():
    rng = np.random.default_rng(1)
    n = 200
    x = rng.normal(size=n)
    y = np.empty((n, 2))
    y[1:, 0] = x[:-1]                       # the field follows the index one step later
    y[0, 0] = 0.0
    y[:, 1] = rng.normal(size=n)
    o = C.CorrelationOptions(anomalies="none", autocorr=False, lag=1)
    assert C.solve(y, x, o).corr[0] > 0.99
    assert C.solve(y, x, C.CorrelationOptions(anomalies="none", autocorr=False)).corr[0] < 0.3
    # Two fields, point by point.
    f2 = np.column_stack([y[:, 1], -y[:, 0]])
    r = C.solve(y, f2, C.CorrelationOptions(anomalies="none", autocorr=False))
    assert np.allclose(r.corr, [[0, 0]], atol=0.25) and r.index is None
    r = C.solve(y, y * 3 + 1, C.CorrelationOptions(anomalies="none", autocorr=False))
    assert np.allclose(r.corr, 1.0)
    # Slow series: fewer independent samples, larger p.
    red = np.cumsum(rng.normal(size=n))
    yy = (red + rng.normal(0, 5, n))[:, None]
    a = C.solve(yy, red, C.CorrelationOptions(anomalies="none", autocorr=False))
    b = C.solve(yy, red, C.CorrelationOptions(anomalies="none", autocorr=True))
    assert b.n_eff[0] < a.n_eff[0] and b.pvalue[0] >= a.pvalue[0]
    with pytest.raises(ValueError):
        C.solve(y, x, C.CorrelationOptions(lag=198))
    with pytest.raises(ValueError):
        C.solve(y, np.zeros((n, 3)), C.CorrelationOptions())
