"""
region_series.py

A region's record, for the Plot page's "Time series of a region" (drag a
box on the map with the time-series tool, or pick a named region): the
area-weighted mean over the box of what the map shows, step after step, as
the time bar would show it; the climatology it is compared with; and the
anomaly. "How much warmer has the tropical Pacific been, year by year?"

    region_series(layer, store, box, map_layer=None, name="") -> RegionSeries
        `box`: (lon0, lon1, lat0, lat1), longitudes in any convention and
        across the date line too (core/area_mean.in_box); `map_layer`: the
        layer as drawn (render/layer_data.LayerData), for its coordinates
        and the map's own area mean to check against; `name`: the region's
        name ("Niño 3.4"), if it has one.

How: each step's field over the box (only the rows and columns that reach
into it are read, a few steps at a time, so a long record of a big grid
never sits in memory whole) is put in the layer's units, cut by the
Pre-process masks (values, the region, another variable as the map shows
it), and averaged by the cells' areas (core/preprocess.area_weights, as the
map's area mean, core/area_mean.py). That one number per step is then
followed through the Pre-process steps in time exactly as a point's record
is (core/point_series.from_record): Year by year, the anomaly in time and
its climatology. Taking the mean first and the anomaly after gives the same
numbers as the other way round (both are weighted means), as long as the
same points have data at every step.

Arrows: the mean speed. An anomaly in space (zonal, global) isn't followed:
the window says so when the map's own area mean differs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import numpy as np

from esdtools.core import area_mean as AM
from esdtools.core import data_model as dm
from esdtools.core import perf
from esdtools.core import preprocess as P
from esdtools.core.point_series import PointSeries, from_record

Box = Tuple[float, float, float, float]
#: At most this many values read at once (time steps x points in the box).
CHUNK_VALUES = 8_000_000


@dataclass
class RegionSeries(PointSeries):
    box: Box = (0.0, 0.0, 0.0, 0.0)
    region_name: str = ""       # "Niño 3.4", or "" for a box drawn on the map
    points: int = 0             # grid points in the box (after the masks)
    weighting: str = ""         # how the points were weighted, in words
    vector: bool = False        # the mean speed of arrows

    def region_words(self) -> str:
        """'Niño 3.4 (170°W–120°W, 5°S–5°N)' or '170°W–120°W, 5°S–5°N'."""
        from esdtools.core.regions import box_text
        text = box_text(self.box)
        return f"{self.region_name} ({text})" if self.region_name else text

    def trend(self) -> Optional[Tuple[float, float, int]]:
        """(rate per decade, its p-value, values used) of the anomaly (the
        record without its climatology, so the seasonal cycle doesn't weigh
        in) against time; None without dates or with too few values. Least
        squares, the p-value from Student's t with the sample made smaller
        for series that change slowly (Santer et al. 2000): Climate
        Analysis's own (tools/analysis/compute/timeseries.solve)."""
        if not self.dated or self.kind == "mean":
            return None
        y = np.asarray(self.anomaly, float)
        x = np.asarray(self.x, float)
        ok = np.isfinite(y) & np.isfinite(x)
        if ok.sum() < 6:
            return None
        from esdtools.tools.analysis.compute.timeseries import TrendOptions, solve
        res = solve(y[ok][:, None], x[ok], TrendOptions(method="ols", per="decade"))
        rate, pv = float(res.trend[0]), float(res.pvalue[0])
        return (rate, pv, int(ok.sum())) if np.isfinite(rate) else None

    def trend_words(self) -> str:
        """'+0.14 K per decade (significant at 95 %)', or ''."""
        t = self.trend()
        if t is None:
            return ""
        from esdtools.core.unit_text import shown
        rate, pv, _n = t
        u = shown(self.units)
        sig = ("significant at 95 %" if pv <= 0.05 else
               "significant at 90 %" if pv <= 0.10 else "not significant")
        return f"Trend {rate:+.3g}{' ' + u if u else ''} per decade ({sig}, p = {pv:.2g})"

    def csv(self) -> str:
        head = (f"# Area mean over {self.region_words()}, {self.points} grid points, "
                f"{self.weighting}\n")
        return head + super().csv()


def _coords(info, var: dm.VarInfo, map_layer) -> Tuple[np.ndarray, np.ndarray]:
    """The grid's longitudes and latitudes as the map has them (the drawn
    layer's), else read from the file."""
    whole = getattr(map_layer, "whole", map_layer) if map_layer is not None else None
    if whole is not None and getattr(whole, "lon", None) is not None:
        return np.asarray(whole.lon, float), np.asarray(whole.lat, float)
    ds = info.dataset
    lon = np.asarray(ds[var.lon_name].values, float)
    lat = np.asarray(ds[var.lat_name].values, float)
    for name in (var.lon_name, var.lat_name):
        units = str(getattr(ds[name], "attrs", {}).get("units", "")).lower()
        if units.startswith("rad"):
            lon, lat = (np.rad2deg(lon), lat) if name == var.lon_name else (lon, np.rad2deg(lat))
    return lon, lat


def _pick(var: dm.VarInfo, lon: np.ndarray, lat: np.ndarray, box: Box, shapes=()):
    """(isel for the spatial dims, lon, lat of what is read, inside-the-box
    mask on it: inside the standard regions `shapes` too, when given);
    raises ValueError when no grid point is in it."""
    sel, sub_lon, sub_lat, inside = _pick_box(var, lon, lat, box)
    if shapes:
        from esdtools.core import ref_regions as RR
        if np.ndim(sub_lon) == 1 and np.ndim(sub_lat) == 1 and np.ndim(inside) == 2:
            LON, LAT = np.meshgrid(sub_lon, sub_lat)
        else:
            LON, LAT = sub_lon, sub_lat
        inside = np.asarray(inside, bool) & RR.inside(LON, LAT, shapes)
        if not inside.any():
            raise ValueError("no grid point in the region")
    return sel, sub_lon, sub_lat, inside


def _pick_box(var: dm.VarInfo, lon: np.ndarray, lat: np.ndarray, box: Box):
    if lon.ndim == 1 and lat.ndim == 1 and var.grid != "unstructured" \
            and var.y_dim and var.x_dim:
        lat0, lat1 = sorted((float(box[2]), float(box[3])))
        rows = np.where((lat >= lat0 - 1e-9) & (lat <= lat1 + 1e-9))[0]
        cols = np.where(AM.in_box(lon, np.zeros_like(lon), (box[0], box[1], -90, 90)))[0]
        if not rows.size or not cols.size:
            raise ValueError("no grid point in the box")
        sel = {var.y_dim: slice(int(rows.min()), int(rows.max()) + 1), var.x_dim: cols}
        sub_lon, sub_lat = lon[cols], lat[rows.min():rows.max() + 1]
        LON, LAT = np.meshgrid(sub_lon, sub_lat)
        return sel, sub_lon, sub_lat, AM.in_box(LON, LAT, box)
    if lon.ndim == 2 and lon.shape == lat.shape and var.y_dim and var.x_dim:
        inside = AM.in_box(lon, lat, box)
        if not inside.any():
            raise ValueError("no grid point in the box")
        r = np.where(inside.any(axis=1))[0]
        c = np.where(inside.any(axis=0))[0]
        rs, cs = slice(int(r.min()), int(r.max()) + 1), slice(int(c.min()), int(c.max()) + 1)
        return {var.y_dim: rs, var.x_dim: cs}, lon[rs, cs], lat[rs, cs], inside[rs, cs]
    # A mesh: the points in the box.
    dim = var.x_dim or var.y_dim
    inside = AM.in_box(lon.ravel(), lat.ravel(), box)
    idx = np.where(inside)[0]
    if not idx.size or not dim:
        raise ValueError("no grid point in the box")
    return {dim: idx}, lon.ravel()[idx], lat.ravel()[idx], np.ones(idx.size, bool)


def _runs(idx: np.ndarray):
    """Consecutive runs of sorted-or-not indices, as slices (in their order)."""
    idx = np.asarray(idx, int)
    if not idx.size:
        return []
    cuts = np.where(np.diff(idx) != 1)[0] + 1
    return [slice(int(a[0]), int(a[-1]) + 1) for a in np.split(idx, cuts)]


def _read(da, sel, time_dim: str, t0: int, t1: int, order) -> np.ndarray:
    """Steps t0..t1-1 of `da` over the picked points, as float32 (time, ...).

    Read as plain ranges: an index array (the longitudes of a box across the
    date line, a mesh's points) would make the NetCDF library read point by
    point, or the whole range anyway. One or two runs are read as ranges and
    joined; more, as the range round them, then picked."""
    sel = dict(sel, **{time_dim: slice(t0, t1)})
    arr_dim = next((d for d, v in sel.items() if isinstance(v, np.ndarray)), None)

    def get(s):
        part = da.isel(s)
        dims = [d for d in order if d in part.dims]
        if len(dims) == len(part.dims):
            part = part.transpose(*dims)
        if hasattr(part, "load"):
            part = part.load()
        return np.ma.filled(np.ma.asarray(part.values, dtype=np.float32), np.nan)

    if arr_dim is None:
        vals = get(sel)
    else:
        idx = sel[arr_dim]
        axis = [d for d in order if d in da.dims and (d not in sel or not isinstance(
            sel[d], (int, np.integer)))].index(arr_dim)
        runs = _runs(idx)
        if len(runs) <= 2:
            vals = np.concatenate([get(dict(sel, **{arr_dim: r})) for r in runs], axis=axis)
        else:
            lo, hi = int(idx.min()), int(idx.max())
            vals = np.take(get(dict(sel, **{arr_dim: slice(lo, hi + 1)})), idx - lo, axis=axis)
    return vals.reshape((t1 - t0,) + vals.shape[1:]) if vals.ndim else vals


def _time_chunk(da, var: dm.VarInfo) -> int:
    """The file's (or dask's) piece along time: reading in multiples of it
    never decompresses one piece twice. 1 when unknown."""
    try:
        chunks = getattr(da, "chunks", None)
        if chunks:
            axis = list(da.dims).index(var.time_dim)
            return max(1, int(chunks[axis][0]))
        sizes = (getattr(da, "encoding", {}) or {}).get("chunksizes")
        if sizes:
            return max(1, int(sizes[list(da.dims).index(var.time_dim)]))
    except (ValueError, TypeError, IndexError):
        pass
    return 1


def _steps_per_read(n: int, points: int, tchunk: int) -> int:
    """How many steps to read at a time: about CHUNK_VALUES values, in whole
    pieces of the file along time (a piece read in parts is decompressed once
    for each part), up to one piece of 16 x CHUNK_VALUES values (512 MB)."""
    per = max(1, CHUNK_VALUES // max(1, points))
    if tchunk > 1:
        if per >= tchunk:
            per -= per % tchunk
        elif tchunk * points <= 16 * CHUNK_VALUES:
            per = tchunk
    return max(1, min(n, per))


def _means(vals: np.ndarray, live: np.ndarray, wl: np.ndarray, scale: float, offset: float,
           cut_p) -> np.ndarray:
    """Each step's weighted mean over the live points of a block (time, ...),
    a few steps at a time (the arithmetic is done in float64)."""
    m = vals.shape[0]
    flat = vals.reshape(m, -1)
    step = max(1, CHUNK_VALUES // max(1, live.size))
    if m > step:
        return np.concatenate([_means(flat[a:a + step], live, wl, scale, offset, cut_p)
                               for a in range(0, m, step)])
    v = flat[:, live].astype(np.float64)
    if scale != 1.0 or offset != 0.0:
        v = v * scale + offset
    if cut_p is not None:
        keep = P.value_keep(v, cut_p)
        if keep is not None:
            v = np.where(keep, v, np.nan)
    fin = np.isfinite(v)
    v = np.where(fin, v, 0.0)
    total = fin.astype(np.float64) @ wl          # (matrix x vector: BLAS)
    sums = v @ wl
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(total > 0, sums / total, np.nan)


# ---------------------------------------------------------------------------
# Several processes for a long record of a big region
# ---------------------------------------------------------------------------
#: Read with several processes from this many values on (time x points),
#: one local NetCDF file only (a NetCDF library reads one thing at a time
#: per process, so threads wouldn't help).
PARALLEL = True
PARALLEL_MIN_VALUES = 150_000_000
PARALLEL_MAX_WORKERS = 6
_W: dict = {}


def _worker_init(path, names, sel, time_dim, order, live, wl, scale, offset, cut_p, shape):
    import xarray as xr
    from esdtools.core.data_model import quick_engine
    engine = quick_engine(path)                # (no plug-in search in each worker)
    ds = xr.open_dataset(path, decode_times=False, **({"engine": engine} if engine else {}))
    _W.update(ds=ds, names=names, sel=sel, time_dim=time_dim, order=order, live=live, wl=wl,
              scale=scale, offset=offset, cut_p=cut_p, shape=shape)


def _worker_means(t0: int, t1: int):
    """(t0, the means of steps t0..t1-1), in a worker process."""
    w = _W
    da = w["ds"][w["names"][0]]
    if tuple(da.shape) != tuple(w["shape"]):
        raise ValueError("the file isn't as the window read it")
    vals = _read(da, w["sel"], w["time_dim"], t0, t1, w["order"])
    if len(w["names"]) > 1:
        vals = np.hypot(vals, _read(w["ds"][w["names"][1]], w["sel"], w["time_dim"], t0, t1,
                                    w["order"]))
    return t0, _means(vals, w["live"], w["wl"], w["scale"], w["offset"], w["cut_p"])


def _parallel_ok(path: str, n: int, points: int) -> int:
    """How many processes to read with (0: read here)."""
    import os
    if not PARALLEL or n * points < PARALLEL_MIN_VALUES:
        return 0
    from esdtools.core.web_data import is_web
    if is_web(path) or dm.is_pattern(path) or not os.path.isfile(path) or \
            not path.lower().endswith((".nc", ".nc4", ".netcdf", ".h5", ".hdf5", ".cdf")):
        return 0
    cpus = os.cpu_count() or 1
    return max(0, min(PARALLEL_MAX_WORKERS, cpus - 1))


def _read_parallel(workers: int, ranges, init_args) -> Optional[dict]:
    """{t0: means} from `workers` processes, or None when they can't (then
    it is read here). Started fresh ("spawn"): forking a program with a
    window is unsafe on macOS."""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor
    try:
        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"),
                                 initializer=_worker_init, initargs=init_args) as pool:
            done = pool.map(_worker_means, [a for a, _b in ranges], [b for _a, b in ranges])
            return dict(done)
    except Exception:                          # noqa: BLE001 - read here instead
        import traceback
        traceback.print_exc()
        return None


def region_series(layer: dm.LayerSpec, store: dm.DatasetStore, box: Sequence[float],
                  map_layer=None, name: str = "") -> RegionSeries:
    """What the map shows over a region through time (see the module).
    Raises ValueError, in words, when there's no record."""
    from esdtools.core.regions import check_box
    checked, why = check_box(box)
    if checked is None:
        raise ValueError(why)
    box = checked
    info = store.open(layer.path)
    var = info.variables[layer.variable]
    if not var.time_dim:
        raise ValueError(f"{layer.variable} has no time axis: one map, no record to show")
    n = var.size_of(var.time_dim)
    if n < 2:
        raise ValueError(f"{layer.variable} has a single timestep: no record to show")
    lon, lat = _coords(info, var, map_layer)
    sel0 = {k: v for k, v in dm.selection_for(layer, var).items() if k != var.time_dim}
    from esdtools.core.regions import shapes_of
    spatial, sub_lon, sub_lat, inside = _pick(var, lon, lat, box, shapes_of(name))
    sel = dict(sel0, **spatial)
    p = P.settings(layer.processing)
    scale, offset, label, _problem = P.unit_map(var.units, p)
    units = label or var.units or ""
    vector = layer.plot_type == "vector" and bool(layer.v_variable)
    title = (var.long_name or var.name) + (" (speed)" if vector else "")

    # The points kept at every step: in the box, the Pre-process region,
    # and a mask by another variable as the map shows it now.
    keep = inside.copy()
    shape = inside.shape
    region = P.region_keep(sub_lon, sub_lat, p, shape)
    if region is not None:
        keep &= region
    notes = []
    whole = getattr(map_layer, "whole", map_layer) if map_layer is not None else None
    if (p.get("mask_var") or p.get("mask_layer")) and whole is not None \
            and getattr(whole, "z", None) is not None:
        z = np.ma.filled(np.ma.asarray(whole.z, dtype=float), np.nan)
        try:
            keep &= np.isfinite(_subset(z, spatial, var))
            what = " and ".join(x for x in (
                f"the mask {p['mask_var']}" if p.get("mask_var") else "",
                "the filter from another layer" if p.get("mask_layer") else "") if x)
            notes.append(f"{what} as the map shows it now")
        except (IndexError, ValueError):
            pass
    w = np.broadcast_to(np.asarray(P.area_weights(shape, sub_lon, sub_lat), float), shape)
    w = np.where(keep & np.isfinite(w), w, 0.0)
    if not (w > 0).any():
        raise ValueError("no grid point of the box is left once the masks are applied")

    record = np.full(n, np.nan)
    live = np.flatnonzero(w.ravel() > 0)
    wl = w.ravel()[live].astype(np.float64)
    cut_p = p if P.value_keep(np.zeros(1), p) is not None else None
    order = [d for d in (var.time_dim, var.y_dim, var.x_dim) if d]
    da = info.dataset[layer.variable]
    points = int(np.prod(shape))
    per = _steps_per_read(n, points, _time_chunk(da, var))
    ranges = [(t0, min(n, t0 + per)) for t0 in range(0, n, per)]
    names = [layer.variable] + ([layer.v_variable] if vector else [])
    with perf.step(f"region: read and average {n} steps x {points:,} points"):
        workers = min(_parallel_ok(layer.path, n, points), len(ranges))
        made = getattr(store, "formulas_for", lambda _p: {})(layer.path)
        if any(name in made for name in names):
            workers = 0                        # (a formula: the processes reopen the file)
        got = None
        if workers > 1:
            got = _read_parallel(workers, ranges, (
                layer.path, names, sel, var.time_dim, order, live, wl, scale, offset, cut_p,
                tuple(da.shape)))
            if got is not None:
                perf.note(f"region series read by {workers} processes")
        if got is None:
            got = {}
            for t0, t1 in ranges:
                vals = _read(da, sel, var.time_dim, t0, t1, order)
                if vector:
                    vals = np.hypot(vals, _read(info.dataset[layer.v_variable], sel,
                                                var.time_dim, t0, t1, order))
                got[t0] = _means(vals, live, wl, scale, offset, cut_p)
        for t0, t1 in ranges:
            record[t0:t1] = got[t0]

    map_value = None
    if map_layer is not None:
        m = AM.area_mean(map_layer, box, shapes_of(name))
        map_value = m.value if m is not None else None
    from esdtools.core.regions import box_text
    words = name or box_text(box)
    with perf.step("region: the series in time (climatology, anomaly)"):
        ps = from_record(layer, info, var, record, title, units, (), *_centre(box),
                         map_value=map_value, where=f"over {words}")
    weighting = ("each point by the area of its grid cell"
                 + (f"; {', '.join(notes)}" if notes else ""))
    out = RegionSeries(**vars(ps), box=box, region_name=name, points=int((w > 0).sum()),
                       weighting=weighting, vector=vector)
    return out


def _subset(z: np.ndarray, spatial, var: dm.VarInfo) -> np.ndarray:
    """The drawn field's values at the picked points (its shape: the file's)."""
    if z.ndim == 2 and var.y_dim in spatial and var.x_dim in spatial:
        rows, cols = spatial[var.y_dim], spatial[var.x_dim]
        sub = z[rows]
        return sub[:, cols]
    dim = var.x_dim or var.y_dim
    return z.ravel()[spatial[dim]]


def _centre(box: Box) -> Tuple[float, float]:
    lon0, lon1, lat0, lat1 = box
    span = (lon1 - lon0) % 360.0 if lon1 - lon0 < 360 else 360.0
    return ((lon0 + span / 2.0 + 180.0) % 360.0) - 180.0, (lat0 + lat1) / 2.0
