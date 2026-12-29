"""
stats.py

The numbers of a field, for the "Show the numbers" window (no Qt): how many
values and how many missing, minimum, maximum, mean, spread and percentiles,
area-weighted where the grid's latitudes are known; a histogram; and curves
fitted to it (a normal distribution, or a smoothed one), counted per value
or weighted by area (cos latitude: each bar is then the share of the area).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

#: Percentiles reported (and the 2-98 range suggested for levels).
PERCENTILES = (1, 2, 5, 25, 50, 75, 95, 98, 99)
#: Histogram bins: the default and the range offered.
BINS_DEFAULT = 15
BINS_MIN, BINS_MAX = 3, 120
#: The smoothed curve (kernel density) is worked out on at most this many values.
KDE_MAX_POINTS = 20000


@dataclass
class Summary:
    """The numbers of one field (all None when nothing is valid)."""
    n: int = 0                      # values, missing included
    valid: int = 0                  # finite values
    missing_pct: float = 0.0
    min: Optional[float] = None
    max: Optional[float] = None
    mean: Optional[float] = None
    std: Optional[float] = None
    median: Optional[float] = None
    skew: Optional[float] = None
    #: {percentile: value}
    pct: Dict[int, float] = field(default_factory=dict)
    #: Area-weighted mean and spread (cos latitude), when latitudes are known.
    wmean: Optional[float] = None
    wstd: Optional[float] = None
    #: Area-weighted percentiles {percentile: value}, when latitudes are known.
    wpct: Dict[int, float] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.valid > 0

    def rows(self) -> List[Tuple[str, str]]:
        """(name, value) pairs for a table, in reading order."""
        if not self.ok:
            return [("Values", f"{self.n:,}"), ("Missing", "all")]
        out = [("Values", f"{self.valid:,} of {self.n:,}"),
               ("Missing", f"{self.missing_pct:.1f}%"),
               ("Minimum", fmt(self.min)), ("Maximum", fmt(self.max)),
               ("Mean", fmt(self.mean)), ("Std. deviation", fmt(self.std)),
               ("Median", fmt(self.median)),
               ("2% – 98%", f"{fmt(self.pct.get(2))} to {fmt(self.pct.get(98))}"),
               ("25% – 75%", f"{fmt(self.pct.get(25))} to {fmt(self.pct.get(75))}"),
               ("Skewness", fmt(self.skew, 3))]
        if self.wmean is not None:
            out.insert(6, ("Area-weighted mean", fmt(self.wmean)))
            out.insert(7, ("Area-weighted std.", fmt(self.wstd)))
        return out


def number_rows(s: "Summary") -> List[Tuple[str, Optional[float]]]:
    """(statistic, number) for a file: every number of `s` unrounded (the
    table on screen shows them rounded and in pairs)."""
    rows: List[Tuple[str, Optional[float]]] = [
        ("Values", float(s.valid)), ("Points (missing included)", float(s.n)),
        ("Missing (%)", float(s.missing_pct)), ("Minimum", s.min), ("Maximum", s.max),
        ("Mean", s.mean), ("Standard deviation", s.std)]
    if s.wmean is not None:
        rows += [("Area-weighted mean", s.wmean), ("Area-weighted std.", s.wstd)]
    rows.append(("Median", s.median))
    rows += [(f"Percentile {p}", v) for p, v in sorted(s.pct.items())]
    rows += [(f"Area-weighted percentile {p}", v) for p, v in sorted(s.wpct.items())]
    rows.append(("Skewness", s.skew))
    return rows


#: Save the statistics as: the file name's ending, and in words.
SAVE_KINDS = ((".csv", "CSV"), (".txt", "Text (tab-separated)"), (".xlsx", "Excel"))


def save_numbers(path: str, names: Sequence[str], summaries: Sequence["Summary"],
                 units: str = "") -> str:
    """The statistics of one field or more (a column each, the statistics down
    the side) written to `path`: CSV, tab-separated text or Excel, by its
    ending. Returns the kind written. Borrowed: pandas' to_csv, to_excel."""
    import os

    import pandas as pd
    ext = os.path.splitext(path)[1].lower()
    if ext not in dict(SAVE_KINDS):
        raise ValueError("Save the statistics as .csv, .txt or .xlsx")
    columns = {}
    stats_names: List[str] = []
    for name, s in zip(names, summaries, strict=False):
        rows = number_rows(s)
        for k, _v in rows:
            if k not in stats_names:
                stats_names.append(k)
        columns[f"{name} ({units})" if units else str(name)] = dict(rows)
    frame = pd.DataFrame({c: [vals.get(k) for k in stats_names] for c, vals in columns.items()},
                         index=pd.Index(stats_names, name="Statistic"))
    if ext == ".xlsx":
        try:
            frame.to_excel(path, sheet_name="Statistics")
        except ImportError as exc:
            raise ValueError("Excel files need openpyxl: conda install openpyxl") from exc
        return "Excel"
    frame.to_csv(path, sep="\t" if ext == ".txt" else ",")
    return dict(SAVE_KINDS)[ext]


#: The table's rows in groups, for bands of shading: how many, the range, the
#: middle and the spread, percentiles, the shape.
ROW_GROUPS = (("Values", "Missing"),
              ("Minimum", "Maximum"),
              ("Mean", "Std. deviation", "Area-weighted mean", "Area-weighted std.", "Median"),
              ("2% – 98%", "25% – 75%"),
              ("Skewness",))


def row_group(name: str) -> int:
    """Which group (ROW_GROUPS) a table row is in (the last one if unknown)."""
    for i, names in enumerate(ROW_GROUPS):
        if name in names:
            return i
    return len(ROW_GROUPS)


def fmt(v: Optional[float], digits: int = 5) -> str:
    if v is None or not math.isfinite(v):
        return "–"
    return f"{v:.{digits}g}"


def valid_values(z) -> np.ndarray:
    """The finite values of `z` (masked and NaN left out), flat, as float."""
    a = np.ma.filled(np.ma.asarray(z, dtype=float), np.nan).ravel()
    return a[np.isfinite(a)]


def area_weights(z, lat) -> Optional[np.ndarray]:
    """The area of each value of `z` (relative), when `lat` gives the
    latitudes of its rows (1-D) or of each point (same shape); else None.
    As the map's means weigh them (preprocess.lat_area_weights)."""
    if lat is None:
        return None
    from esdtools.core import preprocess as P
    try:
        z = np.asarray(z)
        lat = np.asarray(lat, dtype=float)
        if lat.shape == z.shape:
            w = P.lat_area_weights(lat)
        elif z.ndim == 2 and lat.ndim == 1 and lat.size == z.shape[0]:
            w = np.broadcast_to(P.lat_weights(lat)[:, None], z.shape)
        else:
            return None
    except (TypeError, ValueError):
        return None
    if not np.all(np.isfinite(w)) or np.nanmax(np.abs(lat)) > 90.0001:
        return None
    return np.clip(w, 0.0, None)


def valid_weights(z, lat) -> Optional[np.ndarray]:
    """The area weights (see area_weights) of the finite values of `z`, flat
    and in the order valid_values gives them; None without latitudes."""
    w = area_weights(z, lat)
    if w is None:
        return None
    a = np.ma.filled(np.ma.asarray(z, dtype=float), np.nan).ravel()
    ww = np.asarray(w, dtype=float).ravel()[np.isfinite(a)]
    return ww if ww.size and ww.sum() > 0 else None


def nan_average(values, weights, axis=None):
    """The weighted mean of `values` along `axis` (every value: None), missing
    values (NaN) and their weights left out; NaN where nothing is left or the
    weights left add up to nothing. `weights` as numpy.average takes them:
    the values' shape, or 1-D along `axis`. Borrowed: numpy.ma.average."""
    v = np.ma.masked_invalid(np.asarray(values, dtype=float))
    w = np.asarray(weights, dtype=float)
    if axis is not None and w.ndim == 1 and v.ndim > 1:
        shape = [1] * v.ndim
        shape[axis] = -1
        w = np.broadcast_to(w.reshape(shape), v.shape)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean, total = np.ma.average(v, axis=axis, weights=w, returned=True)
        mean = np.ma.masked_where(~(np.ma.filled(total, 0.0) > 0), mean)
    out = np.ma.filled(mean.astype(float), np.nan)
    return float(out) if np.ndim(out) == 0 else out


def weighted_percentiles(values, weights, qs: Sequence[float]) -> List[float]:
    """Percentiles `qs` (0-100) of `values` counting each by its weight: the
    smallest value with at least that share of the weight at or below it.
    Borrowed: numpy.percentile(weights=..., method="inverted_cdf")
    (Hyndman & Fan 1996, definition 1)."""
    v = np.asarray(values, dtype=float)
    w = np.asarray(weights, dtype=float)
    if not v.size or w.sum() <= 0:
        return [math.nan for _q in qs]
    out = np.percentile(v, np.asarray(qs, dtype=float), weights=w, method="inverted_cdf")
    return [float(x) for x in np.atleast_1d(out)]


def summarize(z, lat=None) -> Summary:
    """The numbers of field `z` (any shape; masked or NaN values count as
    missing), area-weighted too when `lat` is given (see area_weights)."""
    a = np.ma.filled(np.ma.asarray(z, dtype=float), np.nan)
    n = int(a.size)
    good = np.isfinite(a)
    v = a[good]
    s = Summary(n=n, valid=int(v.size),
                missing_pct=100.0 * (1.0 - v.size / n) if n else 0.0)
    if not v.size:
        return s
    s.min, s.max = float(v.min()), float(v.max())
    s.mean = float(v.mean())
    s.std = float(v.std())
    q = np.percentile(v, PERCENTILES)
    s.pct = {p: float(x) for p, x in zip(PERCENTILES, q, strict=True)}
    s.median = s.pct[50]
    if s.std > 0:
        from scipy.stats import skew
        s.skew = float(skew(v))
    w = area_weights(z, lat)
    if w is not None:
        ww = np.asarray(w, dtype=float)[good]
        if ww.sum() > 0:
            s.wmean = float(np.average(v, weights=ww))
            s.wstd = float(math.sqrt(np.average((v - s.wmean) ** 2, weights=ww)))
            s.wpct = dict(zip(PERCENTILES, weighted_percentiles(v, ww, PERCENTILES), strict=True))
    return s


def auto_bins(values: np.ndarray) -> int:
    """A sensible number of bins (Freedman–Diaconis), within BINS_MIN..60."""
    v = np.asarray(values, dtype=float)
    if v.size < 2:
        return BINS_DEFAULT
    q25, q75 = np.percentile(v, [25, 75])
    width = 2.0 * (q75 - q25) / v.size ** (1 / 3)
    if width <= 0:
        return BINS_DEFAULT
    return int(np.clip(math.ceil((v.max() - v.min()) / width), BINS_MIN, 60))


#: The histogram's horizontal axis: from where to where (x_range).
RANGE_MODES = (("Full range", "full"), ("1% – 99%", "p1"), ("2% – 98%", "p2"),
               ("5% – 95%", "p5"), ("Mean ± 1σ", "s1"), ("Mean ± 2σ", "s2"),
               ("Mean ± 3σ", "s3"), ("Manual", "manual"))


def x_range(mode: str, summary: "Summary", area: bool = False,
            manual: Tuple[Optional[float], Optional[float]] = (None, None)
            ) -> Tuple[float, float]:
    """The histogram's axis from `lo` to `hi` for a RANGE_MODES `mode`: the
    data's whole range, between two percentiles (area-weighted ones with
    `area`, when known), the mean ± 1, 2 or 3 standard deviations (never
    past the data), or `manual` (lo, hi): a missing end is the data's."""
    s = summary
    if s.min is None or s.max is None:
        return (0.0, 1.0)
    full = (float(s.min), float(s.max))
    lo, hi = full
    pct = (s.wpct if area and s.wpct else s.pct) or {}
    if mode in ("p1", "p2", "p5"):
        a = {"p1": 1, "p2": 2, "p5": 5}[mode]
        if a in pct and (100 - a) in pct:
            lo, hi = float(pct[a]), float(pct[100 - a])
    elif mode in ("s1", "s2", "s3"):
        k = float(mode[1])
        mean, std = ((s.wmean, s.wstd) if area and s.wstd is not None else (s.mean, s.std))
        if mean is not None and std:
            lo, hi = max(full[0], mean - k * std), min(full[1], mean + k * std)
    elif mode == "manual":
        a, b = manual
        lo = full[0] if a is None else float(a)
        hi = full[1] if b is None else float(b)
    if not (np.isfinite(lo) and np.isfinite(hi)) or hi <= lo:
        return full
    return (lo, hi)


def outside(values: np.ndarray, lo: float, hi: float, weights=None) -> Tuple[float, float]:
    """The % of the values (of the area, with weights) below `lo` and above
    `hi`: what a histogram over [lo, hi] leaves out."""
    v = np.asarray(values, dtype=float)
    if not v.size:
        return (0.0, 0.0)
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    total = float(w.sum())
    if total <= 0:
        return (0.0, 0.0)
    return (100.0 * float(w[v < lo].sum()) / total, 100.0 * float(w[v > hi].sum()) / total)


def histogram(values: np.ndarray, bins: int, lo: Optional[float] = None,
              hi: Optional[float] = None, weights=None) -> Tuple[np.ndarray, np.ndarray]:
    """(counts, edges) of `values` in `bins` equal bins over [lo, hi] (the
    data's range when not given). With `weights` (one per value), each bar
    is the % of the total weight in it: with area weights, the % of the area."""
    v = np.asarray(values, dtype=float)
    if not v.size:
        return np.zeros(0), np.zeros(1)
    lo = float(v.min()) if lo is None else float(lo)
    hi = float(v.max()) if hi is None else float(hi)
    if hi <= lo:
        lo, hi = lo - 0.5, hi + 0.5
    bins = int(np.clip(bins, BINS_MIN, BINS_MAX))
    if weights is None:
        return np.histogram(v, bins=bins, range=(lo, hi))
    w = np.asarray(weights, dtype=float)
    counts, edges = np.histogram(v, bins=bins, range=(lo, hi), weights=w)
    total = w.sum()
    return (counts / total * 100.0 if total > 0 else counts), edges


def normal_curve(summary: Summary, edges: np.ndarray, count: float,
                 points: int = 200, weighted: bool = False) -> Tuple[np.ndarray, np.ndarray]:
    """(x, y): the normal distribution with the data's mean and spread (the
    area-weighted ones with `weighted`), in counts per bin (`count`: the
    total, e.g. 100 for % of the area), to lie over the histogram."""
    x = np.linspace(edges[0], edges[-1], points)
    mean, std = (summary.wmean, summary.wstd) if weighted else (summary.mean, summary.std)
    if not summary.ok or not std or mean is None:
        return x, np.zeros_like(x)
    from scipy.stats import norm
    width = (edges[-1] - edges[0]) / max(1, len(edges) - 1)
    return x, norm.pdf(x, mean, std) * count * width


def smooth_curve(values: np.ndarray, edges: np.ndarray, points: int = 200,
                 seed: int = 0, weights=None, count: Optional[float] = None
                 ) -> Tuple[np.ndarray, np.ndarray]:
    """(x, y): a smoothed histogram (a Gaussian kernel density, Scott's
    bandwidth: scipy.stats.gaussian_kde), in counts per bin (`count`: the total; default the number of
    values), each value counted by its weight when `weights` are given. At
    most KDE_MAX_POINTS values are used (an even sample of them), so it stays
    quick on big grids."""
    v = np.asarray(values, dtype=float)
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    x = np.linspace(edges[0], edges[-1], points)
    if v.size < 2 or w.sum() <= 0:
        return x, np.zeros_like(x)
    count = v.size if count is None else count
    if v.size > KDE_MAX_POINTS:
        pick = np.random.default_rng(seed).choice(v.size, KDE_MAX_POINTS, replace=False)
        v, w = v[pick], w[pick]
    if np.ptp(v) <= 0:
        return x, np.zeros_like(x)
    from scipy.stats import gaussian_kde
    y = gaussian_kde(v, bw_method="scott", weights=w)(x)
    width = (edges[-1] - edges[0]) / max(1, len(edges) - 1)
    return x, y * count * width


def in_levels(values: np.ndarray, levels: Sequence[float], weights=None) -> Dict[str, float]:
    """How the data falls against the levels: the % below the first, above
    the last, and in between (what the colorbar's end arrows cover); of the
    area, with area `weights`."""
    v = np.asarray(values, dtype=float)
    if not v.size or len(levels) < 2:
        return {}
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    if w.sum() <= 0:
        return {}
    lo, hi = float(np.min(levels)), float(np.max(levels))
    below = float(np.average(v < lo, weights=w)) * 100
    above = float(np.average(v > hi, weights=w)) * 100
    return {"below": below, "above": above, "inside": 100.0 - below - above}
