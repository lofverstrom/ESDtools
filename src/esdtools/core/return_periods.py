"""
return_periods.py

Return periods at a point (the Plot page's time-series windows): "a
once-in-100-years value here is X" and "this year's value comes about every
N years", from an extreme-value fit to the record. No Qt.

    fit_record(series, side="max") -> ReturnFit, or None (too short a record)
    fit.level(T)                    the value reached once in T years, on average
    fit.period(x)                   how many years, on average, between values beyond x
    fit.sentence()                  the two in words, for the window

How it is worked out, as hydrologists do for a "100-year flood":

1. Block maxima: the highest value of each year (Year by year: each year's
   value; every step: the highest step of each year with most of its steps),
   or the lowest, for cold or dry extremes.
2. A generalized extreme value (GEV) distribution fitted to them, the
   distribution such yearly maxima follow (Fisher–Tippett–Gnedenko; Coles,
   "An Introduction to Statistical Modeling of Extreme Values", Springer 2001,
   ch. 3), by maximum likelihood (scipy.stats.genextreme.fit:
   https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.genextreme.html),
   started from the L-moment estimate (Hosking, Wallis & Wood 1985,
   Technometrics 27, 251–261), which is kept when the likelihood's fit
   fails or goes wild (a short record).
3. The T-year return level: the value with a 1-in-T chance of being
   exceeded in any one year, genextreme.isf(1 / T). A value's return period:
   1 / genextreme.sf(x).
4. Its uncertainty: a parametric bootstrap (refits to BOOTSTRAP records
   drawn from the fitted GEV, by L-moments for speed), the middle 90 % of
   each T-year level. Fifty years of data say little about a 100-year
   value, and the range shows how little.

The observed maxima are drawn at Weibull plotting positions, T = (n + 1) / rank
(the usual empirical return periods), against the fitted curve.

scipy's shape c is Hosking's k (c > 0: a tail with an upper bound, c < 0: a
heavy tail, c = 0: Gumbel).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np

#: The fewest yearly values a fit is made from.
MIN_YEARS = 15
#: Below this many, the window says the record is short.
FEW_YEARS = 30
#: A year counts (every step) when it has at least this share of a full year's steps.
FULL_YEAR = 0.8
#: Bootstrap refits for the 100-year level's range.
BOOTSTRAP = 400
#: Return periods drawn on the plot (years).
PERIODS = (2, 5, 10, 20, 50, 100, 200, 500)


@dataclass
class ReturnFit:
    side: str                       # "max" or "min"
    years: List[int]                # the years of the maxima
    maxima: np.ndarray              # each year's highest (lowest) value
    c: float                        # GEV shape (scipy's)
    loc: float
    scale: float
    method: str = "maximum likelihood"
    units: str = ""
    what: str = "value"             # "value", or "anomaly"
    #: (low, high) of the 100-year level, the middle 90 % of the bootstrap.
    range100: Tuple[float, float] = (math.nan, math.nan)
    #: {T: (low, high)} of each of PERIODS' levels, the same way.
    band: dict = field(default_factory=dict)
    current_year: Optional[int] = None
    current_value: Optional[float] = None
    per_year: str = "highest"       # "highest value of each year" ...
    notes: List[str] = field(default_factory=list)

    # -- the fitted GEV, for maxima (minima are maxima of the negated values) -----------
    def _sign(self) -> float:
        return 1.0 if self.side == "max" else -1.0

    def level(self, T: float) -> float:
        """The value reached (beyond) once in T years, on average."""
        from scipy.stats import genextreme
        return self._sign() * float(genextreme.isf(1.0 / float(T), self.c, self.loc,
                                                   self.scale))

    def period(self, x: float) -> float:
        """Years, on average, between years beyond x (inf: never by the fit)."""
        from scipy.stats import genextreme
        p = float(genextreme.sf(self._sign() * float(x), self.c, self.loc, self.scale))
        return math.inf if p <= 0 else 1.0 / p

    def empirical(self) -> Tuple[np.ndarray, np.ndarray]:
        """(return periods, values) of the observed maxima, at Weibull
        plotting positions: the largest of n has T = n + 1."""
        v = np.sort(self.maxima * self._sign())[::-1] * self._sign()
        n = v.size
        return (n + 1.0) / np.arange(1, n + 1), v

    def curve(self, periods: Sequence[float] = ()) -> Tuple[np.ndarray, np.ndarray]:
        T = np.asarray(periods if len(periods) else
                       np.geomspace(1.01, max(PERIODS), 200), float)
        return T, np.array([self.level(t) for t in T])

    # -- in words -------------------------------------------------------------------------
    def sentence(self, where: str = "here") -> str:
        from esdtools.core.unit_text import shown
        u = shown(self.units)
        u = f" {u}" if u else ""
        beyond = "high" if self.side == "max" else "low"
        n = len(self.maxima)
        level = self.level(100)
        lo, hi = self.range100
        text = f"A once-in-100-years {beyond} {where} is {_fmt(level)}{u}"
        if np.isfinite(lo) and np.isfinite(hi):
            text += f" (likely {_fmt(lo)} to {_fmt(hi)})"
        if self.per_year == "yearly values":
            text += f", from the {n} yearly values."
        else:
            text += f", from the {self.per_year.replace('each year', f'each of {n} years')}."
        if self.current_value is not None and np.isfinite(self.current_value):
            T = self.period(self.current_value)
            own = "value" if self.per_year == "yearly values" else self.per_year.split(" ")[0]
            what = f"{self.current_year}'s {own}" if self.current_year is not None \
                else "This value"
            text += f" {what[0].upper() + what[1:]} ({_fmt(self.current_value)}{u}) "
            text += _often(T) + "."
        if n < FEW_YEARS:
            text += f" (Only {n} years: take the 100-year value as a rough guide.)"
        return text


def _fmt(v: float) -> str:
    a = abs(v)
    return f"{v:.3g}" if a < 100 else f"{v:.0f}" if a < 1e5 else f"{v:.3g}"


def _often(T: float) -> str:
    """'comes about every 12 years' (or 'most years', 'less than once in 1000 years')."""
    if not np.isfinite(T) or T > 1000:
        return "would come less than once in 1000 years, by the fit"
    if T < 1.5:
        return "is reached in most years"
    years = T if T < 20 else float(f"{T:.2g}")     # (two figures: 23, 140)
    return f"comes about once every {years:.0f} years"


# ---------------------------------------------------------------------------
# Yearly maxima
# ---------------------------------------------------------------------------
def yearly_blocks(series, side: str = "max"
                  ) -> Tuple[List[int], np.ndarray, Optional[int], Optional[float], str]:
    """(years, each year's highest (lowest) value, the map's year, its year's
    value, "highest value of each year" in words) from a PointSeries (or a
    region's)."""
    values = np.asarray(series.anomaly if getattr(series, "map_anomaly", False)
                        else series.values, float)
    x = np.asarray(series.x, float)
    pick = np.nanmax if side == "max" else np.nanmin
    word = "highest" if side == "max" else "lowest"
    cur = getattr(series, "current", None)
    if getattr(series, "kind", "steps") == "yearly":
        years = [int(math.floor(v + 1e-6)) for v in x]
        ok = np.isfinite(values)
        cy = years[cur] if cur is not None and 0 <= cur < len(years) else None
        cv = float(values[cur]) if cy is not None and np.isfinite(values[cur]) else None
        return ([y for y, k in zip(years, ok, strict=True) if k], values[ok], cy, cv, "yearly values")
    if not getattr(series, "dated", True) or x.size < 2:
        return [], np.array([]), None, None, ""
    year = np.floor(x + 1e-6).astype(int)
    per_year = np.bincount(year - year.min())
    full = max(int(np.median(per_year[per_year > 0])), 1)
    years, out = [], []
    for y in np.unique(year):
        sel = (year == y) & np.isfinite(values)
        if sel.sum() >= FULL_YEAR * full:
            years.append(int(y))
            out.append(float(pick(values[sel])))
    cy = int(year[cur]) if cur is not None and 0 <= cur < year.size else None
    cv = None
    if cy is not None:
        sel = (year == cy) & np.isfinite(values)
        cv = float(pick(values[sel])) if sel.any() else None
    each = "step" if full > 1 else "value"
    return years, np.asarray(out, float), cy, cv, f"{word} {each} of each year"


# ---------------------------------------------------------------------------
# The fit
# ---------------------------------------------------------------------------
def lmoments_gev(x: np.ndarray) -> Tuple[float, float, float]:
    """(c, loc, scale) of a GEV by L-moments (Hosking, Wallis & Wood 1985,
    the shape by their rational approximation; scipy's c = Hosking's k)."""
    x = np.sort(np.asarray(x, float))
    n = x.size
    i = np.arange(1, n + 1)
    b0 = x.mean()
    b1 = np.sum((i - 1) / (n - 1) * x) / n
    b2 = np.sum((i - 1) * (i - 2) / ((n - 1) * (n - 2)) * x) / n
    l1, l2, l3 = b0, 2 * b1 - b0, 6 * b2 - 6 * b1 + b0
    t3 = l3 / l2 if l2 > 0 else 0.0
    z = 2.0 / (3.0 + t3) - math.log(2) / math.log(3)
    k = 7.8590 * z + 2.9554 * z * z
    if abs(k) < 1e-6:                               # Gumbel
        scale = l2 / math.log(2)
        return 0.0, l1 - 0.5772156649 * scale, scale
    g = math.gamma(1 + k)
    scale = l2 * k / ((1 - 2.0 ** (-k)) * g)
    loc = l1 - scale * (1 - g) / k
    return k, loc, scale


def _lmom_batch(samples: np.ndarray) -> np.ndarray:
    """The L-moment GEV fits of many records at once (rows): (n, 3)."""
    x = np.sort(samples, axis=1)
    n = x.shape[1]
    i = np.arange(1, n + 1)
    b0 = x.mean(axis=1)
    b1 = (x * ((i - 1) / (n - 1))).sum(axis=1) / n
    b2 = (x * ((i - 1) * (i - 2) / ((n - 1) * (n - 2)))).sum(axis=1) / n
    l1, l2, l3 = b0, 2 * b1 - b0, 6 * b2 - 6 * b1 + b0
    t3 = np.where(l2 > 0, l3 / np.where(l2 > 0, l2, 1), 0.0)
    z = 2.0 / (3.0 + t3) - math.log(2) / math.log(3)
    k = 7.8590 * z + 2.9554 * z * z
    k = np.where(np.abs(k) < 1e-6, 1e-6, k)
    from scipy.special import gamma
    g = gamma(1 + k)
    scale = l2 * k / ((1 - 2.0 ** (-k)) * g)
    loc = l1 - scale * (1 - g) / k
    return np.stack([k, loc, scale], axis=1)


def fit(maxima: Sequence[float], seed: int = 0) -> Tuple[float, float, float, str, dict]:
    """(c, loc, scale, method, {T: (low, high) of the T-year level}) for maxima."""
    from scipy.stats import genextreme
    x = np.asarray(maxima, float)
    c0, loc0, scale0 = lmoments_gev(x)
    method = "maximum likelihood"
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            c, loc, scale = genextreme.fit(x, c0, loc=loc0, scale=max(scale0, 1e-12))
        ok = all(map(np.isfinite, (c, loc, scale))) and scale > 0 and abs(c) < 1.0
        # A likelihood fit far from the L-moments one (a short record): theirs.
        if ok:
            spread = max(np.std(x), 1e-12)
            l100 = genextreme.isf(0.01, c, loc, scale)
            l100_0 = genextreme.isf(0.01, c0, loc0, scale0)
            ok = abs(l100 - l100_0) < 5 * spread
        if not ok:
            raise ValueError
    except Exception:                          # noqa: BLE001 - the L-moments fit, then
        c, loc, scale, method = c0, loc0, scale0, "L-moments"
    # The 100-year level's range: refits to records drawn from the fit.
    rng = np.random.default_rng(seed)
    draws = genextreme.rvs(c, loc=loc, scale=scale, size=(BOOTSTRAP, x.size),
                           random_state=rng)
    params = _lmom_batch(draws)
    good = np.all(np.isfinite(params), axis=1) & (params[:, 2] > 0)
    band = {}
    for T in PERIODS:
        levels = genextreme.isf(1.0 / T, params[good, 0], params[good, 1], params[good, 2])
        levels = levels[np.isfinite(levels)]
        band[T] = (float(np.percentile(levels, 5)), float(np.percentile(levels, 95))) \
            if levels.size > 20 else (math.nan, math.nan)
    return float(c), float(loc), float(scale), method, band


def fit_record(series, side: str = "max") -> Optional[ReturnFit]:
    """The return-period fit of a time-series window's record, or None when
    it has fewer than MIN_YEARS yearly values (or no dates)."""
    years, maxima, cy, cv, words = yearly_blocks(series, side)
    # (Only the years with a value: a point over land in an ocean file has none,
    # and np.nanstd of all-missing values warns "Degrees of freedom <= 0".)
    known = np.asarray(maxima, float)
    known = known[np.isfinite(known)]
    if len(maxima) < MIN_YEARS or known.size < MIN_YEARS or np.std(known) <= 0:
        return None
    sign = 1.0 if side == "max" else -1.0
    c, loc, scale, method, band = fit(sign * maxima)
    if side == "min":
        band = {T: (-hi, -lo) for T, (lo, hi) in band.items()}
    return ReturnFit(side=side, years=years, maxima=maxima, c=c, loc=loc, scale=scale,
                     method=method, units=str(getattr(series, "units", "") or ""),
                     what="anomaly" if getattr(series, "map_anomaly", False) else "value",
                     range100=band.get(100, (math.nan, math.nan)), band=band,
                     current_year=cy, current_value=cv, per_year=words)


def why_not(series) -> str:
    """Why there's no fit for this record, in a sentence ("" if there is one)."""
    if getattr(series, "kind", "") == "mean":
        return "Return periods need a record of steps (the map shows a time mean)."
    if not getattr(series, "dated", True):
        return "Return periods need dates (this record's steps aren't dated)."
    years, maxima, *_ = yearly_blocks(series)
    if len(maxima) < MIN_YEARS:
        return (f"Return periods need at least {MIN_YEARS} years of record "
                f"(this one has {len(maxima)}).")
    return ""
