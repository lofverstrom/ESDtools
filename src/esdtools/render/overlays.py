"""
overlays.py

What the Plot page's Overlays tab puts on the map: markers, text, arrows,
lines, polygons, rectangles, ovals and circles. No Qt in here.

Every item is a plain dict, kept in the figure options ("annotations"), so
it is saved in .pstudio files, undone and redone, and written into exported
scripts like everything else on the page:

    {"kind": "marker", "name": "Marker 1", "visible": True,
     "points": [[lon, lat], ...], "size": [...], <style keys>}

The shapes (line, polygon, rect, ellipse, circle) use Projection Studio's
own shape format and style keys (edge, width, style, fill, fill_alpha), and
its outline helper (shapes.shape_outline / shape_geometry / draw_shape): they
bend with the projection, cross the date line and close over the poles exactly
as Projection Studio's do (filled over a pole, with no edge line out to it), and a map sent to Projection Studio can carry them
there and back. Lines, polygons and arrows each choose straight edges (in
longitude/latitude) or great circles.

Also here, so the canvas can stay a thin layer of mouse handling: the
handles an item shows for dragging (`handles`), what dragging one does
(`drag`), and adding or removing a corner.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
from esdtools.core.geo import EARTH_KM, haversine_km  # noqa: F401  (ov.haversine_km)
from esdtools.core.text_breaks import breaks

KINDS = ("marker", "text", "arrow", "line", "polygon", "rect", "ellipse", "circle")
#: Drawn with Projection Studio's shape helper.
SHAPE_KINDS = ("line", "polygon", "rect", "ellipse", "circle")
#: Items whose edges can be straight or great circles.
PATH_KINDS = ("arrow", "line", "polygon")
#: Items made of a list of points, and how many they need at least.
NODE_KINDS = {"line": 2, "polygon": 3}
KIND_NAMES = {"marker": "Marker", "text": "Text", "arrow": "Arrow", "line": "Line",
              "polygon": "Polygon", "rect": "Rectangle", "ellipse": "Oval",
              "circle": "Circle", "gridlabel": "Grid label"}
KIND_GLYPHS = {"marker": "●", "text": "T", "arrow": "➔", "line": "╱",
               "polygon": "⬠", "rect": "▭", "ellipse": "◯",
               "circle": "◎", "gridlabel": "°"}
#: A gridline label is a text item (kind "text") whose "grid" says which
#: gridline it labels: "lat" (a parallel) or "lon" (a meridian). Its text is
#: that line's value ("60°N", "120°W"), and it keeps to the line: its point
#: snaps to the nearest multiple of "grid_step" degrees (0: no snapping)
#: whenever it is placed or dragged (normalize).
GRID_AXES = ("lat", "lon")
#: Older spellings (the first Overlays tab) and Projection Studio's.
_ALIASES = {"rectangle": "rect", "oval": "ellipse"}

#: (glyph, matplotlib marker, name)
MARKERS = (("●", "o", "Circle"), ("■", "s", "Square"),
           ("▲", "^", "Triangle"), ("▼", "v", "Triangle down"),
           ("◆", "D", "Diamond"), ("★", "*", "Star"),
           ("✚", "P", "Plus"), ("✖", "X", "Cross"))
MARKER_CODES = tuple(m[1] for m in MARKERS)
LABEL_SIDES = (("Right", "right"), ("Left", "left"), ("Above", "above"),
               ("Below", "below"))
TEXT_BOXES = (("None", "none"), ("Halo", "halo"), ("Box", "box"))
ALIGNS = (("Left", "left"), ("Center", "center"), ("Right", "right"))
PATTERNS = (("Solid", "-"), ("Dashed", "--"), ("Dotted", ":"), ("Dash-dot", "-."))
PATTERN_CODES = tuple(p[1] for p in PATTERNS)

MAX_ITEMS = 200
MAX_NODES = 500
RADIUS_KM = (1.0, 10000.0)
#: Overlays sit above every data layer, the first in the list lowest.
ZBASE = 10.0

#: How a new item of each kind looks (until one of its kind exists: then a
#: new one copies the look of the last one).
DEFAULTS: Dict[str, Dict[str, Any]] = {
    "marker": {"marker": "o", "msize": 9.0, "color": "#E4572E", "edge": "#FFFFFF",
               "width": 1.0, "label": "", "label_size": 10.0, "label_color": "#1B2638",
               "label_side": "right",
               # A box behind the label (render/label_box.text_box): fill and edge
               # ("none": none), edge width and padding (pt).
               "label_box": False, "label_box_color": "#FFFFFF", "label_box_edge": "#444444",
               "label_box_edge_width": 0.8, "label_box_pad": 3.0},
    "text": {"text": "Label", "fontsize": 12.0, "color": "#1B2638", "bold": False,
             "italic": False, "align": "center", "rotation": 0.0, "box": "halo",
             "box_color": "#FFFFFF", "box_edge": "none", "box_alpha": 0.85,
             # The halo's width (points), and the box's edge's.
             "box_width": 3.0, "box_edge_width": 1.0,
             # A gridline label (GRID_AXES): its line, the gridlines' spacing,
             # how it keeps to them ("line": on its line; "corner": where two
             # gridlines cross; "none": anywhere) and how a longitude reads
             # ("ew": 120°W; "360": 240°) and a latitude ("ns": 30°S;
             # "signed": -30°).
             "grid": "", "grid_step": 10.0, "grid_snap": "line", "grid_lon_format": "ew",
             "grid_lat_format": "ns",
             # Free: kept where it is put, saying whatever is typed (65°W at
             # 70°W, say): no snapping, no value worked out.
             "grid_free": False},
    "arrow": {"color": "#1B2638", "width": 2.0, "style": "-", "head": 12.0,
              "great_circle": False},
    "line": {"edge": "#E4572E", "width": 2.0, "style": "-", "fill": "none",
             "fill_alpha": 0.2, "great_circle": False},
    "polygon": {"edge": "#E4572E", "width": 1.5, "style": "-", "fill": "#E4572E",
                "fill_alpha": 0.2, "great_circle": False},
    "rect": {"edge": "#E4572E", "width": 1.5, "style": "-", "fill": "#E4572E",
             "fill_alpha": 0.2},
    "ellipse": {"edge": "#E4572E", "width": 1.5, "style": "-", "fill": "#E4572E",
                "fill_alpha": 0.2},
    "circle": {"edge": "#E4572E", "width": 1.5, "style": "-", "fill": "#E4572E",
               "fill_alpha": 0.2},
}
#: Numbers each style key is held to.
_RANGES = {"msize": (1.0, 60.0), "width": (0.0, 12.0), "label_size": (4.0, 72.0),
           "fontsize": (4.0, 96.0), "rotation": (-180.0, 180.0), "head": (2.0, 60.0),
           "fill_alpha": (0.0, 1.0), "label_box_edge_width": (0.0, 10.0),
           "label_box_pad": (0.0, 40.0), "grid_step": (0.0, 90.0), "box_alpha": (0.0, 1.0),
           "box_width": (0.5, 20.0), "box_edge_width": (0.0, 10.0)}


# ---------------------------------------------------------------------------
# Projection Studio's shape module (on sys.path once map_bridge.load() ran)
# ---------------------------------------------------------------------------
def shapes_module():
    from esdtools.core import map_bridge as mb
    mb.load()
    from esdtools.maps import shapes
    return shapes


# ---------------------------------------------------------------------------
# Small numeric helpers
# ---------------------------------------------------------------------------
def _num(v) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _hex(v, allow_none: bool = False) -> Optional[str]:
    if allow_none and v in ("none", None):
        return "none"
    if isinstance(v, str) and len(v) == 7 and v.startswith("#"):
        try:
            int(v[1:], 16)
        except ValueError:
            return None
        return v.upper()
    return None


def unwrap(lon: float, ref: float) -> float:
    """`lon` moved by whole turns to within 180 degrees of `ref`."""
    return ref + ((lon - ref + 180.0) % 360.0 - 180.0)


def wrap(lon: float) -> float:
    """A longitude on -180..180."""
    return (lon + 180.0) % 360.0 - 180.0


def destination(lon: float, lat: float, bearing_deg: float, dist_km: float) -> Tuple[float, float]:
    """The point `dist_km` from (lon, lat) along `bearing_deg` (clockwise from north)."""
    d = dist_km / EARTH_KM
    b = math.radians(bearing_deg)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    return unwrap(math.degrees(l2), lon), math.degrees(p2)


# ---------------------------------------------------------------------------
# The item list
# ---------------------------------------------------------------------------
def _pairs(raw) -> List[List[float]]:
    out = []
    for p in (raw if isinstance(raw, (list, tuple)) else [])[:MAX_NODES]:
        if isinstance(p, (list, tuple)) and len(p) == 2:
            lon, lat = _num(p[0]), _num(p[1])
            if lon is not None and lat is not None:
                out.append([lon, _clamp(lat, -90.0, 90.0)])
    return out


def _style(kind: str, given: Dict[str, Any]) -> Dict[str, Any]:
    """The kind's style keys from `given`, each checked, defaults for the rest."""
    out = copy.deepcopy(DEFAULTS[kind])
    for key, default in DEFAULTS[kind].items():
        if key not in given:
            continue
        v = given[key]
        if isinstance(default, bool):
            if isinstance(v, bool):
                out[key] = v
        elif isinstance(default, float):
            f = _num(v)
            if f is not None:
                lo, hi = _RANGES.get(key, (-1e9, 1e9))
                out[key] = round(_clamp(f, lo, hi), 3)
        elif key in ("color", "label_color", "box_color"):
            c = _hex(v)
            if c:
                out[key] = c
        elif key in ("edge", "fill", "label_box_color", "label_box_edge"):
            c = _hex(v, allow_none=True)
            if c:
                out[key] = c
        elif key == "marker":
            if v in MARKER_CODES:
                out[key] = v
        elif key == "style":
            if v in PATTERN_CODES:
                out[key] = v
        elif key == "label_side":
            if v in dict(LABEL_SIDES).values():
                out[key] = v
        elif key == "align":
            if v in dict(ALIGNS).values():
                out[key] = v
        elif key == "box":
            if v in dict(TEXT_BOXES).values():
                out[key] = v
        elif key in ("label", "text"):
            if isinstance(v, str):
                out[key] = v[:500]
        elif key == "grid":
            if v in ("",) + GRID_AXES:
                out[key] = v
        elif key == "grid_snap":
            if v in GRID_SNAPS:
                out[key] = v
        elif key == "grid_lon_format":
            if v in ("ew", "360"):
                out[key] = v
        elif key == "grid_lat_format":
            if v in ("ns", "signed"):
                out[key] = v
        elif key == "box_edge":
            c = _hex(v, allow_none=True)
            if c:
                out[key] = c
    return out


#: How a gridline label keeps to the gridlines.
GRID_SNAPS = ("line", "corner", "none")


def degrees_text(value: float, axis: str, form: str = "") -> str:
    """60°N, 30°S, 0° (a latitude); 120°E, 60°W, 0°, 180° (a longitude).
    `form` "360": a longitude from 0° to 360° (240°); "signed": a latitude
    as a number (-30°)."""
    v = round(float(value), 4) + 0.0
    if axis == "lon" and form == "360":
        return f"{v % 360.0:g}°"
    if axis == "lat" and form == "signed":
        return f"{v:g}°"
    if axis == "lon":
        v = (v + 180.0) % 360.0 - 180.0 if abs(v) != 180.0 else 180.0
    words = f"{abs(v):g}°"
    if v == 0 or (axis == "lon" and abs(v) == 180.0):
        return words
    return words + ("N" if v > 0 else "S") if axis == "lat" else words + ("E" if v > 0 else "W")


def snap_grid_label(item: Dict[str, Any]) -> Dict[str, Any]:
    """A gridline label kept to its line (see GRID_AXES): its point snapped,
    its text the line's value. Other items as they are."""
    axis = item.get("grid")
    if item.get("kind") != "text" or axis not in GRID_AXES or not item.get("points"):
        return item
    lon, lat = item["points"][0]
    if item.get("grid_free"):
        item["points"] = [[round(lon, 5), round(lat, 5)]]
        return item                            # (where it was put, what was typed)
    step = float(item.get("grid_step") or 0.0)
    snap = item.get("grid_snap", "line")
    if step > 0 and snap != "none":
        if axis == "lat" or snap == "corner":
            lat = _clamp(round(lat / step) * step, -90.0, 90.0)
        if axis == "lon" or snap == "corner":
            lon = wrap(round(lon / step) * step)
    value = lat if axis == "lat" else lon
    item["points"] = [[round(lon, 5), round(lat, 5)]]
    form = item.get("grid_lon_format" if axis == "lon" else "grid_lat_format", "")
    item["text"] = degrees_text(value, axis, form)
    return item


_DEGREES = re.compile(r"^\s*([-+]?\d+(?:\.\d*)?|[-+]?\.\d+)\s*(?:°|deg|º)?\s*([NSEWnsew]?)\s*$")


def parse_degrees(text: str, axis: str = ""):
    """(axis, value, form) from words typed for a gridline label: "60°N",
    "60 N", "30S" (a latitude), "120°W", "45E" (a longitude), "240°" (a
    longitude, 0-360°, when `axis` is "lon" or the number is past 90),
    "-30°" (`axis`'s, signed). None when it isn't one of those."""
    m = _DEGREES.match(str(text or ""))
    if not m:
        return None
    v = float(m.group(1))
    hemi = m.group(2).upper()
    if hemi in ("N", "S"):
        if v < 0 or v > 90:
            return None
        return "lat", (v if hemi == "N" else -v), "ns"
    if hemi in ("E", "W"):
        if v < 0 or v > 180:
            return None
        return "lon", (v if hemi == "E" else -v), "ew"
    if abs(v) > 90 or axis not in GRID_AXES:
        axis = "lon" if abs(v) > 90 else ""
    if axis == "lat":
        return ("lat", v, "signed") if -90 <= v <= 90 else None
    if axis == "lon":
        return "lon", v, "360" if v >= 0 else "ew"
    return None


def set_grid_value(item: Dict[str, Any], text: str) -> Optional[Dict[str, Any]]:
    """The gridline label `item` moved to the line typed (parse_degrees): a
    latitude keeps its longitude, a longitude its latitude; it then says
    the new value. None when the words aren't a latitude or longitude.
    A free label (grid_free) just says the words, wherever it is."""
    if item.get("grid_free"):
        words = str(text or "").strip()
        if not words:
            return None
        return dict(item, text=words[:500])
    got = parse_degrees(text, item.get("grid", ""))
    if got is None:
        return None
    axis, value, form = got
    out = dict(item)
    lon, lat = (out.get("points") or [[0.0, 0.0]])[0]
    if axis == "lat":
        lat = value
        out["grid_lat_format"] = form
    else:
        lon = wrap(value)
        out["grid_lon_format"] = form
    out["grid"] = axis
    out["points"] = [[lon, lat]]
    # (Snapping would pull it back to a gridline: kept where it was typed.)
    snap = out.get("grid_snap", "line")
    step = float(out.get("grid_step") or 0.0)
    if step > 0 and abs(value / step - round(value / step)) > 1e-6:
        out["grid_snap"] = "none"
    elif snap == "none":
        out["grid_snap"] = "line"
    return snap_grid_label(out)


def set_grid_point(item: Dict[str, Any], lon: float, lat: float) -> Dict[str, Any]:
    """The gridline label `item` put at (lon, lat), typed in the Map tab's
    list: kept exactly there (off the gridlines, it no longer snaps to
    them), saying the value of its line there."""
    out = dict(item)
    lon, lat = wrap(float(lon)), _clamp(float(lat), -90.0, 90.0)
    out["points"] = [[lon, lat]]
    step = float(out.get("grid_step") or 0.0)
    value = lat if out.get("grid") == "lat" else lon
    snap = out.get("grid_snap", "line")
    on_line = step > 0 and abs(value / step - round(value / step)) < 1e-6
    other = lon if out.get("grid") == "lat" else lat
    on_corner = on_line and abs(other / step - round(other / step)) < 1e-6
    if (snap == "line" and not on_line) or (snap == "corner" and not on_corner):
        out["grid_snap"] = "none"
    return snap_grid_label(out)


def set_grid_free(item: Dict[str, Any], on: bool) -> Dict[str, Any]:
    """Free (kept where it is, its words as typed) or not: back on its line,
    saying its value."""
    out = dict(item, grid_free=bool(on))
    if not on and out.get("grid_snap") == "line":
        out["grid_snap"] = "none"              # (kept where it is, on its own line's value)
    return snap_grid_label(out)


def set_grid_axis(item: Dict[str, Any], axis: str) -> Dict[str, Any]:
    """A latitude label or a longitude label (the line it is for)."""
    if axis not in GRID_AXES:
        return item
    out = dict(item, grid=axis)
    return snap_grid_label(out)


def nearest_grid_label(items, lon: float, lat: float) -> int:
    """The index of the gridline label nearest (lon, lat) among `items`, or -1."""
    best, best_d = -1, None
    coslat = math.cos(math.radians(float(lat)))
    for i, it in enumerate(items):
        if it.get("kind") != "text" or not it.get("grid") or not it.get("points"):
            continue
        plon, plat = it["points"][0]
        dlon = (plon - float(lon) + 180.0) % 360.0 - 180.0
        d = (dlon * coslat) ** 2 + (plat - float(lat)) ** 2
        if best_d is None or d < best_d:
            best, best_d = i, d
    return best


def grid_label(lon: float, lat: float, existing=(), step: float = 10.0,
               look: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """A new gridline label where the map was clicked: for the parallel or
    the meridian nearest to the click (whichever is closer on the ground;
    `look` "grid": "lat" or "lon" says which instead), snapped onto it.
    `look`: the Grid labels window's settings for new ones (snap, formats,
    color, size, what is behind it ...)."""
    look = dict(look or {})
    step = float(look.pop("grid_step", step) or step or 10.0)
    axis = look.pop("grid", "")
    if axis not in GRID_AXES:
        dlat = abs(lat - round(lat / step) * step) if step > 0 else 0.0
        dlon = abs(lon - round(lon / step) * step) * math.cos(math.radians(lat)) \
            if step > 0 else 1.0
        axis = "lat" if dlat <= dlon else "lon"
    item = new_item("text", [(lon, lat)], (), existing)
    if item is None:
        return None
    item.update({k: v for k, v in look.items() if k in DEFAULTS["text"]})
    item.update(grid=axis, grid_step=step)
    item = normalize(item) or item
    n = 1 + sum(1 for s in existing if s.get("kind") == "text" and s.get("grid"))
    item["name"] = f"Grid label {n}"
    return snap_grid_label(item)


def normalize(given: Any, index: int = 1) -> Optional[Dict[str, Any]]:
    """A clean copy of one item, or None if it can't be drawn."""
    if not isinstance(given, dict):
        return None
    kind = _ALIASES.get(given.get("kind"), given.get("kind"))
    if kind not in KINDS:
        return None
    g = dict(given)
    if isinstance(g.get("style"), dict):          # the first Overlays tab's layout
        old = g.pop("style")
        g.update({k: v for k, v in old.items() if k not in g})
        if "edge_color" in old:
            g.setdefault("edge", old["edge_color"])
        if "edge_width" in old:
            g.setdefault("width", old["edge_width"])
        if "fill_color" in old or old.get("fill") is False:
            g["fill"] = old.get("fill_color", "none") if old.get("fill", True) else "none"
        if "size" in old and kind == "marker":
            g.setdefault("msize", old["size"])
        if kind == "circle" and "radius_km" in old:
            g["size"] = [old["radius_km"]]
        if kind in ("line", "arrow") and "width" in old:
            g.setdefault("edge", old.get("color"))
    if g.get("path_mode") == "great_circle":
        g.setdefault("great_circle", True)
    pts = _pairs(g.get("points"))
    name = g.get("name")
    name = (" ".join(name.split())[:40] if isinstance(name, str) and name.strip()
            else f"{KIND_NAMES[kind]} {index}")
    visible = g.get("visible") if isinstance(g.get("visible"), bool) else True

    if kind in SHAPE_KINDS:
        shp = shapes_module()
        ps = copy.deepcopy(DEFAULTS[kind])
        ps.update(g)
        ps.update(kind=kind, points=pts, name=name, visible=visible)
        if kind == "rect" and len(pts) == 2:
            # Projection Studio sorts the corners itself; keep the east edge
            # east of the west one (a rectangle across the date line).
            lon0, lon1 = pts[0][0], pts[1][0]
            if lon1 < lon0:
                ps["points"] = [pts[0], [lon1 + 360.0, pts[1][1]]]
        out = shp.normalize_shape(ps, index)
        if out is None:
            return None
        out["name"] = name
        style = _style(kind, g)
        for key in ("edge", "width", "style", "fill", "fill_alpha"):
            out[key] = out.get(key, style[key])
        if kind == "line":
            out["fill"] = "none"
        if kind in PATH_KINDS:
            out["great_circle"] = bool(g.get("great_circle", False))
        if kind in NODE_KINDS:
            out["smooth"] = smooth_indices(g.get("smooth"), len(out["points"]),
                                           kind == "polygon")
        out["visible"] = visible
        return out

    need = 2 if kind == "arrow" else 1
    if len(pts) < need:
        return None
    pts = pts[:need]
    if kind == "arrow":
        pts[1][0] = unwrap(pts[1][0], pts[0][0])
        if abs(pts[1][0] - pts[0][0]) < 1e-6 and abs(pts[1][1] - pts[0][1]) < 1e-6:
            return None
    pts[0][0] = wrap(pts[0][0])
    if kind == "arrow":
        pts[1][0] = unwrap(pts[1][0], pts[0][0])
    out = {"kind": kind, "name": name, "visible": visible,
           "points": [[round(p[0], 5), round(p[1], 5)] for p in pts], "size": []}
    out.update(_style(kind, g))
    if kind == "marker":
        out.update(_value_keys(g))
    if kind == "text":
        snap_grid_label(out)
        own = [k for k in (g.get("grid_own") or []) if k in GRID_OWN_KEYS]
        if own and out.get("grid"):
            out["grid_own"] = sorted(set(own))
    return out


#: A gridline label placed by hand can keep these of its own (a color that
#: reads over the data under it, say), not the other labels' (grid_own).
GRID_OWN_KEYS = ("fontsize", "color", "bold", "italic", "box", "box_color", "box_width",
                 "box_edge", "box_edge_width", "box_alpha")


def set_grid_own(item: Dict[str, Any], values: Dict[str, Any]) -> Dict[str, Any]:
    """Gridline label `item` with a look of its own: `values` (of
    GRID_OWN_KEYS) set, and kept when the labels' look changes."""
    keep = {k: v for k, v in values.items() if k in GRID_OWN_KEYS}
    own = sorted(set(item.get("grid_own") or []) | set(keep))
    return dict(item, **keep, grid_own=own)


def clear_grid_own(item: Dict[str, Any], look: Dict[str, Any]) -> Dict[str, Any]:
    """Gridline label `item` back to the labels' look (`look`)."""
    out = {k: v for k, v in item.items() if k != "grid_own"}
    out.update({k: look[k] for k in GRID_OWN_KEYS if k in look})
    return out


#: What a marker put down by Find extremes knows about its point.
VALUE_KINDS = ("max", "min")


def _value_keys(g: Dict[str, Any]) -> Dict[str, Any]:
    """The value at a marker (Find extremes): its value, units, layer, and
    whether it is a maximum or a minimum. Nothing for an ordinary marker."""
    try:
        v = float(g.get("value"))
    except (TypeError, ValueError):
        return {}
    if not math.isfinite(v):
        return {}
    out: Dict[str, Any] = {"value": v}
    for key in ("value_units", "value_layer"):
        if isinstance(g.get(key), str):
            out[key] = g[key][:80]
    if g.get("value_kind") in VALUE_KINDS:
        out["value_kind"] = g["value_kind"]
    try:
        p = float(g.get("value_prominence"))
        if math.isfinite(p):
            out["value_prominence"] = p
    except (TypeError, ValueError):
        pass
    return out


def smooth_indices(given: Any, n: int, closed: bool) -> List[int]:
    """The corners (0-based) of an n-point line or polygon drawn rounded off.
    A line's two ends can't be: they have only one edge."""
    out = set()
    for v in given if isinstance(given, (list, tuple)) else []:
        if isinstance(v, bool):
            continue
        try:
            i = int(v)
        except (TypeError, ValueError):
            continue
        if 0 <= i < n and (closed or 0 < i < n - 1):
            out.add(i)
    return sorted(out)


def can_smooth(item: Dict[str, Any], i: int) -> bool:
    k, n = item.get("kind"), len(item.get("points") or [])
    return k in NODE_KINDS and 0 <= i < n and (k == "polygon" or 0 < i < n - 1)


def toggle_smooth(item: Dict[str, Any], i: int) -> Dict[str, Any]:
    """The item with corner `i` switched between sharp and rounded off."""
    out = copy.deepcopy(item)
    if not can_smooth(item, i):
        return out
    cur = set(out.get("smooth") or [])
    cur ^= {i}
    out["smooth"] = sorted(cur)
    return out


def set_all_smooth(item: Dict[str, Any], on: bool) -> Dict[str, Any]:
    out = copy.deepcopy(item)
    n = len(out["points"])
    out["smooth"] = [i for i in range(n) if on and can_smooth(out, i)]
    return out


SMOOTH_SOURCE = '''
def smooth_corners(points, smooth, closed=False, samples=24):
    """Points (lon, lat) with the corners listed in `smooth` (0-based)
    rounded off: each becomes a quadratic Bezier curve from the middle of the
    edge before it to the middle of the edge after it, pulled toward the
    corner. Neighbouring rounded corners meet smoothly half-way along their
    edge. The other corners stay sharp."""
    pts = [[float(p[0]), float(p[1])] for p in points]
    for i in range(1, len(pts)):              # longitudes without jumps
        d = (pts[i][0] - pts[i - 1][0] + 180.0) % 360.0 - 180.0
        pts[i][0] = pts[i - 1][0] + d
    n = len(pts)
    smooth = {int(i) for i in smooth if 0 <= int(i) < n and (closed or 0 < int(i) < n - 1)}
    if not smooth or n < 3:
        return [tuple(p) for p in pts]

    def near(q, ref):                          # q's longitude moved next to ref's
        d = (q[0] - ref[0] + 180.0) % 360.0 - 180.0
        return [ref[0] + d, q[1]]

    out = []
    for i, p in enumerate(pts):
        if i not in smooth:
            out.append((p[0], p[1]))
            continue
        a, c = near(pts[i - 1], p), near(pts[(i + 1) % n], p)
        m1 = [(a[0] + p[0]) / 2.0, (a[1] + p[1]) / 2.0]
        m2 = [(p[0] + c[0]) / 2.0, (p[1] + c[1]) / 2.0]
        for k in range(samples + 1):
            t = k / samples
            u = 1.0 - t
            out.append((u * u * m1[0] + 2 * u * t * p[0] + t * t * m2[0],
                        u * u * m1[1] + 2 * u * t * p[1] + t * t * m2[1]))
    clean = [out[0]]
    for q in out[1:]:
        if abs(q[0] - clean[-1][0]) > 1e-9 or abs(q[1] - clean[-1][1]) > 1e-9:
            clean.append(q)
    if closed and len(clean) > 1 and abs(clean[-1][0] - clean[0][0]) < 1e-9 \\
            and abs(clean[-1][1] - clean[0][1]) < 1e-9:
        clean.pop()
    return clean
'''
_smooth_ns: Dict[str, Any] = {}
exec(SMOOTH_SOURCE, _smooth_ns)  # noqa: S102
smooth_corners = _smooth_ns["smooth_corners"]


def drawn_points(item: Dict[str, Any]):
    """The points a line or polygon is drawn through: its corners, with
    rounded-off ones replaced by curves."""
    if item.get("kind") in NODE_KINDS and item.get("smooth"):
        return smooth_corners(item["points"], item["smooth"], item["kind"] == "polygon")
    return item["points"]


def normalize_all(items: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in items if isinstance(items, (list, tuple)) else []:
        clean = normalize(item, len(out) + 1)
        if clean is not None:
            out.append(clean)
        if len(out) >= MAX_ITEMS:
            break
    return out


def new_item(kind: str, points, size=(), existing: Sequence[Dict[str, Any]] = (),
             great_circle: Optional[bool] = None) -> Optional[Dict[str, Any]]:
    """A new item named after its kind ("Marker 3"), looking like the last
    one of its kind (or the default look)."""
    kind = _ALIASES.get(kind, kind)
    if kind not in KINDS:
        return None
    names = {s.get("name") for s in existing}
    n = 1 + sum(1 for s in existing if s.get("kind") == kind)
    while f"{KIND_NAMES[kind]} {n}" in names:
        n += 1
    like = next((s for s in reversed(list(existing)) if s.get("kind") == kind), None)
    given = copy.deepcopy(like) if like else copy.deepcopy(DEFAULTS[kind])
    given.update(kind=kind, points=[list(p) for p in points], size=list(size),
                 name=f"{KIND_NAMES[kind]} {n}", visible=True)
    if kind == "text" and given.get("grid"):
        # (A plain text, even after a gridline label: grid_label makes those.)
        given.update(grid="", text=DEFAULTS["text"]["text"])
    if great_circle is not None and kind in PATH_KINDS:
        given["great_circle"] = bool(great_circle)
    return normalize(given, n)


def starter(kind: str, lon: float, lat: float, existing=(),
            great_circle: Optional[bool] = None) -> Optional[Dict[str, Any]]:
    """A new item of `kind` around (lon, lat), for "Add at the map center"."""
    lat = _clamp(lat, -70.0, 70.0)
    if kind == "gridlabel":
        return grid_label(lon, lat, existing)
    size: Tuple[float, ...] = ()
    if kind in ("marker", "text"):
        pts = [(lon, lat)]
    elif kind == "arrow":
        pts = [(lon - 10, lat - 5), (lon + 10, lat + 5)]
    elif kind == "line":
        pts = [(lon - 15, lat - 5), (lon, lat + 5), (lon + 15, lat - 5)]
    elif kind == "polygon":
        pts = [(lon - 10, lat - 6), (lon + 10, lat - 6), (lon, lat + 8)]
    elif kind == "rect":
        pts = [(lon - 10, lat - 6), (lon + 10, lat + 6)]
    elif kind == "ellipse":
        pts, size = [(lon, lat)], (10.0, 6.0)
    else:
        pts, size = [(lon, lat)], (500.0,)
    return new_item(kind, pts, size, existing, great_circle)


def describe(item: Dict[str, Any]) -> str:
    """A short description of an item's position, for the list."""
    def ll(p) -> str:
        lon, lat = p
        return (f"{abs(lat):.2f}°{'N' if lat >= 0 else 'S'} "
                f"{abs(wrap(lon)):.2f}°{'E' if wrap(lon) >= 0 else 'W'}")
    k, pts, size = item["kind"], item["points"], item.get("size") or []
    if k in ("marker", "text"):
        return ll(pts[0])
    if k == "arrow":
        return f"{ll(pts[0])} → {ll(pts[1])}"
    if k == "rect":
        return f"{ll(pts[0])} to {ll(pts[1])}"
    if k == "ellipse":
        return f"{ll(pts[0])}, {size[0]:g}° × {size[1]:g}°"
    if k == "circle":
        return f"{ll(pts[0])}, radius {size[0]:g} km"
    return f"{len(pts)} {'corners' if k == 'polygon' else 'points'}"


def merge_studio_shapes(items: Sequence[Dict[str, Any]], shapes: Any,
                        great: bool) -> List[Dict[str, Any]]:
    """`items` with its shapes replaced by those that came back from
    Projection Studio (markers, text and arrows kept as they were)."""
    rounded = {(it["kind"], it.get("name")): (len(it["points"]), list(it["smooth"]))
               for it in items if it["kind"] in NODE_KINDS and it.get("smooth")}
    back = []
    for s in shapes if isinstance(shapes, (list, tuple)) else []:
        if isinstance(s, dict):
            s = dict(s)
            if s.get("kind") in NODE_KINDS:
                s["great_circle"] = bool(great)
                # Projection Studio has no rounded corners: keep them when the
                # shape comes back with the same number of corners.
                was = rounded.get((s.get("kind"), s.get("name")))
                if was and "smooth" not in s and len(s.get("points") or []) == was[0]:
                    s["smooth"] = was[1]
            back.append(s)
    keep = [copy.deepcopy(it) for it in items if it["kind"] not in SHAPE_KINDS]
    return normalize_all(keep + back)


# ---------------------------------------------------------------------------
# Outlines, handles, dragging
# ---------------------------------------------------------------------------
def outline(item: Dict[str, Any], step: float = 1.0):
    """(lons, lats) along an item's outline (or an arrow's path), or None."""
    k = item["kind"]
    if k in ("marker", "text"):
        return None
    shp = shapes_module()
    great = bool(item.get("great_circle")) and k in PATH_KINDS
    if k == "arrow":
        tail, head = item["points"]
        head = [unwrap(head[0], tail[0]), head[1]]
        return shp.shape_outline("line", [tail, head], (), great, step)
    # The line round the shape, without the closing detour over a pole it
    # goes round (not a line on the map).
    return shp.shape_outline(k, drawn_points(item), item.get("size") or (), great, step,
                             over_pole=False)


def _edge_mid(a, b, great: bool) -> Tuple[float, float]:
    b = [unwrap(b[0], a[0]), b[1]]
    if not great:
        return (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
    lons, lats = shapes_module().shape_outline("line", [a, b], (), True, 0.5)
    i = len(lons) // 2
    return float(lons[i]), float(lats[i])


def center(item: Dict[str, Any]) -> Tuple[float, float]:
    """Where an item's "move" handle sits."""
    k, pts = item["kind"], item["points"]
    if k in ("marker", "text", "ellipse", "circle"):
        return pts[0][0], pts[0][1]
    if k == "rect":
        return (pts[0][0] + pts[1][0]) / 2.0, (pts[0][1] + pts[1][1]) / 2.0
    if k == "arrow":
        return _edge_mid(pts[0], pts[1], bool(item.get("great_circle")))
    lons = [pts[0][0]]
    for p in pts[1:]:
        lons.append(unwrap(p[0], lons[-1]))
    if k == "line" and len(pts) % 2 == 1:
        i = len(pts) // 2
        return lons[i], pts[i][1]
    return sum(lons) / len(lons), sum(p[1] for p in pts) / len(pts)


def rect_corners(item: Dict[str, Any]) -> List[Tuple[float, float]]:
    (lon0, lat0), (lon1, lat1) = item["points"]
    return [(lon0, lat0), (lon1, lat0), (lon1, lat1), (lon0, lat1)]


def handles(item: Dict[str, Any]) -> List[Tuple[tuple, float, float, str]]:
    """(handle id, lon, lat, look) for each handle an item shows.

    Looks: "node" (a corner or end: drag it), "add" (the middle of an edge:
    drag to add a corner there), "size" (drag to resize), "move" (drag to
    move the whole item).
    """
    k, pts = item["kind"], item["points"]
    out: List[Tuple[tuple, float, float, str]] = []
    great = bool(item.get("great_circle"))
    if k in ("marker", "text"):
        out.append((("move",), pts[0][0], pts[0][1], "node"))
    elif k == "arrow":
        out.append((("pt", 0), pts[0][0], pts[0][1], "node"))
        out.append((("pt", 1), pts[1][0], pts[1][1], "node"))
        cx, cy = center(item)
        out.append((("move",), cx, cy, "move"))
    elif k in NODE_KINDS:
        n = len(pts)
        edges = n - 1 if k == "line" else n
        for j in range(edges):
            mx, my = _edge_mid(pts[j], pts[(j + 1) % n], great)
            out.append((("mid", j), mx, my, "add"))
        smooth = set(item.get("smooth") or [])
        for i, p in enumerate(pts):
            out.append((("pt", i), p[0], p[1], "smooth" if i in smooth else "node"))
        cx, cy = center(item)
        out.append((("move",), cx, cy, "move"))
    elif k == "rect":
        for i, (lon, lat) in enumerate(rect_corners(item)):
            out.append((("corner", i), lon, lat, "node"))
        cx, cy = center(item)
        out.append((("move",), cx, cy, "move"))
    elif k == "ellipse":
        (lon, lat), (hw, hh) = pts[0], item["size"]
        out.append((("move",), lon, lat, "move"))
        out.append((("rx",), lon + hw, lat, "size"))
        out.append((("ry",), lon, min(90.0, lat + hh), "size"))
    elif k == "circle":
        lon, lat = pts[0]
        elon, elat = destination(lon, lat, 90.0, item["size"][0])
        out.append((("move",), lon, lat, "move"))
        out.append((("r",), elon, elat, "size"))
    return out


def moved(item: Dict[str, Any], dlon: float, dlat: float) -> Dict[str, Any]:
    """The item shifted by (dlon, dlat) degrees, latitudes kept on the globe."""
    out = copy.deepcopy(item)
    lats = [p[1] for p in out["points"]]
    dlat = _clamp(dlat, -90.0 - min(lats), 90.0 - max(lats))
    out["points"] = [[p[0] + dlon, p[1] + dlat] for p in out["points"]]
    return snap_grid_label(out)       # (a gridline label keeps to its line)


def drag(item: Dict[str, Any], hid: tuple, start: Tuple[float, float],
         now: Tuple[float, float]) -> Dict[str, Any]:
    """The item after handle `hid` was dragged from lon/lat `start` to `now`.

    `now`'s longitude is followed continuously from `start` (the map does
    that, step by step), so it may be more than 180 degrees away: a shape can
    be stretched or moved more than halfway round the globe."""
    out = copy.deepcopy(item)
    pts = out["points"]
    role = hid[0]
    dlon = now[0] - start[0]
    if role == "move":
        return moved(item, dlon, now[1] - start[1])
    if role == "pt":
        i = hid[1]
        pts[i] = [pts[i][0] + dlon, _clamp(now[1], -90.0, 90.0)]
    elif role == "corner":
        corners = rect_corners(item)
        opp = corners[(hid[1] + 2) % 4]
        lon = corners[hid[1]][0] + dlon
        lon0, lon1 = sorted((opp[0], lon))
        lon1 = min(lon1, lon0 + 360.0)            # at most all the way round
        lat0, lat1 = sorted((opp[1], _clamp(now[1], -90.0, 90.0)))
        if lon1 - lon0 < 0.01:
            lon1 = lon0 + 0.01
        if lat1 - lat0 < 0.01:
            lat1 = min(90.0, lat0 + 0.01)
        out["points"] = [[lon0, lat0], [lon1, lat1]]
    elif role == "rx":
        lon, hw = pts[0][0], out["size"][0]
        out["size"] = [round(_clamp(abs(lon + hw + dlon - lon), 0.01, 180.0), 4),
                       out["size"][1]]
    elif role == "ry":
        out["size"] = [out["size"][0],
                       round(_clamp(abs(now[1] - pts[0][1]), 0.01, 90.0), 4)]
    elif role == "r":
        lon, lat = pts[0]
        r = haversine_km(lon, lat, now[0], now[1])
        out["size"] = [round(_clamp(r, *RADIUS_KM), 1)]
    return snap_grid_label(out)


def insert_node(item: Dict[str, Any], edge: int, lon: float, lat: float) -> Dict[str, Any]:
    """A corner added after corner `edge` (on the edge that starts there)."""
    out = copy.deepcopy(item)
    pts = out["points"]
    if len(pts) >= MAX_NODES:
        return out
    pts.insert(edge + 1, [unwrap(lon, pts[edge][0]), _clamp(lat, -90.0, 90.0)])
    if out.get("smooth"):
        out["smooth"] = [i + 1 if i > edge else i for i in out["smooth"]]
    return out


def delete_node(item: Dict[str, Any], i: int) -> Optional[Dict[str, Any]]:
    """The item without corner `i`, or None when it can't lose another."""
    k = item["kind"]
    if k not in NODE_KINDS or not 0 <= i < len(item["points"]):
        return None
    if len(item["points"]) <= NODE_KINDS[k]:
        return None
    out = copy.deepcopy(item)
    del out["points"][i]
    if out.get("smooth"):
        out["smooth"] = smooth_indices([j - 1 if j > i else j for j in out["smooth"] if j != i],
                                       len(out["points"]), k == "polygon")
    return out


# ---------------------------------------------------------------------------
# Drawing: the same helper text runs here and in exported scripts
# ---------------------------------------------------------------------------
HELPER_SOURCE = '''
def draw_arrow(ax, tail, head, color="#1B2638", width=2.0, style="-", head_size=12.0,
               great_circle=False, zorder=10):
    """An arrow from `tail` to `head` (lon, lat) along its path on the map:
    straight in longitude/latitude, or along the great circle."""
    import numpy as np
    import cartopy.crs as ccrs
    from matplotlib.patches import FancyArrowPatch

    lons, lats = shape_outline("line", [tail, head], great_circle=great_circle, step=0.25)
    lons = np.asarray(lons, dtype=float)
    lats = np.asarray(lats, dtype=float)
    xy = ax.projection.transform_points(ccrs.PlateCarree(), lons, lats)[:, :2]
    ok = np.isfinite(xy).all(axis=1)
    # The head is filled only (no outline), so its point lands exactly on
    # `head`; an outline with round joins stops short of it. Its size makes
    # up for the missing outline.
    scale = float(head_size) + 1.2 * float(width)
    shaft_pts, shaft_great = [tail, head], great_circle
    tip = None
    if ok[-1] and ok.sum() >= 2:
        disp = ax.transData.transform(np.where(ok[:, None], xy, 0.0))
        dpx = np.hypot(*(disp - disp[-1]).T)
        dpx[~ok] = np.nan
        # The shaft stops inside the head, where the head is wider than the
        # line, so its end never shows past the point.
        px = ax.figure.dpi / 72.0
        trim = max(0.8 * scale * 0.6, 1.5 * float(width)) * px
        far = np.nonzero(ok & (dpx >= trim))[0]
        if len(far):
            cut = int(far[-1])
            shaft_pts = [(float(lons[i]), float(lats[i])) for i in range(cut + 1)]
            shaft_great = False               # the points already follow the path
        else:
            shaft_pts = None                   # all head: the arrow is shorter than it
        back = np.nonzero(ok & (dpx >= 0.02 * np.nanmax(dpx)))[0]
        if np.nanmax(dpx) > 0 and len(back):
            tip = (tuple(xy[back[-1]]), tuple(xy[-1]))
    if shaft_pts is not None and len(shaft_pts) >= 2:
        shaft, shaft_crs = shape_geometry("line", shaft_pts, great_circle=shaft_great)
        ax.add_geometries([shaft], shaft_crs, facecolor="none", edgecolor=color,
                          linewidth=width, linestyle=style, zorder=zorder)
    if tip is None:
        return                                    # the head is off this map
    ax.add_patch(FancyArrowPatch(tip[0], tip[1],
                                 arrowstyle="-|>,head_length=0.8,head_width=0.4",
                                 mutation_scale=scale, facecolor=color, edgecolor="none",
                                 linewidth=0, shrinkA=0, shrinkB=0, zorder=zorder + 0.001))
'''

_ns: Dict[str, Any] = {}
_helpers_ready = False


def _helpers() -> Dict[str, Any]:
    global _helpers_ready
    if not _helpers_ready:
        shp = shapes_module()
        _ns.update(shape_outline=shp.shape_outline, shape_geometry=shp.shape_geometry)
        exec(HELPER_SOURCE, _ns)  # noqa: S102
        _helpers_ready = True
    return _ns


_LABEL_OFFSETS = {"right": ((1, 0), "left", "center"), "left": ((-1, 0), "right", "center"),
                  "above": ((0, 1), "center", "bottom"), "below": ((0, -1), "center", "top")}


def _xy(ax, lon: float, lat: float) -> Optional[Tuple[float, float]]:
    import cartopy.crs as ccrs
    x, y = ax.projection.transform_point(lon, lat, ccrs.PlateCarree())
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def draw(ax, item: Dict[str, Any], zorder: float) -> None:
    """Draw one item on a Cartopy GeoAxes."""
    k = item["kind"]
    if not item.get("visible", True):
        return
    if k in SHAPE_KINDS:
        shp = shapes_module()
        great = bool(item.get("great_circle")) and k in NODE_KINDS
        face = ("none" if item["fill"] == "none" or k == "line"
                else shp.rgba(item["fill"], item["fill_alpha"]))
        edge = item["edge"] if item["width"] > 0 and item["edge"] != "none" else "none"
        # Fill and edge apart: a shape round a pole is filled over the pole,
        # but its edge has no line out to the pole and back (shapes.draw_shape).
        shp.draw_shape(ax, k, drawn_points(item), item.get("size") or (), great,
                       facecolor=face, edgecolor=edge, linewidth=item["width"],
                       linestyle=item["style"], zorder=zorder)
    elif k == "arrow":
        tail, head = item["points"]
        _helpers()["draw_arrow"](ax, tuple(tail), tuple(head), item["color"], item["width"],
                                 item["style"], item["head"], bool(item["great_circle"]),
                                 zorder)
    elif k == "marker":
        xy = _xy(ax, *item["points"][0])
        if xy is None:
            return
        edge = item["edge"]
        ax.plot([xy[0]], [xy[1]], linestyle="none", marker=item["marker"],
                markersize=item["msize"], markerfacecolor=item["color"],
                markeredgecolor=edge if edge != "none" else "none",
                markeredgewidth=item["width"] if edge != "none" else 0.0, zorder=zorder)
        if item["label"]:
            (dx, dy), ha, va = _LABEL_OFFSETS[item["label_side"]]
            gap = item["msize"] / 2.0 + 3.0
            box = _label_box(item)
            ax.annotate(item["label"], xy, xytext=(dx * gap, dy * gap),
                        textcoords="offset points", ha=ha, va=va,
                        fontsize=item["label_size"], color=item["label_color"],
                        zorder=zorder + 0.001, **({"bbox": box} if box else {}))
    elif k == "text":
        xy = _xy(ax, *item["points"][0])
        if xy is None or not item["text"]:
            return
        kw: Dict[str, Any] = dict(ha=item["align"], va="center", fontsize=item["fontsize"],
                                  color=item["color"],
                                  fontweight="bold" if item["bold"] else "normal",
                                  fontstyle="italic" if item["italic"] else "normal",
                                  rotation=item["rotation"], rotation_mode="anchor",
                                  zorder=zorder, clip_on=True)
        if item["box"] == "box":
            kw["bbox"] = dict(boxstyle="round,pad=0.3", facecolor=item["box_color"],
                              edgecolor=item.get("box_edge", "none"),
                              linewidth=item.get("box_edge_width", 1.0),
                              alpha=item.get("box_alpha", 0.85))
        elif item["box"] == "halo":
            import matplotlib.patheffects as patheffects
            kw["path_effects"] = [patheffects.withStroke(linewidth=item.get("box_width", 3.0),
                                                         foreground=item["box_color"],
                                                         alpha=item.get("box_alpha", 1.0))]
        ax.text(xy[0], xy[1], item["text"], **kw)


def _label_box(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A marker's label box (its bbox), or None when it has none."""
    if not item.get("label_box"):
        return None
    from esdtools.render.label_box import text_box

    def color(c):
        return None if c in (None, "none") else c
    return text_box(color(item.get("label_box_color")), color(item.get("label_box_edge")),
                    item.get("label_box_edge_width", 0.8), item.get("label_box_pad", 3.0),
                    item.get("label_size", 10.0))


def draw_all(ax, items: Sequence[Dict[str, Any]]) -> None:
    """Every visible item, the first lowest. One that can't be drawn (a
    shape squeezed to nothing, say) is left out rather than stopping the map."""
    import traceback
    for i, item in enumerate(items):
        try:
            draw(ax, item, ZBASE + i * 0.01)
        except Exception:                      # noqa: BLE001
            traceback.print_exc()


# ---------------------------------------------------------------------------
# Code for exported scripts
# ---------------------------------------------------------------------------
def _f(v: float) -> str:
    return repr(round(float(v), 6))


def _pts(points) -> str:
    return "[" + ", ".join(f"({_f(a)}, {_f(b)})" for a, b in points) + "]"


def needs(items: Sequence[Dict[str, Any]]) -> set:
    """What the code for `items` needs at the top of the script."""
    out = set()
    for it in items:
        if not it.get("visible", True):
            continue
        if it["kind"] in SHAPE_KINDS or it["kind"] == "arrow":
            out.add("shapes")
        if it["kind"] == "arrow":
            out.add("arrow")
        if it["kind"] in NODE_KINDS and it.get("smooth"):
            out.add("smooth")
        if it["kind"] == "text" and it["box"] == "halo":
            out.add("patheffects")
    return out


def helper_source(need: set) -> List[str]:
    lines: List[str] = []
    if "shapes" in need:
        lines += ["", "# --- Shapes: outlines in longitude/latitude, projected with the map ---"]
        lines += shapes_module().HELPER_SOURCE.strip("\n").splitlines()
    if "arrow" in need:
        lines += ["", ""] + HELPER_SOURCE.strip("\n").splitlines()
    if "smooth" in need:
        lines += ["", ""] + SMOOTH_SOURCE.strip("\n").splitlines()
    return lines


def code_lines(items: Sequence[Dict[str, Any]], ax: str = "ax") -> List[str]:
    """Statements that draw the visible items (needs the helpers above, `ccrs`)."""
    visible = [(i, it) for i, it in enumerate(items) if it.get("visible", True)]
    if not visible:
        return []
    shp = shapes_module()
    L = ["# Overlays: markers, text, arrows and shapes, in longitude/latitude",
         "pc = ccrs.PlateCarree()"]
    for i, it in visible:
        z = _f(ZBASE + i * 0.01)
        k = it["kind"]
        L.append(f"# {' '.join(str(it['name']).split())}")
        if k in SHAPE_KINDS:
            args = [f'"{k}"', _pts(it["points"])]
            if k in NODE_KINDS and it.get("smooth"):
                args[1] = (f"smooth_corners({args[1]}, {list(it['smooth'])!r}, "
                           f"closed={k == 'polygon'})")
            if it.get("size"):
                args.append("size=(" + ", ".join(_f(v) for v in it["size"])
                            + ("," if len(it["size"]) == 1 else "") + ")")
            if k in NODE_KINDS and it.get("great_circle"):
                args.append("great_circle=True")
            face = ("none" if it["fill"] == "none" or k == "line"
                    else shp.rgba(it["fill"], it["fill_alpha"]))
            edge = it["edge"] if it["width"] > 0 and it["edge"] != "none" else "none"
            L.append(f"draw_shape({ax}, {', '.join(args)}, facecolor=\"{face}\", "
                     f'edgecolor="{edge}", linewidth={_f(it["width"])}, '
                     f'linestyle="{it["style"]}", zorder={z})')
        elif k == "arrow":
            (a, b) = it["points"]
            L.append(f"draw_arrow({ax}, ({_f(a[0])}, {_f(a[1])}), ({_f(b[0])}, {_f(b[1])}), "
                     f'color="{it["color"]}", width={_f(it["width"])}, '
                     f'style="{it["style"]}", head_size={_f(it["head"])}, '
                     f"great_circle={bool(it['great_circle'])}, zorder={z})")
        elif k == "marker":
            lon, lat = it["points"][0]
            edge = it["edge"]
            L.append(f"x, y = {ax}.projection.transform_point({_f(lon)}, {_f(lat)}, pc)")
            L.append(f'{ax}.plot([x], [y], linestyle="none", marker="{it["marker"]}", '
                     f'markersize={_f(it["msize"])}, markerfacecolor="{it["color"]}", '
                     f'markeredgecolor="{edge}", '
                     f'markeredgewidth={_f(it["width"] if edge != "none" else 0.0)}, '
                     f"zorder={z})")
            if it["label"]:
                (dx, dy), ha, va = _LABEL_OFFSETS[it["label_side"]]
                gap = it["msize"] / 2.0 + 3.0
                box = _label_box(it)
                L.append(f"{ax}.annotate({it['label']!r}, (x, y), "
                         f"xytext=({_f(dx * gap)}, {_f(dy * gap)}), "
                         f'textcoords="offset points", ha="{ha}", va="{va}", '
                         f'fontsize={_f(it["label_size"])}, color="{it["label_color"]}", '
                         f"zorder={_f(ZBASE + i * 0.01 + 0.001)}"
                         + (f", bbox={box!r}" if box else "") + ")")
        elif k == "text":
            lon, lat = it["points"][0]
            extra = ""
            if it["box"] == "box":
                extra = (f', bbox=dict(boxstyle="round,pad=0.3", '
                         f'facecolor="{it["box_color"]}", '
                         f'edgecolor="{it.get("box_edge", "none")}", '
                         f'linewidth={_f(it.get("box_edge_width", 1.0))}, '
                         f'alpha={_f(it.get("box_alpha", 0.85))})')
            elif it["box"] == "halo":
                extra = (f", path_effects=[patheffects.withStroke("
                         f'linewidth={_f(it.get("box_width", 3.0))}, '
                         f'foreground="{it["box_color"]}", '
                         f'alpha={_f(it.get("box_alpha", 1.0))})]')
            L.append(f"x, y = {ax}.projection.transform_point({_f(lon)}, {_f(lat)}, pc)")
            L.append(f"{ax}.text(x, y, {breaks(it['text'])!r}, ha=\"{it['align']}\", va=\"center\", "
                     f'fontsize={_f(it["fontsize"])}, color="{it["color"]}", '
                     f'fontweight="{"bold" if it["bold"] else "normal"}", '
                     f'fontstyle="{"italic" if it["italic"] else "normal"}", '
                     f'rotation={_f(it["rotation"])}, rotation_mode="anchor", '
                     f"zorder={z}, clip_on=True{extra})")
    return L
