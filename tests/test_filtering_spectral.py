"""Climate Analysis: time filters (compute/filtering.py) and spectra
(compute/spectral.py), checked against their defining properties."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import filtering as Fl  # noqa: E402
from esdtools.tools.analysis.compute import spectral as S  # noqa: E402


def test_lanczos_weights():
    w = Fl.lanczos_weights(0.1, 61)
    assert w.size == 61 and np.allclose(w, w[::-1])
    assert abs(w.sum() - 1) < 0.01                      # gain 1 at frequency 0
    assert Fl.lanczos_weights(0.1, 60).size == 61       # odd


def test_savgol_weights_keep_polynomials():
    w = Fl.savgol_weights(11, 2)
    k = np.arange(-5, 6, dtype=float)
    for p in (np.ones(11), k, k ** 2):
        assert np.isclose((w * p).sum(), p[5])
    assert Fl.savgol_window(0.1, 2) % 2 == 1


@pytest.mark.parametrize("method", ["lanczos", "running", "fft", "savgol"])
def test_lowpass_gain(method):
    o = Fl.FilterOptions(kind="lowpass", method=method, units="steps", cutoff=20,
                         weights=201)
    f_lo, f_hi, *_ = Fl.frequencies(o, 1.0)
    f, g = Fl.gain(f_lo, f_hi, o)
    assert np.interp(0.002, f, g) > 0.97
    assert np.interp(0.2, f, g) < 0.12


def test_kinds_compose():
    o = Fl.FilterOptions(kind="bandpass", method="lanczos", units="steps", short=10,
                         long=40, weights=301)
    f_lo, f_hi, *_ = Fl.frequencies(o, 1.0)
    f, gb = Fl.gain(f_lo, f_hi, o)
    o.kind = "bandstop"
    _, gs = Fl.gain(f_lo, f_hi, o)
    assert np.allclose(gb + gs, 1.0, atol=0.03)
    assert np.interp(1 / 20, f, gb) > 0.95 and np.interp(1 / 100, f, gb) < 0.05


def test_frequencies_and_units():
    o = Fl.FilterOptions(kind="lowpass", units="years", cutoff=2.0)
    f_lo, f_hi, s, lg = Fl.frequencies(o, 1 / 12)
    assert np.isclose(s, 24) and np.isclose(f_hi, 1 / 24) and f_lo == 0
    with pytest.raises(ValueError):
        Fl.frequencies(Fl.FilterOptions(kind="lowpass", units="months", cutoff=1), 1 / 12)
    with pytest.raises(ValueError):
        Fl.frequencies(Fl.FilterOptions(kind="bandpass", units="steps", short=20, long=10),
                       1.0)
    assert np.isclose(Fl.to_steps(30, "days", 1 / 365.25), 30)


def test_edges_and_gaps():
    n = 300
    x = np.sin(2 * np.pi * np.arange(n) / 60)[:, None] + 0.0
    x[100:103, 0] = np.nan
    o = Fl.FilterOptions(kind="lowpass", method="lanczos", units="steps", cutoff=10,
                         weights=41, edges="nan")
    f_lo, f_hi, *_ = Fl.frequencies(o, 1.0)
    y, r, gappy = Fl.filter_columns(x, f_lo, f_hi, o)
    assert gappy == 1 and np.isnan(y[100:103, 0]).all() and np.isnan(y[0, 0])
    assert 0 < r <= 20 and np.isfinite(y[r + 1:n - r - 1][~np.isnan(x[r + 1:n - r - 1, 0])]).all()
    ok = np.isfinite(y[:, 0])
    assert np.abs(y[ok, 0] - x[ok, 0]).max() < 0.05


def test_periodogram_parseval_and_ar1():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(4096, 1))
    f, P = S.periodogram(x - x.mean(), 1.0, "none")
    assert np.isclose(P[1:].sum() * (f[1] - f[0]), x.var(), rtol=1e-3)
    f = np.linspace(0, 0.5, 20001)
    red = S.ar1_spectrum(f, 0.7, 2.0, 1.0)
    assert np.isclose(np.trapezoid(red, f) if hasattr(np, "trapezoid") else np.trapz(red, f),
                      2.0, rtol=1e-3)


def test_welch_dof_and_chi2():
    assert np.isclose(S.welch_dof(1, "hann"), 36 / 18)
    assert S.welch_dof(10, "none") == 20
    for dof in (2, 10, 50):
        # the Wilson–Hilferty approximation, z(0.95) = 1.6449
        approx = dof * (1 - 2 / (9 * dof) + 1.6448536 * np.sqrt(2 / (9 * dof))) ** 3
        assert np.isclose(S.chi2_ppf(0.95, dof), approx, rtol=0.03)


def test_dpss_orthonormal():
    v = S.dpss(128, 3.0, 5)
    assert v.shape == (128, 5) and np.allclose(v.T @ v, np.eye(5), atol=1e-6)


def test_wavelet_reconstructs_the_variance():
    # Torrence & Compo (1998) eq. 14: the variance from the wavelet power.
    n, dt, dj = 1024, 1.0, 0.0625
    t = np.arange(n)
    x = np.sin(2 * np.pi * t / 64) + 0.5 * np.sin(2 * np.pi * t / 200)
    x -= x.mean()
    for name in ("morlet", "paul", "dog"):
        w = S.wavelet_transform(x, dt, name, dj)
        wav = S.WAVELETS[name]
        var = dj * dt / (wav.cdelta * n) * (w.power / w.scale[:, None]).sum()
        assert abs(var / w.variance - 1) < 0.05, name
        assert abs(w.period[np.argmax(w.global_power)] - 64) < 4, name
        assert w.coi.max() < w.period.max() * 2 and w.coi[0] < w.coi[n // 2]


def test_spectrum_finds_a_cycle():
    rng = np.random.default_rng(3)
    t = np.arange(1200) / 12
    x = np.sin(2 * np.pi * t / 5) + 0.5 * rng.normal(size=t.size)
    y = S.prepare(x[:, None], "linear")
    for method in ("fft", "welch", "mtm"):
        s = S.spectrum(y, 1 / 12, S.SpectralOptions(method=method, segment=240))
        assert abs(1 / s.f[1:][np.argmax(s.psd[1:, 0])] - 5) < 0.7, method
    with pytest.raises(ValueError):
        S.SpectralOptions.from_dict({"confidence": 1.5})
