"""
copy_steps.py

Copy a layer's pre-processing (the Pre-process page's steps: units, masks,
averages, anomaly ...) to another layer: Load Data's "Copy pre-processing…".
No Qt.

    copyable(src)                   the steps that do something in `src`
    caution(step, src, dst, ...)    why a step may not suit the other layer
                                    ("" when it carries over as it is)
    copy_steps(src, dst, keys)      dst's processing with those steps copied

Steps are copied whole: every setting of a step (core/steps/, the same
groups the Pre-process page shows) is set to the source layer's value, so
a step that is copied works exactly as it did there. Steps not chosen are
left as they were on the layer copied to.

Not every step means the same on another variable or file, so each gets a
caution when it may not:

* Units (and scale and offset) were chosen for the source's units: a
  conversion from K means nothing to a variable in Pa.
* Mask by value: the cutoffs are values of the source variable.
* Mask by another variable, an anomaly from a field, read "from this
  file": on a layer from another file, they would be read from that file.
* Averages over a range of time steps: the steps are counted in the
  source's file; another file's steps may be other dates.

A step with a caution is offered but not ticked; the others are.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Optional

from esdtools.core import preprocess
from esdtools.core import steps as _steps


def _same(a: str, b: str) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def _same_file(src, dst) -> bool:
    from esdtools.core import data_model as dm
    try:
        return dm.normalize_path(src.path) == dm.normalize_path(dst.path)
    except Exception:                          # noqa: BLE001 - a path that isn't one
        return (src.path or "") == (dst.path or "")


def copyable(src) -> List[_steps.Step]:
    """The steps that do something in `src` (a LayerSpec), in the order they run."""
    p = preprocess.settings(src.processing)
    return [s for s in _steps.all_steps() if s.active(p)]


def caution(step: _steps.Step, src, dst, src_units: str = "", dst_units: str = "") -> str:
    """Why `step`, as `src` (LayerSpec) has it, may not suit `dst`; "" when it
    carries over as it is. `src_units`, `dst_units`: their variables' units
    in their files, when known."""
    p = preprocess.settings(src.processing)
    same_var = src.variable == dst.variable and _same_file(src, dst)
    if step.key == "units":
        if src_units and dst_units and not _same(src_units, dst_units):
            return (f"Set for {src.variable} in {src_units}; {dst.variable or 'this layer'} "
                    f"is in {dst_units}.")
        if not same_var and not (src_units and dst_units):
            return f"Set for {src.variable}'s units."
        return ""
    if step.key == "mask_values":
        if not same_var:
            return f"The cutoffs are values of {src.variable}."
        return ""
    if step.key == "mask_variable":
        if not p.get("mask_file") and not _same_file(src, dst):
            return (f"The mask ({p.get('mask_var') or '?'}) is read from the layer's own "
                    "file, which here is another file.")
        return ""
    if step.key == "mask_layer":
        if p.get("mask_layer") and p.get("mask_layer") == getattr(dst, "uid", None):
            return "It is this layer's own filter: a layer can't filter by itself."
        return ""
    if step.key == "anomaly":
        if p.get("anomaly") == "field" and not p.get("ref_file") and not _same_file(src, dst):
            return "The field to subtract is read from the layer's own file, here another."
        if p.get("anomaly") in ("time", "monthly", "seasonal") and not _same_file(src, dst) \
                and (p.get("anom_start") or p.get("anom_stop", -1) != -1):
            return "Its time steps are counted in the other file."
        return ""
    if step.key == "averages":
        ranged = p.get("time_mean_start") or p.get("time_mean_stop", -1) != -1
        if ranged and not _same_file(src, dst):
            return "Its time steps are counted in the other file."
        return ""
    return ""


def copy_steps(src_processing: Optional[Dict[str, Any]],
               dst_processing: Optional[Dict[str, Any]],
               keys: Iterable[str]) -> Dict[str, Any]:
    """`dst_processing` with the steps named by `keys` (Step.key) set as in
    `src_processing`, setting by setting; the other steps as they were."""
    src = preprocess.settings(src_processing)
    out = copy.deepcopy(dst_processing or {})
    for key in keys:
        step = _steps.get(key)
        if step is None:
            continue
        for name in step.defaults:
            out[name] = copy.deepcopy(src[name])
    return out


def describe(step: _steps.Step, src) -> str:
    """What `step` does in `src` (a LayerSpec), in a few words."""
    p = preprocess.settings(src.processing)
    num = lambda v: f"{float(v):g}"            # noqa: E731
    if step.key == "units":
        bits = []
        if p.get("unit_to"):
            bits.append(f"{p.get('unit_from') or 'its units'} \u2192 {p['unit_to']}")
        if p.get("scale") not in (1, 1.0, None) or p.get("offset") not in (0, 0.0, None):
            bits.append(f"\u00D7 {num(p['scale'])} + {num(p['offset'])}")
        if p.get("units_label"):
            bits.append(f"labelled {p['units_label']}")
        return ", ".join(bits)
    if step.key == "mask_values":
        bits = []
        if preprocess.range_text(p):
            bits.append(preprocess.range_text(p))
        if p.get("mask_equal"):
            bits.append("hide " + ", ".join(num(v) for v in p["mask_equal"]))
        return ", ".join(bits)
    if step.key == "mask_region" and p.get("region_shapes"):
        from esdtools.core import ref_regions as RR
        return f"keep {p.get('region_keep', 'inside')} {RR.words_of(p['region_shapes'])}"
    if step.key == "mask_region":
        return (f"keep {p.get('region_keep', 'inside')} {num(p['region_lat0'])} to "
                f"{num(p['region_lat1'])}\u00B0N, {num(p['region_lon0'])} to "
                f"{num(p['region_lon1'])}\u00B0E")
    if step.key == "mask_variable":
        where = f" ({p['mask_file']})" if p.get("mask_file") else ""
        return f"by {p.get('mask_var') or '?'}{where}"
    if step.key == "anomaly":
        from esdtools.core import reference as R
        own = R.describe_own_steps(p) if p.get("anomaly") == "field" else ""
        return f"{p.get('anomaly')} anomaly" + (f" (the field with its own {own})" if own else "")
    if step.key == "averages":
        bits = []
        if p.get("time_mean") not in (None, "none"):
            bits.append(f"time mean: {p['time_mean']}")
        if p.get("zonal_mean"):
            bits.append("zonal mean")
        return ", ".join(bits)
    if step.key == "dims":
        bits = [f"{d} in {e.get('units') or '× ' + num(e.get('factor', 1.0))}"
                for d, e in (p.get("dim_scale") or {}).items() if isinstance(e, dict)]
        bits += [f"{d} flipped" for d in (p.get("dim_flip") or [])]
        for d in (p.get("dim_crop") or {}):
            crop = preprocess.dim_crop(p, d)
            if crop is not None:
                lo, hi = ("…" if v is None else num(v) for v in crop)
                bits.append(f"{d} cropped to {lo} to {hi}")
        return ", ".join(bits)
    if step.key == "calendar":
        return f"times shifted {num(p.get('time_shift_days') or 0)} days"
    bits = [f"{name} = {p.get(name)}" for name, default in step.defaults.items()
            if p.get(name) != default]
    return ", ".join(bits[:3]) + (" \u2026" if len(bits) > 3 else "")
