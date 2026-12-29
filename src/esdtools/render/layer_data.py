"""
layer_data.py

Reading the layers (the UI-thread half): each layer's 2-D slice out of
its file (prepare_layers), with its masks and blends, as a LayerData, and
the value under the cursor (probe).

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import data_model as dm
from esdtools.core import mesh
from esdtools.core import perf
from esdtools.core import preprocess
from esdtools.core import slicing
from esdtools.core import units as U
from esdtools.render.defaults import settings_for


# ---------------------------------------------------------------------------
# UI thread: read the slices
# ---------------------------------------------------------------------------
@dataclass
class LayerData:
    """Everything the renderer needs for one layer, as plain numpy arrays."""

    index: int                # position in the layer list
    kind: str
    name: str
    lon: np.ndarray
    lat: np.ndarray
    z: Optional[np.ndarray] = None
    u: Optional[np.ndarray] = None
    v: Optional[np.ndarray] = None
    vector_style: str = dm.DEFAULT_VECTOR_STYLE
    label: str = ""           # "near-surface air temperature [K]"
    #: What the label is made of, so it can be made again when Settings >
    #: Tidy units or Units in change (the data itself is kept: fresh_label).
    label_name: str = ""
    label_units: str = ""
    units: str = ""
    #: The variable's name in its file ("tas") and its long name, for {var}
    #: and {long_name} in a colorbar's label.
    variable: str = ""
    long_name: str = ""
    #: The pre-processing done, as the Pre-process page words it ("in degC, zonal anomaly").
    steps: str = ""
    #: "map", "section" (two dimensions, not on the map) or "line" (one).
    view: str = "map"
    #: A Section's axes (slicing.Axis); lon/lat then hold their values.
    xaxis: Any = None
    yaxis: Any = None
    when: str = ""            # "1995-06-15, 500 hPa"
    #: What {date} in a title stands for: the step's date, or (averaged over
    #: time) the steps' span, "0250-01-15 to 0250-12-15" ("" with no time).
    date: str = ""
    settings: Dict[str, Any] = field(default_factory=dict)
    #: "regular", "curvilinear" or "unstructured" (see data_model.VarInfo.grid).
    grid: str = "regular"
    #: Triangle meshes already built for this layer (see mesh.get_mesh).
    mesh_cache: Dict[Any, Any] = field(default_factory=dict, repr=False, compare=False)
    #: Unit vectors of the grid points, for finding the one under the cursor.
    probe_cache: Dict[str, Any] = field(default_factory=dict, repr=False, compare=False)
    #: For a cut-out (view_subset): the whole layer, so levels, color range and
    #: the reference arrow stay the same whatever part of it is on screen.
    full: Optional["LayerData"] = field(default=None, repr=False, compare=False)
    #: Pre-process > Anomaly > Significance: the p-value at each point (cut
    #: out with the field, see grids.view_subset), and the test
    #: (core/significance.Result: its level, threshold and words); None
    #: without a test.
    pvalue: Optional[np.ndarray] = None
    sig: Any = None
    #: Dots (Colormap › Grid cells › Dots): another variable's values at the
    #: same points, raw (in its file's units), to size the dots by and to keep
    #: only some of them (render/fields.py); the points' names (stations), for
    #: labels; and what went wrong reading them, said on the card. Cut out with
    #: the field (grids.view_subset).
    dot_size_values: Optional[np.ndarray] = None
    dot_filter_values: Optional[np.ndarray] = None
    dot_names: Optional[np.ndarray] = None
    dot_note: str = ""
    dot_size_label: str = ""          # "record_length (years)": the size key's title
    #: The variables the dots can be sized or filtered by (the Colormap card's lists).
    dot_candidates: List[str] = field(default_factory=list)
    #: An unstructured mesh's cells: (corner lon (n, k), corner lat (n, k)),
    #: degrees (core/grid_file.corners_for), or None: drawn as triangles
    #: between the cells' centres. Cut out with the field (grids.view_subset).
    corners: Any = None
    #: An unstructured mesh's own triangles (n, 3), numbers of the points
    #: from 0 (ISSM's elements: core/grid_file.node_triangles), for a field
    #: on its vertices; None: the points triangulated (Delaunay).
    node_triangles: Any = None
    #: The pre-processing done, alone (steps without the reading's notes),
    #: for the figure's caption (core/caption.py).
    done: str = ""
    #: Settings over the layer's own (the rank map's record colors,
    #: core/ranks.record_style): kept when the layer is restyled.
    style_over: Dict[str, Any] = field(default_factory=dict)
    #: What was read (_prepare_key) and what it shows apart from its step
    #: (hold_key): a hidden layer keeps this data, an earlier step's, until
    #: it is shown again (prepare_layers' `hidden`); `stale` says so.
    read_key: str = field(default="", repr=False, compare=False)
    held_key: str = field(default="", repr=False, compare=False)
    stale: bool = False
    #: A line's error (its settings' err_mode): (low, high) along it, or None;
    #: why there is none when asked for (err_note); and the file's variables
    #: that could give it (the same dimensions: the Error bars card's lists).
    err: Any = None
    err_note: str = ""
    err_candidates: List[str] = field(default_factory=list)

    @property
    def whole(self) -> "LayerData":
        return self.full if self.full is not None else self


#: The grid points as unit vectors, for the readout under the cursor on
#: curvilinear grids and meshes (probe), by the grid's digest.
from esdtools.core.lru import ByteLRU as _ProbeLRU  # noqa: E402
_UNITS = _ProbeLRU("probe points", budget_mb=192, max_items=4)



def layer_settings(d: "LayerData", stored: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The settings a layer's data is drawn with: its own (settings_for), with
    what its data puts over them (style_over: the rank map's record colors)."""
    over = getattr(d, "style_over", None) or {}
    if over and d.kind in ("filled", "gridded"):
        return settings_for(d.kind, dict(stored or {}, **over))
    return settings_for(d.kind, stored)


def _labelled(name: str, units: str) -> str:
    """"Name (units)", the units as shown (core/unit_text.py: m s-1 as m/s,
    in parentheses or square brackets as Settings > Units in says)."""
    from esdtools.core.unit_text import labelled
    return labelled(name, units)

def probe(d: LayerData, lon: float, lat: float) -> Optional[Tuple[float, Tuple[int, ...]]]:
    """(value, grid index) of the grid point nearest (lon, lat), or None.

    For a vector layer the value is the speed. The index is (j, i) on a grid
    and (k,) on an unstructured mesh, 0-based as in the file.
    """
    if d.z is None and d.u is None:
        return None
    lons, lats = np.asarray(d.lon), np.asarray(d.lat)
    if lons.ndim == 1 and lats.ndim == 1 and (d.grid == "regular" or lons.shape != lats.shape):
        idx = mesh.nearest_index(lons, lats, lon, lat, regular=True)
        # Off the edge of a regional grid: nothing there.
        step_x = float(np.median(np.abs(np.diff(lons)))) if lons.size > 1 else 360.0
        step_y = float(np.median(np.abs(np.diff(lats)))) if lats.size > 1 else 180.0
        if (abs(mesh.wrap180(lons[idx[1]] - lon)) > step_x
                or abs(lats[idx[0]] - lat) > step_y):
            return None
    else:
        units = d.probe_cache.get("unit")
        if units is None:
            # The points as unit vectors, float32 (half the memory; ample for
            # finding the nearest), shared by every time step on this grid.
            key = (mesh._grid_digest(lons), mesh._grid_digest(lats))
            units = _UNITS.get(key)
            if units is None:
                units = _UNITS.put(key, mesh._unit(lons.ravel(), lats.ravel())
                                   .astype(np.float32))
            d.probe_cache["unit"] = units
        target = mesh._unit(np.array([lon]), np.array([lat]))[0]
        dots = units @ target
        k = int(np.nanargmax(dots))
        # Farther than a few cells' worth from any point: off the data.
        if dots[k] < np.cos(np.deg2rad(5.0)):
            return None
        idx = tuple(int(v) for v in np.unravel_index(k, lons.shape)) if lons.ndim == 2 else (k,)
    # Only the one point is needed: a vector's speed there, not everywhere.
    if d.z is not None:
        value = float(np.asarray(d.z)[idx])
    else:
        value = float(np.hypot(np.asarray(d.u)[idx], np.asarray(d.v)[idx]))
    return value, idx


def _as_field(values) -> np.ndarray:
    """A field as floats: float32 stays float32 (preprocess.as_field)."""
    return preprocess.as_field(values)


def _horizontal(da, var: dm.VarInfo) -> np.ndarray:
    if var.grid == "unstructured":
        return _as_field(da.values).ravel()
    da = da.transpose(var.y_dim, var.x_dim)
    return _as_field(da.values)


def _coordinates(path: str, info, var: dm.VarInfo, first):
    """(lat, lon) of a slice, in degrees, a 2-D grid's in (y, x) order as its
    field is; a 2-D grid's whole coordinates kept (read-only) for the next step."""
    lat_c, lon_c = first[var.lat_name], first[var.lon_name]
    key = None
    if lat_c.ndim == 2 and var.grid == "curvilinear":
        try:
            whole = info.dataset[var.lat_name].shape == lat_c.shape \
                and info.dataset[var.lon_name].shape == lon_c.shape
        except (KeyError, AttributeError):
            whole = False
        if whole:
            key = (path, id(info.dataset), var.lat_name, var.lon_name, tuple(lat_c.shape),
                   tuple(str(d) for d in lat_c.dims), (var.y_dim, var.x_dim),
                   str(lat_c.attrs.get("units", "")), str(lon_c.attrs.get("units", "")))
            hit = _COORDS.get(key)
            if hit is not None:
                return hit
    lat = _degrees(lat_c.values, lat_c)
    lon = _degrees(lon_c.values, lon_c)
    if var.grid == "curvilinear" and lat.ndim == 2:
        # (y, x) order, as the field itself is transposed to.
        dims = tuple(str(d) for d in lat_c.dims)
        if dims == (var.x_dim, var.y_dim):
            lat, lon = lat.T, lon.T
    if key is not None:
        lat, lon = np.asarray(lat).view(), np.asarray(lon).view()
        lat.flags.writeable = lon.flags.writeable = False
        _COORDS.put(key, (lat, lon))
    return lat, lon


def _degrees(values, coord) -> np.ndarray:
    """Coordinates in degrees; ICON and some others store radians."""
    out = np.asarray(values, dtype=float)
    units = str(getattr(coord, "attrs", {}).get("units", "")).lower()
    if units.startswith("rad"):
        out = np.rad2deg(out)
    return out


#: Fields read once and asked for again, each the newest within a memory
#: budget and forgotten when their file is closed (core/lru.py): masks ...
from esdtools.core.lru import ByteLRU as _ByteLRU  # noqa: E402
_MASKS = _ByteLRU("masks", budget_mb=256, max_items=64)


def nearest_index(coords, values, periodic: bool = False) -> np.ndarray:
    """For each of `values`, the index of the nearest of `coords` (degrees;
    `periodic`: longitudes, the short way round): a sorted search rather
    than a scan of every coordinate for every value. Borrowed: the
    neighbours-of-the-insertion-point idea of numpy.searchsorted
    (https://numpy.org/doc/stable/reference/generated/numpy.searchsorted.html)."""
    c = np.asarray(coords, dtype=float).ravel()
    v = np.asarray(values, dtype=float).ravel()
    if periodic:
        c, v = mesh.wrap180(c), mesh.wrap180(v)
    order = np.argsort(c, kind="stable")
    s = c[order]
    pos = np.searchsorted(s, v)
    cand = [np.clip(pos - 1, 0, s.size - 1), np.clip(pos, 0, s.size - 1)]
    if periodic:                               # across the date line
        cand += [np.zeros_like(pos), np.full_like(pos, s.size - 1)]
    cand = np.stack(cand)
    diff = s[cand] - v[None, :]
    dist = np.abs(mesh.wrap180(diff) if periodic else diff)
    best = cand[np.argmin(dist, axis=0), np.arange(v.size)]
    return order[best]


def mask_selection(layer: dm.LayerSpec, var: dm.VarInfo, mvar: dm.VarInfo, same_file: bool,
                   p: Dict[str, Any]) -> Dict[str, int]:
    """Which slice of the mask variable to use.

    Time: with Sync time on, the layer's own timestep, when the mask's time
    axis is as long as the layer's; otherwise the timestep chosen for the
    mask. Level: the layer's, for a mask from the same file on the same axis.
    Anything else: its first index.
    """
    sel: Dict[str, int] = {}
    for dim in mvar.dims:
        if dim in (mvar.y_dim, mvar.x_dim):
            continue
        if dim == mvar.time_dim:
            n = mvar.size_of(dim)
            if p.get("mask_sync", True) and var.time_dim and n == var.size_of(var.time_dim):
                sel[dim] = int(layer.time_index)
            else:
                sel[dim] = min(max(int(p.get("mask_time") or 0), 0), max(n - 1, 0))
        elif same_file and dim == var.level_dim and layer.level_index is not None:
            sel[dim] = int(layer.level_index)
        else:
            sel[dim] = 0
    return sel


def mask_field(layer: dm.LayerSpec, store: dm.DatasetStore, var: dm.VarInfo,
               lon: np.ndarray, lat: np.ndarray, shape) -> Optional[np.ndarray]:
    """The layer's mask variable as a 2-D field on the layer's grid, or None.

    From the same file, the mask takes the layer's timestep and level when it
    has the same time or level axis; otherwise (and from another file) its
    first. A mask on a different regular grid is matched to the layer's grid
    point by point, by the nearest latitude and longitude.
    """
    p = preprocess.settings(layer.processing)
    name = p.get("mask_var")
    if not name:
        return None
    path = p.get("mask_file") or layer.path
    info = store.open(path)
    mvar = info.variables.get(name)
    if mvar is None:
        raise ValueError(f"no variable {name} in {path}")
    sel = mask_selection(layer, var, mvar, path == layer.path, p)
    key = (path, name, tuple(sorted(sel.items())), tuple(shape))
    hit = _MASKS.get(key)
    if hit is not None:
        return hit
    da = info.dataset[name].isel(sel)
    m = _horizontal(da, mvar)
    if m.shape != tuple(shape):
        # On a grid a little apart (staggered: x0, y0 beside the data's x1,
        # y1): put on the data's (core/stagger.py).
        moved = on_staggered_grid(m, da, mvar, store.open(layer.path), var, shape)
        if moved is not None:
            return _MASKS.put(key, moved)
    if m.shape != tuple(shape) and mvar.grid == "regular" and np.ndim(lon) == 1 \
            and np.ndim(lat) == 1 and (np.size(lat), np.size(lon)) == tuple(shape):
        mlat = _degrees(da[mvar.lat_name].values, da[mvar.lat_name])
        mlon = _degrees(da[mvar.lon_name].values, da[mvar.lon_name])
        j = nearest_index(mlat, lat)
        i = nearest_index(mlon, lon, periodic=True)
        m = m[np.ix_(j, i)]
    return _MASKS.put(key, m)


def on_staggered_grid(m: np.ndarray, da, mvar: dm.VarInfo, info: dm.DatasetInfo,
                      var: dm.VarInfo, shape) -> Optional[np.ndarray]:
    """A 2-D field `m` (`da`, variable `mvar`, (y, x)) put on the grid of
    `var` (in `info`) when its y and x are that grid's a little apart
    (core/stagger.py): linearly, or by the nearest point for categories (a
    mask's flags, a basin number). None when they aren't."""
    from esdtools.core import stagger
    ys, xs, yt, xt = mvar.y_dim, mvar.x_dim, var.y_dim, var.x_dim
    if not all((ys, xs, yt, xt)) or ys == xs or yt == xt or (ys, xs) == (yt, xt):
        return None
    try:
        src = {d: np.asarray(da[d].values, dtype=float) for d in (ys, xs)}
        dst = {d: np.asarray(info.dataset[d].values, dtype=float) for d in (yt, xt)}
    except Exception:                          # noqa: BLE001 - no coordinates: not paired
        return None
    plan = stagger.pairs((ys, xs), src, (yt, xt), dst)
    if plan != {ys: yt, xs: xt} and not (plan and set(plan.values()) <= {yt, xt}):
        return None
    axes = {0: (src[ys], dst[plan.get(ys, ys)] if ys in plan else src[ys]),
            1: (src[xs], dst[plan.get(xs, xs)] if xs in plan else src[xs])}
    nearest = stagger.categorical(getattr(da, "dtype", None),
                                  dict(getattr(da, "attrs", {}) or {}))
    out = stagger.regrid(np.asarray(m, dtype=float), axes, nearest=nearest)
    return out if out.shape == tuple(shape) else None


#: ... fields to subtract (Anomaly: Field) ...
_REFS = _ByteLRU("fields to subtract", budget_mb=256, max_items=64)


def reference_field(layer: dm.LayerSpec, store: dm.DatasetStore, var: dm.VarInfo,
                    lon: np.ndarray, lat: np.ndarray, shape
                    ) -> Tuple[np.ndarray, str, Optional[str]]:
    """(the field to subtract, on the layer's grid; what it is, in words; its
    units when it went through Pre-process steps of its own, else None), for
    Pre-process > Anomaly > Field. Its step is matched to the layer's
    timestep (core/reference.py); a reference on another regular grid is
    matched point by point by the nearest latitude and longitude.

    With steps of its own (units, masks, a time mean ...: "ref_processing"),
    the field is read and pre-processed just as a layer is (_prepare_layers,
    on a layer made for it: core/reference.reference_spec), and is then
    subtracted as it is."""
    from esdtools.core import reference as R
    p = preprocess.settings(layer.processing)
    path = p.get("ref_file") or layer.path
    name = p.get("ref_var") or layer.variable
    info, rinfo = store.open(layer.path), store.open(path)
    rvar = rinfo.variables.get(name)
    if rvar is None:
        raise ValueError(f"no variable {name} in {os.path.basename(path)}")
    if R.has_own_steps(p):
        return _processed_reference(layer, store, var, info, rinfo, rvar, p, lon, lat, shape)
    sel, how = R.selection(layer, var, info, rinfo, rvar, p.get("ref_match") or "auto")
    key = (path, name, tuple(sorted(sel.items())), tuple(shape))
    hit = _REFS.get(key)
    if hit is not None:
        return hit
    da = rinfo.dataset[name].isel(sel)
    m = _horizontal(da, rvar)
    if m.shape != tuple(shape):
        moved = on_staggered_grid(m, da, rvar, info, var, shape)   # (x0, y0 beside x1, y1)
        if moved is not None:
            return _REFS.put(key, (moved, how + ", put on the data's grid", None))
    if m.shape != tuple(shape) and rvar.grid == "regular" and np.ndim(lon) == 1 \
            and np.ndim(lat) == 1 and (np.size(lat), np.size(lon)) == tuple(shape):
        mlat = _degrees(da[rvar.lat_name].values, da[rvar.lat_name])
        mlon = _degrees(da[rvar.lon_name].values, da[rvar.lon_name])
        j = nearest_index(mlat, lat)
        i = nearest_index(mlon, lon, periodic=True)
        m = m[np.ix_(j, i)]
    return _REFS.put(key, (m, how, None))


def section_reference(layer: dm.LayerSpec, store: dm.DatasetStore, var: dm.VarInfo, shape
                      ) -> Tuple[np.ndarray, str, Optional[str]]:
    """reference_field for a section or Hovmöller: the field to subtract read
    along the same axes, as a layer of its own (core/reference.py,
    section_reference_spec), so a variable of any number of dimensions (5-D:
    the MOC's time, region, component, depth and latitude) is picked as the
    layer is. (field, how, its units after its own steps, or None)."""
    from esdtools.core import reference as R
    p = preprocess.settings(layer.processing)
    path = p.get("ref_file") or layer.path
    name = p.get("ref_var") or layer.variable
    info, rinfo = store.open(layer.path), store.open(path)
    rvar = rinfo.variables.get(name)
    if rvar is None:
        raise ValueError(f"no variable {name} in {os.path.basename(path)}")
    spec, how = R.section_reference_spec(layer, var, info, rinfo, rvar, p)
    key = ("section", _prepare_key(spec), tuple(shape))
    hit = _REFS.get(key)
    if hit is not None:
        return hit
    got, problems = _prepare_layers([spec], store)
    if not got or got[0].z is None:
        raise ValueError("; ".join(problems) or "it couldn't be read")
    m = _as_field(got[0].z)
    if m.shape != tuple(shape):
        raise ValueError(f"it is {m.shape} along the axes, the data {tuple(shape)}")
    own = R.has_own_steps(p)
    return _REFS.put(key, (m, how, (got[0].units or rvar.units or "") if own else None))


def _processed_reference(layer, store, var, info, rinfo, rvar, p, lon, lat, shape):
    """reference_field for a field with Pre-process steps of its own."""
    from esdtools.core import reference as R
    spec, how = R.reference_spec(layer, var, info, rinfo, rvar, p)
    key = ("processed", _prepare_key(spec), tuple(shape))
    hit = _REFS.get(key)
    if hit is not None:
        return hit
    got, problems = _prepare_layers([spec], store)
    if not got:
        raise ValueError("; ".join(problems) or "it couldn't be read")
    d = got[0]
    if d.z is None:
        raise ValueError("it isn't a field on a map")
    m = _as_field(d.z)                         # (float32 stays float32)
    if m.shape != tuple(shape):
        if not (np.ndim(d.lon) == 1 and np.ndim(d.lat) == 1 and np.ndim(lon) == 1
                and np.ndim(lat) == 1 and (np.size(lat), np.size(lon)) == tuple(shape)):
            raise ValueError(f"it is on another grid ({m.shape}, the data {tuple(shape)})")
        j = nearest_index(np.asarray(d.lat, float), lat)
        i = nearest_index(np.asarray(d.lon, float), lon, periodic=True)
        m = m[np.ix_(j, i)]
    steps = d.steps or R.describe_own_steps(p)
    if preprocess.settings(spec.processing).get("time_mean", "none") != "none":
        how = "its time mean"                  # (whatever the layer's timestep)
    how = f"{how}, after its own steps ({steps})" if steps else how
    return _REFS.put(key, (m, how, d.units or rvar.units or ""))


#: Sections' time means (the whole record read), kept: stepping through time
#: with "anomaly from the time mean" on would read the whole record every step.
_SECTION_MEANS: Dict[str, np.ndarray] = {}


def _section_time_mean(layer: dm.LayerSpec, store: dm.DatasetStore) -> np.ndarray:
    import copy
    same = copy.copy(layer)                   # the key of this layer at any step
    same.time_index = 0
    key = _prepare_key(same)
    hit = _SECTION_MEANS.get(key)
    if hit is None:
        hit = np.asarray(slicing.read(layer, store, time_mean_all=True).data.values, float)
        if len(_SECTION_MEANS) >= 8:
            _SECTION_MEANS.clear()
        _SECTION_MEANS[key] = hit
    return hit.copy()                         # (small: a section; the kept one stays as read)


def _prepare_section(index: int, layer: dm.LayerSpec, store: dm.DatasetStore,
                     info: dm.DatasetInfo, var: dm.VarInfo) -> LayerData:
    """A Section or Hovmöller layer: its field on the chosen axes (or a line),
    pre-processed (units, scale and offset, value cutoffs, the anomaly from
    the time mean; the spatial masks and anomalies are for maps)."""
    sl = slicing.read(layer, store)
    if not sl.axes:
        raise ValueError("every dimension is taken at one value or averaged: nothing is "
                         "left to draw along")
    z = np.asarray(sl.data.values, dtype=float)
    short = [d for d, n in zip(sl.axes, z.shape, strict=True) if n < 2]
    if len(sl.axes) == 2 and short:
        # (Contours and color meshes need at least two values along each axis.)
        raise ValueError(f"only one value of {short[0]} is left to draw along"
                         + (" (Where on the map crops it to a region: choose All, or "
                            "another axis)" if (layer.where or {}).get("mode") == "region"
                            else ""))
    xax = slicing.axis_for(info, var, sl.axes[-1], sl.data, layer.processing)
    yax = slicing.axis_for(info, var, sl.axes[0], sl.data, layer.processing) \
        if len(sl.axes) == 2 else None
    line = yax is None
    kind = "line" if line else ("filled" if layer.plot_type == "vector" else layer.plot_type)
    data = LayerData(index, kind, layer.name, xax.values,
                     yax.values if yax is not None else np.zeros(0), z=z,
                     view="line" if line else "section", xaxis=xax, yaxis=yax,
                     grid="section")
    p = preprocess.settings(layer.processing)
    units, done, problem = var.units, "", ""
    if preprocess.is_active(layer.processing):
        hint = "precipitation" if U.looks_like_precipitation(
            var.name, var.long_name, var.standard_name) else ""
        tmean, early = None, ""
        if p["anomaly"] == "time" and var.time_dim and var.time_dim not in sl.axes:
            tmean = _section_time_mean(layer, store)
        elif p["anomaly"] == "time" and var.time_dim:
            # Time along an axis (a Hovmöller, a time series): the mean along it.
            tmean = _time_mean_along(z, sl.axes.index(var.time_dim), info, var, p)
        elif p["anomaly"] in ("monthly", "seasonal") and var.time_dim:
            try:
                if var.time_dim in sl.axes:
                    # Time along an axis (a Hovmöller, a time series): every step
                    # minus its own month's mean.
                    tmean, z = _month_means_along(z, sl.axes.index(var.time_dim), info, var, p)
                else:
                    tmean = np.asarray(month_mean(layer, store).data.values, float)
            except Exception as exc:          # noqa: BLE001 - said under the plot
                early = (f"the {'seasonal' if p['anomaly'] == 'seasonal' else 'monthly'} "
                         f"climatology couldn't be worked out ({exc})")
        reference, ref_units = None, None
        if p["anomaly"] == "field":
            try:
                reference, _how, ref_units = section_reference(layer, store, var, np.shape(z))
            except Exception as exc:          # noqa: BLE001 - said under the plot
                early = early or f"the field to subtract couldn't be used ({exc})"
        data.z, units, done, problem = preprocess.apply(
            z, data.lon, data.lat, var.units, layer.processing, tmean, hint, spatial=False,
            reference=reference, reference_units=ref_units)
        problem = early or problem
    notes = list(sl.notes)
    if problem:
        notes.append(f"note: {problem}")
    data.units = units
    data.steps = ", ".join(x for x in (*sl.notes, done) if x)
    name = var.long_name or var.name
    tags = [t for t in done.split(", ") if t and not t.startswith("in ") and t != "rescaled"]
    if tags:
        name = f"{name}, {', '.join(tags)}"
    data.label = _labelled(name, units)
    data.label_name, data.label_units = name, units
    data.variable, data.long_name = var.name, var.long_name or var.name
    parts = []
    axes = set(sl.axes)
    if var.time_dim and var.time_dim not in axes and not any(
            n.startswith("time mean") or n.startswith(f"mean over {var.time_dim}") for n in notes):
        parts.append(info.time_labels(var.time_dim)[layer.time_index].text)
        data.date = parts[0]
    elif var.time_dim and var.time_dim not in axes:
        data.date = _time_span(layer, info, var, notes)
    for dim, pick in ((d, slicing.pick_for(layer, var, d)) for d in var.dims):
        if dim in axes or dim == var.time_dim or pick.get("how", "one") != "one":
            continue
        if dim in (var.y_dim, var.x_dim) and (layer.where or {}).get("mode", "pick") != "pick":
            continue
        labels = dm.dim_labels(info, var, dim, layer.processing)
        i = int(pick.get("index", 0))
        lab = labels[i] if 0 <= i < len(labels) else ""
        parts.append(f"{dim} {lab or int(pick.get('index', 0)) + 1}")
    data.when = ", ".join(parts + notes)
    data.settings = settings_for(kind, layer.settings)
    if line:
        data.err_candidates = error_candidates(info, var)
        _line_error(index, layer, store, info, var, data)
    return data


#: Names that say a variable is another's error, or its low and high values
#: (the Error bars card offers them first): temp_err, temp_sd, temp_lo ...
ERR_WORDS = ("err", "error", "sd", "std", "stdev", "se", "sem", "unc", "uncertainty", "ci",
             "spread", "sigma")
LO_WORDS = ("lo", "low", "lower", "min", "q05", "p05", "p5", "p10", "q10", "q25", "p25")
HI_WORDS = ("hi", "high", "upper", "max", "q95", "p95", "p90", "q90", "q75", "p75")


def error_candidates(info, var) -> List[str]:
    """The file's other variables with `var`'s dimensions (one could be its
    error, or its low and high values), the likeliest first."""
    out = [n for n, v in info.variables.items()
           if n != var.name and tuple(getattr(v, "dims", ())) == tuple(var.dims)]
    stem = var.name.lower()

    def rank(name: str) -> tuple:
        low = name.lower()
        tail = low[len(stem):].strip("_- ") if low.startswith(stem) else ""
        known = tail in ERR_WORDS + LO_WORDS + HI_WORDS
        return (0 if known else 1 if low.startswith(stem) else 2, name)
    return sorted(out, key=rank)


def guess_error(var_name: str, candidates: Sequence[str]) -> Dict[str, str]:
    """{"err_var": ...} or {"err_lo": ..., "err_hi": ...} from the names alone
    (temp_err; temp_lo and temp_hi), else {}."""
    stem = var_name.lower()

    def tail(name: str) -> str:
        low = name.lower()
        return low[len(stem):].strip("_- ") if low.startswith(stem) else ""
    lo = next((c for c in candidates if tail(c) in LO_WORDS), "")
    hi = next((c for c in candidates if tail(c) in HI_WORDS), "")
    if lo and hi:
        return {"err_lo": lo, "err_hi": hi}
    pm = next((c for c in candidates if tail(c) in ERR_WORDS), "")
    return {"err_var": pm} if pm else {}


def _line_error(index: int, layer: dm.LayerSpec, store: dm.DatasetStore, info, var,
                data: "LayerData") -> None:
    """A line's error bars (Error bars card): (low, high) along it, in data.err.

    Taken as distances from the line, in the file's units (± the error
    variable; or the line's own values minus the low ones, the high minus
    the line's), then scaled as Pre-process › Units scales the line: an
    anomaly or a units offset moves the line, not how far its error reaches."""
    import copy as _copy
    s = data.settings or {}
    mode = s.get("err_mode")
    if mode not in ("pm", "bounds"):
        return
    names = [s.get("err_var")] if mode == "pm" else [s.get("err_lo"), s.get("err_hi")]
    if not all(names):
        data.err_note = "choose the variable that gives the error"
        return
    missing = [n for n in names if n not in info.variables]
    if missing:
        data.err_note = f"there is no variable {missing[0]} in this file"
        return
    if any(tuple(info.variables[n].dims) != tuple(var.dims) for n in names):
        data.err_note = f"{names[0]} hasn't the same dimensions as {var.name}"
        return

    def raw(name: str) -> np.ndarray:
        spec = _copy.deepcopy(layer)
        spec.variable = name
        spec.processing = {}
        spec.settings = {}
        return np.asarray(_prepare_section(index, spec, store, info, info.variables[name]).z,
                          dtype=float)
    try:
        base = raw(var.name)
        if mode == "pm":
            e = np.abs(raw(names[0]))
            below, above = e, e
        else:
            below, above = base - raw(names[0]), raw(names[1]) - base
    except Exception as exc:                   # noqa: BLE001 - said on the card
        data.err_note = f"the error couldn't be read ({exc})"
        return
    z = np.asarray(data.z, dtype=float)
    if below.shape != z.shape:
        data.err_note = ("the error can't follow Pre-process › Averages (the line has "
                         "other steps than its error): switch them off to see it")
        return
    scale = 1.0
    if preprocess.is_active(layer.processing):
        scale = abs(float(preprocess.unit_map(var.units, preprocess.settings(
            layer.processing))[0] or 1.0))
    data.err = (z - below * scale, z + above * scale)


#: The dots' own settings that need another variable read (render/fields.py).
DOT_VARS = ("dot_size_var", "dot_filter_var")
#: dot_size_var for the dots sized by the layer's own values (what it draws).
DOT_SELF = "@layer"


def dots_wanted(layer: dm.LayerSpec) -> bool:
    s = layer.settings or {}
    return (layer.view == "map" and layer.plot_type == "gridded"
            and s.get("cells") == "dots")


def dot_candidates(info, var) -> List[str]:
    """The variables a dots layer can be sized or filtered by: numbers of the
    same file on the same points (a station's record length, elevation ...)."""
    horiz = [d for d in dict.fromkeys((var.y_dim, var.x_dim)) if d]
    out = []
    for name, other in info.variables.items():
        if name == var.name or not other.plottable:
            continue
        if all(d in other.dims for d in horiz):
            out.append(name)
    return out


def _dot_values(index: int, layer: dm.LayerSpec, store: dm.DatasetStore, info, var,
                data: "LayerData") -> None:
    """A dots layer's other variables (size, filter) and names, in data."""
    import copy as _copy
    s = layer.settings or {}
    shape = np.shape(data.z)
    notes = []
    data.dot_candidates = dot_candidates(info, var)
    for key, attr in (("dot_size_var", "dot_size_values"),
                      ("dot_filter_var", "dot_filter_values")):
        name = str(s.get(key) or "")
        if not name:
            continue
        if name == DOT_SELF and key == "dot_size_var":
            # The values the layer draws (after Pre-process), as its colors are.
            data.dot_size_values = np.ma.filled(np.ma.asarray(data.z, dtype=float), np.nan)
            units = getattr(data, "units", "") or var.units
            data.dot_size_label = f"{var.name} ({units})" if units else var.name
            continue
        if name not in info.variables:
            notes.append(f"there is no variable {name} in this file")
            continue
        spec = _copy.deepcopy(layer)
        spec.variable, spec.processing, spec.settings = name, {}, {}
        spec.plot_type, spec.v_variable = "gridded", ""
        try:
            got, problems = _prepare_layers([spec], store)
            if problems or not got:
                raise ValueError("; ".join(problems) or "nothing read")
            values = np.ma.filled(np.ma.asarray(got[0].z, dtype=float), np.nan)
        except Exception as exc:               # noqa: BLE001 - said on the card
            notes.append(f"{name} couldn't be read ({exc})")
            continue
        if values.shape != shape:
            notes.append(f"{name} isn't on the same points as {var.name}")
            continue
        setattr(data, attr, values)
        if key == "dot_size_var":
            units = info.variables[name].units
            data.dot_size_label = f"{name} ({units})" if units else name
    names = dm.point_names(info, var, int(np.size(data.z)))
    if names is not None and names.shape == (int(np.size(data.z)),):
        data.dot_names = names.reshape(shape)
    data.dot_note = "; ".join(notes)


def _time_span(layer: dm.LayerSpec, info, var: dm.VarInfo, notes) -> str:
    """{date} for a layer averaged over time: the first and last steps
    averaged ("0250-01-15 to 0250-12-15"), else what the mean says."""
    try:
        labels = [t.text for t in info.time_labels(var.time_dim)]
        n = len(labels)
        pick = slicing.pick_for(layer, var, var.time_dim)
        p = preprocess.settings(layer.processing)
        if p.get("time_mean", "none") != "none":
            idx, _what = slicing.time_steps(layer, var, info, p)
        elif pick.get("how") == "all":
            idx = list(range(n))
        elif pick.get("how") == "mean":
            a, b = int(pick.get("start", 0)), int(pick.get("stop", n - 1))
            idx = list(range(max(0, min(a, b)), min(n - 1, max(a, b)) + 1))
        else:
            idx = []
        if idx:
            first, last = labels[min(idx)], labels[max(idx)]
            return first if first == last else f"{first} to {last}"
    except Exception:                          # noqa: BLE001 - what the mean says, then
        pass
    note = next((n for n in notes if n.startswith("time mean")
                 or n.startswith(f"mean over {var.time_dim}")), "")
    return note.split(",")[0]


#: ... and monthly means (a JSON key that names the file).
_MONTH_MEANS = _ByteLRU("monthly means", budget_mb=512, max_items=48)
#: A curvilinear grid's 2-D latitude and longitude, read once (_coordinates):
#: xarray keeps only 1-D coordinates in memory, so every step read them again.
_COORDS = _ByteLRU("coordinates", budget_mb=256, max_items=8)
#: A cached time mean or climatology as the map's field (lat, lon; in the
#: data's own type), made once rather than on every step: (the mean, its field).
_MEAN_FIELDS = _ByteLRU("mean fields", budget_mb=512, max_items=16)


def _mean_field(path: str, da, var: dm.VarInfo, like) -> np.ndarray:
    """The mean `da` (time_mean_slice's, month_mean's: the same object while
    it is cached) as a horizontal field in `like`'s type. Read-only: shared
    by every step that subtracts it."""
    dtype = np.asarray(like).dtype if like is not None else None
    key = (path, id(da), var.y_dim, var.x_dim, var.grid, str(dtype))
    hit = _MEAN_FIELDS.get(key)
    if hit is None or hit[0] is not da:
        field = _horizontal(da, var)
        if dtype is not None and dtype.kind == "f":
            field = field.astype(dtype, copy=False)
        field = np.asarray(field).view()       # (read-only itself, not the mean it views)
        field.flags.writeable = False
        hit = _MEAN_FIELDS.put(key, (da, field))
    return hit[1]


def _time_mean_along(z: np.ndarray, axis: int, info, var, p) -> np.ndarray:
    """For data with time along `axis`: its mean along that axis, the same
    shape as z (the anomaly from the time mean). With every step there, the
    mean over the anomaly's base period, each step weighed as Anomaly ›
    Weights says (as on a map); after a time mean (one value a year, say),
    the mean of what is shown, each value the same."""
    zt = np.moveaxis(np.asarray(z, float), axis, 0)
    n = var.size_of(var.time_dim)
    idx = list(range(zt.shape[0]))
    w = np.ones(len(idx))
    if zt.shape[0] == n:
        a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
        idx = list(range(a, b + 1))
        w = np.ones(len(idx))
        if (p.get("anom_weights") or "length") == "length":
            try:
                w = np.asarray(slicing.time_weights(info, var, idx, "length")[0], float)
            except Exception:                  # noqa: BLE001 - each step the same
                w = np.ones(len(idx))
    part = zt[idx]
    shape = (len(idx),) + (1,) * (part.ndim - 1)
    ok = np.isfinite(part)
    wb = np.where(ok, w.reshape(shape), 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(wb.sum(axis=0) > 0,
                        np.nansum(np.where(ok, part, 0.0) * wb, axis=0) / wb.sum(axis=0), np.nan)
    return np.moveaxis(np.broadcast_to(mean, zt.shape), 0, axis)


def _month_means_along(z: np.ndarray, axis: int, info, var, p) -> Tuple[np.ndarray, np.ndarray]:
    """For data with time along `axis`: (each step's month's mean over the
    anomaly's base period, or its season's for the seasonal anomaly, the same
    shape as z; z with the steps outside the chosen months left out)."""
    months = slicing.step_months(info, var)
    if months is None:
        raise ValueError("the times aren't dates, so the months aren't known")
    n = len(months)
    if z.shape[axis] != n:
        raise ValueError("only part of the time axis is here")
    a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
    zt = np.moveaxis(np.asarray(z, float), axis, 0)
    clim = np.full_like(zt, np.nan)
    with np.errstate(invalid="ignore"), __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore", RuntimeWarning)
        groups = np.array([slicing.anomaly_group(int(m), p) for m in months], dtype=object)
        for g in dict.fromkeys(groups.tolist()):
            same = groups == g
            base = [i for i in range(a, b + 1) if same[i]]
            if base and same.any():
                clim[same] = np.nanmean(zt[base], axis=0)
    chosen = {int(m) for m in (p.get("anom_months") or range(1, 13))}
    if len(chosen) < 12:
        zt = np.where(np.isin(months, list(chosen)).reshape((n,) + (1,) * (zt.ndim - 1)),
                      zt, np.nan)
    return np.moveaxis(clim, 0, axis), np.moveaxis(zt, 0, axis)


def month_mean(layer: dm.LayerSpec, store: dm.DatasetStore):
    """The climatology the monthly anomaly takes away. Without a time mean:
    the mean of the layer's step's month over the anomaly's base period
    (slicing.read, month_mean). With a time mean on Averages: the mean of
    the anomaly's chosen months over the base period (slicing.read,
    clim_mean), e.g. a DJF mean minus the JJA climatology. Remembered, so
    stepping through the years reads each month's steps once."""
    import dataclasses
    import json
    info = store.open(layer.path)
    var = info.variables[layer.variable]
    p = preprocess.settings(layer.processing)
    months = slicing.step_months(info, var)
    if months is None:
        raise ValueError("the times aren't dates, so the months aren't known")
    i = min(max(int(layer.time_index), 0), len(months) - 1)
    clim = p.get("time_mean", "none") != "none"
    which = ({"clim": slicing.anomaly_months(p)} if clim
             else {"m": slicing.anomaly_group(int(months[i]), p)})
    which["w"] = p.get("anom_weights") or "length"      # Anomaly > Weights
    key = json.dumps({"path": layer.path, "v": layer.variable, **which,
                      "a": p.get("anom_start"), "b": p.get("anom_stop"),
                      "l": layer.level_index, "view": layer.view, "axes": layer.axes,
                      "picks": {d: v for d, v in (layer.picks or {}).items()
                                if d != var.time_dim},
                      "where": layer.where, "zonal": p.get("zonal_mean"),
                      "region": [p.get(k) for k in ("region_on", "region_keep", "region_shapes",
                                                    "region_lat0",
                                                    "region_lat1", "region_lon0",
                                                    "region_lon1")]},
                     sort_keys=True, default=str)
    hit = _MONTH_MEANS.get(key)
    if hit is None:
        plain = dataclasses.replace(layer, time_blend=None)
        sl = (slicing.read(plain, store, clim_mean=True) if clim
              else slicing.read(plain, store, month_mean=True))
        sl.data = sl.data.load() if hasattr(sl.data, "load") else sl.data
        hit = _MONTH_MEANS.put(key, sl)
    return hit


#: Significance tests (core/significance.py), remembered: stepping back to a
#: step, or restyling, doesn't read the base period again.
_SIGNIFICANCE = _ByteLRU("significance", budget_mb=256, max_items=24)


def _significance(data: "LayerData", layer: dm.LayerSpec, store: dm.DatasetStore,
                  var: dm.VarInfo, info, problems: List[str]) -> None:
    """Pre-process > Anomaly > Significance: the p-value at each point of
    the layer's anomaly, onto `data` (pvalue, sig); a problem said when the
    test can't be done."""
    import json
    from esdtools.core import significance as sig
    p = preprocess.settings(layer.processing)
    if sig.level(p) is None or data.z is None:
        return
    # (Year by year: each year its own test, as each step without a time mean.)
    timed = p.get("time_mean", "none") not in ("none", "yearly")
    sel = dm.selection_for(layer, var)
    sel.pop(var.time_dim, None)
    key = json.dumps({"path": layer.path, "v": layer.variable, "sel": sel,
                      "p": layer.processing, "t": None if timed else int(layer.time_index)},
                     sort_keys=True, default=str)
    hit = _SIGNIFICANCE.get(key)
    if hit is None:
        try:
            with perf.step(f"significance: {layer.name}"):
                hit = sig.test(layer, store, var, info, p, np.shape(data.z), _horizontal)
        except Exception as exc:              # noqa: BLE001 - said, the layer drawn
            problems.append(f"{layer.name}: no significance test ({exc})")
            return
        _SIGNIFICANCE.put(key, hit)
    data.pvalue, data.sig = hit.pvalue, hit


def _blend_of(layer: dm.LayerSpec) -> Optional[list]:
    """The layer's time blend ([step, other step, weight, time]) while it
    still belongs to its current step, else None (see timeline.aligned)."""
    b = getattr(layer, "time_blend", None)
    if isinstance(b, (list, tuple)) and len(b) >= 3 and int(b[0]) == int(layer.time_index):
        try:
            w = float(b[2])
        except (TypeError, ValueError):
            return None
        return list(b) if 0.0 < w < 1.0 else None
    return None


def _blend_in(layer: dm.LayerSpec, store: dm.DatasetStore, var: dm.VarInfo, blend,
              first, picked):
    """The field (or the two components) blended linearly in time with the
    other step: (1 - w) * this step + w * the next."""
    import dataclasses
    other = dataclasses.replace(layer, time_index=int(blend[1]), time_blend=None)
    w = float(blend[2])
    a = slicing.read(other, store).data
    if isinstance(picked, tuple):
        b = slicing.read(other, store, layer.v_variable).data
        return ((1.0 - w) * _horizontal(picked[0], var) + w * _horizontal(a, var),
                (1.0 - w) * _horizontal(picked[1], var) + w * _horizontal(b, var))
    return (1.0 - w) * _horizontal(first, var) + w * _horizontal(a, var)


#: The plot's layers by uid, as last read (_prepare_layers): what a layer's
#: Mask › Filter from a layer looks up (layer_filter), and what its keys
#: include, so a change to that layer reads this one again too.
_LAYERS: Dict[str, dm.LayerSpec] = {}


def know_layers(layers: Sequence[dm.LayerSpec]) -> None:
    """Remember the plot's layers by uid (for Filter from a layer)."""
    for layer in layers:
        uid = getattr(layer, "uid", "")
        if uid:
            _LAYERS[uid] = layer


def _filter_source(layer: dm.LayerSpec, seen=()) -> Any:
    """What the layer a layer filters by reads and how it masks (for keys),
    or None (no filter from a layer)."""
    uid = (layer.processing or {}).get("mask_layer")
    if not uid:
        return None
    ref = _LAYERS.get(uid)
    if ref is None or uid in seen:
        return {"missing": uid}
    return {"path": ref.path, "variable": ref.variable, "v": ref.v_variable,
            "kind": ref.plot_type, "t": ref.time_index, "tb": _blend_of(ref),
            "l": ref.level_index, "processing": ref.processing, "picks": ref.picks,
            "taxis": dm.time_axis_key(ref.path), "fx": dm.formula_key(ref.path),
            "filter": _filter_source(ref, (*seen, layer.uid))}


def layer_filter(layer: dm.LayerSpec, store: dm.DatasetStore, shape,
                 seen=()) -> Optional[np.ndarray]:
    """Mask › Filter from a layer: True where the layer `layer` filters by
    keeps a point with its own masks (value range, mask variable, region,
    its own filter from a layer), on its data at its own time step; None
    with no filter from a layer. A vector layer's value range is of its speed."""
    uid = (layer.processing or {}).get("mask_layer")
    if not uid:
        return None
    ref = _LAYERS.get(uid)
    if ref is None:
        raise ValueError("the layer it filters by isn't in the plot any more")
    if uid == layer.uid or uid in seen:
        raise ValueError("the layers filter each other in a circle")
    if ref.combine or dm.layer_problems(ref, store):
        raise ValueError(f"{ref.name} isn't ready to filter by")
    if ref.view != "map":
        raise ValueError(f"{ref.name} isn't a map")
    import json
    key = ("filter", json.dumps(_filter_source(layer, seen), sort_keys=True, default=str),
           tuple(shape))
    hit = _MASKS.get(key)
    if hit is not None:
        return hit
    info = store.get(ref.path)
    var = info.variables[ref.variable]
    first = slicing.read(ref, store).data
    lat, lon = _coordinates(ref.path, info, var, first)
    z = _horizontal(first, var)
    if ref.plot_type == "vector" and ref.v_variable:
        z = np.hypot(z, _horizontal(slicing.read(ref, store, ref.v_variable).data, var))
    p = preprocess.settings(ref.processing)
    mask = mask_field(ref, store, var, lon, lat, np.shape(z)) if p.get("mask_var") else None
    inner = layer_filter(ref, store, np.shape(z), (*seen, layer.uid))
    hint = "precipitation" if U.looks_like_precipitation(
        var.name, var.long_name, var.standard_name) else ""
    keep = preprocess.mask_keep(z, lon, lat, var.units, ref.processing, hint, mask=mask,
                                layer_keep=inner)
    if keep is None:
        keep = np.ones(np.shape(z), dtype=bool)      # (no masks: it keeps everything)
    if np.shape(keep) != tuple(shape):
        raise ValueError(f"{ref.name} is on a different grid {np.shape(keep)} from this "
                         f"layer's {tuple(shape)}")
    return _MASKS.put(key, np.asarray(keep, dtype=bool))


def _prepare_key(layer: dm.LayerSpec) -> str:
    import json
    return json.dumps({"path": layer.path, "variable": layer.variable,
                       "v": layer.v_variable if layer.plot_type == "vector" else "",
                       "t": layer.time_index, "tb": _blend_of(layer), "l": layer.level_index,
                       "kind": layer.plot_type if layer.plot_type == "vector" else "field",
                       "processing": layer.processing, "view": layer.view,
                       "grid": getattr(layer, "grid_file", ""),
                       "axes": layer.axes, "picks": layer.picks, "where": layer.where,
                       # The file's time axis (bounds switched, dates moved) since.
                       "taxis": dm.time_axis_key(layer.path),
                       # Its formulas (changed since: read again).
                       "fx": dm.formula_key(layer.path),
                       # The layer it filters by (changed since: read again).
                       "filter": _filter_source(layer),
                       # A line's error bars: from which variables (read with it).
                       "err": [(layer.settings or {}).get(k) for k in
                               ("err_mode", "err_var", "err_lo", "err_hi")],
                       # Dots: sized or filtered by which variables (read with it).
                       "dots": [(layer.settings or {}).get(k) for k in DOT_VARS]
                       if dots_wanted(layer) else None},
                      sort_keys=True, default=str)


def hold_key(layer: dm.LayerSpec) -> str:
    """What a layer shows, apart from its time step: a color range held while
    stepping through time (Hold colors) belongs to this. Change the file,
    variable, level or any pre-processing (units, scale, anomaly, ...) and
    the held range no longer applies."""
    import json
    return json.dumps({"path": layer.path, "variable": layer.variable,
                       "v": layer.v_variable if layer.plot_type == "vector" else "",
                       "l": layer.level_index, "processing": layer.processing,
                       "view": layer.view, "axes": layer.axes, "picks": layer.picks,
                       "where": layer.where, "fx": dm.formula_key(layer.path),
                       "filter": _filter_source(layer)},
                      sort_keys=True, default=str)


def prepare_layers(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore,
                   cache: Optional[Dict[str, "LayerData"]] = None,
                   hidden: Optional[Dict[int, "LayerData"]] = None,
                   skip_hidden: bool = False,
                   title: str = "read data") -> Tuple[List[LayerData], List[str]]:
    """Read every ready layer's slice (see _prepare_layers), timed (under
    `title` in the timing log: "read ahead" for a step read before it's
    asked for)."""
    with perf.job(title):
        return _prepare_layers(layers, store, cache, hidden, skip_hidden)


def needed_now(layers: Sequence[dm.LayerSpec]) -> set:
    """The positions of the layers a shown formula of layers is made from:
    read at the step shown even when they are hidden themselves."""
    by_uid = {spec.uid: i for i, spec in enumerate(layers) if getattr(spec, "uid", "")}
    need = set()
    for spec in layers:
        if spec.combine and spec.visible:
            need |= {by_uid[u] for u in (spec.combine.get("refs") or {}).values()
                     if u in by_uid}
    return need


def kept_while_hidden(index: int, layer: dm.LayerSpec, hidden: Optional[Dict[int, "LayerData"]],
                      needed: set) -> Optional["LayerData"]:
    """A hidden layer's earlier data (another step's, say), when it still
    shows the same thing apart from the step: used instead of reading it."""
    if hidden is None or layer.visible or index in needed:
        return None
    old = hidden.get(index)
    if old is None or not old.held_key or old.held_key != hold_key(layer):
        return None
    return old


def fresh_label(data: "LayerData") -> None:
    """The label made again with Settings > Tidy units and Units in as they
    are now: data read before (kept so it isn't read again) keeps the name
    and units, not how they were written then."""
    for d in (data, getattr(data, "full", None)):
        if d is not None and d.label_name:
            d.label = _labelled(d.label_name, d.label_units)


def _reused(old: "LayerData", index: int, layer: dm.LayerSpec) -> "LayerData":
    """Data read before, for this layer as it is set now (its name, kind, style)."""
    import dataclasses
    kind = "vector" if old.kind == "vector" else "line" if old.view == "line" \
        else layer.plot_type
    data = dataclasses.replace(old, index=index, kind=kind, name=layer.name,
                               vector_style=layer.vector_style)
    data.settings = layer_settings(data, layer.settings)
    return data


def _prepare_layers(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore,
                    cache: Optional[Dict[str, "LayerData"]] = None,
                    hidden: Optional[Dict[int, "LayerData"]] = None,
                    skip_hidden: bool = False) -> Tuple[List[LayerData], List[str]]:
    """Read every ready layer's slice. Returns (data, problems).

    With a `cache` (a dict the caller keeps), a layer whose data, timestep,
    level and pre-processing haven't changed is not read again: going back and
    forth between the pages, or restyling, costs nothing. Its triangle meshes
    are kept too.

    Layers switched off aren't read with `hidden` (their data as shown last,
    by position: the Plot page's) when that data still shows the same thing
    apart from the step: it is used as it is, marked `stale`, and the layer is
    read when it is shown again. With `skip_hidden` they are left out (a
    movie). Either way a layer a shown formula of layers is made from is read.
    """
    out: List[LayerData] = []
    problems: List[str] = []
    used = set()
    register = getattr(store, "register_formulas", None)
    combined: List[int] = []
    needed = needed_now(layers) if (hidden is not None or skip_hidden) else set()
    know_layers(layers)
    for index, layer in enumerate(layers):
        if layer.combine:
            combined.append(index)             # made from the others, once they're read
            continue
        if layer.formulas and register is not None:
            problems += [f"{layer.name}: the formula {p}" for p in
                         register(layer.path, layer.formulas)]
        # Load Data › Grid file: the mesh's cells from another file.
        want_grid = str(getattr(layer, "grid_file", "") or "")
        have = store.get(layer.path)
        if have is not None and want_grid and want_grid != (getattr(have, "grid_file", "")
                                                            or ""):
            from esdtools.core import grid_file as _gf
            try:
                _gf.attach(have, want_grid)
            except Exception as exc:           # noqa: BLE001 - without it, said
                problems.append(f"{layer.name}: the grid file wasn't used ({exc})")
        if dm.layer_problems(layer, store):
            continue
        if skip_hidden and not layer.visible and index not in needed:
            continue
        # Pre-process › Coordinates: the file's latitude and longitude in radians.
        if (layer.processing or {}).get("coords_radians") is not None:
            from esdtools.core.steps import coords as _coords
            try:
                _coords.match_file(layer, store.get(layer.path))
            except Exception:                  # noqa: BLE001 - read as the file says
                pass
        # Pre-process › Coordinates: another latitude and longitude of the file.
        if (layer.processing or {}).get("coords_lat") is not None:
            from esdtools.core.steps import coords as _coords
            try:
                _coords.match_coords(layer, store.get(layer.path))
            except Exception:                  # noqa: BLE001 - its own coordinates then
                pass
        key = _prepare_key(layer)
        if cache is not None and key in cache:
            data = _reused(cache[key], index, layer)
            data.stale = False
            used.add(key)
            out.append(data)
            continue
        old = kept_while_hidden(index, layer, hidden, needed)
        if old is not None:
            data = _reused(old, index, layer)
            data.stale = old.read_key != key
            out.append(data)
            continue
        t_read = time.perf_counter()
        info = store.get(layer.path)
        var = info.variables[layer.variable]
        if layer.view in ("section", "hovmoller"):
            try:
                data = _prepare_section(index, layer, store, info, var)
            except Exception as exc:          # noqa: BLE001 - reported, not fatal
                problems.append(f"{layer.name}: couldn't read {layer.variable} ({exc})")
                continue
            data.read_key, data.held_key = key, hold_key(layer)
            out.append(data)
            timing = perf.current()
            if timing is not None:
                timing.add(f"read: {layer.name} ({layer.variable})", time.perf_counter() - t_read)
            if cache is not None:
                cache[key] = data
                used.add(key)
            continue
        notes: List[str] = []
        timing = perf.current()
        if timing is not None:          # (the total first, its parts under it)
            timing.add(f"read: {layer.name} ({layer.variable})", 0.0)
        try:
            # (each part timed on its own: where a slow read spends its time)
            with perf.step(f"  {layer.name}: pick the slice"):
                sl = slicing.read(layer, store)
                notes = sl.notes
                picked = sl.data
                if layer.plot_type == "vector":
                    picked = (picked, slicing.read(layer, store, layer.v_variable).data)
            first = picked[0] if isinstance(picked, tuple) else picked
            with perf.step(f"  {layer.name}: latitude and longitude"):
                lat, lon = _coordinates(layer.path, info, var, first)
            blend = _blend_of(layer)
            if isinstance(picked, tuple):
                if blend is not None:
                    u, v = _blend_in(layer, store, var, blend, first, picked)
                else:
                    with perf.step(f"  {layer.name}: the values (u and v)"):
                        u, v = (_horizontal(a, var) for a in picked)
                data = LayerData(index, "vector", layer.name, lon, lat, u=u, v=v,
                                 vector_style=layer.vector_style)
            else:
                with perf.step(f"  {layer.name}: the values"):
                    z = (_blend_in(layer, store, var, blend, first, picked)
                         if blend is not None else _horizontal(picked, var))
                data = LayerData(index, layer.plot_type, layer.name, lon, lat, z=z)
        except Exception as exc:              # noqa: BLE001 - reported, not fatal
            problems.append(f"{layer.name}: couldn't read {layer.variable} ({exc})")
            continue

        name = var.long_name or var.name
        units, done = var.units, ""
        t_pre = time.perf_counter()
        if preprocess.is_active(layer.processing):
            hint = "precipitation" if U.looks_like_precipitation(
                var.name, var.long_name, var.standard_name) else ""
            try:
                shape = np.shape(data.z if data.z is not None else data.u)
                mask = None
                if preprocess.settings(layer.processing).get("mask_var"):
                    try:
                        mask = mask_field(layer, store, var, data.lon, data.lat, shape)
                    except Exception as exc:  # noqa: BLE001 - reported below
                        problems.append(f"{layer.name}: mask not used ({exc})")
                layer_keep = None
                if preprocess.settings(layer.processing).get("mask_layer") \
                        and layer.view == "map":
                    try:
                        layer_keep = layer_filter(layer, store, shape)
                    except Exception as exc:  # noqa: BLE001 - reported below
                        problems.append(f"{layer.name}: filter from a layer not used ({exc})")
                if data.kind == "vector":
                    data.u, data.v, units, done, problem = preprocess.apply_vector(
                        data.u, data.v, data.lon, data.lat, var.units, layer.processing, hint,
                        mask=mask, layer_keep=layer_keep)
                else:
                    tmean = None
                    pp = preprocess.settings(layer.processing)
                    if pp["anomaly"] == "time":
                        mean_da = dm.time_mean_slice(layer, store)
                        tmean = (_mean_field(layer.path, mean_da, var, data.z)
                                 if mean_da is not None else None)
                    elif pp["anomaly"] in ("monthly", "seasonal") and var.time_dim:
                        try:
                            tmean = _mean_field(layer.path, month_mean(layer, store).data,
                                                var, data.z)
                        except Exception as exc:  # noqa: BLE001 - reported below
                            problems.append(f"{layer.name}: monthly climatology not used ({exc})")
                    area = None
                    if preprocess.settings(layer.processing)["anomaly"] == "global":
                        a = slicing.find_area(info, var.name, [d for d in dict.fromkeys(
                            (var.y_dim, var.x_dim)) if d])
                        area = np.asarray(a.values, float) if a is not None else None
                    reference, ref_units = None, None
                    if preprocess.settings(layer.processing)["anomaly"] == "field":
                        try:
                            reference, _how, ref_units = reference_field(
                                layer, store, var, data.lon, data.lat, np.shape(data.z))
                        except Exception as exc:  # noqa: BLE001 - reported below
                            problems.append(f"{layer.name}: field to subtract not used ({exc})")
                    data.z, units, done, problem = preprocess.apply(
                        data.z, data.lon, data.lat, var.units, layer.processing, tmean, hint,
                        mask=mask, area=area, reference=reference, reference_units=ref_units,
                        layer_keep=layer_keep)
                    if layer.view == "map":
                        _significance(data, layer, store, var, info, problems)
            except Exception as exc:          # noqa: BLE001 - reported, the raw data drawn
                problem = f"pre-processing failed ({exc})"
            if problem:
                problems.append(f"{layer.name}: {problem}")
        if preprocess.settings(layer.processing).get("rank") and data.kind != "vector" \
                and layer.view == "map" and var.time_dim:
            # Averages › Rank among the years (core/ranks.py): the step's place
            # among the same time of every year, 1 = the highest on record.
            try:
                from esdtools.core import ranks
                rank, valid, words = ranks.rank_field(layer, store)
                if np.shape(rank) != np.shape(data.z):
                    raise ValueError(f"its grid {np.shape(rank)} isn't the map's "
                                     f"{np.shape(data.z)}")
                shown = np.ma.filled(np.ma.asarray(data.z, dtype=float), np.nan)
                data.z = np.where(np.isfinite(shown), rank, np.nan)
                data.rank_valid = valid
                p_rank = preprocess.settings(layer.processing)
                if p_rank.get("rank_records"):
                    data.z = ranks.records_only(data.z, valid)
                    done = ", ".join(x for x in (done, "records only") if x)
                if p_rank.get("rank_colors", True) and data.kind in ("filled", "gridded"):
                    # The record colors (core/ranks.record_style), over the layer's own.
                    from esdtools.core import units as _U
                    quantity = "precipitation" if _U.looks_like_precipitation(
                        var.name, var.long_name, var.standard_name) else ""
                    key = _U.recognise(var.units or "", quantity) or ""
                    unit = _U.UNITS.get(key)
                    if not quantity and unit is not None:
                        quantity = unit.quantity
                    n_years = int(np.nanmax(valid)) if np.size(valid) else 2
                    data.style_over = ranks.record_style(n_years, quantity)
                data.pvalue = data.sig = None          # (dots are about values, not ranks)
                units = ""
                done = ", ".join(x for x in (done, f"rank among {words} (1 = highest)") if x)
                found = ranks.describe(data.z, valid)
                if found:
                    notes = list(notes) + [found]
            except Exception as exc:          # noqa: BLE001 - the values drawn instead
                problems.append(f"{layer.name}: the rank couldn't be worked out ({exc})")
        data.units = units
        data.done = done
        data.steps = ", ".join(x for x in (*notes, done) if x)
        # The anomaly goes into the name ("... , zonal anomaly"); a unit change
        # shows in the units themselves.
        tags = [t for t in done.split(", ") if t and not t.startswith("in ") and t != "rescaled"]
        if tags:
            name = f"{name}, {', '.join(tags)}"
        data.label = _labelled(name, units)
        data.label_name, data.label_units = name, units
        data.variable, data.long_name = var.name, var.long_name or var.name
        parts = []
        if var.time_dim:
            blend = _blend_of(layer)
            if blend is not None:
                labels = info.time_labels(var.time_dim)
                parts.append(f"{blend[3] or '?'} (interpolated: {labels[int(blend[0])].text} "
                             f"and {labels[int(blend[1])].text})")
            else:
                parts.append(info.time_labels(var.time_dim)[layer.time_index].text)
        if var.level_dim and layer.level_index is not None:
            levels = dm.dim_labels(info, var, var.level_dim, layer.processing)
            lev = levels[layer.level_index] if layer.level_index < len(levels) else ""
            if lev and lev.replace(".", "", 1).lstrip("-").isdigit():
                lev = f"{var.level_dim} {lev}"      # a bare number: say what of ("mode 2")
            parts.append(lev or f"level {layer.level_index + 1}")
        if var.time_dim and parts:
            data.date = parts[0]
        if notes:
            averaged = any(n.startswith("time mean") for n in notes)
            if averaged and var.time_dim and parts:
                parts = parts[1:]               # no one step: the time mean instead
                data.date = _time_span(layer, info, var, notes)
            parts += notes
        data.when = ", ".join(parts)
        data.grid = var.grid
        if var.grid == "unstructured" and data.kind in ("gridded", "filled", "contour"):
            # The cells' corners (core/grid_file.py), from a grid file or the
            # data's own: each cell drawn as itself (render/cells.py).
            try:
                from esdtools.core import grid_file as _gf
                corners = _gf.corners_for(info, var)
                if corners is not None and np.shape(corners[0])[0] == np.size(data.lon):
                    data.corners = corners
                elif corners is None:
                    # On a mesh's vertices: the file's own triangles (ISSM).
                    tris = _gf.node_triangles(info, var)
                    if tris is not None and int(tris.max()) < np.size(data.lon):
                        data.node_triangles = tris
            except Exception:                  # noqa: BLE001 - triangles then
                pass
        data.settings = layer_settings(data, layer.settings)
        if dots_wanted(layer) and data.z is not None:
            _dot_values(index, layer, store, info, var, data)
        data.read_key, data.held_key = key, hold_key(layer)
        out.append(data)
        timing = perf.current()
        if timing is not None:
            timing.add(f"  {layer.name}: pre-process and the rest", time.perf_counter() - t_pre)
            timing.add(f"read: {layer.name} ({layer.variable})", time.perf_counter() - t_read)
        if cache is not None:
            cache[key] = data
            used.add(key)
    for index in combined:
        layer = layers[index]
        if dm.layer_problems(layer, store):
            continue
        if skip_hidden and not layer.visible:
            continue
        try:
            made = combine_layer(index, layer, layers, out)
            # (made from data kept while hidden: another step's, too)
            made.stale = any(d.stale for d in out if d.index in _sources(layer, layers))
            out.append(made)
        except Exception as exc:              # noqa: BLE001 - said, the others drawn
            problems.append(f"{layer.name}: {exc}")
    if combined:
        out.sort(key=lambda d: d.index)
    if cache is not None:
        for stale in [k for k in cache if k not in used]:
            del cache[stale]              # a layer changed or went: let its data go
    for d in out:
        fresh_label(d)
    return out, problems


def _sources(layer: dm.LayerSpec, layers: Sequence[dm.LayerSpec]) -> set:
    """The positions of the layers a formula of layers is made from."""
    uids = set((layer.combine or {}).get("refs", {}).values())
    return {i for i, spec in enumerate(layers) if getattr(spec, "uid", "") in uids}


def combine_layer(index: int, layer: dm.LayerSpec, layers: Sequence[dm.LayerSpec],
                  prepared: Sequence[LayerData]) -> LayerData:
    """A layer made from other layers as the map shows them (layer.combine:
    {"expr": "A - B", "refs": {letter: uid}}, core/formula.py): each letter's
    field after its own Pre-process, at its own time step, on one grid."""
    import re
    from esdtools.core import formula as FX
    refs = dict(layer.combine.get("refs") or {})
    parsed = FX.check(layer.combine.get("expr", ""), list(refs))
    by_uid = {spec.uid: (i, spec) for i, spec in enumerate(layers)}
    ready = {d.index: d for d in prepared}
    values: Dict[str, np.ndarray] = {}
    units: Dict[str, str] = {}
    names: Dict[str, str] = {}
    first = None
    for letter in parsed.names:
        hit = by_uid.get(refs.get(letter, ""))
        if hit is None:
            raise ValueError(f"{letter}: its layer isn't there any more")
        i, spec = hit
        if i == index or spec.combine:
            raise ValueError(f"{letter} ({spec.name}) is a formula of layers itself")
        d = ready.get(i)
        if d is None:
            raise ValueError(f"{letter} ({spec.name}) isn't ready")
        if d.z is None or d.kind == "vector" or d.view != "map":
            raise ValueError(f"{letter} ({spec.name}) isn't a field on the map "
                             "(arrows, a section and a line can't be used)")
        z = np.ma.filled(np.ma.asarray(d.z, dtype=float), np.nan)
        if first is None:
            first = (letter, d, z)
        else:
            f_letter, f_d, f_z = first
            same = z.shape == f_z.shape and np.shape(d.lon) == np.shape(f_d.lon) and \
                np.allclose(d.lon, f_d.lon, equal_nan=True) and \
                np.allclose(d.lat, f_d.lat, equal_nan=True)
            if not same:
                raise ValueError(
                    f"{letter} ({spec.name}) and {f_letter} ({names[f_letter]}) are on "
                    f"different grids ({' × '.join(map(str, z.shape))} and "
                    f"{' × '.join(map(str, f_z.shape))} points): a formula of layers needs "
                    "the same grid (Climate Analysis can put one on the other's: Regrid)")
        values[letter], units[letter], names[letter] = z, d.units, spec.name
    _letter, base, base_z = first
    z = np.asarray(np.broadcast_to(FX.evaluate(parsed, values), base_z.shape), dtype=float)
    out_units, _how = FX.units_for(parsed, units)
    words = parsed.expr
    for letter, name in names.items():
        words = re.sub(rf"\b{re.escape(letter)}\b", f"({name})" if len(names) > 1 else name,
                       words)
    words = words.replace(" - ", " − ")
    data = LayerData(index, layer.plot_type if layer.plot_type != "vector" else "filled",
                     layer.name, base.lon, base.lat, z=z)
    data.units = out_units
    data.label = _labelled(words, out_units)
    data.label_name, data.label_units = words, out_units
    data.long_name = words
    data.done = f"a formula of layers: {parsed.expr}"
    data.steps = data.done
    data.when, data.date = base.when, base.date
    data.grid = base.grid
    data.corners = getattr(base, "corners", None)
    data.settings = settings_for(data.kind, layer.settings)
    return data
