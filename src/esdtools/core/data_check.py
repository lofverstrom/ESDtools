"""
data_check.py

A check of a variable when it is picked on Load Data: the things that most
often make a map look wrong, each said in a sentence, with a one-click fix
through Pre-process where there is one. No Qt.

    check(info, var, layer) -> [Finding]    (cached: a variable is checked once)
    apply_fix(processing, finding) -> dict  the layer's processing with the fix
    fixed(processing, finding) -> bool      the fix is in already

What is checked:

* fill values left in the data: a value that isn't marked as missing
  (_FillValue / missing_value) but looks like a stand-in for it: a huge one
  (1e20, 9.97e36) or a round one (-999, -9999, 32767 ...) at the very end of
  the range, well apart from the rest. Fix: Mask › Hide values equal to it.
* values outside what is physically sensible for what the units say
  (a temperature below 150 K, negative rain, relative humidity over 105 %),
  or values that look like other units (temperatures around 15 with units of
  K: degrees Celsius). Fix: Mask › below/above, or Units › the data is in …
* time: steps that repeat, go backwards, or are missing (a month left out);
  monthly means stamped at the start of the next month (from 1 February to 1
  January, without time bounds). Fix for the last: Calendar › −15 days.
* calendars: dates that couldn't be read (a noleap or 360_day calendar
  without cftime installed).
* latitude and longitude in radians without saying so (no units, values
  within ±π). Fix: Coordinates › in radians.
* the file's description (CF conventions, the "Dataset doctor"): a variable
  without units; latitude or longitude without units (read as degrees);
  longitudes that jump about (not in order); latitudes from north to south
  (notes); values still packed (a scale_factor or add_offset left in the
  attributes, so not unpacked when read). Fix: Units › Scale and offset;
* calendars with every year a leap year, or the Julian one (all_leap,
  julian: notes; noleap, the usual climate models', says nothing), and monthly steps all stamped on the 1st with
  no time bounds (a note: each taken as the month that starts there).

fixes(findings) is those with a one-click fix (Load Data's Fix all).

The data are sampled, not read whole: SAMPLE_STEPS steps evenly through the
record, the first and last among them (at the layer's level), each thinned
to at most SAMPLE_POINTS, so a check takes a moment even on a big file (and
a value wrong at one step only can be missed). The fill-value stand-ins are the usual ones
(CF conventions, "Missing data" section 2.5.1:
https://cfconventions.org/cf-conventions/cf-conventions.html#missing-data;
netCDF's default fill values, nc_put_att / NC_FILL_FLOAT:
https://docs.unidata.ucar.edu/netcdf-c/current/file_format_specifications.html).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.core import data_model as dm

#: Steps sampled (evenly through the record, the first and last among them).
SAMPLE_STEPS = 8
#: Points read from each sampled step, at most.
SAMPLE_POINTS = 200_000
#: Values at least this big are fill values whatever else they are (1e20, 9.97e36).
HUGE = 1e15
#: Round numbers files use for "no value".
SENTINELS = (-999.0, -999.9, -999.99, -9999.0, -99999.0, -99.0, -99.9, -99.99, 999.0,
             9999.0, 99999.0, 32767.0, -32767.0, -32768.0, 65535.0, -1e10, 1e10)
#: A sentinel must be at least this share of the points sampled.
SENTINEL_SHARE = 1e-4

#: Sensible ranges by quantity, in the units the key names (lo, hi).
RANGES: Dict[str, Tuple[float, float]] = {
    "K": (150.0, 350.0), "degC": (-100.0, 70.0), "degF": (-150.0, 160.0),
    "m/s": (-150.0, 150.0), "hPa": (1.0, 1100.0), "Pa": (100.0, 110000.0),
}
#: Words for a fix's place on the Pre-process page.
WHERE = {"mask": "Pre-process › Mask", "units": "Pre-process › Units",
         "calendar": "Pre-process › Calendar", "coords": "Pre-process › Coordinates"}

_CACHE: Dict[tuple, List["Finding"]] = {}
_CACHE_KEEP = 64


@dataclass
class Finding:
    key: str                     # "fill", "range", "units", "time_repeat", ...
    text: str                    # what was found, in a sentence (plain text)
    severity: str = "warning"    # "warning" or "note"
    #: The fix: Pre-process settings to set ({} = none); "mask_equal" values
    #: are added to those already there.
    fix: Dict[str, Any] = field(default_factory=dict)
    fix_label: str = ""          # "Hide −999"
    where: str = ""              # a WHERE key: the Pre-process card
    hint: str = ""               # what to do when there's no fix here


# ---------------------------------------------------------------------------
# Fixes
# ---------------------------------------------------------------------------
_MASK_KEYS = ("mask_below", "mask_above", "mask_equal")


def _converted(processing: Dict[str, Any], f: Finding, var: Optional[dm.VarInfo]
               ) -> Dict[str, Any]:
    """The fix with its mask values in the units the masks see (after
    Pre-process › Units: a cutoff found in K is moved to °C there)."""
    fix = dict(f.fix)
    if var is None or not any(k in fix for k in _MASK_KEYS):
        return fix
    try:
        from esdtools.core import preprocess as P
        from esdtools.core import units as U
        hint = "precipitation" if U.looks_like_precipitation(
            var.name, var.long_name, var.standard_name) else ""
        scale, offset, _label, _problem = P.unit_map(var.units, P.settings(processing), hint)
    except Exception:                          # noqa: BLE001 - as found
        return fix
    if (scale, offset) == (1.0, 0.0):
        return fix
    for k in ("mask_below", "mask_above"):
        if k in fix:
            fix[k] = float(fix[k]) * scale + offset
    if "mask_equal" in fix:
        fix["mask_equal"] = [float(v) * scale + offset for v in fix["mask_equal"]]
    return fix


def apply_fix(processing: Optional[Dict[str, Any]], f: Finding,
              var: Optional[dm.VarInfo] = None) -> Dict[str, Any]:
    """The layer's processing with the finding's fix put in (mask values in
    the units the masks see, when `var` is given)."""
    out = dict(processing or {})
    for k, v in _converted(out, f, var).items():
        if k == "mask_equal":
            have = list(out.get("mask_equal") or [])
            for x in v:
                if not any(_same(x, y) for y in have):
                    have.append(x)
            out["mask_equal"] = have
        else:
            out[k] = v
            if k in ("mask_below", "mask_above"):
                out["mask_between"] = False    # the range is kept, the rest hidden
    return out


def fixed(processing: Optional[Dict[str, Any]], f: Finding,
          var: Optional[dm.VarInfo] = None) -> bool:
    """Whether the finding's fix (or a stronger one) is in the settings already."""
    if not f.fix:
        return False
    p = processing or {}
    if p.get("mask_between") and ("mask_below" in f.fix or "mask_above" in f.fix):
        return False                           # a range hidden, not kept
    for k, v in _converted(p, f, var).items():
        have = p.get(k)
        if k == "mask_equal":
            if not all(any(_same(x, y) for y in (have or [])) for x in v):
                return False
        elif k == "mask_below":
            if have is None or float(have) < float(v) - 1e-9 * max(1.0, abs(float(v))):
                return False
        elif k == "mask_above":
            if have is None or float(have) > float(v) + 1e-9 * max(1.0, abs(float(v))):
                return False
        elif have != v:
            return False
    return True


def _same(a, b) -> bool:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=0.0)


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------
def check(info: dm.DatasetInfo, var: dm.VarInfo, layer: Optional[dm.LayerSpec] = None
          ) -> List[Finding]:
    """What looks wrong with `var` (as `layer` picks its level), cached."""
    level = getattr(layer, "level_index", None)
    key = (getattr(info, "path", ""), id(info.dataset), var.name, level)
    if key in _CACHE:
        return _CACHE[key]
    out: List[Finding] = []
    for part in (_check_values, _check_time, _check_calendar, _check_coords,
                 _check_description, _check_packed, _check_bounds):
        try:
            out += part(info, var, layer)
        except Exception:                      # noqa: BLE001 - a check never stops a file
            continue
    if len(_CACHE) >= _CACHE_KEEP:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def fixes(findings: List[Finding]) -> List[Finding]:
    """The findings with a one-click fix (Fix all), one per kind of setting
    (two fixes setting one thing: the first)."""
    out, seen = [], set()
    for f in findings or ():
        if not f.fix:
            continue
        keys = tuple(sorted(k for k in f.fix if k != "mask_equal"))
        if keys and keys in seen:
            continue
        seen.add(keys)
        out.append(f)
    return out


def forget(path: str = "") -> None:
    """Check again (the file changed, or every file when `path` is "")."""
    for key in [k for k in _CACHE if not path or k[0] == path]:
        _CACHE.pop(key, None)


def _sample(info, var, layer) -> np.ndarray:
    """The values of a few steps (first, middle, last), thinned, as floats."""
    ds = info.dataset
    da = ds[var.name]
    sel: Dict[str, Any] = {}
    if var.level_dim:
        li = getattr(layer, "level_index", None)
        sel[var.level_dim] = int(li) if li is not None else 0
    for dim in getattr(var, "extra_dims", ()) or ():
        sel[dim] = 0
    n = var.size_of(var.time_dim) if var.time_dim else 0
    steps = sorted({int(round(i)) for i in np.linspace(0, n - 1, min(n, SAMPLE_STEPS))}) \
        if n else [None]
    pieces = []
    for t in steps:
        s = dict(sel)
        if t is not None:
            s[var.time_dim] = int(t)
        sub = da.isel(s) if s else da
        vals = np.asarray(getattr(sub, "values", sub))
        flat = vals.ravel()
        if flat.size > SAMPLE_POINTS:
            flat = flat[:: int(math.ceil(flat.size / SAMPLE_POINTS))]
        pieces.append(np.ma.filled(np.ma.asarray(flat, dtype=float), np.nan))
    return np.concatenate(pieces) if pieces else np.array([])


def _quantity(var: dm.VarInfo) -> Tuple[str, str]:
    """(units key as core/units.py has it, quantity) of the variable, or ("", "")."""
    from esdtools.core import units as U
    hint = "precipitation" if U.looks_like_precipitation(
        var.name, var.long_name, var.standard_name) else ""
    key = U.recognise(var.units or "", hint) or ""
    unit = U.UNITS.get(key)
    q = unit.quantity if unit is not None else ""
    if hint and q in ("", "precipitation", "velocity"):
        q = "precipitation"
    name = f"{var.name} {var.long_name} {var.standard_name}".lower()
    if ("relative_humidity" in name or "relative humidity" in name
            or var.name.lower() in ("hur", "hurs", "rh", "rhum")):
        q = "relative humidity"
    return key, q


def _is_anomaly(var: dm.VarInfo) -> bool:
    text = f"{var.name} {var.long_name} {var.standard_name}".lower()
    return any(w in text for w in ("anom", "difference", "change", "trend", "bias",
                                   "tendency", "flux_divergence"))


def _num(v: float) -> str:
    a = abs(v)
    if a >= 1e6 or (0 < a < 1e-3):
        return f"{v:.3g}"
    return f"{v:g}" if a < 1e5 else f"{v:.0f}"


def _check_values(info, var, layer) -> List[Finding]:
    z = _sample(info, var, layer)
    z = z[np.isfinite(z)]
    if z.size < 10:
        return []
    out: List[Finding] = []
    units = f" {var.units}" if var.units else ""
    # -- fill values left in -----------------------------------------------------------
    fills: List[float] = []
    huge = z[np.abs(z) >= HUGE]
    if huge.size:
        for v in np.unique(huge)[:3]:
            fills.append(float(v))
    rest = z[np.abs(z) < HUGE]
    if rest.size >= 10:
        lo, hi = float(rest.min()), float(rest.max())
        for end in (lo, hi):
            for s in SENTINELS:
                if not math.isclose(end, s, rel_tol=1e-6, abs_tol=0.0):
                    continue
                share = float(np.isclose(rest, s, rtol=1e-6, atol=0.0).mean())
                if share < SENTINEL_SHARE:
                    continue
                others = rest[~np.isclose(rest, s, rtol=1e-6, atol=0.0)]
                if others.size < 10:
                    continue
                o_lo, o_hi = float(others.min()), float(others.max())
                span = max(o_hi - o_lo, 1e-12)
                gap = (o_lo - s) if s <= o_lo else (s - o_hi)
                if gap > 0.5 * span:            # well apart from the rest
                    fills.append(float(s))
    if fills:
        words = ", ".join(_num(v) for v in fills)
        share = float(np.isin(z, fills).mean()) * 100
        out.append(Finding(
            "fill", f"{words} looks like a fill value that isn't marked as missing "
                    f"({share:.2g} % of the points sampled): it would be drawn as data.",
            fix={"mask_equal": fills}, fix_label=f"Hide {words}", where="mask"))
        keep = ~np.isin(z, fills)
        z = z[keep]
        if z.size < 10:
            return out
    # -- the range, for what the units say -------------------------------------------------
    if _is_anomaly(var):
        return out
    key, q = _quantity(var)
    lo, hi = float(np.min(z)), float(np.max(z))
    mid = float(np.median(z))
    if q == "temperature" and key in ("K", "degC"):
        if key == "K" and -90.0 <= mid <= 60.0 and hi < 120.0:
            out.append(Finding(
                "units", f"The file says K, but the values ({_num(lo)} to {_num(hi)}) look "
                         "like °C.",
                fix={"unit_from": "degC"}, fix_label="Read as °C", where="units"))
            return out
        if key == "degC" and 150.0 <= mid <= 350.0:
            out.append(Finding(
                "units", f"The file says °C, but the values ({_num(lo)} to {_num(hi)}) look "
                         "like kelvin.",
                fix={"unit_from": "K"}, fix_label="Read as K", where="units"))
            return out
    if q == "precipitation":
        if lo < 0 and abs(lo) > 1e-3 * max(abs(hi), 1e-30):
            out.append(Finding(
                "range", f"Precipitation below zero ({_num(lo)}{units}): rounding in the "
                         "model, usually; it can show as a faint second color.",
                fix={"mask_below": 0.0}, fix_label="Hide values below 0", where="mask"))
        return out
    if q == "relative humidity":
        top = 105.0 if hi > 2.0 else 1.05     # % or a fraction
        if hi > top or lo < 0:
            fix = {}
            if hi > top:
                fix["mask_above"] = top
            if lo < 0:
                fix["mask_below"] = 0.0
            out.append(Finding(
                "range", f"Relative humidity from {_num(lo)} to {_num(hi)}{units}: "
                         f"outside 0 to {_num(top)}.",
                fix=fix, fix_label="Hide what's outside", where="mask"))
        return out
    sensible = RANGES.get(key)
    if sensible is not None:
        a, b = sensible
        if lo < a or hi > b:
            fix = {}
            label = []
            if lo < a:
                fix["mask_below"] = a
                label.append(f"below {_num(a)}")
            if hi > b:
                fix["mask_above"] = b
                label.append(f"above {_num(b)}")
            out.append(Finding(
                "range", f"Values from {_num(lo)} to {_num(hi)}{units}: outside the "
                         f"sensible {_num(a)} to {_num(b)}{units} for "
                         f"{q or 'this quantity'}.",
                fix=fix, fix_label="Hide values " + " and ".join(label), where="mask"))
    return out


# -- time -----------------------------------------------------------------------------
def _stamps(values) -> Optional[list]:
    values = np.asarray(values)
    if values.size == 0:
        return None
    if np.issubdtype(values.dtype, np.datetime64):
        import pandas as pd
        return [None if pd.isnull(v) else pd.Timestamp(v) for v in values.ravel()]
    if values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        return list(values.ravel())
    return None


def _check_time(info, var, layer) -> List[Finding]:
    tdim = var.time_dim
    if not tdim or var.size_of(tdim) < 3 or tdim not in info.dataset.variables:
        return []
    labels = [t.text for t in info.time_labels(tdim)]

    def when(i: int) -> str:
        return labels[i] if 0 <= i < len(labels) else f"step {i + 1}"
    nums = [v for v in info.time_values(tdim)]
    if any(v is None for v in nums):
        return []
    t = np.asarray(nums, float)
    d = np.diff(t)
    out: List[Finding] = []
    same = np.flatnonzero(d == 0)
    if same.size:
        i = int(same[0]) + 1
        out.append(Finding(
            "time_repeat", f"{same.size} time step{'s' if same.size > 1 else ''} repeat "
                           f"the one before (first: step {i + 1}, {when(i)}): time means "
                           "and climatologies count them twice.",
            hint="Remove the repeats from the file (e.g. with CDO or xarray) before using "
                 "it."))
    back = np.flatnonzero(d < 0)
    if back.size:
        i = int(back[0]) + 1
        out.append(Finding(
            "time_order", f"The times go backwards at step {i + 1} ({when(i)}): the steps "
                          "aren't in order.",
            hint="Sort the file by time (e.g. xarray's sortby('time')) before using it."))
    stamps = _stamps(info.dataset.variables[tdim].values)
    good = d[d > 0]
    if not good.size:
        return out
    step = float(np.median(good))
    monthly = 27 * 86400 <= step <= 32 * 86400 and stamps is not None
    if monthly:
        ym = np.array([s.year * 12 + s.month - 1 for s in stamps])
        jumps = np.diff(ym)
        gaps = np.flatnonzero(jumps > 1)
        if gaps.size:
            missing = int(np.sum(jumps[gaps] - 1))
            i = int(gaps[0])
            out.append(Finding(
                "time_gap", f"{missing} month{'s are' if missing > 1 else ' is'} missing "
                            f"(first after {when(i)}): means over time and seasons are "
                            "taken over the months there are.",
                severity="note"))
        # Monthly means stamped at the start of the next month (1 Feb ... 1 Jan).
        days = {(s.day, getattr(s, "hour", 0)) for s in stamps}
        bounds = bool(getattr(info, "time_bounds", {}).get(tdim))
        if days == {(1, 0)} and stamps[0].month == 2 and stamps[-1].month == 1 \
                and not bounds and not (layer and (layer.processing or {}).get(
                    "time_shift_days")):
            out.append(Finding(
                "time_stamp", "Every month is stamped at midnight on the 1st, from 1 "
                              f"February ({when(0)}) to 1 January: likely each month's mean "
                              "written at its end, so January shows as February.",
                fix={"time_shift_days": -15.0}, fix_label="Move dates back 15 days",
                where="calendar"))
    else:
        gaps = np.flatnonzero(good > 1.5 * step)
        if gaps.size and step > 0:
            i = int(np.flatnonzero(d > 1.5 * step)[0])
            out.append(Finding(
                "time_gap", f"{gaps.size} gap{'s' if gaps.size > 1 else ''} in the times "
                            f"(first after {when(i)}): steps are missing there.",
                severity="note"))
    return out


def _check_calendar(info, var, layer) -> List[Finding]:
    tdim = var.time_dim
    if not tdim or tdim not in info.dataset.variables:
        return []
    coord = info.dataset.variables[tdim]
    cal = str((getattr(coord, "attrs", {}) or {}).get("calendar")
              or (getattr(coord, "encoding", {}) or {}).get("calendar") or "").lower()
    if not getattr(info, "times_decoded", True):
        why = f"the {cal} calendar" if cal else "its time units"
        return [Finding(
            "calendar", f"The dates couldn't be read ({why}): steps are numbered, and "
                        "seasons, climatologies and date labels won't work.",
            hint="Install cftime (pip install cftime, or conda install cftime), then open "
                 "the file again." if cal not in ("", "standard", "gregorian",
                                                  "proleptic_gregorian") else
                 "Check the time variable's units (e.g. 'days since 1850-01-01').")]
    if cal in ("360_day",):
        return [Finding(
            "calendar", "A 360-day calendar: every month has 30 days, so there is no 31st "
                        "and February has 30 days.", severity="note")]
    if cal in ("all_leap", "366_day"):
        return [Finding(
            "calendar", "A calendar where every year is a leap year (366 days).",
            severity="note")]
    if cal == "julian":
        return [Finding(
            "calendar", "The Julian calendar: a leap year every 4 years, centuries too, so "
                        "its dates drift from the usual (Gregorian) ones by a few days.",
            severity="note")]
    return []


# -- coordinates ------------------------------------------------------------------------
def _check_coords(info, var, layer) -> List[Finding]:
    if not var.lat_name or not var.lon_name:
        return []
    ds = info.dataset
    if var.lat_name not in ds.variables or var.lon_name not in ds.variables:
        return []
    lat, lon = ds.variables[var.lat_name], ds.variables[var.lon_name]
    units = [str((getattr(c, "attrs", {}) or {}).get("units", "")).lower() for c in (lat, lon)]
    if any(u.startswith(("rad", "deg")) for u in units):
        return []                               # says what it is
    la = np.asarray(lat.values, float)
    lo = np.asarray(lon.values, float)
    if not (np.isfinite(la).any() and np.isfinite(lo).any()):
        return []
    if np.nanmax(np.abs(la)) <= math.pi / 2 + 1e-3 and np.nanmax(np.abs(lo)) <= 2 * math.pi + 1e-3 \
            and np.nanmax(lo) - np.nanmin(lo) > 1.0:
        return [Finding(
            "radians", f"{var.lat_name} and {var.lon_name} have no units and run only to "
                       f"±{np.nanmax(np.abs(la)):.2f} and {np.nanmax(lo):.2f}: radians, not "
                       "degrees, most likely (the map would be squeezed near 0°, 0°).",
            fix={"coords_radians": True}, fix_label="Read as radians", where="coords")]
    return []


# -- the file's description (CF conventions) ------------------------------------------
def _attrs(obj) -> Dict[str, Any]:
    return dict(getattr(obj, "attrs", {}) or {})


def _check_description(info, var, layer) -> List[Finding]:
    """What CF asks a file to say and this one doesn't: notes, each with
    what ESD tools does instead."""
    out: List[Finding] = []
    ds = info.dataset
    table = str(getattr(info, "path", "") or "").lower().endswith(TABLE_FILES)
    if not str(var.units or "").strip() and not _is_dimensionless(var) and not table:
        out.append(Finding(
            "no_units", f"{var.name} has no units: colorbars and conversions won't know "
                        "them.", severity="note",
            hint="Pre-process › Units › The data is in … sets them; Scale and offset can "
                 "name them (Units label)."))
    if var.lat_name in ds.variables and var.lon_name in ds.variables:
        lat, lon = ds.variables[var.lat_name], ds.variables[var.lon_name]
        missing = [n for n, c in ((var.lat_name, lat), (var.lon_name, lon))
                   if not str(_attrs(c).get("units", "")).strip()]
        la = np.asarray(lat.values, float)
        lo = np.asarray(lon.values, float)
        in_degrees = (np.isfinite(la).any() and np.nanmax(np.abs(la)) > math.pi / 2 + 1e-3)
        if missing and in_degrees:
            out.append(Finding(
                "coord_units", f"{' and '.join(missing)} {'have' if len(missing) > 1 else 'has'} "
                               "no units: taken as degrees (degrees_north, degrees_east).",
                severity="note"))
        if getattr(var, "grid", "regular") == "regular" and lo.ndim == 1 and lo.size > 3 \
                and np.isfinite(lo).all():
            # Steps taken the short way round (a jump at the date line, 180 to
            # -180 or 360 to 0, is a step on): in order if they all go one way.
            d = (np.diff(lo) + 180.0) % 360.0 - 180.0
            d = d[np.abs(d) > 1e-9]
            if d.size and np.any(d > 0) and np.any(d < 0):
                out.append(Finding(
                    "lon_order", f"{var.lon_name} isn't in order (it goes back and forth): "
                                 "the map can show stripes or gaps where it jumps.",
                    severity="note",
                    hint="Sort the file by longitude (e.g. xarray's sortby('lon')) before "
                         "using it."))
        if getattr(var, "grid", "regular") == "regular" and la.ndim == 1 and la.size > 2 \
                and np.isfinite(la).all() and np.all(np.diff(la) < 0):
            out.append(Finding(
                "lat_north_south", f"{var.lat_name} runs from north to south: drawn the "
                                   "right way up here; some other tools expect south to "
                                   "north.", severity="note"))
    return out


#: Tables (CSV, Excel ...): no place for units, so none is no news.
TABLE_FILES = (".csv", ".tsv", ".txt", ".dat", ".xlsx", ".xls")


def _is_dimensionless(var: dm.VarInfo) -> bool:
    text = f"{var.name} {var.long_name} {var.standard_name}".lower()
    return any(w in text for w in ("fraction", "mask", "flag", "index", "count", "ratio",
                                   "number of", "area_fraction", "sftlf", "sftof"))


def _check_packed(info, var, layer) -> List[Finding]:
    """Packed values not unpacked: the scale_factor or add_offset still in
    the variable's attributes (when read, they are taken out and applied)."""
    a = _attrs(info.dataset[var.name])
    if "scale_factor" not in a and "add_offset" not in a:
        return []
    try:
        scale = float(np.asarray(a.get("scale_factor", 1.0)).ravel()[0])
        offset = float(np.asarray(a.get("add_offset", 0.0)).ravel()[0])
    except (TypeError, ValueError, IndexError):
        return []
    if (scale, offset) == (1.0, 0.0):
        return []
    return [Finding(
        "packed", f"The values are packed (scale_factor {_num(scale)}, add_offset "
                  f"{_num(offset)}) and weren't unpacked: they are the stored numbers, not "
                  "the data's.",
        fix={"scale": scale, "offset": offset}, fix_label="Unpack them", where="units")]


def _check_bounds(info, var, layer) -> List[Finding]:
    """Monthly steps all stamped on the 1st, with no time bounds: which month
    each stands for is a guess (a note; stamps from 1 February to 1 January
    are _check_time's, with a fix). Mid-month stamps say it themselves."""
    tdim = var.time_dim
    if not tdim or var.size_of(tdim) < 3 or getattr(info, "time_bounds", {}).get(tdim):
        return []
    if tdim not in info.dataset.variables:
        return []
    stamps = _stamps(info.dataset.variables[tdim].values)
    nums = [v for v in info.time_values(tdim)]
    if stamps is None or any(v is None for v in nums):
        return []
    d = np.diff(np.asarray(nums, float))
    d = d[d > 0]
    if not d.size or not 27 * 86400 <= float(np.median(d)) <= 32 * 86400:
        return []
    if {s.day for s in stamps} != {1}:
        return []
    if stamps[0].month == 2 and stamps[-1].month == 1:
        return []                               # (the month-end stamps: _check_time)
    return [Finding(
        "time_bounds", "Every month is stamped on the 1st and there are no time bounds: "
                       "each step is taken as the month that starts there.",
        severity="note",
        hint="If each is the month before (a mean written at its end), Pre-process › "
             "Calendar › −15 days moves them.")]
