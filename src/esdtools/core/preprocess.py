"""
preprocess.py

What the Pre-process page does to a layer's data before it is drawn. No Qt.

A layer carries its steps in LayerSpec.processing (a plain dict, so it can be
saved and copied). They are applied in this order, to the 2-D slice being
drawn:

1. Units: convert from the file's units (or ones you say the data is in,
   when the file's aren't recognised) to others, e.g. K -> °C.
2. Scale and offset: any other linear change, value * scale + offset, with
   a units label of your choosing.
3. Masks: value cutoffs, another variable, and a latitude/longitude region
   (keep inside or outside a box).
4. Anomaly: remove a mean. The zonal mean (along each latitude circle), the
   meridional mean (along each meridian), the area-weighted global mean, or
   the time mean at each point.

Averages (a time mean over all steps, a range or chosen months, weighted by
the length of each step; a zonal mean) change *which* data is read rather
than the values, so they are done while the data is read (slicing.py); their
settings live here with the rest.

Area weights: a regular latitude-longitude grid's row has the area of its
latitude band, sin(north edge) - sin(south edge) (lat_weights), and that is
what the global mean, meridional mean and region means use. On a curvilinear grid the
cell areas come from the file's cell-area variable when it has one
(cell_measures, areacella, TAREA...), otherwise they are worked out from the
2-D latitudes and longitudes. An unstructured mesh uses the file's cell
areas when it has them, else cos(latitude) per point.

Each step is registered in one place, core/steps/ (its settings, what it
does, its description and its lines in an exported script); this module
runs them and keeps the arithmetic they share (units, area weights, means).
A new step is a new module there.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py)

from esdtools.core import steps as _steps
from esdtools.core import units as U
from esdtools.core.steps.anomaly import ANOMALIES, ANOMALY_TAGS  # noqa: F401
from esdtools.core.steps.averages import SEASONS, TIME_MEANS  # noqa: F401
from esdtools.core.steps.masks import MASK_RULES  # noqa: F401

#: Every processing setting with its "do nothing" value (every step's, core/steps/).
DEFAULTS: Dict[str, Any] = {}
#: Which settings each card of the Pre-process page resets.
GROUPS: Dict[str, tuple] = {}
_seen = [-1]


def _refresh() -> None:
    """DEFAULTS and GROUPS as the registered steps say (again, if a step was
    registered since: a plug-in can add one after this module is imported)."""
    if _seen[0] != _steps.version():
        _seen[0] = _steps.version()
        DEFAULTS.clear()
        DEFAULTS.update(_steps.defaults())
        GROUPS.clear()
        GROUPS.update(_steps.cards())


_refresh()

# ---------------------------------------------------------------------------
# Dimension units: lengths and pressures
# ---------------------------------------------------------------------------
#: Units a dimension can be shown in, by kind: name -> size in the kind's base.
DIM_UNITS = {
    "length": {"mm": 1e-3, "cm": 1e-2, "m": 1.0, "km": 1e3},
    "pressure": {"Pa": 1.0, "hPa": 100.0, "kPa": 1e3, "dbar": 1e4, "bar": 1e5},
}
_DIM_ALIASES = {
    "mm": "mm", "millimeter": "mm", "millimeters": "mm", "millimetre": "mm",
    "cm": "cm", "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "km": "km", "kilometer": "km", "kilometers": "km", "kilometre": "km",
    "pa": "Pa", "pascal": "Pa", "pascals": "Pa", "hpa": "hPa", "mb": "hPa", "mbar": "hPa",
    "millibar": "hPa", "millibars": "hPa", "kpa": "kPa", "dbar": "dbar", "decibar": "dbar",
    "decibars": "dbar", "bar": "bar",
}


def dim_unit(units: str) -> Optional[Tuple[str, str]]:
    """(kind, name) of a dimension's units, or None if not a length or pressure."""
    key = _DIM_ALIASES.get(str(units or "").strip().lower().replace(" ", ""))
    if key is None:
        return None
    for kind, table in DIM_UNITS.items():
        if key in table:
            return kind, key
    return None


def dim_targets(units: str) -> Dict[str, float]:
    """The units a dimension in `units` can be shown in, with each one's factor."""
    got = dim_unit(units)
    if got is None:
        return {}
    kind, src = got
    table = DIM_UNITS[kind]
    return {name: table[src] / size for name, size in table.items() if name != src}


def dim_scale(stored: Optional[Dict[str, Any]], dim: str) -> Tuple[float, Optional[str]]:
    """(factor, new units or None) for a dimension."""
    entry = (settings(stored).get("dim_scale") or {}).get(dim)
    if not isinstance(entry, dict):
        return 1.0, None
    try:
        return float(entry.get("factor", 1.0)), entry.get("units") or None
    except (TypeError, ValueError):
        return 1.0, None
def dim_flipped(stored: Optional[Dict[str, Any]], dim: str) -> bool:
    """Whether a dimension is flipped (Pre-process › Coordinates & dimensions):
    its values and the data along it read in the opposite order."""
    return dim in (settings(stored).get("dim_flip") or [])


def dim_crop(stored: Optional[Dict[str, Any]], dim: str
             ) -> Optional[Tuple[Optional[float], Optional[float]]]:
    """(from, to) a dimension is cropped to, in the file's own units (either
    None: no limit that side; in order); None when it isn't cropped."""
    entry = (settings(stored).get("dim_crop") or {}).get(dim)
    if not isinstance(entry, (list, tuple)) or len(entry) != 2:
        return None
    try:
        lo, hi = (None if v is None else float(v) for v in entry)
    except (TypeError, ValueError):
        return None
    if lo is None and hi is None:
        return None
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return lo, hi


#: Latitude (or longitude) band width, in degrees, for the zonal (meridional)
#: mean of a curvilinear grid or an unstructured mesh.
BAND_DEG = 1.0


def settings(stored: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    _refresh()
    out = copy.deepcopy(DEFAULTS)
    for key, value in (stored or {}).items():
        if key in out:
            out[key] = value
    return out


def is_active(stored: Optional[Dict[str, Any]]) -> bool:
    """Whether any step does anything to this layer."""
    p = settings(stored)
    return any(step.active(p) for step in _steps.all_steps())


def region_keep(lon, lat, p: Dict[str, Any], shape) -> Optional[np.ndarray]:
    """True where a point is kept by the latitude/longitude region, on a
    field of `shape` (lon/lat 1-D along its axes, or of the field's shape);
    None when there is no region."""
    if not p.get("region_on"):
        return None
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and len(shape) == 2 \
            and (lat.size, lon.size) == tuple(shape):
        lon, lat = np.meshgrid(lon, lat)
    lon, lat = np.broadcast_to(lon, shape), np.broadcast_to(lat, shape)
    inside = region_inside(lon, lat, p)
    return inside if p.get("region_keep", "inside") == "inside" else ~inside


def region_inside(lon, lat, p: Dict[str, Any]) -> np.ndarray:
    """In the Mask card's region: the standard regions chosen (their
    polygons, core/ref_regions.py), else the box."""
    shapes = list(p.get("region_shapes") or [])
    if shapes:
        from esdtools.core import ref_regions as RR
        return RR.inside(lon, lat, shapes)
    return in_region(lon, lat, p)


def in_region(lon, lat, p: Dict[str, Any]) -> np.ndarray:
    """Inside the box: latitude between the two, longitude going east from
    lon0 to lon1 (so 150 to -120 crosses the date line)."""
    la0, la1 = sorted((float(p["region_lat0"]), float(p["region_lat1"])))
    lo0, lo1 = float(p["region_lon0"]), float(p["region_lon1"])
    lon = np.asarray(lon, float)
    with np.errstate(invalid="ignore"):
        ok_lat = (lat >= la0) & (lat <= la1)
    from esdtools.core.geo import in_lon_range
    return ok_lat & in_lon_range(lon, lo0, lo1)


def keep_from_mask(mask: np.ndarray, p: Dict[str, Any]) -> np.ndarray:
    """True where the data is kept, from a mask field and the rule."""
    m = np.asarray(mask, dtype=float)
    rule = p.get("mask_rule", "ge")
    if rule == "valid":
        return np.isfinite(m)
    thr = float(p.get("mask_threshold", 0.5))
    with np.errstate(invalid="ignore"):
        if rule == "eq":
            # Equal as "Hide values equal to" matches: within EQUAL_RTOL of its size
            # (a land-sea mask's 1, a basin number, whatever float32 rounding did).
            return np.isclose(m, thr, rtol=EQUAL_RTOL, atol=0.0)
        return (m >= thr) if rule == "ge" else (m < thr)


#: How close a value must be to one of "Hide values equal to" to be hidden,
#: relative to its size (a fill value such as -999 or 1e20 is matched
#: whatever rounding float32 data has); 0 is matched exactly.
EQUAL_RTOL = 1e-6


def equal_values(p: Dict[str, Any]) -> list:
    """The values to hide, from "Hide values equal to" (numbers only)."""
    out = []
    for v in (p.get("mask_equal") or []):
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if np.isfinite(f):
            out.append(f)
    return out


def parse_equal_values(text: str):
    """("-999, 0" -> [-999.0, 0.0], ""): the values typed, or ([], what's
    wrong). Commas, semicolons or spaces between them."""
    values = []
    for part in re.split(r"[,;\s]+", (text or "").strip()):
        if not part:
            continue
        try:
            f = float(part)
        except ValueError:
            return [], f"“{part}” isn't a number"
        if not np.isfinite(f):
            return [], f"“{part}” isn't a finite number"
        values.append(f)
    return values, ""


def value_range(p: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    """The value range "from" (mask_below) "to" (mask_above), either None
    for no limit on that side; typed the wrong way round, in order (from -1
    to 1, not "below 1 and above -1", which would hide everything)."""
    lo, hi = p.get("mask_below"), p.get("mask_above")
    lo = None if lo is None else float(lo)
    hi = None if hi is None else float(hi)
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return lo, hi


def range_text(p: Dict[str, Any]) -> str:
    """The value range in words: "keep only 0 to 50", "hide -1 to 1", "hide
    below 0"; "" with none."""
    lo, hi = value_range(p)
    if lo is None and hi is None:
        return ""
    if p.get("mask_between"):
        if lo is not None and hi is not None:
            return f"hide {lo:g} to {hi:g}"
        return f"hide {lo:g} and above" if lo is not None else f"hide {hi:g} and below"
    if lo is not None and hi is not None:
        return f"keep only {lo:g} to {hi:g}"
    return f"hide below {lo:g}" if lo is not None else f"hide above {hi:g}"


def value_keep(z: np.ndarray, p: Dict[str, Any]) -> Optional[np.ndarray]:
    """True where z passes the value cutoffs and isn't one of the values to
    hide; None when there are none."""
    lo, hi = value_range(p)
    equal = equal_values(p)
    if lo is None and hi is None and not equal:
        return None
    keep = np.ones(np.shape(z), dtype=bool)
    with np.errstate(invalid="ignore"):
        if p.get("mask_between"):
            # Hide the range itself: lo ≤ z ≤ hi (an empty side runs on).
            inside = np.ones(np.shape(z), dtype=bool)
            if lo is not None:
                inside &= z >= float(lo)
            if hi is not None:
                inside &= z <= float(hi)
            keep &= ~inside
        else:
            # Keep only the range: hide z < lo and z > hi.
            if lo is not None:
                keep &= ~(z < float(lo))
            if hi is not None:
                keep &= ~(z > float(hi))
        for v in equal:
            keep &= ~np.isclose(z, v, rtol=EQUAL_RTOL, atol=0.0)
    return keep


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------
def source_unit(file_units: str, p: Dict[str, Any], quantity_hint: str = "") -> Optional[str]:
    """The key of the units the data is in: chosen by hand, or read from the file."""
    if p.get("unit_from"):
        return p["unit_from"]
    return U.recognise(file_units, quantity_hint)


def unit_map(file_units: str, p: Dict[str, Any], quantity_hint: str = ""
             ) -> Tuple[float, float, str, str]:
    """(scale, offset, units label, problem) for steps 1 and 2 together."""
    scale, offset = 1.0, 0.0
    label = file_units
    problem = ""
    if p.get("unit_to"):
        src = source_unit(file_units, p, quantity_hint)
        conv = U.conversion(src, p["unit_to"], float(p.get("density") or U.WATER_DENSITY)) \
            if src else None
        if conv is None:
            problem = (f"can't convert “{file_units or 'no units'}” to {U.label(p['unit_to'])}"
                       if src is None else
                       f"can't convert {U.label(src)} to {U.label(p['unit_to'])}")
        else:
            scale, offset = conv
            label = U.label(p["unit_to"])
    s2, o2 = float(p.get("scale", 1.0) or 0.0), float(p.get("offset", 0.0) or 0.0)
    if (s2, o2) != (1.0, 0.0):
        scale, offset = scale * s2, offset * s2 + o2
    if p.get("units_label"):
        label = str(p["units_label"])
    return scale, offset, label, problem


# ---------------------------------------------------------------------------
# Means
# ---------------------------------------------------------------------------
def _weights(lat: np.ndarray) -> np.ndarray:
    return np.clip(np.cos(np.deg2rad(lat)), 0.0, None)


def widths(values: np.ndarray) -> np.ndarray:
    """Each point's cell width along a 1-D coordinate (half way to its
    neighbours; the end cells as wide as the step next to them)."""
    v = np.asarray(values, float)
    if v.size < 2:
        return np.ones_like(v)
    edges = np.concatenate([[v[0] - (v[1] - v[0]) / 2], (v[1:] + v[:-1]) / 2,
                            [v[-1] + (v[-1] - v[-2]) / 2]])
    return np.abs(np.diff(edges))


def lat_weights(lat: np.ndarray) -> np.ndarray:
    """Area weights of a regular grid's rows: the share of the sphere in each
    row's latitude band, sin(north edge) - sin(south edge), its edges half way
    to the neighbouring rows (the end rows as wide as the step beside them,
    and never past a pole). Exact for any rows, even or not (a Gaussian
    grid's); a row at a pole gets its half cell's cap."""
    lat = np.asarray(lat, float)
    if lat.size < 2:
        return _weights(lat)
    edges = np.concatenate([[lat[0] - (lat[1] - lat[0]) / 2], (lat[1:] + lat[:-1]) / 2,
                            [lat[-1] + (lat[-1] - lat[-2]) / 2]])
    return np.abs(np.diff(np.sin(np.deg2rad(np.clip(edges, -90.0, 90.0)))))


def lat_area_weights(lat) -> np.ndarray:
    """Area weights for latitudes of any shape: a regular grid's rows
    (latitudes that change along one axis only) by their bands' areas
    (lat_weights); other points (a curvilinear grid, scattered points) by
    cos(latitude)."""
    lat = np.asarray(lat, float)
    if lat.ndim == 1:
        return lat_weights(lat)
    moving = [ax for ax in range(lat.ndim) if lat.shape[ax] > 1 and not np.allclose(
        lat, np.take(lat, [0], axis=ax), equal_nan=True)]
    if len(moving) == 1:
        ax = moving[0]
        rows = lat[tuple(slice(None) if k == ax else 0 for k in range(lat.ndim))]
        shape = [1] * lat.ndim
        shape[ax] = -1
        return np.broadcast_to(lat_weights(rows).reshape(shape), lat.shape)
    return _weights(lat)


def curvilinear_areas(lon2d, lat2d) -> np.ndarray:
    """Approximate cell areas (relative) of a curvilinear grid from its 2-D
    latitudes and longitudes: the cross product of the grid's two local
    steps, in distances on the sphere."""
    lon = np.deg2rad(np.asarray(lon2d, float))
    lat = np.deg2rad(np.asarray(lat2d, float))
    if lon.ndim != 2 or min(lon.shape) < 2:
        return _weights(np.rad2deg(lat))

    def grad(a, axis):
        g = np.gradient(a, axis=axis)
        return g

    # Longitude steps wrap across the date line.
    dlon_j = np.angle(np.exp(1j * grad(lon, 0)))
    dlon_i = np.angle(np.exp(1j * grad(lon, 1)))
    coslat = np.cos(lat)
    xi, yi = dlon_i * coslat, grad(lat, 1)
    xj, yj = dlon_j * coslat, grad(lat, 0)
    return np.abs(xi * yj - yi * xj)


def area_weights(z_shape, lon, lat, area: Optional[np.ndarray] = None) -> np.ndarray:
    """Area weights for a field: the file's cell areas when given; a regular
    grid's cos(lat) x row width; a curvilinear grid's worked-out cell areas;
    else cos(latitude) per point."""
    if area is not None and np.shape(area) == tuple(z_shape):
        return np.where(np.isfinite(area), np.asarray(area, float), 0.0)
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if lat.ndim == 1 and lon.ndim == 1 and len(z_shape) == 2 \
            and (lat.size, lon.size) == tuple(z_shape):
        return np.broadcast_to(lat_weights(lat)[:, None], z_shape)
    if lat.ndim == 2 and lat.shape == tuple(z_shape):
        return curvilinear_areas(lon, lat)
    return _weights(np.broadcast_to(lat, z_shape))


def _banded_mean(z: np.ndarray, key: np.ndarray, width: float) -> np.ndarray:
    """Each point's mean over the band of `key` (lat or lon) it falls in."""
    z, key = np.asarray(z, dtype=float), np.asarray(key, dtype=float)
    ok = np.isfinite(z) & np.isfinite(key)
    bins = np.floor(np.where(np.isfinite(key), key, 0.0) / width).astype(np.int64)
    bins -= bins.min() if bins.size else 0
    n = int(bins.max()) + 1 if bins.size else 1
    sums = np.bincount(bins[ok], weights=z[ok], minlength=n)
    counts = np.bincount(bins[ok], minlength=n)
    with np.errstate(invalid="ignore", divide="ignore"):
        means = sums / counts
    return means[bins]


def zonal_mean(z, lon, lat) -> np.ndarray:
    """The zonal mean broadcast back onto the field (NaNs ignored)."""
    z, lon, lat = np.asarray(z, float), np.asarray(lon, float), np.asarray(lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and z.ndim == 2 and (lat.size, lon.size) == z.shape:
        with np.errstate(invalid="ignore"):
            m = np.nanmean(z, axis=1, keepdims=True)
        return np.broadcast_to(m, z.shape)
    lat_full = np.broadcast_to(lat, z.shape) if lat.shape != z.shape else lat
    return _banded_mean(z, lat_full, BAND_DEG)


def meridional_mean(z, lon, lat) -> np.ndarray:
    """The area-weighted mean along each meridian."""
    z, lon, lat = np.asarray(z, float), np.asarray(lon, float), np.asarray(lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and z.ndim == 2 and (lat.size, lon.size) == z.shape:
        w = lat_weights(lat)[:, None] * np.isfinite(z)
        with np.errstate(invalid="ignore", divide="ignore"):
            m = np.nansum(np.nan_to_num(z) * w, axis=0, keepdims=True) / w.sum(axis=0,
                                                                             keepdims=True)
        return np.broadcast_to(m, z.shape)
    lon_full = np.broadcast_to(lon, z.shape) if lon.shape != z.shape else lon
    lon_full = (lon_full + 180.0) % 360.0 - 180.0
    return _banded_mean(z, lon_full, BAND_DEG)


def global_mean(z, lon, lat, area: Optional[np.ndarray] = None) -> float:
    """The area-weighted mean (see area_weights for how the areas are found)."""
    z = np.asarray(z, float)
    w = area_weights(z.shape, lon, lat, area)
    ok = np.isfinite(z) & (w > 0)
    total = float(w[ok].sum())
    return float((z[ok] * w[ok]).sum() / total) if total > 0 else float("nan")


# ---------------------------------------------------------------------------
# All together
# ---------------------------------------------------------------------------
def apply(z: np.ndarray, lon: np.ndarray, lat: np.ndarray, file_units: str,
          stored: Optional[Dict[str, Any]], time_mean: Optional[np.ndarray] = None,
          quantity_hint: str = "", mask: Optional[np.ndarray] = None,
          area: Optional[np.ndarray] = None, spatial: bool = True,
          reference: Optional[np.ndarray] = None,
          reference_units: Optional[str] = None,
          layer_keep: Optional[np.ndarray] = None
          ) -> Tuple[np.ndarray, str, str, str]:
    """Run the steps on one slice.

    Returns (new field, units label, what was done, problem). `time_mean` is
    the field's mean over time (same shape as z, in the file's units), needed
    only for the time anomaly. `mask` is the mask variable's field on the same
    grid (see map_render.mask_field), for masking by another variable.
    `area` is the file's cell areas, when it has them (for the global mean).
    `reference` is the field to subtract; `reference_units`, when it went
    through Pre-process steps of its own (core/reference.py), its units.
    With `spatial` False (a section or Hovmöller view, whose axes aren't
    latitude and longitude) the masks by variable and region, and the zonal,
    meridional and global anomalies, don't apply here (the region is applied
    while reading instead).

    Masking comes before the anomaly, so cutoffs are in the data's own units
    and the means are taken over what is left. `layer_keep` is another
    layer's filter (Mask › Filter from a layer; layer_data.layer_filter).
    """
    p = settings(stored)
    s = _steps.Slice(z=as_field(z), lon=lon, lat=lat, file_units=file_units,
                     quantity_hint=quantity_hint, time_mean=time_mean, mask=mask, area=area,
                     spatial=spatial, label=file_units, reference=reference,
                     reference_units=reference_units, layer_keep=layer_keep)
    for stage in _steps.APPLIED:
        for step in _steps.all_steps():
            if step.stage == stage and step.apply is not None and step.active(p):
                step.apply(s, p)
        if stage == "mask" and s.keep is not None:
            # What the masks hide goes before any mean is taken.
            s.z = np.where(s.keep, s.z, np.nan)
            s.done.append("masked")
    # (a step working in float64, a mean say, doesn't double the field's size)
    return s.z.astype(s.dtype, copy=False), s.label, ", ".join(s.done), s.problem


def mask_keep(z: np.ndarray, lon, lat, file_units: str, stored: Optional[Dict[str, Any]],
              quantity_hint: str = "", mask: Optional[np.ndarray] = None,
              layer_keep: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    """A layer's filter: True where its masks keep a point (the value range
    in its units after the values stage, its mask variable, region and own
    filter from a layer), None when it has no masks. The data itself isn't
    changed (another layer's Mask › Filter from a layer uses this)."""
    p = settings(stored)
    s = _steps.Slice(z=as_field(z), lon=lon, lat=lat, file_units=file_units,
                     quantity_hint=quantity_hint, mask=mask, spatial=True, label=file_units,
                     layer_keep=layer_keep)
    for stage in _steps.APPLIED[:_steps.APPLIED.index("mask") + 1]:
        for step in _steps.all_steps():
            if step.stage == stage and step.apply is not None and step.active(p):
                step.apply(s, p)
    if s.problem and s.keep is None:
        raise ValueError(s.problem)
    return s.keep


def mask_words(p: Dict[str, Any]) -> List[str]:
    """A layer's masks in words: "keep only 0 to 50", "sftlf: keep where the
    mask ≥ 0.5", "inside 60 to 90°N, …" …; [] with none."""
    out = []
    if range_text(p):
        out.append(range_text(p))
    if equal_values(p):
        out.append("hide " + ", ".join(f"{v:g}" for v in equal_values(p)))
    if p.get("mask_var"):
        rule = MASK_RULES.get(p.get("mask_rule", "ge"), "").lower()
        if p.get("mask_rule") != "valid":
            rule = rule.replace("threshold", f"{float(p.get('mask_threshold', 0.5)):g}")
        out.append(f"{p['mask_var']}: {rule}")
    if p.get("region_on") and p.get("region_shapes"):
        from esdtools.core import ref_regions as RR
        out.append(f"{'inside' if p.get('region_keep') == 'inside' else 'outside'} "
                   f"{RR.words_of(p['region_shapes'])}")
    elif p.get("region_on"):
        out.append(f"{'inside' if p.get('region_keep') == 'inside' else 'outside'} "
                   f"{float(p['region_lat0']):g} to {float(p['region_lat1']):g}°N, "
                   f"{float(p['region_lon0']):g} to {float(p['region_lon1']):g}°E")
    if p.get("mask_layer"):
        out.append("another layer's filter")
    return out


def as_field(values) -> np.ndarray:
    """A field as floats: float32 data stays float32 (half the memory of a
    float64 copy, and plenty for maps and means: about 7 significant digits);
    any other type (integers, packed data, float64) becomes float64."""
    a = np.asarray(values)
    return a if a.dtype == np.float32 else a.astype(np.float64, copy=False)


def like(values, field: np.ndarray) -> np.ndarray:
    """`values` (a mean, a field to subtract) in the type of `field`, so
    taking one from the other doesn't make a float64 copy of a float32 field."""
    return np.asarray(values).astype(np.asarray(field).dtype, copy=False)


def apply_vector(u, v, lon, lat, file_units, stored, quantity_hint="", mask=None,
                 layer_keep=None):
    """Units, scale, masks and the spatial anomalies for both components of a vector.

    The offset is left out: shifting a wind by a constant would turn the arrows.
    Value cutoffs apply to the speed, and hide both components together.
    """
    p = settings(stored)
    p["offset"] = 0.0
    lo, hi, equal = p.pop("mask_below"), p.pop("mask_above"), p.pop("mask_equal")
    between = p.get("mask_between", False)
    p["mask_below"] = p["mask_above"] = None
    p["mask_equal"] = []
    out = []
    label = file_units
    done = problem = ""
    for comp in (u, v):
        pc = dict(p)
        if pc["unit_to"]:
            src = source_unit(file_units, pc, quantity_hint)
            conv = U.conversion(src, pc["unit_to"], float(pc["density"])) if src else None
            if conv is not None and conv[1] != 0.0:
                pc["unit_to"] = ""
                problem = "a conversion with an offset doesn't apply to vectors"
        if pc["anomaly"] in ("time", "monthly", "seasonal"):
            pc["anomaly"] = "none"
        z, label, done, prob = apply(comp, lon, lat, file_units, pc, quantity_hint=quantity_hint,
                                     mask=mask, layer_keep=layer_keep)
        problem = problem or prob
        out.append(z)
    if lo is not None or hi is not None or equal:
        keep = value_keep(np.hypot(out[0], out[1]),
                          {"mask_below": lo, "mask_above": hi, "mask_equal": equal,
                           "mask_between": between})
        out = [np.where(keep, c, np.nan) for c in out]
        if "masked" not in done:
            done = f"{done}, masked" if done else "masked"
    return out[0], out[1], label, done, problem
