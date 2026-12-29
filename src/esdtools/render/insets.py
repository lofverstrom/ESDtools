"""
insets.py

A small map in a corner of the main one (Overlays › Map inset): a locator
globe (the whole Earth, centred where the map looks, the map's view outlined
on it), or a zoomed region (a box of longitude and latitude drawn larger,
with the layers, its outline on the main map). No Qt.

    draw(fig, ax, state, layers, opts, crs) -> the inset's axes, or None

The inset's map features are drawn as the main map's are (maps/codegen's
body_lines), in its preview weight (fast=1: the land fill and the coastlines
at 110m, the Natural Earth scale every map here has), so nothing more is
read or fetched. Its look is its own (the inset options: the coastlines'
color and width, land and ocean, gridlines and their labels); the main
map's borders, rivers, cities and the like are left out: at that size they
would only be clutter.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional, Sequence

import numpy as np

#: Where the inset goes, and how big (its side, a share of the map's shorter side).
CORNERS = ("upper left", "upper right", "lower left", "lower right")
SIZE_MIN, SIZE_MAX = 0.15, 0.5
#: The map content left out of an inset (clutter at its size).
QUIET = {"gridlines": False, "labels": False, "capitals": False, "cities": False,
         "named_cities": [], "daynight": False, "scale": False, "shapes": [],
         "rivers": False, "lakes": False, "borders": False}
#: Gap between the inset and the map's edge (a share of the map's width).
MARGIN = 0.02
#: How far X / Y can move it from its corner (a share of the map's width / height).
SHIFT_MAX = 0.9


#: The inset's colors that can be transparent ("none": not drawn) or the
#: map style's own (None), and the style's palette key for each.
LOOK = {"land": "land", "ocean": "ocean", "coast_color": "coast", "grid_color": "grid",
        "label_color": "label"}
#: The switches the colors replaced (a plot saved with them).
_SWITCHED = {"coast": "coast_color", "grid": "grid_color", "labels": "label_color"}


def options(opts: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    from esdtools.render.defaults import DEFAULT_OPTIONS
    out = dict(DEFAULT_OPTIONS["inset"])
    given = dict((opts or {}).get("inset") or {})
    for switch, key in _SWITCHED.items():
        if given.get(switch) is False:
            given[key] = "none"
        elif given.get(switch) is True and given.get(key) in (None, "none"):
            given[key] = None
    out.update({k: v for k, v in given.items() if k in out})
    return out


def is_drawn(color: Any) -> bool:
    """A look color that draws something (not transparent)."""
    return color != "none"


def look_color(o: Dict[str, Any], key: str, content: Optional[Dict[str, Any]]) -> str:
    """The color an inset part is drawn in: its own, "none", or (None) the
    map style's own (the main map's style: light or dark)."""
    v = o.get(key)
    if isinstance(v, str) and (v.startswith("#") or v == "none"):
        return v
    from esdtools.core import map_bridge as mb
    _pj, cg = mb.load()
    try:
        return cg.palette(content or {})[LOOK[key]]
    except Exception:                          # noqa: BLE001
        return cg.PALETTES["light"][LOOK[key]]


def is_on(opts: Optional[Dict[str, Any]]) -> bool:
    return options(opts).get("kind", "none") in ("locator", "zoom")


def _quiet(state: Dict[str, Any], o: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The main map's state for the inset: the clutter left out, and the
    inset's own look (`o`, its options) put in. Its gridlines are drawn in
    draw() instead (body_lines leaves the labels out when drawing fast)."""
    out = copy.deepcopy(state)
    content = out.get("content") or {}
    for k, v in QUIET.items():
        if k in content:
            content[k] = copy.deepcopy(v)
    if o is not None:
        main = state.get("content") or {}
        coast = look_color(o, "coast_color", main)
        content["coastlines"] = is_drawn(coast)
        lines = content.setdefault("lines", {})
        lines["coastlines"] = {"color": coast if is_drawn(coast) else None,
                               "width": max(0.1, min(5.0, float(o.get("coast_width") or 0.5)))}
        fill = content.setdefault("fill", {})
        for k in ("land", "ocean"):
            fill[k] = look_color(o, k, main)
        content["background"] = "fill"         # (Solid land and ocean, always)
    out["content"] = content
    out["region"] = None
    return out


def _gridlines(ax2, o: Dict[str, Any], content: Optional[Dict[str, Any]]) -> None:
    """The inset's gridlines and their labels (each can be on without the
    other: a transparent color leaves it out)."""
    grid_color = look_color(o, "grid_color", content)
    label_color = look_color(o, "label_color", content)
    grid, labels = is_drawn(grid_color), is_drawn(label_color)
    if not (grid or labels):
        return
    gl = ax2.gridlines(draw_labels=labels, color=grid_color if grid else "#000000",
                       linewidth=max(0.1, min(3.0, float(o.get("grid_width") or 0.4)))
                       if grid else 0.0,
                       alpha=1.0 if grid else 0.0, linestyle="--", zorder=4)
    if labels:
        style = {"size": max(4.0, min(16.0, float(o.get("label_size") or 6.0))),
                 "color": label_color}
        gl.xlabel_style, gl.ylabel_style = dict(style), dict(style)
        gl.xpadding = gl.ypadding = 2
        gl.top_labels = gl.right_labels = False    # (left and bottom: less clutter)


def _shift(o: Dict[str, Any], key: str) -> float:
    try:
        v = float(o.get(key) or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return max(-SHIFT_MAX, min(SHIFT_MAX, v))


def _box(o: Dict[str, Any]):
    try:
        lon0, lon1, lat0, lat1 = (float(v) for v in o.get("box") or ())
    except (TypeError, ValueError):
        return None
    if lon1 < lon0:
        lon1 += 360.0                          # (east from lon0: across the date line)
    lat0, lat1 = sorted((max(-90.0, lat0), min(90.0, lat1)))
    if lon1 - lon0 <= 0.01 or lat1 - lat0 <= 0.01:
        return None
    return lon0, lon1, lat0, lat1


def _rect(fig, ax, corner: str, size: float, aspect: float, dx: float = 0.0,
          dy: float = 0.0):
    """[x, y, w, h] (figure fractions) in `corner` of the map's axes, its
    side `size` of the map's shorter side, `aspect` its width / height,
    moved `dx` of the map's width right and `dy` of its height up."""
    fw, fh = fig.get_size_inches()
    pos = ax.get_position()
    side = size * min(pos.width * fw, pos.height * fh)          # (inches)
    if aspect >= 1.0:
        w_in, h_in = side, side / aspect
    else:
        w_in, h_in = side * aspect, side
    w, h = w_in / fw, h_in / fh
    m = MARGIN * pos.width
    mh = m * fw / fh
    x = pos.x0 + m if "left" in corner else pos.x1 - m - w
    y = pos.y1 - mh - h if "upper" in corner else pos.y0 + mh
    return [x + dx * pos.width, y + dy * pos.height, w, h]


def _features(ax2, state2, crs2) -> None:
    """The inset's land, ocean and coastlines, as the main map draws them."""
    from esdtools.core import map_bridge as mb
    from esdtools.render.figure import _compiled
    _pj, cg = mb.load()
    namespace = cg.exec_namespace(state2)
    namespace["ax"] = ax2
    exec(_compiled("\n".join(cg.body_lines(state2, crs2, "ax", 1))), namespace)  # noqa: S102


def _outline_xy(ax, crs, n: int = 60):
    """The main map's view as longitude and latitude points (its frame's edge,
    as far as it is on the globe)."""
    import cartopy.crs as ccrs
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    t = np.linspace(0.0, 1.0, n)
    xs = np.concatenate([x0 + (x1 - x0) * t, np.full(n, x1), x1 - (x1 - x0) * t, np.full(n, x0)])
    ys = np.concatenate([np.full(n, y0), y0 + (y1 - y0) * t, np.full(n, y1), y1 - (y1 - y0) * t])
    pts = ccrs.PlateCarree().transform_points(crs, xs, ys)
    ok = np.isfinite(pts[:, 0]) & np.isfinite(pts[:, 1])
    return pts[ok, 0], pts[ok, 1]


def draw(fig, ax, state: Dict[str, Any], layers: Sequence[Any], opts: Dict[str, Any],
         crs, draw_layer=None):
    """The inset on `fig`, in a corner of `ax` (the main map). `draw_layer(ax2,
    d)`: draws a data layer on the zoomed inset. None when there is no inset
    or it can't be drawn (a figure never fails for it)."""
    o = options(opts)
    kind = o.get("kind", "none")
    if kind not in ("locator", "zoom"):
        return None
    import cartopy.crs as ccrs
    from esdtools.core import map_bridge as mb
    from esdtools.export import camera
    pj, cg = mb.load()
    corner = o.get("corner") if o.get("corner") in CORNERS else "lower left"
    size = min(SIZE_MAX, max(SIZE_MIN, float(o.get("size") or 0.3)))
    color = str(o.get("color") or "#D7263D")
    width = max(0.2, min(6.0, float(o.get("width") or 1.5)))
    dx, dy = _shift(o, "dx"), _shift(o, "dy")
    shade = o.get("shade") if str(o.get("shade") or "").startswith("#") else None
    alpha = max(0.0, min(1.0, float(o.get("shade_alpha") if o.get("shade_alpha") is not None
                                    else 0.25)))
    try:
        ax.apply_aspect()
    except Exception:                          # noqa: BLE001
        pass
    if kind == "locator":
        lon, lat = camera.center_of(state)
        state2 = _quiet(camera.as_globe(state, tilt=max(-60.0, min(60.0, lat))), o)
        state2["params"]["central_longitude"] = camera.wrap(lon)
        crs2 = pj.build_cached(state2["projection"], state2["params"])
        ax2 = fig.add_axes(_rect(fig, ax, corner, size, 1.0, dx, dy), projection=crs2)
        _features(ax2, cg.normalize(state2), crs2)
        ax2.set_global()
        _gridlines(ax2, o, state.get("content"))
        xs, ys = _outline_xy(ax, crs)
        if xs.size > 2 and shade:
            ax2.fill(np.append(xs, xs[0]), np.append(ys, ys[0]), facecolor=shade,
                     alpha=alpha, edgecolor="none", transform=ccrs.Geodetic(), zorder=49)
        if xs.size > 2:
            ax2.plot(np.append(xs, xs[0]), np.append(ys, ys[0]), color=color,
                     linewidth=width, transform=ccrs.Geodetic(), zorder=50)
    else:
        box = _box(o)
        if box is None:
            return None
        lon0, lon1, lat0, lat1 = box
        mid = (lon0 + lon1) / 2.0
        crs2 = ccrs.PlateCarree(central_longitude=camera.wrap(mid))
        # As wide as the box is, at its middle latitude (a degree of longitude
        # shrinks towards the poles), within 1 : 3 either way.
        aspect = (lon1 - lon0) * np.cos(np.radians((lat0 + lat1) / 2.0)) / (lat1 - lat0)
        aspect = float(min(3.0, max(1.0 / 3.0, aspect)))
        ax2 = fig.add_axes(_rect(fig, ax, corner, size, aspect, dx, dy), projection=crs2)
        state2 = _quiet(copy.deepcopy(state), o)
        state2.update(projection="PlateCarree", params={"central_longitude": camera.wrap(mid)},
                      zoom=1.0, ox=0.0, oy=0.0)
        _features(ax2, cg.normalize(state2), crs2)
        tr = ccrs.PlateCarree()
        if draw_layer is not None:
            for d in layers:
                try:
                    draw_layer(ax2, d, tr)
                except Exception:              # noqa: BLE001 - the inset, not the figure
                    continue
        ax2.set_extent([lon0, lon1, lat0, lat1], crs=tr)
        _gridlines(ax2, o, state.get("content"))
        if o.get("show_box", True):
            t = np.linspace(0.0, 1.0, 50)
            bx = np.concatenate([lon0 + (lon1 - lon0) * t, np.full(50, lon1),
                                 lon1 - (lon1 - lon0) * t, np.full(50, lon0)])
            by = np.concatenate([np.full(50, lat0), lat0 + (lat1 - lat0) * t,
                                 np.full(50, lat1), lat1 - (lat1 - lat0) * t])
            xlim, ylim = ax.get_xlim(), ax.get_ylim()
            if shade:
                ax.fill(bx, by, facecolor=shade, alpha=alpha, edgecolor="none",
                        transform=tr, zorder=59)
            ax.plot(bx, by, color=color, linewidth=width, transform=tr, zorder=60)
            ax.set_xlim(xlim)
            ax.set_ylim(ylim)
    try:
        frame = ax2.spines["geo"]
        frame.set_edgecolor(color)
        frame.set_linewidth(width)
    except (KeyError, AttributeError):
        pass
    ax2.set_zorder(ax.get_zorder() + 5)
    ax2._cp_inset = True
    return ax2
