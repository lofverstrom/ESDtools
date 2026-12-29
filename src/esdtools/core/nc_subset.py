"""
nc_subset.py

Data Studio's Subset and Join pages without Qt: a smaller file cut from a
netCDF file, the record at a point or a region's area mean as a table, and
several files joined along time into one. New files only: the originals are
never written.

    Subset
    plan = Plan(variables, box, time_from, time_to, every, level_from, level_to)
    cut(ds, plan) -> (ds, [notes])           lazily: nothing read yet
    sizes(ds, plan) -> (bytes now, bytes after)
    save(ds, plan, path, compress=True, source="") -> what was written
    time_labels(ds) -> [str]                 each step's date, for the From / To lists
    region_cells(ds, var, box) -> int        how many grid cells the box holds

    Tables
    point_table(ds, var, lat, lon) -> (DataFrame, where)   the nearest cell's record
    region_table(ds, var, box) -> (DataFrame, words)       the area mean, step by step

    Join
    inspect(paths) -> [Part]                 each file: its steps, first and last time
    check(parts) -> Joined                   what goes together, repeats, gaps, problems
    join(parts, path, compress=True) -> Joined   writes the joined file

A box is (lon0, lon1, lat0, lat1), longitudes going east from lon0 to lon1
(across the date line too), as the rest of the app has them (core/regions.py).
On a regular grid the box's rows and columns are kept, in order going east
from lon0 (so a box across the date line stays in one piece); on a
curvilinear grid the smallest block of the grid's own rows and columns that
holds every cell inside; on an unstructured mesh, the cells inside. Area
means weigh each cell by its area: its latitude band's area times its
longitude width on a regular grid (core/preprocess.lat_weights, widths), the file's cell areas or
those worked out from the grid otherwise (core/slicing.find_area,
preprocess.curvilinear_areas).

No Qt in here.
"""
from __future__ import annotations

import datetime as _dt
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import geo

from esdtools.core import preprocess as P

Box = Tuple[float, float, float, float]
#: Joined in memory (no dask): at most this much data, so a join can't fill
#: the computer's memory. With dask installed, files are joined lazily.
JOIN_MEMORY_MAX = 2 * 1024 ** 3
#: Names a latitude / longitude coordinate goes by.
LAT_NAMES = ("lat", "latitude", "nav_lat", "TLAT", "ULAT", "lat_rho", "yh", "y")
LON_NAMES = ("lon", "longitude", "nav_lon", "TLONG", "ULONG", "lon_rho", "xh", "x")


# ---------------------------------------------------------------------------
# Opening
# ---------------------------------------------------------------------------
def has_dask() -> bool:
    try:
        import dask  # noqa: F401
        return True
    except ImportError:
        return False


def open_file(path: str):
    """A netCDF file, read lazily, its times as dates (cftime for calendars
    numpy can't hold)."""
    import xarray as xr
    kw = {"chunks": {}} if has_dask() else {}
    try:
        return xr.open_dataset(path, use_cftime=None, **kw)
    except (ValueError, TypeError):
        return xr.open_dataset(path, decode_times=False, **kw)


def ident(path: str) -> str:
    return os.path.basename(path) or "a file"


# ---------------------------------------------------------------------------
# What a file has
# ---------------------------------------------------------------------------
def time_dim(ds) -> Optional[str]:
    """The time dimension: one named time, or one whose values are dates."""
    for name in ds.dims:
        if str(name).lower() in ("time", "t", "times", "date"):
            return str(name)
    for name in ds.dims:
        if name in ds.variables:
            v = ds[name]
            if np.issubdtype(v.dtype, np.datetime64) or v.dtype == object:
                return str(name)
            if "since" in str(v.attrs.get("units", "")):
                return str(name)
    return None


def level_dim(ds) -> Optional[str]:
    for name in ds.dims:
        low = str(name).lower()
        if low in ("lev", "level", "plev", "depth", "z", "height", "z_t", "olevel",
                   "deptht", "isobaric", "pressure") or low.startswith(("lev", "plev")):
            if name in ds.variables and ds[name].ndim == 1:
                return str(name)
    return None


def latlon(ds) -> Tuple[Optional[str], Optional[str]]:
    """The names of the latitude and longitude coordinates, or (None, None)."""
    def find(names, std, units):
        for v in ds.variables:
            a = ds[v].attrs
            if a.get("standard_name") == std or str(a.get("units", "")).lower() in units:
                return str(v)
        for n in names:
            if n in ds.variables:
                return n
        return None
    lat = find(LAT_NAMES, "latitude", ("degrees_north", "degree_north", "degreen",
                                        "degrees_n", "degree_n"))
    lon = find(LON_NAMES, "longitude", ("degrees_east", "degree_east", "degreee",
                                         "degrees_e", "degree_e"))
    return lat, lon


def grid_kind(ds) -> str:
    """"regular" (1-D lat and lon on their own dimensions), "curvilinear"
    (2-D), "unstructured" (1-D on one shared dimension), or "" (no lat/lon)."""
    lat, lon = latlon(ds)
    if lat is None or lon is None:
        return ""
    la, lo = ds[lat], ds[lon]
    if la.ndim == 1 and lo.ndim == 1:
        return "unstructured" if la.dims == lo.dims else "regular"
    if la.ndim == 2:
        return "curvilinear"
    return ""


def data_vars(ds) -> List[str]:
    """The variables worth keeping or dropping (not bounds or grid helpers)."""
    out = []
    for v in ds.data_vars:
        name = str(v)
        if name.endswith(("_bnds", "_bounds", "_bnd")) or ds[v].ndim == 0:
            continue
        out.append(name)
    return out


def _when(t) -> str:
    """A step's date, as a person reads it: 2023-07-01, or 2023-07-01 06:00."""
    if isinstance(t, (np.datetime64,)):
        text = str(np.datetime_as_string(t, unit="m"))
    elif hasattr(t, "isoformat"):
        text = t.isoformat()
    else:
        return f"{float(t):g}"
    day, _sep, clock = text.partition("T")
    clock = clock[:5]
    return day if clock in ("", "00:00") else f"{day} {clock}"


def time_labels(ds) -> List[str]:
    t = time_dim(ds)
    if t is None or t not in ds.variables:
        return []
    return [_when(v) for v in ds[t].values]


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------
@dataclass
class Plan:
    variables: List[str] = field(default_factory=list)     # [] for every one
    box: Optional[Box] = None
    time_from: int = 0                                     # step indices, both kept
    time_to: int = -1
    every: int = 1                                         # every Nth step
    level_from: Optional[int] = None                       # level indices, both kept
    level_to: Optional[int] = None


def _with_helpers(ds, names: Sequence[str]) -> List[str]:
    """The variables and what they need: their bounds, coordinates, grid mapping."""
    keep = set(names)
    for n in names:
        a = ds[n].attrs
        for key in ("coordinates", "grid_mapping", "ancillary_variables", "cell_measures"):
            for word in str(a.get(key, "")).replace(":", " ").split():
                if word in ds.variables:
                    keep.add(word)
    for c in list(ds.coords) + list(keep):
        b = ds[c].attrs.get("bounds") if c in ds.variables else None
        if b and b in ds.variables:
            keep.add(b)
    return [str(v) for v in ds.data_vars if str(v) in keep]


def _box_columns(lon: np.ndarray, lo0: float, lo1: float) -> np.ndarray:
    """The columns inside, in order going east from lo0 (a box across the
    date line stays in one piece)."""
    p = {"region_lat0": -90.0, "region_lat1": 90.0, "region_lon0": lo0, "region_lon1": lo1}
    inside = np.flatnonzero(P.in_region(lon, np.zeros(lon.size), p))
    east = (lon[inside] - lo0) % 360.0
    return inside[np.argsort(east, kind="stable")]


def _box_rows(lat: np.ndarray, la0: float, la1: float) -> np.ndarray:
    lo, hi = sorted((la0, la1))
    return np.flatnonzero((lat >= lo) & (lat <= hi))


def cut(ds, plan: Plan):
    """The file as the plan keeps it (lazily) and notes in words."""
    notes: List[str] = []
    names = plan.variables or data_vars(ds)
    # Latitude and longitude always go with the data (on a curvilinear grid or a
    # mesh they are variables of their own, often not named by the data's attributes).
    grid = [c for c in latlon(ds) if c and c in ds.data_vars and c not in names]
    keep = _with_helpers(ds, list(names) + grid)
    out = ds[keep]
    t = time_dim(ds)
    if t is not None and t in out.dims:
        n = int(out.sizes[t])
        a = max(0, min(n - 1, plan.time_from))
        b = n - 1 if plan.time_to is None or plan.time_to < 0 else min(n - 1, plan.time_to)
        a, b = min(a, b), max(a, b)
        idx = np.arange(a, b + 1, max(1, int(plan.every)))
        if idx.size < n:
            out = out.isel({t: idx})
            notes.append(f"{idx.size} of {n} steps")
    z = level_dim(ds)
    if z is not None and z in out.dims and (plan.level_from is not None or
                                            plan.level_to is not None):
        n = int(out.sizes[z])
        a = 0 if plan.level_from is None else max(0, min(n - 1, plan.level_from))
        b = n - 1 if plan.level_to is None else max(0, min(n - 1, plan.level_to))
        a, b = min(a, b), max(a, b)
        if (a, b) != (0, n - 1):
            out = out.isel({z: slice(a, b + 1)})
            notes.append(f"levels {a + 1} to {b + 1} of {n}")
    if plan.box is not None:
        out, words = _cut_box(out, plan.box)
        notes.append(words)
    return out, notes


def _cut_box(ds, box: Box):
    lo0, lo1, la0, la1 = (float(v) for v in box)
    lat, lon = latlon(ds)
    kind = grid_kind(ds)
    from esdtools.core.regions import box_text
    where = box_text((lo0, lo1, la0, la1))
    if kind == "regular":
        y, x = ds[lat].dims[0], ds[lon].dims[0]
        rows = _box_rows(np.asarray(ds[lat].values, float), la0, la1)
        cols = _box_columns(np.asarray(ds[lon].values, float), lo0, lo1)
        if rows.size == 0 or cols.size == 0:
            raise ValueError(f"No grid points in {where}")
        out = ds.isel({y: rows, x: cols})
        return out, f"{rows.size} × {cols.size} points in {where}"
    if kind in ("curvilinear", "unstructured"):
        p = {"region_lat0": la0, "region_lat1": la1, "region_lon0": lo0, "region_lon1": lo1}
        la = np.asarray(ds[lat].values, float)
        lo = np.asarray(ds[lon].values, float)
        inside = P.in_region(lo, la, p)
        if not inside.any():
            raise ValueError(f"No grid cells in {where}")
        dims = ds[lat].dims
        if kind == "unstructured":
            idx = np.flatnonzero(inside)
            return ds.isel({dims[0]: idx}), f"{idx.size} cells in {where}"
        jj, ii = np.nonzero(inside)
        sel = {dims[0]: slice(int(jj.min()), int(jj.max()) + 1),
               dims[1]: slice(int(ii.min()), int(ii.max()) + 1)}
        out = ds.isel(sel)
        h, w = int(jj.max() - jj.min() + 1), int(ii.max() - ii.min() + 1)
        return out, f"the grid's {h} × {w} block holding {where}"
    raise ValueError("The file has no latitude and longitude to cut a region from")


def region_cells(ds, box: Box) -> int:
    try:
        out, _ = _cut_box(ds, box)
    except ValueError:
        return 0
    lat, lon = latlon(out)
    if not lat:
        return 0
    dims = dict.fromkeys(list(out[lat].dims) + list(out[lon].dims))
    return int(np.prod([out.sizes[d] for d in dims]))


def _bytes(ds) -> int:
    return int(sum(int(np.prod(v.shape)) * v.dtype.itemsize for v in ds.data_vars.values()))


def sizes(ds, plan: Plan) -> Tuple[int, int]:
    """(the data now, the data the plan keeps), before any compression."""
    out, _ = cut(ds, plan)
    return _bytes(ds), _bytes(out)


def _history(ds, line: str) -> str:
    old = str(ds.attrs.get("history", "")).strip()
    when = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"{when}: ESD tools Data Studio: {line}" + ("\n" + old if old else "")


def _encoding(ds, compress: bool) -> Dict[str, dict]:
    enc = {}
    for name, v in ds.data_vars.items():
        e = {k: v.encoding[k] for k in ("dtype", "_FillValue", "scale_factor", "add_offset")
             if k in v.encoding}
        if compress and v.dtype.kind in "fiu":
            e.update(zlib=True, complevel=4, shuffle=True)
        enc[str(name)] = e
    return enc


def save(ds, plan: Plan, path: str, compress: bool = True, source: str = "") -> str:
    """Write the plan's cut as a new file (never `source`). Returns the notes."""
    if source and os.path.abspath(path) == os.path.abspath(source):
        raise ValueError("Save as a new file: the original is kept as it is")
    out, notes = cut(ds, plan)
    what = "; ".join(notes) if notes else "a copy"
    out = out.copy()
    out.attrs = {**out.attrs,
                 "history": _history(ds, f"subset of {ident(source)}: {what}")}
    out.to_netcdf(path, format="NETCDF4", encoding=_encoding(out, compress))
    return what


# ---------------------------------------------------------------------------
# As a table
# ---------------------------------------------------------------------------
def _time_column(ds, da) -> Tuple[str, List[str]]:
    t = time_dim(ds)
    if t is None or t not in da.dims:
        raise ValueError("The variable has no time to make a record of")
    return t, [_when(v) for v in ds[t].values]


def _only_time(da, t: str):
    """Other dimensions (a level, a member) at their first value, said so."""
    extra = [d for d in da.dims if d != t]
    if extra:
        da = da.isel({d: 0 for d in extra})
    return da, extra


def point_table(ds, var: str, lat: float, lon: float):
    """The record of the cell nearest (lat, lon): (DataFrame, words)."""
    import pandas as pd
    la_n, lo_n = latlon(ds)
    if la_n is None:
        raise ValueError("The file has no latitude and longitude")
    da = ds[var]
    la = np.asarray(ds[la_n].values, float)
    lo = np.asarray(ds[lo_n].values, float)
    kind = grid_kind(ds)
    dlon = lambda a: np.abs(((a - lon) + 180.0) % 360.0 - 180.0)   # noqa: E731
    if kind == "regular":
        j = int(np.argmin(np.abs(la - lat)))
        i = int(np.argmin(dlon(lo)))
        sel = {ds[la_n].dims[0]: j, ds[lo_n].dims[0]: i}
        at = (float(la[j]), float(lo[i]))
    else:
        # The nearest cell on the sphere (core/geo.nearest: scipy's k-d tree).
        flat = int(geo.nearest(lo, la, lon, lat)[0][0])
        idx = np.unravel_index(flat, la.shape)
        sel = dict(zip(ds[la_n].dims, (int(k) for k in idx), strict=True))
        at = (float(la[idx]), float(lo[idx]))
    t, times = _time_column(ds, da)
    da = da.isel({d: k for d, k in sel.items() if d in da.dims})
    da, extra = _only_time(da, t)
    units = da.attrs.get("units", "")
    col = f"{var} ({units})" if units else var
    table = pd.DataFrame({"time": times, col: np.asarray(da.values, float)})
    from esdtools.core.regions import lat_text, lon_text
    words = f"the cell nearest {lat_text(lat)}, {lon_text(lon)}: at {lat_text(at[0])}, " \
            f"{lon_text(at[1])}"
    if extra:
        words += f" ({', '.join(extra)} at the first value)"
    return table, words


def region_table(ds, var: str, box: Box, shapes: Sequence[str] = ()):
    """The area mean over the box, step by step: (DataFrame, words). With
    `shapes` (standard regions, core/ref_regions.py; `box` holds them), only
    the points inside their outlines count."""
    import pandas as pd
    import xarray as xr
    da = ds[[var] + [c for c in latlon(ds) if c]]
    sub, where = _cut_box(da, box)
    la_n, lo_n = latlon(sub)
    lo0, lo1, la0, la1 = (float(v) for v in box)
    kind = grid_kind(sub)
    v = sub[var]
    if kind == "regular":
        y, x = sub[la_n].dims[0], sub[lo_n].dims[0]
        full_la = np.asarray(ds[la_n].values, float)
        full_lo = np.asarray(ds[lo_n].values, float)
        rows = _box_rows(full_la, la0, la1)
        cols = _box_columns(full_lo, lo0, lo1)
        wy = P.lat_weights(full_la)[rows]
        wx = P.widths(full_lo)[cols]
        w2 = np.outer(wy, wx)
        if shapes:
            from esdtools.core import ref_regions as RR
            LO, LA = np.meshgrid(full_lo[cols], full_la[rows])
            w2 = np.where(RR.inside(LO, LA, shapes), w2, 0.0)
        w = xr.DataArray(w2, dims=(y, x))
        how = "each cell weighed by its area"
    else:
        la = np.asarray(sub[la_n].values, float)
        lo = np.asarray(sub[lo_n].values, float)
        p = {"region_lat0": la0, "region_lat1": la1, "region_lon0": lo0, "region_lon1": lo1}
        inside = P.in_region(lo, la, p)
        if shapes:
            from esdtools.core import ref_regions as RR
            inside = inside & RR.inside(lo, la, shapes)
        if kind == "curvilinear":
            area = P.curvilinear_areas(lo, la)
            how = "each cell weighed by its area, worked out from the grid"
        else:
            area = np.cos(np.deg2rad(la))
            how = "each cell weighed by cos(latitude)"
        w = xr.DataArray(np.where(inside, area, 0.0), dims=sub[la_n].dims)
    t, times = _time_column(ds, v)
    mean = v.weighted(w.fillna(0.0)).mean(list(w.dims), skipna=True)
    mean, extra = _only_time(mean, t)
    units = v.attrs.get("units", "")
    col = f"{var} ({units})" if units else var
    table = pd.DataFrame({"time": times, col: np.asarray(mean.values, float)})
    if not float(np.asarray(w).sum()) > 0:
        raise ValueError("No grid points in the region")
    from esdtools.core.regions import box_text
    if shapes:
        from esdtools.core import ref_regions as RR
        words = f"the area mean over {RR.words_of(shapes)} (inside its outline; {how})"
    else:
        words = f"the area mean over {box_text(box)} ({where}; {how})"
    if extra:
        words += f"; {', '.join(extra)} at the first value"
    return table, words


# ---------------------------------------------------------------------------
# Join
# ---------------------------------------------------------------------------
@dataclass
class Part:
    path: str
    ok: bool = True
    steps: int = 0
    first: str = ""
    last: str = ""
    variables: List[str] = field(default_factory=list)
    grid: Tuple = ()                    # every dimension but time, with its size
    problem: str = ""
    t0: Any = None                      # the first time (to sort by)


@dataclass
class Joined:
    parts: List[Part] = field(default_factory=list)     # the ones joined, in time order
    left_out: List[Part] = field(default_factory=list)  # and why not (Part.problem)
    steps: int = 0
    first: str = ""
    last: str = ""
    repeats: int = 0                    # steps in more than one file (the first kept)
    gaps: List[str] = field(default_factory=list)       # "1990-05 to 1990-06"
    variables: List[str] = field(default_factory=list)
    bytes: int = 0
    problem: str = ""                   # why nothing can be joined


def inspect(paths: Sequence[str]) -> List[Part]:
    parts = []
    for path in paths:
        part = Part(path)
        try:
            ds = open_file(path)
        except Exception as exc:                 # noqa: BLE001 - said, not raised
            part.ok, part.problem = False, f"can't be read: {exc}"
            parts.append(part)
            continue
        try:
            t = time_dim(ds)
            part.variables = data_vars(ds)
            part.grid = tuple(sorted((str(d), int(n)) for d, n in ds.sizes.items() if d != t))
            if t is None or t not in ds.variables:
                part.ok, part.problem = False, "has no time to join along"
            else:
                values = ds[t].values
                part.steps = int(values.size)
                if values.size:
                    part.t0 = values[0]
                    part.first, part.last = _when(values[0]), _when(values[-1])
        finally:
            ds.close()
        parts.append(part)
    return parts


def _step_kind(times) -> str:
    """"month", "day", "year" or "" from the usual spacing of dates."""
    try:
        import pandas as pd
        idx = pd.DatetimeIndex(times)
        if idx.size < 3:
            return ""
        days = np.median(np.diff(idx.values).astype("timedelta64[h]").astype(float)) / 24
    except (TypeError, ValueError):
        try:
            days = float(np.median([(b - a).days for a, b in zip(times[:-1], times[1:],
                                                                   strict=True)]))
        except (TypeError, AttributeError, ValueError):
            return ""
    if 27 <= days <= 32:
        return "month"
    if 360 <= days <= 367:
        return "year"
    if 0.9 <= days <= 1.1:
        return "day"
    return ""


def _gaps(times) -> List[str]:
    """Missing steps in an even record (monthly, yearly, daily), as words."""
    kind = _step_kind(times)
    if not kind:
        return []
    key = {"month": lambda t: t.year * 12 + t.month - 1,
           "year": lambda t: t.year,
           "day": lambda t: t.toordinal() if hasattr(t, "toordinal") else None}[kind]
    out = []
    try:
        import pandas as pd
        stamps = list(pd.DatetimeIndex(times).to_pydatetime())
    except (TypeError, ValueError):
        stamps = list(times)
    keys = [key(t) for t in stamps]
    if None in keys:
        return []
    for a, b, ta in zip(keys[:-1], keys[1:], stamps[:-1], strict=True):
        if b - a > 1:
            missing = b - a - 1
            if kind == "month":
                m = ta.year * 12 + ta.month          # the first one missing
                first = f"{m // 12:04d}-{m % 12 + 1:02d}"
                m2 = m + missing - 1
                last = f"{m2 // 12:04d}-{m2 % 12 + 1:02d}"
            elif kind == "year":
                first, last = f"{ta.year + 1}", f"{ta.year + missing}"
            else:
                first, last = f"{missing} days after {_when(ta)}", ""
            out.append(first if not last or last == first else f"{first} to {last}")
    return out


def check(parts: Sequence[Part]) -> Joined:
    """Which files go together (the first readable one's variables and grid),
    in time order; the steps in more than one (the first file's kept); and the
    steps missing between them."""
    res = Joined()
    good = [p for p in parts if p.ok]
    for p in parts:
        if not p.ok:
            res.left_out.append(p)
    if not good:
        res.problem = "No file with a time axis to join"
        return res
    ref = good[0]
    for p in good:
        if p is ref:
            res.parts.append(p)
            continue
        missing = [v for v in ref.variables if v not in p.variables]
        if p.grid != ref.grid:
            p.problem = "a different grid: " + ", ".join(f"{d} {n}" for d, n in p.grid)
            res.left_out.append(p)
        elif missing:
            p.problem = "doesn't have " + ", ".join(missing[:4])
            res.left_out.append(p)
        else:
            res.parts.append(p)
    try:
        res.parts.sort(key=lambda p: p.t0)
    except TypeError:
        res.parts.sort(key=lambda p: p.first)
    res.variables = list(ref.variables)
    times, repeats = _times_kept(res.parts)
    res.repeats = repeats
    res.steps = len(times)
    if times:
        res.first, res.last = _when(times[0]), _when(times[-1])
        res.gaps = _gaps(times)
    per_step = 0
    try:
        ds = open_file(ref.path)
        t = time_dim(ds)
        per_step = _bytes(ds) // max(1, int(ds.sizes.get(t, 1)))
        ds.close()
    except Exception:                            # noqa: BLE001 - an estimate
        pass
    res.bytes = per_step * res.steps
    return res


def _times_kept(parts: Sequence[Part]):
    """Every step's time in order, a repeated one once (the first file's)."""
    seen = set()
    kept = []
    repeats = 0
    for p in parts:
        ds = open_file(p.path)
        try:
            t = time_dim(ds)
            for v in ds[t].values:
                key = _when(v)
                if key in seen:
                    repeats += 1
                    continue
                seen.add(key)
                kept.append(v)
        finally:
            ds.close()
    return kept, repeats


def join(parts: Sequence[Part], path: str, compress: bool = True) -> Joined:
    """Join the files `check` keeps into a new file at `path`."""
    import xarray as xr
    res = check(parts)
    if not res.parts:
        raise ValueError(res.problem or "Nothing to join")
    if any(os.path.abspath(path) == os.path.abspath(p.path) for p in parts):
        raise ValueError("Save as a new file: the files joined are kept as they are")
    if not has_dask() and res.bytes > JOIN_MEMORY_MAX:
        from esdtools.core.nc_edit import human_bytes
        raise ValueError(f"About {human_bytes(res.bytes)} to join: more than "
                         f"{human_bytes(JOIN_MEMORY_MAX)} at once without dask "
                         "(conda install dask, and Join reads them a piece at a time)")
    pieces = []
    seen = set()
    opened = []
    for p in res.parts:
        ds = open_file(p.path)
        opened.append(ds)
        t = time_dim(ds)
        keep = [i for i, v in enumerate(ds[t].values) if _when(v) not in seen]
        seen.update(_when(v) for v in ds[t].values)
        if keep:
            part = ds[_with_helpers(ds, res.variables)]
            pieces.append(part.isel({t: keep}) if len(keep) < ds.sizes[t] else part)
    t = time_dim(pieces[0])
    out = xr.concat(pieces, dim=t, data_vars="minimal", coords="minimal", compat="override",
                    join="override", combine_attrs="override")
    names = ", ".join(ident(p.path) for p in res.parts[:3]) + \
        (f" and {len(res.parts) - 3} more" if len(res.parts) > 3 else "")
    out.attrs = {**pieces[0].attrs,
                 "history": _history(pieces[0], f"{len(res.parts)} files joined along "
                                                f"{t}: {names}")}
    try:
        out.to_netcdf(path, format="NETCDF4", encoding=_encoding(out, compress),
                      unlimited_dims=[t])
    finally:
        for ds in opened:
            ds.close()
    return res
