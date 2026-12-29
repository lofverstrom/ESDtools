"""
nc_edit.py

Data Studio's netCDF tab without Qt: a netCDF file's dimensions, variables
and attributes, changed and written as a new file (the original is never
written). Every change is one Undo step.

    doc = NcDoc.load(path)
    doc.ds                              the file (xarray, read lazily; times as numbers)
    doc.set_attr(var, name, value)      var "" is the file's own (global) attributes
    doc.delete_attr(var, name)
    doc.rename(var, new), doc.drop(var)
    doc.storage(var) -> Storage         type, packing, fill value, compression
    doc.set_storage(var, Storage)
    doc.hints() -> [Hint]               CF conventions: what is missing, with a fix
    doc.sizes() -> (before, after)      bytes, compression estimated on a sample
    doc.pack_error(var)                 the largest error int16 packing makes
    doc.save(path)                      a new file; history says what was done
    doc.code(src, dst)                  the same steps as an xarray script

Attributes are the variable's own; what says how the numbers are stored
(_FillValue, scale_factor, add_offset, compression) is under storage. The
values are read as they mean (scale_factor and _FillValue applied), so a new
type or packing starts from the true numbers.

CF conventions: https://cfconventions.org/cf-conventions/cf-conventions.html
(units 3.1, long_name and standard_name 3.2-3.3, coordinates 4, packed data
8.1, compression of netCDF-4: https://docs.unidata.ucar.edu/nug/current/).
"""
from __future__ import annotations

import datetime as _dt
import difflib
import os
import zlib
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

#: The storage types offered (what the file holds; the values read are the same).
TYPES = ("keep", "float64", "float32", "int16 packed", "int32", "int16", "int8")
#: Undo steps kept.
UNDO_STEPS = 50
#: Values read to estimate compression (one block from the start of each variable).
SAMPLE_VALUES = 400_000
#: int16 packing: the fill value, and the range of the other values.
PACK_FILL = -32767
PACK_STEPS = 65534
#: The CF conventions version suggested for a file that names none.
CF_VERSION = "CF-1.8"
#: Common short names and their CF standard names (CMIP, ERA5, model output).
STANDARD_NAMES = {
    "tas": "air_temperature", "ta": "air_temperature", "t2m": "air_temperature",
    "t": "air_temperature", "ts": "surface_temperature", "skt": "surface_temperature",
    "tos": "sea_surface_temperature", "sst": "sea_surface_temperature",
    "pr": "precipitation_flux", "tp": "precipitation_amount",
    "psl": "air_pressure_at_mean_sea_level", "msl": "air_pressure_at_mean_sea_level",
    "slp": "air_pressure_at_mean_sea_level", "ps": "surface_air_pressure",
    "sp": "surface_air_pressure", "ua": "eastward_wind", "u": "eastward_wind",
    "uas": "eastward_wind", "u10": "eastward_wind", "va": "northward_wind",
    "v": "northward_wind", "vas": "northward_wind", "v10": "northward_wind",
    "zg": "geopotential_height", "z": "geopotential", "hus": "specific_humidity",
    "q": "specific_humidity", "huss": "specific_humidity", "hur": "relative_humidity",
    "hurs": "relative_humidity", "sic": "sea_ice_area_fraction",
    "siconc": "sea_ice_area_fraction", "sit": "sea_ice_thickness",
    "sithick": "sea_ice_thickness", "thk": "land_ice_thickness",
    "topg": "bedrock_altitude", "usurf": "surface_altitude", "orog": "surface_altitude",
    "sos": "sea_surface_salinity", "so": "sea_water_salinity",
    "thetao": "sea_water_potential_temperature", "zos": "sea_surface_height_above_geoid",
    "clt": "cloud_area_fraction", "rlut": "toa_outgoing_longwave_flux",
    "rsdt": "toa_incoming_shortwave_flux", "lat": "latitude", "lon": "longitude",
    "latitude": "latitude", "longitude": "longitude", "time": "time",
}
#: Standard names a misspelling is compared with ("did you mean ...?").
KNOWN_NAMES = sorted(set(STANDARD_NAMES.values()) | {
    "air_pressure", "altitude", "depth", "height", "sea_ice_extent", "snowfall_flux",
    "surface_snow_amount", "wind_speed", "lwe_thickness_of_precipitation_amount",
    "land_ice_surface_specific_mass_balance_flux", "sea_water_temperature",
    "surface_downward_heat_flux_in_sea_water", "atmosphere_mass_content_of_water_vapor",
    "projection_x_coordinate", "projection_y_coordinate", "grid_latitude",
    "grid_longitude", "region", "cell_area", "ocean_meridional_overturning_mass_streamfunction",
})
#: Units a latitude or longitude coordinate should have (the first is suggested;
#: CF 4.1 and 4.2 allow all of these).
AXIS_UNITS = {"lat": ("degrees_north", "degree_north", "degree_N", "degrees_N",
                      "degreeN", "degreesN"),
              "lon": ("degrees_east", "degree_east", "degree_E", "degrees_E",
                      "degreeE", "degreesE")}
#: How alike a name must be to a known one to be called misspelled (0 to 1).
CLOSE = 0.93
#: Attribute names CF and the NetCDF User Guide define (a near miss is a typo).
CF_ATTRS = ("units", "long_name", "standard_name", "flag_values", "flag_meanings",
            "flag_masks", "valid_min", "valid_max", "valid_range", "missing_value",
            "calendar", "axis", "positive", "bounds", "coordinates", "cell_methods",
            "cell_measures", "comment", "Conventions", "title", "institution", "source",
            "history", "references", "grid_mapping", "ancillary_variables", "formula_terms",
            "climatology", "featureType", "cf_role", "compress", "leap_month", "leap_year",
            "month_lengths", "add_offset", "scale_factor", "_FillValue")
#: Storage keys kept out of the attributes (xarray keeps them in .encoding).
STORAGE_KEYS = ("_FillValue", "missing_value", "scale_factor", "add_offset")


@dataclass
class Storage:
    """How a variable's numbers are kept in the file."""
    dtype: str = "keep"                # one of TYPES
    fill: Optional[float] = None       # _FillValue (None: none, or the type's default)
    compress: bool = False             # zlib (netCDF-4)
    level: int = 4                     # 1 (fast) to 9 (smallest)
    shuffle: bool = True               # bytes reordered before compressing (smaller)


@dataclass
class Hint:
    """Something the CF conventions ask for that the file doesn't have."""
    var: str                           # "" for the file itself
    text: str                          # in a sentence
    attr: str = ""                     # the attribute a fix sets
    value: Any = None                  # ... to this (None: no one-click fix)
    rename: str = ""                   # or: the attribute `attr` renamed to this


def _ident(path: str) -> str:
    return os.path.basename(path) or "a file"


def _clean_attrs(attrs: dict) -> dict:
    return {k: v for k, v in attrs.items() if k not in STORAGE_KEYS}


def _shuffled(raw: bytes, itemsize: int) -> bytes:
    """HDF5's shuffle filter: the first bytes of every value, then the second ..."""
    if itemsize <= 1 or len(raw) % itemsize:
        return raw
    return np.frombuffer(raw, np.uint8).reshape(-1, itemsize).T.tobytes()


class NcDoc:
    """A netCDF file being looked at and tidied (see the module)."""

    def __init__(self, ds, path: str = ""):
        self.ds = ds
        self.path = path
        self._storage: Dict[str, Storage] = {}
        self._undo: List[Tuple[str, Any, Dict[str, Storage], List[str]]] = []
        self._redo: List[Tuple[str, Any, Dict[str, Storage], List[str]]] = []
        self.done: List[str] = []          # what was changed, for history
        self.dirty = False

    @classmethod
    def load(cls, path: str) -> "NcDoc":
        import xarray as xr
        ds = xr.open_dataset(path, decode_times=False, decode_timedelta=False)
        return cls(ds, path)

    def close(self):
        try:
            self.ds.close()
        except Exception:                       # noqa: BLE001
            pass

    # ------------------------------------------------------------------
    # Undo
    # ------------------------------------------------------------------
    def _keep(self, what: str):
        self._undo.append((what, self.ds, {k: replace(v) for k, v in self._storage.items()},
                           list(self.done)))
        del self._undo[:-UNDO_STEPS]
        self._redo.clear()
        self.ds = self.ds.copy(deep=False)
        self.done.append(what)
        self.dirty = True

    def undo_text(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_text(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    def undo(self) -> bool:
        if not self._undo:
            return False
        what, ds, storage, done = self._undo.pop()
        self._redo.append((what, self.ds, self._storage, self.done))
        self.ds, self._storage, self.done = ds, storage, done
        self.dirty = True
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        what, ds, storage, done = self._redo.pop()
        self._undo.append((what, self.ds, self._storage, self.done))
        self.ds, self._storage, self.done = ds, storage, done
        self.dirty = True
        return True

    # ------------------------------------------------------------------
    # What is in the file
    # ------------------------------------------------------------------
    def names(self) -> Tuple[List[str], List[str]]:
        """(coordinates, data variables), as the file has them."""
        return [str(c) for c in self.ds.coords], [str(v) for v in self.ds.data_vars]

    def attrs(self, var: str = "") -> dict:
        return dict(self.ds.attrs if not var else _clean_attrs(self.ds[var].attrs))

    def describe(self, var: str) -> str:
        """dims and shape, type as stored: "time × lat × lon (12 × 96 × 144), float32"."""
        v = self.ds[var]
        dims = " × ".join(str(d) for d in v.dims) or "a single value"
        shape = " × ".join(str(n) for n in v.shape)
        stored = str(v.encoding.get("dtype", v.dtype))
        packed = " (packed)" if "scale_factor" in v.encoding else ""
        return f"{dims} ({shape}), {stored}{packed}" if v.dims else f"{dims}, {stored}"

    # ------------------------------------------------------------------
    # Attributes
    # ------------------------------------------------------------------
    def set_attr(self, var: str, name: str, value) -> bool:
        name = name.strip()
        if not name or name in STORAGE_KEYS:
            return False
        old = self.attrs(var).get(name, None)
        if old is not None and str(old) == str(value):
            return False
        where = var or "the file"
        self._keep(f"{name} of {where}" if old is not None else f"add {name} to {where}")
        target = self.ds[var] if var else self.ds
        target.attrs = {**target.attrs, name: value}
        return True

    def delete_attr(self, var: str, name: str) -> bool:
        if name not in self.attrs(var):
            return False
        self._keep(f"delete {name} of {var or 'the file'}")
        target = self.ds[var] if var else self.ds
        target.attrs = {k: v for k, v in target.attrs.items() if k != name}
        return True

    def rename_attr(self, var: str, old: str, new: str) -> bool:
        attrs = self.attrs(var)
        new = new.strip()
        if old not in attrs or not new or new in attrs or new in STORAGE_KEYS:
            return False
        self._keep(f"{old} to {new} in {var or 'the file'}")
        target = self.ds[var] if var else self.ds
        target.attrs = {(new if k == old else k): v for k, v in target.attrs.items()}
        return True

    def rename(self, var: str, new: str) -> bool:
        new = new.strip()
        if not new or new == var or new in self.ds.variables or new in self.ds.dims:
            return False
        self._keep(f"rename {var} to {new}")
        self.ds = self.ds.rename({var: new})
        if var in self._storage:
            self._storage[new] = self._storage.pop(var)
        return True

    def drop(self, var: str) -> bool:
        if var not in self.ds.data_vars:
            return False
        self._keep(f"delete {var}")
        self.ds = self.ds.drop_vars(var)
        self._storage.pop(var, None)
        return True

    # ------------------------------------------------------------------
    # Storage
    # ------------------------------------------------------------------
    def storage(self, var: str) -> Storage:
        """As changed here, else as the file has it."""
        if var in self._storage:
            return replace(self._storage[var])
        enc = self.ds[var].encoding
        fill = enc.get("_FillValue", enc.get("missing_value"))
        try:
            fill = None if fill is None else float(np.asarray(fill).ravel()[0])
        except (TypeError, ValueError, IndexError):
            fill = None
        if fill is not None and not np.isfinite(fill):
            fill = None                         # NaN: missing is NaN anyway (floats)
        level = int(enc.get("complevel", 0) or 0)
        squeezed = bool(enc.get("zlib") or enc.get("compression")) and level > 0
        return Storage("keep", fill, squeezed, level or 4, bool(enc.get("shuffle", True)))

    def set_storage(self, var: str, st: Storage) -> bool:
        if st == self.storage(var):
            return False
        self._keep(f"storage of {var}")
        self._storage[var] = replace(st)
        return True

    def _range(self, var: str) -> Tuple[float, float]:
        z = np.asarray(self.ds[var].values, dtype=float)
        z = z[np.isfinite(z)]
        return (float(z.min()), float(z.max())) if z.size else (0.0, 0.0)

    def pack_error(self, var: str) -> float:
        """The largest error packing as int16 makes (half a step)."""
        lo, hi = self._range(var)
        return (hi - lo) / PACK_STEPS / 2.0

    def encoding(self, var: str) -> dict:
        """xarray's encoding for writing `var` as its storage says."""
        v = self.ds[var]
        st = self.storage(var)
        enc = {k: v.encoding[k] for k in ("dtype", "_FillValue", "scale_factor", "add_offset",
                                          "chunksizes", "zlib", "complevel", "shuffle")
               if k in v.encoding}
        if st.dtype == "int16 packed":
            lo, hi = self._range(var)
            scale = (hi - lo) / PACK_STEPS or 1.0
            enc.update(dtype="int16", scale_factor=scale, add_offset=(hi + lo) / 2.0,
                       _FillValue=np.int16(PACK_FILL))
        elif st.dtype != "keep":
            enc["dtype"] = st.dtype
            enc.pop("scale_factor", None)
            enc.pop("add_offset", None)
            enc.pop("_FillValue", None)
            if st.fill is not None:
                enc["_FillValue"] = np.array(st.fill).astype(st.dtype)
        elif st.fill is not None:
            dtype = np.dtype(enc.get("dtype", v.dtype))
            if dtype.kind in "fiu":
                enc["_FillValue"] = np.array(st.fill).astype(dtype)
        if st.dtype != "int16 packed" and st.fill is None:
            enc["_FillValue"] = None            # none (xarray would add NaN to floats)
        if st.compress:
            enc.update(zlib=True, complevel=int(min(max(st.level, 1), 9)),
                       shuffle=bool(st.shuffle))
        else:
            enc.update(zlib=False)
            enc.pop("complevel", None)
            enc.pop("shuffle", None)
        if "chunksizes" in enc and (enc["chunksizes"] is None
                                    or len(enc["chunksizes"]) != v.ndim):
            enc.pop("chunksizes")
        return enc

    def _bytes(self, var: str, enc: dict) -> Tuple[int, int]:
        """(bytes as stored now, bytes with `enc`), the second estimated by
        compressing a sample."""
        v = self.ds[var]
        n = int(np.prod(v.shape)) if v.ndim else 1
        now_type = np.dtype(v.encoding.get("dtype", v.dtype))
        new_type = np.dtype(enc.get("dtype", now_type))
        if new_type.kind not in "fiu":
            size = n * max(new_type.itemsize, 1)
            return n * max(now_type.itemsize, 1), size
        before = n * now_type.itemsize
        after = n * new_type.itemsize
        if enc.get("zlib"):
            # A block from the start: the last dimensions whole (a map), the
            # first ones cut so it holds about SAMPLE_VALUES.
            take, left = {}, SAMPLE_VALUES
            for d, size in reversed(list(zip(v.dims, v.shape, strict=False))):
                k = max(1, min(size, left))
                take[d] = slice(0, k)
                left = max(1, left // k)
            sample = np.asarray(v.isel(take).values, dtype=float).ravel()
            if "scale_factor" in enc:
                sample = np.round((sample - enc.get("add_offset", 0.0)) / enc["scale_factor"])
                sample[~np.isfinite(sample)] = PACK_FILL
            elif new_type.kind in "iu":
                sample = np.nan_to_num(sample)
            raw = sample.astype(new_type).tobytes()
            if enc.get("shuffle", True):
                raw = _shuffled(raw, new_type.itemsize)
            packed = len(zlib.compress(raw, int(enc.get("complevel", 4))))
            after = int(after * packed / max(len(raw), 1))
        return before, after

    def sizes(self) -> Tuple[int, int, Dict[str, Tuple[int, int]]]:
        """(bytes now, bytes after the changes, {var: (now, after)}): the data
        only (attributes and headers are small), compression estimated."""
        per = {}
        for var in self.ds.data_vars:
            per[str(var)] = self._bytes(str(var), self.encoding(str(var)))
        return (sum(a for a, _ in per.values()), sum(b for _, b in per.values()), per)

    # ------------------------------------------------------------------
    # CF conventions
    # ------------------------------------------------------------------
    def hints(self) -> List[Hint]:
        out: List[Hint] = []
        ds = self.ds
        if "Conventions" not in ds.attrs:
            out.append(Hint("", "The file doesn't say which conventions it follows",
                            "Conventions", CF_VERSION))
        out += _attr_typos("", ds.attrs)
        for name in list(ds.coords) + list(ds.data_vars):
            name = str(name)
            v = ds[name]
            a = _clean_attrs(v.attrs)
            low = name.lower()
            axis = "lat" if low in ("lat", "latitude", "nav_lat") else \
                "lon" if low in ("lon", "longitude", "nav_lon") else ""
            numeric = v.dtype.kind in "fiu"
            flags = any(k.startswith("flag_") for k in a)
            if axis and a.get("units") not in AXIS_UNITS[axis]:
                out.append(Hint(name, f"{name}'s units aren't degrees "
                                      f"({a.get('units', 'none')})", "units",
                                AXIS_UNITS[axis][0]))
            elif low == "time" and "units" not in a:
                out.append(Hint(name, "time has no units (such as days since 1850-01-01)",
                                "units", None))
            elif low == "time" and "calendar" not in a:
                out.append(Hint(name, "time has no calendar (standard is assumed)",
                                "calendar", "standard"))
            elif numeric and "units" not in a and name in ds.data_vars and not flags and \
                    not name.endswith(("_bnds", "_bounds")):
                out.append(Hint(name, f"{name} has no units", "units", None))
            std = str(a.get("standard_name", "") or "")
            if std:
                close = difflib.get_close_matches(std.lower(), KNOWN_NAMES, n=1, cutoff=CLOSE)
                if std.lower() in KNOWN_NAMES and std != std.lower():
                    out.append(Hint(name, f"standard_name {std}: standard names are in "
                                          "lower case", "standard_name", std.lower()))
                elif std not in KNOWN_NAMES and close:
                    out.append(Hint(name, f"standard_name {std} looks misspelled: "
                                          f"{close[0]}?", "standard_name", close[0]))
                elif std != std.lower():
                    out.append(Hint(name, f"standard_name {std}: standard names are in "
                                          "lower case (check it in the CF table)",
                                    "standard_name", None))
            elif low in STANDARD_NAMES and (name in ds.data_vars or axis):
                out.append(Hint(name, f"{name} has no standard_name "
                                      f"({STANDARD_NAMES[low]}?)",
                                "standard_name", STANDARD_NAMES[low]))
            if name in ds.data_vars and "long_name" not in a and numeric:
                out.append(Hint(name, f"{name} has no long_name (what it is, in words)",
                                "long_name", None))
            out += _attr_typos(name, a)
        return out

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def history_line(self) -> str:
        when = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        what = "; ".join(self.done) if self.done else "written again"
        return f"{when}: ESD tools Data Studio from {_ident(self.path)}: {what}"

    def save(self, path: str) -> None:
        """Write a new file. Never the file this was opened from."""
        if self.path and os.path.abspath(path) == os.path.abspath(self.path):
            raise ValueError("Save as a new file: the original is kept as it is")
        ds = self.ds.copy(deep=False)
        old = str(ds.attrs.get("history", "")).strip()
        ds.attrs = {**ds.attrs, "history": self.history_line() + ("\n" + old if old else "")}
        encoding = {str(v): self.encoding(str(v)) for v in ds.data_vars}
        fmt = "NETCDF4" if any(e.get("zlib") for e in encoding.values()) or \
            ds.encoding.get("format") in (None, "NETCDF4") else ds.encoding.get("format")
        ds.to_netcdf(path, format=fmt, encoding=encoding)
        self.dirty = False

    def code(self, src: str = "", dst: str = "") -> str:
        """An xarray script that does what was done here (file names only)."""
        src = _ident(src or self.path)
        dst = os.path.basename(dst) or "changed.nc"
        lines = ["# What Data Studio (ESD tools) did, as an xarray script.",
                 "import xarray as xr", "",
                 f'ds = xr.open_dataset("{src}", decode_times=False)']
        first = self._undo[0][1] if self._undo else self.ds
        old_vars = set(map(str, first.variables))
        renamed = {}
        for what in self.done:
            if what.startswith("rename "):
                a, b = what[len("rename "):].split(" to ", 1)
                renamed[a] = b
        if renamed:
            lines.append(f"ds = ds.rename({renamed!r})")
        for gone in sorted(old_vars - set(map(str, self.ds.variables)) - set(renamed)):
            lines.append(f'ds = ds.drop_vars("{gone}")')
        back = {b: a for a, b in renamed.items()}
        if dict(first.attrs) != dict(self.ds.attrs):
            lines.append(f"ds.attrs = {dict(self.ds.attrs)!r}")
        for name in map(str, self.ds.variables):
            was = first[back.get(name, name)] if back.get(name, name) in first.variables \
                else None
            now = _clean_attrs(self.ds[name].attrs)
            if was is None or _clean_attrs(was.attrs) != now:
                lines.append(f'ds["{name}"].attrs = {now!r}')
        enc = {}
        for v in map(str, self.ds.data_vars):
            if v in self._storage:
                e = {k: (val.item() if hasattr(val, "item") else val)
                     for k, val in self.encoding(v).items() if val is not None}
                enc[v] = e
        lines.append(f'ds.attrs["history"] = {self.history_line()!r} + "\\n" + '
                     f'ds.attrs.get("history", "")')
        lines.append(f'ds.to_netcdf("{dst}"' + (f", encoding={enc!r})" if enc else ")"))
        return "\n".join(lines) + "\n"


def _attr_typos(var: str, attrs: dict) -> List[Hint]:
    """Attribute names a letter or two from one CF defines (flag_meaning)."""
    out = []
    for key in attrs:
        if key in CF_ATTRS:
            continue
        close = difflib.get_close_matches(key, CF_ATTRS, n=1, cutoff=CLOSE - 0.03)
        if close and close[0] not in attrs:
            out.append(Hint(var, f"{key} looks like CF's {close[0]}", key, None, close[0]))
    return out


def human_bytes(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"
