"""
ranks.py

"Is this a record?": where the step on the map ranks, at every point, among
the same time of every year: 1 is the highest on record (the warmest), N
the lowest. Pre-process › Averages › Rank among the years. No Qt.

    rank_field(layer, store) -> (rank, n_years, words)
        rank: 1 = the highest, as float (NaN where the step has no value);
        n_years: how many years had a value at each point; words: what was
        ranked against ("100 years of DJF", "100 years of January").
    records_only(rank, valid) -> rank where it is a record (1, or the
        lowest of the years there), NaN elsewhere
    record_style(n, quantity) -> the layer settings that draw ranks in the
        record colors: record high, the next few, the rest, the next few
        from the bottom, record low, each a band of its own, labelled

What is ranked:

* Year by year (Averages): the shown year's season mean against every
  year's (slicing.season_blocks, weighted as the map's means are);
* every step on its own (no time mean): the step against the same calendar
  month of every year (a January among the Januaries), or against every
  step when the times aren't dates.

The rank comes from the values as they are in the file. An anomaly in time
(from the base period, or each month's climatology) takes the same number
from every year at a point, and a change of units scales them all alike, so
neither changes the order. Each year's field is read, compared and let go
(only the counts are kept), so a long record of a big grid never sits in
memory; the counts are kept (core/lru.py) for stepping back and forth.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.core import slicing
from esdtools.core.lru import ByteLRU

_RANKS = ByteLRU("ranks", budget_mb=256, max_items=16)

#: Modes of Averages a rank can be made for.
RANKABLE = ("none", "yearly")


def can_rank(p) -> bool:
    return P.settings(p).get("time_mean", "none") in RANKABLE


def groups(layer: dm.LayerSpec, var: dm.VarInfo, info) -> Tuple[List[List[int]], int, str]:
    """(the steps of each year to rank, which of them is the step on the map,
    what they are in words)."""
    p = P.settings(layer.processing)
    n = var.size_of(var.time_dim)
    t = min(max(int(layer.time_index), 0), n - 1)
    if p.get("time_mean", "none") == "yearly":
        blocks, _labels, _left = slicing.season_blocks(info, var, p)
        if not blocks:
            raise ValueError("no year has all of the chosen months")
        now, _label = slicing.season_block(layer, var, info, p)
        cur = next((k for k, b in enumerate(blocks) if b == now), 0)
        season = slicing.month_set_name(p.get("time_mean_months") or [])
        return blocks, cur, f"{len(blocks)} years of {season}"
    if p.get("time_mean", "none") != "none":
        raise ValueError("a rank is for one step, or Year by year (Averages)")
    months = slicing.step_months(info, var)
    if months is None:
        return [[i] for i in range(n)], t, f"all {n} steps"
    m = int(months[t])
    same = [i for i in range(n) if int(months[i]) == m]
    name = slicing.MONTH_NAMES[m - 1]
    return [[i] for i in same], same.index(t), f"{len(same)} years of {name}"


def _field(info, var: dm.VarInfo, sel, steps: List[int], how: str) -> np.ndarray:
    """The (weighted) mean over `steps` of the variable, as a horizontal field."""
    da = info.dataset[var.name].isel(sel).isel({var.time_dim: list(steps)})
    if hasattr(da, "load"):
        da = da.load()
    vals = np.ma.filled(np.ma.asarray(da.values, dtype=np.float64), np.nan)
    order = list(da.dims)
    t_axis = order.index(var.time_dim)
    w, _how = slicing.time_weights(info, var, list(steps), how)
    w = np.asarray(w, float).reshape([-1 if i == t_axis else 1 for i in range(vals.ndim)])
    ok = np.isfinite(vals)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = (np.where(ok, vals, 0.0) * w).sum(t_axis) / (ok * w).sum(t_axis)
    rest = [d for d in order if d != var.time_dim]
    if var.grid != "unstructured" and var.y_dim in rest and var.x_dim in rest:
        mean = np.transpose(mean, (rest.index(var.y_dim), rest.index(var.x_dim)))
    return mean.ravel() if var.grid == "unstructured" else mean


def rank_field(layer: dm.LayerSpec, store: dm.DatasetStore
               ) -> Tuple[np.ndarray, np.ndarray, str]:
    """The step on the map's rank at every point (see the module)."""
    info = store.open(layer.path)
    var = info.variables[layer.variable]
    if not var.time_dim or var.size_of(var.time_dim) < 2:
        raise ValueError("a rank needs a time axis with more than one step")
    p = P.settings(layer.processing)
    blocks, cur, words = groups(layer, var, info)
    sel = {k: v for k, v in dm.selection_for(layer, var).items() if k != var.time_dim}
    how = p.get("time_weights") or "length"
    key = (layer.path, var.name, tuple(sorted(sel.items())), tuple(map(tuple, blocks)), cur,
           how)
    hit = _RANKS.get(key)
    if hit is not None:
        return hit[0], hit[1], words
    now = _field(info, var, sel, blocks[cur], how)
    higher = np.zeros(now.shape, np.int32)
    valid = np.isfinite(now).astype(np.int32)
    for k, block in enumerate(blocks):
        if k == cur:
            continue
        other = _field(info, var, sel, block, how)
        with np.errstate(invalid="ignore"):
            higher += (other > now)
        valid += np.isfinite(other)
    rank = np.where(np.isfinite(now), higher + 1, np.nan).astype(np.float32)
    _RANKS.put(key, (rank, valid))
    return rank, valid, words


def records_only(rank: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """The rank where the step is a record (the highest: 1, or the lowest
    of the years with a value there), NaN elsewhere; a record low is given
    the rank of the whole record, so it takes the bottom color."""
    rank = np.asarray(rank, float)
    valid = np.asarray(valid, float)
    n = float(np.nanmax(valid)) if valid.size and np.isfinite(valid).any() else 1.0
    low = np.isfinite(rank) & (rank == valid) & (valid > 1)
    out = np.where(rank == 1, 1.0, np.nan)
    return np.where(low, n, out)


#: The record colors, from the record high to the record low: Okabe–Ito-like
#: reds and blues (a temperature), or blue-greens and browns (precipitation:
#: wet is blue), with a neutral grey between.
RECORD_COLORS = {
    "": ("#7F0000", "#E8735A", "#E4E4E4", "#6FA8DC", "#08306B"),
    "precipitation": ("#08306B", "#5AA9C9", "#E4E4E4", "#D7A55B", "#6B3A07"),
}
#: The top and bottom bands' size (records excluded): the next few on record.
NEAR_RECORD = 5


def _words(quantity: str):
    return {"temperature": ("warmest", "coldest"),
            "precipitation": ("wettest", "driest")}.get(quantity, ("highest", "lowest"))


def record_style(n: int, quantity: str = "") -> Dict[str, Any]:
    """Layer settings that draw ranks 1..n in the record colors: one band
    each for the record high, the next NEAR_RECORD (fewer in a short record),
    the rest, the next few from the bottom and the record low, with words on
    the colorbar ("warmest on record" ... "coldest on record")."""
    n = max(int(n), 2)
    hi_w, lo_w = _words(quantity)
    k = max(0, min(NEAR_RECORD, (n - 2) // 3))       # the near-record bands' size
    colors = list(RECORD_COLORS.get("precipitation" if quantity == "precipitation" else "",
                                    RECORD_COLORS[""]))
    if k >= 1:
        edges = [0.5, 1.5, k + 1.5, n - k - 0.5, n - 0.5, n + 0.5]
        labels = [(1, f"{hi_w} on record"), ((2 + k + 1) / 2.0, f"2nd–{_nth(k + 1)} {hi_w}"),
                  ((k + 2 + n - k - 1) / 2.0, "in between"),
                  ((n - k + n - 1) / 2.0, f"2nd–{_nth(k + 1)} {lo_w}"),
                  (n, f"{lo_w} on record")]
    else:
        edges = [0.5, 1.5, n - 0.5, n + 0.5]
        colors = [colors[0], colors[2], colors[4]]
        labels = [(1, f"{hi_w} on record"), ((1 + n) / 2.0, "in between"),
                  (n, f"{lo_w} on record")]
        if n == 2:
            edges, colors, labels = [0.5, 1.5, 2.5], [colors[0], colors[2]], labels[::2]
    ticks = "; ".join(f"{v:g} = {w}" for v, w in labels)
    return {"cmap": {"name": "record ranks", "colors": colors, "discrete": colors},
            "reverse": False, "range": "manual", "levels_as": "edges",
            "levels_text": ", ".join(f"{e:g}" for e in edges), "norm": "linear",
            "cbar_style": "discrete", "cbar_tick_labels": ticks, "cbar_ticks": "",
            "one_color": None, "extend": "neither"}


def _nth(k: int) -> str:
    return f"{k}{'th' if 10 <= k % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"


def label(name: str, words: str) -> str:
    """'Near-surface temperature: rank among 100 years of DJF (1 = highest)'."""
    return f"{name}: rank among {words} (1 = highest)"


def describe(rank: np.ndarray, valid: np.ndarray) -> Optional[str]:
    """'record high on 12 % of the points, record low on 3 %', or None."""
    ok = np.isfinite(rank)
    if not ok.any():
        return None
    hi = float(np.mean(rank[ok] == 1)) * 100.0
    lo = float(np.mean(rank[ok] == valid[ok])) * 100.0
    return f"record high at {hi:.0f} % of the points, record low at {lo:.0f} %"
