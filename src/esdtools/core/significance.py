"""
significance.py

Is an anomaly in time significant? A p-value at every point, for the dots
(stippling) the Plot page draws where it is (render/fields.py).

    LEVELS                  Pre-process > Anomaly > Significance: off, 90/95/99 %
    why_not(p)              None when the layer's anomaly can be tested, else why not
    test(layer, store, var, info, p, shape)
        -> Result(pvalue, alpha, threshold, words) or raises ValueError

Two tests, depending on what the anomaly compares:

* A time mean (Averages) minus a climatology: is the mean of the averaged
  period different from the base period's? Each period is cut into years
  (a DJF season runs December to February, so it is one "year"), each year
  is averaged (weighed as the time mean is), and the two sets of yearly
  values are compared with Welch's t-test (two samples, unequal variances).
  Years with fewer steps than the rest (a period starting mid-year) are left
  out, so every value covers the same months.

* One step minus a climatology (no time mean): is this step outside what
  the base period's steps spread over? The step is compared with the
  climatology's steps (the same month, the same season, or every step) by
  the t-test for a new observation (a prediction interval):
      t = (x - mean) / (s * sqrt(1 + 1/n)),  n - 1 degrees of freedom.

Both treat the years as independent: a trend or year-to-year persistence
makes the test too generous (Wilks 2016). And testing every point of a map
finds some "significant" points by chance alone (5 % of them at 95 %): with
"Field significance" on, the false discovery rate is controlled instead
(Benjamini and Hochberg 1995; recommended for maps by Wilks 2016).

Borrowed: Welch's t statistic and its Welch-Satterthwaite degrees of freedom
as in scipy.stats.ttest_ind(equal_var=False)
(https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_ind.html),
the two-sided p-value from Student's t distribution with scipy.special.stdtr
(https://docs.scipy.org/doc/scipy/reference/generated/scipy.special.stdtr.html),
and the false-discovery-rate threshold of Benjamini and Hochberg (1995) as
Wilks (2016) writes it for maps:
    Benjamini, Y. and Hochberg, Y. (1995). Controlling the false discovery
    rate. J. Roy. Stat. Soc. B, 57, 289-300.
    Wilks, D. S. (2016). "The stippling shows statistically significant grid
    points": How research results are routinely overstated and
    overinterpreted, and what to do about it. Bull. Amer. Meteor. Soc., 97,
    2263-2273, https://doi.org/10.1175/BAMS-D-15-00267.1
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py)

#: Pre-process > Anomaly > Significance: the confidence level, or off.
LEVELS = {"off": "Off", "90": "90%", "95": "95%", "99": "99%"}

#: The anomalies in time this can test.
TESTABLE = ("time", "monthly", "seasonal")

#: Steps read at a time (so a long base period needn't fit in memory at once).
CHUNK = 24


@dataclass
class Result:
    pvalue: Any                # p at every point (NaN where it can't be said)
    alpha: float               # 0.05 for 95 %
    threshold: float           # significant where p <= threshold (alpha, or the FDR's)
    words: str                 # what was tested, for the notes and the caption
    fdr: bool = False

    @property
    def nbytes(self) -> int:                   # (for core/lru.py's budget)
        return int(getattr(self.pvalue, "nbytes", 0))

    def significant(self, p=None):
        """True where significant (of `p`, a cut-out's p-values, or the whole)."""
        p = self.pvalue if p is None else p
        with np.errstate(invalid="ignore"):
            return np.isfinite(p) & (p <= self.threshold)


def level(p: Dict[str, Any]) -> Optional[float]:
    """The confidence level (0.95), or None when the test is off."""
    key = str(p.get("sig_level") or "off")
    return None if key not in LEVELS or key == "off" else int(key) / 100.0


def why_not(p: Dict[str, Any]) -> Optional[str]:
    """None when the anomaly can be tested, else a few words why not."""
    if p.get("anomaly", "none") not in TESTABLE:
        return ("only an anomaly in time can be tested (from the time mean, the "
                "monthly or the seasonal climatology)")
    return None


# ---------------------------------------------------------------------------
# The two samples
# ---------------------------------------------------------------------------
def _season_years(info, var, idx: Sequence[int]) -> Optional[List[int]]:
    """The "year" of each step: its calendar year, or for a set of months
    that runs across New Year (DJF), the year it starts in. None when the
    times aren't dates."""
    from esdtools.core.step_dates import step_dates
    dates = step_dates(info, var)
    if dates is None:
        return None
    present = sorted({int(dates.months[i]) for i in idx})
    year_of = dates.season_years(present)      # (xarray's .dt.year and .dt.month)
    return [int(year_of[i]) for i in idx]


def blocks(info, var, idx: Sequence[int]) -> Tuple[List[List[int]], int]:
    """The steps `idx` cut into years (see _season_years), only the years
    with as many steps as the most: ([[steps of a year], ...], years left out).
    Without dates: each step on its own."""
    idx = list(idx)
    years = _season_years(info, var, idx)
    if years is None:
        return [[i] for i in idx], 0
    groups: Dict[int, List[int]] = {}
    for i, y in zip(idx, years, strict=True):
        groups.setdefault(y, []).append(i)
    full = max((len(g) for g in groups.values()), default=0)
    kept = [g for _y, g in sorted(groups.items()) if len(g) == full]
    return kept, len(groups) - len(kept)


class _Moments:
    """Running count, sum and sum of squares of fields, point by point
    (NaN left out), for the mean and the sample variance."""

    def __init__(self):
        self.n = self.s = self.ss = None

    def add(self, field) -> None:
        f = np.asarray(field, dtype=np.float64)
        ok = np.isfinite(f)
        v = np.where(ok, f, 0.0)
        if self.n is None:
            self.n, self.s, self.ss = ok.astype(np.float64), v, v * v
        else:
            self.n = self.n + ok
            self.s = self.s + v
            self.ss = self.ss + v * v

    def mean_var(self):
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.where(self.n > 0, self.s / np.maximum(self.n, 1), np.nan)
            var = np.where(self.n > 1, (self.ss - self.n * mean * mean)
                           / np.maximum(self.n - 1, 1), np.nan)
        return self.n, mean, np.maximum(var, 0.0)


def _fields(layer, store, var, info, steps_list, weights_how: str, horizontal):
    """Yield one field per entry of `steps_list` (a list of steps, averaged
    as `weights_how` says, or a single step), as the layer's map reads it."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    sel = dm.selection_for(layer, var)
    sel.pop(var.time_dim, None)
    da = info.dataset[layer.variable].isel(sel)
    tdim = var.time_dim
    singles = all(len(s) == 1 for s in steps_list)
    if singles:
        flat = [s[0] for s in steps_list]
        for k in range(0, len(flat), CHUNK):
            part = da.isel({tdim: flat[k:k + CHUNK]})
            part = part.load() if hasattr(part, "load") else part
            for j in range(int(part.sizes[tdim])):
                yield horizontal(part.isel({tdim: j}), var)
        return
    for steps in steps_list:
        w, _how = slicing.time_weights(info, var, list(steps), weights_how)
        w = np.asarray(w, dtype=float)
        weights = None if w.size == 0 or np.allclose(w, w[0]) else w
        part = da.isel({tdim: list(steps)})
        if getattr(part, "dtype", None) is not None and part.dtype.kind == "f" \
                and part.dtype.itemsize < 8:
            # In double precision: a float32 mean (temperatures near 288 K)
            # is off by ~1e-5 K, enough to move a p-value in its 4th digit.
            part = part.astype("float64")
        mean = dm._chunked_time_mean(part, tdim, weights)
        yield horizontal(mean, var)


# ---------------------------------------------------------------------------
# The tests
# ---------------------------------------------------------------------------
def _two_sided_p(t, dof):
    from scipy.special import stdtr
    with np.errstate(invalid="ignore"):
        return 2.0 * stdtr(dof, -np.abs(t))


def welch_p(na, ma, va, nb, mb, vb):
    """Welch's two-sample t-test, point by point, from each sample's size,
    mean and variance: the two-sided p-value (NaN where a sample has one
    value or both have no spread). Borrowed: scipy.stats.ttest_ind_from_stats
    (equal_var=False: Welch's t and the Welch-Satterthwaite degrees of freedom)."""
    import warnings
    from scipy.stats import ttest_ind_from_stats
    na, nb = np.asarray(na, float), np.asarray(nb, float)
    va, vb = np.asarray(va, float), np.asarray(vb, float)
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ok = (na > 1) & (nb > 1) & (va / na + vb / nb > 0)
        p = ttest_ind_from_stats(ma, np.sqrt(va), na, mb, np.sqrt(vb), nb,
                                 equal_var=False).pvalue
    return np.where(ok, p, np.nan)


def new_value_p(x, nb, mb, vb):
    """Is x outside what the sample (n, mean, variance) spreads over? The
    t-test for a new observation: t = (x - mean) / (s sqrt(1 + 1/n))."""
    with np.errstate(invalid="ignore", divide="ignore"):
        t = (np.asarray(x, float) - mb) / np.sqrt(vb * (1.0 + 1.0 / nb))
        ok = (nb > 1) & (vb > 0) & np.isfinite(x)
        return np.where(ok, _two_sided_p(t, np.where(ok, nb - 1.0, 1.0)), np.nan)


def fdr_threshold(p, alpha: float) -> float:
    """The largest p-value still significant when the false discovery rate
    is held at `alpha` (Benjamini and Hochberg 1995; Wilks 2016, eq. 3):
    the largest p_(i) <= (i / N) alpha, over the N points with a p-value.
    0 when none is."""
    flat = np.sort(np.asarray(p, float)[np.isfinite(p)].ravel())
    if not flat.size:
        return 0.0
    ok = flat <= alpha * np.arange(1, flat.size + 1) / flat.size
    return float(flat[np.flatnonzero(ok)[-1]]) if ok.any() else 0.0


def test(layer, store, var, info, p: Dict[str, Any], shape, horizontal) -> Result:
    """The p-value at every point of the layer's anomaly (see the module).
    `shape`: the drawn field's (the p-values must fit it); `horizontal`:
    how the layer's map turns a DataArray into that field."""
    from esdtools.core import slicing
    conf = level(p)
    if conf is None:
        raise ValueError("the test is off")
    reason = why_not(p)
    if reason:
        raise ValueError(reason)
    if not var.time_dim:
        raise ValueError("there is no time axis")
    alpha = 1.0 - conf
    n = var.size_of(var.time_dim)
    anomaly = p["anomaly"]
    timed = p.get("time_mean", "none") != "none"
    # The climatology's steps (sample B).
    if anomaly == "time":
        a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
        base = list(range(a, b + 1))
    elif timed:
        base, _w = slicing.time_steps(layer, var, info, slicing.clim_settings(p))
    else:
        base, _w = slicing.time_steps(layer, var, info, dict(p, time_mean="month_anomaly"))
    if len(base) < 2:
        raise ValueError("the climatology has fewer than 2 steps")
    span = slicing._years(info, var, min(base), max(base))
    anom_w = p.get("anom_weights") or "length"

    if p.get("time_mean") == "yearly":
        # Year by year: this year's season (one value) against the spread of
        # the climatology's years, each averaged first (the t-test for one
        # new value, as for a single step).
        steps, words_a = slicing.time_steps(layer, var, info, p)
        b_blocks, _b_out = blocks(info, var, base)
        if not steps or len(b_blocks) < 2:
            raise ValueError("the test needs this year's months and at least 2 years in the "
                             f"climatology (here {len(b_blocks)})")
        mb = _Moments()
        for f in _fields(layer, store, var, info, b_blocks, anom_w, horizontal):
            mb.add(f)
        nb, mean_b, vb = mb.mean_var()
        x = next(_fields(layer, store, var, info, [steps], p.get("time_weights", "length"),
                         horizontal))
        if np.shape(x) != tuple(shape):
            raise ValueError("the p-values don't fit the drawn field (a step changes its grid)")
        pv = new_value_p(x, nb, mean_b, vb)
        words = (f"t-test for one year: {words_a.split(' (')[0]} against the spread of "
                 f"{len(b_blocks)} years of the climatology ({span})")
    elif timed:
        steps, _w = slicing.time_steps(layer, var, info, p)
        a_blocks, a_out = blocks(info, var, steps)
        b_blocks, b_out = blocks(info, var, base)
        if len(a_blocks) < 2 or len(b_blocks) < 2:
            raise ValueError("Welch's t-test needs at least 2 years in the time mean and "
                             f"in the climatology (here {len(a_blocks)} and {len(b_blocks)})")
        ma, mb = _Moments(), _Moments()
        for f in _fields(layer, store, var, info, a_blocks, p.get("time_weights", "length"),
                         horizontal):
            ma.add(f)
        for f in _fields(layer, store, var, info, b_blocks, anom_w, horizontal):
            mb.add(f)
        na, mean_a, va = ma.mean_var()
        nb, mean_b, vb = mb.mean_var()
        if np.shape(mean_a) != tuple(shape):
            raise ValueError("the p-values don't fit the drawn field (a step changes its grid)")
        pv = welch_p(na, mean_a, va, nb, mean_b, vb)
        left = a_out + b_out
        overlap = bool(set(steps) & set(base))
        words = (f"Welch's t-test, {len(a_blocks)} years of the time mean against "
                 f"{len(b_blocks)} of the climatology ({span})"
                 + (f", {left} part-year{'s' if left != 1 else ''} left out" if left else "")
                 + (": the two periods overlap, which the test doesn't allow for"
                    if overlap else ""))
    else:
        mb = _Moments()
        for f in _fields(layer, store, var, info, [[i] for i in base], anom_w, horizontal):
            mb.add(f)
        nb, mean_b, vb = mb.mean_var()
        i = min(max(int(layer.time_index), 0), n - 1)
        x = next(_fields(layer, store, var, info, [[i]], anom_w, horizontal))
        if np.shape(x) != tuple(shape):
            raise ValueError("the p-values don't fit the drawn field (a step changes its grid)")
        pv = new_value_p(x, nb, mean_b, vb)
        what = {"time": "every step", "monthly": "the same month",
                "seasonal": "the same season"}[anomaly]
        words = (f"t-test for one step: this step against the spread of {what} in "
                 f"{span} ({len(base)} steps)")
    fdr = bool(p.get("sig_fdr"))
    threshold = fdr_threshold(pv, alpha) if fdr else alpha
    words = (f"{words}; {int(round(conf * 100))}% confidence"
             + (", false discovery rate held at "
                f"{int(round(alpha * 100))}% (Wilks 2016)" if fdr else ""))
    return Result(pvalue=pv, alpha=alpha, threshold=threshold, words=words, fdr=fdr)
