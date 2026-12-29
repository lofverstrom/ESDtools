"""
masks.py

Steps: hide part of the data. By value (keep only a range, or hide a
range, or values equal to given ones, in the units after the values stage), by a latitude/longitude region (keep inside
or outside a box; longitudes may run across the date line, e.g. 150 to
-120), and by another variable, from this file or another (keep where it is
at least, or below, a threshold, or where it has a value).

And by another layer's filter: whatever that layer's own masks keep (its
value range, mask variable, region and filter), worked out on its data at
its own step, kept here too.

What the masks hide is set to missing once they have all run (see
steps/__init__.py), and the anomaly's means are taken over what is left.
"""
from __future__ import annotations

from typing import Any, Dict, List

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py)

from esdtools.core.steps import CodeContext, Slice, Step, register

MASK_RULES = {"ge": "Keep where the mask ≥ threshold",
              "lt": "Keep where the mask < threshold",
              "eq": "Keep where the mask = threshold",
              "valid": "Keep where the mask has a value (not missing)"}


# -- by value ---------------------------------------------------------------------
def _value_active(p: Dict[str, Any]) -> bool:
    from esdtools.core import preprocess as P
    return (p.get("mask_below") is not None or p.get("mask_above") is not None
            or bool(P.equal_values(p)))


def _value_apply(s: Slice, p: Dict[str, Any]) -> None:
    from esdtools.core import preprocess as P
    s.hide_unless(P.value_keep(s.z, p))


def _value_code(c: CodeContext, p: Dict[str, Any]) -> List[str]:
    ref = "np.hypot(u, v)" if c.vector else "z"
    from esdtools.core import preprocess as P
    cond = []
    lo, hi = P.value_range(p)
    if p.get("mask_between") and (lo is not None or hi is not None):
        # Hide the range itself, lo to hi.
        inside = ([f"({ref} >= {c.num(lo)})"] if lo is not None else []) \
            + ([f"({ref} <= {c.num(hi)})"] if hi is not None else [])
        cond.append(" & ".join(inside) if len(inside) == 1 else f"({' & '.join(inside)})")
    else:
        # Keep only the range, lo to hi.
        if lo is not None:
            cond.append(f"({ref} < {c.num(lo)})")
        if hi is not None:
            cond.append(f"({ref} > {c.num(hi)})")
    for v in P.equal_values(p):                # values equal to one typed (a fill value)
        cond.append(f"np.isclose({ref}, {c.num(v)}, rtol={P.EQUAL_RTOL!r}, atol=0)")
    L = [f"    hide = {' | '.join(cond)}"]
    for t in c.targets:
        L.append(f"    {t} = np.where(hide, np.nan, {t})")
    return L


register(Step(
    key="mask_values", title="Mask by value", card="mask", stage="mask", order=10,
    defaults={
        # A range of values, from `mask_below` to `mask_above` (in the units
        # after the values stage; None: no limit on that side). Kept only
        # (the rest hidden), or, with `mask_between`, hidden itself.
        "mask_below": None,
        "mask_above": None,
        "mask_between": False,
        # Hide values equal to any of these (a fill value such as -999, or 0):
        # a list of numbers, in the units after the values stage.
        "mask_equal": [],
    },
    description="Keep only a range of values, or hide a range, or values equal to given values (a fill "
                "value such as -999), in the units after any change of units. For vectors, "
                "they apply to the speed.",
    active=_value_active, apply=_value_apply, code=_value_code))


# -- by region ------------------------------------------------------------------------
def _region_active(p: Dict[str, Any]) -> bool:
    return bool(p.get("region_on"))


def _region_apply(s: Slice, p: Dict[str, Any]) -> None:
    if not s.spatial:
        return                      # a Section or Hovmöller: applied while reading instead
    from esdtools.core import preprocess as P
    s.hide_unless(P.region_keep(s.lon, s.lat, p, s.z.shape))


def _region_code(c: CodeContext, p: Dict[str, Any]) -> List[str]:
    num = c.num
    shapes = list(p.get("region_shapes") or [])
    if shapes:
        from esdtools.core import ref_regions as RR
        ref = c.targets[0]
        L = [f"    # Region: {'keep inside' if p['region_keep'] == 'inside' else 'keep outside'} "
             f"{RR.words_of(shapes)}",
             f"    if lon.ndim == 1 and lat.ndim == 1 and {ref}.ndim == 2:",
             "        LON, LAT = np.meshgrid(lon, lat)",
             "    else:",
             f"        LON, LAT = np.broadcast_to(lon, {ref}.shape), "
             f"np.broadcast_to(lat, {ref}.shape)"]
        L += RR.code_lines(shapes)
        keep = "inside" if p["region_keep"] == "inside" else "~inside"
        for t in c.targets:
            L.append(f"    {t} = np.where({keep}, {t}, np.nan)")
        return L
    la0, la1 = sorted((float(p["region_lat0"]), float(p["region_lat1"])))
    lo0, lo1 = float(p["region_lon0"]), float(p["region_lon1"])
    span = (lo1 - lo0) % 360.0 or (360.0 if lo1 != lo0 else 0.0)
    ref = c.targets[0]
    L = [f"    # Region: {'keep inside' if p['region_keep'] == 'inside' else 'keep outside'} "
         f"{la0:g} to {la1:g} N, {lo0:g} to {lo1:g} E",
         f"    if lon.ndim == 1 and lat.ndim == 1 and {ref}.ndim == 2:",
         "        LON, LAT = np.meshgrid(lon, lat)",
         "    else:",
         f"        LON, LAT = np.broadcast_to(lon, {ref}.shape), np.broadcast_to(lat, {ref}.shape)",
         f"    inside = (LAT >= {num(la0)}) & (LAT <= {num(la1)})"
         + (f" & (((LON - {num(lo0)}) % 360.0) <= {num(span)} + 1e-9)"
            if abs(lo1 - lo0) < 360 else "")]
    keep = "inside" if p["region_keep"] == "inside" else "~inside"
    for t in c.targets:
        L.append(f"    {t} = np.where({keep}, {t}, np.nan)")
    return L


register(Step(
    key="mask_region", title="Mask by region", card="mask", stage="mask", order=20,
    defaults={
        "region_on": False,
        "region_lat0": -90.0, "region_lat1": 90.0,
        "region_lon0": -180.0, "region_lon1": 180.0,
        "region_keep": "inside",
        # The standard regions instead of the box (core/ref_regions.py keys:
        # "ar6:MED", "cmip7:nh"); empty: the box.
        "region_shapes": [],
    },
    description="Keep the data inside (or outside) a latitude/longitude box. Longitudes "
                "may run across the date line (150 to -120).",
    active=_region_active, apply=_region_apply, code=_region_code))


# -- by another variable --------------------------------------------------------------
def _var_active(p: Dict[str, Any]) -> bool:
    return bool(p.get("mask_var"))


def _var_apply(s: Slice, p: Dict[str, Any]) -> None:
    if not s.spatial:
        return
    from esdtools.core import preprocess as P
    if s.mask is None:
        s.note(f"the mask {p['mask_var']} couldn't be read")
    elif np.shape(s.mask) != s.z.shape:
        s.note(f"the mask {p['mask_var']} is on a different grid "
               f"{np.shape(s.mask)} from the data {s.z.shape}")
    else:
        s.hide_unless(P.keep_from_mask(s.mask, p))


def _var_code(c: CodeContext, p: Dict[str, Any]) -> List[str]:
    spec, var = c.spec, c.var
    mpath = p["mask_file"] or spec.path
    minfo = c.store.open(mpath)
    mvar = minfo.variables.get(p["mask_var"])
    if mvar is None or c.mask_selection is None:
        return []
    msel = c.mask_selection(spec, var, mvar, mpath == spec.path, p)
    src = "ds" if mpath == spec.path else c.open_line(mpath)
    L = ["    # Mask: " + " ".join(f"{p['mask_var']} ({MASK_RULES.get(p['mask_rule'], '')})".split()),
         f"    mda = {src}[{p['mask_var']!r}].isel({msel!r})"]
    if mvar.grid == "unstructured":
        L.append("    mask = np.asarray(mda.values, dtype=float).ravel()")
    else:
        L.append(f"    mask = np.asarray(mda.transpose({mvar.y_dim!r}, {mvar.x_dim!r}).values, "
                 "dtype=float)")
    ref = c.targets[0]
    if mvar.grid == "regular" and var.grid == "regular":
        L += [f"    if mask.shape != {ref}.shape:   # another grid: nearest points",
              f"        mlat = np.asarray(mda[{mvar.lat_name!r}].values, dtype=float)",
              f"        mlon = np.asarray(mda[{mvar.lon_name!r}].values, dtype=float)",
              "        j = [int(np.argmin(np.abs(mlat - v))) for v in lat]",
              "        i = [int(np.argmin(np.abs((mlon - v + 180) % 360 - 180))) for v in lon]",
              "        mask = mask[np.ix_(j, i)]"]
    rule = p["mask_rule"]
    thr = c.num(p["mask_threshold"])
    keep = {"ge": f"mask >= {thr}", "lt": f"mask < {thr}",
            "eq": f"np.isclose(mask, {thr}, rtol=1e-6, atol=0.0)",
            "valid": "np.isfinite(mask)"}.get(rule, f"mask >= {thr}")
    L.append(f"    keep = {keep}")
    for t in c.targets:
        L.append(f"    {t} = np.where(keep, {t}, np.nan)")
    return L


register(Step(
    key="mask_variable", title="Mask by another variable", card="mask", stage="mask",
    order=30,
    defaults={
        "mask_var": "",
        "mask_file": "",        # "" = this file
        "mask_time": 0,         # the mask's own timestep (when not synced)
        "mask_sync": True,      # the mask takes the layer's timestep (same-length time axis)
        "mask_rule": "ge",      # ge: keep where mask >= threshold | lt: < | eq: = | valid: present
        "mask_threshold": 0.5,
    },
    description="Keep the data where another variable (a land fraction, a sea-ice cover, "
                "a basin mask…), from this file or another, meets a rule.",
    active=_var_active, apply=_var_apply, code=_var_code))


# -- by another layer's filter ----------------------------------------------------------
def _layer_active(p: Dict[str, Any]) -> bool:
    return bool(p.get("mask_layer"))


def _layer_apply(s: Slice, p: Dict[str, Any]) -> None:
    if not s.spatial:
        return
    if s.layer_keep is None:
        s.note("the other layer's filter couldn't be worked out")
    elif np.shape(s.layer_keep) != s.z.shape:
        s.note(f"the other layer is on a different grid {np.shape(s.layer_keep)} from the "
               f"data {s.z.shape}")
    else:
        s.hide_unless(np.asarray(s.layer_keep, dtype=bool))


def _layer_code(c: CodeContext, p: Dict[str, Any]) -> List[str]:
    return ["    # Filter from another layer: as that layer's masks keep (worked out in "
            "Plot Studio;",
            "    # not written here: copy that layer's mask lines to use it in this script)"]


register(Step(
    key="mask_layer", title="Filter from a layer", card="mask", stage="mask", order=40,
    defaults={
        # The uid of the layer whose masks (its filter) apply here too; "" none.
        "mask_layer": "",
    },
    description="Keep the data where another layer's masks keep theirs: its value range, "
                "mask variable and region, on its data at its own time step.",
    active=_layer_active, apply=_layer_apply, code=_layer_code))
