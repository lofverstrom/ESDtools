"""
point_series.py

One grid point's record, for the Plot page's "Time series at a point"
(click the map): what the map shows there, step after step, as the time bar
would show it; the climatology it is compared with; and the anomaly. What a
single value on the map stands for: one moment, against what is usual there.

    point_series(layer, store, index, lon, lat, map_value=None) -> PointSeries
        `index`: the grid point (j, i), or (k,) on a mesh, as
        render/layer_data.probe finds it on the layer's data; `map_value`:
        the value the map shows there now (the probe's), to check against.

The record follows the layer's Pre-process steps in time, as the map does:

* units, scale and offset;
* Averages, Year by year: one value per year, the mean of its chosen months
  (each winter's DJF), weighted as set, labelled "DJF 1990/91";
* Anomaly, in time: each value minus what the map takes away (the mean of
  its base period; its month's, or its season's, mean there; with Year by
  year, the climatology of the same months), weighted as set.

A time mean that leaves one map (a range, a seasonal or monthly
climatology) has no record of its own: the variable's record is shown, with
the steps the mean takes marked. Steps in space (masks, a zonal or global
anomaly) can't be followed at one point: the window says so when the map's
value differs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.core import slicing
from esdtools.core.step_dates import step_dates

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
TIME_ANOMALIES = ("time", "monthly", "seasonal")


@dataclass
class PointSeries:
    name: str                   # "near-surface air temperature"
    units: str
    lon: float
    lat: float
    index: Tuple[int, ...]      # the grid point in the file
    x: np.ndarray               # decimal years (or positions without dates)
    labels: List[str]           # each value's step (or year), as the time bar shows it
    values: np.ndarray          # the record (Year by year: one per year)
    current: Optional[int]      # the value the map shows (None: a time mean, no one step)
    expected: np.ndarray = field(default_factory=lambda: np.zeros(0))  # what it's compared with
    spread: np.ndarray = field(default_factory=lambda: np.zeros(0))    # its standard deviation
    anomaly: np.ndarray = field(default_factory=lambda: np.zeros(0))   # values - expected
    #: "steps" (every step, or the chosen months'), "yearly" (one value per
    #: year) or "mean" (a time mean on the map: the variable's record).
    kind: str = "steps"
    #: Whether the map shows the anomaly (Pre-process: Anomaly in time) or the value.
    map_anomaly: bool = False
    map_value: Optional[float] = None
    #: The steps a time mean on the map takes (kind "mean"), for marking.
    averaged: List[int] = field(default_factory=list)
    months: Optional[np.ndarray] = None       # 1-12 per value (kind "steps"), for the cycle
    clim: np.ndarray = field(default_factory=lambda: np.full(12, np.nan))
    clim_std: np.ndarray = field(default_factory=lambda: np.full(12, np.nan))
    base_words: str = ""                      # "1991–2020"
    compared: str = ""                        # "the usual March", "the DJF climatology"
    note: str = ""
    dated: bool = True
    #: The timesteps each value stands for (one each; Year by year: the
    #: year's steps), to go to on the map; empty for a time mean.
    steps: List[List[int]] = field(default_factory=list)
    #: A station's name (a table of stations), or "" (a grid point).
    place: str = ""

    def step_of(self, k: int) -> Optional[int]:
        """The timestep to show on the map for value k (a year's first step)."""
        if 0 <= k < len(self.steps) and self.steps[k]:
            return int(self.steps[k][0])
        return None

    def value_at_step(self, step: int) -> Optional[int]:
        """The value that stands for timestep `step` (None: none does)."""
        for k, block in enumerate(self.steps):
            if step in block:
                return k
        return None

    def shown(self) -> Optional[float]:
        """What the map shows at the current step, by this record."""
        if self.current is None:
            return None
        arr = self.anomaly if self.map_anomaly else self.values
        return float(arr[self.current])

    def summary(self) -> str:
        """The step on the map in a sentence: its value, what is usual then,
        the anomaly and how unusual (in standard deviations)."""
        from esdtools.core.unit_text import shown
        u = f" {shown(self.units)}" if shown(self.units) else ""
        if self.current is None:
            mv = "" if self.map_value is None else f" On the map: {self.map_value:.4g}{u}."
            return (f"The map shows a time mean of this record ({len(self.averaged)} steps, "
                    f"marked).{mv}")
        i = self.current
        v, a = float(self.values[i]), float(self.anomaly[i])
        when = self.labels[i] if i < len(self.labels) else f"step {i + 1}"
        if not np.isfinite(v):
            return f"{when}: no value here."
        c, s = float(self.expected[i]), float(self.spread[i])
        text = f"{when}: {v:.4g}{u}. {self.compared[0].upper() + self.compared[1:]}: {c:.4g}{u}. "
        text += f"Anomaly: {a:+.3g}{u}"
        if np.isfinite(s) and s > 0:
            z = a / s
            how = ("well within the usual range" if abs(z) < 1 else
                   "unusual" if abs(z) < 2 else "very unusual")
            text += (f", {abs(z):.1f} standard deviations {'above' if z > 0 else 'below'} "
                     f"normal ({how})")
        text += "."
        if self.map_anomaly:
            text += " The map shows the anomaly."
        return text

    def csv(self) -> str:
        """The record as CSV: date (or year), value, climatology, anomaly."""
        rows = ["date,value,climatology,anomaly"]
        for k in range(len(self.values)):
            label = self.labels[k] if k < len(self.labels) else str(k + 1)
            rows.append(f"{label},{_num(self.values[k])},{_num(self.expected[k])},"
                        f"{_num(self.anomaly[k])}")
        return "\n".join(rows) + "\n"


def _num(v) -> str:
    v = float(v)
    return "" if not np.isfinite(v) else f"{v:.6g}"


def _selection(layer: dm.LayerSpec, var: dm.VarInfo, index: Sequence[int]):
    sel = dm.selection_for(layer, var)
    sel.pop(var.time_dim, None)
    if len(index) == 1:
        sel[var.x_dim or var.y_dim] = int(index[0])
    else:
        sel[var.y_dim] = int(index[0])
        sel[var.x_dim] = int(index[1])
    return sel


def _read(info, name: str, sel) -> np.ndarray:
    """The variable at the point: one value per timestep (`sel` picks every
    other dimension)."""
    da = info.dataset[name].isel(sel)
    if hasattr(da, "load"):
        da = da.load()
    return np.asarray(da.values, dtype=float).ravel()


def _wmean(info, var, r: np.ndarray, idx: Sequence[int], how: str) -> float:
    """The mean of r over the steps idx, weighted as the map's means are
    (slicing.time_weights), missing values left out."""
    idx = list(idx)
    if not idx:
        return float("nan")
    w, _how = slicing.time_weights(info, var, idx, how)
    from esdtools.core.stats import nan_average
    return nan_average(r[idx], w)


def _group_stats(info, var, r: np.ndarray, keys, steps: Sequence[int], how: str
                 ) -> Tuple[Dict[Any, float], Dict[Any, float]]:
    """The mean (weighted as _wmean: time_weights `how`, missing values left
    out) and spread (_std) of r over `steps`, for each group of `keys` (a
    step's month, or season): xarray's groupby, as the map's climatologies
    are worked out ({key: mean}, {key: std})."""
    import xarray as xr
    steps = np.asarray(list(steps), int)
    if not steps.size:
        return {}, {}
    s = xr.DataArray(np.asarray(r, float)[steps], dims=("step",))
    k = xr.DataArray(np.asarray(keys)[steps], dims=("step",), name="group")
    if how == "equal":
        mean = s.groupby(k).mean()
    else:
        # xarray's weighted climatology: sum(w x) / sum(w) over each group's values
        # (https://docs.xarray.dev/en/stable/examples/monthly-means.html)
        w = xr.DataArray(np.asarray(slicing.time_weights(info, var, steps.tolist(), how)[0],
                                    float), dims=("step",))
        mean = (s * w).groupby(k).sum() / w.where(s.notnull()).groupby(k).sum()
    std = s.groupby(k).std(ddof=1)
    labels = np.asarray(mean["group"].values).tolist()
    return (dict(zip(labels, np.asarray(mean.values, float).tolist(), strict=True)),
            dict(zip(np.asarray(std["group"].values).tolist(),
                     np.asarray(std.values, float).tolist(), strict=True)))


def _std(v) -> float:
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return float(v.std(ddof=1)) if v.size > 1 else float("nan")


def point_series(layer: dm.LayerSpec, store: dm.DatasetStore, index: Sequence[int],
                 lon: float, lat: float, map_value: Optional[float] = None) -> PointSeries:
    """What the map shows at one grid point through time (see the module).
    Raises ValueError, in words, when there's no record."""
    info = store.open(layer.path)
    var = info.variables[layer.variable]
    if not var.time_dim:
        raise ValueError(f"{layer.variable} has no time axis: one value per point, no "
                         "record to show")
    n = var.size_of(var.time_dim)
    if n < 2:
        raise ValueError(f"{layer.variable} has a single timestep: no record to show")
    sel = _selection(layer, var, index)
    r = _read(info, layer.variable, sel)
    name = var.long_name or var.name
    place = ""
    if var.grid == "unstructured" and len(index) == 1:
        # A station (or a mesh cell): its own name and place, not the click's.
        names = dm.point_names(info, var)
        if names is not None and 0 <= int(index[0]) < names.size:
            place = str(names[int(index[0])])
        try:
            ds = info.dataset
            lat = float(ds[var.lat_name].values[int(index[0])])
            lon = float(ds[var.lon_name].values[int(index[0])])
        except Exception:                      # noqa: BLE001 - the click's place then
            pass
    if layer.plot_type == "vector" and layer.v_variable:
        r = np.hypot(r, _read(info, layer.v_variable, sel))
        name = f"{name} (speed)"
    p = P.settings(layer.processing)
    scale, offset, label, _problem = P.unit_map(var.units, p)
    r = r * scale + offset
    units = label or var.units or ""
    s = from_record(layer, info, var, r, name, units, index, lon, lat, map_value)
    s.place = place
    return s


def from_record(layer: dm.LayerSpec, info, var: dm.VarInfo, r: np.ndarray, name: str,
                units: str, index: Sequence[int], lon: float, lat: float,
                map_value: Optional[float] = None, where: str = "here") -> PointSeries:
    """The series a record `r` (one value per timestep, in the layer's units)
    gives as the map follows it: every step, year by year, or the steps
    behind a time mean, with what it's compared with and the anomaly (see the
    module). A point's record, or a region's area mean (core/region_series.py).
    `where` says where in the note on a value that differs from the map's."""
    n = len(r)
    p = P.settings(layer.processing)

    labels_all = [t.text for t in info.time_labels(var.time_dim)]
    raw = slicing._time_values(info, var.time_dim)
    years = slicing.decimal_years(raw) if raw is not None else None
    dated = years is not None and len(years) == n
    x_all = np.asarray(years, float) if dated else np.arange(1, n + 1, dtype=float)
    months_all = slicing.step_months(info, var) if dated else None
    if months_all is not None:
        months_all = np.asarray(months_all, int)
    anomaly = p.get("anomaly", "none")
    in_time = anomaly in TIME_ANOMALIES
    a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
    base_words = slicing._years(info, var, a, b) if dated else f"steps {a + 1}–{b + 1}"
    w_anom = p.get("anom_weights") or "length"
    w_mean = p.get("time_weights") or "length"
    tm = p.get("time_mean", "none")
    i_now = min(max(int(layer.time_index), 0), n - 1)
    out = PointSeries(name=name, units=units, lon=float(lon), lat=float(lat),
                      index=tuple(int(i) for i in index), x=x_all, labels=labels_all,
                      values=r, current=i_now, base_words=base_words, dated=dated,
                      map_value=None if map_value is None else float(map_value))

    if tm == "yearly":
        # One value per year: the mean of its chosen months, as the map's.
        blocks, blabels, _left = slicing.season_blocks(info, var, p)
        if not blocks:
            raise ValueError("no year has all of the chosen months (Averages, Year by year)")
        # Each year's (weighted) mean of its chosen months: grouped by year.
        year_of = np.full(n, -1)
        for k, blk in enumerate(blocks):
            year_of[blk] = k
        means, _s = _group_stats(info, var, r, year_of, [i for blk in blocks for i in blk],
                                 w_mean)
        vals = np.array([means.get(k, np.nan) for k in range(len(blocks))])
        xs = np.array([float(np.mean(x_all[blk])) for blk in blocks])
        steps_now, _l = slicing.season_block(layer, var, info, p)
        cur = next((k for k, blk in enumerate(blocks) if blk == steps_now), 0)
        in_base = [k for k, blk in enumerate(blocks) if a <= blk[0] and blk[-1] <= b]
        spread = _std(vals[in_base]) if in_base else float("nan")
        season = slicing.month_set_name(p.get("time_mean_months") or [])
        if anomaly == "time":
            ref = _wmean(info, var, r, range(a, b + 1), w_anom)
            compared = f"the mean of {base_words}"
        elif anomaly in ("monthly", "seasonal"):
            clim_steps, _w = slicing.time_steps(layer, var, info, slicing.clim_settings(p))
            ref = _wmean(info, var, r, clim_steps, w_anom)
            compared = f"the {season} climatology ({base_words})"
        else:
            ref = float(np.nanmean(vals[in_base])) if in_base else float("nan")
            compared = f"the usual {season} ({base_words})"
        out.kind, out.values, out.x, out.labels, out.current = "yearly", vals, xs, blabels, cur
        out.steps = [list(int(i) for i in blk) for blk in blocks]
        out.expected = np.full(vals.shape, ref)
        out.spread = np.full(vals.shape, spread)
        out.compared = compared
    elif tm == "none":
        # Every step (or, with an anomaly for chosen months, those months').
        expected = np.full(n, np.nan)
        spread = np.full(n, np.nan)
        clim = np.full(12, np.nan)
        clim_std = np.full(12, np.nan)
        base = np.arange(a, b + 1)
        if anomaly == "time" or months_all is None:
            ref = _wmean(info, var, r, base, w_anom)
            expected[:] = ref
            spread[:] = _std(r[base])
            compared = f"the mean of {base_words}"
        else:
            # Each step against its month's (or season's) mean over the base
            # period: the climatology by groupby, from the steps' own dates.
            dates = step_dates(info, var)
            how = w_anom if in_time else "equal"
            groups = dates.seasons if anomaly == "seasonal" else months_all
            means, stds = _group_stats(info, var, r, groups, base, how)
            for g, v in means.items():
                same = groups == g
                expected[same] = v
                spread[same] = stds.get(g, np.nan)
            means, stds = _group_stats(info, var, r, months_all, base, how)
            for m, v in means.items():
                clim[int(m) - 1] = v
                clim_std[int(m) - 1] = stds.get(m, np.nan)
            if anomaly == "seasonal":
                g = str(dates.seasons[i_now])
                compared = f"the usual {g} ({base_words})"
            else:
                compared = (f"the usual {slicing.MONTH_NAMES[int(months_all[i_now]) - 1]} "
                            f"({base_words})")
        keep = list(range(n))
        shown = slicing.shown_steps(layer, var, info)
        if shown is not None and in_time:
            keep = list(shown[0])              # the chosen months only, as the time bar
        out.values, out.x = r[keep], x_all[keep]
        out.steps = [[int(i)] for i in keep]
        out.labels = [labels_all[i] for i in keep]
        out.expected, out.spread = expected[keep], spread[keep]
        out.months = months_all[keep] if months_all is not None else None
        out.clim, out.clim_std = clim, clim_std
        out.current = keep.index(i_now) if i_now in keep else \
            min(range(len(keep)), key=lambda k: abs(keep[k] - i_now))
        out.compared = compared
    else:
        # A time mean on the map: the record it is taken from, its steps marked.
        steps, words = slicing.time_steps(layer, var, info, p)
        clim = np.full(12, np.nan)
        clim_std = np.full(12, np.nan)
        expected = np.full(n, np.nan)
        spread = np.full(n, np.nan)
        if months_all is not None:
            means, stds = _group_stats(info, var, r, months_all, range(a, b + 1), "equal")
            for m, v in means.items():
                clim[int(m) - 1] = v
                clim_std[int(m) - 1] = stds.get(m, np.nan)
            expected = clim[months_all - 1]
            spread = clim_std[months_all - 1]
        out.kind, out.current, out.averaged = "mean", None, list(steps)
        out.expected, out.spread = expected, spread
        out.months, out.clim, out.clim_std = months_all, clim, clim_std
        out.compared = "each month's mean"
        out.note = f"The map shows a time mean: {words}."
    out.anomaly = out.values - out.expected
    out.map_anomaly = in_time and out.kind != "mean"
    # The map's own value: steps in space (masks, a spatial anomaly) aren't followed here.
    mine = out.shown()
    if out.map_value is not None and mine is not None and np.isfinite(mine):
        if not np.isclose(mine, out.map_value, rtol=1e-4, atol=1e-6 * max(1.0, abs(mine))):
            out.note = (f"The map shows {out.map_value:.4g}{' ' + units if units else ''} "
                        f"{where}: other Pre-process steps (a mask, or an anomaly in space) "
                        "change it there, which a single point's record can't follow."
                        if where == "here" else
                        f"The map's own area mean {where} is {out.map_value:.4g}"
                        f"{' ' + units if units else ''}: other Pre-process steps (an "
                        "anomaly in space, a mask that changes from step to step) change it, "
                        "which this record doesn't follow.")
    elif out.map_value is not None and not np.isfinite(out.map_value):
        out.note = "The map shows no value here (masked, or missing)."
    return out


def where_words(lon: float, lat: float) -> str:
    """'55.0°N, 30.0°W'."""
    lon = ((float(lon) + 180.0) % 360.0) - 180.0
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{abs(lat):.1f}°{ns}, {abs(lon):.1f}°{ew}"
