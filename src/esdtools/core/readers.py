"""
readers.py

Data that isn't netCDF, read into an xarray Dataset so everything after
opening (variables, times, levels, maps, sections, scripts) is the same:

    GRIB (.grib .grb .grib2 .grb2)    cfgrib (conda install -c conda-forge cfgrib)
    binary with a GrADS descriptor    the .ctl, or the data file with its .ctl beside it
    NumPy (.npy .npz)                 arrays; lat/lon/time/lev arrays in a .npz are axes
    tables (.csv .txt .dat .tsv)      pandas
    Excel (.xlsx .xls)                pandas with openpyxl (conda install openpyxl)

A table is one of:
  * columns: lat, lon (and time, level), then one column per variable
    (one row per point): a grid when the points make one;
  * a grid: longitudes across the first row, latitudes down the first
    column, the values in between;
  * columns: time, then one column per variable (time series). The times
    can be dates, years, months (Jan 1100) or seasons (DJF 1100/01: its
    middle month); years pandas can't hold (before 1678) become cftime dates.
    A header with one name too many (the first field named by two) and rows
    with no numbers (a stray "}" at the end) are taken care of (tidy_frame).

A NumPy array with no latitude or longitude is taken as a global grid (the
file says nothing else), and says so (Dataset.attrs["reader_note"]).

    from esdtools.core.readers import open_other
    ds = open_other("sst.npz")

This module needs only numpy, xarray and pandas (and cfgrib or openpyxl for
those formats): exported scripts carry its source to read the same file the
same way.

Borrowed: the GrADS descriptor format (http://cola.gmu.edu/grads/gadoc/descriptorfile.html),
read here for its common forms (LINEAR and LEVELS axes, one data file,
sequential and byte-order options); cfgrib's open_dataset/open_datasets
(https://github.com/ecmwf/cfgrib); numpy.load and numpy.memmap; pandas'
read_csv and read_excel.
"""
from __future__ import annotations

import os
import re

import numpy as np

GRIB = (".grib", ".grb", ".grib2", ".grb2")
GRADS = (".ctl",)
NUMPY = (".npy", ".npz")
TABLE = (".csv", ".txt", ".dat", ".tsv")
EXCEL = (".xlsx", ".xls")
#: Raw binary data: read through a GrADS descriptor (.ctl) beside it.
BINARY = (".bin", ".dat", ".gra", ".grd", ".raw")
SUFFIXES = GRIB + GRADS + NUMPY + TABLE + EXCEL + (".bin", ".gra", ".grd", ".raw")


class ReaderError(ValueError):
    """The file couldn't be read (the message says why, and what to do)."""


def handles(path: str) -> bool:
    """A file this module reads (by its name; a GRIB file also by its first bytes)."""
    low = str(path).lower()
    if low.endswith(SUFFIXES):
        return True
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"GRIB"
    except OSError:
        return False


def open_other(path: str):
    """The file as an xarray Dataset (see the module)."""
    low = str(path).lower()
    try:
        with open(path, "rb") as fh:
            magic = fh.read(4)
    except OSError as exc:
        raise ReaderError(f"Can't read {os.path.basename(path)}: {exc}") from exc
    if low.endswith(GRIB) or magic == b"GRIB":
        return read_grib(path)
    if low.endswith(GRADS):
        return read_grads(path)
    ctl = _descriptor_for(path)
    if ctl:
        return read_grads(ctl)
    if low.endswith(NUMPY):
        return read_numpy(path)
    if low.endswith(EXCEL):
        return read_table(path, excel=True)
    if low.endswith(TABLE):
        return read_table(path)
    if low.endswith(BINARY):
        raise ReaderError(
            f"{os.path.basename(path)} is raw binary: it needs a GrADS descriptor (.ctl) "
            "beside it that says its grid, times and variables (Load Data's “Describe "
            "binary file…” writes one).")
    raise ReaderError(f"Don't know how to read {os.path.basename(path)}")


# -- GRIB --------------------------------------------------------------------------------
def read_grib(path: str):
    import xarray as xr
    try:
        import cfgrib  # noqa: F401
    except ImportError as exc:
        raise ReaderError("GRIB files need cfgrib: conda install -c conda-forge cfgrib") \
            from exc
    try:
        return xr.open_dataset(path, engine="cfgrib", backend_kwargs={"indexpath": ""})
    except Exception:                          # noqa: BLE001 - mixed level types: below
        pass
    # Several kinds of levels in one file (surface, pressure levels …): each
    # part on its own, then together where they fit.
    parts = cfgrib.open_datasets(path, backend_kwargs={"indexpath": ""})
    if not parts:
        raise ReaderError(f"No GRIB messages could be read from {os.path.basename(path)}")
    out, left = parts[0], []
    for ds in parts[1:]:
        try:
            out = xr.merge([out, ds], compat="override", join="outer")
        except Exception:                      # noqa: BLE001 - kept out, and said
            left.extend(ds.data_vars)
    if left:
        out.attrs["reader_note"] = ("Left out (on other levels than the rest): "
                                    + ", ".join(map(str, left)))
    return out


# -- GrADS descriptor + binary -----------------------------------------------------------
def _descriptor_for(path: str) -> str:
    """The .ctl beside a binary file (same name), if there is one."""
    base = os.path.splitext(path)[0]
    for ext in (".ctl", ".CTL"):
        if os.path.isfile(base + ext):
            return base + ext
    return ""


_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
           "dec"]


def grads_time(text: str):
    """GrADS's time ("00Z01JAN2000", "12:30Z1jan1990", "jan2000") as numpy
    datetime64[m]."""
    m = re.match(r"^(?:(\d{1,2})(?::(\d{2}))?z)?(\d{1,2})?([a-z]{3})(\d{4})$",
                 text.strip().lower())
    if not m or m.group(4) not in _MONTHS:
        raise ReaderError(f"GrADS time not understood: {text!r}")
    hh, mm, dd, mon, yyyy = m.groups()
    return np.datetime64(f"{yyyy}-{_MONTHS.index(mon) + 1:02d}-{int(dd or 1):02d}T"
                         f"{int(hh or 0):02d}:{int(mm or 0):02d}", "m")


def grads_times(start: str, step: str, n: int):
    """n times from `start` by `step` ("6hr", "1dy", "1mo", "1yr", "30mn")."""
    t0 = grads_time(start)
    m = re.match(r"^(\d+)(mn|hr|dy|mo|yr)$", step.strip().lower())
    if not m:
        raise ReaderError(f"GrADS time step not understood: {step!r}")
    k, unit = int(m.group(1)), m.group(2)
    if unit in ("mn", "hr", "dy"):
        minutes = {"mn": 1, "hr": 60, "dy": 1440}[unit] * k
        return t0 + np.arange(n) * np.timedelta64(minutes, "m")
    months = k * (12 if unit == "yr" else 1)
    y, mo = int(str(t0)[:4]), int(str(t0)[5:7]) - 1
    rest = t0 - np.datetime64(f"{y:04d}-{mo + 1:02d}-01T00:00", "m")
    out = []
    for i in range(n):
        yi, mi = divmod(mo + i * months, 12)
        out.append(np.datetime64(f"{y + yi:04d}-{mi + 1:02d}-01T00:00", "m") + rest)
    return np.array(out, dtype="datetime64[m]")


def _axis(words, n_index: int = 1):
    """XDEF/YDEF/ZDEF values: "n LINEAR start step" or "n LEVELS v1 v2 …"."""
    n = int(words[n_index])
    kind = words[n_index + 1].lower()
    nums = [float(w) for w in words[n_index + 2:]]
    if kind == "linear":
        return nums[0] + nums[1] * np.arange(n)
    if kind == "levels":
        if len(nums) < n:
            raise ReaderError("a LEVELS axis lists fewer values than it says")
        return np.array(nums[:n])
    raise ReaderError(f"GrADS axis kind {kind.upper()} isn't read here (LINEAR, LEVELS)")


def parse_ctl(text: str, ctl_path: str = "") -> dict:
    """A GrADS descriptor's contents (only what is needed to read the data)."""
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if line and not line.startswith("*"):
            lines.append(line)
    out = {"options": set(), "vars": [], "undef": None, "title": ""}
    i = 0
    while i < len(lines):
        words = lines[i].split()
        key = words[0].lower()
        if key == "dset":
            name = lines[i].split(None, 1)[1].strip()
            if name.startswith("^"):
                name = os.path.join(os.path.dirname(ctl_path), name[1:])
            out["dset"] = name
        elif key == "title":
            out["title"] = lines[i].split(None, 1)[1] if len(words) > 1 else ""
        elif key == "undef":
            out["undef"] = float(words[1])
        elif key == "options":
            out["options"].update(w.lower() for w in words[1:])
        elif key in ("xdef", "ydef", "zdef"):
            out[key] = _axis(words)
        elif key == "tdef":
            out["tdef"] = grads_times(words[3], words[4], int(words[1]))
        elif key == "vars":
            for j in range(int(words[1])):
                v = lines[i + 1 + j].split(None, 3)
                out["vars"].append({"name": v[0], "levs": int(v[1]),
                                    "long_name": v[3] if len(v) > 3 else v[0]})
            i += int(words[1])
        elif key == "endvars":
            break
        i += 1
    for need in ("dset", "xdef", "ydef", "vars"):
        if need not in out or len(out[need]) == 0:
            raise ReaderError(f"The descriptor has no {need.upper()}")
    if "template" in out["options"]:
        raise ReaderError("Templated descriptors (several data files) aren't read here")
    out.setdefault("zdef", np.array([0.0]))
    out.setdefault("tdef", np.array([np.datetime64("2000-01-01T00:00", "m")]))
    return out


def read_grads(ctl_path: str):
    """A GrADS binary file through its descriptor."""
    import xarray as xr
    with open(ctl_path, encoding="utf-8", errors="replace") as fh:
        d = parse_ctl(fh.read(), ctl_path)
    path = d["dset"]
    if not os.path.isfile(path):
        raise ReaderError(f"The descriptor's data file isn't there: {os.path.basename(path)}")
    x, y, z, t = d["xdef"], d["ydef"], d["zdef"], d["tdef"]
    nx, ny, nt = len(x), len(y), len(t)
    big = "big_endian" in d["options"] or ("byteswapped" in d["options"]
                                            and np.little_endian)
    dtype = np.dtype(">f4" if big else "<f4")
    sequential = "sequential" in d["options"]
    levs = [max(1, v["levs"]) for v in d["vars"]]
    rec = nx * ny + (2 if sequential else 0)          # one horizontal slice, in values
    per_time = sum(levs) * rec
    size = os.path.getsize(path) // dtype.itemsize
    if size < per_time * nt:
        raise ReaderError(f"{os.path.basename(path)} is smaller than its descriptor says "
                          f"({size} values, {per_time * nt} expected)")
    raw = np.memmap(path, dtype=dtype, mode="r", shape=(nt, per_time))
    data_vars, at = {}, 0
    for var, n in zip(d["vars"], levs, strict=False):
        block = raw[:, at:at + n * rec].reshape(nt, n, rec)
        at += n * rec
        if sequential:
            block = block[:, :, 1:-1]                 # (the Fortran record markers)
        a = np.asarray(block, dtype="f8").reshape(nt, n, ny, nx)
        if d["undef"] is not None:
            a[np.isclose(a, d["undef"])] = np.nan
        if "yrev" in d["options"]:
            a = a[:, :, ::-1, :]
        dims = ("time", "lev", "lat", "lon")
        if n == 1:
            a, dims = a[:, 0], ("time", "lat", "lon")
        data_vars[var["name"]] = xr.DataArray(a, dims=dims,
                                              attrs={"long_name": var["long_name"]})
    coords = {"time": t.astype("datetime64[ns]"),
              "lat": ("lat", np.asarray(y, float), {"units": "degrees_north"}),
              "lon": ("lon", np.asarray(x, float), {"units": "degrees_east"})}
    if any(n > 1 for n in levs):
        coords["lev"] = ("lev", np.asarray(z[:max(levs)], float), {"positive": "down"})
    ds = xr.Dataset(data_vars, coords=coords, attrs={"title": d["title"]})
    return ds


def ctl_text(data_file: str, var: str, nx: int, ny: int, lon0: float, dlon: float,
             lat0: float, dlat: float, nt: int = 1, start: str = "00Z01JAN2000",
             step: str = "1mo", nz: int = 1, levels=(), undef: float = -9.99e8,
             big_endian: bool = False, sequential: bool = False, title: str = "") -> str:
    """A GrADS descriptor for one variable in a binary file of 4-byte floats
    (what Load Data's “Describe binary file…” writes)."""
    opts = [o for o, on in (("big_endian", big_endian), ("sequential", sequential)) if on]
    z = (f"ZDEF {nz} LEVELS " + " ".join(f"{v:g}" for v in levels)) if nz > 1 and levels \
        else f"ZDEF {nz} LINEAR 1 1"
    lines = [f"DSET ^{os.path.basename(data_file)}", f"TITLE {title or var}",
             f"UNDEF {undef:g}"]
    if opts:
        lines.append("OPTIONS " + " ".join(opts))
    lines += [f"XDEF {nx} LINEAR {lon0:g} {dlon:g}", f"YDEF {ny} LINEAR {lat0:g} {dlat:g}", z,
              f"TDEF {nt} LINEAR {start} {step}", "VARS 1",
              f"{var} {nz if nz > 1 else 0} 99 {title or var}", "ENDVARS"]
    return "\n".join(lines) + "\n"


# -- NumPy -------------------------------------------------------------------------------
_AXES = {"lat": ("lat", "latitude", "lats", "y"), "lon": ("lon", "longitude", "lons", "x"),
         "time": ("time", "times", "t", "date", "dates", "datetime", "year", "years",
                  "season", "seasons"),
         "lev": ("lev", "level", "levels", "depth", "plev", "z", "height")}


def _axis_name(name: str) -> str:
    low = name.lower()
    for axis, names in _AXES.items():
        if low in names:
            return axis
    return ""


def _global_axes(ny: int, nx: int):
    """Cell centres of a global grid, ny by nx."""
    lat = -90 + (np.arange(ny) + 0.5) * 180.0 / ny
    lon = (np.arange(nx) + 0.5) * 360.0 / nx
    return lat, lon


def read_numpy(path: str):
    """A .npy array, or a .npz's arrays: axes by name (lat, lon, time, lev);
    the others variables on them."""
    import xarray as xr
    if path.lower().endswith(".npy"):
        arrays = {os.path.splitext(os.path.basename(path))[0] or "data":
                  np.load(path, allow_pickle=False)}
    else:
        with np.load(path, allow_pickle=False) as z:
            arrays = {k: z[k] for k in z.files}
    axes = {}
    for name, a in list(arrays.items()):
        axis = _axis_name(name)
        if axis and a.ndim == 1 and axis not in axes:
            axes[axis] = a
            del arrays[name]
    if not arrays:
        raise ReaderError("No arrays to plot (only axes) in " + os.path.basename(path))
    note = ""
    big = max(arrays.values(), key=lambda a: a.ndim)
    if big.ndim >= 2 and ("lat" not in axes or "lon" not in axes):
        axes["lat"], axes["lon"] = _global_axes(big.shape[-2], big.shape[-1])
        note = ("No latitude or longitude in the file: a global grid is assumed "
                f"({big.shape[-2]} × {big.shape[-1]}, cell centres). Put lat and lon "
                "arrays in a .npz to set them.")
    data_vars = {}
    for name, a in arrays.items():
        dims = []
        shape = list(a.shape)
        if a.ndim >= 2 and shape[-2:] == [len(axes["lat"]), len(axes["lon"])]:
            dims = ["lat", "lon"]
            shape = shape[:-2]
        for n in reversed(shape):
            for axis in ("lev", "time"):
                if axis in axes and len(axes[axis]) == n and axis not in dims:
                    dims.insert(0, axis)
                    break
            else:
                dims.insert(0, f"{name}_dim{len(shape) - len(dims) + 1}")
        if len(dims) != a.ndim:
            dims = [f"dim_{i}" for i in range(a.ndim)]
        data_vars[name] = (dims, np.asarray(a, dtype=float) if a.dtype.kind in "iub" else a)
    coords = {k: (k, np.asarray(v)) for k, v in axes.items()}
    if "lat" in coords:
        coords["lat"] = ("lat", np.asarray(axes["lat"], float), {"units": "degrees_north"})
        coords["lon"] = ("lon", np.asarray(axes["lon"], float), {"units": "degrees_east"})
    used = {d for dims, _a in data_vars.values() for d in dims}
    ds = xr.Dataset(data_vars, coords={k: v for k, v in coords.items() if k in used})
    if note:
        ds.attrs["reader_note"] = note
    return ds


# -- tables ------------------------------------------------------------------------------
def _read_frame(path: str, excel: bool = False):
    import pandas as pd
    if excel:
        try:
            return pd.read_excel(path)
        except ImportError as exc:
            raise ReaderError("Excel files need openpyxl: conda install openpyxl") from exc
    sep = "\t" if path.lower().endswith(".tsv") else None
    return pd.read_csv(path, sep=sep, engine="python", comment="#", skipinitialspace=True)


def tidy_frame(df):
    """The table as meant, from what pandas read:

    * a header with one name more than the rows have fields (``season,date,
      value`` over ``DJF 1100/01,-37.9``): the first field is named by the
      first two names together, so every column keeps its own name (pandas
      would move each one along and leave the last empty);
    * rows with no numbers at all (a stray ``}`` at the end, a footnote) dropped.
    """
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    if df.shape[1] >= 3 and len(df) and df.iloc[:, -1].isna().all() \
            and not _numeric(df.iloc[:, 0].dropna()):
        names = list(df.columns)
        first = names[1] if _axis_name(names[1]) == "time" else names[0]
        df = df.iloc[:, :-1]
        df.columns = [first] + names[2:]
    numbers = [c for c in df.columns[1:] if _numeric_mostly(df[c])]
    if numbers:
        import pandas as pd
        nums = df[numbers].apply(pd.to_numeric, errors="coerce")
        keep = nums.notna().any(axis=1)
        df = df[keep].copy()
        df[numbers] = nums[keep]
    return df.reset_index(drop=True)


def _numeric_mostly(values) -> bool:
    """Numbers, apart from a few blanks or stray words (at least 80%)."""
    import pandas as pd
    v = pd.to_numeric(values, errors="coerce")
    n = int(values.notna().sum())
    return n > 0 and int(v.notna().sum()) >= 0.8 * n


#: Seasons named by their months' first letters, any three or more in a row
#: (DJF, MAM, JJAS, NDJFM ...).
_MONTH_LETTERS = "JFMAMJJASOND"
_SEASON = re.compile(r"^\s*([A-Za-z]{2,12})\s*[-_ ]?\s*(-?\d{1,5})(?:\s*[/-]\s*(\d{1,4}))?\s*$")
_YMD = re.compile(r"^\s*(-?\d{1,5})(?:[-/.](\d{1,2}))?(?:[-/.](\d{1,2}))?(?:[ T](\d{1,2}):(\d{2}))?")
#: (A dict of its own: it once shared the name _MONTHS with the list above,
#: and, defined later, took its place, so GrADS times failed.)
_MONTH_NUMBERS = {m: i + 1 for i, m in enumerate(_MONTHS)}


def _season_middle(letters: str):
    """(middle month, months from the season's first month to it) for a
    season's letters, or None when they aren't months in a row."""
    up = letters.upper()
    n = len(up)
    if n < 2 or n > 12:
        return None
    ring = _MONTH_LETTERS * 2
    for start in range(12):
        if ring[start:start + n] == up:
            mid = start + (n - 1) // 2 if n % 2 else start + n // 2 - 1
            return mid % 12 + 1, mid - start, start + 1
    return None


def _one_date(text):
    """(year, month, day, hour, minute) from a date written as a season
    (``DJF 1100/01``: the middle month, so January 1101), a month and year
    (``Jan 1100``), a date (``1100-01-15``, ``1100-01``) or a year
    (``1100``, ``1100.5``); None when it is none of those."""
    if text is None:
        return None
    if isinstance(text, (int, float, np.integer, np.floating)):
        if not np.isfinite(text):
            return None
        year = int(np.floor(text))
        frac = float(text) - year
        if frac == 0:
            return year, 7, 1, 0, 0               # a year: the middle of it
        month = min(12, int(frac * 12) + 1)
        return year, month, 15, 0, 0
    s = str(text).strip()
    m = _SEASON.match(s)
    if m and not s[:1].isdigit():
        word, year = m.group(1), int(m.group(2))
        if word[:3].lower() in _MONTH_NUMBERS and (len(word) == 3 or word.lower().startswith(
                ("janu", "febr", "marc", "apri", "june", "july", "augu", "sept", "octo",
                 "nove", "dece"))):
            return year, _MONTH_NUMBERS[word[:3].lower()], 15, 0, 0
        if word.upper() in ("ANN", "ANNUAL", "YEAR", "YR"):
            return year, 7, 1, 0, 0
        mid = _season_middle(word)
        if mid is None:
            return None
        month, _after, first = mid
        # The year written is the season's first month's; the middle month
        # can fall in the next (DJF 1100/01: December 1100, January 1101).
        return year + (1 if month < first else 0), month, 15, 0, 0
    m = _YMD.match(s)
    if m and m.end() == len(s.rstrip()) or (m and m.group(2)):
        year = int(m.group(1))
        month = int(m.group(2) or 0)
        day = int(m.group(3) or 0)
        if not m.group(2):
            try:
                return _one_date(float(s))
            except ValueError:
                return None
        if not 1 <= month <= 12:
            return None
        return year, month, day or 15, int(m.group(4) or 0), int(m.group(5) or 0)
    return None


def parse_times(values):
    """A table's time column as times: what pandas reads as dates when it
    can (years 1678 to 2261); otherwise each read by hand (_one_date) and
    made a cftime date (proleptic Gregorian), so years such as 1100 or 25000
    BP's work too; with no cftime, decimal years (attrs units "years").
    Returns (values, attrs, how many could not be read)."""
    import pandas as pd
    col = pd.Series(values)
    n = int(col.notna().sum())
    if n == 0:
        return None, {}, len(col)
    numeric = _numeric_mostly(col)
    words = (not numeric) and sum(bool(_SEASON.match(str(v))) and not str(v).strip()[:1].isdigit()
                                  for v in col.dropna()) >= 0.9 * n
    if not numeric and not words:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            t = pd.to_datetime(col, errors="coerce")
        if int(t.notna().sum()) >= 0.9 * n:
            return t.to_numpy(), {}, int(t.isna().sum())
    parts = [_one_date(pd.to_numeric(v, errors="coerce") if numeric else v)
             for v in col]
    bad = sum(p is None for p in parts)
    if bad > 0.1 * len(parts):
        return None, {}, bad
    if bad == 0 and all(1678 < p[0] < 2261 for p in parts):
        try:
            return np.array([np.datetime64(f"{p[0]:04d}-{p[1]:02d}-{p[2]:02d}T"
                                           f"{p[3]:02d}:{p[4]:02d}") for p in parts],
                            dtype="datetime64[ns]"), {}, 0
        except ValueError:                     # a day the month hasn't
            pass
    try:
        import cftime
        out = np.array([None if p is None else
                        cftime.DatetimeProlepticGregorian(p[0], p[1], min(p[2], 28)
                                                          if p[1] == 2 else min(p[2], 30),
                                                          p[3], p[4])
                        for p in parts], dtype=object)
        if bad == 0:
            return out, {}, 0
    except ImportError:
        pass
    years = np.array([np.nan if p is None else p[0] + (p[1] - 1 + (p[2] - 1) / 30.0) / 12.0
                      for p in parts], dtype=float)
    return years, {"units": "years", "long_name": "time (decimal years)"}, bad


def _numeric(values) -> bool:
    try:
        np.asarray(values, dtype=float)
        return True
    except (TypeError, ValueError):
        return False


#: Positions filling less of their grid than this are stations, not a grid.
STATIONS_FILL = 0.05
#: ... or less than this, when their latitudes or longitudes aren't evenly spaced.
STATIONS_FILL_UNEVEN = 0.5
#: Columns that name the stations (the first text column otherwise).
STATION_NAMES = ("station", "name", "site", "station_name", "id", "station_id", "city")


def _evenly_spaced(values) -> bool:
    """Values on one step (gaps allowed: each difference a whole number of it)."""
    v = np.unique(np.asarray(values, dtype=float))
    v = v[np.isfinite(v)]
    if v.size < 3:
        return True
    step = np.diff(v)
    small = step.min()
    if small <= 0:
        return False
    ratio = step / small
    return bool(np.all(np.abs(ratio - np.round(ratio)) < 1e-3))


def is_scattered(df, lat_col: str, lon_col: str) -> bool:
    """Points at scattered positions (stations), not the cells of a grid: a
    column names them, or they fill little of the grid their latitudes and
    longitudes would make."""
    pos = df[[lat_col, lon_col]].dropna()
    if pos.empty:
        return False
    # A column naming them (station, name, site ...): stations, however placed.
    if any(str(c).strip().lower() in STATION_NAMES and not _numeric(df[c]) for c in df.columns):
        return True
    n = len(pos.drop_duplicates())
    nlat, nlon = pos[lat_col].nunique(), pos[lon_col].nunique()
    fill = n / float(max(1, nlat * nlon))
    if fill < STATIONS_FILL:
        return True
    even = _evenly_spaced(pos[lat_col]) and _evenly_spaced(pos[lon_col])
    return (not even) and fill < STATIONS_FILL_UNEVEN


def _stations(df, roles):
    """A table of stations: dimension "station", with lat, lon (and their
    names) along it; time (and level) as dimensions when there are columns for
    them; one variable per number column. CF's featureType says what it is."""
    import pandas as pd
    import xarray as xr
    lat_c, lon_c = roles["lat"], roles["lon"]
    df = df.dropna(subset=[lat_c, lon_c]).copy()
    df[lat_c] = df[lat_c].astype(float)
    df[lon_c] = df[lon_c].astype(float)
    axes = [roles[a] for a in ("time", "lev") if a in roles]
    if "time" in roles:
        df[roles["time"]] = pd.to_datetime(df[roles["time"]], errors="coerce")
        df = df.dropna(subset=[roles["time"]])
    texts = [c for c in df.columns if c not in (lat_c, lon_c, *axes) and not _numeric(df[c])]
    names_col = next((c for c in texts if c.lower() in STATION_NAMES), texts[0] if texts else None)
    values = [c for c in df.columns if c not in (lat_c, lon_c, *axes, *texts)
              and _numeric(df[c])]
    if not values:
        raise ReaderError("The table has latitude and longitude but no number columns")
    # Each position a station, in the order they first come.
    df["_station"] = df.groupby([lat_c, lon_c], sort=False).ngroup()
    first = df.drop_duplicates("_station").sort_values("_station")
    n = len(first)
    coords = {"station": ("station", np.arange(n)),
              "lat": ("station", first[lat_c].to_numpy(float),
                      {"units": "degrees_north", "standard_name": "latitude"}),
              "lon": ("station", first[lon_c].to_numpy(float),
                      {"units": "degrees_east", "standard_name": "longitude"})}
    if names_col is not None:
        coords["station_name"] = ("station", first[names_col].astype(str).to_numpy())
    data = {}
    note = ""
    if axes:
        # Along one axis: time (else level); a level beside a time is averaged.
        along = roles["time"] if "time" in roles else roles["lev"]
        key = "time" if along == roles.get("time") else "lev"
        if len(axes) > 1:
            note = " Each station's levels are averaged (time and level both: time kept)."
        for c in values:
            table = df.pivot_table(index=along, columns="_station", values=c, aggfunc="mean")
            table = table.reindex(columns=range(n)).sort_index()
            data[c] = ((key, "station"), table.to_numpy(float))
            coords[key] = (key, np.asarray(table.index))
    else:
        means = df.groupby("_station")[values].mean().reindex(range(n))
        for c in values:
            data[c] = (("station",), means[c].to_numpy(float))
    ds = xr.Dataset(data, coords=coords)
    ds.attrs["featureType"] = "timeSeries" if "time" in ds.dims else "point"
    ds.attrs["reader_note"] = (f"{n} stations (points that don't make a grid): drawn as dots "
                               "(Colormap › Grid cells › Dots)." + note)
    return ds


def read_table(path: str, excel: bool = False):
    """A table (see the module for the three layouts it can be)."""
    import pandas as pd
    import xarray as xr
    df = tidy_frame(_read_frame(path, excel))
    roles = {}
    for c in df.columns:
        axis = _axis_name(c)
        if axis and axis not in roles:
            roles[axis] = c
    # 1. points: lat, lon (time, level) and one column per variable. Stations
    # (positions that don't make a grid) stay points: a "station" dimension
    # with its latitude and longitude, drawn as dots.
    if "lat" in roles and "lon" in roles and is_scattered(df, roles["lat"], roles["lon"]):
        return _stations(df, roles)
    if "lat" in roles and "lon" in roles:
        index = [roles[a] for a in ("time", "lev", "lat", "lon") if a in roles]
        if "time" in roles:
            df[roles["time"]] = pd.to_datetime(df[roles["time"]], errors="coerce")
        values = [c for c in df.columns if c not in index and _numeric(df[c])]
        if not values:
            raise ReaderError("The table has latitude and longitude but no number columns")
        sizes = [df[c].nunique() for c in index]
        if int(np.prod(sizes)) > 50_000_000:
            raise ReaderError("The points don't make a grid (too many distinct positions)")
        ds = df.groupby(index)[values].mean().to_xarray()
        return ds.rename({roles[a]: a for a in ("time", "lev", "lat", "lon") if a in roles})
    # 2. a grid: longitudes across the top, latitudes down the side.
    first = df.columns[0]
    heads = list(df.columns[1:])
    if heads and _numeric(heads) and _numeric(df[first]):
        lon = np.asarray(heads, dtype=float)
        lat = np.asarray(df[first], dtype=float)
        grid = df[heads].to_numpy(dtype=float)
        name = os.path.splitext(os.path.basename(path))[0] or "data"
        return xr.Dataset({name: (("lat", "lon"), grid)},
                          coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                                  "lon": ("lon", lon, {"units": "degrees_east"})})
    # 3. a time series: a time column and number columns.
    if "time" in roles:
        times, attrs, bad = parse_times(df[roles["time"]])
        values = [c for c in df.columns if c != roles["time"] and _numeric(df[c])]
        if times is not None and values:
            keep = np.array([t is not None and not (isinstance(t, float) and np.isnan(t))
                             and not (isinstance(t, np.datetime64) and np.isnat(t))
                             for t in times])
            data = {c: ("time", df[c].to_numpy(dtype=float)[keep]) for c in values}
            ds = xr.Dataset(data, coords={"time": ("time", times[keep], attrs)})
            # The words the times were written as (DJF 1100/01), kept beside them.
            words = df[roles["time"]].astype(str).to_numpy()[keep]
            if not _numeric(df[roles["time"]]):
                ds.attrs["time_words"] = " | ".join(words[:3]) + (" ..." if len(words) > 3
                                                                   else "")
            if bad:
                ds.attrs["reader_note"] = (f"{bad} row(s) had a time that couldn't be read "
                                           "and were left out.")
            return ds
    raise ReaderError(
        "The table's layout isn't one that can be read: columns lat, lon (time, level) "
        "and values; or longitudes across the first row and latitudes down the first "
        "column; or a time column and values")
