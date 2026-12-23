"""
correlation.py

Correlation of a field with an index series, or of two fields point by point
(no Qt).

Both are put on the same steps (matched by date), made anomalies (from the
monthly climatology, the time mean, or none), shifted by the lag (positive:
the index, or the second field, leads) and optionally detrended. Then, at every
point, Pearson's r, or Spearman's ρ (Pearson's r of the ranks, ties sharing
their mean rank). The two-sided p-value of r ≠ 0 is Student's t with n − 2
degrees of freedom,

    t = r √((n − 2) / (1 − r²)),

n optionally the effective sample size for autocorrelated series (Bretherton
et al. 1999): n (1 − r₁ˣ r₁ʸ) / (1 + r₁ˣ r₁ʸ). Missing values are left out
point by point.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.eof import detrend, remove_climatology
from esdtools.tools.analysis.compute.progress import QUIET, read_values
from esdtools.tools.analysis.compute.regression import MIN_STEPS, _lag1, t_pvalue


@dataclass
class CorrelationOptions:
    method: str = "pearson"          # pearson | spearman
    lag: int = 0                     # steps; positive: the index (second field) leads
    detrend: bool = False
    significance: float = 0.05
    anomalies: str = "monthly"       # monthly | mean | none
    autocorr: bool = True
    pc_mode: int = 1

    @classmethod
    def from_dict(cls, values: Dict[str, Any]) -> "CorrelationOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.method = o.method if o.method in ("pearson", "spearman") else "pearson"
        o.lag, o.pc_mode = int(o.lag), max(1, int(o.pc_mode))
        o.significance = float(o.significance)
        return o


@dataclass
class CorrelationResult:
    corr: np.ndarray
    pvalue: np.ndarray
    n_eff: np.ndarray
    steps: np.ndarray
    index: Optional[np.ndarray] = None       # the index as used (a series)
    notes: List[str] = field(default_factory=list)

    def summary(self, significance: float, method: str) -> str:
        ok = np.isfinite(self.pvalue)
        sig = 100.0 * np.mean(self.pvalue[ok] < significance) if ok.any() else 0.0
        r = self.corr[np.isfinite(self.corr)]
        rng = f"; r from {r.min():.2f} to {r.max():.2f}" if r.size else ""
        name = "Spearman's ρ" if method == "spearman" else "Pearson's r"
        return (f"{name}, {self.steps.size} steps; significant (p < {significance:g}) at "
                f"{sig:.0f}% of the points{rng}")


def ranks(v: np.ndarray) -> np.ndarray:
    """Ranks 1..n of `v` (no NaN), ties sharing their mean rank."""
    u, inv, counts = np.unique(v, return_inverse=True, return_counts=True)
    upto = np.cumsum(counts)
    mean_rank = (upto - counts + 1 + upto) / 2.0
    return mean_rank[inv]


def _pearson(x: np.ndarray, y: np.ndarray, ok: np.ndarray):
    n = ok.sum(axis=0).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx = np.where(ok, x, 0.0).sum(axis=0) / n
        my = np.where(ok, y, 0.0).sum(axis=0) / n
        dx, dy = np.where(ok, x - mx, 0.0), np.where(ok, y - my, 0.0)
        r = (dx * dy).sum(axis=0) / np.sqrt((dx * dx).sum(axis=0) * (dy * dy).sum(axis=0))
    return r, n


def solve(y: np.ndarray, x: np.ndarray, opts: CorrelationOptions,
          months: Optional[Sequence[int]] = None, times: Optional[Sequence[float]] = None,
          progress=QUIET) -> CorrelationResult:
    """`y` (steps × space) with `x`: a series (steps) or a field like `y`, on the
    same steps already (see regression.align)."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    nt = y.shape[0]
    space = y.shape[1:]
    y = y.reshape(nt, -1)
    series = x.ndim == 1
    if x.shape[0] != nt:
        raise ValueError("the two need the same steps")
    x = x[:, None] if series else x.reshape(nt, -1)
    if not series and x.shape != y.shape:
        raise ValueError("the second field isn't on the same grid")
    m = None if months is None else np.asarray(months, dtype=int)
    notes: List[str] = []
    progress.set(0.1, "Taking the anomalies")
    if opts.anomalies == "monthly" and m is None:
        notes.append("the months aren't known: anomalies from the time mean")
    y = remove_climatology(y, m, opts.anomalies)
    x = remove_climatology(x, m, opts.anomalies)

    steps = np.arange(nt)
    lag = int(opts.lag)
    if abs(lag) >= nt - MIN_STEPS:
        raise ValueError(f"a lag of {lag} leaves too few steps")
    if lag > 0:
        y, x, steps = y[lag:], x[:-lag], steps[lag:]
    elif lag < 0:
        y, x, steps = y[:lag], x[-lag:], steps[:lag]
    if series:
        keep = np.isfinite(x[:, 0])
        y, x, steps = y[keep], x[keep], steps[keep]
    if steps.size < MIN_STEPS:
        raise ValueError(f"only {steps.size} steps in common (at least {MIN_STEPS})")

    if opts.detrend:
        progress.set(0.3, "Removing the trends")
        t = np.asarray(times, dtype=float)[steps] if times is not None else steps.astype(float)
        if not np.all(np.isfinite(t)):
            t = steps.astype(float)
        for arr in (y, x):
            good = np.isfinite(arr).all(axis=0)
            if good.any():
                arr[:, good] = detrend(arr[:, good], t)
            for j in np.flatnonzero(~good & np.isfinite(arr).any(axis=0)):
                ok = np.isfinite(arr[:, j])
                if ok.sum() >= MIN_STEPS:
                    arr[ok, j] = detrend(arr[ok, j][:, None], t[ok])[:, 0]

    xb = np.broadcast_to(x, y.shape)
    ok = np.isfinite(y) & np.isfinite(xb)
    progress.set(0.5, "Correlating every point")
    if opts.method == "spearman":
        ry = np.full(y.shape, np.nan)
        rx = np.full(y.shape, np.nan)
        cols = y.shape[1]
        for j in range(cols):
            okj = ok[:, j]
            if okj.sum() >= MIN_STEPS:
                ry[okj, j] = ranks(y[okj, j])
                rx[okj, j] = ranks(xb[okj, j])
            if j % 2000 == 0:
                progress.set(0.5 + 0.3 * j / max(cols, 1), "Ranking every point")
        r, n = _pearson(rx, ry, ok)
    else:
        r, n = _pearson(xb, y, ok)

    progress.set(0.85, "Significance")
    n_eff = n.copy()
    if opts.autocorr:
        r1x = _lag1(np.where(ok, xb, np.nan), ok)
        r1y = _lag1(y, ok)
        prod = np.clip(np.nan_to_num(r1x * r1y), -0.99, 0.99)
        n_eff = np.clip(n * (1 - prod) / (1 + prod), 3.0, n)
    df = n_eff - 2.0
    with np.errstate(invalid="ignore", divide="ignore"):
        rc = np.clip(r, -0.999999999, 0.999999999)
        t = rc * np.sqrt(df / (1.0 - rc * rc))
    p = t_pvalue(t, df)
    bad = (n < MIN_STEPS) | ~np.isfinite(r)
    r = np.where(bad, np.nan, r)
    p = np.where(bad, np.nan, p)
    n_eff = np.where(bad, np.nan, n_eff)
    progress.set(1.0, "Correlation done")
    return CorrelationResult(r.reshape(space), p.reshape(space), n_eff.reshape(space),
                             steps, x[:, 0] if series else None, notes)


def run(da, time_dim: str, x_values, x_times, opts: CorrelationOptions, lat_name: str = "",
        lon_name: str = "", x_name: str = "the index", name: str = "", source: str = "",
        xr=None, progress=QUIET, x_units: str = ""
        ) -> Tuple[Any, F.FieldsResult, CorrelationResult]:
    """DataArray `da` correlated with `x_values` at `x_times`: a series, or the
    values of a second field on `da`'s grid (steps first)."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    from esdtools.tools.analysis.compute.regression import align
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a correlation needs a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    tvals = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    fi, xi, how = align(tvals, x_times)
    values = read_values(da, time_dim, sp.dims, progress.part(0.0, 0.6), "the field")[fi]
    x = np.asarray(x_values, dtype=float)[xi]
    ft = tvals[fi] if tvals is not None else None
    months = slicing._months(ft) if ft is not None else None
    cal = F.calendar_of(ft) if ft is not None else None
    times = None
    if cal is not None:
        times = cal.years + (cal.months - 1) / 12.0 + (cal.days - 1) / 365.25
    res = solve(values, x, opts, months, times, progress.part(0.6, 0.97))
    res.notes.append(f"matched {how}: {len(fi)} steps")
    label = name or "the field"
    method = "Spearman's rank correlation" if opts.method == "spearman" else "Correlation"
    used = ft[res.steps] if ft is not None else None
    dims = tuple(sp.dims)
    coords = dict(sp.coords)
    data_vars: Dict[str, Any] = {
        "correlation": (dims, res.corr, {"long_name": f"{method} of {label} with {x_name}"
                                                     + (f" (lag {opts.lag})" if opts.lag
                                                        else ""), "units": "1"}),
        "pvalue": (dims, res.pvalue, {"long_name": "Two-sided p-value (Student's t"
                                                   + (", effective sample size"
                                                      if opts.autocorr else "") + ")",
                                      "units": "1"}),
        "n_eff": (dims, res.n_eff, {"long_name": "Effective sample size" if opts.autocorr
                                    else "Sample size", "units": "1"}),
    }
    labels = F.short_labels([t.text for t in dm.format_time_values(used)]) \
        if used is not None else []
    if res.index is not None:
        if used is not None:
            tattrs = {k: v for k, v in dict(da[time_dim].attrs).items() if k != "bounds"}
            coords[time_dim] = (time_dim, used, tattrs)
        data_vars["index"] = ((time_dim,) if used is not None else ("step",), res.index,
                              {"long_name": f"{x_name} (as used: anomalies"
                                            + (", detrended" if opts.detrend else "") + ")",
                               "units": x_units or "1"})
    summary = res.summary(opts.significance, opts.method) + "; " + "; ".join(res.notes)
    attrs = {"title": f"{method} of {label} with {x_name}", "source": source,
             "history": "Climate Analysis (Plot Studio): correlation",
             "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
             "summary": summary}
    ds = xr.Dataset(data_vars, coords=coords, attrs=attrs)
    sig = float(opts.significance)
    p = np.asarray(res.pvalue, dtype=float)
    plots = [F.Plot(f"{method} with {x_name}\n(hatched: p < {sig:g})", "map",
                    np.asarray(res.corr, dtype=float), label="r", diverging=True,
                    hatch=np.where(np.isfinite(p), p < sig, False)),
             F.Plot(f"p-value (significant: p < {sig:g})", "map", p, label="p")]
    if res.index is not None:
        plots.append(F.Plot(f"Index: {x_name} (as used)", "series", res.index,
                            x_labels=labels))
    out = F.FieldsResult(plots, sp.lon, sp.lat, summary)
    return ds, out, res
