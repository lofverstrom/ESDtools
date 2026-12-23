"""
regression.py

Regression of a field on a predictor time series: at every grid point the
point's series is regressed on the predictor,

    y(t + lag) = a + b · x(t) + ε,

so b tells how much the field changes for one unit (or one standard
deviation) of the predictor. With it come the correlation r, and the
two-sided p-value of b ≠ 0 from Student's t with n − 2 degrees of freedom:

    t = r √((n − 2) / (1 − r²)),

n optionally the effective sample size for autocorrelated series
(Bretherton et al. 1999): n (1 − r₁ˣ r₁ʸ) / (1 + r₁ˣ r₁ʸ), r₁ the lag-1
autocorrelations of the predictor and of each point.

Before that, both are put on the same steps (matched by date), turned into
anomalies (from the monthly climatology, the time mean, or none) and,
optionally, detrended. Missing values are left out point by point.

`solve` works on numpy arrays; `run` takes xarray DataArrays and gives back an
xarray Dataset: regression, pvalue, correlation, n_eff and the predictor.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.tools.analysis.compute.eof import detrend, remove_climatology
from esdtools.tools.analysis.compute.progress import QUIET, read_values

#: At least this many steps in common.
MIN_STEPS = 4


@dataclass
class RegressionOptions:
    per: str = "std"                 # std (one standard deviation of x) | unit
    lag: int = 0                     # steps; positive: the predictor leads
    detrend: bool = False
    significance: float = 0.05
    anomalies: str = "monthly"       # monthly | mean | none
    autocorr: bool = True            # effective sample size
    pc_mode: int = 1                 # which PC, when the predictor is an EOF result

    @classmethod
    def from_dict(cls, values: Dict[str, Any]) -> "RegressionOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        opts = cls(**known)
        opts.lag = int(opts.lag)
        opts.pc_mode = max(1, int(opts.pc_mode))
        return opts


@dataclass
class RegressionResult:
    slope: np.ndarray                # (*space): per unit or per std of x
    pvalue: np.ndarray               # (*space)
    corr: np.ndarray                 # (*space)
    n_eff: np.ndarray                # (*space)
    predictor: np.ndarray            # (steps used,) the predictor as used (anomalies)
    steps: np.ndarray                # indices into the field's steps used (after lag)
    x_std: float = 1.0
    per: str = "std"
    significance: float = 0.05
    notes: List[str] = field(default_factory=list)
    # For pictures (set by run).
    lon: Optional[np.ndarray] = None
    lat: Optional[np.ndarray] = None
    time_labels: List[str] = field(default_factory=list)
    units: str = ""
    predictor_name: str = ""

    def summary(self) -> str:
        ok = np.isfinite(self.pvalue)
        sig = 100.0 * np.mean(self.pvalue[ok] < self.significance) if ok.any() else 0.0
        per = "per standard deviation of the predictor" if self.per == "std" \
            else "per unit of the predictor"
        r = self.corr[np.isfinite(self.corr)]
        rmax = f"; |r| up to {np.max(np.abs(r)):.2f}" if r.size else ""
        return (f"Regression {per}, {self.steps.size} steps; significant (p < "
                f"{self.significance:g}) at {sig:.0f}% of the points{rmax}")


# ---------------------------------------------------------------------------
# Student's t (scipy)
# ---------------------------------------------------------------------------
def betainc(a, b, x):
    """The regularized incomplete beta function I_x(a, b), elementwise.
    Borrowed: scipy.special.betainc."""
    from scipy.special import betainc as _betainc
    return _betainc(*(np.asarray(v, dtype=float) for v in (a, b, x)))


def t_pvalue(t, df):
    """The two-sided p-value of Student's t with `df` degrees of freedom.
    Borrowed: scipy.stats.t."""
    from scipy import stats
    return 2.0 * stats.t.sf(np.abs(np.asarray(t, dtype=float)), np.asarray(df, dtype=float))


# ---------------------------------------------------------------------------
# The calculation
# ---------------------------------------------------------------------------
def _lag1(a: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Lag-1 autocorrelation of each column of `a` (anomalies, NaN where not ok)."""
    a0, a1 = a[:-1], a[1:]
    both = ok[:-1] & ok[1:]
    x, y = np.where(both, a0, 0.0), np.where(both, a1, 0.0)
    n = both.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx, my = x.sum(axis=0) / n, y.sum(axis=0) / n
        cov = (np.where(both, (a0 - mx) * (a1 - my), 0.0)).sum(axis=0)
        vx = (np.where(both, (a0 - mx) ** 2, 0.0)).sum(axis=0)
        vy = (np.where(both, (a1 - my) ** 2, 0.0)).sum(axis=0)
        return cov / np.sqrt(vx * vy)


def solve(field_values: np.ndarray, x: np.ndarray, opts: RegressionOptions,
          months: Optional[Sequence[int]] = None, times: Optional[Sequence[float]] = None,
          progress=QUIET) -> RegressionResult:
    """`field_values` (steps × space) regressed on predictor `x` (steps), the
    two on the same steps already (see align). `months` of the steps, for the
    monthly climatology; `times`, for the trend."""
    y = np.asarray(field_values, dtype=float)
    x = np.asarray(x, dtype=float)
    if y.ndim < 1 or y.shape[0] != x.shape[0]:
        raise ValueError("the field and the predictor need the same steps")
    nt = y.shape[0]
    space = y.shape[1:]
    y = y.reshape(nt, -1)
    m = None if months is None else np.asarray(months, dtype=int)
    notes: List[str] = []

    progress.set(0.1, "Taking the anomalies")
    if opts.anomalies == "monthly" and m is None:
        notes.append("the months aren't known: anomalies from the time mean")
    y = remove_climatology(y, m, opts.anomalies)
    x = remove_climatology(x[:, None], m, opts.anomalies)[:, 0]

    # The lag: y at t + lag against x at t.
    steps = np.arange(nt)
    lag = int(opts.lag)
    if abs(lag) >= nt - MIN_STEPS:
        raise ValueError(f"a lag of {lag} leaves too few steps")
    if lag > 0:
        y, x, steps = y[lag:], x[:-lag], steps[lag:]
    elif lag < 0:
        y, x, steps = y[:lag], x[-lag:], steps[:lag]
    keep = np.isfinite(x)
    y, x, steps = y[keep], x[keep], steps[keep]
    if steps.size < MIN_STEPS:
        raise ValueError(f"only {steps.size} steps in common (at least {MIN_STEPS})")

    if opts.detrend:
        progress.set(0.3, "Removing the trends")
        t = np.asarray(times, dtype=float)[steps] if times is not None \
            else steps.astype(float)
        if not np.all(np.isfinite(t)):
            t = steps.astype(float)
        x = detrend(x[:, None], t)[:, 0]
        good = np.isfinite(y).all(axis=0)
        y[:, good] = detrend(y[:, good], t)
        part = ~good & np.isfinite(y).any(axis=0)
        for j in np.flatnonzero(part):
            ok = np.isfinite(y[:, j])
            if ok.sum() >= MIN_STEPS:
                y[ok, j] = detrend(y[ok, j][:, None], t[ok])[:, 0]

    progress.set(0.5, "Regressing every point on the predictor")
    ok = np.isfinite(y)
    n = ok.sum(axis=0).astype(float)
    xs = np.where(ok, x[:, None], 0.0)
    ys = np.where(ok, y, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx, my = xs.sum(axis=0) / n, ys.sum(axis=0) / n
        dx = np.where(ok, x[:, None] - mx, 0.0)
        dy = np.where(ok, y - my, 0.0)
        sxx, syy, sxy = (dx * dx).sum(axis=0), (dy * dy).sum(axis=0), (dx * dy).sum(axis=0)
        slope = sxy / sxx
        r = sxy / np.sqrt(sxx * syy)
    x_std = float(np.std(x, ddof=1))
    if not x_std > 0:
        raise ValueError("the predictor doesn't vary")
    if opts.per == "std":
        slope = slope * x_std

    progress.set(0.8, "Significance")
    n_eff = n.copy()
    if opts.autocorr:
        rx = _lag1(x[:, None], np.isfinite(x)[:, None])[0]
        ry = _lag1(y, ok)
        prod = np.clip(np.nan_to_num(rx * ry), -0.99, 0.99)
        n_eff = np.clip(n * (1 - prod) / (1 + prod), 3.0, n)
    df = n_eff - 2.0
    with np.errstate(invalid="ignore", divide="ignore"):
        rc = np.clip(r, -0.999999999, 0.999999999)
        t = rc * np.sqrt(df / (1.0 - rc * rc))
    p = t_pvalue(t, df)
    bad = (n < MIN_STEPS) | ~np.isfinite(slope)
    for arr in (slope, r, p):
        arr[bad] = np.nan
    n_eff = np.where(bad, np.nan, n_eff)
    progress.set(1.0, "Regression done")
    return RegressionResult(slope=slope.reshape(space), pvalue=p.reshape(space),
                            corr=r.reshape(space), n_eff=n_eff.reshape(space), predictor=x,
                            steps=steps, x_std=x_std, per=opts.per,
                            significance=float(opts.significance), notes=notes)


def align(field_times, x_times) -> Tuple[np.ndarray, np.ndarray, str]:
    """(field step indices, predictor step indices, how): the steps the two
    have in common, matched by date (the day; else, for monthly data stamped
    on different days, the month), or by position when they can't be."""
    from esdtools.core import data_model as dm
    nf = len(field_times) if field_times is not None else 0
    nx = len(x_times) if x_times is not None else 0
    if field_times is None or x_times is None:
        if nf and nf != nx:
            raise ValueError(f"the field has {nf} steps and the predictor {nx}, and their "
                             "dates aren't known")
        n = nx or nf
        return np.arange(n), np.arange(n), "by position"
    fl = [t.text for t in dm.format_time_values(np.asarray(field_times))]
    xl = [t.text for t in dm.format_time_values(np.asarray(x_times))]
    for width, how in ((10, "by date"), (7, "by month")):
        index = {}
        for j, text in enumerate(xl):
            index.setdefault(text[:width], j)
        pairs = [(i, index[text[:width]]) for i, text in enumerate(fl)
                 if text[:width] in index]
        if len(pairs) >= max(MIN_STEPS, 0.5 * min(nf, nx)):
            fi, xi = zip(*pairs, strict=True)
            return np.asarray(fi), np.asarray(xi), how
    if nf == nx:
        return np.arange(nf), np.arange(nx), "by position (the dates don't match)"
    raise ValueError("the field and the predictor have no dates in common")


# ---------------------------------------------------------------------------
# xarray in, xarray out
# ---------------------------------------------------------------------------
def run(da, time_dim: str, x_values, x_times, opts: RegressionOptions, lat_name: str = "",
        lon_name: str = "", units: str = "", x_name: str = "the predictor",
        x_units: str = "", name: str = "", source: str = "", xr=None, progress=QUIET
        ) -> Tuple[Any, RegressionResult]:
    """DataArray `da` regressed on the predictor (`x_values` at `x_times`):
    (Dataset, RegressionResult)."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    from esdtools.tools.analysis.compute.eof import on_space
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a regression on a time series needs a time axis")
    space = [d for d in da.dims if d != time_dim]
    tvals = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    fi, xi, how = align(tvals, x_times)
    values = read_values(da, time_dim, space, progress.part(0.0, 0.7), "the field")[fi]
    x = np.asarray(x_values, dtype=float)[xi]
    ft = tvals[fi] if tvals is not None else None
    months = slicing._months(ft) if ft is not None else None
    times = None
    if ft is not None:
        nums = dm.time_numbers(ft)
        if nums and all(v is not None for v in nums):
            times = np.asarray(nums, dtype=float)
    res = solve(values, x, opts, months, times, progress.part(0.7, 0.97))
    res.notes.append(f"matched {how}: {len(fi)} steps")
    res.units, res.predictor_name = units, x_name
    for attr, cname in (("lat", lat_name), ("lon", lon_name)):
        if cname and cname in getattr(da, "coords", {}):
            c = da[cname]
            if set(c.dims) <= set(space):
                setattr(res, attr, on_space(c.values, c.dims, space, values.shape[1:]))
    used = ft[res.steps] if ft is not None else None
    if used is not None:
        res.time_labels = [t.text for t in dm.format_time_values(used)]

    coords: Dict[str, Any] = {}
    for cname in da.coords:
        c = da[cname]
        if cname != time_dim and len(c.dims) and set(c.dims) <= set(space):
            coords[str(cname)] = (tuple(c.dims), np.asarray(c.values), dict(c.attrs))
    if used is not None:
        tattrs = {k: v for k, v in dict(da[time_dim].attrs).items() if k != "bounds"}
        coords[time_dim] = (time_dim, used, tattrs)
    per = f"per standard deviation of {x_name}" if opts.per == "std" \
        else f"per unit of {x_name}" + (f" ({x_units})" if x_units else "")
    label = name or "the field"
    slope_units = units if opts.per == "std" else (
        f"{units} / ({x_units})" if units and x_units else units)
    data_vars = {
        "regression": (tuple(space), res.slope,
                       {"long_name": f"Regression of {label} on {x_name} ({per})",
                        "units": slope_units}),
        "pvalue": (tuple(space), res.pvalue,
                   {"long_name": "Two-sided p-value of the regression (Student's t"
                                 + (", effective sample size" if opts.autocorr else "")
                                 + ")", "units": "1"}),
        "correlation": (tuple(space), res.corr,
                        {"long_name": f"Correlation with {x_name}", "units": "1"}),
        "n_eff": (tuple(space), res.n_eff,
                  {"long_name": "Effective sample size" if opts.autocorr
                   else "Sample size", "units": "1"}),
        "predictor": ((time_dim,) if used is not None else ("step",), res.predictor,
                      {"long_name": f"{x_name} (as used: anomalies"
                                    + (", detrended" if opts.detrend else "") + ")",
                       "units": x_units}),
    }
    attrs = {"title": f"Regression of {label} on {x_name}",
             "source": source,
             "history": "Climate Analysis (Plot Studio): regression",
             "regression_settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
             "regression_summary": res.summary(),
             "regression_notes": "; ".join(res.notes)}
    return xr.Dataset(data_vars, coords=coords, attrs=attrs), res
