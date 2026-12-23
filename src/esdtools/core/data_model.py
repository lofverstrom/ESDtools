"""
data_model.py

Everything Plot Studio knows about data, with no Qt in it: opening files,
working out what each dimension of a variable *is* (time, level, latitude,
longitude), turning time and level coordinates into readable labels, pairing
vector components, and the LayerSpec that describes one layer of the plot.

Kept free of Qt so it can be tested headlessly and reused by the plot page.
xarray is imported lazily, inside the functions that open files, so the pure
helpers (labels, pairing, validation) can be imported without it.
"""
from __future__ import annotations

from itertools import pairwise
import glob
import os
import re
import threading
import uuid
import warnings
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from esdtools.core import lazy

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")

# ---------------------------------------------------------------------------
# Plot types
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PlotType:
    key: str
    title: str        # on the card
    subtitle: str     # under the title on the card
    short: str        # in the sidebar, after the variable name


PLOT_TYPES: Dict[str, PlotType] = {
    "filled": PlotType("filled", "Filled contour", "Smooth filled contours", "Filled contour"),
    "gridded": PlotType("gridded", "Gridded", "Color mesh", "Gridded"),
    "contour": PlotType("contour", "Contour", "Line contours", "Contour"),
    "vector": PlotType("vector", "Vector", "Streamlines, arrows, barbs", "Vector"),
}

#: What the command line accepts for -p, besides the keys above.
PLOT_TYPE_ALIASES: Dict[str, str] = {
    "filled": "filled", "fill": "filled", "contourf": "filled", "cf": "filled",
    "gridded": "gridded", "grid": "gridded", "pcolormesh": "gridded", "mesh": "gridded",
    "contour": "contour", "contours": "contour", "lines": "contour",
    "vector": "vector", "vectors": "vector", "streamlines": "vector",
    "streamline": "vector", "quiver": "vector", "arrows": "vector", "barbs": "vector",
}
PLOT_TYPE_ORDER = ("filled", "gridded", "contour", "vector")

#: What a layer is drawn against (Load Data, "Plot as").
VIEWS: Dict[str, str] = {
    "map": "Map",
    "section": "Section",
    "hovmoller": "Hovmöller",
}
VIEW_NOTES: Dict[str, str] = {
    "map": "Longitude × latitude, on the map",
    "section": "Any two dimensions (e.g. latitude × depth, an overturning "
               "streamfunction); one dimension gives a line",
    "hovmoller": "Time against one dimension, at a point or averaged over a region",
}
#: A variable with one dimension (a time series, a profile) can also be
#: plotted as a line or as markers: a Section along that dimension (view
#: "section", no vertical axis) whose settings["series"] says which. Load
#: Data shows these beside Hovmöller when the variable has one dimension.
SERIES_VIEWS: Dict[str, str] = {"line": "Line plot", "markers": "Markers"}
VIEW_NOTES.update({
    "line": "Its values along its one dimension, joined by a line",
    "markers": "Its values along its one dimension, a marker at each",
})


def series_dim(var) -> str:
    """The one dimension of `var` longer than one (a time series' time, a
    profile's depth), or "" when it has none or several."""
    if var is None or not getattr(var, "section_ok", False):
        return ""
    long = [d for d in var.dims if var.size_of(d) > 1]
    return long[0] if len(long) == 1 else ""


def shown_view(layer, var) -> str:
    """The Plot as button for this layer: "line" or "markers" for a Section
    of a one-dimension variable drawn as one, else its view."""
    series = (layer.settings or {}).get("series")
    if layer.view == "section" and series in ("line", "markers", "both") and series_dim(var) \
            and not (layer.axes or {}).get("y"):
        return "markers" if series == "markers" else "line"
    return layer.view


def set_series_view(layer, var, key: str) -> None:
    """Plot `layer` as a Line plot or Markers ("line" / "markers"): a
    Section along the variable's one dimension, drawn that way."""
    layer.view = "section"
    layer.axes = {"x": series_dim(var), "y": ""}
    s = layer.settings
    if key == "markers":
        s["series"] = "markers"
    elif s.get("series") not in ("line", "both"):
        s["series"] = "line"
    if layer.plot_type == "vector":
        layer.plot_type = "filled"


#: How the dimensions of a Section or Hovmöller that aren't on an axis are
#: taken (LayerSpec.picks[dim]["how"]).
PICKS = {"one": "One value", "mean": "Mean over a range", "all": "Mean over all"}
#: Where a Section or Hovmöller is taken on the map, when latitude and
#: longitude aren't its axes (LayerSpec.where["mode"]).
WHERE_MODES = {"pick": "Pick each dimension", "point": "At a point",
               "region": "Averaged over a region"}

#: How a vector layer is drawn. The key is what the plot page will switch on.
VECTOR_STYLES: Dict[str, str] = {
    "quiver": "Arrows",
    "streamlines": "Streamlines",
    "barbs": "Barbs",
}

#: A short note for a VarInfo.dim_group key ("2-D", "3-D", "4-D", …),
#: for the Variable list's group headings and the Load Data filter's tooltip.
_DIM_GROUP_NOTES = {"2-D": "one map", "3-D": "maps through time, or levels",
                    "Other": "can't be mapped"}

#: A variable that can't be a Map but can be a Section or Hovmöller (a field
#: like MOC, with an odd mix of dimensions) is put under this heading in the
#: Variable list instead of just being greyed out with a map showing, since
#: it isn't unusable — it just needs a different Plot as.
SECTION_ONLY_GROUP = "Section / Hovmöller only"


def dim_group_note(group: str) -> str:
    if group in _DIM_GROUP_NOTES:
        return _DIM_GROUP_NOTES[group]
    if group == SECTION_ONLY_GROUP:
        return "not a lat × lon map, but can be plotted another way"
    if group.endswith("-D"):
        return "time, levels and more"
    return ""


def dim_group_sort_key(group: str):
    """Sorts '2-D', '3-D', '4-D', '5-D' … in order, then the section-only
    group, with 'Other' (truly unusable) last of all."""
    if group.endswith("-D") and group[:-2].isdigit():
        return (0, int(group[:-2]))
    if group == SECTION_ONLY_GROUP:
        return (1, 0)
    return (2, 0)
DEFAULT_VECTOR_STYLE = "quiver"


# ---------------------------------------------------------------------------
# Layer description
# ---------------------------------------------------------------------------
@dataclass
class LayerSpec:
    """One layer of the plot: which data, which slice, drawn how.

    Indices are 0-based, as passed to ``isel``; the UI shows them 1-based.
    ``level_index`` is None when the variable has no level dimension, or
    when one has not been chosen yet.
    """

    name: str = "Layer 1"
    #: True while the name is the automatic "Layer N", so it can be renumbered
    #: when layers are removed or reordered. Renaming a layer clears it.
    auto_named: bool = True
    path: str = ""
    variable: str = ""
    time_index: int = 0
    level_index: Optional[int] = None
    plot_type: str = "filled"
    #: Vector layers only: the northward component. ``variable`` is eastward.
    v_variable: str = ""
    vector_style: str = "quiver"
    #: Plot-type specific settings, filled in by the plot page.
    settings: dict = field(default_factory=dict)
    #: Switched off on the Plot page: kept, but not drawn.
    visible: bool = True
    #: The Pre-process page's steps (units, scale, anomaly): see preprocess.py.
    processing: dict = field(default_factory=dict)
    #: Shares its timestep with the other layers from the same file that have
    #: this on ("Sync time" on the Load Data page).
    sync_time: bool = True
    #: "map", "section" or "hovmoller" (VIEWS).
    view: str = "map"
    #: Section / Hovmöller: the dimension along each axis, {"x": dim, "y": dim};
    #: "y" empty draws a line. A Hovmöller's x is always time.
    axes: dict = field(default_factory=dict)
    #: Load Data › Grid file: a file with the mesh's cells (core/grid_file.py),
    #: read with this layer's file ("": none, the file's own).
    grid_file: str = ""
    #: The other dimensions: {dim: {"how": "one"|"mean"|"all", "index": i,
    #: "start": i0, "stop": i1}}. Time's "one" is time_index, a level's
    #: level_index. Also used on a map for dimensions besides time and level.
    picks: dict = field(default_factory=dict)
    #: Section / Hovmöller, where latitude and longitude aren't axes:
    #: {"mode": "pick"|"point"|"region", "lat": .., "lon": .., "lat0": .., "lat1": ..,
    #:  "lon0": .., "lon1": ..}.
    where: dict = field(default_factory=dict)
    #: Set while stepping through time with interpolation (timeline.py):
    #: [time_index it belongs to, the other step, its weight 0..1, the time
    #: shown]. Used only while time_index is still that first number.
    time_blend: Optional[list] = None
    #: The file's formulas (variables made from a typed expression, core/formula.py),
    #: {name: {"expr", "units"}}, kept with the layer so a saved plot makes them again.
    formulas: dict = field(default_factory=dict)
    #: A layer made from other layers as the map shows them (core/formula.py):
    #: {"expr": "A - B", "refs": {"A": uid, "B": uid}}, the letters standing
    #: for the layers with those uids. Empty for a layer read from a file.
    combine: dict = field(default_factory=dict)
    #: The layer's own name for good, for formulas of layers (combine) to
    #: point at it whatever it is called and wherever it is in the list.
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    #: Added "From same file" as another layer (that layer's uid): its file
    #: follows that layer's when it changes there (app/window.py
    #: _follow_file). Choosing another file here lets go.
    file_from: str = ""

    def is_formula(self) -> bool:
        """A layer made from other layers (combine), not read from a file."""
        return bool(self.combine)

    def is_empty(self) -> bool:
        """Nothing chosen yet: no file and no variable (and no formula)."""
        return not self.path and not self.variable and not self.combine

    def summary(self) -> str:
        """The sidebar subtitle: 'tas • Filled contour'."""
        if self.combine:
            kind = PLOT_TYPES.get(self.plot_type)
            expr = str(self.combine.get("expr") or "").strip() or "a formula of layers"
            return f"{expr} • {kind.short if kind else self.plot_type}"
        var = self.variable or "No variable"
        if self.processing:
            from esdtools.core import preprocess
            if preprocess.is_active(self.processing):
                var += "*"            # changed on the Pre-process page
        if self.view in ("section", "hovmoller"):
            y = (self.axes or {}).get("y", "")
            x = "time" if self.view == "hovmoller" else (self.axes or {}).get("x", "?")
            what = f"{y} × {x}" if y else f"line along {x}"
            return f"{var} • {VIEWS[self.view]} ({what})"
        if self.plot_type == "vector":
            style = VECTOR_STYLES.get(self.vector_style, "").lower()
            return f"{var} • Vector ({style})"
        kind = PLOT_TYPES.get(self.plot_type)
        return f"{var} • {kind.short if kind else self.plot_type}"

    def axis_dims(self, var: "VarInfo") -> Tuple[str, ...]:
        """The dimensions on the plot's axes, (y, x) or (x,) for a line."""
        if self.view == "map":
            return tuple(d for d in (var.y_dim, var.x_dim) if d)
        x = var.time_dim if self.view == "hovmoller" else (self.axes or {}).get("x", "")
        y = (self.axes or {}).get("y", "")
        return (y, x) if y else (x,)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LayerSpec":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class DataError(Exception):
    """A file could not be opened or read. The message is shown to the user."""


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
# Time and level labels
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TimeLabel:
    text: str                 # "1995-06-15" or "1995-06-15 06:00"
    day_of_year: Optional[int] = None


def _date_parts(value):
    """(year, month, day, hour, minute, day_of_year) from a datetime-like."""
    doy = getattr(value, "dayofyr", None)            # cftime
    if doy is None:
        # pandas Timestamp: day_of_year (dayofyear is deprecated in pandas 3).
        doy = getattr(value, "day_of_year", None)
    if doy is None:
        doy = getattr(value, "dayofyear", None)      # (older pandas, datetime-likes)
    return (value.year, value.month, value.day,
            getattr(value, "hour", 0), getattr(value, "minute", 0), doy)


def format_time_values(values, units: str = "") -> List[TimeLabel]:
    """Readable labels for a time coordinate's values.

    Handles numpy datetime64 (standard calendars), cftime objects (noleap,
    360_day and the rest, which CESM and most CMIP output use) and raw numbers
    when the times could not be decoded. Dates are formatted by hand rather
    than with strftime, whose handling of years before 1000 differs between
    pandas and cftime.
    """
    values = np.asarray(values)
    if values.size == 0:
        return []

    if np.issubdtype(values.dtype, np.datetime64):
        import pandas as pd
        stamps = [None if pd.isnull(v) else pd.Timestamp(v) for v in values]
    elif values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        stamps = list(values.ravel())
    else:
        suffix = f" {units}" if units else ""
        return [TimeLabel(f"{v:g}{suffix}" if isinstance(v, (int, float, np.number)) else str(v))
                for v in values.ravel()]

    parts = [None if s is None else _date_parts(s) for s in stamps]
    with_clock = any(p is not None and (p[3] or p[4]) for p in parts)
    labels = []
    for p in parts:
        if p is None:
            labels.append(TimeLabel("missing"))
            continue
        y, mo, d, h, mi, doy = p
        text = f"{y:04d}-{mo:02d}-{d:02d}"
        if with_clock:
            text += f" {h:02d}:{mi:02d}"
        labels.append(TimeLabel(text, int(doy) if doy is not None else None))
    return labels


def _days_from_civil(y: int, m: int, d: int) -> int:
    """Days since 1970-01-01 in the proleptic Gregorian calendar (any year;
    a day past the month's end, as in a 360-day calendar's Feb 30, rolls on)."""
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def time_numbers(values) -> List[Optional[float]]:
    """Each time as seconds since 1970-01-01, worked out from its date and
    clock (so files on different calendars compare by their dates), or the
    raw numbers when the times could not be decoded; None where missing."""
    values = np.asarray(values)
    if values.size == 0:
        return []
    if np.issubdtype(values.dtype, np.datetime64):
        import pandas as pd
        stamps = [None if pd.isnull(v) else pd.Timestamp(v) for v in values.ravel()]
    elif values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        stamps = list(values.ravel())
    else:
        out: List[Optional[float]] = []
        for v in values.ravel():
            try:
                f = float(v)
                out.append(f if np.isfinite(f) else None)
            except (TypeError, ValueError):
                out.append(None)
        return out
    out = []
    for st in stamps:
        if st is None:
            out.append(None)
            continue
        y, mo, d, h, mi, _doy = _date_parts(st)
        sec = float(getattr(st, "second", 0) or 0)
        out.append(_days_from_civil(int(y), int(mo), int(d)) * 86400.0 + h * 3600.0
                   + mi * 60.0 + sec)
    return out


def format_level_values(values, units: str = "") -> List[str]:
    """'3.64 hPa' style labels for a level coordinate."""
    out = []
    if units == "1":                         # dimensionless: a count, no units shown
        units = ""
    for v in np.asarray(values).ravel():
        if isinstance(v, (float, np.floating)):
            text = f"{v:.4g}"
        elif isinstance(v, bytes):
            text = v.decode("utf-8", "replace").strip()
        else:
            text = str(v).strip()
        out.append(f"{text} {units}".strip())
    return out


def entry_labels(ds, dim: str) -> List[str]:
    """A label for each entry along `dim`: its coordinate's values ('500 hPa',
    'DJF'); the names a numeric coordinate's CF flag_values / flag_meanings
    give; or a text coordinate alongside it on the same dimension (a month
    number's 'month_name', say: 'Jan'). Empty labels when there is nothing."""
    n = int(ds.sizes[dim]) if dim in getattr(ds, "sizes", {}) else 0
    coord = ds.variables[dim] if dim in ds.variables else None
    labels = format_level_values(coord.values, _attr(coord, "units")) if coord is not None \
        else [""] * n
    if coord is not None:
        meanings = _attr(coord, "flag_meanings").split()
        flags = coord.attrs.get("flag_values") if hasattr(coord, "attrs") else None
        if meanings and flags is not None:
            names = dict(zip(np.asarray(flags).ravel().tolist(), meanings, strict=False))
            values = np.asarray(coord.values).ravel().tolist()
            if all(v in names for v in values):
                return [names[v].replace("_", " ") for v in values]
        if np.asarray(coord.values).dtype.kind not in "iuf":
            return labels                     # text already ("DJF")
    for name, var in ds.variables.items():
        if name == dim or tuple(str(d) for d in var.dims) != (dim,):
            continue
        values = np.asarray(var.values)
        if values.dtype.kind in "USO" and values.size == n:
            text = format_level_values(values)
            if any(text):
                return text
    return labels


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
#: in pieces of PIECE_STEPS timesteps (core/data_model._in_pieces). False: as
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


# ---------------------------------------------------------------------------
# Time bounds
# ---------------------------------------------------------------------------
#: Names of time-bounds variables: time_bnds, time_bounds, time_bnd, t_bnds,
#: time_bound, bounds_time, ... (the CF "bounds" attribute is tried first).
_TIME_BOUNDS_NAME = re.compile(
    r"^(?:(?:time|t)[_\-]?(?:bnds?|bounds?)|(?:bnds?|bounds?)[_\-]?(?:time|t))$", re.I)


def looks_like_time_bounds(name: str) -> bool:
    low = name.lower()
    return bool(_TIME_BOUNDS_NAME.match(name)) or (
        "time" in low and ("bnd" in low or "bound" in low))


def find_time_bounds(ds, time_dim: str) -> Optional[str]:
    """The variable holding `time_dim`'s bounds, or None: the one the time
    variable's CF "bounds" (or "climatology") attribute names, else one
    called like time_bnds. Either way it must be 2-D: time × a few columns."""
    if not time_dim or time_dim not in ds.dims:
        return None
    n = ds.sizes[time_dim]
    names = []
    if time_dim in ds.variables:
        attrs = ds.variables[time_dim].attrs
        names += [attrs.get(k) for k in ("bounds", "climatology") if attrs.get(k)]
    names += [str(v) for v in ds.variables if looks_like_time_bounds(str(v))]
    for name in names:
        if name not in ds.variables:
            continue
        var = ds.variables[name]
        if var.ndim == 2 and time_dim in var.dims and var.sizes[time_dim] == n:
            other = [d for d in var.dims if d != time_dim][0]
            if 1 < var.sizes[other] <= 8:
                return str(name)
    return None


def _seconds(deltas) -> np.ndarray:
    """Time differences (timedelta64, Python timedeltas or plain numbers) as
    floats: seconds, or the numbers themselves."""
    arr = np.asarray(deltas)
    if arr.dtype.kind == "m":
        return arr.astype("timedelta64[s]").astype(float)
    if arr.dtype.kind in "iuf":
        return arr.astype(float)
    return np.array([d.total_seconds() for d in arr.ravel()], float).reshape(arr.shape)


def climatology_bounds(ds, time_dim: str, bounds: str) -> bool:
    """Whether `bounds` cover far more than one step each: a climatology's
    (cdo ymonmean writes each month's as the whole period averaged, 401 to
    500, say). Their middle is the middle of the period for every step, so
    the time variable's own dates are kept instead."""
    try:
        if time_dim not in ds.variables or ds.sizes[time_dim] < 2:
            return False
        b = np.asarray(ds[bounds].transpose(time_dim, ...).values)
        t = np.asarray(ds[time_dim].values)
        span = _seconds(b[:, -1] - b[:, 0])
        step = np.abs(_seconds(np.diff(t)))
        if span.size == 0 or step.size == 0 or not (np.all(np.isfinite(span))
                                                    and np.all(np.isfinite(step))):
            return False
        return bool(np.median(span) > 2.0 * np.median(step))
    except Exception:                          # noqa: BLE001 - mixed types: use the bounds
        return False


def bounds_midpoints(values: np.ndarray) -> np.ndarray:
    """The mean of each row of an (n, k) array of times: datetime64, cftime
    objects, or plain numbers."""
    b = np.asarray(values)
    if b.dtype.kind in "iuf":
        return b.astype(float).mean(axis=1)
    first = b[:, 0]
    if b.dtype.kind == "M":
        missing = np.isnat(b).any(axis=1)            # (a row with a missing bound)
        offsets = (b - first[:, None]).astype("timedelta64[ns]")
        offsets = np.where(np.isnat(offsets), np.timedelta64(0, "ns"), offsets).astype(np.int64)
        out = first + offsets.mean(axis=1).round().astype("timedelta64[ns]")
        out[missing] = np.datetime64("NaT", "ns")   # (with its unit: NumPy 2.5 warns otherwise)
        return out
    # cftime (or Python datetimes): differences are timedeltas.
    out = []
    for row in b:
        deltas = [t - row[0] for t in row]
        mean = deltas[0]
        for d in deltas[1:]:
            mean = mean + d
        out.append(row[0] + mean / len(deltas))
    return np.array(out, dtype=object)


def decode_like(numbers: np.ndarray, bvar, tvar) -> np.ndarray:
    """Numbers of time (e.g. days since 1850-01-01) as dates, in the units and
    calendar of the bounds or, failing that, of the time variable."""
    enc = getattr(tvar, "encoding", {}) or {}
    units = bvar.attrs.get("units") or enc.get("units") or tvar.attrs.get("units")
    calendar = bvar.attrs.get("calendar") or enc.get("calendar") \
        or tvar.attrs.get("calendar") or "standard"
    if not units or "since" not in str(units):
        raise ValueError(f"{getattr(bvar, 'name', 'the bounds')} has no time units to decode")
    use_cftime = tvar.dtype.kind == "O"
    try:
        from xarray.coding.times import decode_cf_datetime
        return np.asarray(decode_cf_datetime(numbers, units, calendar, use_cftime=use_cftime))
    except Exception:                          # noqa: BLE001 - older xarray: cftime itself
        import cftime
        dates = cftime.num2date(numbers, units, calendar,
                                only_use_cftime_datetimes=use_cftime)
        return np.asarray(dates)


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


def shift_times(values, days: float, units: str = ""):
    """`values` (a time coordinate's values) moved by `days`: dates (numpy
    datetime64 or cftime, any calendar) by that many days; numbers not decoded
    by `days` in their own units ("days since", "hours since", ...)."""
    import datetime
    values = np.asarray(values)
    if values.size == 0 or not days:
        return values
    if np.issubdtype(values.dtype, np.datetime64):
        return values + np.timedelta64(int(round(days * 86400)), "s")
    if values.dtype == object and hasattr(values.ravel()[0], "calendar"):
        delta = datetime.timedelta(days=float(days))
        return np.array([v + delta if v is not None else v for v in values.ravel()],
                        dtype=object).reshape(values.shape)
    if values.dtype.kind in "iuf":
        word = (units or "days").strip().lower().split(" ")[0]
        per_day = {"seconds": 86400.0, "second": 86400.0, "s": 86400.0,
                   "minutes": 1440.0, "minute": 1440.0, "hours": 24.0, "hour": 24.0,
                   "h": 24.0, "days": 1.0, "day": 1.0, "d": 1.0}.get(word)
        if per_day is None:
            raise ValueError(f"times in “{units}” can't be moved by days")
        return values.astype(float) + days * per_day
    raise ValueError("the times aren't dates or numbers")


def shift_time_axis(ds, time_dim: str, days: float):
    """`ds` with `time_dim`'s coordinate moved by `days` (see shift_times)."""
    if time_dim not in ds.variables:
        return ds
    coord = ds[time_dim]
    attrs = dict(coord.attrs)
    moved = shift_times(coord.values, days, str(attrs.get("units", "")))
    note = f"Moved by {days:+g} days in Plot Studio."
    attrs["comment"] = (str(attrs.get("comment", "")) + " " + note).strip()
    return ds.assign_coords({time_dim: (time_dim, moved, attrs)})


#: A time number (days, hours ... since a date) beyond this is a fill value,
#: not a time (1e12 days is far beyond any calendar xarray can decode).
MAX_TIME_NUMBER = 1e12


def time_axis_from_bounds(ds, time_dim: str, bounds: str):
    """`ds` with `time_dim`'s coordinate set to the middle of its bounds."""
    bvar = ds[bounds].transpose(time_dim, ...)
    mid = bounds_midpoints(bvar.values)
    tvar = ds[time_dim] if time_dim in ds.variables else None
    if mid.dtype.kind in "iuf" and tvar is not None and tvar.dtype.kind in "MO":
        # The time variable was decoded to dates but its bounds weren't (a
        # bounds variable without its own units, found by its name): decode
        # the midpoints with the time variable's units and calendar. Rows
        # whose bounds are missing (a fill value such as 9.97e36, or NaN: as
        # in NOAA's ERSST v5 over THREDDS) keep the time variable's own date
        # instead of failing the whole axis ("outside range of 64 bit
        # signed integers").
        mid = np.asarray(mid, dtype=float)
        ok = np.isfinite(mid) & (np.abs(mid) < MAX_TIME_NUMBER)
        if ok.all():
            mid = decode_like(mid, bvar, tvar)
        else:
            dates = np.array(tvar.values, copy=True)
            if ok.any():
                dates[ok] = decode_like(mid[ok], bvar, tvar)
            mid = dates
    if getattr(mid, "dtype", None) is not None and mid.dtype.kind == "M" \
            and tvar is not None and tvar.dtype.kind == "M" and np.isnat(mid).any():
        mid = np.where(np.isnat(mid), tvar.values, mid)  # (a missing bound: its own date)
    attrs = dict(ds[time_dim].attrs) if time_dim in ds.variables else {}
    attrs["comment"] = (attrs.get("comment", "") + f" Mean of {bounds} for each step.").strip()
    return ds.assign_coords({time_dim: (time_dim, mid, attrs)})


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


# ---------------------------------------------------------------------------
# Validation and selection
# ---------------------------------------------------------------------------
def layer_problems(layer: LayerSpec, store: DatasetStore) -> List[str]:
    """Everything that stops this layer being plotted. Empty means ready."""
    if layer.combine:
        # A formula of layers: whether those layers are there and ready is
        # known only with them (render/layer_data.combine_layer says).
        if not str(layer.combine.get("expr") or "").strip():
            return ["Type a formula, e.g. A - B"]
        return []
    if not layer.path:
        return ["No data file selected"]
    info = store.get(layer.path)
    if info is None:
        return ["The data file is not loaded"]
    var = info.variables.get(layer.variable)
    if var is None:
        return ["No variable selected" if not layer.variable
                else f"No variable named “{layer.variable}” in this file"]
    if layer.view in ("section", "hovmoller"):
        return section_problems(layer, var)
    if not var.plottable:
        return [f"{var.name} can't be drawn on a map ({var.reason}); try Plot as: "
                "Section"]

    problems = []
    if var.time_dim and not (0 <= layer.time_index < var.size_of(var.time_dim)):
        problems.append("Timestep is out of range")
    if var.level_dim and var.size_of(var.level_dim) > 1:
        if layer.level_index is None:
            problems.append(f"Choose a level ({var.level_dim})")
        elif not (0 <= layer.level_index < var.size_of(var.level_dim)):
            problems.append("Level is out of range")
    elif var.level_dim and layer.level_index not in (None, 0):
        problems.append(f"{var.level_dim} has one value only: level {layer.level_index + 1} "
                        "doesn't exist")
    if layer.plot_type not in PLOT_TYPES:
        problems.append("Choose a plot type")
    if layer.plot_type == "vector":
        partner = info.variables.get(layer.v_variable)
        if partner is None:
            problems.append("Choose the northward (V) component for the vector layer")
        elif partner.dims != var.dims:
            problems.append(f"{var.name} and {partner.name} are on different grids")
    return problems


def section_problems(layer: LayerSpec, var: VarInfo) -> List[str]:
    """What stops a Section or Hovmöller layer being drawn."""
    if not var.section_ok:
        return [f"{var.name} can't be drawn ({var.section_reason})"]
    problems = []
    axes = layer.axes or {}
    if layer.view == "hovmoller":
        if not var.time_dim or var.size_of(var.time_dim) < 2:
            return [f"{var.name} has no time axis to make a Hovmöller from"]
        x = var.time_dim
    else:
        x = axes.get("x", "")
        if not x:
            return ["Choose the dimension along the horizontal axis"]
    y = axes.get("y", "")
    if x == "path":                            # along a path (core/path_section.py)
        if not var.lat_name or not var.lon_name:
            return [f"{var.name} has no latitude and longitude to follow a path on"]
        if y in (var.y_dim, var.x_dim):
            problems.append("Along a path, latitude and longitude are the path: choose "
                            "another vertical axis")
        if len((layer.where or {}).get("points") or []) < 2:
            problems.append("The path needs two points or more (draw a Line on the map and "
                            "use Section along it, or type them on Load Data)")
        x = ""
    for which, dim in (("horizontal", x), ("vertical", y)):
        if dim and dim not in var.dims:
            problems.append(f"{var.name} has no dimension {dim} (the {which} axis)")
        elif dim and var.size_of(dim) < 2:
            problems.append(f"{dim} has one value only: nothing to draw along")
    if y and y == x:
        problems.append("The two axes need two different dimensions")
    if layer.plot_type == "vector":
        problems.append("Vectors are drawn on maps only: choose another plot type")
    for dim, pick in (layer.picks or {}).items():
        if dim in var.dims and isinstance(pick, dict):
            n = var.size_of(dim)
            idx = [pick.get("index", 0), pick.get("start", 0), pick.get("stop", 0)]
            if any(not (0 <= int(i or 0) < n) for i in idx):
                problems.append(f"The choice for {dim} is out of range")
    if var.time_dim and var.time_dim not in (x, y) and \
            not (0 <= layer.time_index < var.size_of(var.time_dim)):
        problems.append("Timestep is out of range")
    return problems


def moves_in_time(layer: LayerSpec, var: VarInfo) -> bool:
    """Whether stepping through time moves this layer: it has a time axis,
    taken at one step (not along an axis, and not averaged)."""
    if not var.time_dim or var.size_of(var.time_dim) < 2:
        return False
    if layer.view == "hovmoller":
        return False
    if layer.view == "section" and var.time_dim in (layer.axes or {}).values():
        return False
    from esdtools.core import preprocess
    # A time mean leaves nothing to step through; By month steps through its
    # months, Year by year through the years.
    if preprocess.settings(layer.processing).get("time_mean", "none") not in (
            "none", "monthly", "yearly"):
        return False
    pick = (layer.picks or {}).get(var.time_dim)
    if layer.view == "section" and isinstance(pick, dict) and pick.get("how", "one") != "one":
        return False
    return True


def rename_layers(layers: Sequence[LayerSpec], names: Dict[int, str],
                  by_hand: bool = True) -> Dict[str, str]:
    """Give the layers at these positions these names, all at once. by_hand:
    the user named it (no longer renumbered as "Layer N"). Nothing refers to
    a layer by its name (links and formulas use its uid), so nothing else
    changes. Returns {old name: new name} for the names that changed."""
    old = {i: layers[i].name for i in names if 0 <= i < len(layers)}
    moved = {old[i]: str(names[i]) for i in old if old[i] != str(names[i])}
    for i in old:
        layers[i].name = str(names[i])
        if by_hand:
            layers[i].auto_named = False
    return moved


def _name_key(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


def name_taken(layers: Sequence[LayerSpec], index: int, name: str) -> bool:
    """Whether another layer than the one at `index` is called `name`
    (case and spaces aside): two layers of one name can't be told apart."""
    key = _name_key(name)
    return any(_name_key(spec.name) == key for k, spec in enumerate(layers) if k != index)


def rename_problem(layers: Sequence[LayerSpec], index: int, name: str) -> str:
    """Why the layer at `index` can't be called `name` ("" when it can)."""
    if not 0 <= index < len(layers):
        return "There's no such layer."
    if not " ".join(str(name or "").split()):
        return "A layer needs a name."
    if AUTO_NAME.match(str(name)):
        return ""                              # (automatic again: always fine)
    key = _name_key(name)
    other = next((spec for k, spec in enumerate(layers)
                  if k != index and _name_key(spec.name) == key), None)
    if other is not None:
        return (f"Another layer is called {other.name}. Give this one a name of its own, "
                "so the two can be told apart.")
    return ""


#: "Layer 3" and the like: the automatic names (typed as a name: automatic again).
AUTO_NAME = re.compile(r"^\s*layer\s*\d+\s*$", re.I)


def link_levels_by_uid(layers: Sequence[LayerSpec]) -> int:
    """A layer following another's levels (settings "levels_link") points
    at that layer by its uid. Files from before held its name: each such link
    is pointed at the one layer of that name (and dropped when no layer, or
    more than one, has it). Returns how many links were changed."""
    uids = {spec.uid for spec in layers}
    changed = 0
    for spec in layers:
        settings = spec.settings if isinstance(spec.settings, dict) else {}
        link = settings.get("levels_link")
        if not link or link in uids:
            continue
        hits = [other for other in layers
                if other is not spec and _name_key(other.name) == _name_key(str(link))]
        if len(hits) == 1:
            settings["levels_link"] = hits[0].uid
        else:
            settings.pop("levels_link", None)
            settings.pop("levels_link_text", None)
        changed += 1
    return changed


def selection_for(layer: LayerSpec, var: VarInfo) -> Dict[str, int]:
    """The ``isel`` indexer that reduces `var` to one horizontal slice."""
    sel: Dict[str, int] = {}
    if var.time_dim:
        sel[var.time_dim] = int(layer.time_index)
    if var.level_dim:
        sel[var.level_dim] = int(layer.level_index or 0)
    for dim in var.extra_dims:
        pick = (layer.picks or {}).get(dim)
        sel[dim] = int(pick.get("index", 0)) if isinstance(pick, dict) else 0
    return sel


#: Time means (time_mean_slice), the newest within a memory budget, and
#: forgotten when their file is closed (core/lru.py).
from esdtools.core.lru import ByteLRU as _ByteLRU  # noqa: E402
_TIME_MEANS = _ByteLRU("time means", budget_mb=512, max_items=32)


def time_mean_slice(layer: LayerSpec, store: DatasetStore, name: Optional[str] = None):
    """The layer's field averaged over every timestep (at its level), as a
    DataArray; None when the variable has no time axis. Remembered, since it
    reads the whole record."""
    info = store.open(layer.path)
    name = name or layer.variable
    var = info.variables[name]
    if not var.time_dim:
        return None
    sel = selection_for(layer, var)
    sel.pop(var.time_dim, None)
    a, b = _anomaly_base(layer, var.size_of(var.time_dim))
    how = str((layer.processing or {}).get("anom_weights") or "length")
    key = (layer.path, name, tuple(sorted(sel.items())), a, b, how)
    hit = _TIME_MEANS.get(key)
    if hit is None:
        da = info.dataset[name].isel(sel)
        if (a, b) != (0, var.size_of(var.time_dim) - 1):
            da = da.isel({var.time_dim: slice(a, b + 1)})
        weights = None
        if how == "length":
            # Each step by its length (Anomaly > Weights), as Averages weighs a mean.
            from esdtools.core import slicing
            try:
                w, _how = slicing.time_weights(info, var, list(range(a, b + 1)), "length")
                w = np.asarray(w, dtype=float)
                weights = None if w.size == 0 or np.allclose(w, w[0]) else w
            except Exception:                  # noqa: BLE001 - no lengths: equal
                weights = None
        hit = _TIME_MEANS.put(key, _chunked_time_mean(da, var.time_dim, weights))
    return hit


def _anomaly_base(layer: LayerSpec, n: int) -> Tuple[int, int]:
    """The anomaly's base period (Pre-process > Anomaly > Years from … to), as
    the first and last step, both included; every step when not set."""
    proc = layer.processing or {}
    try:
        a = min(max(int(proc.get("anom_start") or 0), 0), max(n - 1, 0))
        stop = int(proc.get("anom_stop", -1))
    except (TypeError, ValueError):
        return 0, max(n - 1, 0)
    b = n - 1 if stop < 0 else min(stop, n - 1)
    return min(a, b), max(a, b)


#: Time steps read at once for a time mean: the whole record is never in
#: memory together, only this many steps of it and the running sums.
TIME_MEAN_CHUNK = 64


def _chunked_time_mean(da, tdim: str, weights=None):
    """da.mean(tdim, skipna=True), read TIME_MEAN_CHUNK steps at a time (a
    running sum and count), so a long record needn't fit in memory at once.
    With dask the data is read in pieces anyway: its own mean is used.
    `weights` (one per step, or None for equal): a weighted mean, missing
    values left out of both the sum and the weights."""
    n = int(da.sizes.get(tdim, 0))
    # (da.chunks, not da.data.chunks: .data would read a lazily opened file)
    if weights is None and (n <= TIME_MEAN_CHUNK or getattr(da, "chunks", None)):
        mean = da.mean(tdim, skipna=True)
        return mean.load() if hasattr(mean, "load") else mean
    total = count = None
    for start in range(0, n, TIME_MEAN_CHUNK):
        part = da.isel({tdim: slice(start, start + TIME_MEAN_CHUNK)})
        vals = np.asarray(part.values, dtype=np.float64)
        axis = part.dims.index(tdim)
        ok = np.isfinite(vals)
        if weights is None:
            s = np.where(ok, vals, 0.0).sum(axis=axis)
            c = ok.sum(axis=axis)
        else:
            shape = [1] * vals.ndim
            shape[axis] = vals.shape[axis]
            w = np.asarray(weights[start:start + vals.shape[axis]], float).reshape(shape)
            s = np.where(ok, vals * w, 0.0).sum(axis=axis)
            c = np.where(ok, w, 0.0).sum(axis=axis)
        total = s if total is None else total + s
        count = c if count is None else count + c
        del vals, ok
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(count > 0, total / np.where(count > 0, count, 1), np.nan)
    try:
        template = da.isel({tdim: 0}, drop=True)
    except TypeError:                          # (an array type without drop=)
        template = da.isel({tdim: 0})
    return template.copy(data=mean.astype(np.result_type(template.dtype, np.float32)))


def select_slice(layer: LayerSpec, store: DatasetStore):
    """The 2-D DataArray(s) a layer will draw.

    Returns one DataArray, or a (u, v) pair for a vector layer. This is what
    the plot page will call; it lives here so it can be tested without Qt.
    """
    info = store.open(layer.path)
    var = info.variables[layer.variable]
    sel = selection_for(layer, var)
    u = info.dataset[layer.variable].isel(sel)
    if layer.plot_type != "vector":
        return u
    v = info.dataset[layer.v_variable].isel(sel)
    return u, v


# ---------------------------------------------------------------------------
# Hatching only: a filled or gridded layer drawn as its hatching, no colormap
# ---------------------------------------------------------------------------
#: Names that say a variable is a significance field: p-value, t-value, pval,
#: p_values, tvalue... ("p" alone is too often pressure to count).
_SIGNIFICANCE_NAME = re.compile(r"(?:^|[^a-z])[pt][\s_\-]?val(?:ue)?s?(?:$|[^a-z])")
HATCH_ONLY_KINDS = ("filled", "gridded")


def looks_like_significance(*names: Optional[str]) -> bool:
    """Whether a variable's name (or long name) says it is a p-value or t-value."""
    return any(isinstance(n, str) and _SIGNIFICANCE_NAME.search(n.lower()) for n in names)


def hatching_only(layer: "LayerSpec") -> bool:
    """The layer is drawn as its hatching only (the colormap hidden)."""
    return layer.plot_type in HATCH_ONLY_KINDS and layer.settings.get("shading", True) is False


def set_hatching_only(layer: "LayerSpec", on: bool, auto: bool = False) -> None:
    """Hide (on) or show the layer's colormap. `auto`: set because of its
    variable's name, so a change of variable can undo it; else the user's
    own choice, which is kept."""
    layer.settings["shading"] = not on
    layer.settings["shading_auto"] = bool(auto)


def auto_hatching_only(layer: "LayerSpec", *names: Optional[str]) -> bool:
    """A filled or gridded layer of a p-value or t-value (by its names):
    hatching only, unless the user chose otherwise. Undone when the variable
    changes to another kind. True when something changed."""
    s = layer.settings
    if "shading" in s and not s.get("shading_auto"):
        return False                       # the user's own choice
    want = layer.plot_type in HATCH_ONLY_KINDS and looks_like_significance(*names)
    if want and s.get("shading", True) is not False:
        set_hatching_only(layer, True, auto=True)
        return True
    if not want and s.get("shading_auto"):
        s.pop("shading", None)
        s.pop("shading_auto", None)
        return True
    return False


# ---------------------------------------------------------------------------
# Several filled / gridded layers: one colorbar by default
# ---------------------------------------------------------------------------
SHADED_KINDS = ("filled", "gridded")


def shaded_layers(layers) -> List["LayerSpec"]:
    """The layers drawn as a colored field on the map (filled or gridded,
    shown, with a variable, not hatching only), in layer order. Two of them
    cover each other where they overlap."""
    return [layer for layer in layers
            if layer.plot_type in SHADED_KINDS and layer.visible and layer.variable
            and layer.view == "map" and not hatching_only(layer)]


def default_colorbars(layers) -> List[str]:
    """With several filled / gridded layers, only the first one's colorbar is
    shown unless asked otherwise: a later layer whose colorbar was never set
    (or was set here, "cbar_auto") has it off, the first has it on. A colorbar
    turned on or off by hand stays as set (the Plot page drops "cbar_auto").
    Returns the names of the layers whose colorbar this turned off."""
    off = []
    for k, layer in enumerate(shaded_layers(layers)):
        s = layer.settings
        auto = bool(s.get("cbar_auto"))
        if "colorbar" in s and not auto:
            continue                           # set by hand: kept
        if k == 0:
            if auto:
                s.pop("colorbar", None)        # the first again: shown (the default)
                s.pop("cbar_auto", None)
        else:
            s["colorbar"] = False
            s["cbar_auto"] = True
            off.append(layer.name)
    return off


def clash_note(layers) -> str:
    """A sentence when two or more filled / gridded layers are shown on the
    map ("" otherwise)."""
    shaded = shaded_layers(layers)
    if len(shaded) < 2:
        return ""
    names = ", ".join(layer.name for layer in shaded)
    return (f"{names} are all filled or gridded: drawn on one map they cover each other "
            "where they overlap (Draw order on each layer's tab says which is on top; "
            "Opacity lets one show through). Only the first one's colorbar is shown unless "
            "you turn on another's.")
