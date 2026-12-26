"""
space_time.py

Spectra in space (no Qt), for Spectral analysis:

Spherical harmonics
    The variance of a global field by total wavenumber n (the angular power
    spectrum): each step's field expanded in fully normalised spherical
    harmonics, E(n) = ½ (|a_n0|² + 2 Σ_{m≥1} |a_nm|²), so that Σ_n E(n) is
    the field's mean square over the sphere (Parseval). Fourier transforms in
    longitude, then the associated Legendre functions (orthonormal on
    −1 ≤ μ ≤ 1, from the standard stable recursions, e.g. Holmes, S. A. and
    W. E. Featherstone, 2002, J. Geodesy 76, 279–299) integrated in μ = sin φ
    over each latitude's cell. A wavenumber n is a wavelength of about
    2πa/√(n(n+1)).

Wavenumber–frequency (Wheeler–Kiladis)
    Wheeler, M. and G. N. Kiladis, 1999: Convectively coupled equatorial
    waves: analysis of clouds and temperature in the wavenumber–frequency
    domain. J. Atmos. Sci., 56, 374–399. The field (daily, all the way round,
    in a band about the equator) split into its parts symmetric and
    antisymmetric about the equator; overlapping segments (96 days, a new one
    every 30), each detrended and tapered at its ends, transformed in
    longitude and time; the power summed over latitude and averaged over the
    segments. The background is the mean of the two smoothed many times with
    a 1-2-1 filter (10 times in frequency; in wavenumber 10 to 40 times, more
    at higher frequencies, as NCAR's NCL wkSpaceTime describes its own
    defaults); the ratio of each part to it shows the waves. The dispersion
    curves are the shallow-water equatorial waves (Matsuno, T., 1966, J.
    Meteor. Soc. Japan 44, 25–43) for equivalent depths of 12, 25 and 50 m.
    Eastward-moving waves have positive wavenumbers.

Written for Plot Studio from these references; no code is borrowed.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np

EARTH_RADIUS = 6.371e6
OMEGA = 7.2921159e-5
G = 9.80616
DEPTHS = (12.0, 25.0, 50.0)


# ---------------------------------------------------------------------------
# Spherical harmonics
# ---------------------------------------------------------------------------
def _check_global(lat, lon):
    from esdtools.tools.analysis.compute.derivatives import is_periodic
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    if lat.ndim != 1 or lon.ndim != 1:
        raise ValueError("this spectrum needs a regular latitude–longitude grid (regrid "
                         "first)")
    if not is_periodic(lon):
        raise ValueError("this spectrum needs longitudes all the way round (the whole "
                         "domain)")
    return lat, lon


def legendre(nmax: int, mu: np.ndarray) -> np.ndarray:
    """Orthonormal associated Legendre functions p_n^m(μ) (∫ p² dμ = 1 on
    [−1, 1]), shape (m, n, len(μ)) for 0 ≤ m ≤ n ≤ nmax (zero where n < m)."""
    mu = np.asarray(mu, dtype=float)
    s = np.sqrt(np.clip(1 - mu * mu, 0, None))
    P = np.zeros((nmax + 1, nmax + 1, mu.size))
    pmm = np.full(mu.size, np.sqrt(0.5))
    for m in range(nmax + 1):
        if m > 0:
            pmm = pmm * np.sqrt((2 * m + 1) / (2 * m)) * s
        P[m, m] = pmm
        if m + 1 <= nmax:
            P[m, m + 1] = np.sqrt(2 * m + 3) * mu * pmm
        for n in range(m + 2, nmax + 1):
            a = np.sqrt((4 * n * n - 1) / (n * n - m * m))
            b = np.sqrt(((n - 1) ** 2 - m * m) / (4 * (n - 1) ** 2 - 1))
            P[m, n] = a * (mu * P[m, n - 1] - b * P[m, n - 2])
    return P


def sph_power(values: np.ndarray, lat, lon, nmax: Optional[int] = None
              ) -> Tuple[np.ndarray, np.ndarray]:
    """(n, E) for fields (steps, lat, lon) on a global regular grid: E (steps,
    n) the variance in each total wavenumber (no missing values: filled with
    the step's mean first)."""
    lat, lon = _check_global(lat, lon)
    vals = np.asarray(values, dtype=float)
    if vals.ndim == 2:
        vals = vals[None]
    order = np.argsort(lat)
    lat = lat[order]
    vals = vals[:, order]
    nlat, nlon = lat.size, lon.size
    if nmax is None:
        nmax = max(1, min(nlat - 1, nlon // 2) * 2 // 3)
    phi = np.radians(lat)
    edges = np.concatenate([[-np.pi / 2], (phi[1:] + phi[:-1]) / 2, [np.pi / 2]])
    w = np.sin(edges[1:]) - np.sin(edges[:-1])               # ∫ dμ per cell
    P = legendre(nmax, np.sin(phi))                          # (m, n, lat)
    out = np.zeros((vals.shape[0], nmax + 1))
    for k, f in enumerate(vals):
        ok = np.isfinite(f)
        if not ok.all():
            f = np.where(ok, f, np.nanmean(f) if ok.any() else 0.0)
        Fm = np.fft.rfft(f, axis=1) / nlon                    # (lat, m)
        Fm = Fm[:, :nmax + 1]
        # a_nm = ∫ F_m(μ) p_n^m(μ) dμ · √(2π) for the orthonormal sphere (the
        # factor cancels in the variance's normalisation below).
        a = np.einsum("lm,mnl->mn", Fm * w[:, None], P[:Fm.shape[1]])
        pw = np.abs(a) ** 2
        pw[1:] *= 2                                          # ± m
        out[k] = 0.5 * pw.sum(axis=0)
    return np.arange(nmax + 1), out


def wavelength_km(n: np.ndarray, a: float = EARTH_RADIUS) -> np.ndarray:
    n = np.asarray(n, dtype=float)
    with np.errstate(divide="ignore"):
        return 2 * np.pi * a / np.sqrt(n * (n + 1)) / 1e3


# ---------------------------------------------------------------------------
# Wheeler–Kiladis
# ---------------------------------------------------------------------------
def split_cosine_bell(n: int, fraction: float = 0.1) -> np.ndarray:
    """1 in the middle, cosine tapers over `fraction` of the length at each end."""
    w = np.ones(n)
    m = max(1, int(round(fraction * n)))
    ramp = 0.5 * (1 - np.cos(np.pi * (np.arange(m) + 0.5) / m))
    w[:m] = ramp
    w[-m:] = ramp[::-1]
    return w


def smooth121(x: np.ndarray, axis: int, passes: int) -> np.ndarray:
    """A 1-2-1 filter, `passes` times, along `axis` (ends kept by reflection)."""
    from scipy.ndimage import convolve1d
    x = np.array(x, dtype=float)              # (a copy, as before)
    for _ in range(int(passes)):
        x = convolve1d(x, [0.25, 0.5, 0.25], axis=axis, mode="nearest")
    return x


def symmetric_parts(values: np.ndarray, lat) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(symmetric, antisymmetric, latitudes ≥ 0) of (steps, lat, lon) about the
    equator; the latitudes must come in ± pairs."""
    lat = np.asarray(lat, dtype=float)
    north = np.sort(lat[lat >= -1e-6])
    sym, asym = [], []
    for la in north:
        i = int(np.argmin(np.abs(lat - la)))
        j = int(np.argmin(np.abs(lat + la)))
        if abs(lat[j] + la) > 1e-3 * max(1.0, abs(la)):
            raise ValueError("the latitudes should come in pairs about the equator (the "
                             "same north and south): choose a band like 15°S–15°N")
        sym.append(0.5 * (values[:, i] + values[:, j]))
        asym.append(0.5 * (values[:, i] - values[:, j]))
    return np.stack(sym, 1), np.stack(asym, 1), north


def wk_spectrum(values: np.ndarray, lat, lon, dt_days: float, window_days: float = 96.0,
                step_days: float = 30.0) -> Dict[str, np.ndarray]:
    """The Wheeler–Kiladis spectrum of (steps, lat, lon): wavenumbers k
    (eastward > 0), frequencies (cycles per day, > 0), the symmetric and
    antisymmetric power (frequency × wavenumber), the background, and the
    number of segments."""
    lat, lon = _check_global(lat, lon)
    vals = np.asarray(values, dtype=float)
    if not np.isfinite(vals).all():
        vals = np.where(np.isfinite(vals), vals, np.nanmean(vals))
    if dt_days > 1.0 + 1e-6:
        raise ValueError("the wavenumber–frequency spectrum needs daily (or more often) "
                         "data")
    nseg = int(round(window_days / dt_days))
    step = max(1, int(round(step_days / dt_days)))
    nt = vals.shape[0]
    if nt < nseg:
        raise ValueError(f"the data cover {nt * dt_days:.0f} days: at least "
                         f"{window_days:.0f} are needed")
    sym, asym, north = symmetric_parts(vals, lat)
    nlon = lon.size
    taper = split_cosine_bell(nseg)[:, None, None]
    t = np.arange(nseg) - (nseg - 1) / 2
    starts = list(range(0, nt - nseg + 1, step))

    def power(part):
        acc = np.zeros((nseg, nlon))
        for s in starts:
            seg = part[s:s + nseg]
            # Detrended (linearly, every point) and tapered.
            mean = seg.mean(axis=0)
            slope = (t[:, None, None] * (seg - mean)).sum(0) / (t * t).sum()
            seg = (seg - mean - slope * t[:, None, None]) * taper
            spec = np.fft.fft2(seg, axes=(0, 2))              # time, longitude
            acc += (np.abs(spec) ** 2).sum(axis=1)            # summed over latitude
        return acc / len(starts)

    p_sym, p_asym = power(sym), power(asym)
    freq = np.fft.fftfreq(nseg, d=dt_days)                    # cycles per day
    wnum = np.fft.fftfreq(nlon, d=1.0 / nlon)                 # zonal wavenumber
    # For cos(kλ − ωt), the transform's peaks are at (ω, −k) and (−ω, k): keep ω > 0
    # and turn k round, so eastward waves have k > 0.
    keep = freq > 0
    fo = np.argsort(freq[keep])
    ko = np.argsort(-wnum)

    def arrange(p):
        return p[keep][fo][:, ko]
    freqs = freq[keep][fo]
    k = -wnum[ko]
    ps, pa = arrange(p_sym), arrange(p_asym)
    background = smooth121(0.5 * (ps + pa), 0, 10)
    passes = np.where(freqs < 0.1, 10, np.where(freqs < 0.2, 20,
                                                 np.where(freqs < 0.3, 30, 40)))
    for p in np.unique(passes):
        rows = passes == p
        background[rows] = smooth121(background, 1, int(p))[rows]
    return {"k": k, "freq": freqs, "sym": ps, "asym": pa, "background": background,
            "segments": np.array(len(starts)), "latitudes": north}


def dispersion_curves(depths=DEPTHS, kmax: float = 15.0, a: float = EARTH_RADIUS
                      ) -> Dict[str, List[Tuple[np.ndarray, np.ndarray, str]]]:
    """Matsuno's equatorial waves as (planetary wavenumber, cycles per day,
    label) lines: "sym" (Kelvin, n = 1 Rossby and inertia–gravity) and "asym"
    (mixed Rossby–gravity, n = 0 eastward and n = 2 inertia–gravity)."""
    beta = 2 * OMEGA / a
    s = np.linspace(-kmax, kmax, 241)
    kk = s / a
    to_cpd = 86400.0 / (2 * np.pi)
    out: Dict[str, List[Tuple[np.ndarray, np.ndarray, str]]] = {"sym": [], "asym": []}
    for h in depths:
        c = np.sqrt(G * h)
        east = s > 0
        out["sym"].append((s[east], c * kk[east] * to_cpd, f"Kelvin {h:g} m"))
        for n, part in ((1, "sym"), (2, "asym")):
            er = np.full(s.size, np.nan)
            ig = np.full(s.size, np.nan)
            for i, k in enumerate(kk):
                roots = np.roots([1.0, 0.0, -c * c * (k * k + (2 * n + 1) * beta / c),
                                  -beta * c * c * k])
                r = np.sort(roots[np.isreal(roots)].real)
                pos = r[r > 0]
                if pos.size:
                    ig[i] = pos.max()
                    if pos.size > 1 or (k < 0 and pos.size == 1 and pos[0] < np.sqrt(
                            beta * c)):
                        er[i] = pos.min() if pos.size > 1 else pos[0]
            if n == 1:
                west = s < 0
                out["sym"].append((s[west], er[west] * to_cpd, f"n=1 Rossby {h:g} m"))
            out[part].append((s, ig * to_cpd, f"n={n} inertia–gravity {h:g} m"))
        # n = 0: (ω + ck)(ω² − ckω − βc) = 0: the mixed Rossby–gravity wave
        # (westward) and the n = 0 eastward inertia–gravity wave, one curve.
        mrg = 0.5 * (c * kk + np.sqrt(c * c * kk * kk + 4 * beta * c))
        out["asym"].append((s, mrg * to_cpd, f"MRG / n=0 EIG {h:g} m"))
    return out
