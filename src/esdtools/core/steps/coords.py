"""
coords.py

Step: latitude and longitude in radians. Some files (ICON's grids, some
reanalysis tools) store them in radians; when the coordinates say so
("units": "radian") they are turned into degrees as they are read, but
without units a map of them is squeezed into a few degrees around 0°, 0°.
On, this step says they are radians: the file's latitude and longitude
coordinates get "units": "radian", so everything that reads them (the map,
time series, the exported scripts) turns them into degrees.

The coordinates belong to the file, so every layer of the file follows
(like the Calendar step); the setting is kept with each layer so a saved
plot puts it back (match_file). The Load Data page's data check
(core/data_check.py) offers it when the numbers look like radians.
"""
from __future__ import annotations

from typing import Any, Dict

import numpy as np

from esdtools.core.steps import Field, Step, register

KEY = "coords_radians"
#: What the file said before (per DatasetInfo): {coordinate: its units or None}.
_ORIGINAL = "_coords_radians_was"


def active(p: Dict[str, Any]) -> bool:
    return bool(p.get(KEY))


def _coord_names(info) -> set:
    names = set()
    for v in getattr(info, "variables", {}).values():
        for n in (getattr(v, "lat_name", ""), getattr(v, "lon_name", "")):
            if n:
                names.add(n)
    return names


def _datasets(info):
    out = []
    for ds in (getattr(info, "dataset", None), getattr(info, "raw_dataset", None)):
        if ds is not None and all(ds is not o for o in out):
            out.append(ds)
    return out


def match_file(spec, info) -> bool:
    """The file's coordinates as the layer says (radians or as they were).
    Returns whether they changed."""
    if info is None:
        return False
    was = getattr(info, _ORIGINAL, None)
    if (spec.processing or {}).get(KEY) is None:
        # A layer that doesn't say takes the file's (another layer turned it on).
        if was is not None:
            spec.processing = dict(spec.processing or {}, **{KEY: True})
        return False
    want = bool(spec.processing.get(KEY))
    if want == (was is not None):
        return False
    names = _coord_names(info)
    if want:
        saved = {}
        for ds in _datasets(info):
            for n in names:
                if n in ds.variables:
                    attrs = ds.variables[n].attrs
                    saved.setdefault(n, attrs.get("units"))
                    attrs["units"] = "radian"
        setattr(info, _ORIGINAL, saved)
    else:
        for ds in _datasets(info):
            for n, units in (was or {}).items():
                if n in ds.variables:
                    attrs = ds.variables[n].attrs
                    if units is None:
                        attrs.pop("units", None)
                    else:
                        attrs["units"] = units
        setattr(info, _ORIGINAL, None)
    try:
        from esdtools.core import lru
        lru.forget_path(getattr(info, "path", ""))    # what was read in degrees goes
    except Exception:                                 # noqa: BLE001
        pass
    return True


def _match_unplaced(spec, info, var, p) -> bool:
    """A variable without a latitude and longitude of its own, drawn against
    the ones picked (described again with them: data_model.describe_variable
    `use`), or left without (as it was) when none are picked."""
    from esdtools.core import data_model as dm
    before = getattr(var, _BEFORE, None) or var
    if not picked(p):
        if before is var:
            return False
        info.variables[spec.variable] = before
        _forget(info)
        return True
    want = (p.get(COORDS_LAT), p.get(COORDS_LON))
    if before is not var and (var.lat_name, var.lon_name) == want:
        return False
    lats, lons = coordinate_choices(info, before)
    if want[0] not in lats or want[1] not in lons:
        return False                               # (not in this file: as it is)
    ds = info.dataset
    missing = [n for n in want if n not in ds.coords]
    if missing:
        info.dataset = ds.set_coords(missing)
    new = dm.describe_variable(info.dataset, spec.variable, use=want)
    setattr(new, _BEFORE, before)
    info.variables[spec.variable] = new
    _forget(info)
    return True


def _forget(info) -> None:
    """What was read of the file with the coordinates before."""
    try:
        from esdtools.core import lru
        lru.forget_path(getattr(info, "path", ""))
    except Exception:                                 # noqa: BLE001
        pass
    try:
        from esdtools.render import layer_data
        layer_data._COORDS.clear()
    except Exception:                                 # noqa: BLE001
        pass


register(Step(
    key="coords", title="Coordinates", card="coords", stage="read", order=6,
    defaults={KEY: False},
    description="Latitude and longitude stored in radians without saying so: turned into "
                "degrees as they are read (for every layer of the file).",
    active=active,
    fields=(Field(KEY, "In radians", "switch",
                  tip="The file's latitude and longitude are radians, not degrees"),)))


# ---------------------------------------------------------------------------
# Which latitude and longitude to plot against (a staggered grid)
# ---------------------------------------------------------------------------
# Models on staggered grids store more than one set of coordinates: CESM's
# ocean (POP) and sea ice (CICE) have the T points (TLAT, TLONG) and the U
# points (ULAT, ULONG), NEMO has nav_lat/nav_lon and glamt/gphit ... A
# variable says which it belongs to (its "coordinates" attribute), but it can
# be useful to draw it against the others (a U-grid field over a T-grid one,
# or the grid it is really on when the file says otherwise). This picks the
# pair for a variable: COORDS_LAT and COORDS_LON name them ("" each: the
# variable's own). The choice belongs to the variable in that file, so every
# layer of it follows (match_coords); it is kept with each layer so a saved
# plot puts it back.

COORDS_LAT = "coords_lat"
COORDS_LON = "coords_lon"
#: On a VarInfo: the latitude and longitude it had before a pick.
_OWN = "_coords_own"


def picked(p: Dict[str, Any]) -> bool:
    return bool(p.get(COORDS_LAT)) and bool(p.get(COORDS_LON))


def _pair_name(lat: str) -> list:
    """The longitude names a latitude's name suggests: TLAT -> TLONG, TLON;
    nav_lat -> nav_lon; gphit -> glamt; lat_u -> lon_u."""
    out = []
    low = lat.lower()
    for a, bs in (("lat", ("lon", "long")), ("gphi", ("glam",))):
        i = low.find(a)
        if i >= 0:
            for b in bs:
                cand = lat[:i] + (b.upper() if lat[i:i + len(a)].isupper() else b) \
                    + lat[i + len(a):]
                out.append(cand)
    return out


def coordinate_pairs(info, var) -> list:
    """The (latitude, longitude) pairs a variable can be drawn against: the
    file's latitude and longitude coordinates on the same dimensions as its
    own (2-D on a curvilinear grid, 1-D on a regular one), paired by name
    (TLAT with TLONG), its own first."""
    ds = getattr(info, "dataset", None)
    if ds is None or var is None or not var.lat_name or not var.lon_name \
            or var.grid == "unstructured":
        return []
    from esdtools.core import data_model as dm
    own = getattr(var, _OWN, None) or (var.lat_name, var.lon_name)
    try:
        want = set(ds.variables[own[0]].dims)
    except KeyError:
        return []
    lats, lons = [], []
    for name in ds.variables:
        name = str(name)
        v = ds.variables[name]
        if set(str(d) for d in v.dims) != {str(d) for d in want} or v.ndim != len(want):
            continue
        try:
            role = dm._coord_role(ds, name)
        except Exception:                          # noqa: BLE001
            continue
        (lats if role == "lat" else lons if role == "lon" else []).append(name)
    pairs = []
    for lat in lats:
        match = next((c for c in _pair_name(lat) if c in lons), None)
        if match is None and len(lats) == 1 and len(lons) == 1:
            match = lons[0]
        if match is not None:
            pairs.append((lat, match))
    pairs.sort(key=lambda p: p != tuple(own))
    return pairs


#: On a VarInfo made from a pick for a variable without a latitude and
#: longitude of its own: the VarInfo it had before (put back without a pick).
_BEFORE = "_coords_before"


def unplaced(var, ds=None) -> bool:
    """A variable with no latitude and longitude found for it (and none
    picked yet): one to pick them for. With the dataset `ds`, also one drawn
    against bare dimensions (no coordinate values: its grid's indices)."""
    if var is None or getattr(var, _BEFORE, None) is not None:
        return False
    if getattr(var, "reason", "") == "no latitude / longitude":
        return True
    return bool(ds is not None and var.plottable and var.grid == "regular" and var.lat_name
                and var.lat_name not in ds.variables and var.lon_name not in ds.variables)


def _grid_dims(var) -> tuple:
    """A variable without latitude and longitude: its last two dimensions of
    more than one point (besides time), where a map's would be."""
    dims = [d for d in var.dims if d != var.time_dim and var.size_of(d) > 1]
    return tuple(dims[-2:]) if len(dims) >= 2 else ()


def _span(info, ds, name: str):
    """(smallest, largest) of a variable's values, or None: kept with the
    file's description, since the lists ask often (every variable shown)."""
    memo = info.__dict__.setdefault("_coord_spans", {})
    key = (id(ds), name)
    if key not in memo:
        try:
            values = np.asarray(ds.variables[name].values, float)
            memo[key] = (float(np.nanmin(values)), float(np.nanmax(values)))
        except (TypeError, ValueError):
            memo[key] = None
    return memo[key]


def coordinate_choices(info, var) -> tuple:
    """(latitudes, longitudes): the variables of the file a variable can be
    drawn against, each on the same dimensions as its own coordinates (its
    own first, then the likeliest: coord_score), with values that can be a
    latitude (within ±90) or a longitude (within -180 to 360). Any of them,
    not only those named so: the automatic choice can't foresee every file.
    A variable with none of its own (unplaced, or one picked for it): the
    file's 2-D variables on its last two dimensions."""
    ds = getattr(info, "dataset", None)
    if var is None:
        return [], []
    var = getattr(var, _BEFORE, None) or var
    free = unplaced(var, ds)
    if ds is None or (not free and (not var.lat_name or not var.lon_name)):
        return [], []
    from esdtools.core import data_model as dm
    own = (None, None) if free else (getattr(var, _OWN, None) or (var.lat_name, var.lon_name))
    grid = _grid_dims(var) if free else ()
    if free and not grid:
        return [], []
    out = []
    for k, (role, limit) in enumerate((("lat", 90.0), ("lon", 360.0))):
        try:
            want = tuple(str(d) for d in ds.variables[own[k]].dims) if not free else grid
        except KeyError:
            out.append([])
            continue
        names = []
        for name in ds.variables:
            name = str(name)
            v = ds.variables[name]
            kind = getattr(getattr(v, "dtype", None), "kind", "f")
            dims = tuple(str(d) for d in v.dims)
            if name == var.name or kind not in "fiu" or not (
                    dims == want or (free and set(dims) == set(want) and len(dims) == 2)):
                continue
            if getattr(v, "values", None) is None or getattr(v, "size", 0) > 2_000_000:
                # (too big to read through, or nothing to read: by its name and units)
                ok = dm._coord_role(ds, name) == role
            else:
                span = _span(info, ds, name)
                if span is None:
                    continue
                lo, hi = span
                ok = (-limit <= lo and hi <= limit) if role == "lat" else \
                    (-180.0 <= lo and hi <= 360.0)
            if ok or name == own[k]:
                names.append(name)
        names.sort(key=lambda n: (n != own[k], -dm.coord_score(ds, n, role), n))
        out.append(names)
    return out[0], out[1]


def match_coords(spec, info) -> bool:
    """The layer's variable drawn against the coordinates the layer picked
    (or its own again). Returns whether they changed."""
    if info is None or not spec.variable:
        return False
    var = getattr(info, "variables", {}).get(spec.variable)
    if var is None:
        return False
    p = spec.processing or {}
    if unplaced(var, getattr(info, "dataset", None)) or getattr(var, _BEFORE, None) is not None:
        return _match_unplaced(spec, info, var, p)
    own = getattr(var, _OWN, None) or (var.lat_name, var.lon_name)
    want = (p.get(COORDS_LAT), p.get(COORDS_LON)) if picked(p) else own
    if (var.lat_name, var.lon_name) == tuple(want):
        return False
    if tuple(want) != tuple(own):
        lats, lons = coordinate_choices(info, var)
        if want[0] not in lats or want[1] not in lons:
            return False                           # (not in this file: as it is)
    if getattr(var, _OWN, None) is None:
        setattr(var, _OWN, (var.lat_name, var.lon_name))
    # Coordinates of the dataset, so the variable carries them when read.
    ds = info.dataset
    missing = [n for n in want if n not in ds.coords]
    if missing:
        info.dataset = ds.set_coords(missing)
    var.lat_name, var.lon_name = want
    if tuple(want) == tuple(own):
        setattr(var, _OWN, None)
    _forget(info)
    return True


register(Step(
    key="coords_pick", title="Coordinates to draw against", card="coords", stage="read",
    order=7, defaults={COORDS_LAT: "", COORDS_LON: ""},
    description="Drawn against another latitude and longitude of the file (a staggered "
                "grid's T or U points, or the right ones when the automatic choice took "
                "the wrong), for every layer of this variable.",
    active=picked))
