"""Significance, ranks, region edges, spectra and weighted means: the scipy
and numpy methods they are built on give the expected numbers."""
import numpy as np

from esdtools.core import extremes, significance, stats
from esdtools.tools.analysis.compute import correlation, spectral


def test_nan_average():
    assert stats.nan_average([1.0, np.nan, 3.0], [1.0, 5.0, 3.0]) == 2.5
    assert np.isnan(stats.nan_average([np.nan], [1.0]))
    assert np.isnan(stats.nan_average([1.0, 2.0], [0.0, 0.0]))
    x = np.array([[1.0, np.nan], [3.0, np.nan], [5.0, 4.0]])
    m = stats.nan_average(x, [1.0, 1.0, 2.0], axis=0)
    assert np.allclose(m[0], 3.5) and m[1] == 4.0


def test_welch_p_matches_the_formula():
    rng = np.random.default_rng(1)
    a, b = rng.normal(0, 1, (30, 50)), rng.normal(0.3, 2, (20, 50))
    from scipy.stats import ttest_ind
    p = significance.welch_p(30.0, a.mean(0), a.var(0, ddof=1), 20.0, b.mean(0), b.var(0, ddof=1))
    assert np.allclose(p, ttest_ind(a, b, equal_var=False).pvalue, rtol=1e-12)
    assert np.isnan(significance.welch_p(1.0, 0.0, 1.0, 5.0, 0.0, 1.0))


def test_edge_cells_and_ranks():
    inside = np.zeros((6, 7), bool)
    inside[1:5, 1:6] = True
    edge = extremes._edge_cells(inside)
    assert edge.sum() == 4 * 5 - 2 * 3 and not edge[2:4, 2:5].any()
    assert correlation.ranks(np.array([3.0, 1.0, 3.0])).tolist() == [2.5, 1.0, 2.5]


def test_welch_and_cross_spectrum_of_a_sine():
    t = np.arange(1200)
    y = np.sin(2 * np.pi * t / 40.0)[:, None]
    f, P, k = spectral.welch(y, 1.0, 200)
    assert k == 11 and abs(f[np.argmax(P[:, 0])] - 1 / 40.0) < 1e-9
    f, Pyy, Poo, Pyo, k = spectral.welch(y, 1.0, 200, other=np.roll(y, 10, axis=0))
    i = np.argmax(Pyy[:, 0])
    assert np.isclose(abs(Pyo[i, 0]) ** 2, Pyy[i, 0] * Poo[i, 0], rtol=1e-6)    # coherence 1
    assert np.allclose(spectral.daniell(np.arange(5.0)[:, None], 3)[:, 0], [2 / 3, 1, 2, 3, 10 / 3])
