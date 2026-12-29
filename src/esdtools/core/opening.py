"""
opening.py

Opening files and file patterns (tas_*.nc, {1990..1999}, re:), with
xarray, in pieces with dask for big files; DatasetInfo (what a file holds)
and DatasetStore (the open files, shared by every layer).

Part of what was core/data_model.py, which still offers every name here.
No Qt.
"""
from __future__ import annotations

from itertools import pairwise
import glob
import os
import re
import threading
import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from esdtools.core import lazy

from esdtools.core.layer_spec import (
    DataError,
)
from esdtools.core.variables import (
    VarInfo, _attr, _coord_role, describe_variable, geographic_coords, staggered_coords,
)
from esdtools.core.time_axis import (
    TimeLabel, climatology_bounds, entry_labels, find_time_bounds, format_level_values,
    format_time_values, shift_time_axis, time_axis_from_bounds, time_numbers,
)

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")


#: The netCDF/HDF5 chunk cache per variable, for files opened from now on.
#: A compressed file is read in whole chunks, and a chunk often holds more
#: than one time step (CARRA's: 2 steps x 957 x 957 points, 7 MB each, nine
#: of them per field): with the library's small default cache, each step
#: decompressed its chunks again, the next step the same chunks once more.
CHUNK_CACHE_MB = 128


def larger_chunk_cache() -> None:
    """Raise netCDF4's chunk cache to CHUNK_CACHE_MB (never lower it), once.
    (netCDF4.set_chunk_cache: https://unidata.github.io/netcdf4-python/)"""
    global _chunk_cache_set
    if _chunk_cache_set:
        return
    _chunk_cache_set = True
    try:
        import netCDF4
        size, nelems, preemption = netCDF4.get_chunk_cache()
        want = CHUNK_CACHE_MB * 1024 * 1024
        if size < want:
            netCDF4.set_chunk_cache(want, max(int(nelems), 2003), preemption)
    except Exception:                          # noqa: BLE001 - no netCDF4: its default
        pass


_chunk_cache_set = False


# ---------------------------------------------------------------------------
# Opening files
# ---------------------------------------------------------------------------
REGEX_PREFIX = "re:"


def _brace_expand(text: str) -> List[str]:
    """Shell-style braces: 'tas_{a,b}.nc' -> two names; '{1990..1992}' ->
    1990, 1991, 1992 (zero-padded like the first number: {01..12})."""
    m = re.search(r"\{([^{}]*)\}", text)
    if not m:
        return [text]
    head, body, tail = text[:m.start()], m.group(1), text[m.end():]
    rng = re.fullmatch(r"(-?\d+)\.\.(-?\d+)(?:\.\.(\d+))?", body)
    if rng:
        a, b = int(rng.group(1)), int(rng.group(2))
        step = int(rng.group(3) or 1) or 1
        width = len(rng.group(1)) if rng.group(1).startswith("0") else 0
        seq = range(a, b + 1, step) if a <= b else range(a, b - 1, -step)
        items = [f"{v:0{width}d}" for v in seq]
    elif "," in body:
        items = body.split(",")
    else:
        return [head + "{" + body + "}" + t for t in _brace_expand(tail)]
    out: List[str] = []
    for item in items:
        out.extend(_brace_expand(head + item + tail))
    return out


def is_pattern(path: str) -> bool:
    """A path that stands for several files: a wildcard (* ? [..]), braces
    ({a,b} or {1990..1999}), or a regular expression on the file name
    (re:tas_\\d{4}\\.nc)."""
    path = path or ""
    if re.match(r"^[a-z0-9]+://", path):
        return False
    base = os.path.basename(path)
    if base.startswith(REGEX_PREFIX):
        return True
    return any(ch in path for ch in "*?[") or bool(re.search(r"\{[^{}]*(,|\.\.)[^{}]*\}",
                                                              path))


def expand_pattern(path: str) -> List[str]:
    """The files a pattern stands for, sorted (see is_pattern). The file-name
    part may be a regular expression after "re:", matched against whole
    names in its folder; the folder part may use wildcards and braces."""
    path = os.path.expanduser(path or "")
    folder, base = os.path.split(path)
    found: List[str] = []
    if base.startswith(REGEX_PREFIX):
        try:
            rx = re.compile(base[len(REGEX_PREFIX):])
        except re.error as exc:
            raise DataError(f"Not a valid regular expression: {exc}") from exc
        folders: List[str] = []
        for f in _brace_expand(folder or "."):
            folders += sorted(glob.glob(f)) if any(c in f for c in "*?[") else [f]
        for f in folders:
            try:
                names = sorted(os.listdir(f))
            except OSError:
                continue
            found += [os.path.join(f, n) for n in names if rx.fullmatch(n)]
    else:
        for p in _brace_expand(path):
            if any(c in p for c in "*?["):
                found += glob.glob(p)
            elif os.path.exists(p):
                found.append(p)
    return sorted(dict.fromkeys(found))


def files_to_pattern(files: Sequence[str]) -> str:
    """Several files (as a shell hands them over after expanding a wildcard)
    as one path the app can keep and reopen: their shared folder, then the
    names in braces, "/data/{tas_1990.nc,tas_1991.nc}". One file stays itself."""
    paths = [os.path.abspath(os.path.expanduser(f)) for f in files if f]
    paths = list(dict.fromkeys(paths))
    if len(paths) <= 1:
        return paths[0] if paths else ""
    folder = os.path.commonpath(paths)
    if folder in paths:                        # one "file" is a parent folder: keep as is
        folder = os.path.dirname(folder)
    rel = [os.path.relpath(p, folder) for p in paths]
    return os.path.join(folder, "{" + ",".join(rel) + "}")


def complete_path(text: str) -> Tuple[str, List[str]]:
    """Tab completion for a typed path, as a terminal does it: the text
    filled in as far as every matching name agrees (plus "/" once a single
    folder is left), and the names that still match (for showing when the
    text can't go further). Upper and lower case only differ in matching when
    something matches exactly."""
    text = text or ""
    if not text.strip() or re.match(r"^[a-z0-9]+://", text):
        return text, []
    cut = text.rfind("/") + 1
    typed_dir, part = text[:cut], text[cut:]
    if part.startswith(REGEX_PREFIX) or any(c in part for c in "*?[{"):
        return text, []
    folder = os.path.expanduser(typed_dir) if typed_dir else os.getcwd()
    try:
        names = sorted(os.listdir(folder or "/"))
    except OSError:
        return text, []
    if not part.startswith("."):
        names = [n for n in names if not n.startswith(".")]
    hits = [n for n in names if n.startswith(part)]
    if not hits:
        low = part.lower()
        hits = [n for n in names if n.lower().startswith(low)]
    if not hits:
        return text, []
    if len(hits) == 1:
        done = hits[0]
        if os.path.isdir(os.path.join(folder, done)):
            done += "/"
        return typed_dir + done, hits
    common = os.path.commonprefix(hits)
    if len(common) < len(part):                # case-insensitive hits: agree ignoring case
        lows = os.path.commonprefix([h.lower() for h in hits])
        common = hits[0][:len(lows)]
    return typed_dir + (common if len(common) >= len(part) else part), hits


def detect_format(path: str, n_files: int = 1) -> str:
    """What kind of file this is, from its first bytes rather than its name."""
    if re.match(r"^(https?|dap[24]?)://", path):
        return "OPeNDAP / remote"
    first = path
    if is_pattern(path):
        try:
            matches = expand_pattern(path)
        except DataError:
            matches = []
        first = matches[0] if matches else path
    if os.path.isdir(first):
        return "Zarr" if os.path.exists(os.path.join(first, ".zgroup")) \
            or os.path.exists(os.path.join(first, "zarr.json")) else "Directory"
    try:
        with open(first, "rb") as fh:
            magic = fh.read(8)
    except OSError:
        return "Unknown"
    kind = {
        b"CDF\x01": "NetCDF3 (classic)",
        b"CDF\x02": "NetCDF3 (64-bit offset)",
        b"CDF\x05": "NetCDF3 (CDF-5)",
    }.get(magic[:4])
    if kind is None:
        if magic.startswith(b"\x89HDF"):
            kind = "NetCDF4"
        elif magic.startswith(b"GRIB"):
            kind = "GRIB"
        else:
            kind = "Unknown"
    return f"{kind}, {n_files} files" if n_files > 1 else kind


def _anything_to_draw(ds) -> bool:
    """Whether a variable of `ds` can be drawn on a map: one with latitudes
    and longitudes (a mesh file's tables, coord (3, nodes) or connect1, are
    drawable only as pictures of numbers)."""
    for name in ds.data_vars:
        try:
            v = describe_variable(ds, str(name))
        except Exception:                      # noqa: BLE001 - that one can't
            continue
        if v.plottable and v.lat_name in ds.variables and v.lon_name in ds.variables \
                and _coord_role(ds, str(v.lat_name)) == "lat":
            return True
    return False


def quick_engine(path: str):
    """xarray's reader for a netCDF file on disk, told by its first bytes
    ("CDF" for netCDF-3, HDF5's signature for netCDF-4): netCDF4's, else
    SciPy's for netCDF-3; None for anything else (xarray chooses).

    Given the reader, xarray doesn't go through every backend plug-in
    installed in the environment to guess one: the first time it does, it
    imports each of them (rasterio, zarr, cfgrib … when installed), which
    can take seconds and holds the window up the first time a file is
    opened. The choice is the one xarray's guess makes for these files.

    Borrowed: xarray accepts a BackendEntrypoint class as `engine`
    (xarray.backends.plugins.get_backend); the signatures are netCDF's and
    HDF5's (https://docs.unidata.ucar.edu/netcdf-c/current/faq.html)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(8)
    except (OSError, TypeError, ValueError):
        return None
    netcdf3 = head[:3] == b"CDF"
    if not (netcdf3 or head == b"\x89HDF\r\n\x1a\n"):
        return None
    try:
        import netCDF4  # noqa: F401
        from xarray.backends.netCDF4_ import NetCDF4BackendEntrypoint
        return NetCDF4BackendEntrypoint
    except ImportError:
        pass
    if netcdf3:
        try:
            import scipy  # noqa: F401
            from xarray.backends.scipy_ import ScipyBackendEntrypoint
            return ScipyBackendEntrypoint
        except ImportError:
            pass
    return None


def _open_with_xarray(path: str):
    """Open one file, a glob of files, a Zarr store or an OPeNDAP URL.

    Times are decoded when possible (xarray switches to cftime by itself for
    noleap / 360_day calendars when cftime is installed). If decoding fails —
    a malformed units string, or a non-standard calendar with no cftime —
    the file is reopened with raw times rather than refused, since the time
    axis is only used for labels here.
    """
    try:
        import xarray as xr
    except ImportError as exc:     # pragma: no cover - environment problem
        raise DataError("xarray is not installed (pip install xarray netCDF4)") from exc

    is_glob = is_pattern(path)
    files = expand_pattern(path) if is_glob else [path]
    if is_glob and not files:
        raise DataError(f"No files match {path}")
    if is_glob and len(files) == 1:
        is_glob, path = False, files[0]

    from esdtools.core.web_data import is_web
    web = not is_glob and is_web(path)
    # GRIB, GrADS binary, NumPy, tables and Excel (core/readers.py): read
    # into a Dataset there, then the same as any netCDF file.
    from esdtools.core import readers
    if not is_glob and not web and readers.handles(path):
        try:
            return readers.open_other(path), 1, True
        except readers.ReaderError as exc:
            raise DataError(str(exc)) from exc
        except ImportError as exc:
            raise DataError(str(exc)) from exc
        except Exception as exc:                # noqa: BLE001 - said to the user
            raise DataError(f"Couldn't read {os.path.basename(path)}: {exc}") from exc
    engine = None if web else quick_engine(files[0] if files else path)

    def attempt(**kw):
        import contextlib
        if engine is not None:
            kw.setdefault("engine", engine)
        from esdtools.core.quiet_hdf5 import quiet_hdf5
        larger_chunk_cache()
        # A web address: netCDF first asks whether it is an HDF5 file on disk,
        # and HDF5 prints a page of "no" that says nothing (our own message does).
        quiet = quiet_hdf5(even_on_failure=True) if web else contextlib.nullcontext()
        with warnings.catch_warnings(), quiet:
            warnings.simplefilter("ignore")
            if is_glob:
                return _open_many(xr, files, **kw)
            ds = xr.open_dataset(path, **kw)
            if not web and len(ds.data_vars) == 0:
                # Nothing at the top: a file of groups (ISSM's model files),
                # read as one (core/groups.py), through one handle on the
                # file: this one closed first (two on one file crashed HDF5).
                from esdtools.core import groups as GR
                ds.close()
                grouped = GR.open_file(path, **kw)
                if grouped is not None:
                    return grouped
                return xr.open_dataset(path, **kw)
            return ds

    try:
        return _in_pieces(attempt(), files, path), len(files), True
    except ImportError as exc:
        # open_mfdataset needs dask; a missing engine lands here too.
        raise DataError(str(exc)) from exc
    except Exception as first_error:           # noqa: BLE001 - reported to the user
        try:
            return _in_pieces(attempt(decode_times=False), files, path), len(files), False
        except Exception:                     # noqa: BLE001
            text = _friendly_error(first_error)
            from esdtools.core.web_data import is_web, problem_hint
            if is_web(path):
                text = f"{text}. {problem_hint(text, path)}"
            raise DataError(text) from first_error


#: Settings › Speed › "Read big files in pieces": with dask installed, a file
#: (or set of files) at least BIG_FILE_BYTES large, or a web address, is read
#: in pieces of PIECE_STEPS timesteps (_in_pieces, below). False: as
#: before, every file through xarray's own lazy reading only.
IN_PIECES = True
BIG_FILE_BYTES = 1 << 30
PIECE_STEPS = 24


def in_pieces(ds) -> bool:
    """Whether a dataset is read in pieces (dask arrays)."""
    try:
        return any(getattr(v, "chunks", None) for v in ds.data_vars.values())
    except Exception:                          # noqa: BLE001
        return False


def _in_pieces(ds, files: List[str], path: str):
    """A big dataset (or one on the web) read in pieces of PIECE_STEPS
    timesteps with dask, when it is installed: a time mean then reads the
    pieces on several threads at once (and never holds the whole record),
    and a web server is asked for one piece at a time rather than for more
    than it allows in one go. One timestep is still read on its own (dask
    slices the piece before reading it). Small local files are left as they
    are: xarray reads them lazily anyway, and dask's bookkeeping would only
    slow them down.

    Borrowed: xarray's Dataset.chunk on lazily opened data, as in its
    "Parallel computing with Dask" guide
    (https://docs.xarray.dev/en/stable/user-guide/dask.html)."""
    if not IN_PIECES or in_pieces(ds):
        return ds
    try:
        import dask  # noqa: F401
    except ImportError:
        return ds
    from esdtools.core.web_data import is_web
    if not is_web(path):
        try:
            size = sum(os.path.getsize(f) for f in files if os.path.isfile(f))
        except OSError:
            size = 0
        if size < BIG_FILE_BYTES:
            return ds
    name = _time_name(ds)
    if name is None or int(ds.sizes.get(name, 0)) <= PIECE_STEPS:
        return ds
    try:
        return ds.chunk({name: PIECE_STEPS})
    except Exception:                          # noqa: BLE001 - as opened
        return ds


def _open_many(xr, files: List[str], **kw):
    """Several files as one dataset: joined by their coordinates (a time
    series split by year, say), or else one after another along "time".
    With dask they are read lazily, as needed; without it every file is
    read in full (fine for modest data; pip install dask for big sets)."""
    try:
        import dask  # noqa: F401
        have_dask = True
    except ImportError:
        have_dask = False
    if have_dask:
        try:
            return _chronological(xr.open_mfdataset(files, combine="by_coords", **kw))
        except ValueError:
            files = _by_first_time(xr, files, **kw)
            return _chronological(xr.open_mfdataset(files, combine="nested",
                                                    concat_dim="time", **kw))
    parts = [xr.open_dataset(f, **kw) for f in files]
    try:
        return _chronological(xr.combine_by_coords(parts, combine_attrs="drop_conflicts"))
    except ValueError:
        parts.sort(key=_first_time)
        return _chronological(xr.concat(parts, dim="time", data_vars="minimal",
                                        coords="minimal", compat="override"))


def _time_name(ds) -> Optional[str]:
    for name in ("time", "Time", "t", "valid_time"):
        if name in ds.dims and name in ds.variables:
            return name
    for name in ds.dims:
        var = ds.variables.get(name)
        if var is not None and np.issubdtype(getattr(var, "dtype", np.float64), np.datetime64):
            return str(name)
    return None


def _first_time(ds):
    name = _time_name(ds)
    if name is None or ds.sizes.get(name, 0) == 0:
        return 0.0
    nums = time_numbers(ds[name].values[:1])
    return nums[0] if nums and nums[0] is not None else 0.0


def _by_first_time(xr, files: List[str], **kw) -> List[str]:
    """The files in order of their first time (for joining one after another)."""
    keyed = []
    for f in files:
        try:
            with xr.open_dataset(f, **kw) as ds:
                keyed.append((_first_time(ds), f))
        except Exception:                      # noqa: BLE001 - keep its place by name
            keyed.append((0.0, f))
    return [f for _k, f in sorted(keyed, key=lambda kf: (kf[0], kf[1]))]


def _chronological(ds):
    """The joined dataset with its time axis in order (files named out of
    order, or overlapping, still give a series that runs forward)."""
    name = _time_name(ds)
    if name is None:
        return ds
    try:
        nums = time_numbers(ds[name].values)
        if all(n is not None for n in nums) and any(b < a for a, b in pairwise(nums)):
            return ds.sortby(name)
    except Exception:                          # noqa: BLE001 - as joined
        pass
    return ds


def _friendly_error(exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    if isinstance(exc, FileNotFoundError) or "No such file" in text:
        return "File not found"
    if "did not find a match in any of xarray's currently installed IO backends" in text:
        return "Not a NetCDF file xarray can read (is netCDF4 or h5netcdf installed?)"
    return text.splitlines()[0][:300]


@dataclass
class DatasetInfo:
    """A summary of an open dataset, plus the dataset itself."""

    path: str
    dataset: object                    # xarray.Dataset
    format: str
    n_files: int = 1
    times_decoded: bool = True
    variables: Dict[str, VarInfo] = field(default_factory=dict)
    _time_cache: Dict[str, List[TimeLabel]] = field(default_factory=dict, repr=False)
    _time_num_cache: Dict[str, List[Optional[float]]] = field(default_factory=dict,
                                                               repr=False)
    _level_cache: Dict[str, List[str]] = field(default_factory=dict, repr=False)
    #: The dataset as opened, before the time axis was taken from the bounds.
    raw_dataset: object = None
    #: 2-D latitude and longitude stored as data variables, made coordinates
    #: (geographic_coords): name -> the length-one dimensions taken away.
    geo_coords: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    #: Latitudes and longitudes made for a staggered grid's points
    #: (staggered_coords): [{"lat", "lon", "new_lat", "new_lon", "dims",
    #: "axes"}], so the exported scripts make them the same way.
    geo_staggered: List[Dict[str, Any]] = field(default_factory=list)
    #: Time dimension -> the variable holding its bounds (time_bnds, ...).
    time_bounds: Dict[str, str] = field(default_factory=dict)
    #: True while the time axis is the middle of each step's bounds.
    time_from_bounds: bool = False
    #: Days the dates are moved by (Pre-process: Calendar), after the bounds:
    #: e.g. -15 for monthly means stamped at midnight on the 1st of the next
    #: month. 0: as stored.
    time_shift_days: float = 0.0
    #: A grid file read with it (Load Data › Grid file: core/grid_file.py)
    #: and its cells by the data's dimension of as many ("" / {}: none).
    grid_file: str = ""
    grid_cells: Dict[str, Any] = field(default_factory=dict, repr=False)
    #: A mesh file with nothing else in it (an Exodus .g): what was made of
    #: it to draw (grid_file.mesh_variables), in words; "" otherwise.
    mesh_note: str = ""

    def set_time_from_bounds(self, on: bool) -> bool:
        """Take the time axis from the bounds (the mean of each row of
        time_bnds) or from the time variable itself. Returns whether the
        bounds are in use now (False when the file has none, or they can't be
        read)."""
        on = bool(on) and bool(self.time_bounds)
        if self.raw_dataset is None:
            self.raw_dataset = self.dataset
        if on == self.time_from_bounds:
            return on
        self._rebuild_time(on, self.time_shift_days)
        return self.time_from_bounds

    def set_time_shift(self, days: float) -> float:
        """Move every date of the file's time axis by `days` (negative:
        earlier). Returns the shift in use (0 when the times aren't dates or
        numbers that can be moved)."""
        try:
            days = float(days or 0.0)
        except (TypeError, ValueError):
            days = 0.0
        if not np.isfinite(days):
            days = 0.0
        if self.raw_dataset is None:
            self.raw_dataset = self.dataset
        if days == self.time_shift_days:
            return days
        self._rebuild_time(self.time_from_bounds, days)
        return self.time_shift_days

    def _rebuild_time(self, from_bounds: bool, shift: float) -> None:
        """The dataset again from the file's: the time axis from the bounds
        (or not), then moved by `shift` days."""
        ds = self.raw_dataset
        if from_bounds:
            try:
                used = False
                for tdim, bname in self.time_bounds.items():
                    if climatology_bounds(ds, tdim, bname):
                        continue                # (each step's bounds: the whole period)
                    ds = time_axis_from_bounds(ds, tdim, bname)
                    used = True
                from_bounds = used
            except Exception as exc:          # noqa: BLE001 - keep the time variable
                warnings.warn(f"{self.path}: couldn't use {', '.join(self.time_bounds.values())} "
                              f"for the time axis ({exc})")
                ds, from_bounds = self.raw_dataset, False
        if shift:
            try:
                for tdim in self.time_dims():
                    ds = shift_time_axis(ds, tdim, shift)
            except Exception as exc:          # noqa: BLE001 - the dates as they are
                warnings.warn(f"{self.path}: couldn't move the dates by {shift:g} days ({exc})")
                shift = 0.0
        self.dataset = ds
        self.time_from_bounds = from_bounds
        self.time_shift_days = float(shift)
        self._time_cache.clear()
        self._time_num_cache.clear()
        key = normalize_path(self.path)
        TIME_AXIS_VERSION[key] = TIME_AXIS_VERSION.get(key, 0) + 1

    def time_dims(self) -> List[str]:
        """The time dimensions of the file's variables."""
        return sorted({v.time_dim for v in self.variables.values() if v.time_dim})

    @property
    def dims(self) -> Dict[str, int]:
        return {str(k): int(v) for k, v in self.dataset.sizes.items()}

    @property
    def n_vars(self) -> int:
        return len(self.variables)

    def plottable_names(self, view: str = "map") -> List[str]:
        if view == "map":
            return [n for n, v in self.variables.items() if v.plottable]
        return [n for n, v in self.variables.items() if v.section_ok]

    def time_labels(self, dim: Optional[str]) -> List[TimeLabel]:
        if not dim:
            return []
        if dim not in self._time_cache:
            ds = self.dataset
            if dim in ds.variables:
                coord = ds.variables[dim]
                self._time_cache[dim] = format_time_values(coord.values, _attr(coord, "units"))
            else:
                self._time_cache[dim] = [TimeLabel(f"index {i}") for i in range(ds.sizes[dim])]
        return self._time_cache[dim]

    def time_values(self, dim: Optional[str]) -> List[Optional[float]]:
        """The times along `dim` as numbers (see time_numbers), for lining up
        layers whose time steps differ."""
        if not dim:
            return []
        if dim not in self._time_num_cache:
            ds = self.dataset
            if dim in ds.variables:
                self._time_num_cache[dim] = time_numbers(ds.variables[dim].values)
            else:
                self._time_num_cache[dim] = [float(i) for i in range(ds.sizes[dim])]
        return self._time_num_cache[dim]

    def level_labels(self, dim: Optional[str]) -> List[str]:
        if not dim:
            return []
        if dim not in self._level_cache:
            self._level_cache[dim] = entry_labels(self.dataset, dim)
        return self._level_cache[dim]


def dim_labels(info: "DatasetInfo", var: VarInfo, dim: str,
               processing: Optional[dict] = None) -> List[str]:
    """One label per value the variable has along `dim` (never more: a
    singleton depth offers one choice), in the units the Pre-process page
    shows that dimension in."""
    n = var.size_of(dim)
    if dim == var.time_dim:
        labels = [t.text for t in info.time_labels(dim)]
    else:
        labels = list(info.level_labels(dim))
        if processing:
            from esdtools.core import preprocess
            factor, units = preprocess.dim_scale(processing, dim)
            ds = info.dataset
            if (factor != 1.0 or units) and dim in ds.variables:
                try:
                    values = np.asarray(ds.variables[dim].values, float)[:n] * factor
                    labels = format_level_values(values, units or "")
                except (TypeError, ValueError):
                    pass
    labels = list(labels[:n])
    if len(labels) < n:
        labels += [""] * (n - len(labels))
    return labels


#: Whether set_file_locking turned HDF5's locking off (so it is ours to turn on again).
_LOCKING_SET = [False]


def set_file_locking(on: bool) -> None:
    """HDF5's file locking (Settings › Lock files while reading). Off sets
    HDF5_USE_FILE_LOCKING=FALSE, which HDF5 reads when it opens a file
    (since 1.10.1: https://docs.hdfgroup.org/hdf5/develop/_h5_f_u_g.html,
    "File Locking"), for files on mounts that can't lock (network drives,
    SSHFS). On takes it away again, unless it was set before Plot Studio
    started (then it is left as it was)."""
    if not on:
        if os.environ.get("HDF5_USE_FILE_LOCKING") is None:
            _LOCKING_SET[0] = True
        os.environ["HDF5_USE_FILE_LOCKING"] = "FALSE"
    elif _LOCKING_SET[0]:
        os.environ.pop("HDF5_USE_FILE_LOCKING", None)
        _LOCKING_SET[0] = False


def normalize_path(path: str) -> str:
    path = (path or "").strip().strip('"').strip("'")
    if not path:
        return path
    if re.match(r"^[a-z0-9]+://", path, re.I):
        # A THREDDS link of another kind (catalog, download, form page) as
        # its OPeNDAP address (core/web_data.py).
        from esdtools.core.web_data import web_address
        return web_address(path)
    return os.path.abspath(os.path.expanduser(path))




#: How many times each file's time axis has changed (bounds switched, dates
#: moved), so data read from it before can be told apart (the Plot page's cache).
TIME_AXIS_VERSION: Dict[str, int] = {}
#: Counts each file's changes of formulas (DatasetStore.define_formula), so
#: what was worked out from one before is read again.
FORMULA_VERSION: Dict[str, int] = {}


def formula_key(path: str) -> int:
    return FORMULA_VERSION.get(normalize_path(path), 0)


def time_axis_key(path: str) -> int:
    return TIME_AXIS_VERSION.get(normalize_path(path), 0)


#: Every DatasetStore while it lives (close_every_store, at quit).
import weakref as _weakref                                  # noqa: E402
_STORES: "_weakref.WeakSet" = _weakref.WeakSet()


def close_every_store() -> None:
    """Close every file still open in any store (the program is quitting)."""
    for store in list(_STORES):
        try:
            store.close_all()
        except Exception:                      # noqa: BLE001 - quitting anyway
            pass


class DatasetStore:
    """Open datasets, shared by every layer that points at the same file.

    Two layers from the same file therefore cost one open handle, and the
    variable list is worked out once.
    """

    def __init__(self, time_from_bounds: bool = True):
        self._open: Dict[str, DatasetInfo] = {}
        _STORES.add(self)
        #: Opening happens on worker threads too (ui/background.py): one at
        #: a time, so a file asked for twice is opened once.
        self._lock = threading.RLock()
        #: Files opened from now on take their time axis from time_bnds (or
        #: the like) when they have one; each can be switched afterwards.
        self.time_from_bounds = time_from_bounds
        #: Formulas (core/formula.py), by file: {path: {name: {"expr", "units"}}},
        #: in the order they were made; put in again whenever the file opens.
        self._formulas: Dict[str, Dict[str, dict]] = {}

    # -- formulas: variables made from a typed expression ------------------------------
    def formulas_for(self, path: str) -> Dict[str, dict]:
        """The file's formulas, {name: {"expr", "units"}} (a copy)."""
        return {k: dict(v) for k, v in self._formulas.get(normalize_path(path), {}).items()}

    def define_formula(self, path: str, name: str, expr: str,
                       units: Optional[str] = None) -> Tuple[str, str]:
        """Make (or change) the formula variable `name` = `expr` of the file at
        `path`. `units` None: worked out. Returns (units, how they were found);
        raises formula.FormulaError (said for the user)."""
        from esdtools.core import formula as FX
        key = normalize_path(path)
        info = self.open(key)
        with self._lock:
            current = self._formulas.setdefault(key, {})
            old = current.get(name)
            if name in info.variables and old is None:
                raise FX.FormulaError(f"The file already has a variable called {name}")
            if FX.has_cycle(dict(current, **{name: {"expr": expr}}), name):
                raise FX.FormulaError(f"{name} would be made from itself (through another "
                                      "formula)")
            if old is not None:
                FX.detach(info, name)
            try:
                parsed, units, how = FX.attach(info, name, expr, units)
            except Exception:
                if old is not None:             # as it was
                    FX.attach(info, name, old["expr"], old.get("units"))
                raise
            current[name] = {"expr": parsed.expr, "units": units}
            # Those made from it read the new one.
            for other, f in list(current.items()):
                if other != name and name in FX.depends_on(current, other):
                    FX.detach(info, other)
                    try:
                        FX.attach(info, other, f["expr"], f.get("units"))
                    except Exception as exc:    # noqa: BLE001 - said where it's used
                        warnings.warn(f"{other} = {f['expr']}: {exc}")
            self._formula_changed(key)
        return units, how

    def remove_formula(self, path: str, name: str) -> List[str]:
        """Take the formula `name` away (and those made from it); returns the
        names taken away."""
        from esdtools.core import formula as FX
        key = normalize_path(path)
        found = self._formulas.get(key, {})
        if name not in found:
            return []
        gone = [n for n in found if name in FX.depends_on(found, n)]
        info = self._open.get(key)
        for n in reversed(gone):
            found.pop(n, None)
            if info is not None:
                FX.detach(info, n)
        self._formula_changed(key)
        return gone

    def register_formulas(self, path: str, formulas: Optional[Dict[str, dict]]) -> List[str]:
        """Formulas kept with a layer (a saved plot, a panel): made in the file
        if they aren't yet (when it opens, if it isn't open). Returns problems,
        in words."""
        problems: List[str] = []
        key = normalize_path(path)
        if not key or not formulas:
            return problems
        for name, f in formulas.items():
            have = self._formulas.get(key, {}).get(name)
            if have is not None and have.get("expr") == f.get("expr"):
                continue
            if key not in self._open:
                with self._lock:
                    self._formulas.setdefault(key, {})[name] = {
                        "expr": f.get("expr", ""), "units": f.get("units")}
                    self._formula_changed(key)
                continue
            try:
                self.define_formula(path, name, f.get("expr", ""), f.get("units"))
            except Exception as exc:          # noqa: BLE001 - said, the layer shows why
                problems.append(f"{name} = {f.get('expr', '')}: {exc}")
        return problems

    def _formula_changed(self, key: str) -> None:
        from esdtools.core import lru
        lru.forget_path(key)                   # its means, ranks ... worked out again
        FORMULA_VERSION[key] = FORMULA_VERSION.get(key, 0) + 1

    def get(self, path: str) -> Optional[DatasetInfo]:
        return self._open.get(normalize_path(path))

    def paths(self) -> List[str]:
        """The files open now, in the order they were opened."""
        return list(self._open)

    def open(self, path: str) -> DatasetInfo:
        key = normalize_path(path)
        if not key:
            raise DataError("No file selected")
        hit = self._open.get(key)
        if hit is not None:
            return hit
        with self._lock:
            return self._open_locked(key)

    def _open_locked(self, key: str) -> DatasetInfo:
        if key in self._open:                      # opened meanwhile, on another thread
            return self._open[key]
        is_glob = is_pattern(key)
        is_remote = bool(re.match(r"^[a-z0-9]+://", key))
        if not (is_glob or is_remote) and not os.path.exists(key):
            raise DataError("File not found")

        ds, n_files, decoded = _open_with_xarray(key)
        ds, geo = geographic_coords(ds)
        ds, staggered = staggered_coords(ds)
        mesh_note = ""
        if not _anything_to_draw(ds) or ds.attrs.get("mesh_kind") == "ISSM":
            # A mesh file and nothing else (an Exodus .g, a SCRIP grid): its
            # cells to draw (grid_file.mesh_variables).
            try:
                from esdtools.core import grid_file as GF
                meshed, mesh_note = GF.mesh_variables(ds)
                if meshed is not None:
                    ds = meshed
            except Exception:                   # noqa: BLE001 - the file as it is
                mesh_note = ""
        info = DatasetInfo(path=key, dataset=ds, format=detect_format(key, n_files),
                           n_files=n_files, times_decoded=decoded)
        info.geo_coords = geo
        info.geo_staggered = staggered
        info.mesh_note = mesh_note
        for name in ds.data_vars:
            try:
                info.variables[str(name)] = describe_variable(ds, str(name))
            except Exception as exc:        # noqa: BLE001 - one bad variable must not sink the file
                info.variables[str(name)] = VarInfo(name=str(name), reason=f"unreadable ({exc})")
        info.raw_dataset = ds
        for tdim in {v.time_dim for v in info.variables.values() if v.time_dim}:
            bname = find_time_bounds(ds, tdim)
            if bname:
                info.time_bounds[tdim] = bname
        if self.time_from_bounds:
            info.set_time_from_bounds(True)
        self._open[key] = info
        if self._formulas.get(key):
            from esdtools.core import formula as FX
            for name, f in self._formulas[key].items():
                try:
                    FX.attach(info, name, f["expr"], f.get("units"))
                except Exception as exc:        # noqa: BLE001 - the file changed since
                    warnings.warn(f"{key}: the formula {name} = {f['expr']} isn't "
                                  f"usable ({exc})")
        return info

    def release_unused(self, paths_in_use: Sequence[str]):
        keep = {normalize_path(p) for p in paths_in_use}
        for key in [k for k in self._open if k not in keep]:
            self._close(key)

    def close_all(self):
        for key in list(self._open):
            self._close(key)

    def _close(self, key: str):
        from esdtools.core import lru
        lru.forget_path(key)                   # its means, masks ... go too
        info = self._open.pop(key, None)
        if info is not None:
            try:
                (info.raw_dataset or info.dataset).close()
            except Exception:                  # noqa: BLE001
                pass
