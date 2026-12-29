"""
layer_checks.py

What stops a layer from being drawn, its names, and reading the slice it
shows (select_slice, time_mean_slice).

Part of what was core/data_model.py, which still offers every name here.
No Qt.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from esdtools.core import lazy

from esdtools.core.layer_spec import (
    LayerSpec, PLOT_TYPES,
)
from esdtools.core.variables import (
    VarInfo,
)
from esdtools.core.opening import (
    DatasetStore,
)

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")


# ---------------------------------------------------------------------------
# Validation and selection
# ---------------------------------------------------------------------------
def layer_problems(layer: LayerSpec, store: DatasetStore) -> List[str]:
    """Everything that stops this layer being plotted. Empty means ready."""
    if layer.combine:
        # A formula of layers: whether those layers are there and ready is
        # known only with them (render/layer_data.combine_layer says).
        if not str(layer.combine.get("expr") or "").strip():
            return ["Type a formula, e.g. A - B"]
        return []
    if not layer.path:
        return ["No data file selected"]
    info = store.get(layer.path)
    if info is None:
        return ["The data file is not loaded"]
    var = info.variables.get(layer.variable)
    if var is None:
        return ["No variable selected" if not layer.variable
                else f"No variable named “{layer.variable}” in this file"]
    if layer.view in ("section", "hovmoller"):
        return section_problems(layer, var)
    if not var.plottable:
        return [f"{var.name} can't be drawn on a map ({var.reason}); try Plot as: "
                "Section"]

    problems = []
    if var.time_dim and not (0 <= layer.time_index < var.size_of(var.time_dim)):
        problems.append("Timestep is out of range")
    if var.level_dim and var.size_of(var.level_dim) > 1:
        if layer.level_index is None:
            problems.append(f"Choose a level ({var.level_dim})")
        elif not (0 <= layer.level_index < var.size_of(var.level_dim)):
            problems.append("Level is out of range")
    elif var.level_dim and layer.level_index not in (None, 0):
        problems.append(f"{var.level_dim} has one value only: level {layer.level_index + 1} "
                        "doesn't exist")
    if layer.plot_type not in PLOT_TYPES:
        problems.append("Choose a plot type")
    if layer.plot_type == "vector":
        partner = info.variables.get(layer.v_variable)
        if partner is None:
            problems.append("Choose the northward (V) component for the vector layer")
        elif partner.dims != var.dims:
            problems.append(f"{var.name} and {partner.name} are on different grids")
    return problems


def section_problems(layer: LayerSpec, var: VarInfo) -> List[str]:
    """What stops a Section or Hovmöller layer being drawn."""
    if not var.section_ok:
        return [f"{var.name} can't be drawn ({var.section_reason})"]
    problems = []
    axes = layer.axes or {}
    if layer.view == "hovmoller":
        if not var.time_dim or var.size_of(var.time_dim) < 2:
            return [f"{var.name} has no time axis to make a Hovmöller from"]
        x = var.time_dim
    else:
        x = axes.get("x", "")
        if not x:
            return ["Choose the dimension along the horizontal axis"]
    y = axes.get("y", "")
    if x == "path":                            # along a path (core/path_section.py)
        if not var.lat_name or not var.lon_name:
            return [f"{var.name} has no latitude and longitude to follow a path on"]
        if y in (var.y_dim, var.x_dim):
            problems.append("Along a path, latitude and longitude are the path: choose "
                            "another vertical axis")
        if len((layer.where or {}).get("points") or []) < 2:
            problems.append("The path needs two points or more (draw a Line on the map and "
                            "use Section along it, or type them on Load Data)")
        x = ""
    for which, dim in (("horizontal", x), ("vertical", y)):
        if dim and dim not in var.dims:
            problems.append(f"{var.name} has no dimension {dim} (the {which} axis)")
        elif dim and var.size_of(dim) < 2:
            problems.append(f"{dim} has one value only: nothing to draw along")
    if y and y == x:
        problems.append("The two axes need two different dimensions")
    if layer.plot_type == "vector":
        problems.append("Vectors are drawn on maps only: choose another plot type")
    for dim, pick in (layer.picks or {}).items():
        if dim in var.dims and isinstance(pick, dict):
            n = var.size_of(dim)
            idx = [pick.get("index", 0), pick.get("start", 0), pick.get("stop", 0)]
            if any(not (0 <= int(i or 0) < n) for i in idx):
                problems.append(f"The choice for {dim} is out of range")
    if var.time_dim and var.time_dim not in (x, y) and \
            not (0 <= layer.time_index < var.size_of(var.time_dim)):
        problems.append("Timestep is out of range")
    return problems


def moves_in_time(layer: LayerSpec, var: VarInfo) -> bool:
    """Whether stepping through time moves this layer: it has a time axis,
    taken at one step (not along an axis, and not averaged)."""
    if not var.time_dim or var.size_of(var.time_dim) < 2:
        return False
    if layer.view == "hovmoller":
        return False
    if layer.view == "section" and var.time_dim in (layer.axes or {}).values():
        return False
    from esdtools.core import preprocess
    # A time mean leaves nothing to step through; By month steps through its
    # months, Year by year through the years.
    if preprocess.settings(layer.processing).get("time_mean", "none") not in (
            "none", "monthly", "yearly"):
        return False
    pick = (layer.picks or {}).get(var.time_dim)
    if layer.view == "section" and isinstance(pick, dict) and pick.get("how", "one") != "one":
        return False
    return True


def rename_layers(layers: Sequence[LayerSpec], names: Dict[int, str],
                  by_hand: bool = True) -> Dict[str, str]:
    """Give the layers at these positions these names, all at once. by_hand:
    the user named it (no longer renumbered as "Layer N"). Nothing refers to
    a layer by its name (links and formulas use its uid), so nothing else
    changes. Returns {old name: new name} for the names that changed."""
    old = {i: layers[i].name for i in names if 0 <= i < len(layers)}
    moved = {old[i]: str(names[i]) for i in old if old[i] != str(names[i])}
    for i in old:
        layers[i].name = str(names[i])
        if by_hand:
            layers[i].auto_named = False
    return moved


def _name_key(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


def name_taken(layers: Sequence[LayerSpec], index: int, name: str) -> bool:
    """Whether another layer than the one at `index` is called `name`
    (case and spaces aside): two layers of one name can't be told apart."""
    key = _name_key(name)
    return any(_name_key(spec.name) == key for k, spec in enumerate(layers) if k != index)


def rename_problem(layers: Sequence[LayerSpec], index: int, name: str) -> str:
    """Why the layer at `index` can't be called `name` ("" when it can)."""
    if not 0 <= index < len(layers):
        return "There's no such layer."
    if not " ".join(str(name or "").split()):
        return "A layer needs a name."
    if AUTO_NAME.match(str(name)):
        return ""                              # (automatic again: always fine)
    key = _name_key(name)
    other = next((spec for k, spec in enumerate(layers)
                  if k != index and _name_key(spec.name) == key), None)
    if other is not None:
        return (f"Another layer is called {other.name}. Give this one a name of its own, "
                "so the two can be told apart.")
    return ""


#: "Layer 3" and the like: the automatic names (typed as a name: automatic again).
AUTO_NAME = re.compile(r"^\s*layer\s*\d+\s*$", re.I)


def link_levels_by_uid(layers: Sequence[LayerSpec]) -> int:
    """A layer following another's levels (settings "levels_link") points
    at that layer by its uid. Files from before held its name: each such link
    is pointed at the one layer of that name (and dropped when no layer, or
    more than one, has it). Returns how many links were changed."""
    uids = {spec.uid for spec in layers}
    changed = 0
    for spec in layers:
        settings = spec.settings if isinstance(spec.settings, dict) else {}
        link = settings.get("levels_link")
        if not link or link in uids:
            continue
        hits = [other for other in layers
                if other is not spec and _name_key(other.name) == _name_key(str(link))]
        if len(hits) == 1:
            settings["levels_link"] = hits[0].uid
        else:
            settings.pop("levels_link", None)
            settings.pop("levels_link_text", None)
        changed += 1
    return changed


def selection_for(layer: LayerSpec, var: VarInfo) -> Dict[str, int]:
    """The ``isel`` indexer that reduces `var` to one horizontal slice."""
    sel: Dict[str, int] = {}
    if var.time_dim:
        sel[var.time_dim] = int(layer.time_index)
    if var.level_dim:
        sel[var.level_dim] = int(layer.level_index or 0)
    for dim in var.extra_dims:
        pick = (layer.picks or {}).get(dim)
        sel[dim] = int(pick.get("index", 0)) if isinstance(pick, dict) else 0
    return sel


#: Time means (time_mean_slice), the newest within a memory budget, and
#: forgotten when their file is closed (core/lru.py).
from esdtools.core.lru import ByteLRU as _ByteLRU  # noqa: E402
_TIME_MEANS = _ByteLRU("time means", budget_mb=512, max_items=32)


def time_mean_slice(layer: LayerSpec, store: DatasetStore, name: Optional[str] = None):
    """The layer's field averaged over every timestep (at its level), as a
    DataArray; None when the variable has no time axis. Remembered, since it
    reads the whole record."""
    info = store.open(layer.path)
    name = name or layer.variable
    var = info.variables[name]
    if not var.time_dim:
        return None
    sel = selection_for(layer, var)
    sel.pop(var.time_dim, None)
    a, b = _anomaly_base(layer, var.size_of(var.time_dim))
    how = str((layer.processing or {}).get("anom_weights") or "length")
    key = (layer.path, name, tuple(sorted(sel.items())), a, b, how)
    hit = _TIME_MEANS.get(key)
    if hit is None:
        da = info.dataset[name].isel(sel)
        if (a, b) != (0, var.size_of(var.time_dim) - 1):
            da = da.isel({var.time_dim: slice(a, b + 1)})
        weights = None
        if how == "length":
            # Each step by its length (Anomaly > Weights), as Averages weighs a mean.
            from esdtools.core import slicing
            try:
                w, _how = slicing.time_weights(info, var, list(range(a, b + 1)), "length")
                w = np.asarray(w, dtype=float)
                weights = None if w.size == 0 or np.allclose(w, w[0]) else w
            except Exception:                  # noqa: BLE001 - no lengths: equal
                weights = None
        hit = _TIME_MEANS.put(key, _chunked_time_mean(da, var.time_dim, weights))
    return hit


def _anomaly_base(layer: LayerSpec, n: int) -> Tuple[int, int]:
    """The anomaly's base period (Pre-process > Anomaly > Years from … to), as
    the first and last step, both included; every step when not set."""
    proc = layer.processing or {}
    try:
        a = min(max(int(proc.get("anom_start") or 0), 0), max(n - 1, 0))
        stop = int(proc.get("anom_stop", -1))
    except (TypeError, ValueError):
        return 0, max(n - 1, 0)
    b = n - 1 if stop < 0 else min(stop, n - 1)
    return min(a, b), max(a, b)


#: Time steps read at once for a time mean: the whole record is never in
#: memory together, only this many steps of it and the running sums.
TIME_MEAN_CHUNK = 64


def _chunked_time_mean(da, tdim: str, weights=None):
    """da.mean(tdim, skipna=True), read TIME_MEAN_CHUNK steps at a time (a
    running sum and count), so a long record needn't fit in memory at once.
    With dask the data is read in pieces anyway: its own mean is used.
    `weights` (one per step, or None for equal): a weighted mean, missing
    values left out of both the sum and the weights."""
    n = int(da.sizes.get(tdim, 0))
    # (da.chunks, not da.data.chunks: .data would read a lazily opened file)
    if weights is None and (n <= TIME_MEAN_CHUNK or getattr(da, "chunks", None)):
        mean = da.mean(tdim, skipna=True)
        return mean.load() if hasattr(mean, "load") else mean
    total = count = None
    for start in range(0, n, TIME_MEAN_CHUNK):
        part = da.isel({tdim: slice(start, start + TIME_MEAN_CHUNK)})
        vals = np.asarray(part.values, dtype=np.float64)
        axis = part.dims.index(tdim)
        ok = np.isfinite(vals)
        if weights is None:
            s = np.where(ok, vals, 0.0).sum(axis=axis)
            c = ok.sum(axis=axis)
        else:
            shape = [1] * vals.ndim
            shape[axis] = vals.shape[axis]
            w = np.asarray(weights[start:start + vals.shape[axis]], float).reshape(shape)
            s = np.where(ok, vals * w, 0.0).sum(axis=axis)
            c = np.where(ok, w, 0.0).sum(axis=axis)
        total = s if total is None else total + s
        count = c if count is None else count + c
        del vals, ok
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(count > 0, total / np.where(count > 0, count, 1), np.nan)
    try:
        template = da.isel({tdim: 0}, drop=True)
    except TypeError:                          # (an array type without drop=)
        template = da.isel({tdim: 0})
    return template.copy(data=mean.astype(np.result_type(template.dtype, np.float32)))


def select_slice(layer: LayerSpec, store: DatasetStore):
    """The 2-D DataArray(s) a layer will draw.

    Returns one DataArray, or a (u, v) pair for a vector layer. This is what
    the plot page will call; it lives here so it can be tested without Qt.
    """
    info = store.open(layer.path)
    var = info.variables[layer.variable]
    sel = selection_for(layer, var)
    u = info.dataset[layer.variable].isel(sel)
    if layer.plot_type != "vector":
        return u
    v = info.dataset[layer.v_variable].isel(sel)
    return u, v
