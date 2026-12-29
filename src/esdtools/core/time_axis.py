"""
time_axis.py

Time and level coordinates as readable labels; time bounds (the midpoints
of each step's bounds, climatology bounds) and moving a time axis.

Part of what was core/data_model.py, which still offers every name here.
No Qt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from esdtools.core import lazy

from esdtools.core.variables import (
    _attr,
)

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")


# ---------------------------------------------------------------------------
# Time and level labels
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TimeLabel:
    text: str                 # "1995-06-15" or "1995-06-15 06:00"
    day_of_year: Optional[int] = None


def _date_parts(value):
    """(year, month, day, hour, minute, day_of_year) from a datetime-like."""
    doy = getattr(value, "dayofyr", None)            # cftime
    if doy is None:
        # pandas Timestamp: day_of_year (dayofyear is deprecated in pandas 3).
        doy = getattr(value, "day_of_year", None)
    if doy is None:
        doy = getattr(value, "dayofyear", None)      # (older pandas, datetime-likes)
    return (value.year, value.month, value.day,
            getattr(value, "hour", 0), getattr(value, "minute", 0), doy)


def format_time_values(values, units: str = "") -> List[TimeLabel]:
    """Readable labels for a time coordinate's values.

    Handles numpy datetime64 (standard calendars), cftime objects (noleap,
    360_day and the rest, which CESM and most CMIP output use) and raw numbers
    when the times could not be decoded. Dates are formatted by hand rather
    than with strftime, whose handling of years before 1000 differs between
    pandas and cftime.
    """
    values = np.asarray(values)
    if values.size == 0:
        return []

    if np.issubdtype(values.dtype, np.datetime64):
        import pandas as pd
        stamps = [None if pd.isnull(v) else pd.Timestamp(v) for v in values]
    elif values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        stamps = list(values.ravel())
    else:
        suffix = f" {units}" if units else ""
        return [TimeLabel(f"{v:g}{suffix}" if isinstance(v, (int, float, np.number)) else str(v))
                for v in values.ravel()]

    parts = [None if s is None else _date_parts(s) for s in stamps]
    with_clock = any(p is not None and (p[3] or p[4]) for p in parts)
    labels = []
    for p in parts:
        if p is None:
            labels.append(TimeLabel("missing"))
            continue
        y, mo, d, h, mi, doy = p
        text = f"{y:04d}-{mo:02d}-{d:02d}"
        if with_clock:
            text += f" {h:02d}:{mi:02d}"
        labels.append(TimeLabel(text, int(doy) if doy is not None else None))
    return labels


def _days_from_civil(y: int, m: int, d: int) -> int:
    """Days since 1970-01-01 in the proleptic Gregorian calendar (any year;
    a day past the month's end, as in a 360-day calendar's Feb 30, rolls on)."""
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def time_numbers(values) -> List[Optional[float]]:
    """Each time as seconds since 1970-01-01, worked out from its date and
    clock (so files on different calendars compare by their dates), or the
    raw numbers when the times could not be decoded; None where missing."""
    values = np.asarray(values)
    if values.size == 0:
        return []
    if np.issubdtype(values.dtype, np.datetime64):
        import pandas as pd
        stamps = [None if pd.isnull(v) else pd.Timestamp(v) for v in values.ravel()]
    elif values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        stamps = list(values.ravel())
    else:
        out: List[Optional[float]] = []
        for v in values.ravel():
            try:
                f = float(v)
                out.append(f if np.isfinite(f) else None)
            except (TypeError, ValueError):
                out.append(None)
        return out
    out = []
    for st in stamps:
        if st is None:
            out.append(None)
            continue
        y, mo, d, h, mi, _doy = _date_parts(st)
        sec = float(getattr(st, "second", 0) or 0)
        out.append(_days_from_civil(int(y), int(mo), int(d)) * 86400.0 + h * 3600.0
                   + mi * 60.0 + sec)
    return out


def decimal_years(values) -> Optional[np.ndarray]:
    """Times as decimal years (1995.46): the year, and the share of it gone
    at that moment in the dates' own calendar (a 360-day year's day 180 is
    its middle); None when the times aren't dates. Borrowed: xarray's
    .dt.decimal_year, for numpy and cftime dates alike."""
    try:
        import xarray as xr
        arr = np.asarray(values)
        if not (np.issubdtype(arr.dtype, np.datetime64) or arr.dtype == object):
            return None
        out = xr.DataArray(arr.ravel(), dims=("time",)).dt.decimal_year.values
        return np.asarray(out, dtype=float).reshape(arr.shape)
    except Exception:                          # noqa: BLE001 - not dates
        return None


def format_level_values(values, units: str = "") -> List[str]:
    """'3.64 hPa' style labels for a level coordinate."""
    out = []
    if units == "1":                         # dimensionless: a count, no units shown
        units = ""
    for v in np.asarray(values).ravel():
        if isinstance(v, (float, np.floating)):
            text = f"{v:.4g}"
        elif isinstance(v, bytes):
            text = v.decode("utf-8", "replace").strip()
        else:
            text = str(v).strip()
        out.append(f"{text} {units}".strip())
    return out


def entry_labels(ds, dim: str) -> List[str]:
    """A label for each entry along `dim`: its coordinate's values ('500 hPa',
    'DJF'); the names a numeric coordinate's CF flag_values / flag_meanings
    give; or a text coordinate alongside it on the same dimension (a month
    number's 'month_name', say: 'Jan'). Empty labels when there is nothing."""
    n = int(ds.sizes[dim]) if dim in getattr(ds, "sizes", {}) else 0
    coord = ds.variables[dim] if dim in ds.variables else None
    labels = format_level_values(coord.values, _attr(coord, "units")) if coord is not None \
        else [""] * n
    if coord is not None:
        meanings = _attr(coord, "flag_meanings").split()
        flags = coord.attrs.get("flag_values") if hasattr(coord, "attrs") else None
        if meanings and flags is not None:
            names = dict(zip(np.asarray(flags).ravel().tolist(), meanings, strict=False))
            values = np.asarray(coord.values).ravel().tolist()
            if all(v in names for v in values):
                return [names[v].replace("_", " ") for v in values]
        if np.asarray(coord.values).dtype.kind not in "iuf":
            return labels                     # text already ("DJF")
    for name, var in ds.variables.items():
        if name == dim or tuple(str(d) for d in var.dims) != (dim,):
            continue
        values = np.asarray(var.values)
        if values.dtype.kind in "USO" and values.size == n:
            text = format_level_values(values)
            if any(text):
                return text
    return labels


# ---------------------------------------------------------------------------
# Time bounds
# ---------------------------------------------------------------------------
#: Names of time-bounds variables: time_bnds, time_bounds, time_bnd, t_bnds,
#: time_bound, bounds_time, ... (the CF "bounds" attribute is tried first).
_TIME_BOUNDS_NAME = re.compile(
    r"^(?:(?:time|t)[_\-]?(?:bnds?|bounds?)|(?:bnds?|bounds?)[_\-]?(?:time|t))$", re.I)


def looks_like_time_bounds(name: str) -> bool:
    low = name.lower()
    return bool(_TIME_BOUNDS_NAME.match(name)) or (
        "time" in low and ("bnd" in low or "bound" in low))


def find_time_bounds(ds, time_dim: str) -> Optional[str]:
    """The variable holding `time_dim`'s bounds, or None: the one the time
    variable's CF "bounds" (or "climatology") attribute names, else one
    called like time_bnds. Either way it must be 2-D: time × a few columns."""
    if not time_dim or time_dim not in ds.dims:
        return None
    n = ds.sizes[time_dim]
    names = []
    if time_dim in ds.variables:
        attrs = ds.variables[time_dim].attrs
        names += [attrs.get(k) for k in ("bounds", "climatology") if attrs.get(k)]
    names += [str(v) for v in ds.variables if looks_like_time_bounds(str(v))]
    for name in names:
        if name not in ds.variables:
            continue
        var = ds.variables[name]
        if var.ndim == 2 and time_dim in var.dims and var.sizes[time_dim] == n:
            other = [d for d in var.dims if d != time_dim][0]
            if 1 < var.sizes[other] <= 8:
                return str(name)
    return None


def _seconds(deltas) -> np.ndarray:
    """Time differences (timedelta64, Python timedeltas or plain numbers) as
    floats: seconds, or the numbers themselves."""
    arr = np.asarray(deltas)
    if arr.dtype.kind == "m":
        return arr.astype("timedelta64[s]").astype(float)
    if arr.dtype.kind in "iuf":
        return arr.astype(float)
    return np.array([d.total_seconds() for d in arr.ravel()], float).reshape(arr.shape)


def climatology_bounds(ds, time_dim: str, bounds: str) -> bool:
    """Whether `bounds` cover far more than one step each: a climatology's
    (cdo ymonmean writes each month's as the whole period averaged, 401 to
    500, say). Their middle is the middle of the period for every step, so
    the time variable's own dates are kept instead."""
    try:
        if time_dim not in ds.variables or ds.sizes[time_dim] < 2:
            return False
        b = np.asarray(ds[bounds].transpose(time_dim, ...).values)
        t = np.asarray(ds[time_dim].values)
        span = _seconds(b[:, -1] - b[:, 0])
        step = np.abs(_seconds(np.diff(t)))
        if span.size == 0 or step.size == 0 or not (np.all(np.isfinite(span))
                                                    and np.all(np.isfinite(step))):
            return False
        return bool(np.median(span) > 2.0 * np.median(step))
    except Exception:                          # noqa: BLE001 - mixed types: use the bounds
        return False


def bounds_midpoints(values: np.ndarray) -> np.ndarray:
    """The mean of each row of an (n, k) array of times: datetime64, cftime
    objects, or plain numbers."""
    b = np.asarray(values)
    if b.dtype.kind in "iuf":
        return b.astype(float).mean(axis=1)
    first = b[:, 0]
    if b.dtype.kind == "M":
        missing = np.isnat(b).any(axis=1)            # (a row with a missing bound)
        offsets = (b - first[:, None]).astype("timedelta64[ns]")
        offsets = np.where(np.isnat(offsets), np.timedelta64(0, "ns"), offsets).astype(np.int64)
        out = first + offsets.mean(axis=1).round().astype("timedelta64[ns]")
        out[missing] = np.datetime64("NaT", "ns")   # (with its unit: NumPy 2.5 warns otherwise)
        return out
    # cftime (or Python datetimes): differences are timedeltas.
    out = []
    for row in b:
        deltas = [t - row[0] for t in row]
        mean = deltas[0]
        for d in deltas[1:]:
            mean = mean + d
        out.append(row[0] + mean / len(deltas))
    return np.array(out, dtype=object)


def decode_like(numbers: np.ndarray, bvar, tvar) -> np.ndarray:
    """Numbers of time (e.g. days since 1850-01-01) as dates, in the units and
    calendar of the bounds or, failing that, of the time variable."""
    enc = getattr(tvar, "encoding", {}) or {}
    units = bvar.attrs.get("units") or enc.get("units") or tvar.attrs.get("units")
    calendar = bvar.attrs.get("calendar") or enc.get("calendar") \
        or tvar.attrs.get("calendar") or "standard"
    if not units or "since" not in str(units):
        raise ValueError(f"{getattr(bvar, 'name', 'the bounds')} has no time units to decode")
    use_cftime = tvar.dtype.kind == "O"
    try:
        from xarray.coding.times import decode_cf_datetime
        return np.asarray(decode_cf_datetime(numbers, units, calendar, use_cftime=use_cftime))
    except Exception:                          # noqa: BLE001 - older xarray: cftime itself
        import cftime
        dates = cftime.num2date(numbers, units, calendar,
                                only_use_cftime_datetimes=use_cftime)
        return np.asarray(dates)

def shift_times(values, days: float, units: str = ""):
    """`values` (a time coordinate's values) moved by `days`: dates (numpy
    datetime64 or cftime, any calendar) by that many days; numbers not decoded
    by `days` in their own units ("days since", "hours since", ...)."""
    import datetime
    values = np.asarray(values)
    if values.size == 0 or not days:
        return values
    if np.issubdtype(values.dtype, np.datetime64):
        return values + np.timedelta64(int(round(days * 86400)), "s")
    if values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        delta = datetime.timedelta(days=float(days))
        return np.array([v + delta if v is not None else v for v in values.ravel()],
                        dtype=object).reshape(values.shape)
    if values.dtype.kind in "iuf":
        word = (units or "days").strip().lower().split(" ")[0]
        per_day = {"seconds": 86400.0, "second": 86400.0, "s": 86400.0,
                   "minutes": 1440.0, "minute": 1440.0, "hours": 24.0, "hour": 24.0,
                   "h": 24.0, "days": 1.0, "day": 1.0, "d": 1.0}.get(word)
        if per_day is None:
            raise ValueError(f"times in “{units}” can't be moved by days")
        return values.astype(float) + days * per_day
    raise ValueError("the times aren't dates or numbers")


def shift_time_axis(ds, time_dim: str, days: float):
    """`ds` with `time_dim`'s coordinate moved by `days` (see shift_times)."""
    if time_dim not in ds.variables:
        return ds
    coord = ds[time_dim]
    attrs = dict(coord.attrs)
    moved = shift_times(coord.values, days, str(attrs.get("units", "")))
    note = f"Moved by {days:+g} days in Plot Studio."
    attrs["comment"] = (str(attrs.get("comment", "")) + " " + note).strip()
    return ds.assign_coords({time_dim: (time_dim, moved, attrs)})


#: A time number (days, hours ... since a date) beyond this is a fill value,
#: not a time (1e12 days is far beyond any calendar xarray can decode).
MAX_TIME_NUMBER = 1e12


def time_axis_from_bounds(ds, time_dim: str, bounds: str):
    """`ds` with `time_dim`'s coordinate set to the middle of its bounds."""
    bvar = ds[bounds].transpose(time_dim, ...)
    mid = bounds_midpoints(bvar.values)
    tvar = ds[time_dim] if time_dim in ds.variables else None
    if mid.dtype.kind in "iuf" and tvar is not None and tvar.dtype.kind in "MO":
        # The time variable was decoded to dates but its bounds weren't (a
        # bounds variable without its own units, found by its name): decode
        # the midpoints with the time variable's units and calendar. Rows
        # whose bounds are missing (a fill value such as 9.97e36, or NaN: as
        # in NOAA's ERSST v5 over THREDDS) keep the time variable's own date
        # instead of failing the whole axis ("outside range of 64 bit
        # signed integers").
        mid = np.asarray(mid, dtype=float)
        ok = np.isfinite(mid) & (np.abs(mid) < MAX_TIME_NUMBER)
        if ok.all():
            mid = decode_like(mid, bvar, tvar)
        else:
            dates = np.array(tvar.values, copy=True)
            if ok.any():
                dates[ok] = decode_like(mid[ok], bvar, tvar)
            mid = dates
    if getattr(mid, "dtype", None) is not None and mid.dtype.kind == "M" \
            and tvar is not None and tvar.dtype.kind == "M" and np.isnat(mid).any():
        mid = np.where(np.isnat(mid), tvar.values, mid)  # (a missing bound: its own date)
    attrs = dict(ds[time_dim].attrs) if time_dim in ds.variables else {}
    attrs["comment"] = (attrs.get("comment", "") + f" Mean of {bounds} for each step.").strip()
    return ds.assign_coords({time_dim: (time_dim, mid, attrs)})
