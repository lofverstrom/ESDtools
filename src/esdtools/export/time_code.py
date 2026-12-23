"""
time_code.py

The time steps an exported script averages, in xarray's own words rather
than as a list of step numbers: a season is `times.dt.season == "DJF"`,
chosen months `times.dt.month.isin([11, 12, 1, 2, 3])`, a base period
`(times.dt.year >= 1981) & (times.dt.year <= 2010)`, each step weighed by
`.dt.days_in_month`, and year-by-year means a `groupby`. What students meet
in xarray's documentation, and can change by hand.

The app chooses the steps itself (core/slicing.py); each way of saying them
here is checked against that choice, step by step, on the file's own
times, and used only when it picks exactly the same steps with the same
weights. Otherwise the script lists the steps, as before (times that aren't
dates, a base period that ends mid-year, a season missing in the middle).

    pick = time_pick(info, var, steps, weights)
    lines += pick.setup("chosen")          # times = ds["time"]; chosen = ...
    da = ds["tas"] + pick.select           # .sel(time=chosen)
    pick.weights("da")                     # 'da["time"].dt.days_in_month', or ""

xarray's time accessors (.dt.month, .dt.season, .dt.year, .dt.days_in_month)
work for standard and cftime calendars alike:
https://docs.xarray.dev/en/stable/user-guide/time-series.html
and the weighted seasonal mean follows xarray's own example:
https://docs.xarray.dev/en/stable/examples/monthly-means.html
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import slicing

#: The seasons xarray knows by name (.dt.season).
XR_SEASONS = {"DJF": {12, 1, 2}, "MAM": {3, 4, 5}, "JJA": {6, 7, 8}, "SON": {9, 10, 11}}

TIMES = "times"


@dataclass
class Calendar:
    """Each step's month, calendar year and days in its month (None: the
    times aren't dates)."""
    n: int
    months: Optional[np.ndarray] = None
    years: Optional[np.ndarray] = None
    days: Optional[np.ndarray] = None


def calendar(info, var) -> Calendar:
    """The steps' dates as the app has them (core/step_dates.py: xarray's own
    .dt accessor, as the script's selections use it)."""
    from esdtools.core.step_dates import step_dates
    n = var.size_of(var.time_dim) if var.time_dim else 0
    d = step_dates(info, var)
    if d is None or d.n != n:
        return Calendar(n)
    return Calendar(n, d.months, d.years, d.days)


# ---------------------------------------------------------------------------
# The parts of a selection: each as code, and as the steps it picks
# ---------------------------------------------------------------------------
@dataclass
class _Part:
    code: str
    hit: np.ndarray                 # bool, per step
    setup: List[str] = field(default_factory=list)


def month_code(months: Sequence[int], times: str = TIMES) -> str:
    """times.dt.season == "DJF", times.dt.month == 1, or .isin([...])."""
    wanted = {int(m) for m in months}
    name = next((k for k, v in XR_SEASONS.items() if v == wanted), None)
    if name:
        return f'{times}.dt.season == "{name}"'
    if len(wanted) == 1:
        return f"{times}.dt.month == {next(iter(wanted))}"
    return f"{times}.dt.month.isin({slicing.season_order(wanted)!r})"


def _range_code(what: str, lo: int, hi: int) -> str:
    if lo == hi:
        return f"{what} == {lo}"
    return f"({what} >= {lo}) & ({what} <= {hi})"


def season_year_setup(months: Sequence[int], times: str = TIMES) -> Tuple[str, List[str]]:
    """(the name, its lines) of each step's season year, when the months run
    across New Year (DJF 1990/91 belongs to 1990); the calendar year else."""
    if not slicing.wraps(months):
        return f"{times}.dt.year", []
    first = slicing.season_order(months)[0]
    name = slicing.month_set_name(months)
    return "season_year", [
        f"    season_year = {times}.dt.year - ({times}.dt.month < {first})"
        f"   # {name} starts in the year of its {slicing.MONTH_NAMES[first - 1]}"]


def season_years(cal: Calendar, months: Sequence[int]) -> np.ndarray:
    if not slicing.wraps(months):
        return cal.years
    first = slicing.season_order(months)[0]
    return cal.years - (cal.months < first)


# ---------------------------------------------------------------------------
# A set of steps
# ---------------------------------------------------------------------------
@dataclass
class TimePick:
    """How a script picks the steps (see the module)."""
    dim: str
    steps: List[int]
    #: The selection's parts (joined with &), or None: a list of steps.
    parts: Optional[List[str]] = None
    lines: List[str] = field(default_factory=list)
    #: "every": no selection; "slice": .isel(time=slice(a, b + 1)).
    whole: str = ""
    #: The weights: "" equal, "days" .dt.days_in_month, "list" listed.
    weighting: str = ""
    weight_list: List[float] = field(default_factory=list)
    words: str = ""

    @property
    def listed(self) -> bool:
        return self.parts is None and not self.whole

    def setup(self, name: str = "chosen") -> List[str]:
        """The lines before the selection (the times; the chosen steps, `name`)."""
        if self.whole:
            return []
        if self.listed:
            return [f"    {name} = {self.steps!r}   # the steps, by position"]
        out = [f"    {TIMES} = ds[{self.dim!r}]"] + list(self.lines)
        out.append(f"    {name} = {' & '.join(_paren(p, len(self.parts)) for p in self.parts)}")
        return out

    def select(self, name: str = "chosen") -> str:
        """What picks the steps from a DataArray (after setup(name))."""
        if self.whole == "every":
            return ""
        if self.whole == "slice":
            return f".isel({indexer(self.dim, f'slice({self.steps[0]}, {self.steps[-1] + 1})')})"
        if self.listed:
            return f".isel({indexer(self.dim, name)})"
        return f".sel({indexer(self.dim, name)})"

    def weights(self, da: str) -> str:
        """The weights of the DataArray `da` (its steps picked): "" when
        every step weighs the same."""
        if self.weighting == "days":
            return f"{da}[{self.dim!r}].dt.days_in_month"
        if self.weighting == "list":
            return f"xr.DataArray({self.weight_list!r}, dims=({self.dim!r},))"
        return ""

    def mean(self, da: str) -> str:
        """`da` (its steps picked) averaged over time, weighted as the app does."""
        w = self.weights(da)
        return (f"{da}.weighted({w}).mean({self.dim!r})" if w
                else f"{da}.mean({self.dim!r})")


def indexer(dim: str, code: str) -> str:
    """time=chosen, or {'my dim': chosen} for a name that isn't a Python name."""
    import keyword
    if dim.isidentifier() and not keyword.iskeyword(dim):
        return f"{dim}={code}"
    return f"{{{dim!r}: {code}}}"


def isel_code(sel) -> str:
    """.isel(plev=3) for the other dimensions' choices ("" for none)."""
    return "".join(f".isel({indexer(str(d), str(int(i)))})" for d, i in (sel or {}).items())


def _paren(code: str, n: int) -> str:
    return f"({code})" if n > 1 and " " in code and not code.startswith("(") else code


def time_pick(info, var, steps: Sequence[int], weights: Optional[Sequence[float]] = None,
              cal: Optional[Calendar] = None) -> TimePick:
    """The steps `steps` of `var` (weighed by `weights`, or equally), as the
    shortest xarray selection that picks exactly them; a list otherwise."""
    cal = cal if cal is not None else calendar(info, var)
    steps = sorted(int(i) for i in steps)
    pick = TimePick(var.time_dim, steps)
    pick.weighting, pick.weight_list = _weighting(cal, steps, weights)
    if not steps:
        return pick
    want = np.zeros(cal.n, bool)
    want[steps] = True
    if want.all():
        pick.whole = "every"
        return pick
    if cal.months is None:
        if steps == list(range(steps[0], steps[-1] + 1)):
            pick.whole = "slice"
        return pick
    for parts in _candidates(cal, steps):
        hit = np.ones(cal.n, bool)
        for part in parts:
            hit &= part.hit
        if np.array_equal(hit, want):
            pick.parts = [p.code for p in parts]
            pick.lines = [line for p in parts for line in p.setup]
            return pick
    if steps == list(range(steps[0], steps[-1] + 1)):
        pick.whole = "slice"
    return pick


def _candidates(cal: Calendar, steps: List[int]):
    """Ways of saying the steps, the simplest first: their months; their
    months within whole years (or season years); whole years alone."""
    months = sorted({int(cal.months[i]) for i in steps})
    every_month = len(months) == 12
    m_part = None if every_month else _Part(month_code(months),
                                            np.isin(cal.months, months))
    y0, y1 = int(cal.years[steps[0]]), int(cal.years[steps[-1]])
    y_part = _Part(_range_code(f"{TIMES}.dt.year", y0, y1),
                   (cal.years >= y0) & (cal.years <= y1))
    if m_part is not None:
        yield [m_part]
        if slicing.wraps(months):
            sy = season_years(cal, months)
            s0, s1 = int(sy[steps[0]]), int(sy[steps[-1]])
            name, setup = season_year_setup(months)
            yield [m_part, _Part(_range_code(name, s0, s1), (sy >= s0) & (sy <= s1), setup)]
        yield [m_part, y_part]
    else:
        yield [y_part]


def _weighting(cal: Calendar, steps: List[int], weights) -> Tuple[str, List[float]]:
    if weights is None or not len(steps):
        return "", []
    w = np.asarray(weights, float)
    if w.size != len(steps) or not np.all(np.isfinite(w)):
        return "", []
    if np.allclose(w, w[0]):
        return "", []
    if cal.days is not None:
        d = cal.days[steps]
        if np.allclose(w / w.sum(), d / d.sum(), rtol=1e-6, atol=1e-12):
            return "days", []
    return "list", [int(x) if float(x).is_integer() else round(float(x), 6) for x in w]


# ---------------------------------------------------------------------------
# Year by year: groups of steps, one per year
# ---------------------------------------------------------------------------
@dataclass
class YearGroups:
    """Blocks of steps (one per year) as one selection and a groupby key, or
    None when the blocks can't be said so (time_groups)."""
    pick: TimePick
    key_name: str                 # "season_year" or 'times.dt.year' ...
    key_lines: List[str]
    labels: List[int]             # each block's year, in order


def time_groups(info, var, blocks: Sequence[Sequence[int]], months: Sequence[int],
                weights: Optional[Sequence[float]] = None,
                cal: Optional[Calendar] = None) -> Optional[YearGroups]:
    """The blocks (each year's steps, as slicing.season_blocks gives them) as
    the steps they cover, grouped by (season) year: when grouping those
    steps by year gives exactly the blocks."""
    cal = cal if cal is not None else calendar(info, var)
    if cal.months is None or not blocks:
        return None
    every = sorted(i for b in blocks for i in b)
    if len(set(every)) != len(every):
        return None
    pick = time_pick(info, var, every, weights, cal)
    if pick.parts is None and pick.whole != "every":
        return None
    sy = season_years(cal, months)
    got: Dict[int, List[int]] = {}
    for i in every:
        got.setdefault(int(sy[i]), []).append(i)
    if [sorted(b) for b in blocks] != [got[k] for k in sorted(got)]:
        return None
    name, setup = season_year_setup(months)
    return YearGroups(pick, name, setup, sorted(got))
