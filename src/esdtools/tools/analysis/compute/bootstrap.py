"""
bootstrap.py

Confidence intervals by resampling the time steps (no Qt).

At every grid point (or of a series) a statistic is worked out on many
resamples of the steps, the same resamples for every point (so the spatial
pattern of the uncertainty is kept):

    mean, std          of the field
    trend              its least-squares slope per decade (per step when the
                       dates aren't known)
    correlation        with a predictor series (the second card)
    regression         the slope on that series, per unit of it
    difference         of the means: the field's minus a second input's (a
                       field on the same grid, or a series); the two are
                       resampled independently (the two-sample bootstrap,
                       Efron & Tibshirani 1993, An Introduction to the
                       Bootstrap, Chapman & Hall, section 8.3)

Resampling: single steps ("iid"); fixed, non-overlapping blocks; moving
blocks (any start); or the stationary bootstrap (blocks of random,
geometrically distributed length; Politis & Romano 1994). Blocks keep the
autocorrelation inside them; their length can come from the lag-1
autocorrelation (an AR(1) rule, n^(1/3) (2r/(1−r²))^(2/3), Politis & White
2004's flavour), the median over the points.

Intervals: percentile; basic (2θ̂ − the upper and lower quantiles); BCa, with
the bias from the share of resamples below θ̂ and the acceleration from the
jackknife (Efron 1987).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
from scipy.stats import norm

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET, read_values

STATISTICS = {"mean": "Mean", "std": "Standard deviation", "trend": "Linear trend",
              "difference": "Difference of means", "correlation": "Correlation",
              "regression": "Regression slope"}
#: Statistics with a predictor series (the second card).
WITH_SERIES = ("correlation", "regression")
#: At most this many numbers (resamples × points) in memory at once.
CHUNK = 20_000_000


@dataclass
class BootstrapOptions:
    statistic: str = "mean"
    scheme: str = "moving"            # iid | block | moving | stationary
    auto_block: bool = True
    block: int = 12
    samples: int = 1000
    confidence: float = 0.95
    interval: str = "percentile"      # percentile | bca | basic
    seed: int = 0

    @classmethod
    def from_dict(cls, values):
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.samples = int(np.clip(int(o.samples), 50, 100000))
        o.block = max(1, int(o.block))
        o.confidence = float(np.clip(float(o.confidence), 0.5, 0.999))
        o.seed = int(o.seed)
        if o.statistic not in STATISTICS:
            o.statistic = "mean"
        return o


# ---------------------------------------------------------------------------
# The statistic, for many resamples at once
# ---------------------------------------------------------------------------
def statistic(y: np.ndarray, kind: str, t: Optional[np.ndarray] = None,
              x: Optional[np.ndarray] = None) -> np.ndarray:
    """`kind` of each column of `y` (steps × points; NaN left out). `t`: the
    steps' times (trend); `x`: the predictor on the same steps."""
    ok = np.isfinite(y)
    n = ok.sum(axis=0).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"), F._quiet_nan():
        my = np.where(ok, y, 0.0).sum(axis=0) / n
        if kind == "mean":
            return my
        dy = np.where(ok, y - my, 0.0)
        if kind == "std":
            return np.sqrt((dy * dy).sum(axis=0) / (n - 1))
        other = t if kind == "trend" else x
        if other is None:
            raise ValueError(f"the {STATISTICS.get(kind, kind).lower()} needs "
                             + ("the dates" if kind == "trend" else "a predictor series"))
        o = np.broadcast_to(np.asarray(other, dtype=float)[:, None], y.shape)
        ok2 = ok & np.isfinite(o)
        n2 = ok2.sum(axis=0).astype(float)
        mo = np.where(ok2, o, 0.0).sum(axis=0) / n2
        my2 = np.where(ok2, y, 0.0).sum(axis=0) / n2
        do = np.where(ok2, o - mo, 0.0)
        dy2 = np.where(ok2, y - my2, 0.0)
        sxy, sxx = (do * dy2).sum(axis=0), (do * do).sum(axis=0)
        if kind in ("trend", "regression"):
            return sxy / sxx
        if kind == "correlation":
            return sxy / np.sqrt(sxx * (dy2 * dy2).sum(axis=0))
    raise ValueError(f"unknown statistic {kind!r}")


# ---------------------------------------------------------------------------
# Resamples
# ---------------------------------------------------------------------------
def lag1(y: np.ndarray) -> float:
    """The median lag-1 autocorrelation of the columns of `y`."""
    a, b = y[:-1], y[1:]
    ok = np.isfinite(a) & np.isfinite(b)
    with np.errstate(invalid="ignore", divide="ignore"), F._quiet_nan():
        ma = np.where(ok, a, 0).sum(0) / ok.sum(0)
        mb = np.where(ok, b, 0).sum(0) / ok.sum(0)
        da, db = np.where(ok, a - ma, 0), np.where(ok, b - mb, 0)
        r = (da * db).sum(0) / np.sqrt((da * da).sum(0) * (db * db).sum(0))
    r = r[np.isfinite(r)]
    return float(np.median(r)) if r.size else 0.0


def auto_block_length(n: int, r1: float) -> int:
    """A block length for AR(1)-like data with lag-1 autocorrelation r1."""
    r = float(np.clip(r1, 0.0, 0.95))
    if r <= 0.0:
        return 1
    length = n ** (1.0 / 3.0) * (2.0 * r / (1.0 - r * r)) ** (2.0 / 3.0)
    return int(np.clip(round(length), 1, max(1, n // 2)))


def resample_indices(n: int, scheme: str, block: int, rng) -> np.ndarray:
    """One resample of the steps 0..n−1."""
    block = max(1, min(int(block), n))
    if scheme == "iid" or block == 1:
        return rng.integers(0, n, n)
    if scheme == "block":
        starts = np.arange(0, n - block + 1, block)
        picks = rng.choice(starts, int(math.ceil(n / block)))
        return np.concatenate([np.arange(s, s + block) for s in picks])[:n]
    if scheme == "stationary":
        out = np.empty(n, dtype=int)
        i = int(rng.integers(0, n))
        p = 1.0 / block
        for k in range(n):
            out[k] = i
            i = int(rng.integers(0, n)) if rng.random() < p else (i + 1) % n
        return out
    # moving blocks
    starts = rng.integers(0, n - block + 1, int(math.ceil(n / block)))
    return np.concatenate([np.arange(s, s + block) for s in starts])[:n]


# ---------------------------------------------------------------------------
# The whole thing
# ---------------------------------------------------------------------------
@dataclass
class BootstrapResult:
    estimate: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    samples: Optional[np.ndarray]       # (resamples,) for a single series
    block: int
    notes: List[str]


def _block(y: np.ndarray, opts: BootstrapOptions) -> int:
    n = y.shape[0]
    if opts.scheme == "iid":
        return 1
    block = auto_block_length(n, lag1(y)) if opts.auto_block else int(opts.block)
    return max(1, min(block, n // 2 or 1))


def solve(y: np.ndarray, opts: BootstrapOptions, t: Optional[np.ndarray] = None,
          x: Optional[np.ndarray] = None, progress=QUIET,
          y2: Optional[np.ndarray] = None) -> BootstrapResult:
    """`y`: steps × points (a series: steps × 1). `y2`: the second sample
    for the difference of means (steps₂ × points, or steps₂ × 1 for a
    series taken away everywhere), resampled on its own."""
    n, m = y.shape
    if n < 4:
        raise ValueError("too few steps to resample")
    notes: List[str] = []
    rng = np.random.default_rng(None if opts.seed == 0 else opts.seed)
    block = _block(y, opts)
    if opts.scheme != "iid":
        notes.append(f"blocks of {block} step{'s' if block != 1 else ''}")
    B = opts.samples
    if opts.statistic == "difference":
        if y2 is None:
            raise ValueError("the difference of means needs a second input (the card above)")
        if y2.shape[0] < 4:
            raise ValueError("too few steps in the second input to resample")
        return _solve_difference(y, y2, opts, rng, block, notes, progress)
    est = statistic(y, opts.statistic, t, x)
    idx = [resample_indices(n, opts.scheme, block, rng) for _ in range(B)]
    alpha = (1.0 - opts.confidence) / 2.0
    lower = np.full(m, np.nan)
    upper = np.full(m, np.nan)
    chunk = max(1, CHUNK // max(B, 1))
    keep_samples = None
    for a in range(0, m, chunk):
        b = min(m, a + chunk)
        yy = y[:, a:b]
        stats = np.empty((B, b - a))
        for k, ix in enumerate(idx):
            stats[k] = statistic(yy[ix], opts.statistic,
                                 None if t is None else t[ix], None if x is None else x[ix])
            if k % 50 == 0:
                progress.set((a + (b - a) * k / B) / m, f"Resampling: {k} of {B}")
        e = est[a:b]
        if opts.interval == "bca" and n <= 3000:
            with np.errstate(invalid="ignore"), F._quiet_nan():
                below = np.mean(stats < e, axis=0)
            z0 = norm.ppf(np.clip(below, 1e-6, 1 - 1e-6))
            jack = np.empty((n, b - a))
            for i in range(n):
                keep = np.r_[0:i, i + 1:n]
                jack[i] = statistic(yy[keep], opts.statistic,
                                    None if t is None else t[keep],
                                    None if x is None else x[keep])
            d = np.nanmean(jack, axis=0) - jack
            with np.errstate(invalid="ignore", divide="ignore"):
                acc = (d ** 3).sum(0) / (6.0 * ((d ** 2).sum(0)) ** 1.5)
            acc = np.nan_to_num(acc)
            za, zb = norm.ppf(alpha), norm.ppf(1 - alpha)
            cdf = norm.cdf
            a1 = cdf(z0 + (z0 + za) / (1 - acc * (z0 + za)))
            a2 = cdf(z0 + (z0 + zb) / (1 - acc * (z0 + zb)))
            for j in range(b - a):
                col = stats[:, j][np.isfinite(stats[:, j])]
                if col.size:
                    lower[a + j] = np.quantile(col, a1[j])
                    upper[a + j] = np.quantile(col, a2[j])
        else:
            if opts.interval == "bca":
                notes.append("BCa needs a jackknife of every step: too many steps, "
                             "percentile intervals instead")
            with np.errstate(invalid="ignore"), F._quiet_nan():
                lo = np.nanquantile(stats, alpha, axis=0)
                hi = np.nanquantile(stats, 1 - alpha, axis=0)
            if opts.interval == "basic":
                lo, hi = 2 * e - hi, 2 * e - lo
            lower[a:b], upper[a:b] = lo, hi
        if m == 1:
            keep_samples = stats[:, 0]
    progress.set(1.0, "Resampling done")
    return BootstrapResult(est, lower, upper, keep_samples, block, notes)


def _solve_difference(y, y2, opts, rng, block, notes, progress) -> BootstrapResult:
    """The mean of `y` minus the mean of `y2`, each resampled on its own
    (blocks for each from its own autocorrelation); percentile or basic
    intervals."""
    n, m = y.shape
    n2 = y2.shape[0]
    block2 = _block(y2, opts)
    if opts.scheme != "iid":
        notes.append(f"the second input in blocks of {block2} step{'s' if block2 != 1 else ''}")
    if opts.interval == "bca":
        notes.append("BCa is not offered for a difference of two samples: percentile "
                     "intervals instead")
    est = statistic(y, "mean") - statistic(y2, "mean")
    B = opts.samples
    idx = [resample_indices(n, opts.scheme, block, rng) for _ in range(B)]
    idx2 = [resample_indices(n2, opts.scheme, block2, rng) for _ in range(B)]
    alpha = (1.0 - opts.confidence) / 2.0
    lower = np.full(m, np.nan)
    upper = np.full(m, np.nan)
    chunk = max(1, CHUNK // max(B, 1))
    keep_samples = None
    per_point = y2.shape[1] == m and m > 1
    for a in range(0, m, chunk):
        b = min(m, a + chunk)
        yy = y[:, a:b]
        yy2 = y2[:, a:b] if per_point else y2
        stats = np.empty((B, b - a))
        for k in range(B):
            stats[k] = statistic(yy[idx[k]], "mean") - statistic(yy2[idx2[k]], "mean")
            if k % 50 == 0:
                progress.set((a + (b - a) * k / B) / m, f"Resampling: {k} of {B}")
        with np.errstate(invalid="ignore"), F._quiet_nan():
            lo = np.nanquantile(stats, alpha, axis=0)
            hi = np.nanquantile(stats, 1 - alpha, axis=0)
        if opts.interval == "basic":
            e = est[a:b] if np.ndim(est) and np.size(est) == m else est
            lo, hi = 2 * e - hi, 2 * e - lo
        lower[a:b], upper[a:b] = lo, hi
        if m == 1:
            keep_samples = stats[:, 0]
    progress.set(1.0, "Resampling done")
    return BootstrapResult(np.broadcast_to(est, (m,)).copy(), lower, upper, keep_samples,
                           block, notes)


def run(da, time_dim: str, opts: BootstrapOptions, var_name: str = "", lat_name: str = "",
        lon_name: str = "", units: str = "", label: str = "", source: str = "",
        x_values=None, x_times=None, x_name: str = "", x_units: str = "", xr=None,
        progress=QUIET, second=None):
    """A statistic of DataArray `da` with its confidence interval: (Dataset,
    FieldsResult). `second`: (values (steps₂, …) on `da`'s grid, or a
    series (steps₂,), its name) for the difference of means."""
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("bootstrapping resamples the time steps: the data needs a time axis")
    if opts.statistic == "difference" and second is None:
        raise ValueError("the difference of means needs a second input (the card above): a "
                         "dataset on the same grid, or a series")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    tvals = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    values = read_values(da, time_dim, sp.dims, progress.part(0.0, 0.3), "the data")
    steps = np.arange(values.shape[0])
    x = None
    if opts.statistic in WITH_SERIES:
        if x_values is None:
            raise ValueError("choose the predictor series in the card above")
        from esdtools.tools.analysis.compute.regression import align
        fi, xi, how = align(tvals, x_times)
        steps, x = fi, np.asarray(x_values, dtype=float)[xi]
        values = values[fi]
    t = None
    per = ""
    if opts.statistic == "trend":
        cal = F.calendar_of(tvals[steps]) if tvals is not None else None
        if cal is not None:
            years = cal.years + (cal.months - 1) / 12.0 + (cal.days - 1) / 365.25
            t = (years - years[0]) / 10.0                    # decades
            per = " per decade"
        else:
            t = np.arange(values.shape[0], dtype=float)
            per = " per step"
    y = values.reshape(values.shape[0], -1)
    y2 = None
    if opts.statistic == "difference":
        v2 = np.asarray(second[0], dtype=float)
        if v2.ndim == 1 or v2[0].size == 1:
            y2 = v2.reshape(v2.shape[0], 1)
        elif v2[0].size == y.shape[1]:
            y2 = v2.reshape(v2.shape[0], -1)
        else:
            raise ValueError("the second input should be on the same grid (or a series)")
        x_name = second[1]
    res = solve(y, opts, t, x, progress.part(0.3, 0.97), y2=y2)
    shape = sp.shape
    est, lo, hi = (a.reshape(shape) if shape else a.reshape(()) for a in
                   (res.estimate, res.lower, res.upper))
    stat = STATISTICS[opts.statistic]
    conf = f"{100 * opts.confidence:g}%"
    how = {"iid": "single steps", "block": "fixed blocks", "moving": "moving blocks",
           "stationary": "random-length blocks"}[opts.scheme]
    out_units = {"mean": units, "std": units, "difference": units,
                 "trend": f"{units}{per}".strip() if units else per.strip(),
                 "correlation": "1",
                 "regression": f"{units} / ({x_units})" if units and x_units else units
                 }[opts.statistic]
    against = f" with {x_name}" if opts.statistic in WITH_SERIES and x_name else ""
    if opts.statistic == "difference":
        against = f" (minus {x_name})" if x_name else ""
    summary = (f"{stat}{per}{against}, {conf} interval ({opts.interval}), {opts.samples} "
               f"resamples of {how}; " + "; ".join(res.notes))
    if not shape:
        summary += (f": {F.fmt(float(est))} [{F.fmt(float(lo))}, {F.fmt(float(hi))}] "
                    f"{out_units}").rstrip()
    signed = opts.statistic in ("trend", "correlation", "regression", "difference")
    name = f"{var_name or 'field'}_{opts.statistic}"
    coords = dict(sp.coords)
    dims = tuple(sp.dims)
    data_vars: Dict[str, Any] = {
        name: (dims, est, {"long_name": f"{stat}{per}{against} of {label or var_name}",
                           "units": out_units}),
        f"{name}_lower": (dims, lo, {"long_name": f"Lower end of the {conf} interval",
                                     "units": out_units}),
        f"{name}_upper": (dims, hi, {"long_name": f"Upper end of the {conf} interval",
                                     "units": out_units}),
    }
    if signed:
        data_vars[f"{name}_significant"] = (
            dims, ((lo > 0) | (hi < 0)).astype(float),
            {"long_name": f"1 where the {conf} interval leaves out zero", "units": "1"})
    attrs = {"title": f"Bootstrapped {stat.lower()}", "source": source,
             "history": "Climate Analysis (Plot Studio): bootstrapping",
             "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
             "summary": summary, "block_length": int(res.block)}
    ds = xr.Dataset(data_vars, coords=coords, attrs=attrs)
    if shape:
        sig = ((lo > 0) | (hi < 0)) if signed else None
        plots = [F.Plot(f"{stat}{per}{against}" + (f"\n(hatched: the {conf} interval leaves "
                                                    "out zero)" if signed else ""),
                        "map", est, label=out_units, diverging=signed, hatch=sig),
                 F.Plot(f"Width of the {conf} interval", "map", hi - lo, label=out_units),
                 F.Plot(f"Lower end ({conf})", "map", lo, label=out_units, diverging=signed),
                 F.Plot(f"Upper end ({conf})", "map", hi, label=out_units, diverging=signed)]
    else:
        plots = [F.Plot(f"{stat}{per}{against}: {opts.samples} resamples", "hist",
                        res.samples, label=out_units,
                        marks=[(float(est), "estimate"), (float(lo), "lower"),
                               (float(hi), "upper")])]
    out = F.FieldsResult(plots, sp.lon, sp.lat, summary)
    return ds, out
