"""
variables.py

What each dimension of a variable is (time, level, latitude, longitude),
from CF attributes first and names as a fallback; VarInfo; the grid's
coordinates (geographic, staggered, unstructured); vector components.

Part of what was core/data_model.py, which still offers every name here.
No Qt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from esdtools.core import lazy

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")


# ---------------------------------------------------------------------------
# Recognising dimensions
# ---------------------------------------------------------------------------
# Names are a fallback. CF attributes (axis, standard_name, units, positive)
# are checked first because they are what well-formed files actually promise;
# the name lists catch the many files that are not well formed.
TIME_NAMES = {"time", "t", "valid_time", "time_counter", "date", "times",
              "time1", "time2", "ocean_time", "xtime"}
LEVEL_NAMES = {"lev", "ilev", "level", "levels", "plev", "plev19", "plev8",
               "pressure", "isobaricinhpa", "pres", "z", "depth", "height",
               "alt", "altitude", "sigma", "z_t", "z_w", "deptht", "depthu",
               "depthv", "olevel", "pfull", "phalf", "bottom_top",
               "model_level_number", "hybrid", "lv_isbl0", "nlev", "zlev",
               "st_ocean", "sw_ocean", "rho", "moc_z", "z_t_150m", "z_w_top", "z_w_bot"}
LAT_NAMES = {"lat", "latitude", "nav_lat", "y", "yh", "yq", "rlat", "yc",
             "south_north", "nlat", "lat_t", "lat_u", "gridlat", "grid_yt",
             "xlat", "yt_ocean", "yu_ocean", "j", "nj", "lat_aux_grid"}
LON_NAMES = {"lon", "longitude", "nav_lon", "x", "xh", "xq", "rlon", "xc",
             "west_east", "nlon", "lon_t", "lon_u", "gridlon", "grid_xt",
             "xlong", "xt_ocean", "xu_ocean", "i", "ni"}
LAT_UNITS = {"degrees_north", "degree_north", "degree_n", "degrees_n",
             "degreen", "degreesn"}
LON_UNITS = {"degrees_east", "degree_east", "degree_e", "degrees_e",
             "degreee", "degreese"}
VERTICAL_UNITS = {"pa", "hpa", "mb", "mbar", "millibar", "bar", "m", "km",
                  "level", "layer", "sigma_level", "1",
                  # (POP's depths: moc_z, z_t, z_w in centimetres)
                  "cm", "centimeter", "centimeters", "centimetre", "centimetres",
                  "meter", "meters", "metre", "metres", "dbar", "decibar"}
VERTICAL_STD = {"air_pressure", "altitude", "height", "depth",
                "atmosphere_hybrid_sigma_pressure_coordinate",
                "atmosphere_sigma_coordinate", "model_level_number",
                "ocean_sigma_coordinate", "ocean_s_coordinate",
                "atmosphere_ln_pressure_coordinate", "geopotential_height"}


def _attr(obj, key: str) -> str:
    try:
        return str(obj.attrs.get(key, "")).strip()
    except AttributeError:
        return ""


def _is_time_values(values) -> bool:
    """True for datetime64 arrays and arrays of cftime objects."""
    dtype = getattr(values, "dtype", None)
    if dtype is None:
        return False
    if np.issubdtype(dtype, np.datetime64):
        return True
    if dtype == object and getattr(values, "size", 0):
        first = values.ravel()[0]
        return hasattr(first, "calendar") and hasattr(first, "year")
    return False


def _named_like(name: str, word: str) -> bool:
    """A name such as lat_aux_grid, lat_t or ulat (a coordinate without the
    attributes that would say it is a latitude): `word` as a part of it."""
    parts = re.split(r"[_\W\d]+", name)
    return word in parts or name.startswith(word + "_") or name.endswith("_" + word)


def _within(coord, limit: float) -> bool:
    """Numeric values, all within ±limit (latitudes: 90; longitudes: 360)."""
    if coord is None:
        return False
    try:
        values = np.asarray(coord.values if coord.size < 2_000_000 else coord[:1000].values,
                            float)
        finite = values[np.isfinite(values)]
        return finite.size > 0 and float(np.abs(finite).max()) <= limit
    except (TypeError, ValueError):
        return False


def dimension_role(ds, dim: str) -> str:
    """'time', 'level', 'lat', 'lon' or 'other' for a dimension of `ds`."""
    coord = ds.variables[dim] if dim in ds.variables else None
    axis = _attr(coord, "axis").upper() if coord is not None else ""
    std = _attr(coord, "standard_name").lower() if coord is not None else ""
    units = _attr(coord, "units").lower().replace(" ", "_") if coord is not None else ""
    positive = _attr(coord, "positive") if coord is not None else ""
    name = dim.lower()

    if axis == "T" or std == "time" or name in TIME_NAMES \
            or (coord is not None and _is_time_values(coord.values if coord.size < 2_000_000 else coord[:1].values)) \
            or " since " in units.replace("_", " "):
        return "time"
    if axis == "Y" or std in ("latitude", "grid_latitude", "projection_y_coordinate") \
            or units in LAT_UNITS or name in LAT_NAMES \
            or (_named_like(name, "lat") and _within(coord, 90.0)):
        return "lat"
    if axis == "X" or std in ("longitude", "grid_longitude", "projection_x_coordinate") \
            or units in LON_UNITS or name in LON_NAMES \
            or (_named_like(name, "lon") and _within(coord, 360.0)):
        return "lon"
    if axis == "Z" or positive or std in VERTICAL_STD or name in LEVEL_NAMES \
            or (coord is not None and units in VERTICAL_UNITS and name not in ("bnds", "nbnd")):
        return "level"
    return "other"


def _coord_role(ds, name: str) -> str:
    """Like dimension_role, for an auxiliary coordinate such as TLAT or nav_lon.
    A name that only ends like one (LANDM_COSLAT, "smoothed land fraction")
    isn't one when its long name says it is something else."""
    var = ds.variables[name]
    std = _attr(var, "standard_name").lower()
    units = _attr(var, "units").lower().replace(" ", "_")
    lname = name.lower()
    long_name = _attr(var, "long_name").lower()

    def says_other(word):
        return bool(long_name) and word not in long_name

    if std == "latitude" or units in LAT_UNITS or lname in LAT_NAMES \
            or (lname.endswith("lat") and not says_other("lat")):
        return "lat"
    if std == "longitude" or units in LON_UNITS or lname in LON_NAMES \
            or ((lname.endswith("lon") or lname.endswith("long")) and not says_other("lon")):
        return "lon"
    return "other"


def coord_score(ds, name: str, role: str) -> int:
    """How surely `name` is the file's latitude (role "lat") or longitude:
    its standard name and units (what CF promises) count most, then a name
    of the usual ones (lat, nav_lon), then one that starts so. The best is
    taken when there are several (lat over LANDM_COSLAT)."""
    var = ds.variables[name]
    std = _attr(var, "standard_name").lower()
    units = _attr(var, "units").lower().replace(" ", "_")
    lname = name.lower()
    want = "latitude" if role == "lat" else "longitude"
    score = 0
    score += 4 if std == want else 0
    score += 4 if units in (LAT_UNITS if role == "lat" else LON_UNITS) else 0
    score += 3 if lname in (LAT_NAMES if role == "lat" else LON_NAMES) else 0
    score += 2 if want[:3] in _attr(var, "long_name").lower() else 0
    score += 1 if lname.startswith(role) else 0
    return score


# ---------------------------------------------------------------------------
# What a variable looks like
# ---------------------------------------------------------------------------
@dataclass
class VarInfo:
    name: str
    long_name: str = ""
    units: str = ""
    standard_name: str = ""
    dims: Tuple[str, ...] = ()
    shape: Tuple[int, ...] = ()
    time_dim: Optional[str] = None
    #: The dimension the "Level" control selects on. Usually a vertical axis;
    #: for a variable with no vertical axis but one other extra dimension
    #: (an ensemble member, say) it is that dimension instead.
    level_dim: Optional[str] = None
    y_dim: Optional[str] = None
    x_dim: Optional[str] = None
    #: Dimensions nothing in the UI selects on. Taken at index 0.
    extra_dims: Tuple[str, ...] = ()
    #: Names of the latitude / longitude coordinates to plot against. Equal
    #: to y_dim / x_dim on a regular grid; 2-D auxiliary coordinates on a
    #: curvilinear one (TLAT/TLONG, nav_lat/nav_lon).
    lat_name: Optional[str] = None
    lon_name: Optional[str] = None
    plottable: bool = False
    #: Why not, when plottable is False.
    reason: str = ""
    #: "regular" (1-D lat and lon), "curvilinear" (2-D lat and lon) or
    #: "unstructured" (one dimension of cells, with 1-D lat and lon on it).
    #: An unstructured variable has y_dim == x_dim == its cell dimension.
    grid: str = "regular"
    #: Stations (an unstructured "mesh" of scattered points, CF featureType
    #: point or timeSeries: a table of stations, core/readers.py): drawn as dots.
    points: bool = False
    #: Can be drawn as a Section or Hovmöller (numeric, at least one dimension
    #: longer than one), and why not.
    section_ok: bool = False
    section_reason: str = ""


    @property
    def dim_group(self) -> str:
        """How the Variable list groups it: '2-D', '3-D', '4-D', '5-D', … or
        'Other'. Each dimension count gets its own group rather than lumping
        4-D, 5-D and up together, so a field like MOC (5-D) isn't mixed in
        with an ordinary 4-D one.

        Counted as the dimensions a map is made from: lat x lon is 2-D, with
        time 3-D, with time and level 4-D. An unstructured field's one cell
        dimension counts as two, so it sits with the gridded fields it is
        like (ncells is a 2-D map, time x ncells a 3-D field).
        """
        if not self.plottable:
            return "Other"
        n = len(self.dims) + (1 if self.grid == "unstructured" else 0)
        return f"{max(2, n)}-D"

    def size_of(self, dim: Optional[str]) -> int:
        if dim is None or dim not in self.dims:
            return 0
        return self.shape[self.dims.index(dim)]

    @property
    def horizontal_shape(self) -> Tuple[int, int]:
        return (self.size_of(self.y_dim), self.size_of(self.x_dim))


def _unstructured_coords(ds, da, dims, roles):
    """(cell_dim, lat_name, lon_name) for a field on an unstructured mesh, or None.

    That is a dimension of cells (not time or level) carrying 1-D latitude and
    longitude coordinates of its own: ICON's clat/clon on ncells, MPAS's
    latCell/lonCell on nCells, CAM-SE's lat/lon on ncol, FESOM's on nod2.
    """
    candidates = [d for d in dims if roles.get(d) in ("other", "lat", "lon")]
    if not candidates:
        return None
    names = _attr(da, "coordinates").split() + [str(c) for c in da.coords] + \
        [str(v) for v in ds.variables]
    for cell_dim in candidates:
        found = {"lat": [], "lon": []}
        for cname in dict.fromkeys(names):
            var = ds.variables.get(cname) if hasattr(ds.variables, "get") else None
            if var is None or tuple(str(d) for d in var.dims) != (cell_dim,) or cname == cell_dim:
                continue
            role = _coord_role(ds, cname)
            lname = cname.lower()
            if role == "other":
                role = "lat" if lname.startswith("lat") else "lon" if lname.startswith("lon") else "other"
            if role in found:
                found[role].append(cname)
        # The surest of each (lat rather than LANDM_COSLAT: coord_score).
        lat = max(found["lat"], key=lambda n: coord_score(ds, n, "lat"), default=None)
        lon = max(found["lon"], key=lambda n: coord_score(ds, n, "lon"), default=None)
        if lat and lon:
            return cell_dim, lat, lon
    return None


def geographic_coords(ds):
    """(ds, {name: dropped dims}): latitude and longitude kept as data
    variables made the dataset's coordinates, so the fields beside them are
    drawn on that grid: 2-D, a curvilinear grid; 1-D on a dimension of their
    own (ncol, ncells), an unstructured mesh (CAM-SE's cubed sphere, ICON).

    Some files (ice-sheet model input such as CISM's, files written with
    "lat" and "lon" as ordinary variables) carry the geography as data
    variables that no field's `coordinates` attribute names, sometimes with
    a time axis of length one (lat(time, y1, x1)), on dimensions whose own
    coordinates are in metres (x1, y1) or have none. Read as they are, the
    fields were placed at x1 and y1 as if those were degrees: nothing on
    the map; on a mesh, the fields came without their places and weren't
    drawn at all. Here the one latitude and longitude pair on the same one
    or two dimensions (of more than one point each) becomes coordinates, the
    length-one axes taken away. Nothing changes when those dimensions are
    already in degrees.

    Borrowed: xarray's Dataset.drop_vars and assign_coords
    (https://docs.xarray.dev/en/stable/generated/xarray.Dataset.assign_coords.html)."""
    try:
        names = [str(n) for n in ds.data_vars]
    except Exception:                          # noqa: BLE001 - not a dataset
        return ds, {}

    def big(var):
        return tuple(str(d) for d, n in zip(var.dims, var.shape, strict=True) if int(n) > 1)

    found = {"lat": [], "lon": []}
    for name in names:
        var = ds[name]
        dims = big(var)
        if len(dims) not in (1, 2) or var.dtype.kind not in "fiu":
            continue
        role = _coord_role(ds, name)
        if role in found and _within(var, 90.0 if role == "lat" else 360.0):
            found[role].append((name, dims))
    for role in found:                         # (the surest first: coord_score)
        found[role].sort(key=lambda nd: -coord_score(ds, nd[0], role))
    pair = next(((la, lo, set(dl)) for la, dl in found["lat"] for lo, do in found["lon"]
                 if set(dl) == set(do)), None)
    if pair is None:
        return ds, {}
    lat, lon, dims = pair

    def in_degrees(dim):
        coord = ds.variables[dim] if dim in ds.variables else None
        if coord is None:
            return False
        units = _attr(coord, "units").lower().replace(" ", "_")
        std = _attr(coord, "standard_name").lower()
        return units in LAT_UNITS or units in LON_UNITS or std in ("latitude", "longitude")

    if all(in_degrees(d) for d in dims):
        return ds, {}
    out, dropped = {}, {}
    for name in (lat, lon):
        var = ds[name]
        ones = [str(d) for d, n in zip(var.dims, var.shape, strict=True) if int(n) == 1 and str(d) not in dims]
        if ones:
            var = var.isel({d: 0 for d in ones}, drop=True)
        out[name] = var.variable               # (no coordinates of its own to align)
        dropped[name] = tuple(ones)
    try:
        ds = ds.drop_vars([lat, lon]).assign_coords(out)
    except Exception:                          # noqa: BLE001 - left as it was
        return ds, {}
    return ds, dropped


def stagger_latlon(lat, lon, axes, along=None):
    """Latitudes and longitudes between the points of `lat` and `lon` (2-D
    arrays), along the axes in `axes` (0, 1 or both), worked out on the
    sphere (unit vectors weighted and added), so a cell across 180° or round
    a pole comes out right. Where a staggered grid's velocities sit (CISM's
    x0, y0 beside x1, y1). `along`: {axis: (the grid's coordinate values,
    the staggered ones)}, to put each point where the file says it is
    between its two neighbours; without it, halfway. Longitudes come back
    in the range the input used (0..360 or -180..180).

    Borrowed: the weighted average of unit vectors as a point between points
    on a sphere (the "geographic midpoint", e.g. Snyder 1987, Map
    Projections: a Working Manual, USGS PP 1395)."""
    la, lo = np.deg2rad(np.asarray(lat, float)), np.deg2rad(np.asarray(lon, float))
    xyz = [np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]
    for axis in axes:
        n = xyz[0].shape[axis]
        t = np.full(n - 1, 0.5)
        if along and along.get(axis) is not None:
            coarse, fine = (np.asarray(v, float) for v in along[axis])
            with np.errstate(invalid="ignore", divide="ignore"):
                t = (fine - coarse[:-1]) / (coarse[1:] - coarse[:-1])
            t = np.where(np.isfinite(t), np.clip(t, 0.0, 1.0), 0.5)
        shape = [1, 1]
        shape[axis] = n - 1
        t = t.reshape(shape)
        a = [slice(None)] * 2
        b = [slice(None)] * 2
        a[axis], b[axis] = slice(0, n - 1), slice(1, n)
        xyz = [c[tuple(a)] * (1.0 - t) + c[tuple(b)] * t for c in xyz]
    x, y, z = xyz
    out_lat = np.rad2deg(np.arctan2(z, np.hypot(x, y)))
    out_lon = np.rad2deg(np.arctan2(y, x))
    if np.nanmin(np.asarray(lon, float)) >= 0.0:
        out_lon = out_lon % 360.0
    return out_lat, out_lon


def _coord_values(ds, dim: str):
    """A dimension's own 1-D coordinate values, or None."""
    if dim not in ds.variables or ds.variables[dim].ndim != 1:
        return None
    try:
        return np.asarray(ds.variables[dim].values, float)
    except (TypeError, ValueError):
        return None


def _staggered_partner(ds, dim: str, other: str) -> bool:
    """Whether dimension `other` is `dim`'s staggered one: a point fewer,
    each of its coordinate values between two neighbours of `dim`'s (CISM's
    x0 and x1: halfway, or anywhere between, as ISMIP6's files have them),
    or, without coordinate values, the same name but for its digits (x0, x1)."""
    if other == dim or int(ds.sizes[other]) != int(ds.sizes[dim]) - 1 or int(ds.sizes[dim]) < 3:
        return False
    a, b = _coord_values(ds, dim), _coord_values(ds, other)
    if a is not None and b is not None:
        lo, hi = np.minimum(a[:-1], a[1:]), np.maximum(a[:-1], a[1:])
        return bool(np.all((b > lo) & (b < hi)))
    if a is not None or b is not None:
        return False
    return re.sub(r"\d+", "", dim) == re.sub(r"\d+", "", other) != ""


def staggered_coords(ds):
    """(ds, made): a latitude and longitude for the variables on a staggered
    grid's other points. ISMIP6 and CISM files keep the ice velocities
    (usfc, vsfc) on x0, y0, between the x1, y1 points that `lat` and `lon`
    are on, so those fields had no latitude or longitude and couldn't be
    drawn as maps. Their own are made here, between the points of the
    file's 2-D lat and lon (stagger_latlon), as coordinates named after
    them (lat_y0_x0, lon_y0_x0). `made` says how, for the exported scripts.

    Borrowed: xarray's Dataset.assign_coords, as geographic_coords."""
    try:
        coords = [str(n) for n in ds.variables if ds.variables[n].ndim == 2
                  and ds.variables[n].dtype.kind in "fiu"]
    except Exception:                          # noqa: BLE001 - not a dataset
        return ds, []
    lats = [n for n in coords if _coord_role(ds, n) == "lat"]
    lons = [n for n in coords if _coord_role(ds, n) == "lon"]
    lats.sort(key=lambda n: -coord_score(ds, n, "lat"))
    pair = next(((la, lo) for la in lats for lo in lons
                 if ds.variables[la].dims == ds.variables[lo].dims), None)
    if pair is None:
        return ds, []
    lat, lon = pair
    ya, xa = (str(d) for d in ds.variables[lat].dims)
    taken = {tuple(str(d) for d in ds.variables[n].dims) for n in lats}
    wanted = {}
    for name in ds.data_vars:
        dims = [str(d) for d in ds[name].dims if int(ds.sizes[d]) > 1]
        if len(dims) < 2:
            continue
        ty, tx = dims[-2], dims[-1]
        if (ty, tx) in taken or (ty, tx) in wanted:
            continue
        sy = ty == ya or _staggered_partner(ds, ya, ty)
        sx = tx == xa or _staggered_partner(ds, xa, tx)
        if sy and sx and (ty, tx) != (ya, xa):
            wanted[(ty, tx)] = tuple(a for a, (t, s) in enumerate(((ty, ya), (tx, xa)))
                                     if t != s)
    if not wanted:
        return ds, []
    made, new = [], {}
    try:
        lat_v = ds.variables[lat].values
        lon_v = ds.variables[lon].values
    except Exception:                          # noqa: BLE001 - as it is
        return ds, []
    for (ty, tx), axes in wanted.items():
        # Where the file puts the staggered points between its own (each
        # axis whose both dimensions have coordinate values).
        along = {}
        for axis, (fine, coarse) in enumerate(((ty, ya), (tx, xa))):
            if axis in axes and _coord_values(ds, coarse) is not None \
                    and _coord_values(ds, fine) is not None:
                along[axis] = (coarse, fine)
        la, lo = stagger_latlon(lat_v, lon_v, axes,
                                {k: (_coord_values(ds, c), _coord_values(ds, f))
                                 for k, (c, f) in along.items()})
        new_lat, new_lon = f"{lat}_{ty}_{tx}", f"{lon}_{ty}_{tx}"
        if new_lat in ds.variables or new_lon in ds.variables:
            continue
        where = f"at the {ty}, {tx} points (between those of {lat} and {lon})"
        new[new_lat] = ((ty, tx), la, {"standard_name": "latitude", "units": "degrees_north",
                                       "long_name": f"latitude {where}"})
        new[new_lon] = ((ty, tx), lo, {"standard_name": "longitude", "units": "degrees_east",
                                       "long_name": f"longitude {where}"})
        made.append({"lat": lat, "lon": lon, "new_lat": new_lat, "new_lon": new_lon,
                     "dims": (ty, tx), "axes": axes, "along": along})
    if not new:
        return ds, []
    try:
        ds = ds.assign_coords(new)
    except Exception:                          # noqa: BLE001 - left as it was
        return ds, []
    return ds, made


#: Where a variable's units may be written, the CF name first: other
#: spellings, and GRIB's own (a file converted from GRIB with cfgrib or
#: ecCodes may carry only "GRIB_units").
UNIT_ATTRS = ("units", "Units", "UNITS", "unit", "GRIB_units")


def units_of(da) -> str:
    """A variable's units, from the first of UNIT_ATTRS it has."""
    for key in UNIT_ATTRS:
        text = _attr(da, key)
        if text:
            return text
    return ""


def describe_variable(ds, name: str, use: Optional[Tuple[str, str]] = None) -> VarInfo:
    """Work out the role of each of a variable's dimensions. `use`: the
    (latitude, longitude) to draw it against, chosen by hand (Load Data and
    Pre-process: core/steps/coords.py), whatever their names say."""
    da = ds[name]
    info = VarInfo(
        name=name,
        long_name=_attr(da, "long_name") or _attr(da, "description"),
        units=units_of(da),
        standard_name=_attr(da, "standard_name"),
        dims=tuple(str(d) for d in da.dims),
        shape=tuple(int(s) for s in da.shape),
    )
    roles = {d: dimension_role(ds, d) for d in info.dims}

    def first(role):
        return next((d for d in info.dims if roles[d] == role), None)

    info.time_dim = first("time")
    info.y_dim = first("lat")
    info.x_dim = first("lon")
    vertical = first("level")

    # Curvilinear grids: the dimensions are anonymous (nj, ni / y, x) and the
    # geography lives in 2-D auxiliary coordinates named by `coordinates`.
    aux_lat = aux_lon = None
    candidates = _attr(da, "coordinates").split() + [str(c) for c in da.coords]
    if use and all(n in ds.variables and ds.variables[n].ndim == 2 for n in use):
        aux_lat, aux_lon = use
        candidates = []
    for cname in dict.fromkeys(candidates):
        if cname not in ds.variables or ds.variables[cname].ndim != 2:
            continue
        role = _coord_role(ds, cname)
        if role == "lat" and aux_lat is None:
            aux_lat = cname
        elif role == "lon" and aux_lon is None:
            aux_lon = cname
    if aux_lat and aux_lon and set(ds.variables[aux_lat].dims) <= set(info.dims):
        y_dim, x_dim = (str(d) for d in ds.variables[aux_lat].dims)
        if info.y_dim is None or info.x_dim is None or {info.y_dim, info.x_dim} != {y_dim, x_dim}:
            info.y_dim, info.x_dim = y_dim, x_dim
        info.lat_name, info.lon_name = aux_lat, aux_lon
        info.grid = "curvilinear"
    else:
        info.lat_name, info.lon_name = info.y_dim, info.x_dim
        cells = (_unstructured_coords(ds, da, info.dims, roles)
                 if info.y_dim is None or info.x_dim is None else None)
        if cells is not None:
            cell_dim, info.lat_name, info.lon_name = cells
            info.y_dim = info.x_dim = cell_dim
            info.grid = "unstructured"
            feature = str(getattr(ds, "attrs", {}).get("featureType", "")).lower()
            info.points = feature in ("point", "timeseries")

    # A dimension taken for a level by its units (x0, y0 in metres) that is
    # the grid's own is not the level.
    if vertical is not None and vertical in (info.y_dim, info.x_dim):
        vertical = next((d for d in info.dims if roles[d] == "level"
                         and d not in (info.y_dim, info.x_dim)), None)

    # Nothing recognisable as latitude or longitude at all: fall back to the
    # last two unclaimed dimensions, the usual (..., y, x) order. Only when
    # *neither* was found — one without the other is a profile or a bounds
    # array, not a map.
    if info.y_dim is None and info.x_dim is None:
        spare = [d for d in info.dims if roles[d] == "other" and d != vertical]
        if len(spare) >= 2:
            info.y_dim, info.x_dim = spare[-2], spare[-1]
            info.lat_name, info.lon_name = info.y_dim, info.x_dim

    claimed = {info.time_dim, info.y_dim, info.x_dim, vertical}
    leftovers = [d for d in info.dims if d not in claimed]
    if vertical is not None:
        info.level_dim = vertical
    elif leftovers:
        info.level_dim = leftovers.pop(0)
    info.extra_dims = tuple(d for d in leftovers if d != info.level_dim)

    # Plottable as a map?
    if not info.dims:
        info.reason = "scalar"
    elif re.search(r"(_bnds|_bounds|_bnd)$", name):
        info.reason = "bounds array"
    elif info.y_dim is None or info.x_dim is None:
        if len(info.dims) - (info.time_dim is not None) == 1:
            only = next(d for d in info.dims if d != info.time_dim)
            info.reason = ("unstructured grid" if only.lower() in ("ncol", "ncells", "nod2", "cell", "ncells_all")
                           else f"1-D along {only}")
        else:
            info.reason = "no latitude / longitude"
    elif info.grid == "unstructured" and name in (info.lat_name, info.lon_name):
        info.reason = "cell coordinates"
    elif info.grid == "unstructured" and info.size_of(info.x_dim) < 3:
        info.reason = "too few cells"
    elif info.grid != "unstructured" and min(info.horizontal_shape) < 2:
        info.reason = "single grid point"
    elif np.issubdtype(da.dtype, np.datetime64) or da.dtype == object or da.dtype.kind in "SUb":
        info.reason = "not numeric"
    else:
        info.plottable = True
    # As a section: any numeric variable with a dimension to draw along.
    if not info.dims:
        info.section_reason = "scalar"
    elif re.search(r"(_bnds|_bounds|_bnd)$", name):
        info.section_reason = "bounds array"
    elif np.issubdtype(da.dtype, np.datetime64) or da.dtype == object or da.dtype.kind in "SUb":
        info.section_reason = "not numeric"
    elif max(info.shape) < 2:
        info.section_reason = "a single value"
    else:
        info.section_ok = True
    return info


# ---------------------------------------------------------------------------
# Vector components
# ---------------------------------------------------------------------------
_PAIR_PATTERNS = [
    # (regex for the eastward name, replacement giving the northward name)
    (r"^u(?=[a-z0-9_]*$)", "v"),          # u, u10, uas, ua, uo, u_wind
    (r"^U(?=[A-Z0-9_]*$)", "V"),          # U, U10, UBOT, UVEL
    (r"^U(?=[a-z0-9_])", "V"),            # Uwind
    (r"_u$", "_v"), (r"_U$", "_V"),       # wind_u
    (r"u(?=\d*$)", "v"),                  # windu, curr_u10 -> trailing u
    (r"x$", "y"), (r"X$", "Y"),           # taux -> tauy, TAUX -> TAUY
]


def vector_role(var: VarInfo) -> Optional[str]:
    """'u' for an eastward component, 'v' for northward, None if unclear."""
    std = var.standard_name.lower()
    if "eastward" in std or "_x_" in std or std.startswith("x_"):
        return "u"
    if "northward" in std or "_y_" in std or std.startswith("y_"):
        return "v"
    name = var.name
    if re.match(r"^[uU](\d+|[a-z]{0,3}|[A-Z]{0,4}|_.*)$", name):
        return "u"
    if re.match(r"^[vV](\d+|[a-z]{0,3}|[A-Z]{0,4}|_.*)$", name):
        return "v"
    return None


def find_vector_partner(name: str, variables: Dict[str, VarInfo]) -> Optional[str]:
    """The other component of a vector, if the file has an obvious one.

    Tries CF standard names first (eastward_wind <-> northward_wind), then
    the naming conventions models actually use: u10/v10, U/V, UBOT/VBOT,
    uas/vas, uo/vo, TAUX/TAUY. Works in either direction. Only variables with
    the same dimensions qualify, since the two have to be plotted together.
    """
    var = variables.get(name)
    if var is None:
        return None
    same_grid = {n: v for n, v in variables.items()
                 if n != name and v.plottable and v.dims == var.dims}
    if not same_grid:
        return None

    std = var.standard_name.lower()
    swaps = [("eastward", "northward"), ("northward", "eastward"),
             ("_x_", "_y_"), ("_y_", "_x_")]
    for a, b in swaps:
        if a in std:
            target = std.replace(a, b)
            for n, v in same_grid.items():
                if v.standard_name.lower() == target:
                    return n

    for pattern, repl in _PAIR_PATTERNS:
        for fwd in (True, False):
            if fwd:
                candidate = re.sub(pattern, repl, name, count=1)
            else:
                # The same patterns read backwards: v -> u, y -> x.
                back = pattern.replace("u", "v").replace("U", "V") \
                              .replace("x$", "y$").replace("X$", "Y$")
                back_repl = repl.replace("v", "u").replace("V", "U") \
                                .replace("y", "x").replace("Y", "X")
                candidate = re.sub(back, back_repl, name, count=1)
            if candidate != name and candidate in same_grid:
                return candidate
    return None
