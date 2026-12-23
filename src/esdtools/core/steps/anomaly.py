"""
anomaly.py

Step: remove a mean. The zonal mean (along each latitude circle), the
meridional mean (along each meridian), the area-weighted global mean, or the
time mean at each point. Runs after the masks, so the means are over what
is left. How the means and area weights are worked out is in preprocess.py.
"""
from __future__ import annotations

import os

from typing import Any, Dict, List

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py)

from esdtools.core.steps import CodeContext, Slice, Step, register

ANOMALIES = {
    "none": "No anomaly",
    "zonal": "Remove the zonal mean",
    "meridional": "Remove the meridional mean",
    "global": "Remove the global mean (area-weighted)",
    "time": "Remove the time mean",
    "monthly": "Remove the monthly climatology",
    "seasonal": "Remove the seasonal climatology",
    "field": "Subtract a field",
}
ANOMALY_TAGS = {"zonal": "zonal anomaly", "meridional": "meridional anomaly",
                "global": "global-mean anomaly", "time": "anomaly from the time mean",
                "monthly": "anomaly from the monthly climatology",
                "seasonal": "anomaly from the seasonal climatology",
                "field": "difference from the reference field"}
SPATIAL = ("zonal", "meridional", "global")


def _same_units(a: str, b: str, hint: str = "") -> bool:
    """Whether two units labels are the same units (K and kelvin, degC and °C)."""
    from esdtools.core import units as U
    if a.strip().lower() == b.strip().lower():
        return True
    ka, kb = U.recognise(a, hint), U.recognise(b, hint)
    return ka is not None and ka == kb


def active(p: Dict[str, Any]) -> bool:
    return p.get("anomaly", "none") != "none"


def apply(s: Slice, p: Dict[str, Any]) -> None:
    from esdtools.core import preprocess as P
    anomaly = p["anomaly"]
    if not s.spatial and anomaly in SPATIAL:
        s.note(f"the {anomaly} anomaly works on maps only")
        return
    if anomaly == "zonal":
        s.z = s.z - P.zonal_mean(s.z, s.lon, s.lat)
    elif anomaly == "meridional":
        s.z = s.z - P.meridional_mean(s.z, s.lon, s.lat)
    elif anomaly == "global":
        s.z = s.z - P.global_mean(s.z, s.lon, s.lat, s.area)
    elif anomaly in ("time", "monthly", "seasonal"):
        # The monthly climatology comes in the same place: this step's month's mean.
        if s.time_mean is None:
            s.note("the time mean isn't available" if anomaly == "time" else
                   "the monthly climatology isn't available (it needs a time axis of dates)")
            return
        s.z = s.z - (P.like(s.time_mean, s.z) * s.scale + s.offset)
        if anomaly in ("monthly", "seasonal") and p.get("time_mean", "none") != "none":
            from esdtools.core import slicing
            s.done.append(f"minus the {slicing.month_set_name(slicing.anomaly_months(p))}"
                          " climatology")
            if s.keep is not None:
                s.z = np.where(s.keep, s.z, np.nan)
            return
    elif anomaly == "field":
        if s.reference is None:
            s.note("the field to subtract isn't available")
            return
        ref = P.like(s.reference, s.z)
        if ref.shape != np.shape(s.z):
            s.note(f"the field to subtract is {ref.shape}, the data {np.shape(s.z)}")
            return
        if s.reference_units is None:
            # As read: in the file's units, so it takes this layer's units step too.
            s.z = s.z - (ref * s.scale + s.offset)
        else:
            # Through its own steps already (core/reference.py): subtracted as it is.
            s.z = s.z - ref
            mine, theirs = (s.label or "").strip(), (s.reference_units or "").strip()
            if mine and theirs and not _same_units(mine, theirs, s.quantity_hint):
                s.note(f"the field subtracted is in {theirs}, the data in {mine}")
    else:
        return
    s.done.append(ANOMALY_TAGS[anomaly])
    if s.keep is not None:
        s.z = np.where(s.keep, s.z, np.nan)        # a mean never fills a masked point


def _lines(c: CodeContext, p: Dict[str, Any], target: str, offset: float) -> List[str]:
    from esdtools.export import time_code as TC
    a = p["anomaly"]
    var, name = c.var, c.spec.variable
    L: List[str] = []
    regular = var.grid == "regular"
    if a == "zonal":
        if regular:
            L.append(f"    {target} = {target} - np.nanmean({target}, axis=1, keepdims=True)"
                     "   # zonal anomaly")
        else:
            c.needs.add("banded")
            L.append(f"    {target} = {target} - banded_mean({target}, "
                     f"np.broadcast_to(lat, {target}.shape), 1.0)   # zonal anomaly")
    elif a == "meridional":
        if regular:
            L += [f"    w = np.cos(np.deg2rad(lat))[:, None] * np.isfinite({target})",
                  f"    {target} = {target} - np.nansum(np.nan_to_num({target}) * w, axis=0, "
                  "keepdims=True) / w.sum(axis=0, keepdims=True)   # meridional anomaly"]
        else:
            c.needs.add("banded")
            L.append(f"    {target} = {target} - banded_mean({target}, (np.broadcast_to(lon, "
                     f"{target}.shape) + 180.0) % 360.0 - 180.0, 1.0)   # meridional anomaly")
    elif a == "global":
        c.needs.add("area")
        L += [f"    w = area_weights({target}.shape, lon, lat)",
              f"    ok = np.isfinite({target}) & (w > 0)",
              f"    {target} = {target} - (({target}[ok] * w[ok]).sum() / w[ok].sum())"
              "   # global-mean anomaly (area-weighted)"]
    elif a == "field":
        ref_file = os.path.basename(str(p.get('ref_file') or '')) or 'the same file'
        words = " ".join(f"Minus {p.get('ref_var') or name} from {ref_file}".split())
        L.append(f"    # {words} (Pre-process > Anomaly > Field): not written into scripts yet")
    elif a in ("monthly", "seasonal") and var.time_dim:
        from esdtools.core import slicing
        clim = p.get("time_mean", "none") != "none"
        try:
            info = c.store.open(c.spec.path)
            idx, words = slicing.time_steps(
                c.spec, var, info, slicing.clim_settings(p) if clim else dict(p, time_mean="month_anomaly"))
        except Exception:                     # noqa: BLE001 - no dates: said in the script
            idx, words = [], ""
        if idx:
            tm = "mclim"
            what = ("climatology" if clim else
                    "seasonal climatology" if a == "seasonal" else "monthly climatology")
            L.append(f"    # Anomaly from the {what}"
                     f": the mean of {words}")
            if not clim:
                by = f"'{var.time_dim}.{'season' if a == 'seasonal' else 'month'}'"
                L += ["    # (for every step at once: clim = da.groupby(" + by + ").mean(),",
                      "    #  then da.groupby(" + by + ") - clim)"]
            pick = _pick(var, info, idx, p)
            L += pick.setup("base")
            L.append(f"    mean = ds[{name!r}]{TC.isel_code(c.sel_nt)}{pick.select('base')}")
            L.append(f"    mean = {pick.mean('mean')}")
            if var.grid == "unstructured":
                L.append(f"    {tm} = np.asarray(mean.values, dtype=float).ravel()")
            else:
                L.append(f"    {tm} = np.asarray(mean.transpose({var.y_dim!r}, {var.x_dim!r})"
                         ".values, dtype=float)")
            L.append(f"    {target} = {target} - ({c.affine(tm, c.scale, offset)})")
        else:
            L.append("    # The anomaly from the monthly climatology needs a time axis of dates")
    elif a == "time" and var.time_dim:
        tm = "tmean"
        from esdtools.core import slicing
        n = var.size_of(var.time_dim)
        a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
        try:
            info = c.store.open(c.spec.path)
        except Exception:                     # noqa: BLE001 - equal weights then
            info = None
        pick = _pick(var, info, list(range(a, b + 1)), p)
        if (a, b) == (0, n - 1):
            L.append(f"    # Anomaly from the mean over every timestep ({var.time_dim})")
        else:
            L.append(f"    # Anomaly from the mean over steps {a + 1}-{b + 1} ({var.time_dim}, "
                     "the base period)")
        L += pick.setup("base")
        L.append(f"    mean = ds[{name!r}]{TC.isel_code(c.sel_nt)}{pick.select('base')}")
        L.append(f"    mean = {pick.mean('mean')}")
        if var.grid == "unstructured":
            L.append(f"    {tm} = np.asarray(mean.values, dtype=float).ravel()")
        else:
            L.append(f"    {tm} = np.asarray(mean.transpose({var.y_dim!r}, {var.x_dim!r}).values, "
                     "dtype=float)")
        L.append(f"    {target} = {target} - ({c.affine(tm, c.scale, offset)})")
    return L


def _pick(var, info, idx, p: Dict[str, Any]):
    """The climatology's steps `idx` as an exported script picks them
    (export/time_code.py: in xarray's words, such as times.dt.month == 1),
    weighed as Anomaly > Weights says."""
    from esdtools.core import slicing
    from esdtools.export import time_code as TC
    w = None
    if (p.get("anom_weights") or "length") == "length" and info is not None and idx:
        try:
            w, _how = slicing.time_weights(info, var, list(idx), "length")
        except Exception:                     # noqa: BLE001 - equal weights then
            w = None
    if info is None:
        return TC.TimePick(var.time_dim, sorted(int(i) for i in idx),
                           whole="every" if len(idx) == var.size_of(var.time_dim) else "slice")
    return TC.time_pick(info, var, idx, w)


def code(c: CodeContext, p: Dict[str, Any]) -> List[str]:
    if not c.vector:
        return _lines(c, p, "z", c.offset)
    if p["anomaly"] in SPATIAL:            # a vector: the spatial means only, no offset
        return [line for t in c.targets for line in _lines(c, p, t, 0.0)]
    return []


register(Step(
    key="anomaly", title="Anomaly", card="anomaly", stage="anomaly", order=10,
    defaults={"anomaly": "none",   # none | zonal | meridional | global | time | monthly |
              #                    seasonal | field
              # The monthly climatology: its base period (steps, both included; -1
              # the last) and the months whose steps the time bar shows.
              "anom_start": 0, "anom_stop": -1, "anom_months": list(range(1, 13)),
              # The time mean's anomaly: each step weighed by its length, or equally.
              "anom_weights": "length",
              # Significance of an anomaly in time (core/significance.py):
              # off | 90 | 95 | 99 (%), and the false discovery rate held
              # instead of each point tested alone.
              "sig_level": "off", "sig_fdr": False,
              # A field: the file ("" the layer's), variable ("" the layer's), and
              # how its step is matched to the layer's (core/reference.MATCHES).
              "ref_file": "", "ref_var": "", "ref_match": "auto",
              # The field's own Pre-process steps (units, masks, averages ...: a
              # layer's processing, without an anomaly of its own; core/reference.py).
              "ref_processing": {}},
    description="Remove a mean: the zonal mean (around each latitude circle), the "
                "meridional mean (along each meridian), the area-weighted global mean, "
                "the time mean at each point, the monthly climatology (each step minus "
                "the mean of its month over the years: January minus the January mean; "
                "with a time mean on Averages, the mean minus the climatology of the chosen "
                "months, e.g. DJF minus the JJA climatology), the seasonal climatology "
                "(each step minus the mean of its season, DJF, MAM, JJA or SON, over the "
                "years), or a field from a file (a climatology, another run), which can have "
                "Pre-process steps of its own (its units, a time mean ...).",
    active=active, apply=apply, code=code))
