"""Climate Analysis: the EOF calculation (tools/analysis/compute/eof.py),
on fields with known patterns."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from esdtools.tools.analysis.compute import eof as E  # noqa: E402


def _field(nt=240, seed=1, noise=0.05):
    """Two patterns on a 10 x 12 grid with PCs of variance 4 and 1, plus a
    seasonal cycle and a little noise."""
    rng = np.random.default_rng(seed)
    lat = np.linspace(-45, 45, 10)
    lon = np.linspace(0, 330, 12)
    yy, xx = np.meshgrid(np.deg2rad(lat), np.deg2rad(lon), indexing="ij")
    p1 = np.cos(yy) * np.cos(xx)
    p2 = np.cos(yy) * np.sin(2 * xx)
    pc1 = rng.normal(0, 2.0, nt)
    pc2 = rng.normal(0, 1.0, nt)
    months = np.tile(np.arange(1, 13), nt // 12)
    cycle = 10 * np.sin(2 * np.pi * months / 12)[:, None, None] * np.cos(yy)[None]
    data = pc1[:, None, None] * p1 + pc2[:, None, None] * p2 + cycle \
        + rng.normal(0, noise, (nt, 10, 12))
    return data, months, lat, (p1, p2), (pc1, pc2)


def _corr(a, b):
    a, b = np.ravel(a), np.ravel(b)
    ok = np.isfinite(a) & np.isfinite(b)
    return np.corrcoef(a[ok], b[ok])[0, 1]


def test_recovers_known_patterns():
    data, months, lat, (p1, p2), (pc1, pc2) = _field()
    res = E.solve(data, E.EOFOptions(modes=3, weight=False), months, None, lat[:, None])
    assert res.patterns.shape == (3, 10, 12) and res.pcs.shape == (3, 240)
    assert abs(_corr(res.patterns[0], p1)) > 0.99 and abs(_corr(res.patterns[1], p2)) > 0.99
    # The PCs as they are after the monthly climatology is taken away.
    an1 = E.remove_climatology(pc1[:, None], months, "monthly")[:, 0]
    an2 = E.remove_climatology(pc2[:, None], months, "monthly")[:, 0]
    assert abs(_corr(res.pcs[0], an1)) > 0.99 and abs(_corr(res.pcs[1], an2)) > 0.99
    # The seasonal cycle is gone (monthly anomalies): two modes carry almost everything.
    assert res.fraction[:2].sum() > 0.98, res.fraction
    assert res.fraction[0] > res.fraction[1] > res.fraction[2]
    # Standardized PCs; regression patterns in data units (the anomaly for +1 sigma).
    assert np.allclose(res.pcs.std(axis=1, ddof=1), 1.0)
    scale = np.nanmax(np.abs(res.patterns[0])) / np.max(np.abs(p1))
    assert abs(scale / an1.std(ddof=1) - 1) < 0.02, (scale, an1.std(ddof=1))
    # Signs: each pattern's mean positive.
    assert all(np.nanmean(res.patterns[i]) >= 0 for i in range(3))
    assert res.separated[0] and res.separated[1]
    assert "EOF1" in res.summary()


def test_matches_covariance_eigenvectors():
    data, months, lat, *_ = _field(seed=3, noise=0.5)
    res = E.solve(data, E.EOFOptions(modes=4, weight=True, scaling="raw"), months, None,
                  lat[:, None])
    a = E.remove_climatology(data.reshape(240, -1), months, "monthly")
    w = np.sqrt(np.cos(np.deg2rad(np.broadcast_to(lat[:, None], (10, 12)).ravel())))
    cov = np.cov((a * w).T)
    vals, vecs = np.linalg.eigh(cov)
    vals, vecs = vals[::-1], vecs[:, ::-1]
    assert np.allclose(res.eigenvalues, vals[:4], rtol=1e-8)
    assert np.allclose(res.fraction, vals[:4] / vals.sum())
    for i in range(4):
        assert abs(abs(np.dot(res.patterns[i].ravel(), vecs[:, i])) - 1) < 1e-8


def test_missing_points_season_and_options():
    data, months, lat, (p1, _p2), _ = _field(seed=5)
    data[:, 0, :3] = np.nan                 # "land": never a value
    data[7, :, :] = np.nan                  # a missing month
    res = E.solve(data, E.EOFOptions(modes=2, season="DJF", detrend=True, matrix="corr",
                                     scaling="correlation"), months, np.arange(240.0),
                  lat[:, None])
    assert np.isnan(res.patterns[:, 0, :3]).all() and res.points_used == 117
    assert all(int(months[i]) in (12, 1, 2) for i in res.steps)
    assert res.steps.size == 60
    assert np.nanmax(np.abs(res.patterns)) <= 1.0 + 1e-9, "correlations"
    assert abs(_corr(res.patterns[0], p1)) > 0.95


def test_varimax_and_north():
    data, months, lat, *_ = _field(seed=7, noise=0.8)
    plain = E.solve(data, E.EOFOptions(modes=4), months, None, lat[:, None])
    rot = E.solve(data, E.EOFOptions(modes=4, rotate=True, rotate_n=3), months, None,
                  lat[:, None])
    assert rot.rotated == 3
    # A rotation keeps the variance the rotated modes explain together.
    assert np.isclose(rot.fraction[:3].sum(), plain.fraction[:3].sum())
    assert np.allclose(rot.pcs.std(axis=1, ddof=1), 1.0)
    assert np.allclose(np.corrcoef(rot.pcs[:3])[np.triu_indices(3, 1)], 0, atol=1e-8)
    L = np.random.default_rng(0).normal(size=(50, 3))
    lr, R = E.varimax(L)
    assert np.allclose(R @ R.T, np.eye(3)) and np.allclose(lr, L @ R)
    assert np.allclose(plain.errors, plain.eigenvalues * np.sqrt(2 / 240))


def test_problems_said():
    for bad, why in ((np.zeros(10), "field"), (np.full((2, 3, 3), 1.0), "steps"),
                     (np.zeros((10, 3, 3)), "nothing varies")):
        try:
            E.solve(bad, E.EOFOptions(anomalies="mean"))
            raise AssertionError(why)
        except ValueError as exc:
            assert why in str(exc) or why == "steps" or why == "field", exc
    data, months, lat, *_ = _field()
    try:
        E.solve(data, E.EOFOptions(season="JJA"))   # no months
        raise AssertionError("needs dates")
    except ValueError as exc:
        assert "dates" in str(exc)
    opts = E.EOFOptions.from_dict({"modes": 0, "rotate_n": 1, "unknown": 3})
    assert opts.modes == 1 and opts.rotate_n == 2


def test_on_space():
    lat = np.array([1.0, 2.0])
    out = E.on_space(lat, ("lat",), ("lat", "lon"), (2, 3))
    assert out.shape == (2, 3) and np.all(out[:, 0] == lat)
    lat2 = np.arange(6.0).reshape(3, 2)            # stored (x, y)
    out = E.on_space(lat2, ("x", "y"), ("y", "x"), (2, 3))
    assert np.all(out == lat2.T)


def test_whole_field_regressed_on_the_pcs():
    """The domain is part of the grid; the whole field regressed on the PCs
    gives the pattern everywhere, matching the EOF inside the domain."""
    data, months, lat, (p1, _p2), _ = _field(seed=11)
    dom = data[:, 2:8, 3:9]
    opts = E.EOFOptions(modes=2, weight=False, global_regression=True)
    res = E.solve(dom, opts, months, None, lat[2:8, None])
    whole = E.regress_field(data, res, opts, months, None)
    assert whole.shape == (2, 10, 12)
    assert np.allclose(whole[:, 2:8, 3:9], res.patterns, atol=1e-10), "the same inside"
    assert abs(_corr(whole[0], p1)) > 0.99, "and the pattern beyond the domain"
    # The EOFs placed on the whole grid by their coordinates.
    lat_all, lon_all = np.linspace(-45, 45, 10), np.linspace(0, 330, 12)
    placed = E.embed(res.patterns, {"lat": lat_all[2:8], "lon": lon_all[3:9]},
                     {"lat": lat_all, "lon": lon_all}, ["lat", "lon"], (10, 12))
    assert placed.shape == (2, 10, 12) and np.isnan(placed[:, 0, 0]).all()
    assert np.allclose(placed[:, 2:8, 3:9], res.patterns)
    assert E.embed(res.patterns, {"lat": lat_all[2:8] + 0.5, "lon": lon_all[3:9]},
                   {"lat": lat_all, "lon": lon_all}, ["lat", "lon"], (10, 12)) is None
    corr = E.regress_field(data, res, E.EOFOptions(modes=2, scaling="correlation"), months)
    assert np.nanmax(np.abs(corr)) <= 1 + 1e-9
