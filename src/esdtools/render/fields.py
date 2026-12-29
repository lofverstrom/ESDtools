"""
fields.py

Filled, gridded and contour layers: drawing them, hatching and masked
fills over them, and contour labels.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import math
import warnings

# A log scale leaves values at or below 0 out, as it should (they have no
# place on it): matplotlib says so on every drawing, which is noise here.
warnings.filterwarnings("ignore", message=r"Log scale: values of z <= 0 have been masked")
# A spread (standard deviation) of a column with no values, or only one (a
# point over land in an ocean file): numpy gives NaN, as wanted, and says
# "Degrees of freedom <= 0 for slice" on the terminal each time. Only that
# message is hidden; the result is shown as missing.
warnings.filterwarnings("ignore", message=r"Degrees of freedom <= 0 for slice",
                        category=RuntimeWarning)
# Cartopy cuts contours and coastlines at the map's edge with shapely; points
# beyond a projection's edge are NaN or infinite there, and shapely says
# "invalid value encountered in create_collection" for each (most on Apple
# silicon: https://github.com/shapely/shapely/issues/2045). The map is drawn
# right; only that message, from shapely, is hidden.
warnings.filterwarnings("ignore", message=r"invalid value encountered in create_collection",
                        category=RuntimeWarning, module=r"shapely")
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.core import mesh
from esdtools.render.defaults import (
    clamped, CONTINUOUS_STEPS, DEFAULTS, HATCH_PATTERNS, HATCH_RULES, ZORDER_OVER_FILL,
    ZORDER_UNDER_FILL,
)
from esdtools.render.layer_data import LayerData
from esdtools.render.levels import (
    contour_levels, field_levels, make_cmap, make_norm, ticks_in_range, typed_ticks,
)
from esdtools.render.grids import (
    _Axes, _cells, _cyclic, _is_proj_error, _masked_grid, contour_on_map,
    drop_new_collections, is_cyclic, _map_center, _mesh_projector, _plate_carree_image,
    _projected_grid, _tkw,
    _triangles, as_projected_grid,
)
from esdtools.render.recording import _rec
from esdtools.render.colorbars import _Bar, _bar_for, one_color, shaded


def layer_zorder(kind: str, s: Dict[str, Any]) -> float:
    """Where a layer is drawn: above or under the land and ocean fills, or
    where its "On top" / "At the bottom" puts it (draw_order)."""
    if s.get("_zorder") is not None:
        return float(s["_zorder"])
    return kind_zorder(kind, s)


def kind_zorder(kind: str, s: Dict[str, Any]) -> float:
    """Where a layer's kind puts it: above or under the land and ocean fills."""
    above = s.get("above_fill", DEFAULTS.get(kind, {}).get("above_fill", kind in ("contour",
                                                                                   "vector")))
    return (ZORDER_OVER_FILL if above else ZORDER_UNDER_FILL)[kind]


#: Between two layers put on top (or at the bottom): more than a layer's own
#: parts are spread over (its hatching, missing-data color: ±0.003).
ORDER_STEP = 0.02


def draw_order(layers):
    """The layers, each with the place it is drawn at (settings "_zorder")
    when any of them is set "On top" or "At the bottom" (draw_order): those
    over (or under) every layer left to its kind, in the list's order among
    themselves, and never lower (or higher) than their kind's own place, so
    an arrow layer at the bottom isn't pushed under the land. Copies: the
    layers given stay as they are. The layers themselves when none is set."""
    import copy as _copy
    kinds = ("filled", "gridded", "contour", "vector")
    on_map = [d for d in layers if d.kind in kinds]
    modes = {id(d): _order_mode(d) for d in on_map}
    if all(m == "auto" for m in modes.values()):
        return list(layers)
    own = {id(d): kind_zorder(d.kind, d.settings or {}) for d in on_map}
    auto = [own[id(d)] for d in on_map if modes[id(d)] == "auto"] or list(own.values())
    top_from, bottom_from = max(auto), min(auto)
    tops = [d for d in on_map if modes[id(d)] == "top"]
    bottoms = [d for d in on_map if modes[id(d)] == "bottom"]
    # Put in place by hand (the Drawing order card's stack): its own place.
    places = {id(d): float(d.settings["draw_z"]) for d in on_map if modes[id(d)] == "manual"}
    for k, d in enumerate(tops):
        places[id(d)] = max(own[id(d)], top_from + ORDER_STEP * (k + 1))
    for k, d in enumerate(bottoms):
        places[id(d)] = min(own[id(d)], bottom_from - ORDER_STEP * (len(bottoms) - k))
    out = []
    for d in layers:
        place = places.get(id(d))
        if place is not None:
            d = _copy.copy(d)
            d.settings = dict(d.settings, _zorder=round(place, 4))
        out.append(d)
    return out


def _order_mode(d) -> str:
    s = d.settings or {}
    mode = s.get("draw_order") or "auto"
    if mode == "manual" and s.get("draw_z") is None:
        return "auto"                         # (no place yet: where its kind goes)
    return mode


#: The kinds of layer drawn on the map (and so in its stack).
MAP_KINDS = ("filled", "gridded", "contour", "vector")
#: The least gap between two layers placed by hand (more than a layer's own
#: parts are spread over: ±0.003).
MANUAL_GAP = 0.005


def stack(layers) -> list:
    """The layers on the map from the top down, as they are drawn: their
    positions in `layers`. Equal places are drawn in the list's order (the
    later one over)."""
    placed = draw_order(layers)
    order = [(layer_zorder(d.kind, d.settings or {}), k) for k, d in enumerate(placed)
             if d.kind in MAP_KINDS]
    return [k for _z, k in sorted(order, reverse=True)]


def manual_places(layers, top_down) -> dict:
    """Places for the layers (positions in `layers`) stacked as `top_down`
    says: the places they have now, handed out from the bottom up in the
    new order, each at least MANUAL_GAP above the one under it. So the
    layers stay near where their kinds go (over or under the land and ocean
    fills), and only their order among themselves changes."""
    placed = draw_order(layers)
    zs = sorted(layer_zorder(placed[k].kind, placed[k].settings or {}) for k in top_down)
    out, last = {}, None
    for z, k in zip(zs, reversed(list(top_down)), strict=True):
        z = z if last is None else max(z, last + MANUAL_GAP)
        out[k] = round(z, 4)
        last = z
    return out


def hatch_mask(z, rule: str, value=None, value2=None):
    """1.0 where the data meets the rule, 0.0 elsewhere: a field to contour
    at 0.5 (see fill_mask). Missing points count only for rule "missing".
    Returns None when the rule needs a value that isn't set."""
    import numpy as np
    z = np.ma.filled(np.ma.masked_invalid(np.ma.asarray(z, dtype=float)), np.nan)
    nan = ~np.isfinite(z)
    if rule == "missing":
        return nan.astype(float)
    if value is None or (rule in ("between", "outside") and value2 is None):
        return None
    lo, hi = float(value), float(value if value2 is None else value2)
    lo, hi = min(lo, hi), max(lo, hi)
    with np.errstate(invalid="ignore"):
        if rule == "above":
            hit = z > float(value)
        elif rule == "below":
            hit = z < float(value)
        elif rule == "between":
            hit = (z >= lo) & (z <= hi)
        else:                                  # outside
            hit = (z < lo) | (z > hi)
    return np.where(hit & ~nan, 1.0, 0.0)


def fill_mask(ax, contourf, args, level=0.5, pattern=None, color="#1B2638", width=0.8,
              face=None, face_alpha=1.0, zorder=2.0, **kw):
    """Hatch and/or shade where a 0/1 mask is 1, by filling it above `level`.

    `contourf` is the contouring method to use and `args` what it takes
    before the mask values' end, e.g. (Axes.contourf, (x, y, mask)) or
    (Axes.tricontourf, (triangulation, mask_values)). The hatch lines take
    `color` and `width`; `face` (or None) shades under them."""
    import matplotlib as mpl
    import matplotlib.colors as mcolors
    from matplotlib.collections import Collection
    fill = mcolors.to_rgba(face, face_alpha) if face else (0, 0, 0, 0)
    with mpl.rc_context({"hatch.linewidth": width, "hatch.color": color}):
        cs = contourf(ax, *args, levels=[level, 1.5], colors=[fill],
                      hatches=[pattern or None], zorder=zorder, **kw)
    parts = [cs] if isinstance(cs, Collection) else list(getattr(cs, "collections", []))
    for part in parts:
        part.set_edgecolor(color)              # the hatch lines take the edge color
        part.set_linewidth(0)                  # but no outline is drawn
        if hasattr(part, "set_hatch_linewidth"):
            part.set_hatch_linewidth(width)
    return cs


def hatch_spec(s: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The layer's hatching, checked, or None when it has none."""
    if not s.get("hatch"):
        return None
    rule = s.get("hatch_rule") if s.get("hatch_rule") in HATCH_RULES else "above"

    def num(key):
        try:
            v = float(s.get(key))
        except (TypeError, ValueError):
            return None
        return v if math.isfinite(v) else None

    codes = [c for _g, c in HATCH_PATTERNS]
    pattern = s.get("hatch_pattern") if s.get("hatch_pattern") in codes else "/"
    try:
        density = max(1, min(6, int(s.get("hatch_density") or 3)))
    except (TypeError, ValueError):
        density = 3
    width = num("hatch_width")
    alpha = num("hatch_face_alpha")
    return {"rule": rule, "value": num("hatch_value"), "value2": num("hatch_value2"),
            "pattern": pattern * density, "color": s.get("hatch_color") or "#1B2638",
            "width": 0.8 if width is None else max(0.1, min(5.0, width)),
            "face": s.get("hatch_face") or None,
            "face_alpha": 0.3 if alpha is None else max(0.0, min(1.0, alpha))}


def _draw_mask(ax, d: LayerData, tr, cyclic: bool, mask, level: float, style, zorder):
    """fill_mask for a layer's own grid: on its mesh, on the map's projected
    grid, or in longitude/latitude."""
    if d.grid in ("curvilinear", "unstructured"):
        import cartopy.crs as ccrs
        crs = ax.projection
        m = mesh.get_mesh(d.mesh_cache, d.lon, d.lat, _map_center(crs), cyclic)
        geo = ccrs.PlateCarree()
        project = _mesh_projector(m, crs, geo)
        x0, x1 = crs.x_limits
        tri, vals = mesh.triangulation(m, mask, project, max_extent=abs(x1 - x0) * 0.5)
        if tri is None:
            return None                        # none of it on this map
        return fill_mask(ax, _Axes.tricontourf, (tri, vals), level, zorder=zorder, **style)
    grid = _projected_grid(ax, tr, d.lon, d.lat, mask, cyclic)
    if grid is not None:
        return fill_mask(ax, _Axes.contourf, grid, level, zorder=zorder, **style)
    lon, f = _cyclic(d.lon, mask, force=cyclic)
    lat = _cyclic(d.lon, d.lat, force=cyclic)[1] if np.ndim(d.lat) == 2 else d.lat
    before = list(getattr(ax, "collections", []))
    try:
        return fill_mask(ax, type(ax).contourf, (lon, lat, f), level, zorder=zorder,
                         transform=tr, **style)
    except Exception as exc:                   # noqa: BLE001 - PROJ's refusal: see contour_on_map
        grid = _masked_grid(ax, tr, lon, lat, f) if _is_proj_error(exc) else None
        if grid is None:
            raise
        drop_new_collections(ax, before)
        return fill_mask(ax, _Axes.contourf, grid, level, zorder=zorder, **style)


def _draw_field_extras(ax, d: LayerData, tr, cyclic: bool, z: float, entry) -> None:
    """A filled layer's missing-data color (with its shading), and either
    kind's hatching."""
    s = d.settings
    extras = []
    if d.kind == "filled" and s.get("missing_color") and shaded(s) and not missing_fills_map(d):
        # (see-through: only where the data is missing; opaque layers have the
        # color under the whole map instead, _draw_missing_under)
        mask = hatch_mask(d.z, "missing")
        if mask is not None and mask.any():
            # Just under the layer, and reaching almost to the nearest data
            # (a low level) so no sliver of background shows between them.
            style = {"face": s["missing_color"], "face_alpha": 1.0, "pattern": None}
            _draw_mask(ax, d, tr, cyclic, mask, 0.02, style, z - 0.002)
            extras.append({"rule": "missing", "value": None, "value2": None, "level": 0.02,
                           "zorder": z - 0.002, "style": style})
    spec = hatch_spec(s)
    if spec is not None:
        mask = hatch_mask(d.z, spec["rule"], spec["value"], spec["value2"])
        if mask is not None and mask.any():
            level = 0.02 if spec["rule"] == "missing" else 0.5
            style = {k: spec[k] for k in ("pattern", "color", "width", "face", "face_alpha")}
            _draw_mask(ax, d, tr, cyclic, mask, level, style, z + 0.002)
            extras.append({"rule": spec["rule"], "value": spec["value"],
                           "value2": spec["value2"], "level": level, "zorder": z + 0.002,
                           "style": style})
    sig = significance_spec(d)
    if sig is not None:
        mask = sig.pop("mask")
        if mask.any():
            _draw_mask(ax, d, tr, cyclic, mask, 0.5, sig, z + 0.003)
            if entry is not None:
                entry["significance"] = {"words": d.sig.words, "mark": s.get("sig_mark")}
    if entry is not None:
        entry["masks"] = extras


#: Plot > Significance: dots where the anomaly is significant, or where not.
SIG_MARKS = {"significant": "Significant", "not": "Not significant"}


def significance_spec(d: LayerData) -> Optional[Dict[str, Any]]:
    """The significance dots' 0/1 mask (key "mask") and look, or None when
    the layer has no test (Pre-process > Anomaly > Significance) or the
    dots are off. Where the data is missing, nothing is marked."""
    s = d.settings
    if d.pvalue is None or d.sig is None or not s.get("sig_show", True):
        return None
    import numpy as np
    p = np.asarray(d.pvalue, dtype=float)
    z = np.ma.filled(np.ma.masked_invalid(np.ma.asarray(d.z, dtype=float)), np.nan)
    if p.shape != z.shape:
        return None
    hit = d.sig.significant(p)
    if s.get("sig_mark") == "not":
        hit = np.isfinite(p) & ~hit
    hit &= np.isfinite(z)
    codes = [c for _g, c in HATCH_PATTERNS]
    pattern = s.get("sig_pattern") if s.get("sig_pattern") in codes else "."
    try:
        density = max(1, min(6, int(s.get("sig_density") or 3)))
    except (TypeError, ValueError):
        density = 3
    try:
        width = max(0.1, min(5.0, float(s.get("sig_width") or 0.8)))
    except (TypeError, ValueError):
        width = 0.8
    return {"mask": hit.astype(float), "pattern": pattern * density,
            "color": s.get("sig_color") or "#1B2638", "width": width,
            "face": None, "face_alpha": 0.0}


def studio_boxes(spec: Any, reverse: bool, bands: int):
    """A colormap of Colormap Studio's discrete colors (its boxes), one per
    level band, when there are as many bands as boxes; None otherwise (and
    when the colormap has no boxes).

    With as many bands as boxes, each band is its box, exactly as the
    Studio showed them (Apply sets that many levels). With any other number
    of bands, the Studio's colormap is continuous like any other: the bands
    take their colors from its smooth ramp (make_cmap, 256 colors), so 30
    bands have 30 colors even when the Studio had 14 boxes. Before, they
    were picked from the Studio tab's own colors, so never more than those
    (14 boxes, or the few anchors of a ramp made from scratch). Below the
    first level: the first box; above the last: the last (the colorbar's
    end arrows).

    One listed color per band through a BoundaryNorm is borrowed from
    matplotlib's "Colormap normalizations: discrete bounds" example:
    https://matplotlib.org/stable/users/explain/colors/colormapnorms.html#discrete-bounds"""
    from matplotlib.colors import ListedColormap
    if not isinstance(spec, dict) or bands < 2:
        return None
    disc = [c for c in spec.get("discrete") or [] if isinstance(c, str)]
    if len(disc) < 2 or bands != len(disc):
        return None
    if reverse:
        disc = disc[::-1]
    cmap = ListedColormap(disc, name=str(spec.get("name") or "custom"))
    return cmap.with_extremes(under=disc[0], over=disc[-1])


#: Colors in a Colormap Studio colormap here: matplotlib's own default for a
#: continuous colormap, whatever the Studio's resolution (a smaller one would
#: make the colormap a staircase of that many colors, and cap the number of
#: color bands at it).
STUDIO_CMAP_N = 256


def end_colors(cmap, s: Dict[str, Any], single=None):
    """`cmap` with the colors chosen for values below the first level and
    above the last (the colorbar's end flags), when chosen: matplotlib's
    Colormap.with_extremes, which returns a copy
    (https://matplotlib.org/stable/api/_as_gen/matplotlib.colors.Colormap.html).
    None keeps the colormap's own; One color keeps its one color."""
    if single:
        return cmap
    extremes = {k: s[f"{k}_color"] for k in ("under", "over") if s.get(f"{k}_color")}
    return cmap.with_extremes(**extremes) if extremes else cmap


def missing_fills_map(d: LayerData) -> bool:
    """Whether the layer's Missing data color fills the whole map (or a
    Section's or Hovmöller's plot) under it: missing values and the parts the
    grid doesn't reach (round a displaced pole, beyond a regional domain)
    alike. Only for an opaque layer: under a see-through one it would tint
    the data."""
    s = d.settings
    return (bool(s.get("missing_color")) and d.kind in ("filled", "gridded")
            and float(s.get("alpha", 1.0)) >= 1.0 and shaded(s)
            and getattr(d, "view", "map") in ("map", "section"))


#: The attribute that marks a filled or gridded layer's shading (not its
#: edges, hatching or dots): Save figure can embed these as one image in a
#: PDF or SVG (draw.save, fields_as_image).
SHADED = "_cp_shaded"


def mark_shaded(m) -> None:
    """Mark what a filled or gridded layer drew as its shading. A ContourSet
    is one artist from matplotlib 3.8; before, its parts are its collections."""
    from matplotlib.artist import Artist
    parts = [m] if isinstance(m, Artist) else list(getattr(m, "collections", None) or [])
    for a in parts:
        setattr(a, SHADED, True)


def _draw_missing_under(ax, d: LayerData, z: float) -> None:
    """The Missing data color over the whole map, just under the layer: the
    layer's data covers it where there is data, so it shows wherever there
    isn't (missing values, and beyond the grid's own cells, with no gap at
    their edge). The rectangle is the axes'; Cartopy clips it to the map's
    outline (a round globe, say)."""
    from matplotlib.patches import Rectangle
    color = d.settings["missing_color"]
    ax.add_patch(Rectangle((0.0, 0.0), 1.0, 1.0, transform=ax.transAxes, facecolor=color,
                           edgecolor="none", zorder=z - 0.01))
    _rec({"call": "missing_under", "layer": d, "color": color, "zorder": z - 0.01})


def _draw_edge(ax, d: LayerData, cyclic: bool, z: float) -> None:
    """The data's outer edge (render/outline.py), just above the cells."""
    from esdtools.render.outline import draw_outline
    s = d.settings
    color, width = s["edge_color"], float(s.get("edge_width") or 1.0)
    try:
        draw_outline(ax, d.lon, d.lat, d.z, color=color, linewidth=width, zorder=z + 0.01,
                     cyclic=cyclic, centers=d.kind == "filled")
    except Exception:                          # noqa: BLE001 - the layer itself is drawn
        import traceback
        traceback.print_exc()
        return
    _rec({"call": "outline", "layer": d, "color": color, "width": width,
          "zorder": z + 0.01, "cyclic": cyclic, "centers": d.kind == "filled"})


def cell_mode(d: LayerData) -> str:
    """A gridded map layer's cells: "fill", "both" or "edges" (defaults:
    cells); always "fill" for other layers."""
    if d.kind != "gridded" or getattr(d, "view", "map") != "map":
        return "fill"
    mode = d.settings.get("cells")
    return mode if mode in ("fill", "both", "edges", "dots") else "fill"


#: The shapes a dot can take (Colormap › Grid cells › Dots): matplotlib's markers.
DOT_MARKERS = ("o", "s", "^", "D", "v", "p", "h", "*")


def dot_style(s: Dict[str, Any]) -> Dict[str, Any]:
    """A dots layer's look: its size (points across), shape, edge color and
    width (no edge at 0), from its settings, each checked."""
    try:
        size = max(1.0, min(40.0, float(s.get("dot_size") or 8.0)))
    except (TypeError, ValueError):
        size = 8.0
    marker = s.get("dot_marker") if s.get("dot_marker") in DOT_MARKERS else "o"
    try:
        width = max(0.0, min(5.0, float(s.get("cell_width") or 0.0)))
    except (TypeError, ValueError):
        width = 0.4
    edge = s.get("cell_color") or "#333333"
    if edge == "none":
        width = 0.0
    return {"size": size, "marker": marker, "edge": edge if width > 0 else "none",
            "width": width}


def dot_points(d: LayerData):
    """(lon, lat, values) of every point of a layer: a station's, an
    unstructured cell's centre, or each grid cell's centre; all 1-D."""
    z = np.asarray(d.z, dtype=float)
    lon, lat = np.asarray(d.lon, dtype=float), np.asarray(d.lat, dtype=float)
    if lon.ndim == 1 and lat.ndim == 1 and z.ndim == 2 and z.shape == (lat.size, lon.size):
        lon, lat = np.meshgrid(lon, lat)
    return lon.ravel(), lat.ravel(), z.ravel()


#: Labels by dots: at most this many (the largest dots first).
DOT_LABELS_MAX = 300
#: A label's offset from its dot (points), and the four places tried.
DOT_LABEL_GAP = 2.0
DOT_LABEL_PLACES = (("left", "center", 1, 0), ("right", "center", -1, 0),
                    ("center", "bottom", 0, 1), ("center", "top", 0, -1))


def _dot_float(s: Dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
    try:
        return max(lo, min(hi, float(s.get(key, default))))
    except (TypeError, ValueError):
        return default


def dot_keep(d: LayerData) -> Optional[np.ndarray]:
    """Show only: the points whose filter variable passes (raveled), or None."""
    s = d.settings
    f = getattr(d, "dot_filter_values", None)
    if not s.get("dot_filter_var") or f is None:
        return None
    f = np.asarray(f, dtype=float).ravel()
    value = _dot_float(s, "dot_filter_value", 0.0, -1e30, 1e30)
    with np.errstate(invalid="ignore"):
        return f <= value if s.get("dot_filter_op") == "<=" else f >= value


def dot_size_range(d: LayerData) -> Optional[Tuple[float, float]]:
    """(lowest, highest) of the size variable over the whole layer (a dot keeps
    its size as the map is zoomed), or None."""
    whole = getattr(d, "full", None) or d
    v = getattr(whole, "dot_size_values", None)
    if v is None or not d.settings.get("dot_size_var"):
        return None
    v = np.asarray(v, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return None
    return float(v.min()), float(v.max())


def dot_diameters(values, lo: float, hi: float, dmin: float, dmax: float) -> np.ndarray:
    """Each dot's diameter (points): its area grows with the value, from dmin
    at the lowest to dmax at the highest (a bubble map's usual scaling)."""
    v = np.asarray(values, dtype=float)
    frac = np.clip((v - lo) / (hi - lo), 0.0, 1.0) if hi > lo else np.full(v.shape, 0.5)
    return np.sqrt(dmin ** 2 + frac * (dmax ** 2 - dmin ** 2))


def nice_sizes(lo: float, hi: float) -> List[float]:
    """Three round values for the size key, from lo to hi."""
    from matplotlib.ticker import MaxNLocator
    if not hi > lo:
        return [lo]
    ticks = [t for t in MaxNLocator(4).tick_values(lo, hi) if lo <= t <= hi]
    if len(ticks) >= 3:
        ticks = [ticks[0], ticks[len(ticks) // 2], ticks[-1]]
    return ticks or [lo, hi]


def _label_text(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not np.isfinite(f):
        return ""
    a = abs(f)
    return f"{f:.3g}" if a >= 1000 or (0 < a < 0.01) else f"{f:.2f}".rstrip("0").rstrip(".")


def place_dot_labels(ax, lon, lat, texts, diam, tr, font_pt: float,
                     most: int = DOT_LABELS_MAX) -> List[Dict[str, Any]]:
    """Where each label goes beside its dot (four places tried, the first
    free one taken), the largest dots first; a label that would cover another
    label or a dot is left out. Returns [{lon, lat, text, ha, va, dx, dy}]
    (dx, dy: the offset in points)."""
    fig = ax.figure
    try:
        ax.apply_aspect()                     # (the map's final place on the figure)
    except Exception:                          # noqa: BLE001
        pass
    px = fig.dpi / 72.0
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    try:
        if tr is not None and hasattr(ax, "projection"):
            xy = ax.projection.transform_points(tr, lon, lat)[:, :2]
        else:
            xy = np.column_stack([lon, lat])
        xy = ax.transData.transform(xy)
    except Exception:                          # noqa: BLE001 - no labels then
        return []
    box = ax.get_window_extent()
    seen = np.isfinite(xy).all(axis=1) & (xy[:, 0] >= box.x0) & (xy[:, 0] <= box.x1) \
        & (xy[:, 1] >= box.y0) & (xy[:, 1] <= box.y1)
    r = np.asarray(diam, float) * px / 2.0
    dots = [(x - rr, y - rr, x + rr, y + rr) for (x, y), rr, ok in zip(xy, r, seen,
                                                                        strict=True) if ok]
    placed: List[Tuple[float, float, float, float]] = []
    out: List[Dict[str, Any]] = []
    gap = DOT_LABEL_GAP * px
    pad = 1.0                                  # (pixels round each label: never touching)
    from matplotlib.font_manager import FontProperties
    prop = FontProperties(size=font_pt)
    try:
        renderer = fig.canvas.get_renderer()
    except Exception:                          # noqa: BLE001 - estimated then
        renderer = None

    def extent(text: str) -> Tuple[float, float]:
        """The label's width and height in pixels, as it will be drawn."""
        if renderer is not None:
            try:
                # Measured as matplotlib will draw it (its line height included).
                from matplotlib.text import Text
                probe = Text(0, 0, text, fontproperties=prop)
                probe.set_figure(fig)
                bb = probe.get_window_extent(renderer)
                return bb.width + 2 * pad, bb.height + 2 * pad
            except Exception:                  # noqa: BLE001
                pass
        return len(text) * font_pt * px * 0.62 + 2 * pad, font_pt * px * 1.3 + 2 * pad
    for i in np.argsort(-np.asarray(diam, float), kind="stable"):
        if len(out) >= most or not seen[i] or not texts[i]:
            continue
        w, h = extent(str(texts[i]))
        x, y, rr = xy[i, 0], xy[i, 1], r[i]
        for ha, va, sx, sy in DOT_LABEL_PLACES:
            cx = x + sx * (rr + gap + w / 2)
            cy = y + sy * (rr + gap + h / 2)
            b = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            if b[0] < box.x0 or b[2] > box.x1 or b[1] < box.y0 or b[3] > box.y1:
                continue
            hits = any(b[0] < q[2] and q[0] < b[2] and b[1] < q[3] and q[1] < b[3]
                       for q in placed)
            if not hits:
                hits = any(b[0] < q[2] and q[0] < b[2] and b[1] < q[3] and q[1] < b[3]
                           for q in dots if not (q[0] <= x <= q[2] and q[1] <= y <= q[3]))
            if hits:
                continue
            placed.append(b)
            out.append({"lon": float(lon[i]), "lat": float(lat[i]), "text": str(texts[i]),
                        "ha": ha, "va": va,
                        "dx": float(sx * (rr / px + DOT_LABEL_GAP)),
                        "dy": float(sy * (rr / px + DOT_LABEL_GAP))})
            break
    return out


def _draw_dots(ax, d: LayerData, tr, cmap, norm, alpha: float, z: float):
    """Colormap › Grid cells › Dots: a dot of its value's color at each point
    (a station); a point with no value in Missing data's color, if set. The
    dots sized by another variable (with a key of sizes), only those another
    variable lets through, and labels beside them, if the settings say so.
    Returns (the dots, what a script needs to draw them the same)."""
    s = d.settings
    st = dot_style(s)
    lon, lat, vals = dot_points(d)
    extra: Dict[str, Any] = {}
    ok = np.isfinite(vals) & np.isfinite(lon) & np.isfinite(lat)
    keep = dot_keep(d)
    if keep is not None and keep.shape == ok.shape:
        ok &= keep
        extra["filter"] = {"var": s.get("dot_filter_var"),
                           "op": "<=" if s.get("dot_filter_op") == "<=" else ">=",
                           "value": _dot_float(s, "dot_filter_value", 0.0, -1e30, 1e30)}
    diam = np.full(vals.shape, st["size"])
    rng = dot_size_range(d)
    sizes = getattr(d, "dot_size_values", None)
    if rng is not None and sizes is not None and np.size(sizes) == vals.size:
        dmin = _dot_float(s, "dot_size_min", 4.0, 1.0, 60.0)
        dmax = max(dmin, _dot_float(s, "dot_size_max", 20.0, 1.0, 80.0))
        sv = np.asarray(sizes, dtype=float).ravel()
        ok &= np.isfinite(sv)
        diam = dot_diameters(sv, rng[0], rng[1], dmin, dmax)
        extra["size"] = {"var": s.get("dot_size_var"), "lo": rng[0], "hi": rng[1],
                         "min": dmin, "max": dmax, "label": getattr(d, "dot_size_label", ""),
                         "key": bool(s.get("dot_size_legend", True))}
    kw = dict(marker=st["marker"], edgecolors=st["edge"], linewidths=st["width"],
              alpha=alpha, **_tkw(tr))
    missing = s.get("missing_color")
    gone = ~np.isfinite(vals) & np.isfinite(lon) & np.isfinite(lat)
    if keep is not None and keep.shape == gone.shape:
        gone &= keep
    if missing and gone.any():
        ax.scatter(lon[gone], lat[gone], s=diam[gone] ** 2, color=missing, zorder=z - 0.01,
                   **kw)
    # The biggest dots first, so small ones sit on top and stay in sight.
    order = np.argsort(-diam[ok], kind="stable")
    m = ax.scatter(lon[ok][order], lat[ok][order], c=vals[ok][order],
                   s=diam[ok][order] ** 2, cmap=cmap, norm=norm, zorder=z, **kw)
    m._cp_dots = True                          # (the legend and colorbar take it as a field)
    if "size" in extra and s.get("dot_size_legend", True):
        _dot_size_key(ax, extra["size"], st, z)
    how = s.get("dot_labels", "off")
    if how in ("names", "values"):
        if how == "names":
            names = getattr(d, "dot_names", None)
            texts = (np.asarray(names).astype(str).ravel()
                     if names is not None and np.size(names) == vals.size else None)
        else:
            texts = np.array([_label_text(v) for v in vals])
        if texts is not None:
            font = _dot_float(s, "dot_label_size", 8.0, 4.0, 30.0)
            labels = place_dot_labels(ax, lon[ok], lat[ok], texts[ok], diam[ok], tr, font)
            color = s.get("dot_label_color") or "#1B2638"
            for lab in labels:
                ax.annotate(lab["text"], (lab["lon"], lab["lat"]),
                            xycoords=tr._as_mpl_transform(ax) if tr is not None and
                            hasattr(tr, "_as_mpl_transform") else "data",
                            xytext=(lab["dx"], lab["dy"]), textcoords="offset points",
                            ha=lab["ha"], va=lab["va"], fontsize=font, color=color,
                            zorder=z + 0.02, annotation_clip=True)
            extra["labels"] = {"items": labels, "size": font, "color": color}
        elif how == "names":
            d.dot_note = d.dot_note or "the points have no names to label them with"
    return m, extra


def _dot_size_key(ax, size: Dict[str, Any], st: Dict[str, Any], z: float) -> None:
    """A key of the dots' sizes in the map's lower left corner: three round
    values and their dots, titled by the variable."""
    from matplotlib.lines import Line2D
    values = nice_sizes(size["lo"], size["hi"])
    handles = []
    for v in values:
        dm_ = float(dot_diameters([v], size["lo"], size["hi"], size["min"], size["max"])[0])
        handles.append(Line2D([], [], linestyle="none", marker=st["marker"],
                              markersize=dm_, markerfacecolor="#BFC6D1",
                              markeredgecolor="#4B5B73", markeredgewidth=0.8,
                              label=_label_text(v)))
    key = ax.legend(handles=handles, title=size.get("label") or size.get("var"),
                    loc="lower left", frameon=True, framealpha=0.85, fontsize=8,
                    title_fontsize=8, labelspacing=max(0.6, size["max"] / 28.0),
                    borderpad=0.6, handletextpad=0.8)
    key.set_zorder(z + 0.05)
    key._cp_size_key = True
    ax.add_artist(key)                          # (the layers' own legend can come after)


def _cells_known(d: LayerData) -> bool:
    """An unstructured layer whose cells' corners are known (render/cells.py)."""
    try:
        from esdtools.render.cells import has_corners
        return has_corners(d)
    except Exception:                          # noqa: BLE001
        return False


def _draw_cell_edges(ax, d: LayerData, cyclic: bool, z: float) -> None:
    """Each grid cell outlined (Colormap card › Grid cells): the cells' sides
    (outline.draw_cells), or on an unstructured mesh, which has no cell
    outlines in its file, the triangles between its points."""
    s = d.settings
    color = s.get("cell_color") or "#333333"
    try:
        width = max(0.05, min(5.0, float(s.get("cell_width") or 0.4)))
    except (TypeError, ValueError):
        width = 0.4
    try:
        if d.grid == "unstructured" and _cells_known(d):
            from esdtools.render import cells as _mesh_cells
            _mesh_cells.draw_edges(ax, d, color, width, z + 0.02, every=cell_mode(d) == "edges")
        elif d.grid == "unstructured":
            from matplotlib.axes import Axes
            tri, _vals = _triangles(ax, d, cyclic)
            if tri is not None:
                Axes.triplot(ax, tri, color=color, linewidth=width, zorder=z + 0.02)
        else:
            from esdtools.render.outline import draw_cells
            # Edges only: the whole grid, the cells without data (land, for
            # an ocean model) too; with colors, the cells that have them.
            draw_cells(ax, d.lon, d.lat, d.z, color=color, linewidth=width,
                       zorder=z + 0.02, cyclic=cyclic, every=cell_mode(d) == "edges")
    except Exception:                          # noqa: BLE001 - the layer itself is drawn
        import traceback
        traceback.print_exc()


def _draw_field(ax, d: LayerData, tr) -> Optional[_Bar]:
    from matplotlib.colors import BoundaryNorm, ListedColormap

    s = d.settings
    z = layer_zorder(d.kind, s)
    cmap = make_cmap(s.get("cmap"), bool(s.get("reverse")))
    if d.kind == "gridded" and s.get("missing_color"):
        # with_extremes returns a copy: make_cmap can hand back a shared,
        # registry-wide colormap object (e.g. "viridis" itself), and setting
        # its bad color in place would recolor missing data everywhere else
        # that colormap is used too, not just this layer.
        cmap = cmap.with_extremes(bad=s["missing_color"])
    alpha = float(s.get("alpha", 1.0))
    ref = d.whole.z
    levels, ticks, extend = field_levels(d)
    scaling = s.get("norm", "linear")
    if scaling == "boundary":
        # matplotlib's BoundaryNorm: the levels are the boundaries, and each
        # band gets an equal step of the colormap however wide it is.
        norm = BoundaryNorm(levels, ncolors=cmap.N, extend=extend)
    else:
        norm = make_norm(s, float(levels[0]), float(levels[-1]), ref)
    if scaling in ("log", "symlog") and ticks is None and s.get("cbar_style") != "continuous":
        # Label the level edges themselves (every other one when crowded).
        step = max(1, int(math.ceil(len(levels) / 10)))
        ticks = np.asarray(levels)[::step]
    continuous = s.get("cbar_style") == "continuous" and scaling != "boundary"
    # Colormap Studio's boxes (its discrete colors), drawn as they are: one
    # box per level band, not the smooth ramp sampled at the bands' middles.
    boxes = studio_boxes(s.get("cmap"), bool(s.get("reverse")), len(levels) - 1)
    if boxes is not None and not continuous:
        cmap = boxes
        if d.kind == "gridded" and s.get("missing_color"):
            cmap = cmap.with_extremes(bad=s["missing_color"])
        cmap._cp_boxes = True                  # (written out as such: export_code)
        norm = BoundaryNorm(levels, ncolors=cmap.N)
    single = one_color(s)
    if single:
        # One color for every value: a one-color colormap over the data's
        # range, the same color below and above it (and so for every number;
        # missing data stays empty). Written out as such by export_code.
        cmap = ListedColormap([single], name="one color").with_extremes(under=single,
                                                                          over=single)
        if d.kind == "gridded" and s.get("missing_color"):
            cmap = cmap.with_extremes(bad=s["missing_color"])
        cmap._cp_boxes = True
        levels = np.array([float(levels[0]), float(levels[-1])])
        if not levels[1] > levels[0]:
            levels = np.array([levels[0] - 0.5, levels[0] + 0.5])
        norm = BoundaryNorm(levels, ncolors=1)
        extend, continuous, ticks = "both", False, None
        boxes = cmap                           # (its own colors: not banded again below)
    cmap = end_colors(cmap, s, single)
    if missing_fills_map(d):
        _draw_missing_under(ax, d, z)
    cyclic = is_cyclic(d)
    if not shaded(s):
        # Shading off: only the hatching (and no colorbar).
        entry = _rec({"call": d.kind, "layer": d, "levels": np.asarray(levels), "cmap": cmap,
                      "norm": norm, "extend": extend, "alpha": alpha, "zorder": z,
                      "cyclic": cyclic, "shading": False})
        if cell_mode(d) == "edges":
            _draw_cell_edges(ax, d, cyclic, z)  # the grid itself, no colors
        try:
            _draw_field_extras(ax, d, tr, cyclic, z, entry)
        except Exception:                      # noqa: BLE001 - nothing else to draw
            import traceback
            traceback.print_exc()
        return None
    if d.kind == "filled":
        if continuous:
            fine = (np.geomspace if scaling == "log" else np.linspace)
            drawn = fine(levels[0], levels[-1], CONTINUOUS_STEPS + 1)
        else:
            drawn = levels
        grid = as_projected_grid(ax, d, cyclic) if d.grid == "curvilinear" else None
        if grid is not None:
            # A regional curvilinear grid: contoured on the grid itself.
            m = _Axes.contourf(ax, *grid, levels=drawn, cmap=cmap, norm=norm,
                               extend=extend, alpha=alpha, zorder=z)
        elif d.grid in ("curvilinear", "unstructured"):
            tri, vals = _triangles(ax, d, cyclic)
            if tri is None:
                return None                    # none of it on this map
            m = _Axes.tricontourf(ax, tri, vals, levels=drawn, cmap=cmap, norm=norm,
                                  extend=extend, alpha=alpha, zorder=z)
        else:
            grid = _projected_grid(ax, tr, d.lon, d.lat, d.z, cyclic)
            if grid is not None:                # quick: contoured on the map itself
                m = _Axes.contourf(ax, *grid, levels=drawn, cmap=cmap, norm=norm,
                                   extend=extend, alpha=alpha, zorder=z)
            else:
                lon, f = _cyclic(d.lon, d.z, force=cyclic)
                m = contour_on_map(ax, tr, "contourf", lon, d.lat, f, levels=drawn, cmap=cmap,
                                   norm=norm, extend=extend, alpha=alpha, zorder=z)
        mark_shaded(m)
        entry = _rec({"call": "filled", "layer": d, "levels": np.asarray(drawn), "cmap": cmap,
                      "norm": norm, "extend": extend, "alpha": alpha, "zorder": z,
                      "cyclic": cyclic})
        if continuous and ticks is None and s.get("range") == "manual" and len(levels) <= 25:
            ticks = levels
        if s.get("edge_color") and d.grid != "unstructured":
            _draw_edge(ax, d, cyclic, z)       # the filled area's edge (outline.py)
    else:
        if continuous:
            if ticks is None and s.get("range") == "manual" and len(levels) <= 25:
                ticks = levels
        elif boxes is not None:
            pass                               # Colormap Studio's boxes, set above
        elif scaling in ("linear", "boundary"):
            norm = BoundaryNorm(levels, ncolors=cmap.N, extend=extend)
        else:
            # One flat color per level band, each the colormap at the band's
            # middle through the chosen scaling.
            mids = (np.asarray(levels[:-1]) + np.asarray(levels[1:])) / 2.0
            if scaling == "log":
                mids = np.sqrt(np.asarray(levels[:-1]) * np.asarray(levels[1:]))
            # Colormap.with_extremes: a copy with the end and missing colors
            # (set_under/set_over/set_bad are to be deprecated in matplotlib).
            banded = ListedColormap(cmap(norm(mids))).with_extremes(
                under=cmap(0.0), over=cmap(1.0), bad=cmap(np.nan))
            cmap = end_colors(banded, s, single)
            norm = BoundaryNorm(levels, ncolors=len(mids))
        dots = cell_mode(d) == "dots"
        if dots:
            # A dot at each point (stations): Colormap › Grid cells › Dots.
            m, dot_extra = _draw_dots(ax, d, tr, cmap, norm, alpha, z)
        elif d.grid == "unstructured" and _cells_known(d):
            # The cells' corners known (a grid file, or the data's own): each
            # cell drawn as itself (render/cells.py).
            from esdtools.render import cells as _mesh_cells
            m = _mesh_cells.draw(ax, d, cmap, norm, alpha, z)
            if m is None:
                return None
        elif d.grid == "unstructured":
            # No cell outlines in the file, so each triangle between three
            # cell centres takes their mean: the closest thing to "gridded".
            tri, vals = _triangles(ax, d, cyclic)
            if tri is None:
                return None
            m = _Axes.tripcolor(ax, tri, facecolors=mesh.face_values(tri, vals), cmap=cmap,
                               norm=norm, alpha=alpha, zorder=z)
        elif d.grid == "curvilinear" or np.ndim(d.lon) == 2:
            # Each cell drawn as itself (two triangles in its own color), cut
            # at the map's seam like the filled layers. Cartopy's pcolormesh
            # can't be trusted here: cells whose corners it finds far apart on
            # the map (a row running 359 -> 0, or across the map's edge) are
            # taken out and redrawn separately, which needs the colormap's
            # missing-data color to be transparent, and goes wrong otherwise.
            tri, faces = _cells(ax, d, cyclic)
            m = _Axes.tripcolor(ax, tri, facecolors=faces, cmap=cmap, norm=norm,
                               alpha=alpha, zorder=z)
        else:
            image = _plate_carree_image(ax, d.lon, d.lat, d.z, cyclic)
            if image is not None:               # quick: exact cells, as a picture
                f, extent = image
                # (the map's own aspect is passed on: imshow would otherwise set one)
                m = _Axes.imshow(ax, np.ma.masked_invalid(f), extent=extent, origin="lower",
                                 interpolation="nearest", aspect=ax.get_aspect(), cmap=cmap,
                                 norm=norm, alpha=alpha, zorder=z)
            else:
                lon, f = _cyclic(d.lon, d.z, force=cyclic)
                lat = _cyclic(d.lon, d.lat, force=cyclic)[1] if np.ndim(d.lat) == 2 else d.lat
                m = ax.pcolormesh(lon, lat, f, shading="auto", cmap=cmap, norm=norm,
                                  alpha=alpha, zorder=z, **_tkw(tr))
        mark_shaded(m)
        entry = _rec({"call": "gridded", "layer": d, "cmap": cmap, "norm": norm,
                      "extend": extend, "alpha": alpha, "zorder": z, "cyclic": cyclic,
                      **({"dots": {**dot_style(s), **dot_extra}} if dots else {})})
        if cell_mode(d) == "both":
            _draw_cell_edges(ax, d, cyclic, z)  # each cell outlined, over its color
        if s.get("edge_color") and d.grid != "unstructured" and not dots:
            _draw_edge(ax, d, cyclic, z)
    if continuous and ticks is None and scaling in ("linear", "power", "twoslope", "midpoint"):
        # Tidy tick values; a continuous bar has no level edges to label.
        from matplotlib.ticker import MaxNLocator
        lo, hi = float(levels[0]), float(levels[-1])
        nice = MaxNLocator(nbins=8).tick_values(lo, hi)
        ticks = nice[(nice >= lo - 1e-9 * abs(hi - lo)) & (nice <= hi + 1e-9 * abs(hi - lo))]
    chosen = ticks_in_range(typed_ticks(s, levels), levels)
    if chosen is not None:
        ticks = chosen                     # the ticks typed on the Colorbar card
    try:
        _draw_field_extras(ax, d, tr, cyclic, z, entry)
    except Exception:                          # noqa: BLE001 - the layer itself is drawn
        import traceback
        traceback.print_exc()
    return _bar_for(d, m, extend, ticks, entry)


#: A highlighted line's style unless set (Highlight: each line its own).
HL_LINE_DEFAULT = {"color": "#000000", "width": 2.0, "style": "-", "label": False,
                   "inline": True, "size": None}
#: The most highlighted lines a contour layer keeps.
MAX_HL_LINES = 12


def highlight_lines(s: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A contour layer's highlighted lines (Highlight): each a value with its
    own color, width, pattern, label (on or off) and break in the line under
    it ({"value", "color", "width", "style", "label", "inline"}), sorted by
    value, checked. From before each line had its own ("hl_values" and one
    style for all: "hl_color", "hl_width", "hl_style", "hl_labels"): those."""
    given = s.get("hl_lines")
    if not given:
        shared = {"color": s.get("hl_color") or "#000000",
                  "width": s.get("hl_width") or 2.0, "style": s.get("hl_style") or "-",
                  "label": bool(s.get("hl_labels", False)),
                  "inline": bool(s.get("label_inline", True))}
        given = [dict(shared, value=v) for v in (s.get("hl_values") or [])]
    out: List[Dict[str, Any]] = []
    for line in given if isinstance(given, list) else []:
        if not isinstance(line, dict):
            continue
        try:
            v = float(line.get("value"))
            width = float(line.get("width", 2.0))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(v) or any(o["value"] == v for o in out):
            continue
        style = line.get("style") if line.get("style") in ("-", "--", ":", "-.") else "-"
        try:
            size = float(line.get("size")) if line.get("size") else None
        except (TypeError, ValueError):
            size = None
        out.append({"value": v, "color": str(line.get("color") or "#000000"),
                    "size": max(3.0, min(48.0, size)) if size and math.isfinite(size) else None,
                    "width": max(0.1, min(10.0, width if math.isfinite(width) else 2.0)),
                    "style": style, "label": bool(line.get("label", False)),
                    "inline": bool(line.get("inline", True))})
        if len(out) >= MAX_HL_LINES:
            break
    return sorted(out, key=lambda o: o["value"])


def highlight_values(s: Dict[str, Any]) -> list:
    """The highlighted lines' values (highlight_lines), sorted."""
    return [o["value"] for o in highlight_lines(s)]


def _draw_contour(ax, d: LayerData, tr, labels: bool = True):
    s = d.settings
    levels = contour_levels(d)
    marked = highlight_values(s)
    if marked:
        # The highlighted values are drawn on their own, not twice.
        tol = 1e-9 * max(1.0, float(np.nanmax(np.abs(levels)))) if len(levels) else 0.0
        levels = np.asarray([v for v in levels
                             if not any(abs(v - m) <= tol for m in marked)])
    base = s.get("linestyle", "-")
    styles = [("--" if (s.get("negative_dashed") and lev < 0) else base) for lev in levels]
    style_kw = dict(colors=s.get("color", "#1B2638"), linewidths=float(s.get("linewidth", 0.8)),
                    linestyles=styles, alpha=float(s.get("alpha", 1.0)),
                    zorder=layer_zorder("contour", s))
    cyclic = is_cyclic(d)
    projected = []                           # (the map's own grid, worked out once)

    def contour(lv, kw):
        grid = as_projected_grid(ax, d, cyclic) if d.grid == "curvilinear" else None
        if grid is not None:
            return _Axes.contour(ax, *grid, levels=lv, **kw)   # (as filled above)
        if d.grid in ("curvilinear", "unstructured"):
            tri, vals = _triangles(ax, d, cyclic)
            if tri is None:
                return None                     # none of it on this map
            return _Axes.tricontour(ax, tri, vals, levels=lv, **kw)
        if not projected:
            projected.append(_projected_grid(ax, tr, d.lon, d.lat, d.z, cyclic))
        if projected[0] is not None:            # quick: contoured on the map itself
            return _Axes.contour(ax, *projected[0], levels=lv, **kw)
        lon, f = _cyclic(d.lon, d.z, force=cyclic)
        return contour_on_map(ax, tr, "contour", lon, d.lat, f, levels=lv, **kw)

    opts = contour_label_options(s)
    #: (contour set, its label options, labelled when not by hand) to label
    #: once every line is drawn: labels placed by hand go to the nearest
    #: line, a highlighted one too (_hand_spots).
    to_label = []
    if len(levels):
        cs = contour(levels, style_kw)
        if cs is None:
            return
        rec = {"call": "contour", "layer": d, "levels": np.asarray(levels), "style": style_kw,
               "cyclic": cyclic, "labels": bool(labels and s.get("labels", False)),
               "label_size": opts["size"], "label_opts": dict(opts)}
        _rec(rec)
        to_label.append((cs, opts, bool(labels and s.get("labels", False)), rec))
    for line in highlight_lines(s) if marked else []:
        # Highlight: each line at its value in its own color, width and
        # pattern, just above the layer's other lines; labelled (as the
        # Labels card says, with its own break in the line) or not.
        hl_kw = dict(colors=line["color"], linewidths=line["width"],
                     linestyles=line["style"], alpha=float(s.get("alpha", 1.0)),
                     zorder=style_kw["zorder"] + 0.001)
        try:
            hs = contour([line["value"]], hl_kw)
        except Exception:                      # noqa: BLE001 - a value outside the data
            hs = None
        if hs is None:
            continue
        hl_labels = bool(labels and line["label"])
        hl_opts = dict(opts, inline=line["inline"], every=1)
        if line.get("size"):
            hl_opts["size"] = float(line["size"])     # (its own; else the Labels card's)
        rec = {"call": "contour", "layer": d, "levels": np.asarray([line["value"]]),
               "style": hl_kw, "cyclic": cyclic, "labels": hl_labels,
               "label_size": opts["size"], "label_opts": dict(hl_opts)}
        _rec(rec)
        to_label.append((hs, hl_opts, hl_labels, rec))
    if not labels:
        return
    hand = opts.get("spots")
    shares = _hand_spots(ax, [t[0] for t in to_label], hand) if hand else None
    for k, (cset, o, on, rec) in enumerate(to_label):
        if shares is None:
            if not on:
                continue
            kw = o
        else:
            # By hand: the spots nearest this set's lines; matplotlib's own
            # too where kept. Only while this set is labelled (Label the lines;
            # a highlighted line's own Label): off, its labels placed by hand
            # are kept but not drawn (they were drawn whatever it said).
            mine = shares[k]
            if not on or (not mine and not o.get("keep_auto")):
                rec["labels"] = False
                continue
            kw = dict(o, spots=mine or None, keep_auto=bool(o.get("keep_auto")))
            # (the exported scripts label each set as here)
            rec["labels"], rec["label_opts"] = True, dict(kw)
        try:
            label_contours(ax, cset, **kw)
        except Exception:                      # noqa: BLE001 - labels are a nicety
            pass


def _hand_spots(ax, sets, spots) -> List[List[List[float]]]:
    """Labels placed by hand ([lon, lat] each), shared out among contour
    sets (the layer's lines and each highlighted line): each to the set
    with a line nearest it on the map, so a click on a highlighted line
    labels that line. Measured on the screen (display coordinates), where
    the sets' own transforms put them.
    Borrowed: matplotlib's Path.vertices and Transform.transform, as clabel's
    manual placement measures (Axes.clabel, manual=)."""
    out: List[List[List[float]]] = [[] for _ in sets]
    if not sets or not spots:
        return out
    xy = np.asarray(spots, float).reshape(-1, 2)
    try:
        projection = getattr(ax, "projection", None)
        if hasattr(projection, "transform_points"):
            import cartopy.crs as ccrs
            xy = projection.transform_points(ccrs.PlateCarree(), xy[:, 0], xy[:, 1])[:, :2]
        where = ax.transData.transform(xy)
        lines = []
        for cset in sets:
            pts = [p.vertices for p in cset.get_paths() if len(p.vertices)]
            verts = np.concatenate(pts) if pts else np.zeros((0, 2))
            lines.append(cset.get_transform().transform(verts) if len(verts) else verts)
    except Exception:                          # noqa: BLE001 - all to the layer's lines
        out[0] = [list(p) for p in spots]
        return out
    for spot, (sx, sy) in zip(spots, where, strict=True):
        if not np.isfinite([sx, sy]).all():
            continue
        best, k_best = np.inf, 0
        for k, verts in enumerate(lines):
            if not len(verts):
                continue
            dist = float(np.nanmin(np.hypot(verts[:, 0] - sx, verts[:, 1] - sy)))
            if dist < best:
                best, k_best = dist, k
        out[k_best].append(list(spot))
    return out


def contour_label_options(s: Dict[str, Any]) -> Dict[str, Any]:
    """A contour layer's label settings, checked, as label_contours takes them."""
    def num(key, default, lo, hi):
        return clamped(s, key, default, lo, hi)

    dec = s.get("label_decimals")
    try:
        dec = None if dec is None else max(0, min(8, int(dec)))
    except (TypeError, ValueError):
        dec = None
    values = []
    for v in s.get("label_values") or []:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f):
            values.append(f)
    angle = s.get("label_angle")
    try:
        angle = None if angle is None else max(-180.0, min(180.0, float(angle)))
    except (TypeError, ValueError):
        angle = None
    spots = []
    for p in s.get("label_spots") or []:
        try:
            spots.append([float(p[0]), float(p[1])])
        except (TypeError, ValueError, IndexError):
            continue
    out = {"size": num("label_size", 7.0, 3.0, 48.0),
           "color": s.get("label_color") or None,
           "weight": "bold" if s.get("label_weight") == "bold" else "normal",
           "style": "italic" if s.get("label_style") == "italic" else "normal",
           "decimals": dec,
           "inline": bool(s.get("label_inline", True)),
           "every": int(num("label_every", 1, 1, 20))}
    # (Only when set, so a script exported before reads the same.)
    if values:
        out["values"] = values
    background = s.get("label_bg") or "none"
    if background in ("halo", "box"):
        out["background"] = background
        out["bg_color"] = s.get("label_bg_color") or "#FFFFFF"
        out["bg_alpha"] = num("label_bg_alpha", 0.85, 0.0, 1.0)
    if angle is not None:
        out["angle"] = angle
    # Placed by hand (label_where "hand"; before it, spots alone said so):
    # those spots, none yet as well, and matplotlib's own too when kept.
    where = s.get("label_where") or ("hand" if spots else "auto")
    if where == "hand":
        out["spots"] = spots
        if s.get("label_auto"):
            out["keep_auto"] = True
    return out


def auto_label_spots(d: LayerData) -> List[List[float]]:
    """Where matplotlib would put a contour layer's labels, as [lon, lat]
    each (Labels › By hand › Start from automatic): the lines contoured on
    plain longitude-latitude axes and labelled as the Labels card says, so
    near where the map has them (a projection moves them a little)."""
    from matplotlib.figure import Figure
    s = d.settings
    levels = contour_levels(d)
    if not len(levels) or d.z is None:
        return []
    fig = Figure(figsize=(8, 4.5))
    ax = fig.add_subplot()
    lon, lat = np.asarray(d.lon, float), np.asarray(d.lat, float)
    z = np.ma.masked_invalid(np.asarray(d.z, float))
    if d.grid == "unstructured" or (lon.ndim == 1 and lat.ndim == 1 and z.ndim == 1):
        ok = np.isfinite(lon) & np.isfinite(lat) & ~np.ma.getmaskarray(z)
        cs = ax.tricontour(lon[ok], lat[ok], np.asarray(z)[ok], levels=levels)
    else:
        if lon.ndim == 2:
            lon = (lon + 180.0) % 360.0 - 180.0
            # (the seam: cells either side of it would join across the map)
            jump = np.abs(np.diff(lon, axis=1)) > 180.0
            z = np.ma.array(z, mask=np.ma.getmaskarray(z))
            z[:, 1:][jump] = np.ma.masked
        cs = ax.contour(lon, lat, z, levels=levels)
    opts = {k: v for k, v in contour_label_options(s).items()
            if k not in ("spots", "keep_auto", "angle")}
    texts = label_contours(ax, cs, **opts) or []
    out = []
    for t in texts:
        x, y = t.get_position()
        if np.isfinite(x) and np.isfinite(y):
            out.append([round(float(x), 4), round(float(y), 4)])
    return out


def label_contours(ax, cs, size=7.0, color=None, weight="normal", decimals=None,
                   inline=True, every=1, style="normal", values=None, angle=None,
                   spots=None, keep_auto=False, background="none", bg_color="#FFFFFF",
                   bg_alpha=0.85):
    """Label a contour set's lines: every `every`-th level, or only those at
    `values` (the nearest level to each); `decimals` places (None: as short as
    the value allows), in `color` (None: each line's own), cutting a gap in
    the line under each label when `inline`; along the line, or all at
    `angle` degrees; where matplotlib chooses, or one label at each of
    `spots` ([lon, lat] on a map: on the nearest of those lines; [] none:
    placed by hand, none yet), with matplotlib's own as well when `keep_auto`;
    behind each label nothing (`background` "none"), a halo ("halo": an
    outline of `bg_color` round the letters) or a box ("box") of `bg_color`,
    `bg_alpha` solid.
    Borrowed: matplotlib's Axes.clabel, its levels, manual and rotate
    (https://matplotlib.org/stable/api/_as_gen/matplotlib.axes.Axes.clabel.html);
    patheffects.withStroke for the halo
    (https://matplotlib.org/stable/users/explain/artists/patheffects_guide.html)."""
    import numpy as np
    levels = list(cs.levels)[::max(1, int(every))]
    if values:
        all_levels = np.asarray(cs.levels, float)
        if all_levels.size:
            levels = sorted({float(all_levels[np.argmin(np.abs(all_levels - v))])
                             for v in values})
    fmt = "%g" if decimals is None else f"%.{int(decimals)}f"
    kw = dict(levels=levels, fontsize=size, fmt=fmt, inline=bool(inline), colors=color)
    texts = []
    if spots is None or keep_auto:
        texts += list(ax.clabel(cs, **kw) or [])
    if spots:
        xy = np.asarray(spots, float).reshape(-1, 2)
        projection = getattr(ax, "projection", None)
        if hasattr(projection, "transform_points"):
            import cartopy.crs as ccrs
            pts = projection.transform_points(ccrs.PlateCarree(), xy[:, 0], xy[:, 1])[:, :2]
            xy = pts[np.isfinite(pts).all(axis=1)]
        if len(xy):
            before = len(cs.labelTexts) if hasattr(cs, "labelTexts") else 0
            got = ax.clabel(cs, manual=[tuple(p) for p in xy], **kw) or []
            texts += list(got)[before:] if keep_auto or spots is None else list(got)
    for t in texts:
        t.set_fontweight(weight)
        t.set_fontstyle(style)
        if angle is not None:
            t.set_rotation(angle)
        if background == "halo":
            from matplotlib import patheffects
            t.set_path_effects([patheffects.withStroke(
                linewidth=max(1.5, size * 0.4), foreground=bg_color, alpha=bg_alpha)])
        elif background == "box":
            t.set_bbox(dict(boxstyle="round,pad=0.15", facecolor=bg_color, edgecolor="none",
                            alpha=bg_alpha))
    return texts


#: The norm's words for Colormap Studio's Scale bar (colormap_values).
_NORM_WORDS = {"linear": "by value", "log": "log scale", "symlog": "symmetric log scale",
               "power": "power scale", "twoslope": "two slopes", "midpoint": "midpoint set",
               "boundary": "by band"}


def colormap_values(d: LayerData) -> Optional[Dict[str, Any]]:
    """Where a filled or gridded layer's values fall along its colormap (0
    at the left-hand end, 1 at the right), as it is drawn: knots (value,
    place) to interpolate between, its levels, units and how ("by value",
    "by band", "log scale"...). For Colormap Studio's Data values
    (colormap_studio/values.py). None for other layers."""
    if d is None or d.kind not in ("filled", "gridded") or getattr(d, "z", None) is None:
        return None
    try:
        s = d.settings
        levels, _ticks, _extend = field_levels(d)
        lv = [float(v) for v in levels]
        if len(lv) < 2 or not lv[-1] > lv[0]:
            return None
        scaling = s.get("norm", "linear")
        by_band = scaling == "boundary" or (
            studio_boxes(s.get("cmap"), bool(s.get("reverse")), len(lv) - 1) is not None
            and s.get("cbar_style") != "continuous")
        if by_band:
            # Each band an equal share of the colormap, however wide.
            kv, kf, how = lv, list(np.linspace(0.0, 1.0, len(lv))), "by band"
        else:
            norm = make_norm(s, lv[0], lv[-1], d.whole.z)
            lo, hi = float(norm.vmin), float(norm.vmax)
            grid = (np.geomspace(lo, hi, 129) if scaling == "log" and lo > 0
                    else np.linspace(lo, hi, 129))
            kv = sorted(set([float(v) for v in grid] + [v for v in lv if lo <= v <= hi]))
            kf = [float(x) for x in np.ma.filled(np.ma.asarray(norm(np.asarray(kv))), np.nan)]
            pairs = [(v, f) for v, f in zip(kv, kf, strict=True) if math.isfinite(f)]
            kv, kf = [p[0] for p in pairs], [min(1.0, max(0.0, p[1])) for p in pairs]
            how = _NORM_WORDS.get(scaling, "by value")
            # Evenly spaced levels on a linear scale: by value and by band are
            # the same mapping, so say "by band" (Colormap Studio's Equal bands
            # then shows on, as it starts).
            step = np.diff(lv)
            if how == "by value" and np.allclose(step, step[0], rtol=1e-6) \
                    and math.isclose(lo, lv[0], abs_tol=1e-9 * abs(step[0])) \
                    and math.isclose(hi, lv[-1], abs_tol=1e-9 * abs(step[0])):
                kv, kf, how = lv, list(np.linspace(0.0, 1.0, len(lv))), "by band"
        from esdtools.core.unit_text import shown
        return {"knots_v": kv, "knots_f": kf, "levels": lv, "how": how,
                "units": shown(getattr(d, "units", "") or "")}
    except Exception:                          # noqa: BLE001 - the Studio in percent, then
        return None
