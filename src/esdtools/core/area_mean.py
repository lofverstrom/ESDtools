"""
area_mean.py

"How much warmer on average?": the area-weighted mean of what a layer shows
on the map, over the whole field or the part of the globe the map's view
shows, and how much of that area the significance dots mark. No Qt.

    m = area_mean(d, box=None)      an AreaMean, or None (nothing to average)
    m.text()                        "+1.23 °C · dots on 34 % of the area"

Weights: each point counts by the area of its cell (core/preprocess.py's
area_weights: a regular grid's rows by their latitude bands' areas, a
curvilinear grid's cells worked out from its corners' neighbours, a mesh's
points by cos(latitude)), so the many small cells near the poles don't count
as much as the big ones at the equator. The area-weighted mean is the usual
one for climate fields (e.g. the global mean temperature anomaly); see
xarray's "Weighted array reductions" for the same with cos(latitude):
https://docs.xarray.dev/en/stable/examples/area_weighted_temperature.html

The region: `box` (lon0, lon1, lat0, lat1) keeps the points inside it (the
view's longitude/latitude box, render/grids.view_box; None: the whole
field). Points the pre-processing left out (a region mask, missing data)
are not counted, so a masked region's mean is that region's.
"""
from __future__ import annotations

import dataclasses
from typing import Any, Optional, Sequence, Tuple

import numpy as np


@dataclasses.dataclass
class AreaMean:
    layer: str                  # the layer's name
    value: float                # the area-weighted mean
    units: str                  # as the layer has them (not yet tidied)
    region: str                 # "the whole field", or "50°S–20°N, 120°E–80°W"
    points: int                 # how many points went in
    sig_fraction: Optional[float] = None   # of the area: where the dots are (0..1)
    sig_words: str = ""         # "significant at 95 %", or "not significant ..."
    index: int = -1             # the layer's position (LayerData.index)

    def value_text(self) -> str:
        """The mean as a signed number (+1.23)."""
        return _fmt(self.value)

    def text(self) -> str:
        """The mean (and the dots' share of the area) in a line."""
        from esdtools.core.unit_text import shown
        u = shown(self.units)
        out = f"{_fmt(self.value)}{' ' + u if u else ''}"
        if self.sig_fraction is not None:
            out += f" · dots on {100.0 * self.sig_fraction:.0f} % of the area"
        return out

    def tooltip(self) -> str:
        words = (f"The area-weighted mean of {self.layer} over {self.region} "
                 f"({self.points:,} points): each point counts by the area of its grid "
                 "cell, so the small cells near the poles count less than the big ones "
                 "at the equator. Missing and masked points are left out.")
        if self.sig_fraction is not None:
            words += (f" The dots ({self.sig_words}) cover {100.0 * self.sig_fraction:.1f} % "
                      "of that area.")
        return words


def _fmt(v: float) -> str:
    """A signed number with sensible digits (+1.23, -0.0042, +1234)."""
    a = abs(v)
    if a == 0:
        return "0"
    if a >= 1000:
        return f"{v:+,.0f}"
    if a >= 1:
        return f"{v:+.2f}"
    return f"{v:+.3g}"


def lon_lat_words(box: Optional[Sequence[float]]) -> str:
    if box is None:
        return "the whole field"

    def lat(v):
        return f"{abs(v):.0f}°{'N' if v >= 0 else 'S'}" if abs(v) >= 0.5 else "0°"

    def lon(v):
        v = (v + 180.0) % 360.0 - 180.0
        return f"{abs(v):.0f}°{'E' if v >= 0 else 'W'}" if 0.5 <= abs(v) < 179.5 else \
            ("180°" if abs(v) >= 179.5 else "0°")
    lon0, lon1, lat0, lat1 = box
    return f"{lat(lat0)}–{lat(lat1)}, {lon(lon0)}–{lon(lon1)}"


def in_box(lon, lat, box: Sequence[float]) -> np.ndarray:
    """True where (lon, lat) lies in the box; longitudes in any convention,
    and a box across the date line (lon1 past 180, or lon1 < lon0) too."""
    lon0, lon1, lat0, lat1 = (float(v) for v in box)
    lon = np.asarray(lon, float)
    lat = np.asarray(lat, float)
    from esdtools.core.geo import in_lon_range
    return in_lon_range(lon, lon0, lon1) & (lat >= min(lat0, lat1) - 1e-9) & (lat <= max(lat0, lat1) + 1e-9)


def _lon_lat(whole, shape) -> Tuple[np.ndarray, np.ndarray]:
    """lon and lat as big as the field."""
    lon, lat = np.asarray(whole.lon, float), np.asarray(whole.lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and len(shape) == 2 and (lat.size, lon.size) == shape:
        return np.meshgrid(lon, lat)
    return np.broadcast_to(lon, shape), np.broadcast_to(lat, shape)


#: The last grids' cell areas (a big grid's take a moment): kept by the grid,
#: so stepping through time doesn't work them out again.
_AREAS: "dict" = {}
_AREAS_KEEP = 2
#: The last regions: for a grid and a view box, the points inside it (with a
#: cell area) and their weights. They don't change from step to step, so a
#: step only picks its values at those points (no full-grid copies).
_REGIONS: "dict" = {}
_REGIONS_KEEP = 4


def _grid_key(lon, lat, shape) -> tuple:
    lon, lat = np.asarray(lon), np.asarray(lat)
    picks = []
    for a in (lon, lat):
        flat = a.ravel()
        picks += [float(flat[i]) for i in (0, flat.size // 3, flat.size // 2, -1)] \
            if flat.size else []
    return (tuple(shape), lon.shape, lat.shape, tuple(picks))


def _keep(cache: dict, size: int, key, value):
    cache[key] = value
    while len(cache) > size:
        cache.pop(next(iter(cache)))
    return value


def _weights(whole, shape, grid: tuple) -> np.ndarray:
    from esdtools.core import preprocess as P
    w = _AREAS.get(grid)
    if w is None:
        w = np.broadcast_to(np.asarray(P.area_weights(shape, whole.lon, whole.lat), float),
                            shape)
        _keep(_AREAS, _AREAS_KEEP, grid, w)
    return w


def _region(d, shape, box, shapes=()) -> Tuple[np.ndarray, np.ndarray]:
    """(the flat indices of the points counted, their cell areas): those
    with an area, inside `box` (None: all) and in the standard regions
    `shapes` (core/ref_regions.py), when given. Kept by grid and region."""
    whole = getattr(d, "whole", d)
    grid = _grid_key(whole.lon, whole.lat, shape)
    key = (grid, None if box is None else tuple(round(float(v), 6) for v in box),
           tuple(shapes or ()))
    hit = _REGIONS.get(key)
    if hit is None:
        w = _weights(whole, shape, grid)
        ok = np.isfinite(w) & (w > 0)
        if box is not None or shapes:
            LON, LAT = _lon_lat(whole, shape)
        if box is not None:
            ok &= in_box(LON, LAT, box)
        if shapes:
            from esdtools.core import ref_regions as RR
            ok &= RR.inside(LON, LAT, list(shapes))
        at = np.flatnonzero(ok)
        hit = _keep(_REGIONS, _REGIONS_KEEP, key, (at, np.asarray(w).ravel()[at]))
    return hit


def _shape_words(shapes) -> str:
    if not shapes:
        return ""
    from esdtools.core import ref_regions as RR
    return RR.words_of(list(shapes))


def _at(values, at: np.ndarray) -> np.ndarray:
    """The values at the flat indices `at`, as floats (masked: NaN)."""
    if np.ma.isMaskedArray(values):
        return np.ma.filled(values.ravel()[at].astype(float), np.nan)
    return np.asarray(values).ravel()[at].astype(float)


def area_mean(d: Any, box: Optional[Sequence[float]] = None,
              shapes: Sequence[str] = ()) -> Optional[AreaMean]:
    """The area-weighted mean of layer `d` (a LayerData with a field: filled,
    gridded or contour) over `box` (and the standard regions `shapes`), or
    None when there is nothing to average."""
    if getattr(d, "kind", "") not in ("filled", "gridded", "contour"):
        return None
    if getattr(d, "z", None) is None or getattr(d, "view", "map") != "map":
        return None
    whole = getattr(d, "whole", d)
    shape = np.shape(whole.z)
    try:
        at, w = _region(d, shape, box, shapes)
    except (TypeError, ValueError):
        return None
    z = _at(whole.z, at)
    ok = np.isfinite(z)
    total = float(w[ok].sum())
    if not ok.any() or total <= 0:
        return None
    value = float((z[ok] * w[ok]).sum() / total)
    out = AreaMean(layer=str(getattr(d, "name", "") or "the layer"), value=value,
                   units=str(getattr(d, "units", "") or ""),
                   region=_shape_words(shapes) or lon_lat_words(box),
                   points=int(ok.sum()), index=int(getattr(d, "index", -1)))
    # Where the dots are (as render/fields.significance_spec marks them).
    p, sig = getattr(whole, "pvalue", None), getattr(d, "sig", None)
    if p is not None and sig is not None and d.settings.get("sig_show", True):
        if np.shape(p) == shape:
            p = _at(p, at)
            hit = sig.significant(p)
            if d.settings.get("sig_mark") == "not":
                hit = np.isfinite(p) & ~hit
            out.sig_fraction = float(w[ok & hit].sum() / total)
            words = getattr(sig, "words", "") or "significant"
            out.sig_words = ("not " + words) if d.settings.get("sig_mark") == "not" else words
    return out


def map_mean(layers: Sequence[Any], box: Optional[Sequence[float]] = None
             ) -> Optional[AreaMean]:
    """The mean of the top layer that has one (a shaded layer first, then
    contour lines), as the map shows it."""
    for kinds in (("filled", "gridded"), ("contour",)):
        for d in reversed(list(layers)):
            if getattr(d, "kind", "") in kinds and d.settings.get("visible", True) is not False:
                m = area_mean(d, box)
                if m is not None:
                    return m
    return None
