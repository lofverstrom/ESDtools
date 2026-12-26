"""
fields.py

What the Mean state & variability analyses share (no Qt):

* the calendar of each step (year, month, day, day of the year), read from
  the dates as Plot Studio shows them, so any calendar works;
* the spatial side of a DataArray: its dimensions, latitude and longitude on
  them, cos(latitude) area weights, and its coordinates for the output;
* weighted, missing-aware statistics along the first axis;
* FieldsResult: a result's quick look as a list of plots (maps, series,
  a histogram or a line of text) for the Results page.
"""
from __future__ import annotations

import calendar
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
    days: np.ndarray
    labels: List[str]

    @property
    def doy(self) -> np.ndarray:
        """Day of the year, 1..366 (a 360-day calendar gives 1..360)."""
        out = np.zeros(self.years.size, dtype=int)
        for i, (y, m, d) in enumerate(zip(self.years, self.months, self.days, strict=True)):
            out[i] = sum(month_days(int(y), k) for k in range(1, int(m))) + int(d)
        return out


def calendar_of(times) -> Optional[Calendar]:
    """The year, month and day of each step (None when the dates aren't known)."""
    if times is None:
        return None
    from esdtools.core import data_model as dm
    try:
        labels = [t.text for t in dm.format_time_values(np.asarray(times))]
    except Exception:                          # noqa: BLE001 - not dates
        return None
    ys, ms, ds = [], [], []
    for text in labels:
        try:
            y, m, d = text[:10].split("-")[:3]
            ys.append(int(y))
            ms.append(int(m))
            ds.append(int(d[:2]))
        except (ValueError, IndexError):
            return None
    return Calendar(np.asarray(ys), np.asarray(ms), np.asarray(ds), labels)


def month_days(year: int, month: int) -> int:
    """Days in a month of the standard calendar (weights for seasonal means)."""
    try:
        return calendar.monthrange(int(year), int(month))[1]
    except (ValueError, OverflowError):
        return 30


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
        """cos(latitude) on `shape` (ones when the latitudes aren't known)."""
        if self.lat is None:
            return np.ones(self.shape)
        return np.clip(np.cos(np.deg2rad(self.lat)), 0.0, None)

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
    weighted (each value at the middle of its weight) when `w` is given."""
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
