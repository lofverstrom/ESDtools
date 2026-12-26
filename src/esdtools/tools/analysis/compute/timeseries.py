"""
timeseries.py

Time series, and trends & detrending (no Qt).

Time series: the field's (cos-latitude weighted) mean over its region at each
step; as stored, or as monthly, seasonal or annual means (from monthly means
weighted by the length of the month; seasons and years only when complete; a
DJF takes the December before); one season only, if asked; and a centred
running mean.

Trends, at every point (or of a series), against time in years:

    Least squares   the slope; its two-sided p-value from Student's t, the
                    standard error widened for autocorrelated residuals with
                    the effective sample size n (1 − r₁) / (1 + r₁) (Santer
                    et al. 2000)
    Theil–Sen       the median of the slopes between every pair of steps
                    (robust to outliers; a random sample of the pairs for
                    big grids), with the Mann–Kendall test (its variance
                    scaled by n / n_eff when allowing for autocorrelation)
    Polynomial      a polynomial of the chosen degree; the trend is its mean
                    rate over the period, (fit at the end − fit at the start)
                    / length, and the p-value its F-test against a constant

Detrended data: the field minus its fitted trend, the time mean kept.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET, read_values

PER_YEARS = {"year": 1.0, "decade": 10.0, "century": 100.0}
#: Theil–Sen: at most this many (pair × point) slopes held at once.
PAIR_BUDGET = 30_000_000


def _from_dict(cls, values):
    known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
    return cls(**known)


# ===========================================================================
# Time series
# ===========================================================================
@dataclass
class SeriesOptions:
    resample: str = "native"         # native | monthly | seasonal | annual
    season: str = "all"
    area_weight: bool = True
    smooth: int = 0

    @classmethod
    def from_dict(cls, values):
        o = _from_dict(cls, values)
        o.resample = o.resample if o.resample in ("native", "monthly", "seasonal", "annual") \
            else "native"
        o.smooth = max(0, int(o.smooth))
        return o


def running_mean(x: np.ndarray, n: int) -> np.ndarray:
    """A centred running mean of `n` steps (missing where the window is short,
    or has a gap in it). Borrowed: numpy's sliding_window_view."""
    x = np.asarray(x, dtype=float)
    if n <= 1 or x.size < n:
        return x.copy() if n <= 1 else np.full(x.size, np.nan)
    out = np.full(x.size, np.nan)
    start = (n - 1) // 2
    out[start:start + x.size - n + 1] = np.lib.stride_tricks.sliding_window_view(
        x, n).mean(axis=-1)
    return out


def resample(series: np.ndarray, cal: Optional[F.Calendar], opts: SeriesOptions
             ) -> Tuple[np.ndarray, List[str], List[str]]:
    """(values, labels, ISO dates for the new time axis) of `series` (one per
    step) resampled as asked."""
    if opts.resample != "native" and cal is None:
        raise ValueError("monthly, seasonal or annual series need the dates of the steps")
    season = opts.season if opts.season not in ("", "all", None) else ""
    if opts.resample in ("native", "monthly"):
        if opts.resample == "monthly":
            mm = _monthly(series, cal)
            keys = sorted(mm)
            vals = np.array([mm[k] for k in keys])
            labels = [f"{y:04d}-{m:02d}" for y, m in keys]
            dates = [f"{y:04d}-{m:02d}-15" for y, m in keys]
            months = np.array([m for _y, m in keys])
        else:
            vals = np.asarray(series, dtype=float)
            labels = list(cal.labels) if cal else [str(i) for i in range(vals.size)]
            dates = [t[:10] for t in labels] if cal else []
            months = cal.months if cal else None
        if season:
            if months is None:
                raise ValueError("a season needs the dates of the steps")
            keep = np.isin(months, F.SEASON_MONTHS[season])
            vals = vals[keep]
            labels = [t for t, k in zip(labels, keep, strict=True) if k]
            dates = [t for t, k in zip(dates, keep, strict=True) if k] if dates else []
        return vals, labels, dates
    mm = _monthly(series, cal)
    if opts.resample == "annual" and not season:
        out, labels, dates = [], [], []
        years = sorted({y for y, _m in mm})
        for y in years:
            parts = [(m, mm[(y, m)]) for m in range(1, 13) if (y, m) in mm]
            if len(parts) < 12:
                continue
            w = [F.month_days(y, m) for m, _v in parts]
            out.append(_wmean([v for _m, v in parts], w))
            labels.append(f"{y:04d}")
            dates.append(f"{y:04d}-07-01")
        return np.array(out), labels, dates
    # seasons: every season in turn, or one season (also "annual" with a season)
    names = [season] if season else list(F.SEASON_MONTHS)
    rows = []
    for (y, m) in mm:
        for name in names:
            months = F.SEASON_MONTHS[name]
            if m in months:
                sy = y + 1 if (name == "DJF" and m == 12) else y
                rows.append((sy, list(F.SEASON_MONTHS).index(name), name))
    out, labels, dates = [], [], []
    for sy, si, name in sorted(set(rows)):
        months = F.SEASON_MONTHS[name]
        parts = []
        for m in months:
            y = sy - 1 if (name == "DJF" and m == 12) else sy
            if (y, m) in mm:
                parts.append((y, m, mm[(y, m)]))
        if len(parts) < 3:
            continue
        out.append(_wmean([v for _y, _m, v in parts], [F.month_days(y, m) for y, m, _v in parts]))
        labels.append(f"{sy:04d} {name}")
        mid = months[1]
        dates.append(f"{sy:04d}-{mid:02d}-15")
    return np.array(out), labels, dates


def _monthly(series, cal) -> Dict[Tuple[int, int], float]:
    out: Dict[Tuple[int, int], List[float]] = {}
    for v, y, m in zip(np.asarray(series, dtype=float), cal.years, cal.months, strict=True):
        out.setdefault((int(y), int(m)), []).append(v)
    with np.errstate(invalid="ignore"), F._quiet_nan():
        return {k: float(np.nanmean(v)) for k, v in out.items()}


def _wmean(values, weights) -> float:
    v, w = np.asarray(values, dtype=float), np.asarray(weights, dtype=float)
    ok = np.isfinite(v)
    return float((v[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else float("nan")


# ===========================================================================
# Trends
# ===========================================================================
@dataclass
class TrendOptions:
    method: str = "ols"              # ols | theilsen | poly
    degree: int = 2
    per: str = "decade"              # year | decade | century
    output: str = "trend"            # trend | detrended | both
    significance: float = 0.05
    autocorr: bool = True

    @classmethod
    def from_dict(cls, values):
        o = _from_dict(cls, values)
        o.method = o.method if o.method in ("ols", "theilsen", "poly") else "ols"
        o.per = o.per if o.per in PER_YEARS else "decade"
        o.output = o.output if o.output in ("trend", "detrended", "both") else "trend"
        o.degree = int(np.clip(int(o.degree), 1, 5))
        o.significance = float(o.significance)
        return o


@dataclass
class TrendResult:
    trend: np.ndarray                # per `per`
    pvalue: np.ndarray
    fitted: np.ndarray               # steps × points: the fitted trend
    n_eff: np.ndarray
    notes: List[str]


def _lag1_cols(e: np.ndarray, ok: np.ndarray) -> np.ndarray:
    a, b = e[:-1], e[1:]
    both = ok[:-1] & ok[1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        num = np.where(both, a * b, 0.0).sum(0)
        den = np.sqrt(np.where(both, a * a, 0.0).sum(0) * np.where(both, b * b, 0.0).sum(0))
        return num / den


def _ols(y, t, ok):
    n = ok.sum(0).astype(float)
    tt = np.broadcast_to(t[:, None], y.shape)
    with np.errstate(invalid="ignore", divide="ignore"):
        mt = np.where(ok, tt, 0).sum(0) / n
        my = np.where(ok, y, 0).sum(0) / n
        dt = np.where(ok, tt - mt, 0)
        dy = np.where(ok, y - my, 0)
        sxx = (dt * dt).sum(0)
        slope = (dt * dy).sum(0) / sxx
        icpt = my - slope * mt
    return slope, icpt, n, sxx


def solve(y: np.ndarray, t: np.ndarray, opts: TrendOptions, progress=QUIET) -> TrendResult:
    """The trend of each column of `y` (steps × points) against `t` (years)."""
    from esdtools.tools.analysis.compute.regression import t_pvalue
    y = np.asarray(y, dtype=float)
    t = np.asarray(t, dtype=float)
    n_steps, m = y.shape
    if n_steps < 4:
        raise ValueError("a trend needs at least 4 steps")
    ok = np.isfinite(y)
    notes: List[str] = []
    per = PER_YEARS[opts.per]
    tc = t - np.nanmean(t)
    if opts.method == "poly":
        progress.set(0.2, f"Fitting polynomials of degree {opts.degree}")
        V = np.vander(tc, opts.degree + 1)
        fitted = np.full(y.shape, np.nan)
        pval = np.full(m, np.nan)
        rate = np.full(m, np.nan)
        full = ok.all(0)
        groups = [np.flatnonzero(full)] + [[j] for j in np.flatnonzero(~full & (ok.sum(0) >
                                                                              opts.degree + 2))]
        for cols in groups:
            if len(cols) == 0:
                continue
            rows = ok[:, cols[0]] if len(cols) == 1 else np.ones(n_steps, bool)
            A = V[rows]
            Y = y[rows][:, cols]
            coef, *_ = np.linalg.lstsq(A, Y, rcond=None)
            fit = V @ coef
            fitted[:, cols] = fit
            nn = rows.sum()
            resid = Y - A @ coef
            ssr = (resid ** 2).sum(0)
            sst = ((Y - Y.mean(0)) ** 2).sum(0)
            k = opts.degree
            with np.errstate(invalid="ignore", divide="ignore"):
                fstat = ((sst - ssr) / k) / (ssr / (nn - k - 1))
            pval[cols] = _f_pvalue(fstat, k, nn - k - 1)
            tt = tc[rows]
            span = tt.max() - tt.min()
            rate[cols] = (fit[rows][-1] - fit[rows][0]) / span * per if span > 0 else np.nan
        notes.append("polynomial: the trend is the mean rate of the fit over the period")
        n_eff = ok.sum(0).astype(float)
        return TrendResult(rate, pval, fitted, n_eff, notes)

    slope, icpt, n, sxx = _ols(y, tc, ok)
    if opts.method == "ols":
        progress.set(0.4, "Least squares at every point")
        fit = icpt + slope * tc[:, None]
        resid = np.where(ok, y - fit, np.nan)
        rok = np.isfinite(resid)
        n_eff = n.copy()
        if opts.autocorr:
            r1 = np.clip(np.nan_to_num(_lag1_cols(np.where(rok, resid, 0), rok)), -0.99, 0.99)
            n_eff = np.clip(n * (1 - r1) / (1 + r1), 3.0, n)
        with np.errstate(invalid="ignore", divide="ignore"):
            se = np.sqrt(np.nansum(resid ** 2, 0) / (n_eff - 2) / sxx)
            tstat = slope / se
        p = t_pvalue(tstat, n_eff - 2)
        bad = n < 4
        out = np.where(bad, np.nan, slope * per)
        return TrendResult(out, np.where(bad, np.nan, p), fit,
                           n_eff, notes)

    # Theil–Sen with the Mann–Kendall test.
    progress.set(0.2, "Theil–Sen: slopes between pairs of steps")
    pairs_total = n_steps * (n_steps - 1) // 2
    rng = np.random.default_rng(12345)
    budget = max(1000, PAIR_BUDGET // max(m, 1))
    if pairs_total > budget:
        k = budget
        i = rng.integers(0, n_steps, k)
        j = rng.integers(0, n_steps, k)
        keep = i != j
        i, j = np.minimum(i[keep], j[keep]), np.maximum(i[keep], j[keep])
        notes.append(f"Theil–Sen from {i.size:,} of the {pairs_total:,} pairs of steps")
    else:
        i, j = np.triu_indices(n_steps, 1)
    slopes = np.empty((i.size, m))
    chunk = max(1, PAIR_BUDGET // max(m, 1))
    for a in range(0, i.size, chunk):
        b = min(i.size, a + chunk)
        dt = (t[j[a:b]] - t[i[a:b]])[:, None]
        with np.errstate(invalid="ignore", divide="ignore"):
            slopes[a:b] = (y[j[a:b]] - y[i[a:b]]) / np.where(dt == 0, np.nan, dt)
    with np.errstate(invalid="ignore"), F._quiet_nan():
        sen = np.nanmedian(slopes, axis=0)
        icpt_s = np.nanmedian(y - sen * tc[:, None], axis=0)
    progress.set(0.7, "The Mann–Kendall test")
    S = np.zeros(m)
    for lag in range(1, n_steps):
        d = y[lag:] - y[:-lag]
        S += np.nansum(np.sign(d), axis=0)
    var = n * (n - 1) * (2 * n + 5) / 18.0
    n_eff = n.copy()
    if opts.autocorr:
        fit = icpt_s + sen * tc[:, None]
        resid = np.where(ok, y - fit, 0.0)
        r1 = np.clip(np.nan_to_num(_lag1_cols(resid, ok)), -0.99, 0.99)
        n_eff = np.clip(n * (1 - r1) / (1 + r1), 3.0, n)
        var = var * n / n_eff
    with np.errstate(invalid="ignore", divide="ignore"):
        z = (S - np.sign(S)) / np.sqrt(var)
    from scipy.stats import norm
    p = 2.0 * norm.sf(np.abs(z))
    bad = n < 4
    fitted = icpt_s + sen * tc[:, None]
    return TrendResult(np.where(bad, np.nan, sen * per), np.where(bad, np.nan, p), fitted,
                       n_eff, notes)


def _f_pvalue(f, d1, d2):
    """The upper-tail p-value of F(d1, d2), elementwise. Borrowed: scipy.stats.f."""
    from scipy.stats import f as f_dist
    f = np.asarray(f, dtype=float)
    return f_dist.sf(f, d1, np.broadcast_to(np.asarray(d2, dtype=float), f.shape))


def year_fraction(cal: Optional[F.Calendar], n: int) -> Tuple[np.ndarray, str]:
    """The steps' times in years (and a note when the dates aren't known)."""
    if cal is None:
        return np.arange(n, dtype=float), "the dates aren't known: one step counted as a year"
    return cal.years + (cal.months - 1) / 12.0 + (cal.days - 1) / 365.25, ""


# ===========================================================================
# xarray in, xarray out
# ===========================================================================
def run_series(da, time_dim: str, opts: SeriesOptions, var_name: str = "", lat_name: str = "",
               lon_name: str = "", units: str = "", label: str = "", source: str = "",
               xr=None, progress=QUIET):
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a time series needs a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    values = read_values(da, time_dim, sp.dims, progress.part(0.0, 0.7), "the data")
    progress.set(0.75, "The area mean")
    w = sp.weights() if opts.area_weight else np.ones(sp.shape)
    series = F.area_mean(values, w) if sp.dims else values.reshape(-1)
    times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    cal = F.calendar_of(times)
    vals, labels, dates = resample(series, cal, opts)
    if not vals.size:
        raise ValueError("no complete month, season or year in the time span")
    smooth = running_mean(vals, opts.smooth) if opts.smooth > 1 else None
    how = {"native": "as stored", "monthly": "monthly means", "seasonal": "seasonal means",
           "annual": "annual means"}[opts.resample]
    season = "" if opts.season in ("", "all", None) else f", {opts.season} only"
    weighted = "cos-latitude weighted " if opts.area_weight and sp.dims else ""
    summary = (f"The {weighted}area mean, {how}{season}: {vals.size} values"
               + (f", running mean of {opts.smooth}" if smooth is not None else "")
               + (f"; mean {F.fmt(np.nanmean(vals))} {units}".rstrip() if vals.size else ""))
    name = f"{var_name or 'field'}_mean"
    tdim = time_dim
    if opts.resample == "native":
        idx = np.arange(series.size)
        if season:
            idx = idx[np.isin(cal.months, F.SEASON_MONTHS[opts.season])]
        tc = F.time_coord(da, time_dim, idx)
    else:
        tc = (tdim, np.array(dates, dtype="datetime64[ns]"), {"long_name": "time"})
    coords = {tdim: tc} if tc is not None else {}
    dims = (tdim,) if tc is not None else ("step",)
    data_vars: Dict[str, Any] = {
        name: (dims, vals, {"long_name": f"{label or var_name}: {weighted}area mean, "
                                         f"{how}{season}", "units": units})}
    if smooth is not None:
        data_vars[f"{name}_smoothed"] = (dims, smooth, {
            "long_name": f"The same, {opts.smooth}-step running mean", "units": units})
    ds = xr.Dataset(data_vars, coords=coords,
                    attrs={"title": f"Time series of {label or var_name}", "source": source,
                           "history": "Climate Analysis (Plot Studio): time series",
                           "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
                           "summary": summary})
    lines = [(smooth, f"running mean ({opts.smooth})")] if smooth is not None else []
    plots = [F.Plot(f"{label or var_name}: {how}{season}", "series", vals, label=units,
                    x_labels=F.short_labels(labels), lines=lines)]
    progress.set(1.0, "Time series done")
    return ds, F.FieldsResult(plots, None, None, summary)


def run_trends(da, time_dim: str, opts: TrendOptions, var_name: str = "", lat_name: str = "",
               lon_name: str = "", units: str = "", label: str = "", source: str = "",
               xr=None, progress=QUIET):
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a trend needs a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    values = read_values(da, time_dim, sp.dims, progress.part(0.0, 0.5), "the data")
    times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    cal = F.calendar_of(times)
    t, tnote = year_fraction(cal, values.shape[0])
    y = values.reshape(values.shape[0], -1)
    res = solve(y, t, opts, progress.part(0.5, 0.95))
    if tnote:
        res.notes.append(tnote)
    shape = sp.shape
    trend = res.trend.reshape(shape) if shape else res.trend.reshape(())
    pval = res.pvalue.reshape(shape) if shape else res.pvalue.reshape(())
    method = {"ols": "Least-squares", "theilsen": "Theil–Sen",
              "poly": f"Polynomial (degree {opts.degree})"}[opts.method]
    tunits = f"{units} per {opts.per}" if units else f"per {opts.per}"
    sig = float(opts.significance)
    ok = np.isfinite(res.pvalue)
    share = 100.0 * np.mean(res.pvalue[ok] < sig) if ok.any() else 0.0
    summary = (f"{method} trend per {opts.per}, {values.shape[0]} steps; significant "
               f"(p < {sig:g}) at {share:.0f}% of the points")
    if not shape:
        summary = (f"{method} trend: {F.fmt(float(trend))} {tunits}, p = "
                   f"{F.fmt(float(pval), 3)}")
    if res.notes:
        summary += "; " + "; ".join(res.notes)
    name = var_name or "field"
    dims = tuple(sp.dims)
    coords = dict(sp.coords)
    data_vars: Dict[str, Any] = {}
    if opts.output in ("trend", "both"):
        data_vars[f"{name}_trend"] = (dims, trend, {"long_name": f"{method} trend of "
                                                                 f"{label or name}",
                                                   "units": tunits})
        data_vars[f"{name}_trend_pvalue"] = (dims, pval, {
            "long_name": "Two-sided p-value of the trend"
                         + (" (Mann–Kendall)" if opts.method == "theilsen" else "")
                         + (", allowing for autocorrelation" if opts.autocorr
                            and opts.method != "poly" else ""), "units": "1"})
    if opts.output in ("detrended", "both"):
        with np.errstate(invalid="ignore"), F._quiet_nan():
            mean_fit = np.nanmean(res.fitted, axis=0)
        det = (y - res.fitted + mean_fit).reshape(values.shape)
        tc = F.time_coord(da, time_dim)
        if tc is not None:
            coords[time_dim] = tc
        data_vars[f"{name}_detrended"] = ((time_dim,) + dims, det, {
            "long_name": f"{label or name} without its {method.lower()} trend (time mean "
                         "kept)", "units": units})
    ds = xr.Dataset(data_vars, coords=coords,
                    attrs={"title": f"Trend of {label or name}", "source": source,
                           "history": "Climate Analysis (Plot Studio): trends",
                           "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
                           "summary": summary})
    # The quick look.
    w = sp.weights()
    series = F.area_mean(values, w) if shape else values.reshape(-1)
    fit_series = F.area_mean(res.fitted.reshape(values.shape), w) if shape \
        else res.fitted.reshape(-1)
    tl = F.short_labels(cal.labels) if cal else []
    plots = []
    if shape:
        plots.append(F.Plot(f"{method} trend ({tunits})\n(hatched: p < {sig:g})", "map",
                            trend, label=tunits, diverging=True,
                            hatch=np.where(np.isfinite(pval), pval < sig, False)))
        plots.append(F.Plot(f"p-value (significant: p < {sig:g})", "map", pval, label="p"))
    else:
        plots.append(F.Plot("Trend", "text", text=summary))
    plots.append(F.Plot("Area mean and its fitted trend" if shape else "The series and its "
                        "fitted trend", "series", series, label=units, x_labels=tl,
                        lines=[(fit_series, "fitted trend")]))
    if opts.output in ("detrended", "both"):
        det_series = F.area_mean(det, w) if shape else det.reshape(-1)
        plots.append(F.Plot("Detrended area mean" if shape else "Detrended series", "series",
                            det_series, label=units, x_labels=tl))
    main = f"{name}_trend" if opts.output != "detrended" else f"{name}_detrended"
    progress.set(1.0, "Trends done")
    return ds, F.FieldsResult(plots, sp.lon, sp.lat, summary), main
