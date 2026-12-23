"""
shapes.py

Shapes drawn on the map: rectangles, ovals, circles, free-form polygons and
lines.

Every shape is defined in longitude/latitude and turned into a densely
sampled outline, so it bends with the projection like any other map feature:

    rect     two corners; the sides follow parallels and meridians
    ellipse  a center and two half-axes in degrees (longitude, latitude)
    circle   a center and a radius in kilometres, on the ellipsoid
    polygon  corners in order
    line     points in order, not closed

Polygon and line edges are straight in longitude/latitude, or follow great
circles; one setting (content["shapes_great_circle"]) covers them all.

`HELPER_SOURCE` is copied into exported scripts, and the window runs the
same text, so the two can't disagree. The rest of this module validates the
shape list and reads typed coordinates. No Qt in this module.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

KINDS = ("rect", "ellipse", "circle", "polygon", "line")
KIND_NAMES = {"rect": "Rectangle", "ellipse": "Oval", "circle": "Circle",
              "polygon": "Polygon", "line": "Line"}
#: Shapes made of points joined by edges, and how many points they need.
NODE_KINDS = {"polygon": 3, "line": 2}
MAX_SHAPES = 100
MAX_NODES = 500
RADIUS_KM = (1.0, 10000.0)
EDGE_WIDTH = (0.0, 10.0)
PATTERNS = ("-", "--", ":", "-.")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

#: How a new shape looks.
DEFAULT_STYLE: Dict[str, Any] = {
    "edge": "#E4572E", "width": 1.5, "style": "-",
    "fill": "#E4572E", "fill_alpha": 0.2, "visible": True,
}

HELPER_SOURCE = '''
def shape_outline(kind, points, size=(), great_circle=False, step=1.0, over_pole=True):
    """Longitudes and latitudes around a map shape, closed and finely sampled.

    kind "rect": points = [(lon0, lat0), (lon1, lat1)], sides along
    parallels and meridians. "ellipse": points = [(lon, lat)] center and
    size = (half-width, half-height) in degrees. "circle": points = [center]
    and size = (radius in km,). "polygon": points = the corners in order.
    "line": points in order, left open. Polygon and line edges are straight
    in longitude/latitude, or great circles. A shape that goes round a pole
    is closed over that pole (`over_pole`): right for its filled area, but
    not a line to draw, which shape_edge leaves out.
    """
    import math
    import numpy as np

    def run(a, b):
        n = max(2, int(math.ceil(abs(b - a) / step)) + 1)
        return np.linspace(a, b, n)

    if kind == "rect":
        (lon0, lat0), (lon1, lat1) = points
        top, side = run(lon0, lon1), run(lat0, lat1)
        lons = np.concatenate([top, np.full(side.size, lon1), top[::-1], np.full(side.size, lon0)])
        lats = np.concatenate([np.full(top.size, lat0), side, np.full(top.size, lat1), side[::-1]])
    elif kind == "ellipse":
        (lon, lat), (half_w, half_h) = points[0], size
        t = np.linspace(0.0, 2.0 * np.pi, 181)
        lons = lon + half_w * np.cos(t)
        lats = np.clip(lat + half_h * np.sin(t), -90.0, 90.0)
    elif kind == "circle":
        from cartopy.geodesic import Geodesic
        lon, lat = points[0]
        ring = np.asarray(Geodesic().circle(lon, lat, size[0] * 1000.0, n_samples=180))
        ring = np.vstack([ring, ring[:1]])            # closed
        lons = np.degrees(np.unwrap(np.radians(ring[:, 0])))
        lats = ring[:, 1]
    else:
        corners = [tuple(p) for p in points]
        if kind != "line":
            corners.append(corners[0])                 # closed
        ring = [float(corners[0][0])]              # corner longitudes, continuous
        for lon, _lat in corners[1:]:
            ring.append(ring[-1] + (lon - ring[-1] + 180.0) % 360.0 - 180.0)
        lons, lats = [], []
        for i in range(len(corners) - 1):
            lon_a, lat_a, lon_b, lat_b = ring[i], corners[i][1], ring[i + 1], corners[i + 1][1]
            if great_circle:
                a, b = np.radians([lon_a, lat_a]), np.radians([lon_b, lat_b])
                va = np.array([np.cos(a[1]) * np.cos(a[0]), np.cos(a[1]) * np.sin(a[0]), np.sin(a[1])])
                vb = np.array([np.cos(b[1]) * np.cos(b[0]), np.cos(b[1]) * np.sin(b[0]), np.sin(b[1])])
                angle = math.acos(max(-1.0, min(1.0, float(va @ vb))))
                n = max(2, int(math.ceil(math.degrees(angle) / step)) + 1)
                t = np.linspace(0.0, 1.0, n)[:, None]
                if angle < 1e-9:
                    v = np.repeat(va[None, :], n, axis=0)
                else:
                    v = (np.sin((1 - t) * angle) * va + np.sin(t * angle) * vb) / math.sin(angle)
                seg_lon = np.degrees(np.arctan2(v[:, 1], v[:, 0]))
                seg_lat = np.degrees(np.arcsin(np.clip(v[:, 2], -1.0, 1.0)))
            else:
                n = max(2, int(math.ceil(max(abs(lon_b - lon_a), abs(lat_b - lat_a)) / step)) + 1)
                seg_lon, seg_lat = np.linspace(lon_a, lon_b, n), np.linspace(lat_a, lat_b, n)
            lons.extend(seg_lon[:-1])
            lats.extend(seg_lat[:-1])
        lons.append(seg_lon[-1])
        lats.append(seg_lat[-1])
        if great_circle:
            lons = np.degrees(np.unwrap(np.radians(lons)))
            lons += ring[0] - lons[0]              # start where the corners start
    lons = np.asarray(lons, dtype=float)
    lats = np.asarray(lats, dtype=float)
    if over_pole and kind != "line" and abs(lons[-1] - lons[0]) > 180.0:
        # The outline goes once around a pole: close it over that pole.
        pole = 90.0 if lats.mean() > 0 else -90.0
        lons = np.concatenate([lons, [lons[-1], lons[0], lons[0]]])
        lats = np.concatenate([lats, [pole, pole, lats[0]]])
    return lons, lats


def shape_geometry(kind, points, size=(), great_circle=False):
    """(geometry, crs) for ax.add_geometries(): a shapely Polygon, or a
    LineString for kind "line".

    The geometry is given in a Plate Carree frame centered on the shape, so
    shapes that cross the date line stay in one piece.
    """
    import numpy as np
    import cartopy.crs as ccrs
    from shapely.geometry import LineString, Polygon

    lons, lats = shape_outline(kind, points, size, great_circle)
    middle = round((float(lons.min()) + float(lons.max())) / 2.0, 6)
    if -180.0 <= lons.min() and lons.max() <= 180.0:
        middle = 0.0
    x = np.clip(lons - middle, -180.0, 180.0)
    central = (middle + 180.0) % 360.0 - 180.0
    crs = ccrs.PlateCarree(central_longitude=central) if central else ccrs.PlateCarree()
    if kind == "line":
        return LineString(np.column_stack([x, lats])), crs
    polygon = Polygon(np.column_stack([x, lats]))
    if not polygon.is_valid:
        polygon = polygon.buffer(0)       # a free-form outline that crosses itself
    return polygon, crs


def shape_edge(kind, points, size=(), great_circle=False):
    """(geometry, crs) of the line round a shape, for its edge: as
    shape_geometry, but a shape round a pole isn't closed over the pole
    (that would draw a line from its edge to the pole and back)."""
    import numpy as np
    import cartopy.crs as ccrs
    from shapely.geometry import LineString

    lons, lats = shape_outline(kind, points, size, great_circle, over_pole=False)
    middle = round((float(lons.min()) + float(lons.max())) / 2.0, 6)
    if -180.0 <= lons.min() and lons.max() <= 180.0:
        middle = 0.0
    central = (middle + 180.0) % 360.0 - 180.0
    crs = ccrs.PlateCarree(central_longitude=central) if central else ccrs.PlateCarree()
    return LineString(np.column_stack([lons - middle, lats])), crs


def draw_shape(ax, kind, points, size=(), great_circle=False, facecolor="none",
               edgecolor="#000000", linewidth=1.0, linestyle="-", zorder=4):
    """A map shape on a Cartopy map: its filled area (shape_geometry), then
    the line round it (shape_edge), so a shape round a pole is filled over
    the pole but its edge has no line to the pole."""
    if facecolor != "none" and kind != "line":
        geom, crs = shape_geometry(kind, points, size, great_circle)
        ax.add_geometries([geom], crs, facecolor=facecolor, edgecolor="none", linewidth=0,
                          linestyle=linestyle, zorder=zorder)
    if edgecolor != "none" and linewidth > 0:
        geom, crs = shape_edge(kind, points, size, great_circle)
        ax.add_geometries([geom], crs, facecolor="none", edgecolor=edgecolor,
                          linewidth=linewidth, linestyle=linestyle, zorder=zorder)
'''

_ns: Dict[str, object] = {}
exec(HELPER_SOURCE, _ns)  # noqa: S102
shape_outline = _ns["shape_outline"]
shape_geometry = _ns["shape_geometry"]
shape_edge = _ns["shape_edge"]
draw_shape = _ns["draw_shape"]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def _num(value) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def unwrap(lons: Sequence[float], ref: Optional[float] = None) -> List[float]:
    """Longitudes made continuous: each within 180 degrees of the one before.

    The first is moved to within 180 degrees of `ref` when given.
    """
    out: List[float] = []
    prev = ref
    for lon in lons:
        if prev is not None:
            lon = prev + ((lon - prev + 180.0) % 360.0 - 180.0)
        out.append(round(lon, 4) + 0.0)
        prev = lon
    return out


def _pair(p) -> Optional[Tuple[float, float]]:
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        return None
    lon, lat = _num(p[0]), _num(p[1])
    if lon is None or lat is None:
        return None
    return lon, _clamp(lat, -90.0, 90.0)


def _color(value, allow_none: bool = True) -> Optional[str]:
    if allow_none and value == "none":
        return "none"
    if isinstance(value, str) and _HEX.match(value):
        return value.upper()
    return None


def normalize_shape(given: Any, index: int = 1) -> Optional[Dict[str, Any]]:
    """A clean copy of one shape, or None if it can't be used."""
    if not isinstance(given, dict) or given.get("kind") not in KINDS:
        return None
    kind = given["kind"]
    raw = given.get("points") if isinstance(given.get("points"), (list, tuple)) else []
    pts = [p for p in (_pair(p) for p in raw[:MAX_NODES]) if p is not None]
    size_raw = given.get("size") if isinstance(given.get("size"), (list, tuple)) else []
    size = [v for v in (_num(v) for v in size_raw) if v is not None]
    out: Dict[str, Any] = {"kind": kind}
    if kind == "rect":
        if len(pts) != 2:
            return None
        (a_lon, a_lat), (b_lon, b_lat) = pts
        lon0, lon1 = sorted((a_lon, b_lon))
        width = min(lon1 - lon0, 360.0)
        lat0, lat1 = sorted((a_lat, b_lat))
        if width < 1e-3 or lat1 - lat0 < 1e-3:
            return None
        lon0 = unwrap([lon0], 0.0)[0]          # the west edge on -180..180
        out["points"] = [[lon0, round(lat0, 4)], [round(lon0 + width, 4), round(lat1, 4)]]
        out["size"] = []
    elif kind in ("ellipse", "circle"):
        if not pts or not size:
            return None
        lon, lat = pts[0]
        out["points"] = [[unwrap([lon], 0.0)[0], round(lat, 4)]]
        if kind == "ellipse":
            if len(size) < 2:
                return None
            out["size"] = [round(_clamp(abs(size[0]), 0.01, 180.0), 4),
                           round(_clamp(abs(size[1]), 0.01, 90.0), 4)]
        else:
            out["size"] = [round(_clamp(abs(size[0]), *RADIUS_KM), 3)]
    else:
        if len(pts) < NODE_KINDS[kind]:
            return None
        lons = unwrap([p[0] for p in pts], 0.0)
        out["points"] = [[lo, round(p[1], 4)] for lo, p in zip(lons, pts, strict=True)]
        out["size"] = []
    name = given.get("name")
    out["name"] = (" ".join(name.split())[:40] if isinstance(name, str) and name.strip()
                   else f"{KIND_NAMES[kind]} {index}")
    style = copy.deepcopy(DEFAULT_STYLE)
    for key in ("edge", "fill"):
        c = _color(given.get(key))
        if c:
            style[key] = c
    width = _num(given.get("width"))
    if width is not None:
        style["width"] = round(_clamp(width, *EDGE_WIDTH), 2)
    alpha = _num(given.get("fill_alpha"))
    if alpha is not None:
        style["fill_alpha"] = round(_clamp(alpha, 0.0, 1.0), 2)
    if given.get("style") in PATTERNS:
        style["style"] = given["style"]
    if isinstance(given.get("visible"), bool):
        style["visible"] = given["visible"]
    out.update(style)
    return out


def normalize_shapes(given: Any) -> List[Dict[str, Any]]:
    if not isinstance(given, (list, tuple)):
        return []
    out = []
    for item in given:
        shape = normalize_shape(item, len(out) + 1)
        if shape is not None:
            out.append(shape)
        if len(out) >= MAX_SHAPES:
            break
    return out


def new_shape(kind: str, points, size=(), existing: Sequence[Dict[str, Any]] = (),
              style: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """A new shape named after its kind ("Oval 3"), in `style` or the default look."""
    n = 1 + sum(1 for s in existing if s.get("kind") == kind)
    names = {s.get("name") for s in existing}
    while f"{KIND_NAMES[kind]} {n}" in names:
        n += 1
    given = dict(copy.deepcopy(style or DEFAULT_STYLE), kind=kind,
                 points=[list(p) for p in points], size=list(size),
                 name=f"{KIND_NAMES[kind]} {n}", visible=True)
    return normalize_shape(given, n)


def rgba(hex_color: str, alpha: float) -> str:
    """'#RRGGBB' and an opacity as Matplotlib's '#RRGGBBAA'."""
    return f"{hex_color.upper()}{int(round(_clamp(alpha, 0.0, 1.0) * 255)):02X}"


def summary(shapes: Sequence[Dict[str, Any]]) -> str:
    n = len(shapes)
    if not n:
        return "None yet"
    hidden = sum(1 for s in shapes if not s.get("visible", True))
    text = f"{n} shape{'s' if n != 1 else ''}"
    return text + (f", {hidden} hidden" if hidden else "")


def describe(shape: Dict[str, Any]) -> str:
    """A short description of a shape's geometry, for lists and tooltips."""
    from esdtools.maps import projections as pj
    kind, pts, size = shape["kind"], shape["points"], shape["size"]
    if kind == "rect":
        (lon0, lat0), (lon1, lat1) = pts
        return (f"{pj.fmt_lat(lat0)} to {pj.fmt_lat(lat1)}, "
                f"{pj.fmt_lon(pj.wrap_lon(lon0))} to {pj.fmt_lon(pj.wrap_lon(lon1))}")
    if kind in ("ellipse", "circle"):
        lon, lat = pts[0]
        where = f"{pj.fmt_lat(lat)} {pj.fmt_lon(pj.wrap_lon(lon))}"
        if kind == "ellipse":
            return f"{where}, {pj.fmt_num(size[0])}° × {pj.fmt_num(size[1])}°"
        return f"{where}, radius {pj.fmt_num(size[0])} km"
    if kind == "line":
        return f"{len(pts)} points"
    return f"{len(pts)} corners"


# ---------------------------------------------------------------------------
# Typed coordinates
# ---------------------------------------------------------------------------
_TOKEN = re.compile(r"([-+]?\d+(?:\.\d*)?|[-+]?\.\d+)\s*°?\s*([NnSsEeWw]?)")


def parse_nodes(text: str) -> List[Tuple[float, float]]:
    """'lat, lon' pairs, one per line (or separated by ';') -> [(lon, lat), ...].

    Plain numbers are read latitude first. With hemisphere letters the order
    doesn't matter: '20E 60N' is the same as '60N, 20E'.
    """
    nodes = []
    for n, line in enumerate(re.split(r"[\n;]+", text or ""), 1):
        line = line.strip()
        if not line:
            continue
        found = _TOKEN.findall(line)
        rest = _TOKEN.sub(" ", line).replace(",", " ").strip()
        if len(found) != 2 or rest:
            raise ValueError(f"Line {n}: write a latitude and a longitude, like 60.5, -20")
        lat = lon = None
        plain = []
        for number, hemi in found:
            v = float(number)
            hemi = hemi.upper()
            if hemi in ("N", "S"):
                if lat is not None:
                    raise ValueError(f"Line {n}: two latitudes")
                lat = -abs(v) if hemi == "S" else v
            elif hemi in ("E", "W"):
                if lon is not None:
                    raise ValueError(f"Line {n}: two longitudes")
                lon = -abs(v) if hemi == "W" else v
            else:
                plain.append(v)
        for v in plain:
            if lat is None:
                lat = v
            else:
                lon = v
        if not -90.0 <= lat <= 90.0:
            raise ValueError(f"Line {n}: latitude {lat:g} is outside -90 to 90")
        if not -360.0 <= lon <= 360.0:
            raise ValueError(f"Line {n}: longitude {lon:g} is outside -360 to 360")
        nodes.append((lon, lat))
    if len(nodes) > MAX_NODES:
        raise ValueError(f"At most {MAX_NODES} corners")
    return nodes


def format_nodes(points: Sequence[Sequence[float]]) -> str:
    from esdtools.maps import projections as pj
    return "\n".join(f"{pj.fmt_num(round(lat, 4))}, {pj.fmt_num(round(pj.wrap_lon(lon), 4))}"
                     for lon, lat in points)


# ---------------------------------------------------------------------------
# Code
# ---------------------------------------------------------------------------
def _pts(points) -> str:
    from esdtools.maps import projections as pj
    return "[" + ", ".join(f"({pj.fmt_num(lo)}, {pj.fmt_num(la)})" for lo, la in points) + "]"


def code_lines(shapes: Sequence[Dict[str, Any]], ax: str = "ax",
               great_circle: bool = False) -> List[str]:
    """Statements that draw the visible shapes (needs `draw_shape` in scope)."""
    from esdtools.maps import projections as pj
    visible = [s for s in shapes if s.get("visible", True)]
    if not visible:
        return []
    L = ["# Shapes, defined in longitude/latitude so they follow the projection"]
    for s in visible:
        args = [f'"{s["kind"]}"', _pts(s["points"])]
        if s["size"]:
            args.append("size=(" + ", ".join(pj.fmt_num(v) for v in s["size"])
                        + ("," if len(s["size"]) == 1 else "") + ")")
        if great_circle and s["kind"] in NODE_KINDS:
            args.append("great_circle=True")
        name = " ".join(str(s["name"]).split()).replace("\\", "/")
        L.append(f"# {name}")
        face = ("none" if s["fill"] == "none" or s["kind"] == "line"
                else rgba(s["fill"], s["fill_alpha"]))
        edge = s["edge"] if s["width"] > 0 else "none"
        L.append(f"draw_shape({ax}, {', '.join(args)}, facecolor=\"{face}\", "
                 f'edgecolor="{edge}", linewidth={pj.fmt_num(s["width"])}, '
                 f'linestyle="{s["style"]}", zorder=4)')
    return L
