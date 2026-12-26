"""Climate Analysis: spectra in space (compute/space_time.py): spherical
harmonics and the Wheeler–Kiladis wavenumber–frequency spectrum; and the
bootstrap's difference of means (compute/bootstrap.py)."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import bootstrap as B  # noqa: E402
from esdtools.tools.analysis.compute import space_time as S  # noqa: E402


def test_legendre_orthonormal():
    mu = np.linspace(-1, 1, 20001)
    P = S.legendre(6, mu)
    for m in range(4):
        for n in range(m, 7):
            for k in range(m, 7):
                v = np.trapezoid(P[m, n] * P[m, k], mu)
                assert abs(v - (n == k)) < 1e-3, (m, n, k, v)


def test_sph_power_one_harmonic_and_parseval():
    lat = np.arange(-88.5, 90, 3.0)
    lon = np.arange(0, 360, 3.0)
    LA, LO = np.meshgrid(np.radians(lat), np.radians(lon), indexing="ij")
    P = S.legendre(10, np.sin(LA).ravel()).reshape(11, 11, *LA.shape)
    f = 2.0 * P[2, 3] * np.cos(2 * LO)
    n, E = S.sph_power(f, lat, lon)
    assert int(np.argmax(E[0])) == 3
    assert E[0, 3] > 0.99 * E[0].sum()
    w = np.cos(LA)
    assert abs(E[0].sum() - (f ** 2 * w).sum() / w.sum()) < 1e-3
    n, E = S.sph_power(np.ones_like(f)[None], lat, lon)
    assert abs(E[0, 0] - 1.0) < 1e-3 and E[0, 1:].max() < 1e-5


def test_sph_needs_a_whole_turn():
    with pytest.raises(ValueError):
        S.sph_power(np.zeros((1, 4, 5)), np.arange(4.0), np.arange(5.0) * 10)


def test_wk_peaks_where_the_waves_are():
    rng = np.random.default_rng(0)
    nt = 730
    lat = np.arange(-15, 15.1, 2.5)
    lon = np.arange(0, 360, 5.0)
    T, LA, LO = np.meshgrid(np.arange(nt), np.radians(lat), np.radians(lon), indexing="ij")
    env = np.exp(-(np.degrees(LA) / 10) ** 2)
    kelvin = np.cos(6 * LO - 2 * np.pi * T / 8) * env           # eastward, symmetric
    mrg = np.cos(3 * LO + 2 * np.pi * T / 5) * np.sin(LA) * env  # westward, antisymmetric
    x = kelvin + mrg + 0.5 * rng.standard_normal(T.shape)
    r = S.wk_spectrum(x, lat, lon, 1.0)
    i, j = np.unravel_index(np.argmax(r["sym"]), r["sym"].shape)
    assert (r["k"][j], r["freq"][i]) == (6.0, 0.125)
    i, j = np.unravel_index(np.argmax(r["asym"]), r["asym"].shape)
    assert r["k"][j] == -3.0 and abs(r["freq"][i] - 0.2) < 0.011
    assert r["background"].shape == r["sym"].shape and np.all(r["background"] > 0)
    assert int(r["segments"]) == (nt - 96) // 30 + 1


def test_wk_needs_pairs_and_daily_data():
    lon = np.arange(0, 360, 10.0)
    with pytest.raises(ValueError):
        S.wk_spectrum(np.zeros((200, 3, lon.size)), np.array([-5.0, 0.0, 7.0]), lon, 1.0)
    with pytest.raises(ValueError):
        S.wk_spectrum(np.zeros((200, 3, lon.size)), np.array([-5.0, 0.0, 5.0]), lon, 30.0)


def test_dispersion_curves():
    c = S.dispersion_curves(depths=(25.0,), kmax=10)
    kel = [x for x in c["sym"] if x[2].startswith("Kelvin")][0]
    s, f = kel[0], kel[1]
    # Kelvin: ω = √(gh) k, so f (cycles per day) = √(gh) s / (2π a) · 86400.
    expect = np.sqrt(S.G * 25.0) * s / S.EARTH_RADIUS * 86400 / (2 * np.pi)
    assert np.allclose(f, expect)
    ros = [x for x in c["sym"] if "Rossby" in x[2]][0]
    assert np.all(ros[0] < 0) and np.nanmax(ros[1]) < 0.15
    assert {x[2].split(" ")[0] for x in c["asym"]} == {"n=2", "MRG"}


def test_bootstrap_difference_of_means():
    rng = np.random.default_rng(1)
    a = 5.0 + rng.normal(size=(300, 4))
    b = 2.0 + rng.normal(size=(200, 4))
    opts = B.BootstrapOptions.from_dict({"statistic": "difference", "scheme": "iid",
                                         "samples": 500, "seed": 3})
    res = B.solve(a, opts, y2=b)
    assert np.allclose(res.estimate, a.mean(0) - b.mean(0))
    assert np.all(res.lower < res.estimate) and np.all(res.estimate < res.upper)
    se = np.sqrt(1 / 300 + 1 / 200)
    width = res.upper - res.lower
    assert np.all(np.abs(width - 2 * 1.96 * se) < 0.4 * 2 * 1.96 * se), width
    # A series taken away everywhere.
    res = B.solve(a, opts, y2=b[:, :1])
    assert np.allclose(res.estimate, a.mean(0) - b[:, 0].mean())
    with pytest.raises(ValueError):
        B.solve(a, opts)
