"""The numbers of a field: summary, area weights, histogram and curves."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import stats  # noqa: E402


def test_summary_counts_missing_and_matches_numpy():
    z = np.ma.masked_invalid(np.array([[1.0, 2.0, np.nan], [4.0, 5.0, 6.0]]))
    s = stats.summarize(z)
    assert s.n == 6 and s.valid == 5 and abs(s.missing_pct - 100 / 6) < 1e-9
    assert (s.min, s.max, s.mean) == (1.0, 6.0, 3.6)
    assert abs(s.std - np.std([1, 2, 4, 5, 6])) < 1e-12
    assert s.median == 4.0 and s.pct[2] < s.pct[98]
    assert dict(s.rows())["Missing"] == "16.7%"
    empty = stats.summarize(np.full((2, 2), np.nan))
    assert not empty.ok and empty.rows()[-1] == ("Missing", "all")


def test_area_weighting():
    lat = np.array([0.0, 60.0])
    z = np.array([[10.0, 10.0], [0.0, 0.0]])            # warm equator, cold 60N
    s = stats.summarize(z, lat)
    assert s.mean == 5.0
    assert abs(s.wmean - 10.0 * 1 / 1.5) < 1e-9         # cos 60 = 0.5
    assert stats.area_weights(z, np.array([1.0, 2.0, 3.0])) is None
    assert stats.area_weights(z, np.full((2, 2), 45.0)).shape == (2, 2)
    assert "Area-weighted mean" in dict(s.rows())


def test_histogram_and_curves():
    rng = np.random.default_rng(1)
    v = rng.normal(10.0, 2.0, 50000)
    s = stats.summarize(v)
    counts, edges = stats.histogram(v, 15)
    assert counts.sum() == v.size and len(edges) == 16
    x, y = stats.normal_curve(s, edges, v.size)
    xs, ys = stats.smooth_curve(v, edges)
    peak = counts.max()
    assert abs(y.max() - peak) / peak < 0.1 and abs(ys.max() - peak) / peak < 0.1
    assert abs(x[np.argmax(y)] - 10.0) < 0.3 and abs(xs[np.argmax(ys)] - 10.0) < 0.5
    assert stats.BINS_MIN <= stats.auto_bins(v) <= 60
    assert len(stats.histogram(v, 999)[0]) == stats.BINS_MAX


def test_how_the_data_falls_against_the_levels():
    v = np.arange(100.0)
    got = stats.in_levels(v, [10, 20, 90])
    assert got["below"] == 10.0 and got["above"] == 9.0 and got["inside"] == 81.0


def test_area_weighted_histogram():
    lat = np.array([-80.0, 0.0, 80.0])
    z = np.array([[1.0, 1.0], [2.0, np.nan], [3.0, 3.0]])
    w = stats.valid_weights(z, lat)
    assert w is not None and len(w) == len(stats.valid_values(z)) == 5
    band = np.diff(np.sin(np.deg2rad([-90.0, -40.0, 40.0, 90.0])))   # each row's band
    assert np.allclose(w, [band[0], band[0], band[1], band[2], band[2]]), "the equator weighs most"
    counts, edges = stats.histogram(stats.valid_values(z), 3, 0.5, 3.5, weights=w)
    assert abs(counts.sum() - 100.0) < 1e-9, "% of the area"
    assert counts[1] > counts[0] and counts[1] > counts[2]
    assert stats.valid_weights(z, None) is None
    # Equal weights: the plain percentiles.
    v = np.arange(101.0)
    got = stats.weighted_percentiles(v, np.ones_like(v), [2, 50, 98])
    assert np.allclose(got, np.percentile(v, [2, 50, 98]), atol=0.6)
    s = stats.summarize(z, lat)
    assert s.wpct and s.wpct[50] == 2.0
    lv = stats.in_levels(stats.valid_values(z), [1.5, 2.5], w)
    total = 2 * band[0] + band[1] + 2 * band[2]
    assert np.isclose(lv["below"], 100 * 2 * band[0] / total), lv
    assert np.isclose(lv["inside"], 100 * band[1] / total), lv
    x, y = stats.normal_curve(s, edges, 100.0, weighted=True)
    assert y.max() > 0
    x, y = stats.smooth_curve(stats.valid_values(z), edges, weights=w, count=100.0)
    assert y.max() > 0


def test_the_numbers_saved_as_csv_text_and_excel(tmp_path):
    import pandas as pd
    lat = np.array([-80.0, 0.0, 80.0])
    z = np.array([[1.0, 1.0], [2.0, np.nan], [3.0, 3.0]])
    s = stats.summarize(z, lat)
    assert stats.save_numbers(str(tmp_path / "a.csv"), ["tas"], [s], "°C") == "CSV"
    got = pd.read_csv(tmp_path / "a.csv", index_col=0)
    assert list(got.columns) == ["tas (°C)"] and got.loc["Maximum", "tas (°C)"] == 3.0
    assert got.loc["Area-weighted mean", "tas (°C)"] == pytest.approx(s.wmean)
    stats.save_numbers(str(tmp_path / "a.txt"), ["after", "before"], [s, s])
    assert (tmp_path / "a.txt").read_text().splitlines()[0] == "Statistic\tafter\tbefore"
    pytest.importorskip("openpyxl")
    assert stats.save_numbers(str(tmp_path / "a.xlsx"), ["tas"], [s]) == "Excel"
    assert pd.read_excel(tmp_path / "a.xlsx", index_col=0).loc["Values", "tas"] == 5
    with pytest.raises(ValueError):
        stats.save_numbers(str(tmp_path / "a.json"), ["tas"], [s])
