"""
slicing.py

Reading exactly the part of a variable a layer draws, for every view: a map
(latitude x longitude), a Section (any two dimensions, or one for a line) or
a Hovmöller (time against one dimension). No Qt.

For each of the variable's dimensions that isn't on an axis, the layer says
how to take it (LayerSpec.picks): one value, the mean over a range, or the
mean over all of it. On top of that come the Pre-process page's averages
(preprocess.py): the time mean (over every step, a range, or chosen months)
and the zonal mean; and, for a Section or Hovmöller whose axes aren't
latitude and longitude, where on the map it is taken (LayerSpec.where): at
the grid point nearest a latitude/longitude, or averaged over a region.

Every mean is weighted, and the weights are said in the layer's notes:

* time: by the length of each step, from the time bounds when the file has
  them, else by the days in each month for monthly data (in the file's own
  calendar), else equally;
* latitude and longitude together (a region): by cell area, as for the
  global mean (preprocess.area_weights);
* latitude alone: cos(latitude) x row width; any other dimension: by the
  width of its cells, from the coordinate's bounds when the file has them,
  else from the spacing of its values (a depth mean is thickness-weighted).

Values that are missing (NaN) are left out of every mean.
"""
from __future__ import annotations

import bisect
import dataclasses
from typing import Any, Dict, List, Optional, Sequence, Tuple

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py)

from esdtools.core import data_model as dm
from esdtools.core import preprocess
from esdtools.core import step_dates as step_dates_module  # noqa: E402

#: Names of common cell-area variables, for area weights.
AREA_NAMES = ("areacella", "areacello", "area", "cell_area", "TAREA", "UAREA", "tarea",
              "e1te2t", "area_t", "areaCell")


@dataclasses.dataclass
class Axis:
    """One axis of a Section: its dimension, values and how it is labelled."""

    dim: str
    values: np.ndarray
    label: str
    is_time: bool = False
    down: bool = False                  # values grow downwards (depth, pressure)
    vertical: bool = False              # a level/depth/height dimension
    ticks: Optional[List[Tuple[float, str]]] = None   # time: where the dates go
    flipped: bool = False               # Pre-process: the axis runs the other way
    #: "lat" or "lon" for a latitude or longitude axis (degrees): its numbers
    #: can read 30°S / 120°W (Figure tab › ⚙ Axis labels); "" for any other.
    geo: str = ""
    #: A time axis's calendar ("standard", "noleap", "360_day" ...): dates
    #: typed for it (core/line_extras.when) are read in it.
    calendar: str = ""


# ---------------------------------------------------------------------------
# Time: which steps, and their weights
# ---------------------------------------------------------------------------
def _time_values(info: dm.DatasetInfo, dim: str):
    ds = info.dataset
    return ds[dim].values if dim in ds.variables else None


def _months(values) -> Optional[np.ndarray]:
    """The month (1-12) of each of these times (dates, numpy or cftime), or
    None when they aren't dates (core/step_dates.py)."""
    if values is None:
        return None
    d = step_dates_module.of_values(values)
    return None if d is None else d.months


MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")

#: The meteorological season of each month (the seasonal anomaly's groups),
#: as xarray's .dt.season names them (core/step_dates.py).
SEASON_OF = step_dates_module.SEASON_OF


def anomaly_group(month: int, p: Dict[str, Any]) -> Any:
    """What a step's anomaly is taken against: its month (the monthly
    climatology), or its season, DJF, MAM, JJA or SON (the seasonal one)."""
    return SEASON_OF[int(month)] if p.get("anomaly") == "seasonal" else int(month)


def step_months(info: dm.DatasetInfo, var: dm.VarInfo) -> Optional[np.ndarray]:
    """The calendar month (1-12) of every step of `var` (xarray's .dt.month,
    core/step_dates.py), or None when its times aren't dates."""
    d = step_dates_module.step_dates(info, var)
    return None if d is None else d.months


def season_order(months: Sequence[int]) -> List[int]:
    """Months in the order a season runs: DJF is December, January, February;
    any other set starts after its longest gap (so NDJFM runs from November)."""
    ms = sorted({int(m) for m in months if 1 <= int(m) <= 12})
    if len(ms) in (0, 12):
        return ms
    gaps = [((ms[(i + 1) % len(ms)] - ms[i]) % 12, i) for i in range(len(ms))]
    start = (max(gaps)[1] + 1) % len(ms)
    return ms[start:] + ms[:start]


def base_period(p: Dict[str, Any], n: int, start_key: str = "time_mean_start",
                stop_key: str = "time_mean_stop") -> Tuple[int, int]:
    """The first and last step (both included) of a range setting; -1: the last."""
    a = min(max(int(p.get(start_key) or 0), 0), n - 1)
    stop = int(p.get(stop_key, -1))
    b = n - 1 if stop < 0 else min(stop, n - 1)
    return min(a, b), max(a, b)


def _years(info: dm.DatasetInfo, var: dm.VarInfo, a: int, b: int) -> str:
    """'1981–2010' for the steps a..b, when their labels start with years."""
    import re
    labels = info.time_labels(var.time_dim)
    try:
        ya = re.match(r"\s*(-?\d{1,4})-", labels[a].text).group(1)
        yb = re.match(r"\s*(-?\d{1,4})-", labels[b].text).group(1)
    except (AttributeError, IndexError):
        return f"steps {a + 1}–{b + 1}"
    return ya if ya == yb else f"{ya}–{yb}"


def climatology_months(p: Dict[str, Any]) -> List[int]:
    """The months of a monthly climatology (Averages: Monthly climatology), in season order."""
    return season_order(p.get("time_mean_months") or range(1, 13))


def clim_month(layer: dm.LayerSpec, var: dm.VarInfo, info: dm.DatasetInfo,
               p: Optional[Dict[str, Any]] = None) -> Optional[int]:
    """The month a monthly climatology shows for the layer's step: the step's
    own month, or the first chosen month when that one isn't chosen."""
    p = p if p is not None else preprocess.settings(layer.processing)
    months = step_months(info, var)
    if months is None:
        return None
    chosen = climatology_months(p)
    i = int(layer.time_index)
    m = int(months[i]) if 0 <= i < len(months) else None
    return m if m in chosen else (chosen[0] if chosen else None)


# ---------------------------------------------------------------------------
# Year by year (Averages: the chosen months of each year, on their own)
# ---------------------------------------------------------------------------
def wraps(months: Sequence[int]) -> bool:
    """Whether a set of months runs across New Year (DJF, NDJFM)."""
    order = season_order(months)
    return bool(order) and len(order) < 12 and order[0] > order[-1]


def season_blocks(info: dm.DatasetInfo, var: dm.VarInfo, p: Dict[str, Any],
                  months_key: str = "time_mean_months", start_key: str = "time_mean_start",
                  stop_key: str = "time_mean_stop") -> Tuple[List[List[int]], List[str], int]:
    """Averages, Year by year: the steps of each year's chosen months within
    from … to, one list per year: ([steps], [labels], how many incomplete
    ones were left out). A season across New Year belongs to the year it
    starts in: DJF 1990/91 is December 1990 and January, February 1991. A
    season that misses one of its months (at the ends of the record, or of
    from … to) is left out unless p["season_ends"] is "keep".

    With one month (January): the Januaries, one step each; with DJF from a
    monthly series: December, January and February of each winter, averaged
    (time_steps), one map per winter."""
    dates = step_dates_module.step_dates(info, var)
    if dates is None:
        raise ValueError("the times aren't dates, so the months and years aren't known")
    months = dates.months
    wanted = sorted({int(m) for m in (p.get(months_key) or [])})
    if not wanted:
        raise ValueError("choose the months (a season, or months one by one)")
    n = len(months)
    a, b = base_period(p, n, start_key, stop_key)
    across = wraps(wanted)
    # Each chosen step's (season) year: January 1991 belongs to DJF 1990/91.
    year_of = dates.season_years(wanted)
    steps = np.arange(a, b + 1)
    steps = steps[np.isin(months[steps], wanted)]
    groups: Dict[int, List[int]] = {}
    for y in np.unique(year_of[steps]):
        groups[int(y)] = steps[year_of[steps] == y].tolist()
    keep_all = p.get("season_ends") == "keep"
    name = month_set_name(wanted) if len(wanted) > 1 else MONTH_NAMES[wanted[0] - 1][:3]
    blocks, labels, left = [], [], 0
    for y, steps in sorted(groups.items()):
        complete = {int(months[i]) for i in steps} == set(wanted)
        if not complete and not keep_all:
            left += 1
            continue
        blocks.append(steps)
        when = f"{y}/{(y + 1) % 100:02d}" if across else f"{y}"
        labels.append(f"{name} {when}" + ("" if complete else " (part)"))
    return blocks, labels, left


def season_block(layer: dm.LayerSpec, var: dm.VarInfo, info: dm.DatasetInfo,
                 p: Dict[str, Any]) -> Tuple[List[int], str]:
    """The year (season) the layer's step is in, for Year by year: its steps
    and its label; the one before when the step is between two (a July with
    DJF chosen), the first when it is before them all."""
    blocks, labels, _left = season_blocks(info, var, p)
    if not blocks:
        return [], ""
    i = int(layer.time_index)
    for steps, label in zip(blocks, labels, strict=True):
        if i in steps:
            return steps, label
    k = max(0, bisect.bisect_right([s[0] for s in blocks], i) - 1)
    return blocks[k], labels[k]


def clim_settings(p: Dict[str, Any]) -> Dict[str, Any]:
    """The settings that read a time mean's climatology (time_steps'
    "clim_months"): its months fixed first (anomaly_months), as they depend
    on the time mean they replace."""
    return dict(p, anom_months=anomaly_months(p), time_mean="clim_months")


def anomaly_months(p: Dict[str, Any]) -> List[int]:
    """The months of the climatology a time mean is compared with: with
    Year by year, the same months as it (DJF minus the DJF climatology);
    otherwise Anomaly's Climatology of."""
    if p.get("time_mean") == "yearly":
        return sorted({int(m) for m in (p.get("time_mean_months") or range(1, 13))})
    return sorted({int(m) for m in (p.get("anom_months") or range(1, 13))})


def shown_steps(layer: dm.LayerSpec, var: dm.VarInfo, info: dm.DatasetInfo
                ) -> Optional[Tuple[List[int], List[str], bool]]:
    """The steps the time bar visits when it doesn't visit every one:
    (their indices, their labels, whether they are dates). None: every step.

    * Averages, Monthly climatology: one per chosen month (its
      first step in the base period), labelled with the month's name;
    * Anomaly from the monthly climatology, for chosen months only: the
      steps in those months;
    * Averages, Year by year: one per year (its season's first step),
      labelled "DJF 1990/91", "Jan 1991" ..."""
    if not var.time_dim:
        return None
    p = preprocess.settings(layer.processing)
    months = step_months(info, var)
    if months is None:
        return None
    n = len(months)
    if p.get("time_mean", "none") == "yearly":
        try:
            blocks, labels, _left = season_blocks(info, var, p)
        except ValueError:
            return None
        return [steps[0] for steps in blocks], labels, False
    if p.get("time_mean", "none") == "monthly":
        a, b = base_period(p, n)
        steps, labels = [], []
        for m in climatology_months(p):
            hit = next((i for i in range(a, b + 1) if int(months[i]) == m), None)
            if hit is not None:
                steps.append(hit)
                labels.append(MONTH_NAMES[m - 1])
        return steps, labels, False
    if p.get("anomaly") in ("monthly", "seasonal") and p.get("time_mean", "none") == "none":
        chosen = {int(m) for m in (p.get("anom_months") or range(1, 13))}
        if len(chosen) >= 12 or not chosen:
            return None
        steps = [i for i in range(n) if int(months[i]) in chosen]
        labels = info.time_labels(var.time_dim)
        return steps, [labels[i].text for i in steps], True
    return None


def time_steps(layer: dm.LayerSpec, var: dm.VarInfo, info: dm.DatasetInfo,
               p: Optional[Dict[str, Any]] = None) -> Tuple[List[int], str]:
    """The steps the time mean covers, and how that reads ('120 steps',
    'the 30 DJF months'). `p`: the settings (default: the layer's)."""
    p = p if p is not None else preprocess.settings(layer.processing)
    n = var.size_of(var.time_dim)
    mode = p.get("time_mean", "none")
    if mode == "clim_months":
        # The anomaly's climatology of chosen months, for a time mean (Anomaly:
        # Monthly clim. with a time mean on): every step in those months
        # within the base period, e.g. the JJA climatology 1981–2010.
        months = step_months(info, var)
        if months is None:
            raise ValueError("the times aren't dates, so the months aren't known")
        wanted = set(anomaly_months(p))
        a, b = base_period(p, n, "anom_start", "anom_stop")
        idx = _in_months(months, wanted, a, b)
        return idx, f"the {len(idx)} steps in {month_set_name(wanted)}, {_years(info, var, a, b)}"
    if mode in ("monthly", "month_anomaly"):
        # One month's mean over the years of the base period: for By month,
        # the month the time bar is at; for the anomaly, the step's own month.
        months = step_months(info, var)
        if months is None:
            return list(range(n)), "every step (the months couldn't be read)"
        if mode == "monthly":
            m = clim_month(layer, var, info, p)
            a, b = base_period(p, n)
        else:
            i = min(max(int(layer.time_index), 0), n - 1)
            m = int(months[i])
            a, b = base_period(p, n, "anom_start", "anom_stop")
            if p.get("anomaly") == "seasonal":
                # The step's season (DJF, MAM, JJA, SON: .dt.season) over the base period.
                seasons = step_dates_module.step_dates(info, var).seasons
                g = str(seasons[i])
                idx = (np.flatnonzero(seasons[a:b + 1] == g) + a).tolist()
                return idx, f"{g}: {len(idx)} steps, {_years(info, var, a, b)}"
        idx = _in_months(months, {m}, a, b)
        return idx, (f"{MONTH_NAMES[m - 1]} in {len(idx)} year{'s' if len(idx) != 1 else ''}"
                     f", {_years(info, var, a, b)}")
    if mode == "yearly":
        # Year by year: the chosen months of the year the step is in.
        steps, label = season_block(layer, var, info, p)
        return steps, (f"{label} ({len(steps)} step{'s' if len(steps) != 1 else ''})"
                       if steps else "no complete season")
    if mode == "range":
        a = min(max(int(p.get("time_mean_start") or 0), 0), n - 1)
        stop = int(p.get("time_mean_stop", -1))
        b = n - 1 if stop < 0 else min(stop, n - 1)
        a, b = min(a, b), max(a, b)
        return list(range(a, b + 1)), f"steps {a + 1}–{b + 1}"
    if mode == "months":
        wanted = {int(m) for m in (p.get("time_mean_months") or [])}
        months = step_months(info, var)
        if months is None:
            return list(range(n)), "every step (the months couldn't be read)"
        # Within from … to (the first to the last step unless set: every year).
        a, b = base_period(p, n)
        idx = _in_months(months, wanted, a, b)
        if (a, b) != (0, n - 1):
            return idx, (f"the {len(idx)} steps in {month_set_name(wanted)}, "
                         f"{_years(info, var, a, b)}")
        return idx, f"the {len(idx)} steps in {month_set_name(wanted)}"
    return list(range(n)), "every step"


def _in_months(months: np.ndarray, wanted, a: int, b: int) -> List[int]:
    """The steps a..b (both included) whose month is one of `wanted`."""
    return (np.flatnonzero(np.isin(months[a:b + 1], sorted(wanted))) + a).tolist()


def month_set_name(months) -> str:
    """'DJF', 'ANN', or the months' names ('Jan, Mar')."""
    wanted = {int(m) for m in months}
    name = next((k for k, v in preprocess.SEASONS.items() if set(v) == wanted), None)
    return name or ", ".join(MONTH_NAMES[m - 1][:3] for m in season_order(wanted))


def time_weights(info: dm.DatasetInfo, var: dm.VarInfo, idx: Sequence[int],
                 how: str = "length") -> Tuple[np.ndarray, str]:
    """Weights for the steps `idx`, and how they were found."""
    n = len(idx)
    if how != "length" or n == 0:
        return np.ones(n), "equally weighted"
    ds = info.dataset
    dim = var.time_dim
    coord = ds[dim] if dim in ds.variables else None
    bounds_name = str(coord.attrs.get("bounds", "")) if coord is not None else ""
    if bounds_name and bounds_name in ds.variables:
        try:
            b = ds[bounds_name].values[list(idx)]
            d = b[:, 1] - b[:, 0]
            days = _as_days(d)
            if days is not None and np.all(days > 0):
                return days, "weighted by the length of each step (time bounds)"
        except Exception:                      # noqa: BLE001 - fall back below
            pass
    values = _time_values(info, dim)
    if values is not None and len(values) > 1:
        steps = _as_days(np.diff(values))
        if steps is not None and 27.0 <= float(np.median(steps)) <= 32.0:
            dates = step_dates_module.step_dates(info, var)   # (.dt.days_in_month)
            if dates is not None and dates.days is not None:
                return dates.days[list(idx)], "weighted by the days in each month"
    return np.ones(n), "equally weighted (the steps aren't monthly)"


def _as_days(delta) -> Optional[np.ndarray]:
    try:
        arr = np.asarray(delta)
        if np.issubdtype(arr.dtype, np.timedelta64):
            return arr.astype("timedelta64[s]").astype(float) / 86400.0
        if arr.dtype == object:
            return np.array([d.total_seconds() / 86400.0 for d in arr.ravel()]).reshape(arr.shape)
        return arr.astype(float)                # numbers: already in the file's units
    except (AttributeError, TypeError, ValueError):
        return None


decimal_years = dm.decimal_years   # (core/time_axis.py: xarray's .dt.decimal_year)


# ---------------------------------------------------------------------------
# Other weights
# ---------------------------------------------------------------------------
def cell_widths(ds, dim: str, idx: Sequence[int]) -> Tuple[np.ndarray, str]:
    """Widths of a dimension's cells (from bounds, else spacing)."""
    if dim not in ds.variables:
        return np.ones(len(idx)), "equally weighted"
    coord = ds[dim]
    bounds_name = str(coord.attrs.get("bounds", ""))
    if bounds_name and bounds_name in ds.variables:
        try:
            b = np.asarray(ds[bounds_name].values, float)[list(idx)]
            return np.abs(b[:, 1] - b[:, 0]), "weighted by cell width (bounds)"
        except Exception:                      # noqa: BLE001
            pass
    try:
        v = np.asarray(coord.values, float)
    except (TypeError, ValueError):
        return np.ones(len(idx)), "equally weighted"
    return preprocess.widths(v)[list(idx)], "weighted by cell width"


def find_area(info: dm.DatasetInfo, name: str, dims: Sequence[str]):
    """The file's cell-area variable for this variable's grid, or None."""
    ds = info.dataset
    da = ds[name]
    measures = str(da.attrs.get("cell_measures", ""))
    names = []
    if "area:" in measures:
        names.append(measures.split("area:")[1].split()[0])
    names += list(AREA_NAMES)
    for cand in names:
        if cand in ds.variables and set(ds[cand].dims) == set(dims):
            return ds[cand]
    return None


def _nearest_1d(values, target: float, periodic: bool = False) -> int:
    v = np.asarray(values, float)
    diff = v - target
    if periodic:
        diff = (diff + 180.0) % 360.0 - 180.0
    return int(np.nanargmin(np.abs(diff)))


def _lon_in(values, lo0: float, lo1: float) -> np.ndarray:
    p = {"region_lat0": -90, "region_lat1": 90, "region_lon0": lo0, "region_lon1": lo1}
    return preprocess.in_region(np.asarray(values, float), np.zeros(np.size(values)), p)


# ---------------------------------------------------------------------------
# The reduction
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class Slice:
    """What `read` returns."""

    data: Any                            # an xarray DataArray with only the axes' dims
    notes: List[str]
    axes: Tuple[str, ...]                # (y, x), (x,), or () when nothing is left


def default_pick(layer: dm.LayerSpec, var: dm.VarInfo, dim: str) -> Dict[str, Any]:
    if dim == var.time_dim:
        return {"how": "one", "index": int(layer.time_index)}
    if dim == var.level_dim and layer.level_index is not None:
        return {"how": "one", "index": int(layer.level_index)}
    return {"how": "one", "index": 0}


def pick_for(layer: dm.LayerSpec, var: dm.VarInfo, dim: str) -> Dict[str, Any]:
    pick = dict(default_pick(layer, var, dim))
    stored = (layer.picks or {}).get(dim)
    if isinstance(stored, dict):
        pick.update(stored)
    # Time and level at one value always follow the layer's own step and level
    # (the time bar, Sync time, the Load Data pickers).
    if pick.get("how", "one") == "one":
        if dim == var.time_dim:
            pick["index"] = int(layer.time_index)
        elif dim == var.level_dim and layer.level_index is not None and layer.view == "map":
            pick["index"] = int(layer.level_index)
    return pick


def read(layer: dm.LayerSpec, store: dm.DatasetStore, name: Optional[str] = None,
         time_mean_all: bool = False, month_mean: bool = False,
         clim_mean: bool = False) -> Slice:
    """The layer's variable (or `name`, e.g. a vector's V component) reduced
    to the plot's axes. With `time_mean_all`, time is averaged over every
    step whatever the settings (for the anomaly from the time mean); with
    `month_mean`, over the steps in the layer's step's month within the
    anomaly's base period, each year counting the same (for the anomaly
    from the monthly climatology); with `clim_mean`, over every step in the
    anomaly's chosen months within its base period (the climatology a time
    mean is compared with). The three weighed as Anomaly > Weights says:
    each step by its length (e.g. the days of December, January and February
    in a DJF climatology of monthly data) or all the same."""
    info = store.open(layer.path)
    name = name or layer.variable
    var = info.variables[name]
    ds = info.dataset
    da = ds[name]
    p = preprocess.settings(layer.processing)
    if time_mean_all:
        # (The time mean's anomaly: the mean over its base period, Years from
        # … to; every step unless set.)
        p["time_mean"] = "range"
        p["time_mean_start"] = p.get("anom_start", 0)
        p["time_mean_stop"] = p.get("anom_stop", -1)
        p["time_weights"] = p.get("anom_weights") or "length"
    elif month_mean:
        p["time_mean"] = "month_anomaly"
        p["time_weights"] = p.get("anom_weights") or "length"
    elif clim_mean:
        p = clim_settings(p)
        p["time_weights"] = p.get("anom_weights") or "length"
    from esdtools.core.path_section import PATH_DIM
    along_path = layer.view != "map" and PATH_DIM in layer.axis_dims(var)
    keep = tuple(dict.fromkeys(d for d in layer.axis_dims(var)
                               if d in da.dims or (along_path and d == PATH_DIM)))
    notes: List[str] = []
    horiz = [d for d in dict.fromkeys((var.y_dim, var.x_dim)) if d]
    where = dict(layer.where or {})
    mode = where.get("mode", "pick") if layer.view != "map" else "pick"
    if along_path:
        mode = "path"                                       # (latitude and longitude: the path)
    horiz_free = [d for d in horiz if d not in keep]
    if mode in ("point", "region") and not horiz_free:
        mode = "pick" if mode == "point" else mode          # a region still crops the axes
    singles: Dict[str, int] = {}
    means: List[Tuple[str, List[int], np.ndarray]] = []

    for dim in da.dims:
        if dim in keep:
            continue
        if dim in horiz and mode in ("point", "region", "path"):
            continue                                        # handled below
        if dim == var.time_dim:
            if p.get("time_mean", "none") != "none":
                idx, what = time_steps(layer, var, info, p)
                if not idx:
                    raise ValueError("the time mean has no steps (check the months or range)")
                w, how = time_weights(info, var, idx, p.get("time_weights", "length"))
                means.append((dim, idx, w))
                notes.append(f"time mean over {what}, {how}")
                continue
        if dim == var.x_dim and p.get("zonal_mean") and layer.view != "map" \
                and var.grid == "regular":
            n = da.sizes[dim]
            means.append((dim, list(range(n)), np.ones(n)))
            notes.append("zonal mean")
            continue
        pick = pick_for(layer, var, dim)
        n = da.sizes[dim]
        how = pick.get("how", "one")
        if how == "one":
            singles[dim] = min(max(int(pick.get("index", 0)), 0), n - 1)
        else:
            if how == "all":
                idx = list(range(n))
            else:
                a = min(max(int(pick.get("start", 0)), 0), n - 1)
                b = min(max(int(pick.get("stop", n - 1)), 0), n - 1)
                idx = list(range(min(a, b), max(a, b) + 1))
            if dim == var.time_dim:
                w, what = time_weights(info, var, idx, p.get("time_weights", "length"))
            elif dim == var.y_dim and var.grid == "regular":
                lat = np.asarray(ds[dim].values, float) if dim in ds.variables else None
                w = preprocess.lat_weights(lat)[idx] if lat is not None else np.ones(len(idx))
                what = "weighted by cos(latitude) x row width"
            else:
                w, what = cell_widths(ds, dim, idx)
            means.append((dim, idx, w))
            notes.append(f"mean over {dim} ({len(idx)} of {n}), {what}")

    if singles:
        da = da.isel(singles)

    # The Pre-process page's region mask, in views that don't draw a map.
    if layer.view != "map" and p.get("region_on") and horiz:
        da = _mask_region(da, ds, var, p)
        notes.append("region masked")

    # Where on the map, when latitude and longitude aren't both axes.
    if mode == "point":
        da, what = _at_point(da, ds, var, where, horiz_free)
        notes.append(what)
    elif mode == "region":
        da, what = _over_region(da, ds, var, where, horiz, keep, info, name)
        notes.append(what)
    elif mode == "path":
        # The means first (time, say), so only what is left is read along the path.
        import xarray as xr
        for dim, idx, w in means:
            weights = xr.DataArray(np.asarray(w, float), dims=(dim,))
            da = da.isel({dim: idx}).weighted(weights.fillna(0.0)).mean(dim, skipna=True)
        means = []
        from esdtools.core import path_section
        da, what = path_section.along(da, ds, var, where.get("points") or [])
        notes.append(what)

    for dim, idx, w in means:
        sub = da.isel({dim: idx})
        import xarray as xr
        weights = xr.DataArray(np.asarray(w, float), dims=(dim,))
        da = sub.weighted(weights.fillna(0.0)).mean(dim, skipna=True)
    extra = [d for d in da.dims if d not in keep]
    if extra:
        # Anything left over (should not happen): its first value.
        da = da.isel({d: 0 for d in extra})
    order = [d for d in keep if d in da.dims]
    da = da.transpose(*order)
    if layer.view != "map":
        # Pre-process › Coordinates & dimensions › Crop: only the axis values
        # in a range (a Section from 30°S to 60°N, the top 1000 m).
        for d in order:
            crop = preprocess.dim_crop(layer.processing, d)
            values = _coord_values(da, ds, d) if crop is not None else None
            if values is None:
                continue
            lo, hi = crop
            with np.errstate(invalid="ignore"):
                inside = np.ones(values.shape, bool)
                if lo is not None:
                    inside &= values >= lo
                if hi is not None:
                    inside &= values <= hi
            idx = np.flatnonzero(inside)
            if idx.size == 0:
                raise ValueError(f"no {d} values in the crop range (Pre-process › "
                                 f"Coordinates & dimensions)")
            if idx.size < values.size:
                da = da.isel({d: idx})
                notes.append(f"{d} cropped")
        # ... and Flip: the data in the opposite order along that axis
        # (its coordinate with it). Neither on a map, which is drawn by its
        # latitudes and longitudes (the Plot page's view crops it).
        flip = {d: slice(None, None, -1) for d in order
                if preprocess.dim_flipped(layer.processing, d)}
        if flip:
            da = da.isel(flip)
    return Slice(da, notes, tuple(order))


def _coord_values(da, ds, dim: str) -> Optional[np.ndarray]:
    """The values of `dim` as `da` has them now (cropped, flipped, a region
    cut out): its own coordinate, else the file's when as long; None
    without numeric values."""
    n = da.sizes.get(dim) if hasattr(da, "sizes") else None
    for src in (getattr(da, "coords", {}), getattr(ds, "variables", {})):
        try:
            if dim in src:
                values = np.asarray(src[dim].values)
                if values.ndim == 1 and values.size == n and values.dtype.kind in "fiu":
                    return values.astype(float)
        except Exception:                      # noqa: BLE001 - the next, or none
            continue
    return None


def _mask_region(da, ds, var: dm.VarInfo, p: Dict[str, Any]):
    lat, lon = _latlon(ds, var, da)
    if lat is None:
        return da
    lo, la = np.asarray(lon.values, float), np.asarray(lat.values, float)
    if lo.ndim == 1 and la.ndim == 1 and lon.dims != lat.dims:
        LO, LA = np.meshgrid(lo, la)
        import xarray as xr
        inside = xr.DataArray(preprocess.region_inside(LO, LA, p), dims=(lat.dims[0], lon.dims[0]))
    elif p.get("region_shapes"):
        import xarray as xr
        inside = xr.DataArray(preprocess.region_inside(lo, la, p), dims=lat.dims)
    else:
        inside = preprocess.in_region(lon, lat, p)
    keep = inside if p.get("region_keep", "inside") == "inside" else ~inside
    return da.where(keep)


def _latlon(ds, var: dm.VarInfo, da):
    """Latitude and longitude as DataArrays on the data's horizontal dims."""
    try:
        lat = ds[var.lat_name] if var.lat_name in ds.variables else None
        lon = ds[var.lon_name] if var.lon_name in ds.variables else None
    except (KeyError, TypeError):
        return None, None
    if lat is None or lon is None:
        return None, None
    return lat, lon


def _at_point(da, ds, var: dm.VarInfo, where: Dict[str, Any], free: Sequence[str]):
    lat0 = float(where.get("lat", 0.0))
    lon0 = float(where.get("lon", 0.0))
    lat, lon = _latlon(ds, var, da)
    if lat is None:
        return da, "point: no latitude/longitude, first values used"
    if var.grid == "regular":
        sel = {}
        if var.y_dim in free:
            sel[var.y_dim] = _nearest_1d(lat.values, lat0)
        if var.x_dim in free:
            sel[var.x_dim] = _nearest_1d(lon.values, lon0, periodic=True)
        out = da.isel(sel)
        got_lat = float(lat.values[sel[var.y_dim]]) if var.y_dim in sel else lat0
        got_lon = float(lon.values[sel[var.x_dim]]) if var.x_dim in sel else lon0
        return out, f"at the grid point nearest {lat0:g}°, {lon0:g}° ({got_lat:.3g}°, {got_lon:.4g}°)"
    la = np.deg2rad(np.asarray(lat.values, float))
    lo = np.deg2rad(np.asarray(lon.values, float))
    t_la, t_lo = np.deg2rad(lat0), np.deg2rad(lon0)
    cosd = np.sin(la) * np.sin(t_la) + np.cos(la) * np.cos(t_la) * np.cos(lo - t_lo)
    k = int(np.nanargmax(cosd))
    if var.grid == "curvilinear":
        j, i = np.unravel_index(k, la.shape)
        dims = [str(d) for d in lat.dims]
        out = da.isel({dims[0]: int(j), dims[1]: int(i)})
    else:
        out = da.isel({var.x_dim: k})
    got = np.rad2deg(la.ravel()[k]), np.rad2deg(lo.ravel()[k])
    return out, f"at the grid point nearest {lat0:g}°, {lon0:g}° ({got[0]:.3g}°, {got[1]:.4g}°)"


def _over_region(da, ds, var: dm.VarInfo, where: Dict[str, Any], horiz: Sequence[str],
                 keep: Sequence[str], info: dm.DatasetInfo, name: str):
    p = {"region_lat0": float(where.get("lat0", -90.0)), "region_lat1": float(where.get("lat1", 90.0)),
         "region_lon0": float(where.get("lon0", -180.0)), "region_lon1": float(where.get("lon1", 180.0))}
    box = (f"{min(p['region_lat0'], p['region_lat1']):g}° to "
           f"{max(p['region_lat0'], p['region_lat1']):g}°N, {p['region_lon0']:g}° to "
           f"{p['region_lon1']:g}°E")
    # A standard region (core/ref_regions.py): its polygon within that box.
    shapes = list(where.get("shapes") or [])
    if shapes:
        from esdtools.core import ref_regions as RR
        box = RR.words_of(shapes) or box
    lat, lon = _latlon(ds, var, da)
    if lat is None:
        return da, "region: no latitude/longitude"
    import xarray as xr
    if var.grid == "regular":
        la = np.asarray(lat.values, float)
        lo = np.asarray(lon.values, float)
        ok_lat = np.flatnonzero((la >= min(p["region_lat0"], p["region_lat1"]))
                                & (la <= max(p["region_lat0"], p["region_lat1"])))
        ok_lon = np.flatnonzero(_lon_in(lo, p["region_lon0"], p["region_lon1"]))
        if ok_lat.size == 0 or ok_lon.size == 0:
            raise ValueError(f"no grid points in the region {box}")
        out = da.isel({var.y_dim: ok_lat, var.x_dim: ok_lon})
        mean_dims = [d for d in (var.y_dim, var.x_dim) if d not in keep]
        if not mean_dims:
            return out, f"cropped to {box}"
        wy = preprocess.lat_weights(la)[ok_lat] if var.y_dim in mean_dims else np.ones(ok_lat.size)
        wx = preprocess.widths(lo)[ok_lon] if var.x_dim in mean_dims else np.ones(ok_lon.size)
        w2 = np.outer(wy, wx)
        if shapes:
            from esdtools.core import ref_regions as RR
            LO, LA = np.meshgrid(lo[ok_lon], la[ok_lat])
            in_shape = RR.inside(LO, LA, shapes)
            if not in_shape.any():
                raise ValueError(f"no grid points in {box}")
            if len(mean_dims) == 2:
                w2 = np.where(in_shape, w2, 0.0)
            else:
                out = out.where(xr.DataArray(in_shape, dims=(var.y_dim, var.x_dim)))
        w = xr.DataArray(w2, dims=(var.y_dim, var.x_dim))
        out = out.weighted(w).mean(mean_dims, skipna=True)
        what = "area-weighted mean" if len(mean_dims) == 2 else f"mean over {mean_dims[0]}"
        return out, f"{what} over {box}"
    # Curvilinear or unstructured: a mask on the 2-D (or per-cell) lat/lon.
    if any(d in keep for d in horiz):
        return da, "region: a curvilinear grid's own axes can't be cropped by latitude"
    inside = preprocess.in_region(np.asarray(lon.values, float), np.asarray(lat.values, float), p)
    if shapes:
        from esdtools.core import ref_regions as RR
        inside = inside & RR.inside(np.asarray(lon.values, float),
                                    np.asarray(lat.values, float), shapes)
    if not inside.any():
        raise ValueError(f"no grid points in the region {box}")
    area = find_area(info, name, [str(d) for d in lat.dims])
    if area is not None:
        w = np.asarray(area.values, float)
        how = "the file's cell areas"
    elif var.grid == "curvilinear":
        w = preprocess.curvilinear_areas(lon.values, lat.values)
        how = "cell areas worked out from the grid"
    else:
        w = np.cos(np.deg2rad(np.asarray(lat.values, float)))
        how = "cos(latitude) per cell (no cell areas in the file)"
    w = np.where(inside, w, 0.0)
    wda = xr.DataArray(w, dims=tuple(str(d) for d in lat.dims))
    out = da.weighted(wda).mean(list(wda.dims), skipna=True)
    return out, f"area-weighted mean over {box} ({how})"


# ---------------------------------------------------------------------------
# Axes for a Section
# ---------------------------------------------------------------------------
_DOWN_UNITS = {"pa", "hpa", "mb", "mbar", "millibar", "bar", "dbar", "decibar"}
_DOWN_NAMES = ("depth", "z_t", "z_w", "moc_z", "deptht", "depthu", "depthv", "st_ocean",
               "sw_ocean", "olevel", "lev", "plev", "pressure", "isobaric")


def axis_for(info: dm.DatasetInfo, var: dm.VarInfo, dim: str, da,
             processing: Optional[Dict[str, Any]] = None) -> Axis:
    from esdtools.core.path_section import PATH_DIM
    if dim == PATH_DIM and PATH_DIM in getattr(da, "coords", {}):
        # A Section along a path: the distance along it, its corners named.
        coord = da[PATH_DIM]
        attrs = dict(getattr(coord, "attrs", {}) or {})
        ticks = list(zip(attrs.get("corner_km", []), attrs.get("corner_labels", []), strict=False))
        return Axis(PATH_DIM, np.asarray(coord.values, float),
                    "distance along the path (km)", ticks=ticks or None)
    ds = info.dataset
    coord = ds[dim] if dim in ds.variables else None
    raw = np.asarray(coord.values) if coord is not None else np.arange(da.sizes[dim])
    # The values as the data has them (cropped or flipped on the Pre-process
    # page, a region cut out): its own coordinate when it carries one.
    own = None
    try:
        if dim in getattr(da, "coords", {}) and dim != var.time_dim:
            own = np.asarray(da.coords[dim].values)
            if own.ndim != 1 or own.size != da.sizes[dim]:
                own = None
    except Exception:                          # noqa: BLE001 - the file's, then
        own = None
    if own is not None:
        raw = own
    label = dim
    units = ""
    if coord is not None:
        long_name = str(coord.attrs.get("long_name", "") or coord.attrs.get("standard_name", ""))
        units = str(coord.attrs.get("units", ""))
        label = long_name or dim
    is_time = dim == var.time_dim
    ticks = None
    if is_time:
        years = decimal_years(raw)
        if years is not None:
            values = years
            label = "time"
        else:
            values = np.asarray(raw, float) if raw.dtype.kind in "fiu" else np.arange(raw.size)
            label = f"time ({units})" if units else "time (step)"
    else:
        try:
            values = np.asarray(raw, float)
        except (TypeError, ValueError):
            values = np.arange(raw.size, dtype=float)
        # Shown in other units (Pre-process page, Dimensions): e.g. depth cm -> m.
        factor, new_units = preprocess.dim_scale(processing, dim)
        if factor != 1.0:
            values = values * factor
        if new_units:
            units = new_units
        pretty = {"degrees_north": "°N", "degree_north": "°N", "degrees_east": "°E",
                  "degree_east": "°E"}.get(units.lower(), units)
        if pretty:
            label = f"{label} ({pretty})"
    flipped = preprocess.dim_flipped(processing, dim)
    if flipped and own is None and np.ndim(values) == 1:
        values = values[::-1]                  # as slicing.read flips the data
    role = dm.dimension_role(ds, dim) if dim in ds.dims else "other"
    positive = str(coord.attrs.get("positive", "")).lower() if coord is not None else ""
    down = positive == "down" or units.lower().replace(" ", "") in _DOWN_UNITS \
        or (role == "level" and positive != "up" and any(k in dim.lower() for k in _DOWN_NAMES)
            and not units.lower().startswith("level"))
    geo = role if role in ("lat", "lon") and not is_time else ""
    calendar = ""
    if is_time:
        first = np.asarray(raw).ravel()[:1]
        calendar = str(getattr(first[0], "calendar", "") or "standard") if first.size \
            else "standard"
    return Axis(dim, values, label, is_time=is_time, down=bool(down),
                vertical=(role == "level" or dim == var.level_dim), ticks=ticks,
                flipped=flipped, geo=geo, calendar=calendar)
