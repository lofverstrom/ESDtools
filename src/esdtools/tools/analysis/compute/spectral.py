"""
spectral.py

Spectral analysis in time (no Qt): how the variance of a series (a field's
area mean, or every point averaged) is spread over frequency, with a red-noise
background and its confidence level.

    Periodogram   the squared Fourier transform of the (tapered) series,
                  optionally smoothed over neighbouring frequencies (Daniell)
    Welch         the average periodogram of overlapping, tapered segments
                  (50% overlap): Welch, P. D., 1967, IEEE Trans. Audio
                  Electroacoust., 15, 70–73, https://doi.org/10.1109/TAU.1967.1161901
    Multitaper    the average of the eigenspectra with K discrete prolate
                  spheroidal (Slepian) tapers, time-bandwidth NW: Thomson, D. J.,
                  1982, Proc. IEEE, 70, 1055–1096, https://doi.org/10.1109/PROC.1982.12433.
                  The tapers are the eigenvectors of the tridiagonal matrix of
                  Percival & Walden (1993, Spectral Analysis for Physical
                  Applications, Cambridge University Press, section 8.3)
    Wavelet       the continuous wavelet transform (Morlet, Paul or DOG) with
                  its significance against red noise and the cone of influence:
                  Torrence, C. and G. P. Compo, 1998, Bull. Amer. Meteor. Soc.,
                  79, 61–78, https://doi.org/10.1175/1520-0477(1998)079<0061:APGTWA>2.0.CO;2
                  (equations 2–6, 13–18, 22–23 and tables 1–2)
    Cross         the cross-spectrum of two series (Welch): their coherence
                  squared, phase, and the coherence that is significant,
                  1 − (1 − p)^(1/(K − 1)) for K segments (e.g. Thompson, R. E.
                  and W. J. Emery, 2014, Data Analysis Methods in Physical
                  Oceanography, 3rd ed., Elsevier, section 5.8)
    Spherical     the variance of a global field by total wavenumber n; and the
    harmonics,    wavenumber–frequency spectrum of Wheeler & Kiladis (1999):
    Wheeler–      both in space_time.py, with their references
    Kiladis

The spectra are one-sided densities: summed over frequency (times the
frequency step) they give the variance. The red-noise background is the
spectrum of a lag-1 autoregressive process with the series' variance and lag-1
autocorrelation (Gilman, D. L., F. J. Fuglister and J. M. Mitchell, 1963,
J. Atmos. Sci., 20, 182–184); the confidence level is that times
χ²(ν, p)/ν, ν the spectrum's degrees of freedom: 2 for a raw periodogram, 2m
for an m-point Daniell smoothing, 2K for K tapers, and for Welch with a Hann
window and 50% overlap ν ≈ 36K²/(19K − 1) (Percival & Walden 1993, eq. 292b).

All of this is written for Plot Studio from the references above; no code
is borrowed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.filtering import step_name, step_years
from esdtools.tools.analysis.compute.progress import QUIET, read_values

METHODS = ("fft", "welch", "mtm", "wavelet", "cross", "sph", "wk")
#: Unit length in years.
UNIT_YEARS = {"days": 1 / 365.25, "months": 1 / 12.0, "years": 1.0}
CHUNK = 20000


@dataclass
class SpectralOptions:
    method: str = "fft"
    of: str = "mean"                 # mean | field
    units: str = "years"             # periods in: steps | days | months | years
    detrend: str = "linear"          # linear | mean | none
    deseason: bool = True
    window: str = "hann"             # hann | hamming | tukey | none
    segment: int = 256               # Welch, cross: steps per segment
    nw: float = 3.0                  # multitaper
    tapers: int = 5
    wavelet: str = "morlet"          # morlet | paul | dog
    dj: float = 0.125                # wavelet: scales per octave = 1/dj
    smooth: int = 0                  # Daniell points (periodogram)
    axis: str = "period"             # period | frequency
    rednoise: bool = True
    confidence: float = 0.95
    band_short: float = 2.0          # every point: the band mapped
    band_long: float = 8.0
    area_weight: bool = True
    pc_mode: int = 1                 # cross with an EOF result
    nmax: int = 0                    # spherical harmonics: the largest n (0: the grid's)
    sph_of: str = "anomaly"          # spherical harmonics: anomaly | field
    wk_window: float = 96.0          # Wheeler–Kiladis: segment length (days)
    wk_step: float = 30.0            # a new segment every (days)
    wk_kmax: int = 15                # the wavenumbers shown
    wk_fmax: float = 0.5             # the frequencies shown (cycles per day)

    @classmethod
    def from_dict(cls, values) -> "SpectralOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.method = o.method if o.method in METHODS else "fft"
        o.of = o.of if o.of in ("mean", "field") else "mean"
        o.units = o.units if o.units in ("steps", "days", "months", "years") else "years"
        o.detrend = o.detrend if o.detrend in ("linear", "mean", "none") else "linear"
        o.window = o.window if o.window in ("hann", "hamming", "tukey", "none") else "hann"
        o.wavelet = o.wavelet if o.wavelet in WAVELETS else "morlet"
        o.axis = o.axis if o.axis in ("period", "frequency") else "period"
        o.segment, o.tapers, o.smooth = int(o.segment), int(o.tapers), int(o.smooth)
        o.nw, o.dj, o.confidence = float(o.nw), float(o.dj), float(o.confidence)
        o.band_short, o.band_long = float(o.band_short), float(o.band_long)
        o.pc_mode = max(1, int(o.pc_mode))
        o.nmax = max(0, int(o.nmax))
        o.sph_of = o.sph_of if o.sph_of in ("anomaly", "field") else "anomaly"
        o.wk_window, o.wk_step = float(o.wk_window), float(o.wk_step)
        o.wk_kmax, o.wk_fmax = max(1, int(o.wk_kmax)), float(o.wk_fmax)
        if o.wk_window <= 0 or o.wk_step <= 0 or o.wk_fmax <= 0:
            raise ValueError("the Wheeler–Kiladis segment, its step and the highest "
                             "frequency must be positive")
        if not 0.5 <= o.confidence < 1:
            raise ValueError("the confidence level must be between 0.5 and 1")
        return o


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def chi2_ppf(p: float, dof) -> np.ndarray:
    """The p quantile of χ² with `dof` degrees of freedom. Borrowed: scipy.stats.chi2."""
    from scipy.stats import chi2
    return chi2.ppf(p, np.asarray(dof, dtype=float))


def taper(name: str, n: int) -> np.ndarray:
    if name == "hann":
        return np.hanning(n) if n > 1 else np.ones(n)
    if name == "hamming":
        return np.hamming(n) if n > 1 else np.ones(n)
    if name == "tukey":                       # 10% cosine taper at each end
        w = np.ones(n)
        m = max(1, int(0.05 * n))
        ramp = 0.5 * (1 - np.cos(np.pi * np.arange(m) / m))
        w[:m], w[n - m:] = ramp, ramp[::-1]
        return w
    return np.ones(n)


def prepare(y: np.ndarray, how: str) -> np.ndarray:
    """Columns of `y` (steps × columns, no NaN) without their mean or linear trend."""
    if how == "none":
        return y
    if how == "mean":
        return y - y.mean(axis=0)
    t = np.arange(y.shape[0], dtype=float)
    t -= t.mean()
    slope = (t[:, None] * y).sum(axis=0) / (t * t).sum()
    return y - y.mean(axis=0) - t[:, None] * slope


def lag1(y: np.ndarray) -> np.ndarray:
    """Lag-1 autocorrelation of each column (mean removed)."""
    d = y - y.mean(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (d[1:] * d[:-1]).sum(axis=0) / (d * d).sum(axis=0)
    return np.clip(np.nan_to_num(r), -0.99, 0.99)


def ar1_spectrum(f: np.ndarray, r: float, var: float, dt: float) -> np.ndarray:
    """One-sided density of an AR(1) process with lag-1 autocorrelation `r`
    and variance `var`, sampled every `dt`, at frequencies `f` (Gilman et al.
    1963): 2·var·dt·(1 − r²) / (1 − 2r·cos(2πf·dt) + r²)."""
    return 2 * var * dt * (1 - r * r) / (1 - 2 * r * np.cos(2 * np.pi * f * dt) + r * r)


def _one_sided(P: np.ndarray, n: int) -> np.ndarray:
    P = P.copy()
    if n % 2 == 0:
        P[1:-1] *= 2
    else:
        P[1:] *= 2
    return P


def periodogram(y: np.ndarray, dt: float, window: str = "hann") -> Tuple[np.ndarray, np.ndarray]:
    """(frequency, one-sided density) of each column of `y` (steps × columns)."""
    n = y.shape[0]
    w = taper(window, n)
    X = np.fft.rfft(y * w[:, None], axis=0)
    P = (np.abs(X) ** 2) * dt / (w * w).sum()
    return np.fft.rfftfreq(n, dt), _one_sided(P, n)


def daniell(P: np.ndarray, m: int) -> np.ndarray:
    """A running mean of `m` (odd) neighbouring frequencies, along the first axis."""
    m = int(m) | 1
    if m <= 1:
        return P
    half = m // 2
    padded = np.pad(P, ((half, half),) + ((0, 0),) * (P.ndim - 1), mode="reflect")
    c = np.cumsum(padded, axis=0)
    c = np.concatenate([np.zeros((1,) + P.shape[1:]), c], axis=0)
    return (c[m:] - c[:-m]) / m


def _segments(n: int, seg: int) -> List[int]:
    step = max(1, seg // 2)
    return list(range(0, n - seg + 1, step))


def welch(y: np.ndarray, dt: float, seg: int, window: str = "hann",
          other: Optional[np.ndarray] = None):
    """Welch's average over 50%-overlapping segments of `seg` steps, each
    without its mean and tapered: (frequency, density of y, K) or, with
    `other`, (frequency, Pyy, Poo, Pyo cross, K)."""
    n = y.shape[0]
    seg = int(min(seg, n))
    starts = _segments(n, seg)
    w = taper(window, seg)
    scale = dt / (w * w).sum()
    Pyy = Poo = Pyo = 0.0
    for s in starts:
        a = y[s:s + seg]
        a = a - a.mean(axis=0)
        A = np.fft.rfft(a * w[:, None], axis=0)
        Pyy = Pyy + np.abs(A) ** 2
        if other is not None:
            b = other[s:s + seg]
            b = b - b.mean(axis=0)
            B = np.fft.rfft(b * w[:, None], axis=0)
            Poo = Poo + np.abs(B) ** 2
            Pyo = Pyo + A * np.conj(B)
    k = len(starts)
    f = np.fft.rfftfreq(seg, dt)
    if other is None:
        return f, _one_sided(Pyy * scale / k, seg), k
    return (f, _one_sided(Pyy * scale / k, seg), _one_sided(Poo * scale / k, seg),
            _one_sided(Pyo * scale / k, seg), k)


def welch_dof(k: int, window: str) -> float:
    """Degrees of freedom of a Welch estimate with `k` segments: Percival &
    Walden (1993, eq. 292b) for a Hann taper and 50% overlap, else 2k."""
    if window == "hann" and k > 1:
        return 36.0 * k * k / (19.0 * k - 1.0)
    return 2.0 * k


def dpss(n: int, nw: float, k: int) -> np.ndarray:
    """The first `k` discrete prolate spheroidal sequences (n × k, unit
    energy) for time-bandwidth `nw` (Percival & Walden 1993, section 8.3).
    Borrowed: scipy.signal.windows.dpss."""
    from scipy.signal.windows import dpss as sdpss
    return np.asarray(sdpss(n, nw, k, norm=2)).T.reshape(n, k)


def multitaper(y: np.ndarray, dt: float, nw: float, k: int) -> Tuple[np.ndarray, np.ndarray]:
    """(frequency, density): the average of `k` Slepian eigenspectra (Thomson 1982)."""
    n = y.shape[0]
    v = dpss(n, nw, k)
    P = 0.0
    for j in range(k):
        X = np.fft.rfft(y * v[:, j][:, None], axis=0)
        P = P + np.abs(X) ** 2
    return np.fft.rfftfreq(n, dt), _one_sided(P * dt / k, n)


# ---------------------------------------------------------------------------
# Wavelets (Torrence & Compo 1998)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Wavelet:
    name: str
    #: Fourier period / scale (T&C table 1).
    fourier_factor: float
    #: e-folding time / scale: the cone of influence (T&C table 1).
    efold: float
    #: C_delta, gamma, dj0 (T&C table 2) and the degrees of freedom of one
    #: point (2 for a complex wavelet, 1 for a real one; T&C section 4).
    cdelta: float
    gamma: float
    dj0: float
    dof: int


def _morlet(w0=6.0):
    return Wavelet("morlet", 4 * np.pi / (w0 + np.sqrt(2 + w0 * w0)), np.sqrt(2), 0.776,
                   2.32, 0.60, 2)


WAVELETS = {
    "morlet": _morlet(),
    "paul": Wavelet("paul", 4 * np.pi / (2 * 4 + 1), 1 / np.sqrt(2), 1.132, 1.17, 1.5, 2),
    "dog": Wavelet("dog", 2 * np.pi / np.sqrt(2 + 0.5), np.sqrt(2), 3.541, 1.43, 1.4, 1),
}


def _daughter(name: str, s: float, k: np.ndarray, dt: float) -> np.ndarray:
    """The wavelet's Fourier transform at scale `s` and angular frequencies
    `k`, normalised to unit energy: T&C table 1 and equation 6."""
    norm = np.sqrt(2 * np.pi * s / dt)
    sk = s * k
    pos = k > 0
    if name == "morlet":                     # ω0 = 6
        w0 = 6.0
        out = np.pi ** -0.25 * np.exp(-0.5 * (sk - w0) ** 2) * pos
    elif name == "paul":                     # m = 4
        m = 4
        c = 2 ** m / np.sqrt(m * math.factorial(2 * m - 1))
        out = c * np.where(pos, sk, 0.0) ** m * np.exp(-np.where(pos, sk, 0.0)) * pos
    else:                                    # DOG, m = 2
        m = 2
        c = -(1j ** m) / np.sqrt(math.gamma(m + 0.5))
        out = c * sk ** m * np.exp(-0.5 * sk ** 2)
    return norm * out


@dataclass
class WaveletResult:
    power: np.ndarray          # scales × steps
    period: np.ndarray         # in time units
    scale: np.ndarray
    coi: np.ndarray            # steps: the longest period free of edge effects
    signif: np.ndarray         # scales: the power significant at each period
    global_power: np.ndarray
    global_signif: np.ndarray
    lag1: float
    variance: float


def wavelet_transform(x: np.ndarray, dt: float, name: str = "morlet", dj: float = 0.125,
                      confidence: float = 0.95, red: bool = True) -> WaveletResult:
    """The continuous wavelet transform of series `x` (no NaN, mean removed):
    T&C equations 3–4 (in Fourier space, zero padded to a power of two), the
    scales of equations 9–10 (s0 = 2dt), the red-noise significance of
    equations 16–18 and the global spectrum's of equation 23."""
    wav = WAVELETS[name]
    n = x.size
    var = float(np.var(x))
    size = 1 << int(np.ceil(np.log2(n)))
    X = np.fft.fft(np.r_[x, np.zeros(size - n)])
    k = np.fft.fftfreq(size, dt) * 2 * np.pi
    s0 = 2 * dt
    J = int(np.floor(np.log2(n * dt / s0) / dj))
    scales = s0 * 2.0 ** (np.arange(J + 1) * dj)
    W = np.empty((scales.size, n), dtype=complex)
    for j, s in enumerate(scales):
        W[j] = np.fft.ifft(X * np.conj(_daughter(name, s, k, dt)))[:n]
    power = np.abs(W) ** 2
    period = wav.fourier_factor * scales
    idx = np.arange(n, dtype=float)
    # The cone of influence (T&C section 3g): at a distance t from an end, the
    # scale whose e-folding time is t, as a Fourier period.
    coi = wav.fourier_factor / wav.efold * dt * np.minimum(idx + 0.5, n - 0.5 - idx)
    alpha = float(lag1(x[:, None])[0]) if red else 0.0
    freq = dt / period
    pk = (1 - alpha ** 2) / (1 + alpha ** 2 - 2 * alpha * np.cos(2 * np.pi * freq))
    dof = wav.dof
    signif = var * pk * chi2_ppf(confidence, dof) / dof
    gpower = power.mean(axis=1)
    gdof = np.maximum(dof * np.sqrt(1 + (n * dt / (wav.gamma * scales)) ** 2), dof)
    gsignif = var * pk * chi2_ppf(confidence, gdof) / gdof
    return WaveletResult(power, period, scales, coi, signif, gpower, gsignif, alpha, var)


# ---------------------------------------------------------------------------
# The whole thing
# ---------------------------------------------------------------------------
@dataclass
class Spectrum:
    f: np.ndarray                    # cycles per unit
    psd: np.ndarray                  # (frequencies,) or (frequencies × columns)
    dof: float
    red: Optional[np.ndarray] = None
    conf: Optional[np.ndarray] = None
    notes: List[str] = field(default_factory=list)


def spectrum(y: np.ndarray, dt: float, opts: SpectralOptions) -> Spectrum:
    """The spectrum of each column of `y` (steps × columns, prepared) by
    `opts.method`, in cycles per time unit (`dt` in those units)."""
    n = y.shape[0]
    notes: List[str] = []
    if opts.method == "fft":
        f, P = periodogram(y, dt, opts.window)
        m = int(opts.smooth) | 1 if opts.smooth > 1 else 1
        if m > 1:
            P = daniell(P, m)
            notes.append(f"smoothed over {m} frequencies (Daniell)")
        dof = 2.0 * m
    elif opts.method == "welch":
        seg = min(int(opts.segment), n)
        if seg < 8:
            raise ValueError("segments of fewer than 8 steps")
        if seg == n:
            notes.append(f"one segment: the series is only {n} steps")
        f, P, k = welch(y, dt, seg, opts.window)
        dof = welch_dof(k, opts.window)
        notes.append(f"{k} segments of {seg} steps, overlapping by half")
    elif opts.method == "mtm":
        k = max(1, min(int(opts.tapers), int(2 * opts.nw) - 1 if opts.nw >= 1 else 1))
        if k != opts.tapers:
            notes.append(f"{k} tapers (at most 2·NW − 1)")
        f, P = multitaper(y, dt, opts.nw, k)
        dof = 2.0 * k
        notes.append(f"{k} Slepian tapers, NW = {opts.nw:g}")
    else:
        raise ValueError(f"{opts.method}: not a single spectrum")
    return Spectrum(f, P, dof, notes=notes)


def red_noise(y: np.ndarray, f: np.ndarray, dt: float, dof: float, confidence: float,
              weights: Optional[np.ndarray] = None) -> Tuple[np.ndarray, np.ndarray, float]:
    """(background, confidence level, lag-1 autocorrelation): the AR(1)
    spectrum of each column, weighted together."""
    r = lag1(y)
    var = y.var(axis=0)
    w = np.ones(y.shape[1]) if weights is None else np.asarray(weights, float)
    w = w / w.sum()
    red = np.zeros(f.size)
    for a in range(0, y.shape[1], 2000):
        b = min(y.shape[1], a + 2000)
        red += (ar1_spectrum(f[:, None], r[None, a:b], var[None, a:b], dt) * w[None, a:b]
                ).sum(axis=1)
    conf = red * chi2_ppf(confidence, dof) / dof
    return red, conf, float((w * r).sum())


def _fill(y: np.ndarray) -> Tuple[np.ndarray, int]:
    """Columns with gaps filled linearly; all-missing columns dropped by the caller."""
    from esdtools.tools.analysis.compute.filtering import _fill_gaps
    filled, _miss, gappy = _fill_gaps(y)
    return filled, gappy


def _unit_dt(dt_years: float, units: str) -> Tuple[float, str]:
    """The step in the chosen units, and the units' name."""
    if units == "steps":
        return 1.0, "steps"
    return dt_years / UNIT_YEARS[units], units


def run(da, time_dim: str, opts: SpectralOptions, other=None, other_name: str = "",
        var_name: str = "", lat_name: str = "", lon_name: str = "", units: str = "",
        label: str = "", source: str = "", xr=None, progress=QUIET):
    """The spectrum of DataArray `da`: (Dataset, FieldsResult). `other`:
    (values, times) of a second series, for the cross-spectrum."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    from esdtools.tools.analysis.compute.eof import remove_climatology
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a spectrum needs a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    if opts.method in ("sph", "wk"):
        return _run_space_time(da, time_dim, sp, opts, var_name, lat_name, lon_name, units,
                               label, source, xr, progress)
    values = read_values(da, time_dim, sp.dims, progress.part(0.0, 0.4), "the data")
    nt = values.shape[0]
    if nt < 16:
        raise ValueError(f"only {nt} steps: too few for a spectrum")
    times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    cal = F.calendar_of(times)
    dt_years, dnote = step_years(cal, nt)
    if dnote and opts.units != "steps":
        raise ValueError(dnote.replace(": periods in steps", "") + ": choose Periods in steps")
    dt, u = _unit_dt(dt_years, opts.units)
    notes: List[str] = []
    w_area = sp.weights() if opts.area_weight else np.ones(sp.shape)
    single = opts.of == "mean" or not sp.dims or opts.method in ("wavelet", "cross")
    if single and opts.of == "field" and sp.dims:
        notes.append(f"{'the wavelet' if opts.method == 'wavelet' else 'the cross-spectrum'} "
                     "is of the area mean")
    y = F.area_mean(values, w_area)[:, None] if single and sp.dims else values.reshape(nt, -1)
    if opts.deseason:
        months = slicing._months(times) if times is not None else None
        if months is not None and dt_years < 0.9:
            y = remove_climatology(y, months, "monthly")
            notes.append("the seasonal cycle removed first")
    keep_cols = np.isfinite(y).any(axis=0)
    yk, gappy = _fill(y[:, keep_cols])
    if gappy:
        notes.append(f"gaps filled linearly at {gappy} point(s)")
    yk = prepare(yk, opts.detrend)
    if opts.detrend != "none":
        notes.append({"linear": "linear trend removed", "mean": "mean removed"}[opts.detrend])
    name = var_name or "field"
    sname = step_name(dt_years) if not dnote else "step"
    labels = F.short_labels([t.text for t in dm.format_time_values(times)]) \
        if times is not None else []
    progress.set(0.45, "The spectrum")

    if opts.method == "wavelet":
        return _run_wavelet(yk[:, 0], dt, u, opts, notes, labels, times, da, time_dim, name,
                            label, units, source, xr, progress, sname)
    if opts.method == "cross":
        return _run_cross(yk[:, 0], dt, u, opts, notes, other, other_name, times, da,
                          time_dim, name, label, units, source, xr, progress, sname)

    # Periodogram, Welch, multitaper: of each column, in chunks.
    ncol = yk.shape[1]
    wk = (w_area.reshape(-1)[keep_cols] if not single else np.ones(1))
    psd_mean = None
    band_frac = np.full(ncol, np.nan)
    total = 0.0
    sp_first = None
    for a in range(0, ncol, CHUNK):
        b = min(ncol, a + CHUNK)
        s = spectrum(yk[:, a:b], dt, opts)
        sp_first = sp_first or s
        part = (s.psd * wk[a:b][None, :]).sum(axis=1)
        psd_mean = part if psd_mean is None else psd_mean + part
        total += wk[a:b].sum()
        if not single:
            lo, hi = sorted((opts.band_short, opts.band_long))
            with np.errstate(divide="ignore"):
                per = np.where(s.f > 0, 1.0 / np.where(s.f > 0, s.f, 1), np.inf)
            inband = (per >= lo) & (per <= hi)
            with np.errstate(invalid="ignore", divide="ignore"):
                band_frac[a:b] = s.psd[inband].sum(axis=0) / s.psd[1:].sum(axis=0)
        progress.set(0.45 + 0.4 * b / ncol, f"The spectrum: {b} of {ncol} points")
    s = sp_first
    psd = psd_mean / total
    notes = notes + s.notes
    f = s.f
    red = conf = None
    r1 = None
    if opts.rednoise:
        red, conf, r1 = red_noise(yk, f, dt, s.dof, opts.confidence, wk)
    return _finish_spectrum(f, psd, red, conf, r1, s.dof, band_frac, keep_cols, single, sp,
                            opts, notes, u, name, label, units, source, xr, progress, sname,
                            y, w_area, labels)


def _period_axis(f: np.ndarray, opts: SpectralOptions):
    ok = f > 0
    if opts.axis == "period":
        return ok, 1.0 / f[ok]
    return ok, f[ok]


def _finish_spectrum(f, psd, red, conf, r1, dof, band_frac, keep_cols, single, sp, opts,
                     notes, u, name, label, units, source, xr, progress, sname, y, w_area,
                     labels):
    method = {"fft": "Periodogram", "welch": "Welch", "mtm": "Multitaper"}[opts.method]
    peak = int(np.argmax(np.where(f > 0, psd, -np.inf)))
    summary = (f"{method} spectrum of {'the area mean' if single else 'every point, averaged'}"
               f" (one step: a {sname}); peak at a period of {F.fmt(1 / f[peak], 3)} {u}; "
               f"{dof:.3g} degrees of freedom")
    if r1 is not None:
        above = np.flatnonzero((f > 0) & (psd > conf))
        summary += (f"; red-noise lag-1 autocorrelation {r1:.2f}; "
                    f"{above.size} frequencies above the {100 * opts.confidence:g}% level")
    if notes:
        summary += "; " + "; ".join(notes)
    pu = f"({units})²" if units else "variance"
    funit = f"cycles per {u[:-1] if u.endswith('s') else u}"
    data_vars: Dict[str, Any] = {
        "psd": (("frequency",), psd, {"long_name": f"{method} spectral density of "
                                                   f"{label or name}",
                                     "units": f"{pu} per ({funit})"}),
        "period": (("frequency",), np.where(f > 0, 1 / np.where(f > 0, f, 1), np.inf),
                   {"units": u, "long_name": "period"}),
    }
    if red is not None:
        data_vars["rednoise"] = (("frequency",), red, {"long_name": "AR(1) red-noise "
                                                                    "background",
                                                       "units": f"{pu} per ({funit})"})
        data_vars["confidence"] = (("frequency",), conf, {
            "long_name": f"{100 * opts.confidence:g}% confidence level of the red noise",
            "units": f"{pu} per ({funit})"})
    coords: Dict[str, Any] = {"frequency": ("frequency", f, {"units": funit,
                                                             "long_name": "frequency"})}
    if not single:
        frac = np.full(keep_cols.size, np.nan)
        frac[keep_cols] = band_frac
        coords.update(sp.coords)
        lo, hi = sorted((opts.band_short, opts.band_long))
        data_vars["band_fraction"] = (tuple(sp.dims), frac.reshape(sp.shape), {
            "long_name": f"Share of the variance at periods of {lo:g} to {hi:g} {u}",
            "units": "1"})
    ds = xr.Dataset(data_vars, coords=coords, attrs=_attrs(opts, label, name, source,
                                                           summary, method))
    ok, x = _period_axis(f, opts)
    lines = []
    if red is not None:
        lines = [(red[ok], "red noise"), (conf[ok], f"{100 * opts.confidence:g}%")]
    plots = [F.Plot(f"{method} spectrum of {label or name}", "xy", psd[ok], label=f"{pu} per "
                    f"({funit})", x=x, x_title=f"Period ({u})" if opts.axis == "period"
                    else f"Frequency ({funit})", log_x=True, log_y=True, lines=lines)]
    if single:
        plots.append(F.Plot("The series (as analysed)", "series", y[:, 0], label=units,
                            x_labels=labels))
    elif len(sp.dims) == 2:
        frac = np.full(keep_cols.size, np.nan)
        frac[keep_cols] = band_frac
        lo, hi = sorted((opts.band_short, opts.band_long))
        plots.append(F.Plot(f"Share of the variance at {lo:g}–{hi:g} {u}", "map",
                            frac.reshape(sp.shape), label="fraction"))
    progress.set(1.0, "Spectrum done")
    return ds, F.FieldsResult(plots, sp.lon, sp.lat, summary)


def _attrs(opts, label, name, source, summary, method):
    refs = {"sph": "Holmes and Featherstone (2002), J. Geodesy 76, 279-299 (the Legendre "
                   "functions)",
            "wk": "Wheeler and Kiladis (1999), J. Atmos. Sci. 56, 374-399; Matsuno (1966), "
                  "J. Meteor. Soc. Japan 44, 25-43",
            "welch": "Welch (1967), IEEE Trans. Audio Electroacoust. 15, 70-73",
            "mtm": "Thomson (1982), Proc. IEEE 70, 1055-1096",
            "wavelet": "Torrence and Compo (1998), Bull. Amer. Meteor. Soc. 79, 61-78",
            "cross": "Welch (1967); Thompson and Emery (2014), section 5.8"}
    red = "; red noise: Gilman et al. (1963), J. Atmos. Sci. 20, 182-184" \
        if opts.rednoise else ""
    return {"title": f"{method} of {label or name}", "source": source,
            "history": f"Climate Analysis (Plot Studio): spectral analysis, {method}",
            "references": refs.get(opts.method, "") + red,
            "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
            "summary": summary}


def _run_wavelet(x, dt, u, opts, notes, labels, times, da, time_dim, name, label, units,
                 source, xr, progress, sname):
    progress.set(0.5, "The wavelet transform")
    res = wavelet_transform(x, dt, opts.wavelet, opts.dj, opts.confidence, opts.rednoise)
    ratio = res.power / res.signif[:, None]
    inside = res.period[:, None] <= res.coi[None, :]
    sig_share = 100.0 * np.mean((ratio > 1) & inside) if inside.any() else 0.0
    wname = {"morlet": "Morlet", "paul": "Paul", "dog": "DOG"}[opts.wavelet]
    gpeak = int(np.argmax(res.global_power))
    summary = (f"{wname} wavelet power of the area mean (one step: a {sname}), "
               f"{res.period.size} periods from {F.fmt(res.period[0], 3)} to "
               f"{F.fmt(res.period[-1], 3)} {u}; global peak at {F.fmt(res.period[gpeak], 3)} "
               f"{u}; significant (red noise, lag-1 {res.lag1:.2f}, "
               f"{100 * opts.confidence:g}%) at {sig_share:.0f}% of the points inside the "
               "cone of influence")
    if notes:
        summary += "; " + "; ".join(notes)
    coords: Dict[str, Any] = {"period": ("period", res.period, {"units": u,
                                                                "long_name": "period"})}
    tc = F.time_coord(da, time_dim)
    tdim = time_dim if tc is not None else "step"
    if tc is not None:
        coords[time_dim] = tc
    pu = f"({units})²" if units else "variance"
    data_vars = {
        "power": (("period", tdim), res.power, {"long_name": f"{wname} wavelet power",
                                                "units": pu}),
        "significance": (("period", tdim), ratio, {
            "long_name": f"Power over the {100 * opts.confidence:g}% red-noise level "
                         "(above 1: significant)", "units": "1"}),
        "coi": ((tdim,), res.coi, {"long_name": "Cone of influence: the longest period "
                                                "free of edge effects", "units": u}),
        "global_power": (("period",), res.global_power, {"long_name": "Global wavelet "
                                                                      "spectrum",
                                                         "units": pu}),
        "global_signif": (("period",), res.global_signif, {
            "long_name": f"{100 * opts.confidence:g}% level of the global spectrum",
            "units": pu}),
    }
    ds = xr.Dataset(data_vars, coords=coords, attrs=_attrs(opts, label, name, source,
                                                           summary, f"{wname} wavelet"))
    plots = [F.Plot(f"{wname} wavelet power\ncontour: {100 * opts.confidence:g}% "
                    "significant; hatched: edge effects", "scalogram", res.power,
                    label=pu, y=res.period, x_labels=labels, y_title=f"Period ({u})",
                    hatch=ratio, lines=[(res.coi, "cone of influence")]),
             F.Plot("Global wavelet spectrum", "xy", res.global_power, label=pu,
                    x=res.period, x_title=f"Period ({u})", log_x=True, log_y=True,
                    lines=[(res.global_signif, f"{100 * opts.confidence:g}%")]),
             F.Plot("The series (as analysed)", "series", x, label=units, x_labels=labels)]
    progress.set(1.0, "Wavelet done")
    return ds, F.FieldsResult(plots, None, None, summary)


def _run_cross(x, dt, u, opts, notes, other, other_name, times, da, time_dim, name, label,
               units, source, xr, progress, sname):
    from esdtools.tools.analysis.compute.regression import align
    if other is None:
        raise ValueError("the cross-spectrum needs a second series (Second input)")
    ov, ot = other
    fi, oi, how = align(times, ot)
    a = x[fi]
    b = np.asarray(ov, dtype=float)[oi]
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    if a.size < 16:
        raise ValueError(f"only {a.size} steps in common")
    b = prepare(b[:, None] - np.nanmean(b), opts.detrend)[:, 0]
    seg = min(int(opts.segment), a.size)
    f, Paa, Pbb, Pab, k = welch(a[:, None], dt, seg, opts.window, b[:, None])
    Paa, Pbb, Pab = Paa[:, 0], Pbb[:, 0], Pab[:, 0]
    with np.errstate(invalid="ignore", divide="ignore"):
        coh = np.abs(Pab) ** 2 / (Paa * Pbb)
    phase = np.degrees(np.angle(Pab))
    crit = 1 - (1 - opts.confidence) ** (1 / (k - 1)) if k > 1 else np.nan
    notes = notes + [f"matched {how}: {a.size} steps", f"{k} segments of {seg} steps"]
    if k < 2:
        notes.append("one segment: the coherence is 1 everywhere; shorten the segments")
    okf = f > 0
    sig = np.flatnonzero(okf & (coh > crit)) if np.isfinite(crit) else np.array([], int)
    summary = (f"Cross-spectrum of {label or name} with {other_name} (one step: a {sname}); "
               f"the coherence² significant at {100 * opts.confidence:g}% above "
               f"{F.fmt(crit, 3)}: at {sig.size} of {int(okf.sum())} frequencies; "
               "phase positive: the first leads")
    if notes:
        summary += "; " + "; ".join(notes)
    funit = f"cycles per {u[:-1] if u.endswith('s') else u}"
    pu = f"({units})²" if units else "variance"
    data_vars = {
        "coherence": (("frequency",), coh, {"long_name": "Squared coherence", "units": "1"}),
        "phase": (("frequency",), phase, {"long_name": "Phase (positive: the first leads)",
                                          "units": "degrees"}),
        "psd_1": (("frequency",), Paa, {"long_name": f"Spectral density of {label or name}",
                                        "units": f"{pu} per ({funit})"}),
        "psd_2": (("frequency",), Pbb, {"long_name": f"Spectral density of {other_name}",
                                        "units": f"(its units)² per ({funit})"}),
        "cospectrum": (("frequency",), Pab.real, {
            "long_name": "Co-spectrum", "units": f"({units or 'the first'} × the second's "
                                                 f"units) per ({funit})"}),
        "quadrature": (("frequency",), -Pab.imag, {
            "long_name": "Quadrature spectrum", "units": f"({units or 'the first'} × the "
                                                         f"second's units) per ({funit})"}),
        "period": (("frequency",), np.where(okf, 1 / np.where(okf, f, 1), np.inf),
                   {"units": u, "long_name": "period"}),
    }
    ds = xr.Dataset(data_vars, coords={"frequency": ("frequency", f, {
                        "units": funit, "long_name": "frequency"})},
                    attrs=_attrs(opts, label, name, source, summary, "Cross-spectrum")
                    | {"coherence_significant_above": float(crit)})
    ok, xaxis = _period_axis(f, opts)
    xt = f"Period ({u})" if opts.axis == "period" else f"Frequency ({funit})"
    plots = [F.Plot(f"Squared coherence with {other_name}", "xy", coh[ok], label="coherence²",
                    x=xaxis, x_title=xt, log_x=True,
                    lines=[(np.full(int(ok.sum()), crit), f"{100 * opts.confidence:g}%")]
                    if np.isfinite(crit) else []),
             F.Plot("Phase (positive: the first leads)", "xy", phase[ok], label="degrees",
                    x=xaxis, x_title=xt, log_x=True),
             F.Plot("The two spectra", "xy", Paa[ok], label=f"{pu} per ({funit})", x=xaxis,
                    x_title=xt, log_x=True, log_y=True, lines=[(Pbb[ok], other_name)])]
    progress.set(1.0, "Cross-spectrum done")
    return ds, F.FieldsResult(plots, None, None, summary)


# ---------------------------------------------------------------------------
# Spectra in space: spherical harmonics and Wheeler–Kiladis (space_time.py)
# ---------------------------------------------------------------------------
def _lat_lon_grid(da, time_dim: str, lat_name: str, lon_name: str, progress):
    """(values (steps, lat, lon), lat, lon) of a field on a regular grid."""
    coords = getattr(da, "coords", {})
    if not lat_name or not lon_name or lat_name not in coords or lon_name not in coords:
        raise ValueError("this spectrum needs latitude and longitude")
    la, lo = da[lat_name], da[lon_name]
    if len(la.dims) != 1 or len(lo.dims) != 1 or la.dims[0] == lo.dims[0]:
        raise ValueError("this spectrum needs a regular latitude–longitude grid (regrid "
                         "it first: Regridding)")
    ydim, xdim = la.dims[0], lo.dims[0]
    extra = [d for d in da.dims if d not in (time_dim, ydim, xdim)]
    if extra:
        sizes = ", ".join(f"{d} ({int(da.sizes[d])})" for d in extra)
        if any(int(da.sizes[d]) > 1 for d in extra):
            raise ValueError(f"choose one value of {sizes} first (a level, say)")
        da = da.isel({d: 0 for d in extra})
    if time_dim and time_dim in da.dims:
        vals = read_values(da, time_dim, (ydim, xdim), progress, "the data")
    else:
        vals = np.asarray(da.transpose(ydim, xdim).values, dtype=float)[None]
    return vals, np.asarray(la.values, dtype=float), np.asarray(lo.values, dtype=float)


def _run_space_time(da, time_dim, sp, opts, var_name, lat_name, lon_name, units, label,
                    source, xr, progress):
    from esdtools.core import data_model as dm
    from esdtools.tools.analysis.compute import space_time as ST
    name = var_name or "field"
    values, lat, lon = _lat_lon_grid(da, time_dim, lat_name, lon_name,
                                     progress.part(0.0, 0.4))
    times = np.asarray(da[time_dim].values) \
        if time_dim and time_dim in getattr(da, "coords", {}) else None
    pu = f"({units})²" if units else "variance"
    if opts.method == "sph":
        notes = []
        if opts.sph_of == "anomaly" and values.shape[0] > 1:
            values = values - np.nanmean(values, axis=0)
            notes.append("of the departures from the time mean")
        progress.set(0.45, "Spherical harmonics")
        n, E = ST.sph_power(values, lat, lon, opts.nmax or None)
        mean = E.mean(axis=0)
        if not np.isfinite(values).all():
            notes.append("missing values filled with each step's mean")
        top = 1 + int(np.argmax(mean[1:])) if mean.size > 1 else 0
        summary = (f"Spherical-harmonic power spectrum of {label or name}, n = 0 to {n[-1]} "
                   f"({values.shape[0]} step(s), averaged); the most variance at n = {top} "
                   f"(a wavelength of about {F.fmt(ST.wavelength_km(top), 3)} km); the sum "
                   f"over n is the mean square over the sphere, {F.fmt(mean.sum(), 4)}")
        if notes:
            summary += "; " + "; ".join(notes)
        coords: Dict[str, Any] = {"n": ("n", n, {"long_name": "total wavenumber",
                                                 "units": "1"})}
        dvars: Dict[str, Any] = {
            "power": (("n",), mean, {"long_name": f"Spherical-harmonic power of "
                                                  f"{label or name} (mean over steps)",
                                     "units": pu}),
            "wavelength": (("n",), ST.wavelength_km(n), {"long_name": "about 2πa/√(n(n+1))",
                                                        "units": "km"}),
        }
        tc = F.time_coord(da, time_dim) if time_dim in da.dims else None
        if E.shape[0] > 1:
            tdim = time_dim if tc is not None else "step"
            if tc is not None:
                coords[time_dim] = tc
            dvars["power_t"] = ((tdim, "n"), E, {"long_name": "Spherical-harmonic power, "
                                                              "each step", "units": pu})
        ds = xr.Dataset(dvars, coords=coords, attrs=_attrs(opts, label, name, source,
                                                           summary, "Spherical harmonics"))
        pos = n > 0
        plots = [F.Plot(f"Spherical-harmonic spectrum of {label or name}", "xy", mean[pos],
                        label=pu, x=n[pos], x_title="Total wavenumber n", log_x=True,
                        log_y=True)]
        if E.shape[0] > 1:
            labels = F.short_labels([t.text for t in dm.format_time_values(times)]) \
                if times is not None else []
            total = E[:, 1:].sum(axis=1)
            plots.append(F.Plot("Variance (n ≥ 1) through time", "series", total, label=pu,
                                x_labels=labels))
        progress.set(1.0, "Spherical harmonics done")
        return ds, F.FieldsResult(plots, None, None, summary)

    # Wheeler–Kiladis
    cal = F.calendar_of(times)
    dt_years, dnote = step_years(cal, values.shape[0])
    if times is None or dnote:
        raise ValueError("the wavenumber–frequency spectrum needs dates (daily data)")
    dt_days = dt_years * 365.25
    progress.set(0.45, "The wavenumber–frequency spectrum")
    r = ST.wk_spectrum(values, lat, lon, dt_days, opts.wk_window, opts.wk_step)
    k, f = r["k"], r["freq"]
    ks = np.abs(k) <= opts.wk_kmax
    fs = f <= opts.wk_fmax
    with np.errstate(invalid="ignore", divide="ignore"):
        rs = r["sym"] / r["background"]
        ra = r["asym"] / r["background"]
    sub = np.ix_(fs, ks)
    ksub, fsub = k[ks], f[fs]
    i, j = np.unravel_index(np.nanargmax(np.where(np.isfinite(rs[sub]), rs[sub], -1)),
                            rs[sub].shape)
    summary = (f"Wavenumber–frequency spectrum of {label or name} (Wheeler & Kiladis 1999): "
               f"{int(r['segments'])} segments of {opts.wk_window:g} days, a new one every "
               f"{opts.wk_step:g}; {r['latitudes'].size} latitude pairs from the equator to "
               f"{F.fmt(r['latitudes'].max(), 3)}°; the symmetric part's strongest peak over "
               f"the background at wavenumber {ksub[j]:+g}, {F.fmt(fsub[i], 3)} cycles per day "
               f"(a period of {F.fmt(1 / fsub[i], 3)} days); eastward: positive wavenumbers; "
               f"dispersion curves for equivalent depths of "
               f"{', '.join(f'{h:g}' for h in ST.DEPTHS)} m")
    coords = {"frequency": ("frequency", f, {"units": "cycles per day",
                                             "long_name": "frequency"}),
              "wavenumber": ("wavenumber", k, {"long_name": "zonal wavenumber (eastward > 0)",
                                               "units": "1"})}
    dims2 = ("frequency", "wavenumber")
    dvars = {
        "power_sym": (dims2, r["sym"], {"long_name": "Power, the part symmetric about the "
                                                     "equator", "units": pu}),
        "power_asym": (dims2, r["asym"], {"long_name": "Power, the antisymmetric part",
                                          "units": pu}),
        "background": (dims2, r["background"], {"long_name": "Background (smoothed 1-2-1)",
                                                "units": pu}),
        "ratio_sym": (dims2, rs, {"long_name": "Symmetric power over the background",
                                  "units": "1"}),
        "ratio_asym": (dims2, ra, {"long_name": "Antisymmetric power over the background",
                                   "units": "1"}),
    }
    ds = xr.Dataset(dvars, coords=coords, attrs=_attrs(opts, label, name, source, summary,
                                                       "Wavenumber-frequency spectrum"))
    curves = ST.dispersion_curves(kmax=float(opts.wk_kmax))

    def section(title, vals, which, log=False, ratio=False):
        v = vals[sub]
        if log:
            with np.errstate(divide="ignore", invalid="ignore"):
                v = np.log10(np.where(v > 0, v, np.nan))
        lines = [(np.asarray(x), np.asarray(y), lab) for x, y, lab in curves[which]] \
            if which else []
        return F.Plot(title, "section", v, label="ratio" if ratio else f"log₁₀ {pu}",
                      x=ksub, y=fsub, x_title="Zonal wavenumber (eastward > 0)",
                      y_title="Frequency (cycles per day)", curves=lines,
                      vmin=1.0 if ratio else None,
                      vmax=float(max(1.5, np.nanpercentile(v, 99.5))) if ratio else None)
    plots = [section("Symmetric over the background", rs, "sym", ratio=True),
             section("Antisymmetric over the background", ra, "asym", ratio=True),
             section("Symmetric power", r["sym"], "", log=True),
             section("Antisymmetric power", r["asym"], "", log=True),
             section("Background", r["background"], "", log=True)]
    progress.set(1.0, "Wavenumber–frequency spectrum done")
    return ds, F.FieldsResult(plots, None, None, summary)
