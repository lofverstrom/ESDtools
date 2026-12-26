"""
reference.py

Subtracting a field (Pre-process > Anomaly > Field): which step of the
reference to take for the layer's timestep, and making a monthly
climatology file from a dataset once, so it is read rather than worked out
again on every draw.

A reference is a variable in a file (the layer's own file, or another):

* a monthly climatology: 12 steps (a "month" axis, or a time axis of 12);
  the layer's timestep takes the one of its month;
* another time series: the step nearest the layer's date (or the same step
  number, when the dates can't be compared);
* a single field (no time axis, or one step): used for every timestep.

"auto" picks the first of these that fits.
"""
from __future__ import annotations

import os
import re
from typing import Optional, Tuple

from esdtools.core import data_model as dm

MATCHES = {
    "auto": "Automatically",
    "month": "By month (a monthly climatology)",
    "date": "The nearest date",
    "step": "The same step number",
    "first": "One field for every step",
}

_MONTH = re.compile(r"^\s*-?\d{1,4}-(\d{2})")


def ref_time_dim(rvar: dm.VarInfo) -> Optional[str]:
    """The reference's time-like axis: its time axis, or a "month" axis."""
    if rvar.time_dim:
        return rvar.time_dim
    for dim in rvar.dims:
        if str(dim).lower() in ("month", "months", "mon"):
            return dim
    return None


def month_of(info: dm.DatasetInfo, var: dm.VarInfo, index: int) -> Optional[int]:
    """1..12 for the layer's timestep `index`, from its date."""
    if not var.time_dim:
        return None
    labels = info.time_labels(var.time_dim)
    if not 0 <= index < len(labels):
        return None
    m = _MONTH.match(labels[index].text)
    return int(m.group(1)) if m else None


def pick_step(layer_info: dm.DatasetInfo, var: dm.VarInfo, time_index: int,
              ref_info: dm.DatasetInfo, rvar: dm.VarInfo,
              match: str = "auto") -> Tuple[Optional[int], str]:
    """(the reference's step to use, how it was chosen). None for a reference
    without a time-like axis (there is only one field)."""
    tdim = ref_time_dim(rvar)
    n = rvar.size_of(tdim) if tdim else 0
    if n <= 1:
        return (0 if n == 1 else None), "its only field"
    if match == "first":
        return 0, "its first field"
    month = month_of(layer_info, var, time_index)
    if match in ("auto", "month") and (n == 12 or match == "month"):
        if month is None:
            return 0, "its first month (this timestep has no date)"
        if n == 12:
            return month - 1, f"month {month}"
        # A longer series: its first step in the same month.
        labels = ref_info.time_labels(tdim) if tdim == rvar.time_dim else []
        for i, lab in enumerate(labels):
            m = _MONTH.match(lab.text)
            if m and int(m.group(1)) == month:
                return i, f"its first step in month {month}"
        return 0, "its first step (no step in the same month)"
    if match in ("auto", "date") and var.time_dim and tdim == rvar.time_dim:
        mine = layer_info.time_values(var.time_dim)
        theirs = ref_info.time_values(tdim)
        t = mine[time_index] if 0 <= time_index < len(mine) else None
        if t is not None and theirs and all(v is not None for v in theirs):
            i = min(range(len(theirs)), key=lambda k: abs(theirs[k] - t))
            return i, f"its step nearest this date ({ref_info.time_labels(tdim)[i].text})"
        if match == "date":
            return None, "the dates can't be compared"
    # the same step number
    if time_index < n:
        return time_index, f"step {time_index + 1}"
    return n - 1, f"its last step (it has only {n})"


def selection(layer: dm.LayerSpec, var: dm.VarInfo, layer_info: dm.DatasetInfo,
              ref_info: dm.DatasetInfo, rvar: dm.VarInfo, match: str
              ) -> Tuple[dict, str]:
    """The isel for the reference's 2-D field at the layer's timestep, and
    what it is, in words."""
    sel, how = {}, ""
    tdim = ref_time_dim(rvar)
    for dim in rvar.dims:
        if dim in (rvar.y_dim, rvar.x_dim):
            continue
        if dim == tdim:
            i, how = pick_step(layer_info, var, int(layer.time_index), ref_info, rvar, match)
            if i is None:
                raise ValueError(how)
            sel[dim] = i
        elif dim == rvar.level_dim and var.level_dim and layer.level_index is not None \
                and rvar.size_of(dim) == var.size_of(var.level_dim):
            sel[dim] = int(layer.level_index)
        else:
            sel[dim] = 0
    return sel, how or "its only field"


# ---------------------------------------------------------------------------
# Making a monthly climatology file
# ---------------------------------------------------------------------------
def climatology_path(path: str, variable: str) -> str:
    """Where a monthly climatology of `variable` in `path` goes by default:
    next to it, tas_Amon_...nc -> tas_Amon_..._tas_monthly_clim.nc."""
    folder = os.path.dirname(os.path.abspath(path)) if os.path.exists(path) else os.getcwd()
    stem = os.path.splitext(os.path.basename(path.split("*")[0]) or "data")[0] or "data"
    return os.path.join(folder, f"{stem}_{variable}_monthly_clim.nc")


def write_monthly_climatology(info: dm.DatasetInfo, variable: str, out_path: str) -> str:
    """The mean of each calendar month over every year of `variable`,
    written as a NetCDF file with a 12-step "month" axis. Returns the path."""
    var = info.variables.get(variable)
    if var is None or not var.time_dim:
        raise ValueError(f"{variable} has no time axis to make a climatology from")
    da = info.dataset[variable]
    try:
        months = da[var.time_dim].dt.month
    except Exception as exc:                  # noqa: BLE001 - undecoded times
        raise ValueError(f"the times of {variable} aren't dates ({exc})") from exc
    clim = da.groupby(months).mean(var.time_dim)
    clim = clim.rename({clim.dims[0]: "month"}) if clim.dims[0] != "month" else clim
    clim.attrs = dict(da.attrs)
    clim.attrs["long_name"] = (da.attrs.get("long_name") or variable) + " (monthly climatology)"
    clim.attrs["climatology_of"] = info.path
    out = clim.to_dataset(name=variable)
    out.attrs["history"] = f"Monthly climatology of {variable} in {info.path}, by Plot Studio"
    tmp = out_path + ".part"
    from esdtools.core.quiet_hdf5 import quiet_hdf5
    with quiet_hdf5():
        out.to_netcdf(tmp)
    os.replace(tmp, out_path)
    return out_path


# ---------------------------------------------------------------------------
# The field's own Pre-process steps
# ---------------------------------------------------------------------------
#: Settings a reference never has of its own: an anomaly (it isn't compared
#: with yet another field), and anything to do with its own reference.
_NOT_OWN = ("anomaly", "anom_start", "anom_stop", "anom_months",
            "ref_file", "ref_var", "ref_match", "ref_processing")


def own_steps(p) -> dict:
    """The field's own Pre-process steps (a layer's processing, as stored),
    from the layer's settings `p`: "ref_processing", without an anomaly."""
    stored = p.get("ref_processing") if isinstance(p, dict) else None
    return {k: v for k, v in dict(stored or {}).items() if k not in _NOT_OWN}


def has_own_steps(p) -> bool:
    from esdtools.core import preprocess
    own = own_steps(p)
    return bool(own) and preprocess.is_active(own)


def describe_own_steps(p) -> str:
    """What the field's own steps are, in a few words ("" for none)."""
    from esdtools.core import preprocess
    from esdtools.core import steps
    own = own_steps(p)
    if not own:
        return ""
    from esdtools.core import copy_steps
    q = preprocess.settings(own)
    holder = dm.LayerSpec(processing=own)
    out = []
    for step in steps.all_steps():
        if step.active(q):
            what = copy_steps.describe(step, holder)
            out.append(f"{step.title.lower()} ({what})" if what else step.title.lower())
    return "; ".join(out)


def reference_spec(layer: dm.LayerSpec, var: dm.VarInfo, layer_info: dm.DatasetInfo,
                   ref_info: dm.DatasetInfo, rvar: dm.VarInfo, p) -> Tuple[dm.LayerSpec, str]:
    """The field to subtract as a layer of its own (its file, variable, the
    step matched to the layer's timestep, and its own Pre-process steps), so it
    is read and pre-processed just as a layer is. (layer, how its step was
    chosen)."""
    sel, how = selection(layer, var, layer_info, ref_info, rvar, p.get("ref_match") or "auto")
    picks = {}
    for dim, i in sel.items():
        if dim not in (rvar.time_dim, rvar.level_dim):
            picks[str(dim)] = {"how": "one", "index": int(i)}
    spec = dm.LayerSpec(
        name="the field to subtract", path=ref_info.path, variable=rvar.name,
        time_index=int(sel.get(rvar.time_dim, 0)) if rvar.time_dim else 0,
        level_index=int(sel[rvar.level_dim]) if rvar.level_dim in sel else (
            0 if rvar.level_dim else None),
        plot_type="filled", processing=own_steps(p), picks=picks)
    return spec, how


# ---------------------------------------------------------------------------
# Sections and Hovmöllers: the field to subtract along the same axes
# ---------------------------------------------------------------------------
def is_section(layer: dm.LayerSpec) -> bool:
    """A section or Hovmöller layer (its axes aren't latitude and longitude)."""
    return getattr(layer, "view", "map") in ("section", "hovmoller")


def fits_section(layer: dm.LayerSpec, var: dm.VarInfo, rvar: dm.VarInfo) -> bool:
    """`rvar` has the section's axes (the same dimensions, the same lengths),
    so it can be read along them and subtracted. Its other dimensions, 5-D
    and beyond (the MOC's region and component, say), are picked as the
    layer's are."""
    try:
        dims = [d for d in layer.axis_dims(var) if d]
    except Exception:                          # noqa: BLE001 - not a section
        return False
    return bool(dims) and all(d in rvar.dims and rvar.size_of(d) == var.size_of(d)
                              for d in dims)


def section_reference_spec(layer: dm.LayerSpec, var: dm.VarInfo,
                           layer_info: dm.DatasetInfo, ref_info: dm.DatasetInfo,
                           rvar: dm.VarInfo, p) -> Tuple[dm.LayerSpec, str]:
    """The field to subtract from a section or Hovmöller as a layer of its
    own: the layer itself (its axes, Where, and the picks of its other
    dimensions) with the reference's file and variable, its timestep matched
    to the layer's (pick_step), and its own Pre-process steps."""
    import copy as _copy
    if not fits_section(layer, var, rvar):
        dims = " × ".join(d for d in layer.axis_dims(var) if d)
        raise ValueError(f"{rvar.name} doesn't have this plot's axes ({dims})")
    spec = _copy.deepcopy(layer)
    spec.name, spec.path, spec.variable = "the field to subtract", ref_info.path, rvar.name
    spec.processing, spec.combine, spec.file_from = own_steps(p), {}, ""
    spec.time_blend = None
    if ref_info.path != layer_info.path:
        spec.formulas = {}
    # The layer's picks of dimensions the field has (others: their first value).
    spec.picks = {d: v for d, v in dict(layer.picks or {}).items() if d in rvar.dims}
    how = "the same axes"
    axes = [d for d in layer.axis_dims(var) if d]
    tdim = ref_time_dim(rvar)
    if tdim and tdim not in axes:
        i, how = pick_step(layer_info, var, int(layer.time_index), ref_info, rvar,
                           p.get("ref_match") or "auto")
        if i is None:
            raise ValueError(how)
        spec.time_index = int(i)
        if tdim != rvar.time_dim:
            spec.picks[str(tdim)] = {"how": "one", "index": int(i)}
    if rvar.level_dim and rvar.level_dim not in axes:
        same = bool(var.level_dim) and rvar.size_of(rvar.level_dim) == var.size_of(var.level_dim)
        spec.level_index = int(layer.level_index or 0) if same else 0
    return spec, how


# ---------------------------------------------------------------------------
# "Its step" and "its own steps" kept in agreement
# ---------------------------------------------------------------------------
_TIME_MEAN_KEYS = ("time_mean", "time_mean_start", "time_mean_stop", "time_mean_months",
                   "time_mean_in_range")


def _is_series(rvar: dm.VarInfo) -> bool:
    """A time series longer than a year of months (not itself a climatology)."""
    tdim = ref_time_dim(rvar)
    return bool(tdim) and tdim == rvar.time_dim and rvar.size_of(tdim) > 12


def steps_for_match(match: str, rvar: dm.VarInfo, own: dict) -> dict:
    """The field's own steps (`own`, as stored) made to agree with how its step
    is chosen (`match`, MATCHES):

    * By month: a long series becomes its monthly climatology (Averages:
      Monthly climatology, all 12 months), so this layer's month takes that
      month's mean over the years; a 12-step climatology is used as it is.
    * The nearest date, the same step number: one of its steps, so no time
      mean of its own.
    * Automatically, One field for every step: left as they are (a time mean
      of its own then makes the one field)."""
    out = {k: v for k, v in dict(own or {}).items()}
    if match == "month":
        if _is_series(rvar):
            out["time_mean"] = "monthly"
            out["time_mean_months"] = list(range(1, 13))
        elif out.get("time_mean") == "monthly":
            for k in _TIME_MEAN_KEYS:
                out.pop(k, None)
    elif match in ("date", "step"):
        for k in _TIME_MEAN_KEYS:
            out.pop(k, None)
    return out


def match_for_steps(own: dict, current: str) -> str:
    """How its step is chosen, made to agree with its own steps: a time mean
    over a range or a season makes one field (One field for every step); a
    monthly climatology goes by month; otherwise `current` stays."""
    tm = (own or {}).get("time_mean", "none")
    if tm in ("all", "range", "months"):
        return "first"
    if tm == "monthly":
        return "month"
    return current


# ---------------------------------------------------------------------------
# What the field is: in its file, and as it is subtracted
# ---------------------------------------------------------------------------
def _span(info: dm.DatasetInfo, dim: str) -> str:
    try:
        labels = info.time_labels(dim)
    except Exception:                          # noqa: BLE001 - no labels: just the count
        return ""
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0].text
    return f"{labels[0].text} … {labels[-1].text}"


def units_after(rvar: dm.VarInfo, own: dict) -> str:
    """The field's units once its own steps have run (its units step's label)."""
    from esdtools.core import preprocess
    import numpy as np
    try:
        _z, label, _done, _problem = preprocess.apply(
            np.zeros((1, 1)), np.zeros(1), np.zeros(1), rvar.units or "", own)
        return label or rvar.units or ""
    except Exception:                          # noqa: BLE001 - as in the file
        return rvar.units or ""


def describe_field(layer: dm.LayerSpec, var: dm.VarInfo, layer_info: dm.DatasetInfo,
                   ref_info: dm.DatasetInfo, rvar: dm.VarInfo, p) -> Tuple[list, list]:
    """What the field to subtract is, as (label, text) rows: in its file (its
    name, units, dimensions, grid, time span), and as it is subtracted at the
    layer's timestep (which step or mean, which level, its units and shape
    after its own steps, and how it meets the layer's grid). Reads only the
    file's description and time axis, not its data."""
    from esdtools.core import preprocess
    from esdtools.core import slicing
    own = own_steps(p)
    dims = " × ".join(f"{d} {n}" for d, n in zip(rvar.dims, rvar.shape, strict=True)) or "a single value"
    grid = {"regular": "a regular latitude–longitude grid",
            "curvilinear": "a curvilinear grid (2-D latitude and longitude)",
            "unstructured": "an unstructured mesh"}.get(rvar.grid, rvar.grid)
    tdim = ref_time_dim(rvar)
    in_file = [("In the file", f"{rvar.name}" + (f" ({rvar.long_name})" if rvar.long_name
                                                 and rvar.long_name != rvar.name else "")
                + f" in {os.path.basename(ref_info.path) or 'the file'}"),
               ("Dimensions", f"{dims}, on {grid}"),
               ("Units", rvar.units or "none given")]
    if tdim:
        n = rvar.size_of(tdim)
        span = _span(ref_info, tdim) if tdim == rvar.time_dim else ""
        kind = ("a 12-step monthly climatology" if n == 12 else
                "one field" if n == 1 else f"{n} steps")
        in_file.append(("Time", kind + (f": {span}" if span and n > 1 else "")))

    used = []
    q = preprocess.settings(own)
    if is_section(layer):
        return in_file, _describe_section(layer, var, layer_info, ref_info, rvar, p, tdim)
    try:
        spec, how = reference_spec(layer, var, layer_info, ref_info, rvar, p)
    except Exception as exc:                   # noqa: BLE001 - said instead
        return in_file, [("Can't be used", str(exc))]
    if q.get("time_mean", "none") != "none" and rvar.time_dim:
        try:
            _idx, words = slicing.time_steps(spec, rvar, ref_info, q)
            what = ("its monthly climatology: " if q["time_mean"] == "monthly" else
                    "its time mean: ") + words
        except Exception as exc:               # noqa: BLE001
            what = f"its time mean ({exc})"
        used.append(("Time", what))
    elif tdim:
        used.append(("Time", how))
    if rvar.level_dim:
        i = int(spec.level_index or 0)
        try:
            lev = dm.dim_labels(ref_info, rvar, rvar.level_dim)[i]
        except Exception:                      # noqa: BLE001
            lev = str(i + 1)
        same = bool(var.level_dim) and rvar.size_of(rvar.level_dim) == var.size_of(var.level_dim)
        used.append(("Level", f"{rvar.level_dim} {lev}" + (" (the layer's level)" if same
                                                           else " (its first)")))
    others = [d for d in rvar.dims if d not in (tdim, rvar.level_dim, rvar.y_dim, rvar.x_dim)]
    if others:
        used.append(("Also", ", ".join(f"{d} at its first value" for d in others)))
    steps = describe_own_steps(p)
    units = units_after(rvar, own) if steps else (rvar.units or "")
    used.append(("Its own steps", steps or "none: it is read as it is and takes the "
                                           "layer's units step"))
    if steps:
        used.append(("Units", units or "none given"))
    ry, rx = rvar.size_of(rvar.y_dim), rvar.size_of(rvar.x_dim)
    ly, lx = var.size_of(var.y_dim), var.size_of(var.x_dim)
    if (ry, rx) == (ly, lx):
        used.append(("Shape", f"{rvar.y_dim} {ry} × {rvar.x_dim} {rx}: the layer's grid"))
    elif rvar.grid == "regular" and var.grid == "regular":
        used.append(("Shape", f"{rvar.y_dim} {ry} × {rvar.x_dim} {rx}, put on the layer's "
                              f"{ly} × {lx} by the nearest points"))
    else:
        used.append(("Shape", f"{ry} × {rx}: another grid than the layer's ({ly} × {lx}); "
                              "it can't be subtracted"))
    return in_file, used


def _describe_section(layer, var, layer_info, ref_info, rvar, p, tdim) -> list:
    """describe_field's "as subtracted" rows for a section or Hovmöller."""
    from esdtools.core import preprocess
    used = []
    try:
        spec, how = section_reference_spec(layer, var, layer_info, ref_info, rvar, p)
    except Exception as exc:                   # noqa: BLE001 - said instead
        return [("Can't be used", str(exc))]
    axes = [d for d in layer.axis_dims(var) if d]
    own = own_steps(p)
    if preprocess.settings(own).get("time_mean", "none") != "none" and rvar.time_dim:
        used.append(("Time", "its time mean (its own steps)"))
    elif tdim and tdim not in axes:
        used.append(("Time", how))
    others = [d for d in rvar.dims if d not in axes and d != tdim]
    if others:
        picks = spec.picks or {}
        words = []
        for d in others:
            pk = picks.get(d) or {}
            if d == rvar.level_dim and d not in picks:
                words.append(f"{d} step {int(spec.level_index or 0) + 1}")
            elif pk.get("how") == "mean":
                words.append(f"{d} averaged as the layer's")
            else:
                words.append(f"{d} step {int(pk.get('index', 0)) + 1}"
                             + (" (as the layer's)" if d in (layer.picks or {}) else ""))
        used.append(("Also", ", ".join(words)))
    steps = describe_own_steps(p)
    used.append(("Its own steps", steps or "none: it is read as it is and takes the "
                                           "layer's units step"))
    if steps:
        used.append(("Units", units_after(rvar, own) or "none given"))
    used.append(("Shape", " × ".join(f"{d} {rvar.size_of(d)}" for d in axes)
                 + ": the plot's axes"))
    return used
