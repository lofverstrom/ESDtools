"""
fields.py

What the Mean state & variability analyses share (no Qt):

* the calendar of each step (year, month, day, day of the year, days in its
  month), from xarray's .dt accessor on the dates, so every calendar a file
  can have (standard, noleap, 360_day ...) counts its own days;
* means of each month, and weighted means of groups of months (seasons,
  years), with xarray's groupby;
* the spatial side of a DataArray: its dimensions, latitude and longitude on
  them, area weights (a regular grid's rows by their latitude bands' areas),
  and its coordinates for the output;
* weighted, missing-aware statistics along the first axis;
* FieldsResult: a result's quick look as a list of plots (maps, series,
  a histogram or a line of text) for the Results page.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
               "Nov", "Dec")
#: The seasons, each as its months in order (December first for DJF).
SEASON_MONTHS = {"DJF": (12, 1, 2), "MAM": (3, 4, 5), "JJA": (6, 7, 8), "SON": (9, 10, 11)}


# ---------------------------------------------------------------------------
# The calendar of each step
# ---------------------------------------------------------------------------
@dataclass
class Calendar:
    years: np.ndarray
    months: np.ndarray
    days: np.ndarray                   # day of the month
    labels: List[str]
    doy: np.ndarray                    # day of the year, 1..366 (1..360, 1..365)
    month_lengths: np.ndarray          # days in each step's month, in its calendar
    decimal_years: np.ndarray          # each step as a decimal year (1995.46), in its calendar

    def days_of(self, year: int, month: int) -> float:
        """Days in that month of the file's calendar (a month among the steps')."""
        if not hasattr(self, "_lengths"):
            self._lengths = {(int(y), int(m)): float(n) for y, m, n in
                             zip(self.years, self.months, self.month_lengths, strict=True)}
        return self._lengths[(int(year), int(month))]


def calendar_of(times) -> Optional[Calendar]:
    """The year, month, day, day of the year and days in the month of each
    step, in the dates' own calendar (None when the times aren't dates).
    Borrowed: xarray's .dt accessor (year, month, day, dayofyear,
    days_in_month), which reads numpy and cftime dates alike."""
    if times is None:
        return None
    import xarray as xr
    from esdtools.core import data_model as dm
    arr = np.asarray(times).ravel()
    try:
        dt = xr.DataArray(arr, dims=("time",)).dt
        parts = [np.asarray(getattr(dt, k).values, dtype=int)
                 for k in ("year", "month", "day", "dayofyear", "days_in_month")]
        labels = [t.text for t in dm.format_time_values(arr)]
    except (AttributeError, TypeError, ValueError):     # not dates
        return None
    years, months, days, doy, lengths = parts
    return Calendar(years, months, days, labels, doy, lengths,
                    np.asarray(dt.decimal_year.values, dtype=float))


def grouped(values: np.ndarray, keys: Sequence[Any], how: str = "mean", ddof: int = 0
            ) -> Tuple[np.ndarray, np.ndarray]:
    """(the groups' keys in sorted order, the mean, sum or standard deviation
    of each group's rows (rows × space), missing values left out). Borrowed:
    xarray's groupby(...).mean() / .sum() / .std()."""
    import xarray as xr
    values = np.asarray(values, dtype=float)
    da = xr.DataArray(values, dims=("row",) + tuple(f"d{i}" for i in range(values.ndim - 1)))
    key = xr.DataArray(np.asarray(keys), dims=("row",), name="group")
    g = da.groupby(key)
    with np.errstate(invalid="ignore", divide="ignore"), _quiet_nan():
        res = (g.std("row", ddof=ddof, skipna=True) if how == "std" else
               getattr(g, how)("row", skipna=True))
    first = np.moveaxis(np.asarray(res.values, dtype=float), list(res.dims).index("group"), 0)
    return np.asarray(res.coords["group"].values), first


def month_means(values: np.ndarray, cal: Calendar) -> Tuple[List[Tuple[int, int]], np.ndarray]:
    """((year, month) of each month there are steps in, in order; the mean of
    its steps (missing values left out), months × space): grouped()."""
    codes, mean = grouped(values, cal.years * 12 + (cal.months - 1))
    return [(int(k) // 12, int(k) % 12 + 1) for k in codes], mean


def group_means(values: np.ndarray, groups: Sequence[Any], weights: Sequence[float],
                need: Optional[int] = None) -> Tuple[List[Any], np.ndarray, List[int]]:
    """Weighted means of groups of rows of `values` (rows × space): (the
    groups in sorted order, their means, how many rows each had). A row whose
    group is None is left out; with `need`, a group with fewer rows is too.
    A missing value leaves out its weight. Borrowed: xarray's groupby(...).sum()
    (the sum of value × weight over the sum of the weights where there is a value)."""
    values = np.asarray(values, dtype=float)
    rows = [i for i, g in enumerate(groups) if g is not None]
    if not rows:
        return [], np.empty((0,) + values.shape[1:]), []
    labels = sorted({groups[i] for i in rows})
    code = {g: k for k, g in enumerate(labels)}
    codes = np.array([code[groups[i]] for i in rows])
    counts = np.bincount(codes, minlength=len(labels))
    x = values[rows]
    w = np.asarray(weights, dtype=float)[rows].reshape((-1,) + (1,) * (x.ndim - 1))
    ok = np.isfinite(x)
    _c, num = grouped(np.where(ok, x * w, np.nan), codes, "sum")
    _c, den = grouped(np.where(ok, w, 0.0), codes, "sum")
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = num / den
    keep = [k for k in range(len(labels)) if need is None or counts[k] >= need]
    return [labels[k] for k in keep], mean[keep], [int(counts[k]) for k in keep]


def season_year(year: int, month: int, name: str) -> int:
    """The year a month's season is labelled with: DJF by its December's year
    (December 2000 to February 2001 is DJF 2000), as xarray's seasonal
    resampling (resample(time="QS-DEC")) and Plot Studio label it."""
    return year - 1 if (name == "DJF" and month in (1, 2)) else year


#: Each month's season.
SEASON_OF = {m: name for name, months in SEASON_MONTHS.items() for m in months}


# ---------------------------------------------------------------------------
# Space
# ---------------------------------------------------------------------------
@dataclass
class Space:
    dims: List[str]
    shape: Tuple[int, ...]
    lat: Optional[np.ndarray] = None       # on `shape`
    lon: Optional[np.ndarray] = None
    coords: Dict[str, Any] = field(default_factory=dict)   # for the output Dataset

    def weights(self) -> np.ndarray:
        """Each point's area on `shape` (ones when the latitudes aren't known):
        a regular grid's rows by their bands' areas, other grids by
        cos(latitude), as Plot Studio's means (preprocess.lat_area_weights)."""
        if self.lat is None:
            return np.ones(self.shape)
        from esdtools.core.preprocess import lat_area_weights
        return np.asarray(lat_area_weights(self.lat), dtype=float)

    def axis(self, dim: Optional[str]) -> Optional[int]:
        return self.dims.index(dim) if dim and dim in self.dims else None


def space_of(da, time_dim: Optional[str], lat_name: str = "", lon_name: str = "") -> Space:
    """The spatial side of `da` (every dimension but time)."""
    from esdtools.tools.analysis.compute.eof import on_space
    dims = [d for d in da.dims if d != time_dim]
    shape = tuple(int(da.sizes[d]) for d in dims)
    sp = Space(dims, shape)
    for attr, name in (("lat", lat_name), ("lon", lon_name)):
        if name and name in getattr(da, "coords", {}):
            c = da[name]
            if set(c.dims) <= set(dims):
                setattr(sp, attr, on_space(c.values, c.dims, dims, shape))
    for cname in getattr(da, "coords", {}):
        c = da[cname]
        if cname != time_dim and len(c.dims) and set(c.dims) <= set(dims):
            sp.coords[str(cname)] = (tuple(c.dims), np.asarray(c.values), dict(c.attrs))
    return sp


def time_coord(da, time_dim: str, index=None):
    """(time_dim, values, attrs) for an output, the steps `index` of `da`."""
    if time_dim not in getattr(da, "coords", {}):
        return None
    t = np.asarray(da[time_dim].values)
    if index is not None:
        t = t[index]
    attrs = {k: v for k, v in dict(da[time_dim].attrs).items() if k != "bounds"}
    attrs.setdefault("long_name", "time")
    attrs.setdefault("standard_name", "time")
    return (time_dim, t, attrs)


def area_mean(values: np.ndarray, w: np.ndarray) -> np.ndarray:
    """The weighted mean over every axis but the first, missing values left out."""
    flat = values.reshape(values.shape[0], -1)
    ww = np.broadcast_to(np.asarray(w, dtype=float).reshape(-1), flat.shape)
    ok = np.isfinite(flat)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ok, flat * ww, 0.0).sum(axis=1) / np.where(ok, ww, 0.0).sum(axis=1)


# ---------------------------------------------------------------------------
# Weighted statistics along the first axis
# ---------------------------------------------------------------------------


def _quantile(x: np.ndarray, w: Optional[np.ndarray], q: float) -> np.ndarray:
    """The q (0..1) quantile of each column of `x` (k × m), NaNs left out,
    weighted when `w` is given (stats.weighted_percentiles: numpy's)."""
    if w is None:
        with np.errstate(all="ignore"), _quiet_nan():
            return np.nanquantile(x, q, axis=0)
    from esdtools.core.stats import weighted_percentiles     # (the one copy of the rule)
    out = np.full(x.shape[1], np.nan)
    for j in range(x.shape[1]):
        ok = np.isfinite(x[:, j]) & (w[:, j] > 0)
        if ok.any():
            out[j] = weighted_percentiles(x[ok, j], w[ok, j], [100.0 * q])[0]
    return out


class _quiet_nan:
    def __enter__(self):
        import warnings
        self._w = warnings.catch_warnings()
        self._w.__enter__()
        warnings.simplefilter("ignore", RuntimeWarning)

    def __exit__(self, *a):
        self._w.__exit__(*a)


def reduce(x: np.ndarray, stat: str, w: Optional[np.ndarray] = None, q: float = 90.0,
           ddof: int = 1, bins: int = 50, skipna: bool = True) -> np.ndarray:
    """Statistic `stat` of each column of `x` (k × m) along its first axis.

    `w`: weights (k × m, or k), None for equal ones. Missing values are left
    out (`skipna`), or make the column missing."""
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[:, None]
    k, m = x.shape
    weighted = w is not None and np.size(w) > 0 and \
        not np.allclose(np.asarray(w, dtype=float), np.ravel(w)[0])
    if w is None:
        w = np.ones((k, m))
    w = np.asarray(w, dtype=float)
    if w.ndim == 1:
        w = w[:, None]
    w = np.broadcast_to(w, (k, m))
    ok = np.isfinite(x) & (w > 0)
    any_missing = ~np.all(np.isfinite(x), axis=0)
    W = np.where(ok, w, 0.0)
    X = np.where(ok, x, 0.0)
    n = ok.sum(axis=0).astype(float)
    sw = W.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"), _quiet_nan():
        mean = (W * X).sum(axis=0) / sw
        d = np.where(ok, x - mean, 0.0)
        m2 = (W * d * d).sum(axis=0) / sw
        if stat == "count":
            out = n
        elif stat == "mean":
            out = mean
        elif stat in ("std", "var"):
            if weighted:
                v2 = (W * W).sum(axis=0)
                var = (W * d * d).sum(axis=0) / (sw - ddof * v2 / sw)
            else:
                var = (d * d).sum(axis=0) / (n - ddof)
            var = np.where(n > ddof, var, np.nan)
            out = np.sqrt(var) if stat == "std" else var
        elif stat == "skew":
            out = (W * d ** 3).sum(axis=0) / sw / m2 ** 1.5
        elif stat == "kurt":
            out = (W * d ** 4).sum(axis=0) / sw / m2 ** 2 - 3.0
        elif stat in ("min", "max", "range"):
            lo = np.nanmin(np.where(ok, x, np.nan), axis=0)
            hi = np.nanmax(np.where(ok, x, np.nan), axis=0)
            out = {"min": lo, "max": hi, "range": hi - lo}[stat]
        elif stat in ("median", "percentile", "iqr"):
            xx = np.where(ok, x, np.nan)
            ww = w if weighted else None
            if stat == "median":
                out = _quantile(xx, ww, 0.5)
            elif stat == "percentile":
                out = _quantile(xx, ww, float(q) / 100.0)
            else:
                out = _quantile(xx, ww, 0.75) - _quantile(xx, ww, 0.25)
        elif stat == "mode":
            out = _mode(x, W, ok, bins)
        else:
            raise ValueError(f"unknown statistic {stat!r}")
    out = np.asarray(out, dtype=float)
    out = np.where(n > 0, out, np.nan)
    if not skipna:
        out = np.where(any_missing, np.nan, out)
    return out


def _mode(x, W, ok, bins: int) -> np.ndarray:
    """The middle of the fullest of `bins` equal bins, column by column."""
    vals = x[ok]
    if not vals.size:
        return np.full(x.shape[1], np.nan)
    lo, hi = float(vals.min()), float(vals.max())
    if hi <= lo:
        return np.where(ok.any(axis=0), lo, np.nan)
    edges = np.linspace(lo, hi, int(bins) + 1)
    b = np.clip(np.searchsorted(edges, np.where(ok, x, lo), side="right") - 1, 0, int(bins) - 1)
    counts = np.zeros((int(bins), x.shape[1]))
    cols = np.broadcast_to(np.arange(x.shape[1]), x.shape)
    np.add.at(counts, (b[ok], cols[ok]), W[ok])
    centers = (edges[:-1] + edges[1:]) / 2
    return centers[np.argmax(counts, axis=0)]


# ---------------------------------------------------------------------------
# Quick looks for the Results page
# ---------------------------------------------------------------------------
@dataclass
class Plot:
    """One picture: a "map" (2-D values on lon/lat, or an image), a "series"
    (1-D, with time labels), a "hist" (samples, with lines at `marks`) or
    "text" (`text` alone)."""
    title: str
    kind: str = "map"
    values: Any = None
    label: str = ""                    # the colorbar's or the y axis's
    diverging: bool = False            # a colormap centred on zero
    x_labels: List[str] = field(default_factory=list)
    marks: List[Tuple[float, str]] = field(default_factory=list)
    text: str = ""
    hatch: Any = None                  # a mask hatched over a map
    #: More lines over a series: (values, label), dashed.
    lines: List[Tuple[Any, str]] = field(default_factory=list)
    #: A map's own longitudes/latitudes (None: the result's), e.g. a field
    #: before and after regridding.
    lon: Any = None
    lat: Any = None
    #: A map's colour range (None: from its values), to share it between maps.
    vmin: Optional[float] = None
    vmax: Optional[float] = None
    #: A "section" (values: y × x, on `x` and `y`) or a "profile" (values
    #: along `y`, drawn across; `lines` on `extra_y` each): the axes and titles.
    x: Any = None
    y: Any = None
    x_title: str = ""
    y_title: str = ""
    extra_y: List[Any] = field(default_factory=list)
    #: An "xy" plot (values against `x`; `lines` on the same x; `marks` as
    #: vertical lines) on log axes.
    log_x: bool = False
    log_y: bool = False
    #: Arrows over a "map" or a "section": (x part, y part) on the values'
    #: shape. "uv": east and north parts (the arrows point that way on the
    #: screen); "xy": parts in the plot's own units (a latitude–pressure
    #: section's degrees and hPa, so the arrows follow the axes' scales).
    arrows: Any = None
    arrow_angles: str = "uv"
    #: Lines over a "section": (x, y, label), drawn thin and labelled (the
    #: dispersion curves of equatorial waves, say).
    curves: List[Tuple[Any, Any, str]] = field(default_factory=list)


@dataclass
class FieldsResult:
    plots: List[Plot]
    lon: Optional[np.ndarray] = None
    lat: Optional[np.ndarray] = None
    summary_text: str = ""

    def summary(self) -> str:
        return self.summary_text


def fmt(v: float, digits: int = 4) -> str:
    return "–" if v is None or not math.isfinite(float(v)) else f"{float(v):.{digits}g}"


def short_labels(labels: Sequence[str], width: int = 10) -> List[str]:
    return [str(t)[:width] for t in labels]
