"""
data_export.py

The data being plotted, written to a NetCDF file: each chosen layer after
the Pre-process page's steps (units, scale and offset, masks, anomalies),
at full resolution (no on-screen thinning), for the current step or a
range of steps. No Qt: the Export data page runs `export` on a worker
thread.

The file is self-describing:

* one variable per layer (a vector layer gives two: its eastward and
  northward components), named after the variable in the source file;
* units after any conversion; long_name; the source file, variable, level,
  and the pre-processing done, as attributes;
* a time coordinate with the source file's own times (for layers that move
  in time), and latitude / longitude as in the source (1-D for regular
  grids, 2-D for curvilinear ones, per cell for unstructured meshes);
* layers on different grids, or with different times, get their own
  dimensions (lat_2, time_2, ...).
"""
from __future__ import annotations

import dataclasses
import datetime
import os
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import data_model as dm
from esdtools.render import map_render as mr
from esdtools.core import timeline
from esdtools.core.quiet_hdf5 import quiet_hdf5


@dataclasses.dataclass
class Collected:
    """One output variable, gathered over the frames."""

    name: str
    pos: int                       # the layer's place in the layer list
    component: str                 # "" for a field, "u"/"v" for a vector's parts
    frames: List[np.ndarray]
    times: List[Any]               # the source's time value per frame (moving layers)
    moves: bool
    grid: str
    lon: np.ndarray
    lat: np.ndarray
    attrs: Dict[str, Any]
    #: A Section or line: its axes (slicing.Axis: dim, values, label).
    xaxis: Any = None
    yaxis: Any = None


def _safe(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_]", "_", name or "var").strip("_") or "var"
    return name if not name[0].isdigit() else "v_" + name


def _unique(name: str, taken: set) -> str:
    out, k = name, 2
    while out in taken:
        out = f"{name}_{k}"
        k += 1
    taken.add(out)
    return out


def estimate_bytes(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore,
                   positions: Sequence[int], n_frames: int) -> int:
    """Roughly how big the file's data will be (4 bytes a value)."""
    total = 0
    for pos in positions:
        spec = layers[pos]
        try:
            var = store.open(spec.path).variables[spec.variable]
        except Exception:                      # noqa: BLE001
            continue
        size = 1
        for dim in dict.fromkeys(d for d in (var.y_dim, var.x_dim) if d):
            size *= int(var.size_of(dim))
        parts = 2 if spec.plot_type == "vector" else 1
        moves = bool(var.time_dim) and var.size_of(var.time_dim) > 1
        total += 4 * size * parts * (n_frames if moves else 1)
    return total


def _time_value(spec: dm.LayerSpec, store: dm.DatasetStore) -> Any:
    info = store.open(spec.path)
    var = info.variables[spec.variable]
    if not var.time_dim or var.time_dim not in info.dataset.variables:
        return None
    try:
        return info.dataset[var.time_dim].values[int(spec.time_index)]
    except (IndexError, KeyError, TypeError):
        return None


def collect(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore, positions: Sequence[int],
            deltas: Sequence[int], progress: Optional[Callable[[int, int, str], None]] = None,
            cancelled: Optional[Callable[[], bool]] = None
            ) -> Tuple[List[Collected], List[str], bool]:
    """Read and pre-process the chosen layers at each step. Returns
    (variables, problems, stopped early)."""
    times = timeline.layer_times(layers, store)
    moving = {t.pos for t in timeline.moving(times)}
    positions = list(positions)
    out: Dict[Tuple[int, str], Collected] = {}
    problems: List[str] = []
    taken: set = set()
    stopped = False
    for n, delta in enumerate(deltas):
        if cancelled is not None and cancelled():
            stopped = True
            break
        specs = timeline.shifted(layers, times, delta)
        chosen = [specs[p] for p in positions]
        # Layers that don't move are read once.
        if n > 0:
            chosen_positions = [p for p in positions if p in moving]
            chosen = [specs[p] for p in chosen_positions]
        else:
            chosen_positions = positions
        if chosen:
            datas, probs = mr.prepare_layers(chosen, store)
            problems += [p for p in probs if p not in problems]
        else:
            datas = []
        for d in datas:
            pos = chosen_positions[d.index]
            spec = specs[pos]
            parts = ([("u", d.u, spec.variable), ("v", d.v, spec.v_variable)]
                     if d.kind == "vector" else [("", d.z, spec.variable)])
            when = _time_value(spec, store) if pos in moving else None
            for comp, values, source_var in parts:
                key = (pos, comp)
                if key not in out:
                    out[key] = Collected(
                        name=_unique(_safe(source_var), taken), pos=pos, component=comp,
                        frames=[], times=[], moves=pos in moving, grid=d.grid,
                        lon=np.asarray(d.lon), lat=np.asarray(d.lat),
                        xaxis=getattr(d, "xaxis", None), yaxis=getattr(d, "yaxis", None),
                        attrs=_attrs(layers[pos], d, comp, source_var, store))
                c = out[key]
                c.frames.append(np.ma.filled(np.ma.asarray(values, dtype=np.float32),
                                             np.float32(np.nan)))
                if c.moves:
                    c.times.append(when)
        if progress is not None:
            progress(n + 1, len(deltas), f"Step {n + 1} of {len(deltas)}")
    ordered = [out[k] for k in sorted(out, key=lambda k: (positions.index(k[0]), k[1]))]
    return ordered, problems, stopped


def _attrs(spec: dm.LayerSpec, d: mr.LayerData, comp: str, source_var: str,
           store: dm.DatasetStore) -> Dict[str, Any]:
    from esdtools.core.unit_text import without_units
    long_name = without_units(d.label, d.units) if d.label else source_var
    if comp:
        long_name += {"u": ", eastward component", "v": ", northward component"}[comp]
    attrs: Dict[str, Any] = {
        "long_name": long_name,
        "units": d.units or "",
        # The file's name only: a full path would carry this computer's
        # folders into a file that gets shared.
        "source_file": os.path.basename(spec.path) if spec.path else "",
        "source_variable": source_var,
        "layer_name": spec.name,
        "plot_type": spec.plot_type,
        "preprocessing": d.steps or "none",
    }
    try:
        info = store.open(spec.path)
        var = info.variables[spec.variable]
        if var.level_dim and spec.level_index is not None:
            attrs["level"] = str(info.level_labels(var.level_dim)[spec.level_index])
        if var.standard_name and not comp and not d.steps:
            attrs["standard_name"] = var.standard_name
    except Exception:                          # noqa: BLE001 - attributes are extras
        pass
    return {k: v for k, v in attrs.items() if v not in (None, "")}


def build_dataset(collected: Sequence[Collected], app_version: str = "",
                  note: str = ""):
    """An xarray Dataset from the gathered variables."""
    import xarray as xr

    data_vars: Dict[str, Any] = {}
    coords: Dict[str, Any] = {}
    grids: List[Tuple[Tuple, Tuple[str, ...]]] = []      # (signature, dims)
    time_axes: List[Tuple[Tuple, str]] = []
    taken = {c.name for c in collected}

    def grid_dims(c: Collected) -> Tuple[str, ...]:
        if c.grid == "section":
            # A Section or a line: its own dimensions, named as in the file.
            sig = ("section",) + tuple((a.dim, np.asarray(a.values).tobytes())
                                       for a in (c.yaxis, c.xaxis) if a is not None)
            for known, dims in grids:
                if known == sig:
                    return dims
            dims = []
            for a in (c.yaxis, c.xaxis):
                if a is None:
                    continue
                name = _unique(_safe(a.dim), taken)
                attrs = {"long_name": a.label}
                if a.is_time:
                    attrs["units"] = "year (decimal)"
                if a.down:
                    attrs["positive"] = "down"
                coords[name] = (name, np.asarray(a.values), attrs)
                dims.append(name)
            grids.append((sig, tuple(dims)))
            return tuple(dims)
        lon, lat = c.lon, c.lat
        sig = (c.grid, lon.shape, lat.shape, lon.tobytes(), lat.tobytes())
        for known, dims in grids:
            if known == sig:
                return dims
        if lon.ndim == 1 and lat.ndim == 1 and c.grid != "unstructured":
            ydim, xdim = _unique("lat", taken), _unique("lon", taken)
            coords[ydim] = (ydim, lat, {"units": "degrees_north", "standard_name": "latitude"})
            coords[xdim] = (xdim, lon, {"units": "degrees_east", "standard_name": "longitude"})
            dims: Tuple[str, ...] = (ydim, xdim)
        elif lon.ndim == 2:
            ydim, xdim = _unique("y", taken), _unique("x", taken)
            la, lo = _unique("latitude", taken), _unique("longitude", taken)
            coords[la] = ((ydim, xdim), lat, {"units": "degrees_north",
                                              "standard_name": "latitude"})
            coords[lo] = ((ydim, xdim), lon, {"units": "degrees_east",
                                              "standard_name": "longitude"})
            dims = (ydim, xdim)
        else:
            cdim = _unique("cell", taken)
            la, lo = _unique("latitude", taken), _unique("longitude", taken)
            coords[la] = (cdim, lat, {"units": "degrees_north", "standard_name": "latitude"})
            coords[lo] = (cdim, lon, {"units": "degrees_east", "standard_name": "longitude"})
            dims = (cdim,)
        grids.append((sig, dims))
        return dims

    def time_dim(c: Collected) -> str:
        values = tuple(str(t) for t in c.times)
        for known, name in time_axes:
            if known == values:
                return name
        name = _unique("time", taken)
        times = list(c.times)
        if all(t is None for t in times):
            coords[name] = (name, np.arange(len(times)), {"long_name": "frame number"})
        else:
            coords[name] = (name, np.asarray(times), {"standard_name": "time"})
        time_axes.append((values, name))
        return name

    for c in collected:
        dims = grid_dims(c)
        if c.moves:
            tdim = time_dim(c)
            data_vars[c.name] = ((tdim,) + dims, np.stack(c.frames, axis=0), c.attrs)
        else:
            data_vars[c.name] = (dims, c.frames[0], c.attrs)
    ds = xr.Dataset(data_vars=data_vars, coords=coords)
    ds.attrs.update({
        "title": "Data plotted with Plot Studio",
        "Conventions": "CF-1.8",
        "history": f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} written by Plot Studio "
                   f"{app_version}".strip(),
        "comment": note or ("Each variable is a layer as plotted: after Plot Studio's "
                            "pre-processing (see each variable's 'preprocessing' "
                            "attribute), at the source's full resolution."),
    })
    return ds


def export(path: str, layers: Sequence[dm.LayerSpec], store: dm.DatasetStore,
           positions: Sequence[int], deltas: Sequence[int], app_version: str = "",
           progress: Optional[Callable[[int, int, str], None]] = None,
           cancelled: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Write the file. Returns {"path", "variables", "frames", "problems",
    "cancelled"}; raises on a failure."""
    collected, problems, stopped = collect(layers, store, positions, deltas, progress,
                                           cancelled)
    if stopped:
        return {"path": "", "variables": [], "frames": 0, "problems": problems,
                "cancelled": True}
    if not collected:
        raise RuntimeError("none of the chosen layers could be read"
                           + (": " + "; ".join(problems) if problems else ""))
    ds = build_dataset(collected, app_version)
    encoding = {name: {"zlib": True, "complevel": 4, "_FillValue": np.float32(np.nan)}
                for name in ds.data_vars}
    root, ext = os.path.splitext(path)
    tmp = f"{root}.part{ext or '.nc'}"
    try:
        try:
            with quiet_hdf5():
                ds.to_netcdf(tmp, encoding=encoding, format="NETCDF4")
        except (ValueError, ImportError):
            # No netCDF4 library: NetCDF3 through scipy, without compression.
            plain = {name: {"_FillValue": np.float32(np.nan)} for name in ds.data_vars}
            ds.to_netcdf(tmp, encoding=plain)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return {"path": path, "variables": list(ds.data_vars), "frames": len(deltas),
            "problems": problems, "cancelled": False}
