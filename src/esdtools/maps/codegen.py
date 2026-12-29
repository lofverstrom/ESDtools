"""
codegen.py

Turns a view (projection + zoom + map content) into Python source.

The map canvas renders by executing `body_lines()` itself, so the exported
script is not an approximation of what is on screen: it *is* what is on
screen, minus the window around it.
"""
from __future__ import annotations

import copy
import datetime as _dt
import math
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence

from esdtools.maps import projections as pj
from esdtools.maps import shapes as shp

# ---------------------------------------------------------------------------
# View state
# ---------------------------------------------------------------------------
SCALES = ("110m", "50m", "10m")
BACKGROUNDS = ("fill", "relief", "none")
STYLES = ("auto", "dark", "light")
GRID_STEPS = (0, 5, 10, 15, 20, 30, 45)   # old saved "grid_step" values
#: "Every N degrees" presets offered for manual gridlines.
GRID_PRESETS = (5, 10, 15, 20, 30, 45, 60, 90)
LABEL_SIZE_MIN, LABEL_SIZE_MAX = 5.0, 24.0
#: Gaps (points) between the map and its gridline labels: "pad_lon" for the
#: longitude labels along the top and bottom (the horizontal axis; Cartopy's
#: Gridliner.xpadding), "pad_lat" for the latitude labels at the left and
#: right (the vertical axis; Gridliner.ypadding).
LABEL_PAD_MIN, LABEL_PAD_MAX = 0.0, 30.0
LABEL_WEIGHTS = (("Regular", "normal"), ("Bold", "bold"))
LABEL_SLANTS = (("Upright", "normal"), ("Italic", "italic"))
LABEL_FAMILIES = (("Sans", "sans-serif"), ("Serif", "serif"), ("Mono", "monospace"))
LABEL_SIDES = (("left", "Left"), ("right", "Right"), ("top", "Top"), ("bottom", "Bottom"))
#: Stored in place of a color when a fill is switched off.
NO_FILL = "none"
MAX_GRID_VALUES = 73

#: What a fresh window starts with: a plain, fast, low-resolution map.
DEFAULT_PROJECTION = "PlateCarree"
#: Projections that can be drawn as a circle (the view's inscribed circle
#: as the map's edge: content["circular"]).
CIRCULAR_PROJECTIONS = ("NorthPolarStereo", "SouthPolarStereo")

DEFAULT_CONTENT: Dict[str, Any] = {
    # A polar map drawn as a circle (CIRCULAR_PROJECTIONS only).
    "circular": False,
    # The map's shape and frame (edge_spec): "view" (as the view shows it) or
    # "wedge" (the lon/lat box lon0..lon1, lat0..lat1 as the map's edge: a
    # wedge on a conic or polar map); its frame "plain" or "alternating"
    # (segments of the two colors, every `step` degrees, `width` points wide).
    # A plain frame's line: outline_color (None: the map style's) and
    # outline_width (points); figure_color: the background round the map
    # (None: the map style's).
    "edge": {"shape": "view", "lon0": -30.0, "lon1": 60.0, "lat0": 30.0, "lat1": 80.0,
             "frame": "plain", "colors": ["#000000", "#FFFFFF"], "width": 5.0,
             "step": 10.0, "outline_color": None, "outline_width": 1.0,
             "figure_color": None,
             # "data": the outer edge of the data's grid as the map's edge,
             # [[lon, lat], ...] (render/outline.data_ring; the Plot page
             # keeps it in step with the layers).
             "ring": []},
    "coastlines": True,
    "borders": False,
    "lakes": False,
    "rivers": False,
    "gridlines": True,
    "labels": True,
    # Natural Earth populated places: national capitals, and cities with at
    # least city_style["min_pop"] people.
    "capitals": False,
    "cities": False,
    # Cities named in city_style["names"].
    "named_cities": False,
    # Day and night: Cartopy's Nightshade at night["when"] (UTC, to the
    # minute), optionally with NASA's night lights where the sun has set.
    "daynight": False,
    "night": {"when": None, "shade": 0.4, "lights": False, "lights_opacity": 1.0,
              # "low" when the large High-detail image download was declined.
              "lights_detail": None,
              # Where it is drawn among the data layers (NIGHT_LAYERS): under
              # them all, above the shading (filled and gridded layers: the
              # default), above the contour lines too, or above the arrows.
              "layer": "shading"},
    "background": "fill",
    "scale": "110m",
    "style": "auto",
    # Where gridlines go: "auto" lets Cartopy choose; "manual" uses the lists.
    # "top": drawn over everything (data layers included); "max_lat": the
    # longitude lines stop at this latitude, north and south (90: at the poles).
    # "marked": latitude or longitude lines drawn on their own, in a color,
    # width and pattern of their own (the Arctic Circle, a line of interest),
    # whether gridlines are on or not: [{"axis": "lat" | "lon", "value",
    # "color", "width", "style", "on"}, ...] (marked_lines); "on": False keeps a
    # line in the list, style and all, without drawing it.
    "grid": {"mode": "auto", "lons": [], "lats": [], "top": False, "max_lat": 90.0,
             "marked": []},
    # How the gridline labels look, and which sides carry them.
    "label_style": {
        "size": 8, "weight": "normal", "style": "normal", "family": "sans-serif",
        "color": None,
        "sides": {"left": True, "right": True, "top": True, "bottom": True},
        "pad_lon": 5.0, "pad_lat": 6.0,
        # Where the labels go: "edges" (round the map, on the sides above),
        # "inside" (on the map, where each gridline meets its edge), "along"
        # (latitudes along the meridians along_lons, longitudes along the
        # parallels along_lats) or "hand" (none drawn: placed one by one on
        # the map, the Overlays tab's Grid label tool).
        "place": "edges", "along_lons": [0.0], "along_lats": [0.0],
        # Label settings (the ⚙ beside Gridline labels): longitudes as 120°W
        # ("ew") or 240° ("360"); latitudes as 30°S ("ns") or -30° ("signed");
        # behind each label: "auto" (a box on the map, nothing round the
        # edge), "none", "halo" or "box", its fill (None: the map's paper),
        # edge (None: none), edge width, the halo's width, opacity; and where it is drawn among
        # the rest (zorder: higher is drawn on top; 7 is over the data, the
        # coastlines and an alternating frame).
        "lon_format": "ew", "lat_format": "ns", "box": "auto", "box_color": None,
        "box_edge": None, "box_edge_width": 0.5, "halo_width": 3.0, "box_alpha": 0.75,
        "zorder": 7.0,
        # On lines: the latitude labels' range along the meridians (lats_from
        # to lats_to, every lats_every degrees; None: the gridlines'), and the
        # longitude labels' along the parallels.
        "lats_from": None, "lats_to": None, "lats_every": None,
        "lons_from": None, "lons_to": None, "lons_every": None,
        # By hand: what a click places (hand_axis "": the nearest line, "lat",
        # "lon"), how it keeps to the gridlines ("line", "corner", "none") and
        # their spacing.
        "hand_axis": "", "hand_snap": "line", "hand_step": 10.0,
    },
    # Solid background colors. None means "the map style's color". Lakes
    # default to the ocean color (and to no fill without a Solid background).
    "fill": {"land": None, "ocean": None, "lakes": None},
    # Whole-country fills. mode "land": only the countries in `colors` are
    # filled; "distinct": every country gets an atlas color, and `colors`
    # overrides single countries. Keys are Natural Earth ADM0_A3 codes.
    "countries": {"mode": "land", "colors": {}, "names": {}},
    # How city markers and names look. None colors follow the map style.
    "city_style": {
        "min_pop": 1000000, "marker": "o", "size": 5.0, "scale": False,
        "color": None, "edge": None, "edge_width": 0.5, "alpha": 0.9,
        "labels": False, "label_size": 7.0, "label_color": None,
        # Behind the names: "none", a rounded "box", or a "halo" outline.
        "label_bg": "none", "label_bg_color": None, "label_bg_alpha": 0.8,
        # Places to show by name (with named_cities on).
        "names": [],
    },
    # Rectangles, ovals, circles, polygons and lines (see shapes.py).
    "shapes": [],
    # Polygon and line edges follow great circles (else straight in lon/lat).
    "shapes_great_circle": False,
    # Set to "110m" when a relief download was declined: the relief then
    # stays on the built-in image whatever the Detail setting says.
    "relief_scale": None,
    "line_scale": None,
    "fill_scale": None,
    # Per-feature line style. A color of None means "the map style's color".
    "lines": {
        "coastlines": {"color": None, "width": 0.7},
        "borders": {"color": None, "width": 0.5},
        "lakes": {"color": None, "width": 0.3},
        "rivers": {"color": None, "width": 0.5},
        "gridlines": {"color": None, "width": 0.6, "style": "--"},
    },
}

#: The line features, their labels, and which palette entry colors them.
LINE_FEATURES = (
    ("coastlines", "Coastlines", "coast"),
    ("borders", "Borders", "border"),
    ("lakes", "Lakes", "coast"),
    ("rivers", "Rivers", "river"),
    ("gridlines", "Gridlines", "grid"),
)
#: The rows of the Line styles window (gridlines have their own window).
LINE_STYLE_ROWS = ("coastlines", "borders", "lakes", "rivers")
LINE_WIDTH_MIN, LINE_WIDTH_MAX = 0.1, 5.0

#: Country fill modes: (label, value).
COUNTRY_MODES = (("Land color", "land"), ("Atlas colors", "distinct"))
MAX_COUNTRY_COLORS = 300
_COUNTRY_CODE = re.compile(r"^[A-Za-z0-9_-]{1,8}$")
#: Seven colors per style, picked by Natural Earth's MAPCOLOR7 attribute,
#: which is assigned so that neighboring countries never share a color.
ATLAS_COLORS = {
    "light": ("#EFD3A0", "#C8DBA8", "#EEB9A4", "#D5C6E2", "#F4E7A1", "#E6BFCF", "#B9D8C8"),
    "dark": ("#5B5040", "#3F5642", "#5E4442", "#4B4562", "#58563E", "#5A4252", "#3C5754"),
}

#: City options.
CITY_POPULATIONS = ((500000, "500 k"), (1000000, "1 M"), (2000000, "2 M"),
                    (5000000, "5 M"), (10000000, "10 M"))
CITY_MARKERS = (("Circle", "o"), ("Square", "s"), ("Triangle", "^"),
                ("Diamond", "D"), ("Star", "*"))
CITY_SIZE_MIN, CITY_SIZE_MAX = 1.0, 20.0
CITY_EDGE_MIN, CITY_EDGE_MAX = 0.0, 3.0
CITY_ALPHA_MIN, CITY_ALPHA_MAX = 0.1, 1.0
CITY_LABEL_MIN, CITY_LABEL_MAX = 5.0, 16.0
CITY_LABEL_BGS = (("None", "none"), ("Box", "box"), ("Halo", "halo"))
MAX_CITY_NAMES = 200

#: Day and night.
NIGHT_TIME_FORMAT = "%Y-%m-%dT%H:%M"
NIGHT_YEARS = (1900, 2100)
SHADE_MAX = 0.9
#: Line patterns offered for gridlines: (label, Matplotlib linestyle).
LINE_PATTERNS = (("Solid", "-"), ("Dashed", "--"), ("Dotted", ":"), ("Dash-dot", "-."))
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def default_content() -> Dict[str, Any]:
    return copy.deepcopy(DEFAULT_CONTENT)

#: Colors per map style. The dark style is tuned to sit inside the app; the
#: light one is what most people want in a paper.
PALETTES: Dict[str, Dict[str, str]] = {
    "dark": {
        "figure": "#17181C", "paper": "#1D1E23", "ocean": "#18212E",
        "land": "#2E3039", "lake": "#18212E", "river": "#3D5A80",
        "border": "#6B6F7E", "coast": "#B9BECB", "grid": "#8F88E6",
        "label": "#9C9CA8", "outline": "#4A4B55",
        "city": "#F2C14E", "city_edge": "#17181C", "city_label": "#E4E4EA",
        "city_label_bg": "#17181C",
    },
    "light": {
        "figure": "#FFFFFF", "paper": "#FFFFFF", "ocean": "#D7E7F3",
        "land": "#F1EDE4", "lake": "#D7E7F3", "river": "#8FB3D9",
        "border": "#8A8A8A", "coast": "#2F2F2F", "grid": "#555555",
        "label": "#333333", "outline": "#2F2F2F",
        "city": "#C0392B", "city_edge": "#FFFFFF", "city_label": "#222222",
        "city_label_bg": "#FFFFFF",
    },
}
GRID_ALPHA = {"dark": 0.45, "light": 0.35}

#: What "auto" means right now. The app keeps this in step with the system's
#: light/dark appearance; an exported script records the concrete colors.
_auto_style = "dark"


def set_auto_style(style: str) -> None:
    global _auto_style
    _auto_style = "light" if style == "light" else "dark"


def resolve_style(style: str) -> str:
    return _auto_style if style == "auto" else style


def palette(content: Dict[str, Any]) -> Dict[str, str]:
    return PALETTES[resolve_style(content["style"])]


def fill_color(content: Dict[str, Any], which: str) -> str:
    """The land or ocean color actually used by the Solid background."""
    chosen = (content.get("fill") or {}).get(which)
    return chosen or palette(content)[which]


def lake_face(content: Dict[str, Any], background: Optional[str] = None) -> str:
    """The lake fill actually used: a color, or "none".

    By default lakes take the ocean color on a Solid background and are left
    unfilled otherwise. A chosen color (or "none") applies to any background.
    """
    chosen = (content.get("fill") or {}).get("lakes")
    if chosen:
        return chosen
    background = background or content["background"]
    return fill_color(content, "ocean") if background == "fill" else NO_FILL


def relief_scale(content: Dict[str, Any]) -> str:
    """Which relief image the map uses: the Detail setting, unless overridden."""
    return content.get("relief_scale") or content["scale"]


def line_scale(content: Dict[str, Any]) -> str:
    """Detail for the lines: coastlines, borders, rivers and lakes."""
    return content.get("line_scale") or content["scale"]


def fill_scale(content: Dict[str, Any]) -> str:
    """Detail for the land fill and the country fills."""
    return content.get("fill_scale") or content["scale"]


#: content key -> what it sets the detail of, for the Detail window.
SCALE_GROUPS = (("line_scale", "Lines", "Coastlines, borders, rivers and lakes"),
                ("fill_scale", "Land & ocean", "The land fill and country fills"),
                ("relief_scale", "Relief", "The shaded-relief background"))


def line_spec(content: Dict[str, Any], feature: str) -> Dict[str, Any]:
    """The stored style for a line feature, with any missing keys defaulted."""
    spec = dict(DEFAULT_CONTENT["lines"][feature])
    spec.update((content.get("lines") or {}).get(feature) or {})
    return spec


def line_style(content: Dict[str, Any], feature: str) -> tuple:
    """(color, width) actually used for a line feature."""
    spec = line_spec(content, feature)
    role = {k: r for k, _label, r in LINE_FEATURES}[feature]
    return spec.get("color") or palette(content)[role], float(spec["width"])


def is_default_line(content: Dict[str, Any], feature: str) -> bool:
    return line_spec(content, feature) == DEFAULT_CONTENT["lines"][feature]


def default_state(key: str = DEFAULT_PROJECTION) -> Dict[str, Any]:
    if key not in pj.SPEC_BY_KEY:
        key = DEFAULT_PROJECTION if DEFAULT_PROJECTION in pj.SPEC_BY_KEY else pj.SPECS[0].key
    spec = pj.spec_for(key)
    params = spec.defaults()
    if spec.key == "Orthographic":
        params.update(central_longitude=-40.0, central_latitude=25.0)
    return {
        "name": "",
        "projection": spec.key,
        "params": params,
        "zoom": 1.0,
        "ox": 0.0,
        "oy": 0.0,
        "region": None,
        "content": default_content(),
    }


def normalize(state: Dict[str, Any]) -> Dict[str, Any]:
    """Fill gaps and drop junk, e.g. from an older saved session."""
    base = default_state(state.get("projection", DEFAULT_PROJECTION))
    out = copy.deepcopy(base)
    spec = pj.spec_for(out["projection"])
    params = state.get("params") if isinstance(state.get("params"), dict) else {}
    for k, v in params.items():
        p = spec.param(k)
        if p is not None:
            v = _param_value(p, v)
            if v is not None:
                out["params"][k] = v
    for k in ("zoom", "ox", "oy"):
        try:
            v = float(state.get(k, out[k]))
            if math.isfinite(v):
                out[k] = v
        except (TypeError, ValueError):
            pass
    out["zoom"] = pj.clamp(out["zoom"], pj.ZOOM_MIN, pj.ZOOM_MAX)
    out["name"] = str(state.get("name") or "")
    out["region"] = state.get("region") if state.get("region") in pj.REGIONS else None
    content = state.get("content") or {}
    for k, v in DEFAULT_CONTENT.items():
        if k not in ("lines", "fill", "relief_scale", "line_scale", "fill_scale",
                     "countries", "city_style", "night", "edge",
                     "shapes") \
                and k in content \
                and type(content[k]) is type(v):
            out["content"][k] = content[k]
    c = out["content"]
    for key in ("relief_scale", "line_scale", "fill_scale"):
        if content.get(key) in SCALES:
            c[key] = content[key]
    fills = content.get("fill") if isinstance(content.get("fill"), dict) else {}
    for which in ("land", "ocean", "lakes"):
        color = fills.get(which)
        if color == NO_FILL:
            c["fill"][which] = NO_FILL
        elif isinstance(color, str) and _HEX.match(color):
            c["fill"][which] = color.upper()
    lines = content.get("lines") if isinstance(content.get("lines"), dict) else {}
    for feature, _label, _role in LINE_FEATURES:
        given = lines.get(feature) if isinstance(lines.get(feature), dict) else {}
        target = c["lines"][feature]
        color = given.get("color")
        if isinstance(color, str) and _HEX.match(color):
            target["color"] = color.upper()
        try:
            width = float(given.get("width", target["width"]))
            if math.isfinite(width):
                target["width"] = round(pj.clamp(width, LINE_WIDTH_MIN, LINE_WIDTH_MAX), 2)
        except (TypeError, ValueError):
            pass
        if "style" in target and given.get("style") in dict(LINE_PATTERNS).values():
            target["style"] = given["style"]
    if c["scale"] not in SCALES:
        c["scale"] = "110m"
    if c["background"] not in BACKGROUNDS:
        c["background"] = "fill"
    if c["style"] not in STYLES:
        c["style"] = "auto"
    c["grid"] = grid_spec(content)
    c["label_style"] = label_spec(content)
    c["edge"] = edge_spec(content)
    c["countries"] = country_spec(content)
    c["city_style"] = city_spec(content)
    c["night"] = night_spec(content)
    c["shapes"] = shp.normalize_shapes(content.get("shapes"))
    if not isinstance(content.get("shapes_great_circle"), bool):
        # Views saved before the shared setting kept it per polygon.
        old = content.get("shapes") if isinstance(content.get("shapes"), list) else []
        c["shapes_great_circle"] = any(isinstance(x, dict) and x.get("great_circle") is True
                                       for x in old)
    return out


def _param_value(p, v):
    """A projection parameter from a saved file, as its kind allows (a number
    in range, or one of its choices), else None. The map's code is built
    from these and run, so nothing from a file may reach it unchecked (a
    plot or view file from someone else must not be able to run code)."""
    if p.kind == "choice":
        allowed = [value for _label, value in p.choices] or [p.default]
        return v if v in allowed else None
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    if p.kind == "int":
        return int(round(f))
    return f


def _hex_or_none(value, allow_none: bool = False) -> Optional[str]:
    if allow_none and value == NO_FILL:
        return NO_FILL
    if isinstance(value, str) and _HEX.match(value):
        return value.upper()
    return None


def _number(given: Dict[str, Any], key: str, default: float, lo: float, hi: float,
            digits: int = 2) -> float:
    try:
        v = float(given.get(key, default))
        if isinstance(given.get(key), bool) or not math.isfinite(v):
            return default
        return round(pj.clamp(v, lo, hi), digits)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Country fills and cities
# ---------------------------------------------------------------------------
def country_spec(content: Dict[str, Any]) -> Dict[str, Any]:
    """Validated country fills."""
    out = copy.deepcopy(DEFAULT_CONTENT["countries"])
    given = content.get("countries")
    if not isinstance(given, dict):
        return out
    if given.get("mode") in dict(COUNTRY_MODES).values():
        out["mode"] = given["mode"]
    colors = given.get("colors") if isinstance(given.get("colors"), dict) else {}
    names = given.get("names") if isinstance(given.get("names"), dict) else {}
    for code, color in list(colors.items())[:MAX_COUNTRY_COLORS]:
        color = _hex_or_none(color)
        if isinstance(code, str) and _COUNTRY_CODE.match(code) and color:
            out["colors"][code] = color
            name = names.get(code)
            if isinstance(name, str) and name.strip():
                out["names"][code] = " ".join(name.split())[:60]
    return out


def city_spec(content: Dict[str, Any]) -> Dict[str, Any]:
    """Validated city marker and label style."""
    d = DEFAULT_CONTENT["city_style"]
    out = copy.deepcopy(d)
    given = content.get("city_style")
    if not isinstance(given, dict):
        return out
    if given.get("min_pop") in dict(CITY_POPULATIONS):
        out["min_pop"] = int(given["min_pop"])
    if given.get("marker") in dict(CITY_MARKERS).values():
        out["marker"] = given["marker"]
    for key in ("scale", "labels"):
        if isinstance(given.get(key), bool):
            out[key] = given[key]
    out["size"] = _number(given, "size", d["size"], CITY_SIZE_MIN, CITY_SIZE_MAX, 1)
    out["edge_width"] = _number(given, "edge_width", d["edge_width"],
                                CITY_EDGE_MIN, CITY_EDGE_MAX)
    out["alpha"] = _number(given, "alpha", d["alpha"], CITY_ALPHA_MIN, CITY_ALPHA_MAX)
    out["label_size"] = _number(given, "label_size", d["label_size"],
                                CITY_LABEL_MIN, CITY_LABEL_MAX, 1)
    out["color"] = _hex_or_none(given.get("color"))
    out["edge"] = _hex_or_none(given.get("edge"), allow_none=True)
    out["label_color"] = _hex_or_none(given.get("label_color"))
    if given.get("label_bg") in dict(CITY_LABEL_BGS).values():
        out["label_bg"] = given["label_bg"]
    out["label_bg_color"] = _hex_or_none(given.get("label_bg_color"))
    out["label_bg_alpha"] = _number(given, "label_bg_alpha", d["label_bg_alpha"], 0.0, 1.0)
    names = given.get("names") if isinstance(given.get("names"), (list, tuple)) else []
    seen = set()
    for name in names:
        if not isinstance(name, str) or not name.strip():
            continue
        name = " ".join(name.split())[:60]
        if name.casefold() not in seen and len(out["names"]) < MAX_CITY_NAMES:
            seen.add(name.casefold())
            out["names"].append(name)
    return out


def city_colors(content: Dict[str, Any]) -> Dict[str, str]:
    """Marker face, marker edge ("none" allowed) and name colors in use."""
    cs = city_spec(content)
    pal = palette(content)
    return {"color": cs["color"] or pal["city"],
            "edge": cs["edge"] or pal["city_edge"],
            "label": cs["label_color"] or pal["city_label"],
            "label_bg": cs["label_bg_color"] or pal["city_label_bg"]}


def population_text(n: int) -> str:
    return dict(CITY_POPULATIONS).get(n, f"{n:,}")


def named_cities(content: Dict[str, Any]) -> List[str]:
    """The names to show, when showing cities by name is switched on."""
    return city_spec(content)["names"] if content.get("named_cities") else []


def city_summary(content: Dict[str, Any]) -> str:
    cap, big = content.get("capitals"), content.get("cities")
    pop = population_text(city_spec(content)["min_pop"])
    named = len(named_cities(content))
    parts = ((["Capitals"] if cap else []) + ([f"over {pop}"] if big else [])
             + ([f"{named} named"] if named else []))
    if not parts:
        return "Off"
    text = " + ".join(parts)
    return text[0].upper() + text[1:]


def city_scale(content: Dict[str, Any]) -> str:
    """Natural Earth populated places: 1:50m unless Detail is High."""
    return "10m" if content["scale"] == "10m" else "50m"


# ---------------------------------------------------------------------------
# Day and night
# ---------------------------------------------------------------------------
def parse_night_time(text) -> Optional[_dt.datetime]:
    """'2026-09-16T18:00' -> an aware UTC datetime, or None."""
    if not isinstance(text, str):
        return None
    try:
        when = _dt.datetime.strptime(text.strip()[:16], NIGHT_TIME_FORMAT)
    except ValueError:
        return None
    if not NIGHT_YEARS[0] <= when.year <= NIGHT_YEARS[1]:
        return None
    return when.replace(tzinfo=_dt.timezone.utc)


def format_night_time(when: _dt.datetime) -> str:
    """Any datetime (naive means UTC) -> the stored '2026-09-16T18:00' form."""
    if when.tzinfo is not None:
        when = when.astimezone(_dt.timezone.utc)
    return when.strftime(NIGHT_TIME_FORMAT)


def utc_now_text() -> str:
    return format_night_time(_dt.datetime.now(_dt.timezone.utc))


def night_spec(content: Dict[str, Any]) -> Dict[str, Any]:
    """Validated day-and-night settings."""
    d = DEFAULT_CONTENT["night"]
    out = copy.deepcopy(d)
    out["top"] = out["layer"] == "arrows"
    given = content.get("night")
    if not isinstance(given, dict):
        return out
    when = parse_night_time(given.get("when"))
    out["when"] = format_night_time(when) if when else None
    out["shade"] = _number(given, "shade", d["shade"], 0.0, SHADE_MAX)
    out["lights_opacity"] = _number(given, "lights_opacity", d["lights_opacity"], 0.1, 1.0)
    if isinstance(given.get("lights"), bool):
        out["lights"] = given["lights"]
    if given.get("lights_detail") == "low":
        out["lights_detail"] = "low"
    if given.get("layer") in NIGHT_LAYERS:
        out["layer"] = given["layer"]
    elif given.get("top") is True:
        out["layer"] = "arrows"                 # "On top", before there was a choice
    # (kept for what still reads it: on top of everything)
    out["top"] = out["layer"] == "arrows"
    return out


def night_time(content: Dict[str, Any]) -> _dt.datetime:
    """The moment the map shows (UTC); the current minute if none is set."""
    when = parse_night_time(night_spec(content)["when"])
    if when is None:
        when = parse_night_time(utc_now_text())
    return when


def night_detail(content: Dict[str, Any]) -> str:
    """Which night-lights image the map uses: the large one only at High detail."""
    spec = night_spec(content)
    if content["scale"] == "10m" and spec["lights_detail"] != "low":
        return "high"
    return "low"


def needs_night_lights(state: Dict[str, Any]) -> bool:
    c = state["content"]
    return bool(c.get("daynight") and night_spec(c)["lights"])


def night_download_needed(state: Dict[str, Any]) -> Optional[str]:
    """The night-lights image this state would have to download, if any."""
    from esdtools.maps import nightlights
    if not needs_night_lights(state):
        return None
    detail = night_detail(state["content"])
    return None if nightlights.is_cached(detail) else detail


def image_detail() -> str:
    """How much of the downloaded images maps read (an app preference)."""
    from esdtools.maps import image_store
    return image_store.detail()


def crop_pixels(regrid: int) -> int:
    """How many source pixels of a stored image a map this wide should read.

    Cartopy warps the image it is given pixel by pixel, so reading much more
    than the map can show only costs time. `regrid` is how many pixels across
    the image is resampled to.
    """
    return int(min(1500000, max(200000, int(regrid) ** 2 // 4)))


def _detail_arg(name: str = "detail") -> str:
    """The detail argument for relief_image()/night_lights_image(), when it
    isn't the default."""
    from esdtools.maps import relief
    value = image_detail()
    return "" if value == relief.DEFAULT_DETAIL else f', {name}="{value}"'


def night_summary(content: Dict[str, Any]) -> str:
    if not content.get("daynight"):
        return "Off"
    text = night_time(content).strftime("%Y-%m-%d %H:%M UTC")
    return text + (" \u00B7 lights" if night_spec(content)["lights"] else "")


def needs_shapes(state: Dict[str, Any]) -> bool:
    c = state["content"]
    spec = country_spec(c)
    return bool(c["capitals"] or c["cities"] or named_cities(c) or spec["colors"]
                or spec["mode"] == "distinct")


def any_cities(content: Dict[str, Any]) -> bool:
    return bool(content.get("capitals") or content.get("cities") or named_cities(content))


def visible_shapes(content: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [s for s in shp.normalize_shapes(content.get("shapes")) if s["visible"]]


# ---------------------------------------------------------------------------
# Gridline placement and label style
# ---------------------------------------------------------------------------
def every(step: float, lo: float, hi: float) -> List[float]:
    """lo, lo+step, ... up to hi (inclusive), as tidy numbers."""
    n = int(math.floor((hi - lo) / step + 1e-9))
    return [round(lo + i * step, 4) for i in range(n + 1)]


def preset_lons(step: float) -> List[float]:
    return every(step, -180.0, 180.0)


def preset_lats(step: float) -> List[float]:
    # Start from the equator so that every preset includes it.
    k = int(math.floor(90.0 / step + 1e-9))
    return every(step, -k * step, k * step)


def clean_values(values, kind: str) -> List[float]:
    """Sorted, de-duplicated, in-range gridline positions.

    Longitudes may be given on 0-360; they are stored on -180..180 (with 180
    kept as 180). Latitudes outside -90..90 are dropped.
    """
    out = set()
    for v in values or []:
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(v):
            continue
        if kind == "lon":
            if not -180.0 <= v <= 180.0:
                v = (v + 180.0) % 360.0 - 180.0
        elif not -90.0 <= v <= 90.0:
            continue
        out.add(round(v, 4) + 0.0)
    return sorted(out)[:MAX_GRID_VALUES]


def parse_values(text: str, kind: str) -> List[float]:
    """'-60, 0, 60' or '30W 0 30E' (or with degree signs) -> numbers."""
    values = []
    for token in re.split(r"[,;\s]+", (text or "").strip()):
        token = token.replace("\u00B0", "").strip()
        if not token:
            continue
        m = re.fullmatch(r"([-+]?\d*\.?\d+)([NnSsEeWw]?)", token)
        if not m:
            raise ValueError(f"'{token}' is not a number")
        v = float(m.group(1))
        hemi = m.group(2).upper()
        if hemi and (hemi in "NS") != (kind == "lat"):
            raise ValueError(f"'{token}': use {'N/S' if kind == 'lat' else 'E/W'} here")
        if hemi in ("S", "W"):
            v = -abs(v)
        values.append(v)
    return clean_values(values, kind)


def format_values(values: List[float]) -> str:
    return ", ".join(pj.fmt_num(v) for v in values)


#: How far towards the poles longitude lines may be stopped (see "max_lat").
GRID_MAX_LAT_MIN, GRID_MAX_LAT_MAX = 45.0, 90.0
#: Gridlines drawn "on top": over every data layer (contours 2.6, vectors 4).
GRID_TOP_ZORDER = 5


#: Marked lines (grid["marked"]): how many, and how a new one looks.
MAX_MARKED = 20
MARKED_DEFAULT = {"axis": "lat", "value": 0.0, "color": "#C0392B", "width": 1.2,
                  "style": "-", "on": True}
#: Lines one may want marked: (name, axis, value). The polar circles and the
#: tropics at the Earth's axial tilt, about 23.44° (IERS 2010).
MARKED_PRESETS = (
    ("Equator", "lat", 0.0),
    ("Tropic of Cancer", "lat", 23.44), ("Tropic of Capricorn", "lat", -23.44),
    ("Arctic Circle", "lat", 66.56), ("Antarctic Circle", "lat", -66.56),
    ("Prime meridian", "lon", 0.0), ("Date line (180°)", "lon", 180.0),
)


def marked_lines(given: Any) -> List[Dict[str, Any]]:
    """Validated marked lines (see DEFAULT_CONTENT["grid"])."""
    out: List[Dict[str, Any]] = []
    for m in (given if isinstance(given, list) else [])[:MAX_MARKED]:
        if not isinstance(m, dict) or m.get("axis") not in ("lat", "lon"):
            continue
        try:
            v = float(m.get("value"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(v):
            continue
        if m["axis"] == "lat":
            v = pj.clamp(v, -90.0, 90.0)
        elif abs(v) != 180.0:
            v = (v + 180.0) % 360.0 - 180.0    # -180..180 (180 itself kept)
        line = dict(MARKED_DEFAULT, axis=m["axis"], value=round(v, 4))
        color = m.get("color")
        if isinstance(color, str) and _HEX.match(color):
            line["color"] = color.upper()
        line["width"] = _number(m, "width", MARKED_DEFAULT["width"], LINE_WIDTH_MIN,
                                LINE_WIDTH_MAX)
        if m.get("style") in dict(LINE_PATTERNS).values():
            line["style"] = m["style"]
        # Switched off: kept in the list (with its style) but not drawn.
        line["on"] = bool(m.get("on", True))
        out.append(line)
    return out


def marked_on(content: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The marked lines to draw: those switched on."""
    return [m for m in grid_spec(content)["marked"] if m["on"]]


def marked_name(line: Dict[str, Any]) -> str:
    """"Arctic Circle", or "40°N", "30°W"."""
    for name, axis, value in MARKED_PRESETS:
        if axis == line["axis"] and abs(value - line["value"]) < 1e-6:
            return name
    v = float(line["value"])
    if line["axis"] == "lat":
        return f"{pj.fmt_num(abs(v))}°{'N' if v > 0 else 'S' if v < 0 else ''}"
    return f"{pj.fmt_num(abs(v))}°{'E' if 0 < v < 180 else 'W' if v < 0 else ''}"


def marked_line_code(line: Dict[str, Any], ax: str = "ax") -> List[str]:
    """Statements that draw one marked line: a parallel or a meridian as a
    line of points one degree apart (a shapely LineString in longitude/
    latitude), given to Cartopy as a geometry, which it projects and cuts
    where the line leaves the map (behind the globe of an orthographic
    view, say). ax.plot with a transform doesn't: on such a map the line
    came out as a jagged polygon. Needs `LineString` (shapely.geometry)."""
    v = pj.fmt_num(line["value"])
    if line["axis"] == "lat":
        pts = f"[(x, {v}) for x in range(-180, 181)]"
    else:
        pts = f"[({v}, y) for y in range(-90, 91)]"
    return [f"# {marked_name(line)}",
            f"{ax}.add_geometries([LineString({pts})], ccrs.PlateCarree(), "
            f'facecolor="none", edgecolor="{line["color"]}", '
            f'linewidth={pj.fmt_num(line["width"])}, linestyle="{line["style"]}", '
            f"zorder={GRID_TOP_ZORDER})"]


def _grid_extras(given: Dict[str, Any]) -> Dict[str, Any]:
    try:
        max_lat = float(given.get("max_lat", GRID_MAX_LAT_MAX))
    except (TypeError, ValueError):
        max_lat = GRID_MAX_LAT_MAX
    if not math.isfinite(max_lat):
        max_lat = GRID_MAX_LAT_MAX
    return {"top": bool(given.get("top", False)),
            "max_lat": round(pj.clamp(max_lat, GRID_MAX_LAT_MIN, GRID_MAX_LAT_MAX), 1),
            "marked": marked_lines(given.get("marked"))}


def grid_spec(content: Dict[str, Any]) -> Dict[str, Any]:
    """Validated gridline placement. Reads the old 'grid_step' setting too."""
    given = content.get("grid")
    if isinstance(given, dict):
        mode = given.get("mode") if given.get("mode") in ("auto", "manual") else "auto"
        return {"mode": mode,
                "lons": clean_values(given.get("lons"), "lon"),
                "lats": clean_values(given.get("lats"), "lat"),
                **_grid_extras(given)}
    step = content.get("grid_step")
    if isinstance(step, (int, float)) and not isinstance(step, bool) and step > 0:
        return {"mode": "manual", "lons": preset_lons(step), "lats": preset_lats(step),
                **_grid_extras({})}
    return copy.deepcopy(DEFAULT_CONTENT["grid"])


def label_spec(content: Dict[str, Any]) -> Dict[str, Any]:
    """Validated label style, with defaults for anything missing."""
    out = copy.deepcopy(DEFAULT_CONTENT["label_style"])
    given = content.get("label_style")
    if not isinstance(given, dict):
        return out
    try:
        size = float(given.get("size", out["size"]))
        if math.isfinite(size):
            out["size"] = round(pj.clamp(size, LABEL_SIZE_MIN, LABEL_SIZE_MAX), 1)
    except (TypeError, ValueError):
        pass
    for key, options in (("weight", LABEL_WEIGHTS), ("style", LABEL_SLANTS),
                         ("family", LABEL_FAMILIES)):
        if given.get(key) in dict(options).values():
            out[key] = given[key]
    color = given.get("color")
    if isinstance(color, str) and _HEX.match(color):
        out["color"] = color.upper()
    sides = given.get("sides") if isinstance(given.get("sides"), dict) else {}
    for side, _label in LABEL_SIDES:
        if isinstance(sides.get(side), bool):
            out["sides"][side] = sides[side]
    for key in ("pad_lon", "pad_lat"):
        try:
            pad = float(given.get(key, out[key]))
            if math.isfinite(pad):
                out[key] = round(pj.clamp(pad, LABEL_PAD_MIN, LABEL_PAD_MAX), 1)
        except (TypeError, ValueError):
            pass
    if given.get("place") in dict(LABEL_PLACES).values():
        out["place"] = given["place"]
    for key, options in (("lon_format", ("ew", "360")), ("lat_format", ("ns", "signed")),
                         ("box", ("auto", "none", "halo", "box"))):
        if given.get(key) in options:
            out[key] = given[key]
    for key in ("box_color", "box_edge"):
        v = given.get(key)
        if isinstance(v, str) and _HEX.match(v):
            out[key] = v.upper()
    for key, lo, hi in (("box_edge_width", 0.0, 5.0), ("halo_width", 0.1, 20.0),
                        ("box_alpha", 0.0, 1.0), ("zorder", 0.0, 100.0)):
        try:
            v = float(given.get(key, out[key]))
            if math.isfinite(v):
                out[key] = round(pj.clamp(v, lo, hi), 3)
        except (TypeError, ValueError):
            pass
    for key, lo, hi in (("lats_from", -90.0, 90.0), ("lats_to", -90.0, 90.0),
                        ("lats_every", 0.1, 90.0), ("lons_from", -180.0, 360.0),
                        ("lons_to", -180.0, 360.0), ("lons_every", 0.1, 180.0),
                        ("hand_step", 0.5, 90.0)):
        v = given.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[key] = round(pj.clamp(float(v), lo, hi), 4)
    if given.get("hand_axis") in ("", "lat", "lon"):
        out["hand_axis"] = given["hand_axis"]
    if given.get("hand_snap") in ("line", "corner", "none"):
        out["hand_snap"] = given["hand_snap"]
    for key, old_key, kind in (("along_lons", "along_lon", "lon"),
                               ("along_lats", "along_lat", "lat")):
        v = given.get(key, given.get(old_key))
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = [v]                           # (one value, as before)
        values = clean_values(v, kind) if isinstance(v, (list, tuple)) else []
        if values:
            out[key] = values
    return out


#: Where the gridline labels go (label_style["place"]).
LABEL_PLACES = (("Edges", "edges"), ("Inside", "inside"), ("On lines", "along"),
                ("By hand", "hand"))
#: The map's shapes (edge["shape"]) and frames (edge["frame"]).
EDGE_SHAPES = (("As the view", "view"), ("Circle", "circle"), ("Wedge", "wedge"),
               ("As the data", "data"))
#: As the data: at most this many points of the data's outline are kept.
MAX_RING_POINTS = 1440
EDGE_FRAMES = (("Plain", "plain"), ("Alternating", "alternating"))
#: No frame at all (the Frame buttons both off): no line round the map.
NO_FRAME = "none"
EDGE_WIDTH_MIN, EDGE_WIDTH_MAX = 1.0, 20.0
EDGE_STEP_MIN, EDGE_STEP_MAX = 0.5, 90.0
OUTLINE_WIDTH_MIN, OUTLINE_WIDTH_MAX = 0.0, 10.0


def edge_spec(content: Dict[str, Any]) -> Dict[str, Any]:
    """The map's shape and frame, checked (DEFAULT_CONTENT["edge"])."""
    out = copy.deepcopy(DEFAULT_CONTENT["edge"])
    given = content.get("edge") if isinstance(content.get("edge"), dict) else {}
    if given.get("shape") in dict(EDGE_SHAPES).values():
        out["shape"] = given["shape"]
    if given.get("frame") in tuple(dict(EDGE_FRAMES).values()) + (NO_FRAME,):
        out["frame"] = given["frame"]
    for key, lo, hi in (("lon0", -180.0, 360.0), ("lon1", -180.0, 360.0),
                        ("lat0", -90.0, 90.0), ("lat1", -90.0, 90.0),
                        ("width", EDGE_WIDTH_MIN, EDGE_WIDTH_MAX),
                        ("step", EDGE_STEP_MIN, EDGE_STEP_MAX),
                        ("outline_width", OUTLINE_WIDTH_MIN, OUTLINE_WIDTH_MAX)):
        try:
            v = float(given.get(key, out[key]))
            if math.isfinite(v):
                out[key] = round(pj.clamp(v, lo, hi), 3)
        except (TypeError, ValueError):
            pass
    if out["lon1"] < out["lon0"]:
        out["lon1"] += 360.0                  # (across the date line)
    if out["lon1"] - out["lon0"] < 1.0:
        out["lon1"] = out["lon0"] + 1.0
    if out["lon1"] - out["lon0"] > 360.0:
        out["lon1"] = out["lon0"] + 360.0
    lat0, lat1 = sorted((out["lat0"], out["lat1"]))
    if lat1 - lat0 < 1.0:
        lat1 = min(90.0, lat0 + 1.0)
        lat0 = lat1 - 1.0
    out["lat0"], out["lat1"] = lat0, lat1
    for key in ("outline_color", "figure_color"):
        v = given.get(key)
        if isinstance(v, str) and _HEX.match(v):
            out[key] = v.upper()
    colors = given.get("colors") if isinstance(given.get("colors"), (list, tuple)) else []
    for i in range(2):
        if i < len(colors) and isinstance(colors[i], str) and _HEX.match(colors[i]):
            out["colors"][i] = colors[i].upper()
    out["ring"] = _clean_ring(given.get("ring"))
    return out


def _clean_ring(raw: Any) -> List[List[float]]:
    """A data outline's points, checked: [lon, lat] pairs of numbers
    (latitudes within ±90), at most MAX_RING_POINTS (evenly thinned)."""
    pts: List[List[float]] = []
    for p in raw if isinstance(raw, (list, tuple)) else []:
        try:
            lon, lat = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(lon) and math.isfinite(lat) and -90.0 <= lat <= 90.0:
            pts.append([round(lon, 4), round(lat, 4)])
    if len(pts) > MAX_RING_POINTS:
        step = len(pts) / MAX_RING_POINTS
        pts = [pts[int(i * step)] for i in range(MAX_RING_POINTS)]
    return pts if len(pts) >= 3 else []


def is_wedge(state: Dict[str, Any]) -> bool:
    """The map's edge is a lon/lat box (edge["shape"] "wedge")."""
    return edge_spec(state.get("content") or {})["shape"] == "wedge"


def is_data_shaped(state: Dict[str, Any]) -> bool:
    """The map's edge is the data's outline (edge["shape"] "data", with one)."""
    e = edge_spec(state.get("content") or {})
    return e["shape"] == "data" and len(e["ring"]) >= 3


def is_cut(state: Dict[str, Any]) -> bool:
    """The map cut to a shape given in longitude and latitude (a wedge, or
    the data's outline): its edge and limits come from that shape."""
    return is_wedge(state) or is_data_shaped(state)


def lonlat_box(state: Dict[str, Any], crs) -> tuple:
    """(lon0, lon1, lat0, lat1) the map shows: the wedge's box, the data's
    outline's, or the view's."""
    if is_wedge(state):
        e = edge_spec(state["content"])
        return (e["lon0"], e["lon1"], e["lat0"], e["lat1"])
    if is_data_shaped(state):
        ring = edge_spec(state["content"])["ring"]
        lons = [p[0] for p in ring]
        lats = [p[1] for p in ring]
        return (min(lons), max(lons), min(lats), max(lats))
    return pj.view_lonlat_box(crs, state["zoom"], state["ox"], state["oy"])


def wedge_lines(state: Dict[str, Any], ax: str = "ax") -> List[str]:
    """The statements that make the lon/lat box the map's edge (a wedge on a
    conic or polar map). The box's edge is taken into the map's own
    coordinates first: the part of it the projection can't show (past a
    pole, behind the globe) is left out, and the view is set round the rest,
    so a box partly off the map never stops the drawing (Cartopy's
    set_extent would ask for limits that aren't numbers). Fewer than three
    points left: the map stays as the view shows it.
    Borrowed: Cartopy's set_boundary with a path, as in its gallery's
    Lambert conformal examples
    (https://scitools.org.uk/cartopy/docs/latest/reference/generated/cartopy.mpl.geoaxes.GeoAxes.html#cartopy.mpl.geoaxes.GeoAxes.set_boundary)."""
    e = edge_spec(state["content"])
    if is_data_shaped(state):
        # As the data: the outer edge of the data's grid (its cells' outer
        # corners, render/outline.data_ring) instead of a box.
        lines = ["# The map cut to the data: the outer edge of its grid as the map's edge",
                 "import numpy as np",
                 "import matplotlib.path as mpath",
                 "w_edge = np.array(" + _ring_literal(e["ring"]) + ")"]
    else:
        box = ", ".join(pj.fmt_num(e[k]) for k in ("lon0", "lon1", "lat0", "lat1"))
        lines = [
            "# A wedge-shaped map: the longitude/latitude box as the map's edge",
            "import numpy as np",
            "import matplotlib.path as mpath",
            f"w_lon0, w_lon1, w_lat0, w_lat1 = {box}",
            "w_lons = np.linspace(w_lon0, w_lon1, 181)",
            "w_lats = np.linspace(w_lat0, w_lat1, 91)",
            "w_edge = np.concatenate([",
            "    np.column_stack([w_lons, np.full_like(w_lons, w_lat0)]),",
            "    np.column_stack([np.full_like(w_lats, w_lon1), w_lats]),",
            "    np.column_stack([w_lons[::-1], np.full_like(w_lons, w_lat1)]),",
            "    np.column_stack([np.full_like(w_lats, w_lon0), w_lats[::-1]])])"]
    return lines + [
        f"w_xy = {ax}.projection.transform_points(ccrs.PlateCarree(), w_edge[:, 0], "
        "w_edge[:, 1])[:, :2]",
        "w_xy = w_xy[np.isfinite(w_xy).all(axis=1)]",
        "if len(w_xy) >= 3:",
        "    w_xy = np.vstack([w_xy, w_xy[:1]])",
        f"    {ax}.set_xlim(w_xy[:, 0].min(), w_xy[:, 0].max())",
        f"    {ax}.set_ylim(w_xy[:, 1].min(), w_xy[:, 1].max())",
        f"    {ax}.set_boundary(mpath.Path(w_xy), transform={ax}.transData)",
        "else:",
        "    w_xy = None  # (none of the box is on this map: the view as it is)",
    ]


def _ring_literal(ring: Sequence[Sequence[float]]) -> str:
    """The outline's points as a list, a few to a line."""
    pts = [f"[{pj.fmt_num(lo)}, {pj.fmt_num(la)}]" for lo, la in ring]
    rows = [", ".join(pts[i:i + 6]) for i in range(0, len(pts), 6)]
    return "[\n    " + ",\n    ".join(rows) + "]"


def _ring_lines(state: Dict[str, Any], ax: str, p: str) -> List[str]:
    """Statements that make `{p}_ring`: the map's edge in its own
    coordinates (the wedge's box, the circle, or the view's rectangle cut to
    the projection's domain), finely divided into `{p}_pts`, and those
    points' longitudes and latitudes `{p}_lon`, `{p}_lat`. Needs np, sgeom."""
    area = [f"{p}_area = sgeom.box({p}_x0, {p}_y0, {p}_x1, {p}_y1).intersection("
            f"{ax}.projection.domain)",
            f"{p}_area = max(getattr({p}_area, 'geoms', [{p}_area]), key=lambda g: g.area)",
            f"{p}_ring = np.asarray({p}_area.exterior.coords)"]
    lines = [f"{p}_x0, {p}_x1 = sorted({ax}.get_xlim())",
             f"{p}_y0, {p}_y1 = sorted({ax}.get_ylim())"]
    if is_cut(state):
        lines += [f"{p}_ring = w_xy", f"if {p}_ring is None:"] + ["    " + a for a in area]
    elif is_circular(state):
        lines += [f"{p}_t = np.linspace(0.0, 2.0 * np.pi, 721)",
                  f"{p}_r = min({p}_x1 - {p}_x0, {p}_y1 - {p}_y0) / 2.0",
                  f"{p}_ring = np.column_stack([({p}_x0 + {p}_x1) / 2 + {p}_r * np.cos({p}_t),",
                  f"                           ({p}_y0 + {p}_y1) / 2 + {p}_r * np.sin({p}_t)])"]
    else:
        lines += area
    return lines


def _divide_lines(ax: str, p: str) -> List[str]:
    return [
        f"{p}_d = np.hypot(*np.diff({p}_ring, axis=0).T)",
        f"{p}_n = np.maximum(1, np.ceil({p}_d / (max({p}_x1 - {p}_x0, {p}_y1 - {p}_y0) / 600))"
        ".astype(int))",
        f"{p}_pts = np.concatenate([np.linspace({p}_ring[i], {p}_ring[i + 1], {p}_n[i] + 1)[:-1]",
        f"                        for i in range(len({p}_ring) - 1)] + [{p}_ring[-1:]])",
        f"{p}_geo = ccrs.PlateCarree().transform_points({ax}.projection, {p}_pts[:, 0], "
        f"{p}_pts[:, 1])",
        f"{p}_lon, {p}_lat = {p}_geo[:, 0], {p}_geo[:, 1]",
    ]


#: The alternating frame's lines carry this gid, so the layered drawing
#: keeps them as a part of their own (render/layered.py): switching the frame
#: on or off, or restyling it, redraws only the frame.
FRAME_GID = "alternating-frame"


def frame_lines(state: Dict[str, Any], ax: str = "ax") -> List[str]:
    """The statements that draw an alternating frame: the map's edge in
    segments of two colors, a new segment wherever the edge crosses a
    multiple of `step` degrees of longitude (along a parallel) or latitude
    (along a meridian), whatever the map's shape (rectangle, circle, wedge,
    a whole-globe outline). How: the edge is taken in the map's own
    coordinates (the view's rectangle cut to the projection's domain, the
    circle, or the wedge's box), divided finely, each piece given the
    longitude or latitude it runs along (whichever changes more), and the
    pieces drawn as one LineCollection, alternately in the two colors.
    Borrowed: the "zebra" frame of printed atlases; Shapely's box and
    intersection (https://shapely.readthedocs.io/en/stable/manual.html), as
    Cartopy keeps a projection's domain."""
    e = edge_spec(state["content"])
    c0, c1 = e["colors"]
    lines = [
        "# An alternating frame: the map's edge in segments of two colors",
        "import numpy as np",
        "import shapely.geometry as sgeom",
        "from matplotlib.collections import LineCollection",
        f"f_step, f_width, f_colors = {pj.fmt_num(e['step'])}, {pj.fmt_num(e['width'])}, "
        f'("{c0}", "{c1}")',
    ] + _ring_lines(state, ax, "f") + ["# Finely divided, then each piece's longitude or latitude"] \
        + _divide_lines(ax, "f") + [
        "f_dlon = (np.diff(f_lon) + 180.0) % 360.0 - 180.0",
        "f_dlat = np.diff(f_lat)",
        "f_mlon = f_lon[:-1] + f_dlon / 2",
        "f_mlat = (f_lat[:-1] + f_lat[1:]) / 2",
        "f_along = np.where(np.abs(f_dlon) * np.cos(np.deg2rad(f_mlat)) >= np.abs(f_dlat),",
        "                   f_mlon, f_mlat)",
        "f_k = np.floor(f_along / f_step)",
        "f_ok = np.isfinite(f_k)",
        "f_segs, f_cols, f_start = [], [], 0",
        "for i in range(1, len(f_k) + 1):",
        "    if i == len(f_k) or f_k[i] != f_k[f_start] or f_ok[i] != f_ok[f_start]:",
        "        if f_ok[f_start]:",
        "            f_segs.append(f_pts[f_start:i + 1])",
        "            f_cols.append(f_colors[int(f_k[f_start]) % 2])",
        "        f_start = i",
        "# Its outline first (a thin line of the first color along both sides),",
        "# then the segments over it",
        f"{ax}.add_collection(LineCollection([f_pts], colors=f_colors[0], "
        "linewidths=f_width + 1.2,",
        "                                  capstyle='butt', zorder=5.99, clip_on=False,",
        f"                                  gid=\"{FRAME_GID}\"))",
        f"{ax}.add_collection(LineCollection(f_segs, colors=f_cols, linewidths=f_width,",
        "                                  capstyle='butt', zorder=6, clip_on=False,",
        f"                                  gid=\"{FRAME_GID}\"))",
    ]
    return _guarded(lines, "The alternating frame")


def _guarded(lines: List[str], what: str) -> List[str]:
    """`lines` (a comment first) inside try: a part that can't be drawn on
    some odd view leaves the rest of the map as it is."""
    return [lines[0], "try:"] + ["    " + ln for ln in lines[1:]] + [
        "except Exception as part_error:  # (the map is drawn without it)",
        f'    print("{what} could not be drawn:", part_error)']


def label_look_lines(state: Dict[str, Any], on_map: bool) -> List[str]:
    """Statements that define the gridline labels' look and numbers (Label
    settings): `lbl_kw`, what each label's text takes besides its style
    (zorder; a box or a halo behind it), and `lbl_lon(v)`, `lbl_lat(v)`, a
    longitude's and a latitude's words. `on_map`: labels on the map itself
    (Inside, On lines), which get a box unless told otherwise."""
    ls = label_spec(state["content"])
    paper = palette(state["content"])["paper"]
    fill = ls["box_color"] or paper
    box = ls["box"] if ls["box"] != "auto" else ("box" if on_map else "none")
    kw = [f"'zorder': {pj.fmt_num(ls['zorder'])}"]
    if box == "box":
        edge = f"'{ls['box_edge']}'" if ls["box_edge"] else "'none'"
        kw.append(f"'bbox': {{'boxstyle': 'round,pad=0.15', 'fc': '{fill}', 'ec': {edge}, "
                  f"'lw': {pj.fmt_num(ls['box_edge_width'])}, "
                  f"'alpha': {pj.fmt_num(ls['box_alpha'])}}}")
    elif box == "halo":
        kw.append(f"'path_effects': [pe.withStroke(linewidth={pj.fmt_num(ls['halo_width'])}, "
                  f"foreground='{fill}', "
                  f"alpha={pj.fmt_num(ls['box_alpha'])})]")
    lon = ("    return f'{v % 360:g}°'" if ls["lon_format"] == "360" else
           "    w = (v + 180.0) % 360.0 - 180.0 if abs(v) != 180 else 180.0\n"
           "    return f'{abs(w):g}°' + ('' if w in (0, 180) else 'E' if w > 0 else 'W')")
    lat = ("    return f'{v:g}°'" if ls["lat_format"] == "signed" else
           "    return f'{abs(v):g}°' + ('' if v == 0 else 'N' if v > 0 else 'S')")
    return ["# The gridline labels' look and numbers",
            "import matplotlib.patheffects as pe",
            "lbl_kw = {" + ", ".join(kw) + "}",
            "def lbl_lon(v):", *lon.split("\n"),
            "def lbl_lat(v):", *lat.split("\n")]


def _label_text_lines(state: Dict[str, Any], ax: str, p: str) -> List[str]:
    """Statements that define {p}_put(x, y, words): one gridline label at the
    map point (x, y), with its look (lbl_kw: label_look_lines); left out when
    it is off the map, outside its edge (_ring_lines: the wedge's box, the
    circle, the view cut to the projection's domain). Not clipped: a frame
    or the map's edge never cuts it."""
    q = p + "e"
    return (["import matplotlib.path as mpath", "import shapely.geometry as sgeom"]
            + _ring_lines(state, ax, q)
            + [f"{p}_edge = mpath.Path({q}_ring[:, :2])",
               "",
               f"def {p}_put(x, y, words):",
               "    if not (np.isfinite(x) and np.isfinite(y)):",
               "        return",
               f"    if not {p}_edge.contains_point((x, y)):",
               "        return",
               f"    {ax}.text(x, y, words, ha='center', va='center', clip_on=False,",
               "            **dict(gl.xlabel_style, **lbl_kw))",
               ""])


def _range_lines(ls: Dict[str, Any]) -> List[str]:
    """On lines: the labels' own range and spacing, where chosen (From, To,
    Every), in place of the gridlines' places (a_lats, a_lons)."""
    out = []
    for kind, names in (("lats", "a_lats"), ("lons", "a_lons")):
        lo, hi, step = ls[f"{kind}_from"], ls[f"{kind}_to"], ls[f"{kind}_every"]
        if lo is None and hi is None and step is None:
            continue
        low = pj.fmt_num(lo) if lo is not None else f"np.nanmin({names})"
        high = pj.fmt_num(hi) if hi is not None else f"np.nanmax({names})"
        if step is not None:
            out += [f"{names} = np.arange({low}, {high} + {pj.fmt_num(step)} / 2, "
                    f"{pj.fmt_num(step)})"]
        else:
            out += [f"{names} = [v for v in {names} if {low} <= v <= {high}]"]
    if out:
        out.insert(0, "# (their own range and spacing)")
        out.append("a_lons = [((v + 180.0) % 360.0) - 180.0 if v > 180 else v for v in a_lons]")
    return out


def along_label_lines(state: Dict[str, Any], ax: str = "ax") -> List[str]:
    """The statements that put the gridline labels along chosen meridians
    (the latitudes) and parallels (the longitudes) instead of round the
    map's edge (label_style["place"] "along"). The gridlines' own places are
    used (Cartopy's LongitudeLocator and LatitudeLocator when they are
    chosen automatically), with Cartopy's LongitudeFormatter and
    LatitudeFormatter and the labels' style; a label off the map isn't drawn."""
    ls = label_spec(state["content"])
    out = [
        "# Gridline labels along chosen meridians and parallels",
        "import numpy as np",
        "from cartopy.mpl.ticker import (LatitudeFormatter, LatitudeLocator,",
        "                                LongitudeFormatter, LongitudeLocator)",
        "gl.top_labels = gl.bottom_labels = gl.left_labels = gl.right_labels = False",
        f"a_meridians = [{format_values(ls['along_lons'])}]",
        f"a_parallels = [{format_values(ls['along_lats'])}]",
        f"a_x0, a_x1 = sorted({ax}.get_xlim())",
        f"a_y0, a_y1 = sorted({ax}.get_ylim())",
        "# The gridlines' places over what the map shows",
        "a_gx, a_gy = np.meshgrid(np.linspace(a_x0, a_x1, 25), np.linspace(a_y0, a_y1, 25))",
        f"a_geo = ccrs.PlateCarree().transform_points({ax}.projection, a_gx.ravel(), "
        "a_gy.ravel())",
        "a_lons = (gl.xlocator or LongitudeLocator()).tick_values(np.nanmin(a_geo[:, 0]),",
        "                                                         np.nanmax(a_geo[:, 0]))",
        "a_lats = (gl.ylocator or LatitudeLocator()).tick_values(np.nanmin(a_geo[:, 1]),",
        "                                                        np.nanmax(a_geo[:, 1]))",
        *_range_lines(ls),
        "a_spots = [(lon, lat, lbl_lon(lon)) for lat in a_parallels",
        "           for lon in a_lons if -180 <= lon <= 180]",
        "a_spots += [(lon, lat, lbl_lat(lat)) for lon in a_meridians",
        "            for lat in a_lats if -90 < lat < 90 and lat not in a_parallels]",
        "for lon, lat, words in a_spots:",
        f"    x, y = {ax}.projection.transform_point(lon, lat, ccrs.PlateCarree())",
        "    if np.isfinite(x) and a_x0 <= x <= a_x1 and a_y0 <= y <= a_y1:",
        "        a_put(x, y, words)",
    ]
    out[5:5] = _label_text_lines(state, ax, "a")
    return _guarded(out, "The gridline labels along lines")


def inside_label_lines(state: Dict[str, Any], ax: str = "ax") -> List[str]:
    """The statements that put each gridline's label on the map, just inside
    its edge, where the line meets it (label_style["place"] "inside"): the
    edge (_ring_lines) brought a little toward the middle and divided
    finely; a longitude's label where that crosses its meridian lowest on
    the map, a latitude's where it crosses its parallel furthest left. A
    parallel that never meets the edge (round a polar map) is labeled along
    the map's middle meridian. Cartopy's locators and formatters, as above."""
    out = [
        "# Gridline labels inside the map, where each gridline meets its edge",
        "import numpy as np",
        "import shapely.geometry as sgeom",
        "import matplotlib.path as mpath",
        "from cartopy.mpl.ticker import (LatitudeFormatter, LatitudeLocator,",
        "                                LongitudeFormatter, LongitudeLocator)",
        "gl.top_labels = gl.bottom_labels = gl.left_labels = gl.right_labels = False",
    ] + _label_text_lines(state, ax, "i") + _ring_lines(state, ax, "i") + [
        "i_mid = np.nanmean(i_ring[:-1], axis=0)",
        "i_ring = i_mid + (i_ring - i_mid) * 0.93     # (a little inside the edge)",
    ] + _divide_lines(ax, "i") + [
        f"i_mlon = ccrs.PlateCarree().transform_points({ax}.projection, i_mid[:1], "
        "i_mid[1:])[0, 0]",
        "# The gridlines' places over what the map shows",
        "i_lons = (gl.xlocator or LongitudeLocator()).tick_values(np.nanmin(i_lon), "
        "np.nanmax(i_lon))",
        "i_lats = (gl.ylocator or LatitudeLocator()).tick_values(np.nanmin(i_lat), "
        "np.nanmax(i_lat))",
        "i_inside = mpath.Path(i_ring)",
        "",
        "def i_cross(d, pick):",
        "    # Where d (a coordinate minus the line's value) changes sign along the",
        "    # edge: the crossing `pick` chooses (lowest, leftmost), or None.",
        "    ok = np.isfinite(d[:-1]) & np.isfinite(d[1:]) & (np.abs(d[1:] - d[:-1]) < 90)",
        "    at = np.nonzero(ok & ((d[:-1] <= 0) != (d[1:] <= 0)))[0]",
        "    if not len(at):",
        "        return None",
        "    t = d[at] / (d[at] - d[at + 1])",
        "    xy = i_pts[at] + (i_pts[at + 1] - i_pts[at]) * t[:, None]",
        "    return xy[np.argmin(xy[:, pick])]",
        "",
        "for lon in i_lons:",
        "    if -180 <= lon <= 180:",
        "        xy = i_cross((i_lon - lon + 180.0) % 360.0 - 180.0, 1)",
        "        if xy is not None:",
        "            i_put(xy[0], xy[1], lbl_lon(lon))",
        "for lat in i_lats:",
        "    if -90 < lat < 90:",
        "        xy = i_cross(i_lat - lat, 0)",
        "        if xy is None:",
        f"            xy = {ax}.projection.transform_point(i_mlon, lat, ccrs.PlateCarree())",
        "            if not (np.isfinite(xy).all() and i_inside.contains_point(xy)):",
        "                continue",
        "        i_put(xy[0], xy[1], lbl_lat(lat))",
    ]
    return _guarded(out, "The gridline labels inside the map")


def grid_summary(content: Dict[str, Any]) -> str:
    g = grid_spec(content)
    if g["mode"] == "auto":
        return "Automatic"
    for step in GRID_PRESETS:
        if g["lons"] == preset_lons(step) and g["lats"] == preset_lats(step):
            return f"Every {step}\u00B0"
    return f"Manual: {len(g['lons'])} lon, {len(g['lats'])} lat"


# ---------------------------------------------------------------------------
# The drawing code
# ---------------------------------------------------------------------------
def needs_ticker(state: Dict[str, Any]) -> bool:
    c = state["content"]
    ls = label_spec(c)
    return bool(c["gridlines"] and (grid_spec(c)["mode"] == "manual"
                                    or ls["lon_format"] != "ew" or ls["lat_format"] != "ns"))


def needs_crop_helper(state: Dict[str, Any]) -> bool:
    return needs_relief_helper(state) or needs_night_lights(state)


def needs_relief_helper(state: Dict[str, Any]) -> bool:
    c = state["content"]
    return c["background"] == "relief" and relief_scale(c) != "110m"


def relief_download_needed(state: Dict[str, Any]) -> Optional[str]:
    """The relief scale this state would have to download, if any."""
    from esdtools.maps import relief
    if not needs_relief_helper(state):
        return None
    scale = relief_scale(state["content"])
    return None if relief.is_cached(scale) else scale


#: The layers a full-quality map is drawn in, bottom to top. Each is drawn on
#: its own transparent image, so changing one (labels, say) redraws only it.
#: The order follows the drawing order (zorder) of what they contain.
LAYERS = ("background", "features", "grid", "coast", "shapes", "cities", "frame")


def is_circular(state: Dict[str, Any]) -> bool:
    """A map drawn as the circle that fits its view: View › Shape › Circle
    (edge["shape"] "circle", any projection), or as before a polar
    stereographic map's content["circular"]. A wedge is never a circle."""
    content = state.get("content") or {}
    shape = edge_spec(content)["shape"]
    if shape == "circle":
        return True
    return shape == "view" and bool(content.get("circular")) \
        and state.get("projection") in CIRCULAR_PROJECTIONS


def circle_lines(ax: str = "ax") -> List[str]:
    """The statements that make the map's edge the circle inscribed in the
    view. Borrowed: Cartopy's "always circular stereo" example
    (https://scitools.org.uk/cartopy/docs/latest/gallery/lines_and_polygons/always_circular_stereo.html),
    with the circle in the map's own coordinates, so it stays round
    whatever the figure's shape."""
    return [
        "# A circular map: the circle inscribed in the view as the map's edge",
        "import numpy as np",
        "import matplotlib.path as mpath",
        f"_x0, _x1 = {ax}.get_xlim()",
        f"_y0, _y1 = {ax}.get_ylim()",
        "_t = np.linspace(0.0, 2.0 * np.pi, 361)",
        "_r = min(abs(_x1 - _x0), abs(_y1 - _y0)) / 2.0",
        "_circle = mpath.Path(np.column_stack([(_x0 + _x1) / 2.0 + _r * np.cos(_t),",
        "                                      (_y0 + _y1) / 2.0 + _r * np.sin(_t)]))",
        f"{ax}.set_boundary(_circle, transform={ax}.transData)",
    ]


def body_lines(state: Dict[str, Any], crs, ax: str = "ax",
               fast: int = 0, regrid: int = 2000,
               layers: Optional[Sequence[str]] = None) -> List[str]:
    """Statements that draw one view onto an existing GeoAxes named `ax`.

    Needs `ccrs`, `cfeature`, and when used `mticker` and `relief_image`, in
    scope. `fast` is the lightweight version drawn while the mouse is moving:
    1 keeps the land fill and coastlines, 2 keeps only the coastlines.
    `regrid` is how many pixels across a relief image is resampled to.
    `layers` keeps only the statements of those layers (the view is always
    set); by default everything is drawn, in the exported order.
    """
    return [line for layer, line in body_sections(state, crs, ax, fast, regrid)
            if layers is None or layer == "view" or layer in layers]


def body_sections(state: Dict[str, Any], crs, ax: str = "ax",
                  fast: int = 0, regrid: int = 2000) -> List[tuple]:
    """body_lines() as (layer, statement) pairs, in the exported order."""
    c = state["content"]
    style = resolve_style(c["style"])
    pal = PALETTES[style]
    lscale = "110m" if fast else line_scale(c)
    fscale = "110m" if fast else fill_scale(c)
    background = c["background"]
    if fast and background == "relief":
        background = "fill"
    out: List[tuple] = []

    def add(layer: str, *lines: str) -> None:
        out.extend((layer, line) for line in lines)

    # The view goes first: images are resampled for whatever is visible when
    # they are added, so zooming afterwards would only magnify a coarse one.
    zoom, ox, oy = state["zoom"], state["ox"], state["oy"]
    if pj.is_default_view(zoom, ox, oy):
        add("view", f"{ax}.set_global()")
    else:
        x0, x1, y0, y1 = pj.view_limits(crs, zoom, ox, oy)
        add("view", f"# Zoomed view, in the projection's own coordinates ({zoom:.2f}x)",
            f"{ax}.set_xlim({_coord(x0)}, {_coord(x1)})",
            f"{ax}.set_ylim({_coord(y0)}, {_coord(y1)})")
    if is_cut(state):
        add("view", *wedge_lines(state, ax))
    elif is_circular(state):
        add("view", *circle_lines(ax))

    ocean = fill_color(c, "ocean")
    land = fill_color(c, "land")
    rscale = "110m" if fast else relief_scale(c)
    if background == "none":
        add("background", f'{ax}.set_facecolor("{pal["paper"]}")')
    elif background == "relief" and rscale == "110m":
        add("background", f"{ax}.stock_img()")
    elif background == "relief":
        lon0, lon1, lat0, lat1 = lonlat_box(state, crs)
        central = 180 if lon1 > 180 else 0
        box = ", ".join(pj.fmt_num(round(v, 2)) for v in (lon0, lon1, lat0, lat1))
        pc = "ccrs.PlateCarree()" if not central else "ccrs.PlateCarree(central_longitude=180)"
        extra = f", central_longitude={central}" if central else ""
        add("background",
            f'{ax}.set_facecolor("{pal["ocean"]}")',
            f"# Natural Earth shaded relief ({RELIEF_NAMES[rscale]}), cropped to the visible area",
            f'img, img_extent = relief_image("{rscale}", ({box}){extra}, '
            f'max_pixels={crop_pixels(regrid)}{_detail_arg()})',
            f'{ax}.imshow(img, origin="upper", extent=img_extent, transform={pc}, '
            f'regrid_shape={int(regrid)}, interpolation="bilinear", zorder=0)')
    else:
        add("background", f'{ax}.set_facecolor("{ocean}")')
        if fast < 2 and land != NO_FILL:
            add("background", f'{ax}.add_feature(cfeature.LAND.with_scale("{fscale}"), '
                              f'facecolor="{land}", edgecolor="none", zorder=0)')

    if not fast:
        add("background", *_country_lines(c, style, fscale, ax))
        if c["lakes"]:
            color, width = line_style(c, "lakes")
            face = lake_face(c, background)
            add("features", f'{ax}.add_feature(cfeature.LAKES.with_scale("{lscale}"), '
                            f'facecolor="{face}", edgecolor="{color}", '
                            f'linewidth={pj.fmt_num(width)}, zorder=1)')
        if c["rivers"]:
            color, width = line_style(c, "rivers")
            add("features", f'{ax}.add_feature(cfeature.RIVERS.with_scale("{lscale}"), '
                            f'edgecolor="{color}", linewidth={pj.fmt_num(width)}, zorder=1)')
        if c["borders"]:
            color, width = line_style(c, "borders")
            add("features", f'{ax}.add_feature(cfeature.BORDERS.with_scale("{lscale}"), '
                            f'edgecolor="{color}", linewidth={pj.fmt_num(width)}, zorder=2)')
    if c.get("daynight") and fast < 2:
        add("features", *_night_lines(state, crs, ax, fast, regrid))
    if c["coastlines"]:
        color, width = line_style(c, "coastlines")
        add("coast", f'{ax}.coastlines(resolution="{lscale}", color="{color}", '
                     f'linewidth={pj.fmt_num(width)}, zorder=3)')

    if c["gridlines"]:
        labels = c["labels"] and not fast
        # Cartopy draws the labels round the edge only; the others (Inside,
        # On lines, By hand) are drawn here, and Cartopy's own left out (it
        # would put some on a wedge's or a round map's outline too).
        drawn = labels and label_spec(c)["place"] == "edges"
        spec = line_spec(c, "gridlines")
        color, width = line_style(c, "gridlines")
        # The style's own grid color is drawn translucent; a color you picked
        # is drawn exactly as the swatch shows it.
        alpha = GRID_ALPHA[style] if not spec.get("color") else 1
        grid = grid_spec(c)
        extra = ""
        if grid["top"]:
            # Over the data layers too (contour lines, vectors).
            extra += f", zorder={GRID_TOP_ZORDER}"
        if grid["max_lat"] < GRID_MAX_LAT_MAX:
            # Longitude lines stop short of the poles, where they crowd together.
            m = pj.fmt_num(grid["max_lat"])
            extra += f", ylim=(-{m}, {m})"
        add("grid", f'gl = {ax}.gridlines(draw_labels={drawn}, color="{color}", '
                    f'alpha={alpha}, linewidth={pj.fmt_num(width)}, '
                    f'linestyle="{spec["style"]}"{extra})')
        if grid["top"]:
            # The Gridliner is itself an artist: its own zorder sets when it draws.
            add("grid", f"gl.set_zorder({GRID_TOP_ZORDER})")
        if grid["mode"] == "manual":
            add("grid", f"gl.xlocator = mticker.FixedLocator([{format_values(grid['lons'])}])",
                f"gl.ylocator = mticker.FixedLocator([{format_values(grid['lats'])}])")
        if labels:
            ls = label_spec(c)
            text = {"color": ls["color"] or pal["label"], "size": ls["size"]}
            for key in ("weight", "style", "family"):
                if ls[key] != DEFAULT_CONTENT["label_style"][key]:
                    text[key] = ls[key]
            body = ", ".join(f'"{k}": {pj.fmt_num(v) if k == "size" else repr(v)}'
                             for k, v in text.items()).replace("'", '"')
            add("grid", f"gl.xlabel_style = {{{body}}}", f"gl.ylabel_style = {{{body}}}")
            # The gaps between the map and its labels (⚙ Gridlines, Labels):
            # Cartopy's Gridliner.xpadding (top/bottom) and .ypadding (left/right).
            add("grid", f"gl.xpadding = {pj.fmt_num(ls['pad_lon'])}",
                f"gl.ypadding = {pj.fmt_num(ls['pad_lat'])}")
            add("grid", *label_look_lines(state, ls["place"] in ("inside", "along")))
            if ls["place"] in ("edges", "hand"):
                # Round the edge: the look and numbers chosen in Label settings.
                add("grid", "gl.xlabel_style.update(lbl_kw)", "gl.ylabel_style.update(lbl_kw)")
                if ls["lon_format"] != "ew":
                    add("grid", "gl.xformatter = mticker.FuncFormatter(lambda v, pos: lbl_lon(v))")
                if ls["lat_format"] != "ns":
                    add("grid", "gl.yformatter = mticker.FuncFormatter(lambda v, pos: lbl_lat(v))")
            if ls["place"] == "inside":
                add("grid", *inside_label_lines(state, ax))
            elif ls["place"] == "along":
                add("grid", *along_label_lines(state, ax))
            elif ls["place"] == "hand":
                # (Placed one by one on the map: the Overlays tab's Grid labels.)
                add("grid", "gl.top_labels = gl.bottom_labels = False",
                    "gl.left_labels = gl.right_labels = False")
            else:
                for side, _label in LABEL_SIDES:
                    if not ls["sides"][side]:
                        add("grid", f"gl.{side}_labels = False")
                if not is_cut(state):
                    add("grid", *_edge_meridian_lines(crs, zoom, ox, ax))

    marked = marked_on(c)
    if marked:
        # Lines of interest, in their own style, gridlines on or not.
        add("grid", "# Marked latitude and longitude lines")
        for line in marked:
            add("grid", *marked_line_code(line, ax))
    if fast < 2:
        add("shapes", *shp.code_lines(visible_shapes(c), ax, bool(c.get("shapes_great_circle"))))
    if not fast:
        add("cities", *_city_lines(c, style, ax))
    e = edge_spec(c)
    if e["frame"] == NO_FRAME:
        add("frame", "# No frame round the map", f'{ax}.spines["geo"].set_visible(False)')
        return out
    add("frame", f'{ax}.spines["geo"].set_edgecolor("{e["outline_color"] or pal["outline"]}")')
    if e["outline_width"] != DEFAULT_CONTENT["edge"]["outline_width"]:
        add("frame", f'{ax}.spines["geo"].set_linewidth({pj.fmt_num(e["outline_width"])})')
    if edge_spec(c)["frame"] == "alternating" and fast < 2:
        add("frame", *frame_lines(state, ax))
    return out


#: Cylindrical maps drawn as a rectangle: the meridian opposite the central
#: one is both the left and the right edge.
EDGE_MERIDIAN_PROJECTIONS = ("PlateCarree", "Mercator", "Miller", "LambertCylindrical")


def _edge_meridian_lines(crs, zoom: float, ox: float, ax: str) -> List[str]:
    """Statements that label the longitudes of a rectangular cylindrical map
    themselves when its whole width is shown, so the meridian at the left
    and right edges (one line: 0° on a map centred on 180°) is labeled on
    both edges.

    Cartopy draws that meridian once, on whichever edge rounding puts it,
    and labels only that end. Here the gridlines keep Cartopy's ticks
    (fixed, so lines and labels agree), Cartopy's own longitude labels are
    switched off, and every longitude is labeled where its line meets the
    bottom (and top) of the map, the edge meridian at both ends: as Cartopy
    places a label (5 points out, Gridliner's xpadding), with Cartopy's
    LongitudeFormatter and the gridline labels' style. Whether the whole
    width shows is checked when drawing (the axes' limits against the
    projection's), so it holds for any view state."""
    if type(crs).__name__ not in EDGE_MERIDIAN_PROJECTIONS:
        return []
    return [
        "# Longitude labels drawn here when the map's whole width shows: Cartopy",
        "# labels the meridian at the left and right edges (one line) on one end only.",
        "from cartopy.mpl.ticker import LongitudeFormatter",
        f"lon_x0, lon_x1 = sorted({ax}.get_xlim())",
        f"lon_y0, lon_y1 = sorted({ax}.get_ylim())",
        f"full_x0, full_x1 = {ax}.projection.x_limits",
        f"full_y0, full_y1 = {ax}.projection.y_limits",
        "full_w = full_x1 - full_x0",
        "if lon_x0 <= full_x0 + 1e-3 * full_w and lon_x1 >= full_x1 - 1e-3 * full_w:",
        "    lon_ticks = sorted({round((float(v) + 180) % 360 - 180, 6)",
        "                        for v in gl.xlocator.tick_values(-180, 180)})",
        "    gl.xlocator = mticker.FixedLocator(lon_ticks)",
        "    # Where the map's bottom and top edges are (the axes' own, or the",
        "    # projection's when the map is smaller than the axes).",
        "    lon_sides = [(y, dy, va) for y, dy, va, on in (",
        "        (max(lon_y0, full_y0), -gl.xpadding, \"top\", gl.bottom_labels),",
        "        (min(lon_y1, full_y1), gl.xpadding, \"bottom\", gl.top_labels)) if on]",
        "    gl.bottom_labels = gl.top_labels = False",
        "    lon_text = lbl_lon if \"lbl_lon\" in globals() else LongitudeFormatter()",
        "    for lon in lon_ticks:",
        f"        x = {ax}.projection.transform_point(lon, 0.0, ccrs.PlateCarree())[0]",
        "        if not np.isfinite(x):",
        "            continue",
        "        f = (x - full_x0) / full_w",
        "        spots = [full_x0, full_x1] if (f < 1e-6 or f > 1 - 1e-6) else [x]",
        "        for sx in spots:",
        "            for y, dy, va in lon_sides:",
        f"                {ax}.annotate(lon_text(lon), (sx, y), xycoords=\"data\",",
        "                            xytext=(0, dy), textcoords=\"offset points\", ha=\"center\",",
        "                            va=va, annotation_clip=False, **gl.xlabel_style)",
    ]


#: Day and night "On top": over vectors (4.0) and coastlines (3), under the
#: cities (5) and the gridline labels.
NIGHT_TOP_ZORDER = 4.5

#: Where day and night is drawn among the data layers: (the button, under
#: "Draw over", and the shading's zorder): over none of the data layers,
#: over the shading, over the contour lines too, or over the arrows too. The data's own places (render/defaults.ZORDER_OVER_FILL):
#: filled and gridded 1.85, contour lines 2.6, coastlines 3, arrows 4.
NIGHT_LAYERS = {"under": ("None", 1.4), "shading": ("Shading", 1.9),
                "lines": ("Lines", 2.7), "arrows": ("Arrows", NIGHT_TOP_ZORDER)}


def _night_lines(state: Dict[str, Any], crs, ax: str, fast: int, regrid: int) -> List[str]:
    c = state["content"]
    spec = night_spec(c)
    when = night_time(c)
    lights = spec["lights"] and not fast
    if spec["shade"] <= 0 and not lights:
        return []
    L = [f"# Day and night on {when:%Y-%m-%d %H:%M} UTC"]
    L.append(f"when = datetime.datetime({when.year}, {when.month}, {when.day}, "
             f"{when.hour}, {when.minute}, tzinfo=datetime.timezone.utc)")
    # Under the data, above the shading (the default), above the contour lines
    # too, or above the arrows (NIGHT_LAYERS); the cities, labels and overlays
    # stay over it.
    z_shade = NIGHT_LAYERS[spec["layer"]][1]
    z_lights = round(z_shade + 0.01, 2)
    if spec["shade"] > 0:
        L.append(f'{ax}.add_feature(Nightshade(when, alpha={pj.fmt_num(spec["shade"])}, '
                 f'color="#000000"), edgecolor="none", zorder={pj.fmt_num(z_shade)})')
    if lights:
        lon0, lon1, lat0, lat1 = lonlat_box(state, crs)
        central = 180 if lon1 > 180 else 0
        box = ", ".join(pj.fmt_num(round(v, 2)) for v in (lon0, lon1, lat0, lat1))
        pc = "ccrs.PlateCarree()" if not central else "ccrs.PlateCarree(central_longitude=180)"
        extra = f", central_longitude={central}" if central else ""
        detail = night_detail(c)
        L.append("# NASA Earth at Night (Black Marble 2016), shown only where the sun has set")
        L.append(f'lights, lights_extent = night_lights_image("{detail}", when, ({box}){extra}, '
                 f'opacity={pj.fmt_num(spec["lights_opacity"])}, '
                 f'max_pixels={crop_pixels(regrid)}{_detail_arg("image_detail")})')
        L.append(f'{ax}.imshow(lights, origin="upper", extent=lights_extent, transform={pc}, '
                 f'regrid_shape={int(regrid)}, interpolation="bilinear", '
                 f'zorder={pj.fmt_num(z_lights)})')
    return L


def _comment(text: str) -> str:
    return " ".join(str(text).split()).replace("\\", "/")


def _country_lines(c: Dict[str, Any], style: str, scale: str, ax: str) -> List[str]:
    spec = country_spec(c)
    distinct = spec["mode"] == "distinct"
    if not distinct and not spec["colors"]:
        return []
    L = ["# Country fills (Natural Earth admin-0 countries)"]
    if distinct:
        colors = ", ".join(f'"{h}"' for h in ATLAS_COLORS[style])
        L.append(f"atlas_colors = [{colors}]  # chosen by the MAPCOLOR7 attribute")
    if spec["colors"]:
        L.append("country_colors = {")
        order = sorted(spec["colors"], key=lambda k: (spec["names"].get(k, k).lower(), k))
        for code in order:
            name = spec["names"].get(code)
            note = f"  # {_comment(name)}" if name else ""
            L.append(f'    "{code}": "{spec["colors"][code]}",{note}')
        L.append("}")
    else:
        L.append("country_colors = {}")
    L.append(f'countries = shpreader.Reader(shpreader.natural_earth("{scale}", '
             f'"cultural", "admin_0_countries"))')
    L.append("country_fills = {}")
    L.append("for country in countries.records():")
    L.append("    info = {k.lower(): v for k, v in country.attributes.items()}")
    L.append('    color = country_colors.get(info.get("adm0_a3"))')
    L.append("    if color is None:")
    if distinct:
        L.append('        color = atlas_colors[(int(info.get("mapcolor7") or 1) - 1) % 7]')
    else:
        L.append("        continue")
    L.append("    country_fills.setdefault(color, []).append(country.geometry)")
    L.append("for color, shapes in country_fills.items():")
    L.append(f"    {ax}.add_geometries(shapes, ccrs.PlateCarree(), facecolor=color, "
             f'edgecolor="none", zorder=0.5)')
    return L


def _city_lines(c: Dict[str, Any], style: str, ax: str) -> List[str]:
    capitals, big, names = bool(c["capitals"]), bool(c["cities"]), named_cities(c)
    if not (capitals or big or names):
        return []
    cs = city_spec(c)
    colors = city_colors(c)
    pop = cs["min_pop"]
    what = ", ".join((["national capitals"] if capitals else []) +
                     ([f"places with at least {pop:,} people"] if big else []) +
                     (["places named below"] if names else []))
    L = [f"# Cities (Natural Earth populated places): {what}"]
    L.append(f'places = shpreader.Reader(shpreader.natural_earth("{city_scale(c)}", '
             f'"cultural", "populated_places"))')
    if names:
        from esdtools.maps import naturalearth
        # (repr: a name from a file is always a quoted string, never code)
        folded = ", ".join(repr(naturalearth.fold(n)) for n in names)
        L.append(f"city_names = {{{folded}}}  # compared without case or accents")
        L.append("")
        L.append("def fold(text):")
        L.append('    text = unicodedata.normalize("NFKD", str(text or ""))')
        L.append('    return " ".join(text.encode("ascii", "ignore").decode().casefold().split())')
        L.append("")
    L.append("chosen = []  # (place, population)")
    if names:
        L.append("# A name several places share (Sydney: Australia and Nova Scotia) "
                 "means the most populous of them")
        L.append("best_named = {}")
    L.append("for place in places.records():")
    L.append("    info = {k.lower(): v for k, v in place.attributes.items()}")
    L.append('    pop = float(info.get("pop_max") or 0)')
    if capitals:
        L.append('    capital = str(info.get("featurecla") or "").startswith("Admin-0 capital")')
    test = " or ".join((["capital"] if capitals else []) + ([f"pop >= {pop}"] if big else []))
    if test:
        L.append(f"    if {test}:")
        L.append("        chosen.append((place, pop))")
    if names:
        L.append('    name = str(info.get("name") or "")')
        L.append('    known = {fold(name), fold(name.split(",")[0]), '
                 'fold(info.get("nameascii")), fold(info.get("name_en"))}')
        L.append("    for key in known & city_names:")
        L.append("        if key not in best_named or pop > best_named[key][1]:")
        L.append("            best_named[key] = (place, pop)")
        L.append("# a listed name that is also a capital or a large city is already in")
        L.append("listed = {id(place) for place, _pop in chosen}")
        L.append("for key in sorted(best_named):")
        L.append("    place, pop = best_named[key]")
        L.append("    if id(place) not in listed:")
        L.append("        listed.add(id(place))")
        L.append("        chosen.append((place, pop))")
    L.append("city_lon = [place.geometry.x for place, _pop in chosen]")
    L.append("city_lat = [place.geometry.y for place, _pop in chosen]")
    L.append("city_pop = [pop for _place, pop in chosen]")
    L.append('city_name = [str({k.lower(): v for k, v in place.attributes.items()}'
             '.get("name") or "") for place, _pop in chosen]')
    L.append(f"city_xyz = {ax}.projection.transform_points("
             f"ccrs.PlateCarree(), np.array(city_lon, dtype=float), "
             f"np.array(city_lat, dtype=float))")
    L.append("# Keep the places this projection can show, largest first so that "
             "small markers stay on top")
    L.append("shown = np.flatnonzero(np.isfinite(city_xyz[:, 0]) & np.isfinite(city_xyz[:, 1]))")
    L.append("shown = shown[np.argsort(-np.array(city_pop, dtype=float)[shown], kind=\"stable\")]")
    L.append("city_x, city_y = city_xyz[shown, 0], city_xyz[shown, 1]")
    size = pj.fmt_num(cs["size"])
    if cs["scale"]:
        L.append(f"city_size = {size} * np.clip(np.sqrt(np.array(city_pop, dtype=float)[shown] "
                 f"/ 1e6), 0.5, 4)  # grows with population")
        area = "city_size ** 2"
    else:
        area = pj.fmt_num(round(cs["size"] ** 2, 2))
    edge = colors["edge"]
    L.append(f'{ax}.scatter(city_x, city_y, s={area}, marker="{cs["marker"]}", '
             f'color="{colors["color"]}", edgecolors="{edge}", '
             f'linewidths={pj.fmt_num(cs["edge_width"])}, alpha={pj.fmt_num(cs["alpha"])}, '
             f'zorder=5)')
    if cs["labels"]:
        L.append("for x, y, i in zip(city_x, city_y, shown):")
        extra = ""
        bg, alpha = colors["label_bg"], pj.fmt_num(cs["label_bg_alpha"])
        if cs["label_bg"] == "box":
            extra = (f', bbox=dict(boxstyle="round,pad=0.25", facecolor="{bg}", '
                     f'edgecolor="none", alpha={alpha})')
        elif cs["label_bg"] == "halo":
            width = pj.fmt_num(round(max(2.0, cs["label_size"] * 0.4), 1))
            extra = (f", path_effects=[patheffects.withStroke(linewidth={width}, "
                     f'foreground="{bg}", alpha={alpha})]')
        L.append(f'    {ax}.annotate(city_name[i], (x, y), xytext=(4, 3), '
                 f'textcoords="offset points", fontsize={pj.fmt_num(cs["label_size"])}, '
                 f'color="{colors["label"]}", zorder=6{extra})')
    return L


RELIEF_NAMES = {"50m": "1:50m NE1_50M_SR_W", "10m": "1:10m NE1_LR_LC_SR_W"}


def _coord(v: float) -> str:
    """Projected coordinates are metres, or degrees for lat/lon projections."""
    if abs(v) >= 1000:
        return f"{v:.0f}"
    return f"{v:.4f}".rstrip("0").rstrip(".") or "0"


def exec_namespace(state: Dict[str, Any]) -> Dict[str, Any]:
    """The globals `body_lines` code expects, for running it in-process."""
    import cartopy.crs as ccrs
    import cartopy.feature as cfeature
    import matplotlib.ticker as mticker
    import numpy as np
    import datetime
    import unicodedata
    import matplotlib.patheffects as patheffects
    from cartopy.feature.nightshade import Nightshade
    from shapely.geometry import LineString
    from esdtools.maps import naturalearth
    from esdtools.maps import nightlights
    from esdtools.maps import relief
    # `shpreader` is Cartopy's, behind a cache: the window redraws often, and
    # reusing the same shapes also lets Cartopy reuse their projected outlines.
    return {"ccrs": ccrs, "cfeature": cfeature, "mticker": mticker, "np": np,
            "datetime": datetime, "Nightshade": Nightshade, "unicodedata": unicodedata,
            "patheffects": patheffects, "shape_geometry": shp.shape_geometry,
            "draw_shape": shp.draw_shape, "LineString": LineString,
            "shpreader": naturalearth.shpreader, "relief_image": relief.relief_image,
            "night_lights_image": nightlights.night_lights_image}


def figure_size(crs, labels: bool, width: float = 10.0) -> tuple:
    h = pj.clamp(width * pj.aspect(crs), 3.0, 12.0)
    if labels:
        h += 0.5
    return round(width, 1), round(h, 1)


# ---------------------------------------------------------------------------
# Whole scripts
# ---------------------------------------------------------------------------
def slug(text: str, fallback: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = re.sub(r"[^0-9a-zA-Z]+", "_", text).strip("_").lower()
    if not s:
        s = fallback
    if s[0].isdigit():
        s = "view_" + s
    return s


def _unique_slugs(states: Sequence[Dict[str, Any]]) -> List[str]:
    seen: Dict[str, int] = {}
    out = []
    for i, st in enumerate(states, 1):
        base = slug(st.get("name") or pj.spec_for(st["projection"]).label, f"view_{i}")
        n = seen.get(base, 0) + 1
        seen[base] = n
        out.append(base if n == 1 else f"{base}_{n}")
    return out


def _title(state: Dict[str, Any]) -> str:
    return state.get("name") or pj.summary(state["projection"], state["params"], state["zoom"])


def script(states: Sequence[Dict[str, Any]], layout: str = "separate",
           save_png: bool = False, when: Optional[_dt.datetime] = None) -> str:
    """A complete, runnable script for one or more views.

    layout: "separate" gives each view its own figure; "grid" puts them all
    on one figure.
    """
    if not states:
        raise ValueError("nothing to export")
    states = [normalize(s) for s in states]
    crss = [pj.build(s["projection"], s["params"]) for s in states]
    names = _unique_slugs(states)
    when = when or _dt.datetime.now()
    single = len(states) == 1
    ticker = any(needs_ticker(s) for s in states)
    shapes = any(needs_shapes(s) for s in states)
    cities = any(any_cities(s["content"]) for s in states)
    named = any(named_cities(s["content"]) for s in states)
    halo = any(any_cities(s["content"]) and city_spec(s["content"])["labels"]
               and city_spec(s["content"])["label_bg"] == "halo" for s in states)
    shapes_used = any(visible_shapes(s["content"]) for s in states)
    night = [s for s in states if s["content"]["daynight"]
             and (night_spec(s["content"])["shade"] > 0 or needs_night_lights(s))]
    shade = any(night_spec(s["content"])["shade"] > 0 for s in night)

    out: List[str] = []
    w = out.append
    w("#!/usr/bin/env python3")
    w('"""')
    title = _title(states[0]) if single else f"{len(states)} map views"
    w(f"{title}")
    w("")
    w(f"Exported from Projection Studio on {when:%Y-%m-%d %H:%M}.")
    w("Requires cartopy and matplotlib. The first run downloads Natural Earth")
    w("data, which needs an internet connection.")
    if any(st["content"]["style"] == "auto" for st in states):
        w(f"Map style: auto, exported as {_auto_style} to match the system appearance.")
    w('"""')
    if night or named:
        if night:
            w("import datetime")
        if named:
            w("import unicodedata")
        w("")
    if cities:
        w("import numpy as np")
    w("import matplotlib.pyplot as plt")
    if halo:
        w("import matplotlib.patheffects as patheffects")
    if ticker:
        w("import matplotlib.ticker as mticker")
    w("import cartopy.crs as ccrs")
    w("import cartopy.feature as cfeature")
    if any(marked_on(st["content"]) for st in states):
        w("from shapely.geometry import LineString")
    if shapes:
        w("import cartopy.io.shapereader as shpreader")
    if shade:
        w("from cartopy.feature.nightshade import Nightshade")
    w("")
    if any(needs_crop_helper(st) for st in states):
        from esdtools.maps import relief
        w("")
        w("# --- Whole-world images, cropped to the visible area ---")
        out.extend(relief.CROP_SOURCE.strip("\n").splitlines())
        w("")
    if any(needs_relief_helper(st) for st in states):
        from esdtools.maps import relief
        w("")
        w("# --- Shaded relief (Natural Earth raster; downloaded once, then cached) ---")
        out.extend(relief.RELIEF_SOURCE.strip("\n").splitlines())
        w("")
    if shapes_used:
        w("")
        w("# --- Shapes: outlines in longitude/latitude, projected with the map ---")
        out.extend(shp.HELPER_SOURCE.strip("\n").splitlines())
        w("")
    if any(needs_night_lights(st) for st in states):
        from esdtools.maps import nightlights
        w("")
        w("# --- Night lights (NASA Black Marble 2016; downloaded once, then cached) ---")
        out.extend(nightlights.HELPER_SOURCE.strip("\n").splitlines())
        w("")

    for st, crs, name in zip(states, crss, names, strict=True):
        w("")
        w(f"# {pj.summary(st['projection'], st['params'], st['zoom'])}")
        w(f"{name.upper()}_PROJ = {pj.projection_expr(st['projection'], st['params'])}")
        w("")
        w("")
        w(f"def draw_{name}(ax):")
        doc = _title(st).replace("\\", "/").replace('"', "'")
        w(f'    """Draw the map for: {doc}"""')
        for line in body_lines(st, crs, "ax"):
            w(("    " + line).rstrip())
        w("")

    w("")
    w("def main():")
    fig_color = palette(states[0]["content"])["figure"]
    if single or layout == "separate":
        for i, (st, crs, name) in enumerate(zip(states, crss, names, strict=True), 1):
            suffix = "" if single else str(i)
            labels = st["content"]["gridlines"] and st["content"]["labels"]
            fw, fh = figure_size(crs, labels)
            color = palette(st["content"])["figure"]
            w(f"    fig{suffix} = plt.figure(figsize=({fmt(fw)}, {fmt(fh)}), "
              f'facecolor="{color}")')
            w(f"    ax{suffix} = fig{suffix}.add_subplot(1, 1, 1, "
              f"projection={name.upper()}_PROJ)")
            w(f"    draw_{name}(ax{suffix})")
            if not single:
                tc = palette(st["content"])["label"]
                w(f'    ax{suffix}.set_title({_title(st)!r}, color="{tc}")')
            if save_png:
                w(f'    fig{suffix}.savefig("{name}.png", dpi=200, '
                  f'bbox_inches="tight", facecolor=fig{suffix}.get_facecolor())')
            if not single:
                w("")
    else:
        n = len(states)
        ncols = 2 if n <= 4 else 3
        nrows = math.ceil(n / ncols)
        w(f"    fig = plt.figure(figsize=({6 * ncols}, {round(4.2 * nrows, 1)}), "
          f'facecolor="{fig_color}")')
        for i, (st, name) in enumerate(zip(states, names, strict=True), 1):
            tc = palette(st["content"])["label"]
            w(f"    ax = fig.add_subplot({nrows}, {ncols}, {i}, "
              f"projection={name.upper()}_PROJ)")
            w(f"    draw_{name}(ax)")
            w(f'    ax.set_title({_title(st)!r}, color="{tc}", fontsize=10)')
        if save_png:
            w('    fig.savefig("map_views.png", dpi=200, bbox_inches="tight", '
              'facecolor=fig.get_facecolor())')
        w("")
    w("    plt.show()")
    w("")
    w("")
    w('if __name__ == "__main__":')
    w("    main()")
    w("")
    return "\n".join(out)


def fmt(v: float) -> str:
    return pj.fmt_num(v)
