"""
projections.py

The catalog of Cartopy projections the studio knows about, plus the small
amount of maths that turns "a zoom and an offset" into axis limits.

Nothing in here imports Qt, so it can be tested (and reused) on its own.

Design notes
------------
* A projection is described by a `ProjSpec`: which Cartopy class, which
  keyword arguments are worth exposing, and which of those the mouse should
  drive when the map is dragged (`lon` / `lat`).
* The projection object is always built by evaluating the *same* expression
  that the code exporter writes out (`projection_expr`). What you see in the
  window and what the exported script draws cannot drift apart.
* The view (zoom + pan) is stored relative to the projection's own full
  extent, not in metres. That way you can zoom in on an orthographic globe
  and keep dragging it round underneath you: the numbers stay meaningful
  even though every drag builds a brand-new projection.
"""
from __future__ import annotations

import copy
import inspect
import json
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:  # Cartopy is only needed to *build* projections, not to describe them.
    import cartopy.crs as ccrs
except Exception:  # pragma: no cover - reported by the app at start-up
    ccrs = None


# ---------------------------------------------------------------------------
# Parameter and projection descriptions
# ---------------------------------------------------------------------------
@dataclass
class Param:
    """One adjustable keyword argument of a projection.

    `scale` converts between what the UI shows and what Cartopy wants
    (satellite height is edited in km but passed in metres). `index` marks
    one element of a tuple argument such as ``standard_parallels``.
    """

    key: str
    label: str
    default: Any
    kind: str = "float"          # float | int | choice
    lo: float = -180.0
    hi: float = 180.0
    decimals: int = 1
    suffix: str = "°"
    kwarg: Optional[str] = None
    index: Optional[int] = None
    choices: Tuple[Tuple[str, Any], ...] = ()
    scale: float = 1.0
    log: bool = False
    tip: str = ""

    @property
    def arg(self) -> str:
        return self.kwarg or self.key


@dataclass
class ProjSpec:
    key: str                      # catalog id (the Cartopy class name, unless `cls` is set)
    label: str
    category: str
    description: str
    params: List[Param] = field(default_factory=list)
    lon: Optional[str] = None     # param driven by a horizontal drag
    lat: Optional[str] = None     # param driven by a vertical drag
    span: float = 360.0           # degrees swept by dragging across the map
    recenter: bool = True         # double-click moves the centre there
    fixed: Dict[str, Any] = field(default_factory=dict)  # always passed
    cls: str = ""                 # Cartopy class, when it differs from `key`

    @property
    def class_name(self) -> str:
        return self.cls or self.key

    def param(self, key: str) -> Optional[Param]:
        for p in self.params:
            if p.key == key:
                return p
        return None

    def defaults(self) -> Dict[str, Any]:
        return {p.key: p.default for p in self.params}


def _lon(default: float = 0.0, key: str = "central_longitude",
         label: str = "Center longitude") -> Param:
    return Param(key, label, default, lo=-180, hi=180,
                 tip="Drag the map left or right to change this.")


def _lat(default: float = 0.0, key: str = "central_latitude",
         label: str = "Center latitude") -> Param:
    return Param(key, label, default, lo=-90, hi=90,
                 tip="Drag the map up or down to change this.")


def _parallels(a: float, b: float) -> List[Param]:
    tip = ("Lines of true scale. Distortion is smallest between them, so "
           "place them about a sixth of the way in from each edge of your "
           "region.")
    return [
        Param("standard_parallel_1", "Standard parallel 1", a, lo=-89, hi=89,
              kwarg="standard_parallels", index=0, tip=tip),
        Param("standard_parallel_2", "Standard parallel 2", b, lo=-89, hi=89,
              kwarg="standard_parallels", index=1, tip=tip),
    ]


CYL, PSEUDO, AZI, CONIC = ("Cylindrical", "Pseudo-cylindrical", "Azimuthal", "Conic")
CATEGORIES = (CYL, PSEUDO, AZI, CONIC)

_SAT_KM = Param(
    "satellite_height", "Viewer height", 35785831.0, lo=100, hi=200000,
    decimals=0, suffix=" km", scale=1000.0, log=True,
    tip="How far above the surface the viewer sits. Low values give a "
        "dramatic close-up; ~35,786 km is geostationary orbit.")

_ALL_SPECS: List[ProjSpec] = [
    # -- cylindrical ------------------------------------------------------
    ProjSpec("PlateCarree", "Plate Carrée", CYL,
             "Equirectangular: longitude and latitude plotted straight as x and y. "
             "The default for gridded data.",
             [_lon()], lon="central_longitude"),
    ProjSpec("Mercator", "Mercator", CYL,
             "Conformal; straight rhumb lines. Areas balloon toward the poles.",
             [_lon(),
              Param("min_latitude", "Southern limit", -80.0, lo=-89, hi=0),
              Param("max_latitude", "Northern limit", 84.0, lo=0, hi=89)],
             lon="central_longitude"),
    ProjSpec("Miller", "Miller", CYL,
             "Compromise cylindrical: Mercator-like, with the poles shown.",
             [_lon()], lon="central_longitude"),
    ProjSpec("LambertCylindrical", "Lambert Cylindrical", CYL,
             "Equal-area cylindrical; shapes flatten toward the poles.",
             [_lon()], lon="central_longitude"),
    ProjSpec("TransverseMercator", "Transverse Mercator", CYL,
             "Mercator wrapped around a meridian. Accurate in a narrow north-south strip.",
             [_lon(), _lat(),
              Param("scale_factor", "Scale factor", 1.0, lo=0.9, hi=1.1,
                    decimals=4, suffix="")],
             lon="central_longitude", lat="central_latitude", span=180),
    ProjSpec("ObliqueMercator", "Oblique Mercator", CYL,
             "Mercator along a tilted great circle. Good for long, diagonal regions.",
             # PROJ's omerc rejects a center latitude of exactly +/-90.
             [_lon(), Param("central_latitude", "Center latitude", 0.0, lo=-89, hi=89,
                            tip="Drag the map up or down to change this. "
                                "Must stay short of the poles."),
              Param("azimuth", "Azimuth", 45.0, lo=-89, hi=89,
                    tip="Tilt of the central line, clockwise from north.")],
             lon="central_longitude", lat="central_latitude", span=180),
    ProjSpec("RotatedPole", "Rotated Pole", CYL,
             "Plate Carrée on a rotated globe, used by regional climate models. "
             "Dragging pans the map; set the pole below.",
             [Param("pole_longitude", "Pole longitude", -160.0, lo=-180, hi=180),
              Param("pole_latitude", "Pole latitude", 40.0, lo=-90, hi=90),
              Param("central_rotated_longitude", "Rotated center lon", 0.0,
                    lo=-180, hi=180)],
             recenter=False),

    # -- pseudo-cylindrical ------------------------------------------------
    ProjSpec("Robinson", "Robinson", PSEUDO,
             "A pleasing compromise for world maps. Neither equal-area nor conformal.",
             [_lon()], lon="central_longitude"),
    ProjSpec("EqualEarth", "Equal Earth", PSEUDO,
             "Equal-area with a Robinson-like look. A good default for global thematic maps.",
             [_lon()], lon="central_longitude"),
    ProjSpec("Mollweide", "Mollweide", PSEUDO,
             "Equal-area ellipse; popular for global climate and sky maps.",
             [_lon()], lon="central_longitude"),
    ProjSpec("Hammer", "Hammer", PSEUDO,
             "Equal-area ellipse with less shearing at the edges than Mollweide.",
             [_lon()], lon="central_longitude"),
    ProjSpec("Aitoff", "Aitoff", PSEUDO,
             "Compromise ellipse, the basis of Winkel Tripel.",
             [_lon()], lon="central_longitude"),
    ProjSpec("Sinusoidal", "Sinusoidal", PSEUDO,
             "Equal-area with true-length parallels. Used for MODIS tiles.",
             [_lon()], lon="central_longitude"),
    ProjSpec("InterruptedGoodeHomolosine", "Goode Homolosine", PSEUDO,
             "Interrupted equal-area map with low shape distortion.",
             [_lon(),
              Param("emphasis", "Emphasis", "land", kind="choice", suffix="",
                    choices=(("Land", "land"), ("Ocean", "ocean")))],
             lon="central_longitude"),
    ProjSpec("EckertI", "Eckert I", PSEUDO, "Rectilinear-poled pseudo-cylindrical.",
             [_lon()], lon="central_longitude"),
    ProjSpec("EckertII", "Eckert II", PSEUDO, "Equal-area, straight-sided.",
             [_lon()], lon="central_longitude"),
    ProjSpec("EckertIII", "Eckert III", PSEUDO, "Rounded sides, flat poles.",
             [_lon()], lon="central_longitude"),
    ProjSpec("EckertIV", "Eckert IV", PSEUDO, "Equal-area with rounded sides.",
             [_lon()], lon="central_longitude"),
    ProjSpec("EckertV", "Eckert V", PSEUDO, "Sinusoidal-sided compromise.",
             [_lon()], lon="central_longitude"),
    ProjSpec("EckertVI", "Eckert VI", PSEUDO, "Equal-area with sinusoidal sides.",
             [_lon()], lon="central_longitude"),

    # -- azimuthal ----------------------------------------------------------
    ProjSpec("Orthographic", "Orthographic", AZI,
             "The globe as seen from far away. Drag to spin it.",
             [_lon(), _lat()], lon="central_longitude", lat="central_latitude",
             span=180),
    ProjSpec("NearsidePerspective", "Nearside Perspective", AZI,
             "The globe as seen from a given height, like a satellite photo.",
             [_lon(), _lat(), _SAT_KM],
             lon="central_longitude", lat="central_latitude", span=180),
    ProjSpec("Geostationary", "Geostationary", AZI,
             "The full disk from geostationary orbit (GOES, Himawari, Meteosat).",
             [_lon(-75.0, label="Sub-satellite longitude"),
              Param("sweep_axis", "Sweep axis", "y", kind="choice", suffix="",
                    choices=(("x (GOES)", "x"), ("y (Meteosat)", "y")))],
             lon="central_longitude", span=180),
    ProjSpec("AzimuthalEquidistant", "Azimuthal Equidistant", AZI,
             "Distances and directions from the center are true. The UN emblem.",
             [_lon(), _lat()], lon="central_longitude", lat="central_latitude"),
    ProjSpec("LambertAzimuthalEqualArea", "Lambert Azimuthal Equal-Area", AZI,
             "Equal-area around a center point. Common for continental data.",
             [_lon(), _lat()], lon="central_longitude", lat="central_latitude"),
    ProjSpec("Stereographic", "Stereographic", AZI,
             "Conformal; circles stay circles. The standard polar projection.",
             [_lon(), _lat(90.0)],
             lon="central_longitude", lat="central_latitude", span=180),
    ProjSpec("NorthPolarStereo", "North Polar Stereo", AZI,
             "Stereographic fixed on the North Pole. Drag to rotate.",
             [_lon(),
              Param("true_scale_latitude", "True-scale latitude", 70.0, lo=0, hi=90,
                    tip="NSIDC sea-ice grids use 70°.")],
             lon="central_longitude", span=180),
    ProjSpec("SouthPolarStereo", "South Polar Stereo", AZI,
             "Stereographic fixed on the South Pole. Drag to rotate.",
             [_lon(),
              Param("true_scale_latitude", "True-scale latitude", -71.0, lo=-90, hi=0,
                    tip="Antarctic data commonly use -71°.")],
             lon="central_longitude", span=180),
    ProjSpec("Gnomonic", "Gnomonic", AZI,
             "Every great circle is a straight line. Only shows part of a hemisphere.",
             [_lon(), _lat()], lon="central_longitude", lat="central_latitude",
             span=120),

    # -- conic ----------------------------------------------------------------
    ProjSpec("LambertConformal", "Lambert Conformal", CONIC,
             "Conformal conic, the standard for mid-latitude weather maps.",
             [_lon(-96.0), _lat(39.0)] + _parallels(33.0, 45.0) + [
                 Param("cutoff", "Cutoff latitude", -30.0, lo=-80, hi=80,
                       tip="Where the map stops on the side away from the pole. "
                           "Flipped automatically for southern cones.")],
             lon="central_longitude", lat="central_latitude"),
    ProjSpec("AlbersEqualArea", "Albers Equal-Area", CONIC,
             "Equal-area conic, the standard for US national maps.",
             [_lon(-96.0), _lat(23.0)] + _parallels(29.5, 45.5),
             lon="central_longitude", lat="central_latitude"),
    ProjSpec("EquidistantConic", "Equidistant Conic", CONIC,
             "Distances along meridians are true. A compromise for mid-latitudes.",
             [_lon(), _lat()] + _parallels(20.0, 50.0),
             lon="central_longitude", lat="central_latitude"),
]


def _supported(spec: ProjSpec) -> Optional[ProjSpec]:
    """Drop projections (or single arguments) this Cartopy doesn't have.

    Cartopy adds projections most releases (Hammer and Aitoff in 0.21,
    ObliqueMercator in 0.23), so rather than pinning a version the catalog
    trims itself to whatever is installed.
    """
    if ccrs is None:
        return spec
    cls = getattr(ccrs, spec.class_name, None)
    if cls is None:
        return None
    try:
        names = set(inspect.signature(cls.__init__).parameters)
    except (TypeError, ValueError):
        return spec
    spec = copy.deepcopy(spec)
    spec.params = [p for p in spec.params if p.arg in names]
    keys = {p.key for p in spec.params}
    if spec.lon not in keys:
        spec.lon = None
    if spec.lat not in keys:
        spec.lat = None
    return spec


SPECS: List[ProjSpec] = [s for s in (_supported(s) for s in _ALL_SPECS) if s]
SPEC_BY_KEY: Dict[str, ProjSpec] = {s.key: s for s in SPECS}


def spec_for(key: str) -> ProjSpec:
    return SPEC_BY_KEY[key]


# ---------------------------------------------------------------------------
# Building projections (and the code that builds them)
# ---------------------------------------------------------------------------
def fmt_num(value: Any) -> str:
    """A number as it should appear in source code: short, exact enough."""
    if isinstance(value, bool):
        return repr(value)
    if isinstance(value, int):
        return str(value)
    v = float(value)
    if not math.isfinite(v):
        return repr(v)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    text = f"{v:.4f}".rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


def _literal(value: Any) -> str:
    if isinstance(value, (bool, int, float)):
        return fmt_num(value)
    if isinstance(value, tuple):
        return "(" + ", ".join(_literal(v) for v in value) + ")"
    return repr(value)


def projection_kwargs(key: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Keyword arguments for the Cartopy constructor, in a stable order."""
    spec = spec_for(key)
    values = dict(spec.defaults())
    values.update({k: v for k, v in params.items() if spec.param(k)})
    kwargs: Dict[str, Any] = dict(spec.fixed)
    tuples: Dict[str, Dict[int, Any]] = {}
    for p in spec.params:
        v = values[p.key]
        if p.kind == "int":
            v = int(round(v))
        elif p.kind == "float":
            v = float(v)
        if p.index is not None:
            tuples.setdefault(p.arg, {})[p.index] = v
            kwargs.setdefault(p.arg, None)  # keep argument order
        else:
            kwargs[p.arg] = v
    for arg, parts in tuples.items():
        kwargs[arg] = tuple(parts[i] for i in sorted(parts))

    # Lambert Conformal draws out to `cutoff` on the side *away* from the
    # pole its cone points at. A southern cone with the default -30 cutoff
    # is degenerate, so mirror it. The mirrored value is what gets exported.
    if spec.class_name == "LambertConformal" and "cutoff" in kwargs:
        sp = kwargs.get("standard_parallels") or (33, 45)
        if sum(sp) < 0 and kwargs["cutoff"] < 0:
            kwargs["cutoff"] = -kwargs["cutoff"]
    return kwargs


def projection_expr(key: str, params: Dict[str, Any]) -> str:
    """Source code that builds this projection, e.g. ``ccrs.Robinson(...)``."""
    kwargs = projection_kwargs(key, params)
    args = ", ".join(f"{k}={_literal(v)}" for k, v in kwargs.items())
    return f"ccrs.{spec_for(key).class_name}({args})"


def build(key: str, params: Dict[str, Any]):
    """Construct the projection by evaluating exactly the exported code."""
    if ccrs is None:
        raise RuntimeError("Cartopy is not installed")
    return eval(projection_expr(key, params), {"ccrs": ccrs})  # noqa: S307


# Building a Cartopy CRS parses a PROJ definition, which takes a few
# milliseconds; the window asks for the same few projections many times a
# second while the mouse moves. CRS objects are kept per thread, because the
# PROJ objects behind them should not be shared between threads.
_local = threading.local()
_CACHE_SIZE = 24


def build_cached(key: str, params: Dict[str, Any]):
    """Like build(), but reuses a recent identical projection on this thread."""
    cache = getattr(_local, "crs", None)
    if cache is None:
        cache = _local.crs = OrderedDict()
    k = (key, json.dumps(params, sort_keys=True, default=str))
    crs = cache.get(k)
    if crs is None:
        crs = build(key, params)
        cache[k] = crs
        while len(cache) > _CACHE_SIZE:
            cache.popitem(last=False)
    else:
        cache.move_to_end(k)
    return crs


def plate_carree():
    """This thread's ccrs.PlateCarree(), made once."""
    pc = getattr(_local, "pc", None)
    if pc is None:
        pc = _local.pc = ccrs.PlateCarree()
    return pc


def carry_params(old_key: str, old_params: Dict[str, Any], new_key: str) -> Dict[str, Any]:
    """Start a new projection where the old one was looking, where possible."""
    new = spec_for(new_key)
    params = new.defaults()
    old = spec_for(old_key) if old_key in SPEC_BY_KEY else None
    if old is None:
        return params
    for role in ("lon", "lat"):
        src, dst = getattr(old, role), getattr(new, role)
        if src and dst and src in old_params:
            p = new.param(dst)
            params[dst] = clamp(old_params[src], p.lo, p.hi)
    return params


# ---------------------------------------------------------------------------
# View maths
# ---------------------------------------------------------------------------
ZOOM_MIN, ZOOM_MAX = 0.5, 500.0


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def wrap_lon(v: float) -> float:
    """Wrap to [-180, 180), keeping +180 as +180 so a slider end stays put."""
    if -180.0 <= v <= 180.0:
        return v
    return (v + 180.0) % 360.0 - 180.0


def full_limits(crs) -> Tuple[float, float, float, float]:
    x0, x1 = crs.x_limits
    y0, y1 = crs.y_limits
    return float(x0), float(x1), float(y0), float(y1)


def view_limits(crs, zoom: float, ox: float, oy: float) -> Tuple[float, float, float, float]:
    """(x0, x1, y0, y1) in projected coordinates for a relative view."""
    fx0, fx1, fy0, fy1 = full_limits(crs)
    fw, fh = fx1 - fx0, fy1 - fy0
    cx = (fx0 + fx1) / 2 + ox * fw
    cy = (fy0 + fy1) / 2 + oy * fh
    w, h = fw / zoom, fh / zoom
    return cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2


def view_from_box(crs, x0: float, x1: float, y0: float, y1: float,
                  pad: float = 1.0) -> Tuple[float, float, float]:
    """(zoom, ox, oy) that fits a projected box, keeping the map's aspect."""
    fx0, fx1, fy0, fy1 = full_limits(crs)
    fw, fh = fx1 - fx0, fy1 - fy0
    bw, bh = max(abs(x1 - x0), fw * 1e-6), max(abs(y1 - y0), fh * 1e-6)
    zoom = clamp(min(fw / bw, fh / bh) / pad, ZOOM_MIN, ZOOM_MAX)
    ox = ((x0 + x1) / 2 - (fx0 + fx1) / 2) / fw
    oy = ((y0 + y1) / 2 - (fy0 + fy1) / 2) / fh
    return zoom, ox, oy


def is_default_view(zoom: float, ox: float, oy: float) -> bool:
    return abs(zoom - 1.0) < 1e-6 and abs(ox) < 1e-9 and abs(oy) < 1e-9


def aspect(crs) -> float:
    """Height / width of the full map."""
    fx0, fx1, fy0, fy1 = full_limits(crs)
    return (fy1 - fy0) / max(1e-9, fx1 - fx0)


def lonlat_at(crs, x: float, y: float) -> Optional[Tuple[float, float]]:
    """Geographic coordinates of a projected point, or None off the globe."""
    try:
        lon, lat = plate_carree().transform_point(x, y, crs)
    except Exception:
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    if abs(lat) > 90.0001:
        return None
    return float(lon), float(lat)


# ---------------------------------------------------------------------------
# Regions
# ---------------------------------------------------------------------------
#: name -> (lon0, lon1, lat0, lat1)
#: name -> (lon0, lon1, lat0, lat1). lon1 may pass 180 for boxes that cross
#: the date line (the Pacific), so every box is a simple west-to-east span.
LAND_REGIONS: Dict[str, Tuple[float, float, float, float]] = {
    "Global": (-180, 180, -90, 90),
    "North America": (-170, -50, 10, 75),
    "Contiguous US": (-125, -66, 23, 50),
    "Southwest US": (-121, -102, 30, 42),
    "South America": (-90, -30, -57, 14),
    "Europe": (-25, 45, 34, 72),
    "Africa": (-20, 55, -36, 38),
    "Asia": (40, 150, 0, 75),
    # India and southern China through the Maritime Continent.
    "Southeast Asia": (66, 142, -12, 32),
    "Australia": (110, 180, -48, -8),
    "Arctic": (-180, 180, 60, 90),
    "Greenland": (-75, -10, 58, 84),
    "Antarctica": (-180, 180, -90, -60),
    "Tropics": (-180, 180, -23.5, 23.5),
}

#: Ocean basins, drawn broadly: boxes for framing a map, not official limits.
OCEAN_REGIONS: Dict[str, Tuple[float, float, float, float]] = {
    "Global": (-180, 180, -90, 90),
    "North Atlantic": (-82, 10, 20, 70),
    "Tropical Atlantic": (-65, 20, -20, 25),
    "South Atlantic": (-70, 25, -60, 0),
    "North Pacific": (120, 255, 20, 65),
    "Tropical Pacific": (120, 290, -20, 20),
    "South Pacific": (145, 295, -60, 0),
    "Indian Ocean": (20, 120, -50, 30),
    "Warm Pool": (80, 180, -15, 20),
    "Southern Ocean": (-180, 180, -78, -40),
    "Arctic Ocean": (-180, 180, 66, 90),
    "Gulf of Mexico and Caribbean": (-98, -58, 8, 31),
    "Mediterranean": (-7, 37, 30, 46),
    "Labrador Sea": (-66, -43, 50, 66),
    "GIN Seas": (-25, 20, 60, 80),
}

REGION_GROUPS = {"land": LAND_REGIONS, "ocean": OCEAN_REGIONS}
REGIONS: Dict[str, Tuple[float, float, float, float]] = {**LAND_REGIONS, **OCEAN_REGIONS}


def region_group(name: str) -> str:
    """'ocean' for an ocean region, otherwise 'land'."""
    return "ocean" if name in OCEAN_REGIONS and name != "Global" else "land"


def _region_center(region: Tuple[float, float, float, float]) -> Tuple[float, float]:
    lon0, lon1, lat0, lat1 = region
    circumpolar = lon1 - lon0 >= 359
    lon = 0.0 if circumpolar else (lon0 + lon1) / 2
    # A band all the way round a pole (Arctic Ocean, Southern Ocean) is best
    # seen from above that pole.
    if lat1 >= 89 or (circumpolar and lat0 > 0 and lat1 > 45):
        lat = 90.0
    elif lat0 <= -89 or (circumpolar and lat1 < 0 and lat0 < -45):
        lat = -90.0
    else:
        lat = (lat0 + lat1) / 2
    return wrap_lon(lon), lat


def fit_region(key: str, params: Dict[str, Any], name: str
               ) -> Tuple[Dict[str, Any], float, float, float]:
    """Point the projection at a region and zoom so it fills the view.

    Returns (params, zoom, ox, oy). Conic projections also get their
    standard parallels moved into the region, because a cone touching the
    globe somewhere else is the single most common reason a regional conic
    map looks wrong.
    """
    import numpy as np

    spec = spec_for(key)
    region = REGIONS[name]
    params = dict(params)
    lon0, lon1, lat0, lat1 = region
    clon, clat = _region_center(region)
    is_global = name == "Global"

    if spec.lon:
        params[spec.lon] = 0.0 if is_global else clon
    if spec.lat:
        p = spec.param(spec.lat)
        params[spec.lat] = clamp(0.0 if is_global else clat, p.lo, p.hi)
    if spec.category == CONIC and not is_global and "standard_parallel_1" in params:
        third = (lat1 - lat0) / 6
        a, b = lat0 + third, lat1 - third
        if abs(a + b) > 1:
            params["standard_parallel_1"] = round(clamp(a, -89, 89), 1)
            params["standard_parallel_2"] = round(clamp(b, -89, 89), 1)
    if is_global:
        return params, 1.0, 0.0, 0.0

    try:
        crs = build(key, params)
    except Exception:
        # Some PROJ projections reject a center exactly on a pole. Step off
        # it rather than failing the whole fit.
        if not (spec.lat and abs(params.get(spec.lat, 0)) > 89):
            raise
        params[spec.lat] = math.copysign(89.0, params[spec.lat])
        crs = build(key, params)
    lons, lats = np.meshgrid(np.linspace(lon0, lon1, 61), np.linspace(lat0, lat1, 31))
    pts = crs.transform_points(plate_carree(), lons.ravel(), lats.ravel())
    xs, ys = pts[:, 0], pts[:, 1]
    fx0, fx1, fy0, fy1 = full_limits(crs)
    ok = (np.isfinite(xs) & np.isfinite(ys)
          & (xs >= fx0) & (xs <= fx1) & (ys >= fy0) & (ys <= fy1))
    if ok.sum() < 3:
        return params, 1.0, 0.0, 0.0
    zoom, ox, oy = view_from_box(crs, xs[ok].min(), xs[ok].max(),
                                 ys[ok].min(), ys[ok].max(), pad=1.08)
    if zoom <= 1.0:
        return params, 1.0, 0.0, 0.0
    return params, zoom, ox, oy


def view_lonlat_box(crs, zoom: float, ox: float, oy: float,
                    pad: float = 2.0) -> Tuple[float, float, float, float]:
    """The longitude/latitude box that covers what a view shows.

    Returns (lon0, lon1, lat0, lat1) with lon0 < lon1; lon1 may exceed 180
    when the view straddles the date line. Used to crop raster backgrounds
    to the part of the globe that is actually on screen.
    """
    import numpy as np

    whole = (-180.0, 180.0, -90.0, 90.0)
    fx0, fx1, fy0, fy1 = full_limits(crs)
    x0, x1, y0, y1 = view_limits(crs, zoom, ox, oy)
    x0, x1 = max(x0, fx0), min(x1, fx1)
    y0, y1 = max(y0, fy0), min(y1, fy1)
    if x1 <= x0 or y1 <= y0:
        return whole
    xs, ys = np.meshgrid(np.linspace(x0, x1, 49), np.linspace(y0, y1, 49))
    pts = plate_carree().transform_points(crs, xs.ravel(), ys.ravel())
    lon, lat = pts[:, 0], pts[:, 1]
    ok = np.isfinite(lon) & np.isfinite(lat) & (np.abs(lat) <= 90.0001)
    if ok.sum() < 4:
        return whole
    lon, lat = lon[ok], lat[ok]
    lat0 = max(-90.0, float(lat.min()) - pad)
    lat1 = min(90.0, float(lat.max()) + pad)

    pole_visible = False
    for pole in (90.0, -90.0):
        try:
            px, py = crs.transform_point(0.0, pole, plate_carree())
        except Exception:  # noqa: BLE001
            continue
        if np.isfinite(px) and np.isfinite(py) and x0 <= px <= x1 and y0 <= py <= y1:
            pole_visible = True
            if pole > 0:
                lat1 = 90.0
            else:
                lat0 = -90.0
    if pole_visible:
        return -180.0, 180.0, lat0, lat1

    # Longitudes cover the circle except for the largest empty gap.
    ring = np.unique(np.mod(lon + 180.0, 360.0))
    gaps = np.diff(np.concatenate([ring, ring[:1] + 360.0]))
    i = int(np.argmax(gaps))
    if gaps[i] < 3 * pad + 5:
        return -180.0, 180.0, lat0, lat1
    start = ring[(i + 1) % len(ring)] - 180.0 - pad
    end = ring[i] - 180.0 + pad
    if end <= start:
        end += 360.0
    if start < -180.0:
        start += 360.0
        end += 360.0
    return float(start), float(end), lat0, lat1


# ---------------------------------------------------------------------------
# Human-readable bits
# ---------------------------------------------------------------------------
def fmt_lon(v: float) -> str:
    v = wrap_lon(v)
    if abs(v) < 0.05 or abs(abs(v) - 180) < 0.05:
        return f"{abs(v):.0f}°"
    return f"{abs(v):.1f}°{'E' if v > 0 else 'W'}".replace(".0°", "°")


def fmt_lon360(v: float) -> str:
    """Longitude on the 0-360 degrees-east convention, e.g. -40 -> '320°E'."""
    v = round(wrap_lon(v), 1) % 360.0
    if v < 0.05 or v > 359.95:
        return "0°"
    if abs(v - 180) < 0.05:
        return "180°"
    return f"{v:.1f}°E".replace(".0°", "°")


def fmt_lat(v: float) -> str:
    if abs(v) < 0.05:
        return "0°"
    return f"{abs(v):.1f}°{'N' if v > 0 else 'S'}".replace(".0°", "°")


def summary(key: str, params: Dict[str, Any], zoom: float) -> str:
    spec = spec_for(key)
    parts = [spec.label]
    where = []
    if spec.lon and spec.lon in params:
        where.append(fmt_lon(params[spec.lon]))
    if spec.lat and spec.lat in params:
        where.append(fmt_lat(params[spec.lat]))
    if where:
        parts.append(", ".join(reversed(where)))
    if abs(zoom - 1) > 0.01:
        parts.append(f"{zoom:.1f}×")
    return "  ·  ".join(parts)


def grouped(specs: Sequence[ProjSpec] = None) -> List[Tuple[str, List[ProjSpec]]]:
    specs = SPECS if specs is None else specs
    return [(c, [s for s in specs if s.category == c]) for c in CATEGORIES
            if any(s.category == c for s in specs)]
