"""
meanstate.py

Mean state & variability: climatologies, anomalies and statistics (no Qt).

Climatology: each calendar month's, season's or year's statistic over the
base period (the dataset's time span). Seasons and years are first averaged
from their monthly means (weighted by the length of the month, if asked; a
DJF takes December of the year before), so daily and monthly data give the
same answer; "complete" leaves out a season or year missing a month.

Anomalies: departures from the climatology of each calendar month or day of
the year (or the whole-period mean), from the zonal mean (each latitude row's
mean), the meridional mean (each column's cos-latitude-weighted mean) or the
area-weighted mean of the whole domain; optionally divided by the standard
deviation of the same group (standardized).

Statistics: a statistic over time (a map), over the area (a series), along
longitude (time × latitude), along latitude (time × longitude) or over
everything (one number); area-weighted with cos(latitude) where latitude is
averaged over; for one season only, if asked.

The numpy cores take (steps × space) arrays; `run_*` take xarray DataArrays
and give back an xarray Dataset and a FieldsResult for the Results page.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET, read_values

STAT_NAMES = {"mean": "Mean", "median": "Median", "mode": "Mode",
              "std": "Standard deviation", "var": "Variance", "cov": "Covariance",
              "skew": "Skewness", "kurt": "Kurtosis (excess)", "percentile": "Percentile",
              "min": "Minimum", "max": "Maximum", "range": "Range",
              "iqr": "Interquartile range", "count": "Count of valid values"}


def _from_dict(cls, values):
    known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
    return cls(**known)


def _stat_units(stat: str, units: str) -> str:
    if stat in ("skew", "kurt", "count"):
        return "1"
    if stat in ("var", "cov"):
        return f"({units})^2" if units else ""
    return units


# ===========================================================================
# Climatology
# ===========================================================================
@dataclass
class ClimatologyOptions:
    period: str = "monthly"          # monthly | seasonal | annual | daily
    stat: str = "mean"               # mean | std | min | max | median
    weights: bool = True             # months by their length (seasons, years)
    complete: bool = True            # only complete seasons / years

    @classmethod
    def from_dict(cls, values):
        o = _from_dict(cls, values)
        o.period = o.period if o.period in ("monthly", "seasonal", "annual", "daily") \
            else "monthly"
        o.stat = o.stat if o.stat in ("mean", "std", "min", "max", "median") else "mean"
        return o


def monthly_means(values: np.ndarray, cal: F.Calendar):
    """{(year, month): the mean of that month's steps} (as stored for monthly data)."""
    out: Dict[Tuple[int, int], np.ndarray] = {}
    keys = list(zip(cal.years.tolist(), cal.months.tolist(), strict=True))
    for key in sorted(set(keys)):
        rows = np.asarray([k == key for k in keys])
        with np.errstate(invalid="ignore"), F._quiet_nan():
            out[key] = np.nanmean(values[rows], axis=0) if rows.sum() > 1 else values[rows][0]
    return out


def _weighted_mean(stack: List[np.ndarray], weights: List[float]) -> np.ndarray:
    x = np.stack(stack)
    w = np.asarray(weights, dtype=float).reshape((-1,) + (1,) * (x.ndim - 1))
    ok = np.isfinite(x)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ok, x * w, 0.0).sum(axis=0) / np.where(ok, w, 0.0).sum(axis=0)


def climatology(values: np.ndarray, cal: F.Calendar, opts: ClimatologyOptions
                ) -> Tuple[np.ndarray, List[str], str, List[int], List[str]]:
    """(climatology (k × space), labels, the new dimension ("" for annual), how
    many years/steps went into each, notes)."""
    if cal is None:
        raise ValueError("a climatology needs the dates of the steps")
    notes: List[str] = []
    space = values.shape[1:]

    def stat_of(stack):
        x = np.stack(stack).reshape(len(stack), -1)
        return F.reduce(x, opts.stat, ddof=1).reshape(space)

    if opts.period == "daily":
        doy = cal.doy
        days = sorted(set(doy.tolist()))
        out, counts = [], []
        for d in days:
            rows = doy == d
            out.append(stat_of(list(values[rows])))
            counts.append(int(rows.sum()))
        return np.stack(out), [f"Day {d}" for d in days], "dayofyear", counts, notes

    mm = monthly_means(values, cal)
    if opts.period == "monthly":
        out, labels, counts = [], [], []
        for m in range(1, 13):
            stack = [v for (y, mo), v in mm.items() if mo == m]
            if not stack:
                out.append(np.full(space, np.nan))
                counts.append(0)
            else:
                out.append(stat_of(stack))
                counts.append(len(stack))
            labels.append(F.MONTH_NAMES[m - 1])
        missing = [F.MONTH_NAMES[i] for i, c in enumerate(counts) if c == 0]
        if missing:
            notes.append("no data for " + ", ".join(missing))
        return np.stack(out), labels, "month", counts, notes

    if opts.period == "seasonal":
        groups = {name: {} for name in F.SEASON_MONTHS}
        for (y, m), v in mm.items():
            for name, months in F.SEASON_MONTHS.items():
                if m in months:
                    sy = y + 1 if (name == "DJF" and m == 12) else y
                    groups[name].setdefault(sy, []).append((m, y, v))
        out, labels, counts = [], [], []
        dropped = 0
        for name, years in groups.items():
            means = []
            for sy, parts in sorted(years.items()):
                if opts.complete and len(parts) < 3:
                    dropped += 1
                    continue
                w = [F.month_days(y, m) if opts.weights else 1.0 for m, y, _v in parts]
                means.append(_weighted_mean([v for _m, _y, v in parts], w))
            out.append(stat_of(means) if means else np.full(space, np.nan))
            labels.append(name)
            counts.append(len(means))
        if dropped:
            notes.append(f"{dropped} incomplete season(s) left out")
        return np.stack(out), labels, "season", counts, notes

    # annual
    years: Dict[int, List[Tuple[int, np.ndarray]]] = {}
    for (y, m), v in mm.items():
        years.setdefault(y, []).append((m, v))
    means, dropped = [], 0
    for y, parts in sorted(years.items()):
        if opts.complete and len(parts) < 12:
            dropped += 1
            continue
        w = [F.month_days(y, m) if opts.weights else 1.0 for m, _v in parts]
        means.append(_weighted_mean([v for _m, v in parts], w))
    if not means:
        raise ValueError("no complete year in the time span (switch off “Only "
                         "complete seasons / years” to use the parts there are)")
    if dropped:
        notes.append(f"{dropped} incomplete year(s) left out")
    return stat_of(means)[None], ["Annual"], "", [len(means)], notes


# ===========================================================================
# Anomalies
# ===========================================================================
@dataclass
class AnomalyOptions:
    kind: str = "time"               # time | zonal | meridional | global
    clim: str = "monthly"            # monthly | daily | total
    standardize: bool = False

    @classmethod
    def from_dict(cls, values):
        o = _from_dict(cls, values)
        o.kind = o.kind if o.kind in ("time", "zonal", "meridional", "global") else "time"
        o.clim = o.clim if o.clim in ("monthly", "daily", "total") else "monthly"
        return o


def _group_anomaly(values: np.ndarray, groups: Optional[np.ndarray], standardize: bool):
    out = np.array(values, dtype=float, copy=True)
    keys = np.zeros(values.shape[0], dtype=int) if groups is None else np.asarray(groups)
    with np.errstate(invalid="ignore", divide="ignore"), F._quiet_nan():
        for k in np.unique(keys):
            rows = keys == k
            out[rows] -= np.nanmean(values[rows], axis=0)
            if standardize:
                sd = np.nanstd(values[rows], axis=0, ddof=1) if rows.sum() > 1 else \
                    np.full(values.shape[1:], np.nan)
                out[rows] /= np.where(sd > 0, sd, np.nan)
    return out


def _along(values: np.ndarray, axis: int, w: Optional[np.ndarray], standardize: bool):
    """Departures from the (weighted) mean along `axis` of each step."""
    ok = np.isfinite(values)
    ww = np.ones_like(values) if w is None else np.broadcast_to(w, values.shape)
    with np.errstate(invalid="ignore", divide="ignore"), F._quiet_nan():
        sw = np.where(ok, ww, 0.0).sum(axis=axis, keepdims=True)
        mean = np.where(ok, values * ww, 0.0).sum(axis=axis, keepdims=True) / sw
        out = values - mean
        if standardize:
            var = np.where(ok, ww * out * out, 0.0).sum(axis=axis, keepdims=True) / sw
            out = out / np.where(var > 0, np.sqrt(var), np.nan)
    return out


def anomalies(values: np.ndarray, cal: Optional[F.Calendar], opts: AnomalyOptions,
              space: F.Space, x_dim: str = "", y_dim: str = "") -> Tuple[np.ndarray, List[str]]:
    """(anomalies, same shape as `values`, notes)."""
    notes: List[str] = []
    if opts.kind == "time":
        groups = None
        if opts.clim == "monthly" and cal is not None:
            groups = cal.months
        elif opts.clim == "daily" and cal is not None:
            groups = cal.doy
        elif opts.clim != "total":
            notes.append("the dates aren't known: anomalies from the whole-period mean")
        return _group_anomaly(values, groups, opts.standardize), notes
    w_space = space.weights()
    if opts.kind == "global":
        return _along(values.reshape(values.shape[0], -1), 1, w_space.reshape(1, -1),
                      opts.standardize).reshape(values.shape), notes
    if x_dim and x_dim == y_dim:
        raise ValueError("zonal and meridional anomalies need a latitude-longitude grid "
                         "(this one is a mesh of cells)")
    dim = x_dim if opts.kind == "zonal" else y_dim
    ax = space.axis(dim)
    if ax is None:
        raise ValueError(f"no {'longitude' if opts.kind == 'zonal' else 'latitude'} axis "
                         "to take the mean along")
    w = w_space[None] if opts.kind == "meridional" else None
    return _along(values, ax + 1, w, opts.standardize), notes


# ===========================================================================
# Statistics
# ===========================================================================
@dataclass
class StatisticsOptions:
    stat: str = "mean"
    over: str = "time"               # time | area | zonal | meridional | all
    q: float = 90.0
    bins: int = 50
    ddof: int = 1
    season: str = "all"
    area_weight: bool = True
    skipna: bool = True

    @classmethod
    def from_dict(cls, values):
        o = _from_dict(cls, values)
        o.stat = o.stat if o.stat in STAT_NAMES else "mean"
        o.over = o.over if o.over in ("time", "area", "zonal", "meridional", "all") \
            else "time"
        o.q, o.bins, o.ddof = float(o.q), int(o.bins), int(o.ddof)
        return o


def season_rows(cal: Optional[F.Calendar], season: str, n: int) -> np.ndarray:
    if season in (None, "", "all"):
        return np.ones(n, bool)
    if cal is None:
        raise ValueError("a season needs the dates of the steps")
    return np.isin(cal.months, F.SEASON_MONTHS[season])


def statistics(values: np.ndarray, opts: StatisticsOptions, space: F.Space,
               x_dim: str = "", y_dim: str = "", second: Optional[np.ndarray] = None
               ) -> Tuple[np.ndarray, List[str]]:
    """(the statistic, the dimensions it is on: "time" and/or space dims)."""
    dims = ["time"] + list(space.dims)
    if opts.over == "time":
        reduce_dims = ["time"]
    elif opts.over == "area":
        reduce_dims = list(space.dims)
    elif opts.over == "all":
        reduce_dims = dims
    else:
        if x_dim and x_dim == y_dim:
            raise ValueError("along longitude or latitude needs a latitude-longitude grid")
        dim = x_dim if opts.over == "zonal" else y_dim
        if not dim or dim not in space.dims:
            raise ValueError("no such axis to take the statistic along")
        reduce_dims = [dim]
    keep = [d for d in dims if d not in reduce_dims]
    order = [dims.index(d) for d in reduce_dims + keep]
    x = np.transpose(values, order)
    k = int(np.prod([values.shape[dims.index(d)] for d in reduce_dims]))
    out_shape = tuple(values.shape[dims.index(d)] for d in keep)
    x = x.reshape(k, -1)
    w = None
    if opts.area_weight and space.lat is not None and \
            any(d in reduce_dims for d in space.dims) and opts.over != "zonal":
        full = np.broadcast_to(space.weights()[None], values.shape)
        w = np.transpose(full, order).reshape(k, -1)
    if opts.stat == "cov":
        if second is None:
            raise ValueError("the covariance needs a second input (the card above)")
        if opts.over != "time":
            raise ValueError("the covariance is worked out over time (Over: Time)")
        y = np.transpose(second, order).reshape(k, -1)
        ok = np.isfinite(x) & np.isfinite(y)
        n = ok.sum(axis=0).astype(float)
        with np.errstate(invalid="ignore", divide="ignore"):
            mx = np.where(ok, x, 0).sum(axis=0) / n
            my = np.where(ok, y, 0).sum(axis=0) / n
            cov = np.where(ok, (x - mx) * (y - my), 0).sum(axis=0) / (n - opts.ddof)
        out = np.where(n > opts.ddof, cov, np.nan)
    else:
        out = F.reduce(x, opts.stat, w, q=opts.q, ddof=opts.ddof, bins=opts.bins,
                       skipna=opts.skipna)
    return out.reshape(out_shape) if out_shape else out.reshape(()), keep


# ===========================================================================
# xarray in, xarray out
# ===========================================================================
def _read(da, time_dim: str, progress, what="the data"):
    space_dims = [d for d in da.dims if d != time_dim]
    return read_values(da, time_dim, space_dims, progress, what)


def _attrs(kind: str, opts, summary: str, notes: Sequence[str], source: str) -> Dict[str, Any]:
    return {"title": f"{kind}", "source": source,
            "history": f"Climate Analysis (Plot Studio): {kind.lower()}",
            "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
            "summary": summary, "notes": "; ".join(notes)}


def run_climatology(da, time_dim: str, opts: ClimatologyOptions, var_name: str = "",
                    lat_name: str = "", lon_name: str = "", units: str = "", label: str = "",
                    source: str = "", xr=None, progress=QUIET):
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a climatology needs a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    cal = F.calendar_of(times)
    values = _read(da, time_dim, progress.part(0.0, 0.7))
    progress.set(0.75, "Working out the climatology")
    clim, labels, cdim, counts, notes = climatology(values, cal, opts)
    stat = STAT_NAMES.get(opts.stat, opts.stat)
    what = {"monthly": "each month", "seasonal": "each season", "annual": "the annual mean",
            "daily": "each day of the year"}[opts.period]
    first, last = (cal.labels[0][:10], cal.labels[-1][:10]) if cal else ("", "")
    summary = (f"{stat} of {what}, {first} to {last}"
               + (f"; {min(counts)}–{max(counts)} years each" if opts.period != "daily"
                  else f"; {min(counts)}–{max(counts)} steps each"))
    name = var_name or "field"
    coords = dict(sp.coords)
    if cdim:
        # Each entry labelled (Plot Studio lists them by these): the seasons by
        # name, as xarray's groupby("time.season") has them; months and days by
        # number, with their names alongside.
        if cdim == "month":
            cvals, cattrs = np.arange(1, 13), {"long_name": "month of the year",
                                               "units": "1"}
            coords["month_name"] = ("month", np.asarray(labels, dtype=object),
                                    {"long_name": "month"})
        elif cdim == "season":
            cvals = np.asarray(labels, dtype=object)
            cattrs = {"long_name": "season (DJF: December, January, February)",
                      "months": "; ".join(f"{k}: {' '.join(F.MONTH_NAMES[m - 1] for m in v)}"
                                          for k, v in F.SEASON_MONTHS.items() if k in labels)}
        else:
            cvals = np.asarray([int(t.split()[-1]) for t in labels])
            cattrs = {"long_name": "day of the year", "units": "1"}
            coords["day_label"] = ("dayofyear", np.asarray(
                [_day_label(int(d)) for d in cvals], dtype=object),
                {"long_name": "day of the year (in a year of 365 days)"})
        coords[cdim] = (cdim, cvals, cattrs)
        dims = (cdim,) + tuple(sp.dims)
        data = clim
    else:
        dims, data = tuple(sp.dims), clim[0]
    long = f"{stat} of {label or name}: climatology of {what}"
    ds = xr.Dataset({name: (dims, data, {"long_name": long,
                                         "units": _stat_units(opts.stat, units)})},
                    coords=coords, attrs=_attrs("Climatology", opts, summary, notes, source))
    diverging = False
    plots = [F.Plot(f"{lab}", "map", clim[i], label=_stat_units(opts.stat, units),
                    diverging=diverging) for i, lab in enumerate(labels[:24])]
    if opts.period == "daily" and len(labels) > 24:
        notes.append("the quick look shows the first 24 days; Plot Studio shows all")
    res = F.FieldsResult(plots, sp.lon, sp.lat, summary + ("; " + "; ".join(notes)
                                                             if notes else ""))
    progress.set(1.0, "Climatology done")
    return ds, res


def _day_label(doy: int) -> str:
    """Day 46 → "Feb 15" (a year of 365 days)."""
    left = int(doy)
    for m in range(1, 13):
        n = F.month_days(2001, m)
        if left <= n:
            return f"{F.MONTH_NAMES[m - 1]} {left}"
        left -= n
    return f"day {int(doy)}"


def run_anomalies(da, time_dim: str, opts: AnomalyOptions, var_name: str = "",
                  lat_name: str = "", lon_name: str = "", x_dim: str = "", y_dim: str = "",
                  units: str = "", label: str = "", source: str = "", xr=None,
                  progress=QUIET):
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("anomalies need a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    cal = F.calendar_of(times)
    values = _read(da, time_dim, progress.part(0.0, 0.6))
    progress.set(0.65, "Working out the anomalies")
    anom, notes = anomalies(values, cal, opts, sp, x_dim, y_dim)
    frm = {"time": {"monthly": "each calendar month's mean", "daily": "each day of the "
                    "year's mean", "total": "the whole-period mean"}[opts.clim],
           "zonal": "the zonal mean", "meridional": "the meridional mean",
           "global": "the domain's area-weighted mean"}[opts.kind]
    std = ", standardized" if opts.standardize else ""
    summary = f"Anomalies from {frm}{std}, {values.shape[0]} steps"
    name = f"{var_name or 'field'}_anomaly"
    out_units = "1" if opts.standardize else units
    coords = dict(sp.coords)
    tc = F.time_coord(da, time_dim)
    if tc is not None:
        coords[time_dim] = tc
    ds = xr.Dataset({name: ((time_dim,) + tuple(sp.dims), anom,
                            {"long_name": f"{label or var_name} anomaly from {frm}{std}",
                             "units": out_units})},
                    coords=coords, attrs=_attrs("Anomalies", opts, summary, notes, source))
    progress.set(0.9, "The quick look")
    with np.errstate(invalid="ignore"), F._quiet_nan():
        sd = np.nanstd(anom, axis=0, ddof=1) if anom.shape[0] > 1 else np.full(sp.shape, np.nan)
        mean = np.nanmean(anom, axis=0)
    series = F.area_mean(anom, sp.weights())
    tl = F.short_labels(cal.labels) if cal else []
    plots = []
    if opts.kind == "time":
        plots.append(F.Plot("Standard deviation of the anomalies", "map", sd, label=out_units))
        plots.append(F.Plot(f"Anomaly at {tl[-1] if tl else 'the last step'}", "map",
                            anom[-1], label=out_units, diverging=True))
    else:
        plots.append(F.Plot("Time mean of the anomalies", "map", mean, label=out_units,
                            diverging=True))
        plots.append(F.Plot("Their standard deviation over time", "map", sd,
                            label=out_units))
    plots.append(F.Plot("Area mean", "series", series, label=out_units, x_labels=tl))
    res = F.FieldsResult(plots, sp.lon, sp.lat, summary + ("; " + "; ".join(notes)
                                                             if notes else ""))
    progress.set(1.0, "Anomalies done")
    return ds, res


def run_statistics(da, time_dim: str, opts: StatisticsOptions, var_name: str = "",
                   lat_name: str = "", lon_name: str = "", x_dim: str = "", y_dim: str = "",
                   units: str = "", label: str = "", source: str = "", second=None,
                   xr=None, progress=QUIET):
    if xr is None:
        import xarray as xr
    if time_dim and time_dim in da.dims:
        sp = F.space_of(da, time_dim, lat_name, lon_name)
        times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) \
            else None
        values = _read(da, time_dim, progress.part(0.0, 0.6))
    else:                                      # no time axis: one step
        sp = F.space_of(da, None, lat_name, lon_name)
        times = None
        values = np.asarray(da.values, dtype=float)[None]
        time_dim = time_dim or "time"
    cal = F.calendar_of(times)
    rows = season_rows(cal, opts.season, values.shape[0])
    if not rows.any():
        raise ValueError(f"no steps in {opts.season}")
    values = values[rows]
    sec = None
    if second is not None:
        sec = np.asarray(second, dtype=float)
        if sec.shape[0] == rows.size:
            sec = sec[rows]
        if sec.shape != values.shape:
            raise ValueError("the second input isn't on the same steps and grid")
    progress.set(0.7, "Working out the statistic")
    out, keep = statistics(values, opts, sp, x_dim, y_dim, sec)
    stat = STAT_NAMES.get(opts.stat, opts.stat)
    if opts.stat == "percentile":
        stat = f"{opts.q:g}th percentile"
    over = {"time": "over time", "area": "over the area", "zonal": "along longitude",
            "meridional": "along latitude", "all": "over everything"}[opts.over]
    season = "" if opts.season in ("", "all") else f", {opts.season} only"
    summary = f"{stat} {over}{season}, {values.shape[0]} steps"
    out_units = _stat_units(opts.stat, units)
    name = f"{var_name or 'field'}_{opts.stat}"
    keep_dims = tuple(time_dim if d == "time" else d for d in keep)
    coords = {c: v for c, v in sp.coords.items() if set(v[0]) <= set(keep_dims)}
    tl = F.short_labels([t for t, r in zip(cal.labels, rows, strict=True) if r]) if cal else []
    if "time" in keep:
        tc = F.time_coord(da, time_dim, np.flatnonzero(rows))
        if tc is not None:
            coords[time_dim] = tc
    ds = xr.Dataset({name: (keep_dims, out, {"long_name": f"{stat} of {label or var_name} "
                                                          f"{over}{season}",
                                             "units": out_units})},
                    coords=coords, attrs=_attrs("Statistics", opts, summary, [], source))
    signed = opts.stat in ("mean", "median", "mode", "percentile", "skew", "kurt", "cov",
                           "min", "max")
    if out.ndim == 0:
        plots = [F.Plot(stat, "text", text=f"{stat} {over}{season}: "
                                           f"{F.fmt(float(out), 6)} {out_units}".strip())]
        summary += f": {F.fmt(float(out), 6)} {out_units}".rstrip()
    elif keep == ["time"]:
        plots = [F.Plot(f"{stat} {over}", "series", out, label=out_units, x_labels=tl)]
    elif "time" in keep:
        plots = [F.Plot(f"{stat} {over} (time down, {keep[1]} across)", "image", out,
                        label=out_units, x_labels=tl)]
    else:
        plots = [F.Plot(f"{stat} {over}{season}", "map", out, label=out_units,
                        diverging=signed and opts.stat in ("skew", "kurt", "cov"))]
    res = F.FieldsResult(plots, sp.lon if keep == list(sp.dims) else None,
                         sp.lat if keep == list(sp.dims) else None, summary)
    progress.set(1.0, "Statistics done")
    return ds, res
