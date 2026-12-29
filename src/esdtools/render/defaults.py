"""
defaults.py

What each layer and the figure start from: the plot types' settings
(DEFAULTS, settings_for), the figure options (DEFAULT_OPTIONS, options_for),
where each kind of layer sits among the map's features (ZORDER), the text
parts of titles, and where the vector key and colorbars go.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import copy
import math
from typing import Any, Dict, Optional, Tuple


#: Where each kind of layer sits among the map's own features. Projection
#: Studio draws land at 0, lakes and rivers at 1, borders at 2, coastlines at
#: 3: fields go above the land but under the coastlines, contour lines just
#: under the coastlines, and vectors on top of everything.
ZORDER = {"filled": 1.5, "gridded": 1.5, "contour": 2.6, "vector": 4.0}

#: "Fill land" / "Fill ocean" on the Map tab sit here: under borders (2) and
#: coastlines (3). Each layer is drawn either just under the fills
#: (ZORDER_UNDER_FILL) or at its own place above them (ZORDER), as its
#: "above_fill" setting says.
OVERLAY_ZORDER = 1.8

ZORDER_UNDER_FILL = {"filled": 1.5, "gridded": 1.5, "contour": 1.6, "vector": 1.7}

ZORDER_OVER_FILL = {"filled": 1.85, "gridded": 1.85, "contour": 2.6, "vector": 4.0}

#: A layer's place among the other layers ("draw_order"): where its kind
#: puts it ("auto"), over every other layer ("top") or under them all
#: ("bottom"), whatever its kind, or where it was put by hand in the stack
#: of layers ("manual": its "draw_z") (render/fields.draw_order).
DRAW_ORDERS = {"auto": "Automatic", "top": "On top", "bottom": "At the bottom",
               "manual": "Manual"}
#: The kinds of layer as the Drawing order card's stack names them.
DRAW_KIND_WORDS = {"filled": "filled contours", "gridded": "gridded", "contour": "contour lines",
                   "vector": "vectors"}


def _text_parts(names) -> Dict[str, Any]:
    """Per-text fine tuning (the Titles and Axis titles "Advanced…"): for each
    name, its own size (None: the shared size), weight and slant ("": the
    shared one), font family ("": the figure's), color (None: the theme's),
    and a nudge right (dx) and up (dy) in points."""
    out: Dict[str, Any] = {}
    for n in names:
        out.update({f"{n}_size": None, f"{n}_weight": "", f"{n}_style": "",
                    f"{n}_family": "", f"{n}_color": None, f"{n}_dx": 0.0, f"{n}_dy": 0.0})
    return out


def clamped(d: Dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
    """d[key] as a number held between lo and hi; `default` when it is
    missing, not a number, or not finite."""
    try:
        v = float(d.get(key))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v)) if math.isfinite(v) else default


def ylabel_rotation(d: Dict[str, Any]) -> int:
    """The y axis title's turn: 0, 90 (the default) or 270 degrees."""
    try:
        r = int(d.get("ylabel_rotation", 90))
    except (TypeError, ValueError):
        return 90
    return r if r in (0, 90, 270) else 90


#: The parts of TEXT_PART keys, as the Advanced windows edit them.
TEXT_PART_FIELDS = ("size", "weight", "style", "family", "color", "dx", "dy")


def text_part(group: Dict[str, Any], name: str, color: str) -> Dict[str, Any]:
    """One title's (or axis title's) look and nudge, the shared values filled in."""
    def num(key, default, lo, hi):
        return clamped(group, key, default, lo, hi)

    base = num("size", 12.0, 4.0, 96.0)
    size = num(f"{name}_size", base, 2.0, 96.0) if group.get(f"{name}_size") else base
    weight = group.get(f"{name}_weight") or group.get("weight") or "normal"
    # Its own slant (⚙), else the shared one (the tab's Italic), else upright.
    style = group.get(f"{name}_style") or group.get("style") or "normal"
    return {"size": size,
            "weight": weight if weight in ("normal", "bold") else "normal",
            "style": style if style in ("normal", "italic") else "normal",
            "family": group.get(f"{name}_family") or "",
            # Its own color (⚙), else the shared one (the Text row's chip), else
            # the theme's.
            "color": group.get(f"{name}_color") or group.get("color") or color,
            "dx": num(f"{name}_dx", 0.0, -500.0, 500.0),
            "dy": num(f"{name}_dy", 0.0, -500.0, 500.0)}


def _text_kw(part: Dict[str, Any]) -> Dict[str, Any]:
    kw = dict(fontsize=part["size"], fontweight=part["weight"], color=part["color"])
    if part["style"] != "normal":
        kw["fontstyle"] = part["style"]
    if part["family"]:
        kw["fontfamily"] = part["family"]
    return kw


#: Figure options that are not part of Projection Studio's map state.
DEFAULT_OPTIONS: Dict[str, Any] = {
    "show_map": True,        # False: the data only, no coastlines, fills or gridlines
    "show_overlays": True,   # False: the Overlays tab's items are kept but not drawn
    "overlay": {"land": False, "ocean": False, "land_color": None, "ocean_color": None},
    # Axis titles along the map's bottom (x) and left (y) edges.
    "axes": {"xlabel": "", "ylabel": "", "size": 10.0, "weight": "normal", "style": "normal",
             "color": None,
             **_text_parts(("xlabel", "ylabel")), "ylabel_rotation": 90},
    "font_family": "",       # "" = matplotlib's default (Settings page)
    # Titles above the map, as matplotlib's set_title(loc=...). None by default.
    "titles": {"left": "", "center": "", "right": "", "size": 12.0, "weight": "normal",
               "style": "normal", "color": None, "pad_x": 0.0,
               "pad": 4.0, **_text_parts(("left", "center", "right"))},
    # Speed: draw only the part of each layer that is on screen, at no more
    # detail than the screen can show, and/or every `stride`-th point.
    "thin": True,
    "stride": 1,
    # How many of POINTS_PER_PIXEL "thin" keeps per pixel of the drawing:
    # the Plot page's screen sets it (detail_scale_for), saved figures keep 1.
    "detail_scale": 1.0,
    # Turn east/north vector components into the map's frame (Settings page).
    "vector_correct": True,
    # The frame being drawn when stepping through time: what {date}, {step},
    # {var}, {layer} and {n} in the titles stand for (timeline.frame_tokens).
    "frame": {},
    # Sections, Hovmöllers and lines (the Figure tab): the axes.
    # The legend (Overlays › Legend; render/legend.py): entries from the
    # layers' Legend labels.
    # The standard regions on a map (Overlays › Standard regions;
    # core/ref_regions.py): which ("none"; "all", "land", "ocean": the AR6
    # reference regions; "cmip7": the CMIP7 domains; "list": `codes`), their
    # edges' color, width and style, and their acronyms (labels, label_size).
    "regions": {"show": "none", "codes": [], "color": "#B0306A", "width": 1.0,
                "style": "-", "labels": True, "label_size": 8.0},
    # A small map in a corner (Overlays › Map inset; render/insets.py): none, a
    # locator globe, or a zoomed region (`box`: lon0, lon1, lat0, lat1, east
    # from lon0), its corner, its size (a share of the map's shorter side),
    # and the color and width of its frame and of the box on the map; `dx`,
    # `dy` move it from its corner (shares of the map's width and height); the
    # look of its own map: land, ocean, coastlines, gridlines and their labels
    # (None: the map style's own color, as a new map with Solid land and ocean
    # has it; "none": transparent, i.e. not drawn), and `shade` (a color, or
    # None) filling the view on the globe or the box on the map, `shade_alpha`
    # its opacity.
    "inset": {"kind": "none", "corner": "lower left", "size": 0.3,
              "box": [-30.0, 40.0, 30.0, 72.0], "color": "#D7263D", "width": 1.5,
              "show_box": True, "dx": 0.0, "dy": 0.0,
              "land": None, "ocean": None, "coast_color": None, "coast_width": 0.5,
              "grid_color": "none", "grid_width": 0.4,
              "label_color": "none", "label_size": 6.0,
              "shade": None, "shade_alpha": 0.25},
    "legend": {"show": "off", "loc": "best", "title": "", "font_size": 12.0,
               "text_color": None, "frame": True, "face": None, "edge": None,
               "alpha": 0.85, "ncol": 1, "x": 0.02, "y": 0.98, "pad": 0.4, "spacing": 0.5,
               "edge_width": 0.8, "width": 0.0, "key_length": 2.0, "key_height": 0.7},
    "section": {"y_invert": "auto", "y_log": False, "x_log": False, "grid": "auto",
                # A stretched vertical axis: the part between the top of the plot
                # and y_split takes y_split_share of its height (None: even).
                "y_split": None, "y_split_share": 0.5,
                # ... and the line where it changes: style ("" none, "-", "--",
                # ":", "-."), color (None: the frame's), width (pt).
                "y_split_style": "", "y_split_color": None, "y_split_width": 0.8,
                "x_min": None, "x_max": None, "y_min": None, "y_max": None,
                "xlabel": "", "ylabel": "",
                # A line plot's second axis (layers on the right): its title
                # (empty: the first such layer's name and units).
                "y2label": "",
                # Shaded periods and marked dates along the horizontal axis
                # (core/line_extras.py), as typed, one per line; their colors
                # (None: a grey of the theme's).
                "periods_text": "", "dates_text": "", "period_color": None,
                "date_color": None,
                # The grid lines: color (None: the theme's), width (pt), style
                # ("-", "--", ":"), opacity (None: light over a filled plot,
                # stronger on a line plot); and the ticks' (so the lines')
                # spacing along each axis, in the axis' own units (None: auto).
                "grid_color": None, "grid_width": 0.5, "grid_style": "-",
                "grid_alpha": None, "x_step": None, "y_step": None,
                # ... counted from x_from / y_from (None: from 0), or the
                # lines at the values listed in x_at / y_at (empty: by step).
                "x_from": None, "y_from": None, "x_at": [], "y_at": [],
                # (The levels as typed: -30:10:70; for the boxes only.)
                "x_at_text": "", "y_at_text": "",
                # The axis titles: size and weight (each its own, ⚙ Axis
                # titles), the gap from the tick labels (pt), which way the
                # vertical one reads; and the tick labels' size.
                "label_size": 10.0, "label_weight": "normal", "label_style": "normal",
                "label_pad": 4.0, "label_color": None,
                # (the vertical axis label's gap; None: as label_pad)
                "ylabel_pad": None,
                **_text_parts(("xlabel", "ylabel")), "ylabel_rotation": 90,
                "tick_size": 9.0,
                # ⚙ Axis labels: the numbers along a latitude axis as 30°S ("ns")
                # or -30 ("signed": the units in the axis label), along a
                # longitude axis as 120°W ("ew") or 240 ("360"), as the map's
                # gridline labels (maps/codegen label_style lon_format/lat_format).
                "label_lat_format": "signed", "label_lon_format": "360",
                # Figure tab › Plot background: the figure's color (None: the
                # theme's), under the titles, labels and colorbars.
                "figure_color": None,
                # ⚙ Ticks: the marks' direction ("out", "in", "inout"), length
                # and width (pt; None: matplotlib's), on the top and right
                # too; minor ticks ("off", "auto", "count": minor_n between
                # numbered ones) and their length; grid lines on them too.
                "tick_dir": "out", "tick_length": None, "tick_width": None,
                "ticks_top": False, "ticks_right": False, "minor": "off", "minor_n": 4,
                "minor_length": None, "grid_minor": False,
                # The vertical axis' own (None: as the horizontal axis').
                "y_tick_dir": None, "y_tick_length": None, "y_tick_width": None,
                "y_minor": None, "y_minor_n": None, "y_minor_length": None,
                "y_grid_minor": None},
    # The Plot page's Shape for a Section, Hovmöller or line: the plot's own
    # height / width (None: it fills the figure). A map's Shape is the figure's.
    "box_aspect": None,
    # The Overlays tab: markers, text, arrows, lines, polygons, rectangles,
    # ovals and circles on the map, each a dict as overlays.py describes.
    "annotations": [],
}

#: With "thin" on, a layer keeps at most this many grid points per pixel of
#: the map, across and down (more would be drawn over each other anyway).
POINTS_PER_PIXEL = 1.5

#: On screen, "thin" keeps this many points per *screen* pixel (a point, in
#: Qt's words): a Retina screen has 2 x 2 device pixels per point, and data
#: finer than one point can't be told apart there, but costs four times the
#: projecting and contouring. Settings > Speed > "Finer detail on screen"
#: goes back to POINTS_PER_PIXEL per device pixel.
SCREEN_POINTS_PER_PIXEL = 1.0


def detail_scale_for(dpr: float, fine: bool = False) -> float:
    """The figure option detail_scale for drawing on a screen with this
    device-pixel ratio (render/figure.py multiplies POINTS_PER_PIXEL, which
    counts device pixels, by it)."""
    if fine:
        return 1.0
    return min(1.0, SCREEN_POINTS_PER_PIXEL / (POINTS_PER_PIXEL * max(1.0, float(dpr))))

#: Colormap scalings offered for filled and gridded layers (matplotlib norms).
#: In the order the Norm dropdown lists them.
NORMS = {"linear": "Linear", "boundary": "Boundary", "midpoint": "Midpoint",
         "twoslope": "Two-slope", "log": "Log", "symlog": "Symmetric log",
         "power": "Power"}

MAX_LEVELS = 256

#: Colors in a "continuous" filled-contour colorbar.
CONTINUOUS_STEPS = 256

#: Colorbar size and gap, as fractions of the map: (width, height, pad). For
#: a horizontal bar the width is its length; for a vertical one, its height.
CBAR_DEFAULTS = {"horizontal": (0.9, 0.045, 0.01), "vertical": (0.03, 0.9, 0.01)}

#: Where the reference arrow goes: (x, y, which side of the arrow the label
#: sits on), in fractions of the map (1.0 is its top or right edge). The y of
#: a preset is only nominal: the arrow is centred in a band of its own above
#: (or below) the map, clear of the gridline labels (see key_bands, key_place).
KEY_POSITIONS = {
    "top right": (0.93, 1.04, "W"),
    "top left": (0.07, 1.04, "E"),
    "bottom right": (0.93, -0.07, "W"),
    "bottom left": (0.07, -0.07, "E"),
}


def key_band_pt(size: float) -> float:
    """Height (points) of the band a reference arrow gets above or below the map."""
    return float(size) * 1.6 + 12.0


def _key_spec(d) -> Optional[Tuple[float, float, str, float]]:
    """(x, y, label side, text size) of a layer's reference arrow, or None when
    it has none (only arrows have one, and only while it is switched on)."""
    if d.kind != "vector" or getattr(d, "vector_style", "quiver") != "quiver":
        return None
    s = d.settings
    if not s.get("key", True):
        return None
    pos = s.get("key_pos", "top right")
    size = float(s.get("key_size", 8) or 8)
    if pos in KEY_POSITIONS:
        x, y, side = KEY_POSITIONS[pos]
    else:
        x, y, side = float(s.get("key_x", 0.93)), float(s.get("key_y", 1.04)), "W"
    return x, y, side, size


def key_bands(layers) -> Tuple[float, float]:
    """Room (points) kept above and below the map for reference arrows.

    It depends only on whether an arrow sits above (y > 1) or below (y < 0)
    the map, and on its text size, never on the exact y. So moving the arrow
    (a preset, or a typed position above the map) never resizes or moves the
    map, and a larger y always puts the arrow higher. (Before, the room was
    worked out from y itself: a larger y shrank the map by more than the
    arrow moved, so the arrow went *down* and the map and its arrows jumped.)
    """
    top = bottom = 0.0
    for d in layers:
        spec = _key_spec(d)
        if spec is None:
            continue
        _x, y, _side, size = spec
        if y > 1.0:
            top = max(top, key_band_pt(size))
        elif y < 0.0:
            bottom = max(bottom, key_band_pt(size))
    return top, bottom


def title_gap(titles: Dict[str, Any]) -> float:
    """Points between the titles and the top of the map (or of its gridline
    labels along the top): the Map tab's Titles "Gap", 4 by default."""
    try:
        v = float(titles.get("pad"))
    except (TypeError, ValueError):
        return 4.0
    return max(0.0, min(72.0, v)) if math.isfinite(v) else 4.0


def title_side_gap(titles: Dict[str, Any], loc: str) -> float:
    """Points the left title is moved right and the right one left, in from
    the plot's sides (Figure tab › Titles › Horizontal gap; 0 by default:
    at the sides). The center title stays."""
    try:
        v = float(titles.get("pad_x") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    v = max(0.0, min(200.0, v)) if math.isfinite(v) else 0.0
    return v if loc == "left" else -v if loc == "right" else 0.0


def key_place(ax, s: Dict[str, Any]) -> Tuple[float, float, str]:
    """(x, y, label side) of a reference arrow, in fractions of the map.

    A preset is centred in its band (key_bands), just outside the gridline
    labels; a typed position is used as it is.
    """
    pos = s.get("key_pos", "top right")
    size = float(s.get("key_size", 8) or 8)
    if pos not in KEY_POSITIONS:
        return float(s.get("key_x", 0.93)), float(s.get("key_y", 1.04)), "W"
    x, y, side = KEY_POSITIONS[pos]
    info = getattr(ax.figure, "_cp_key", None)
    if info and info.get("axes_h", 0) > 0:
        half = key_band_pt(size) / 2.0
        if y > 1.0:
            y = 1.0 + (info["top"] + half) / info["axes_h"]
        else:
            y = -(info["bottom"] + half) / info["axes_h"]
    return x, y, side


_RANGE_AND_LEVELS = {
    # auto: the data's extremes; symmetric: centred on zero; manual: typed levels
    "range": "auto",
    "sym_mode": "absmax",          # absmax | max | min | value
    "sym_value": None,
    "tails": 0.0,                  # Ends: % left out at each end (0, 2, 5: levels.TAILS)
    "levels_text": "",             # manual levels, e.g. "-10, -5, 0, 5, 10" or "0:5:50"
    "levels_as": "edges",          # edges | centers of the colorbar's boxes
    "level_mode": "count",         # count | interval (shown as "Spacing")
    "n_levels": 12,
    "interval": None,
}

_COLORBAR = {
    "colorbar": True, "cbar_orientation": "horizontal", "cbar_label": "",
    "cbar_width": None, "cbar_height": None, "cbar_pad": None, "cbar_scale": 1.0,
    # Width/height/pad last used for each orientation, so switching from
    # horizontal to vertical and back doesn't lose either one's sizing (see
    # layer_colorbar.py's _on_orientation).
    "cbar_sizes": {},
    # The label's text style; None sizes follow the colorbar's scale, None
    # colors follow the theme's own text color.
    "cbar_label_size": None, "cbar_label_weight": "normal", "cbar_label_family": "",
    "cbar_label_style": "normal", "cbar_label_color": None,
    # The label and the tick numbers moved from matplotlib's own places, in
    # points: further from the bar (gap; negative: closer) and along it.
    "cbar_label_gap": 0.0, "cbar_label_shift": 0.0, "cbar_tick_gap": 0.0,
    "cbar_tick_shift": 0.0,
    # The numbers along the bar: the same style controls as the label.
    "cbar_tick_size": None, "cbar_tick_weight": "normal", "cbar_tick_family": "",
    "cbar_tick_style": "normal", "cbar_tick_color": None,
    # Where the colorbar's ticks go, typed like levels ("-10, 0, 10", "0:5:50");
    # "" leaves it to the levels. Separate from the range of the colors.
    "cbar_ticks": "",
    # The tick marks: which way they point ("out", "in", "inout"), length and
    # width in points (None: matplotlib's, times the colorbar's scale), and
    # color (None: the numbers' color).
    "cbar_tick_dir": "out", "cbar_tick_length": None, "cbar_tick_width": None,
    "cbar_tick_mark_color": None,
    # Words instead of numbers: "0 = dry, 10 = wet" (see parse_tick_labels).
    # They replace the ticks above. And the numbers' angle, in degrees.
    "cbar_tick_labels": "", "cbar_tick_rotation": 0.0,
    # Minor ticks: "off", "auto" (matplotlib's), or "count" (cbar_minor_n
    # between two numbered ticks); their length, width and direction ("" is
    # the same as the numbered ticks').
    "cbar_minor": "off", "cbar_minor_n": 4, "cbar_minor_length": None,
    "cbar_minor_width": None, "cbar_minor_dir": "",
    # Minor ticks past the first and last numbered ticks too (off: they stop
    # there, which matters when the numbered ticks are at the box centers).
    "cbar_minor_beyond": False,
}

#: Tick directions offered for colorbars (matplotlib's names).
TICK_DIRS = {"out": "Out", "in": "In", "inout": "In & out"}

MINOR_MODES = {"off": "Off", "auto": "Auto", "count": "Count"}

_NORM = {
    "norm": "linear",              # see NORMS
    "norm_gamma": 0.5,             # power
    "norm_linthresh": None,        # symlog: the linear range around zero (None: automatic)
    "norm_center": 0.0,            # two-slope, midpoint: the value at the colormap's middle
    "norm_at": 0.5,                # midpoint: where on the colormap (0-1) the center lands
}

#: Hatching (or shading) where a filled or gridded layer's data meets a rule.
_HATCH = {
    "hatch": False,
    "hatch_rule": "above",         # above | below | between | outside | missing
    "hatch_value": None,           # the threshold (the lower one for between/outside)
    "hatch_value2": None,          # the upper one for between/outside
    "hatch_pattern": "/",          # a matplotlib hatch character
    "hatch_density": 3,            # how many times it is repeated (closer lines)
    "hatch_color": "#1B2638",
    "hatch_width": 0.8,            # points
    "hatch_face": None,            # a color under the hatching, or None
    "hatch_face_alpha": 0.3,
    # The colors themselves: off draws only the hatching (no colors, no
    # colorbar), e.g. significance hatched over another layer.
    "shading": True,
}

#: Dots where an anomaly is significant (Pre-process > Anomaly > Significance
#: works the test out; render/fields.significance_spec draws it).
_SIGNIFICANCE = {
    "sig_show": True,
    "sig_mark": "significant",     # significant | not (where it isn't)
    "sig_pattern": ".",            # a matplotlib hatch character (dots)
    "sig_density": 3,
    "sig_color": "#1B2638",
    "sig_width": 0.8,
}

HATCH_RULES = {"above": "Above", "below": "Below", "between": "Between",
               "outside": "Outside", "missing": "Missing"}

#: (label, matplotlib hatch character)
HATCH_PATTERNS = (("╱", "/"), ("╲", "\\"), ("╳", "x"), ("┼", "+"), ("─", "-"),
                  ("│", "|"), ("•", "."), ("○", "o"), ("✱", "*"))

#: Filled and gridded layers: one color instead of the colormap, and a line
#: along the data's outer edge (render/outline.py, gridded only). None: off.
_FIELD_EXTRAS = {"one_color": None, "edge_color": None, "edge_width": 1.0,
                 # A gridded layer's cells: "fill" (colors), "both" (colors with
                 # each cell outlined), "edges" (the outlines alone: the grid
                 # itself, no colorbar), in cell_color, cell_width points; or
                 # "dots" (a dot of its color at each point: stations), dot_size
                 # points across, of shape dot_marker, edged in cell_color and
                 # cell_width (0: no edge).
                 "cells": "fill", "cell_color": "#333333", "cell_width": 0.4,
                 "dot_size": 8.0, "dot_marker": "o",
                 # Dots sized by another variable of the file (dot_size_var: ""
                 # all alike): diameters from dot_size_min to dot_size_max points,
                 # the dot's area growing with the value; a key of sizes on the
                 # map (dot_size_legend). Labels by each dot (dot_labels: "off",
                 # "names" (a station's name), "values"), dot_label_size points,
                 # those that would cover another left out. Only the points where
                 # dot_filter_var is dot_filter_op ">=" or "<=" dot_filter_value
                 # ("" no filter).
                 "dot_size_var": "", "dot_size_min": 4.0, "dot_size_max": 20.0,
                 "dot_size_legend": True, "dot_labels": "off", "dot_label_size": 8.0,
                 "dot_filter_var": "", "dot_filter_op": ">=", "dot_filter_value": 0.0,
                 # The colorbar's end flags (values below the first level, above
                 # the last): None, the colormap's own end colors.
                 "under_color": None, "over_color": None}

#: Every setting each plot type understands, with its starting value.
#: (A layer's settings are read through this: a key that isn't here is
#: dropped, so every new setting must be added here.)
DEFAULTS: Dict[str, Dict[str, Any]] = {
    "filled": {"cmap": "viridis", "reverse": False, **_RANGE_AND_LEVELS, "n_levels": 15,
               "extend": "both", "cbar_style": "discrete", **_NORM, **_COLORBAR,
               "alpha": 1.0, "cyclic": "auto", "above_fill": False, "draw_order": "auto", "draw_z": None, **_HATCH, **_SIGNIFICANCE,
               # None: missing data is left as a gap (a filled contour's usual look)
               "missing_color": None, **_FIELD_EXTRAS},
    "gridded": {"cmap": "viridis", "reverse": False, **_RANGE_AND_LEVELS,
                "extend": "both", "cbar_style": "continuous", **_NORM, **_COLORBAR,
                "alpha": 1.0, "cyclic": "auto", "above_fill": False, "draw_order": "auto", "draw_z": None, **_HATCH, **_SIGNIFICANCE,
                # Missing data (and where the grid has no cells): None leaves
                # it empty, showing the map, as a filled layer does; a color
                # fills it, under the whole layer (fields.missing_fills_map).
                "missing_color": None, **_FIELD_EXTRAS},
    "contour": {**_RANGE_AND_LEVELS, "cyclic": "auto", "above_fill": True, "draw_order": "auto", "draw_z": None,
                "no_contours": False,           # No contours, whatever the levels (Manual too)
                "color": "#1B2638", "linewidth": 0.8, "linestyle": "-",
                "negative_dashed": True, "labels": False, "label_size": 7.0, "alpha": 1.0,
                # the line labels: None color follows each line's own
                "label_color": None, "label_weight": "normal", "label_decimals": None,
                "label_inline": True, "label_every": 1,
                # Lines > Highlight: lines at these values (the zero line, say)
                # in their own color, width and pattern, over the others.
                "hl_values": [], "hl_color": "#000000", "hl_width": 2.0, "hl_style": "-",
                "hl_labels": False,
                # Highlight: each line its own (fields.highlight_lines).
                "hl_lines": [], "label_style": "normal",
                # Labels: only on the lines at these values ([]: every
                # label_every-th); at this angle (None: along the line); one
                # at each of these [lon, lat] (placed by hand; []: where
                # matplotlib chooses).
                # label_where: "auto" (matplotlib's places) or "hand" (label_spots,
                # matplotlib's own as well when label_auto).
                "label_values": [], "label_angle": None, "label_spots": [],
                "label_where": None, "label_auto": False,
                # Behind each label: "none", "halo" or "box", of a color, so solid.
                "label_bg": "none", "label_bg_color": "#FFFFFF", "label_bg_alpha": 0.85},
    # A Section (or Hovmöller) reduced to one dimension.
    # series: "line", "markers" or "both" (Load Data's Line plot / Markers);
    # marker: its shape ("" with a line alone); marker_color None: the line's
    # color; marker_edge None: no edge.
    "line": {"color": "#1B2638", "linewidth": 1.6, "linestyle": "-", "marker": "",
             "alpha": 1.0, "values_on": "auto", "series": "line", "markersize": 5.0,
             "marker_color": None, "marker_edge": None, "marker_edge_width": 0.8,
             # Error bars (render/section_render._draw_error): from another
             # variable of the file, err_mode "pm" (err_var: ± a size) or
             # "bounds" (err_lo, err_hi: the low and high values); drawn as
             # err_style "bars", "band" (shaded) or "both"; err_color None: the
             # line's; the band's opacity, the bars' caps (points).
             "err_mode": "none", "err_var": "", "err_lo": "", "err_hi": "",
             "err_style": "band", "err_color": None, "err_alpha": 0.25,
             "err_capsize": 3.0,
             # Trend & y axis (core/line_extras.py): the axis the line is
             # read on ("left", or "right": a second axis of its own); a
             # trend ("off", "linear": the least-squares straight line,
             # dashed in the line's color) from trend_from to trend_to (as
             # typed: 1979, 1991-06; empty: the first, the last), its slope
             # said in the legend (trend_legend).
             "y_axis": "left", "trend": "off", "trend_from": "", "trend_to": "",
             "trend_legend": True},
    "vector": {
        "color": "#1B2638", "alpha": 1.0, "above_fill": True, "draw_order": "auto", "draw_z": None,
        # arrows
        "arrow_density": 24, "arrow_scale": None, "arrow_width": 2.2, "arrow_pivot": "tail",
        "arrow_angles": "uv",
        # Lock lengths: while stepping through time on the Plot page, keep the
        # arrow scale and the reference arrow's length of the step shown when
        # it was switched on (an arrow of a given length means the same speed
        # in every step; movies always do this). Scale / Length typed in win.
        "arrow_hold": False,
        "edge_color": None, "edge_width": 0.3, "head_width": 3.0, "head_length": 5.0,
        "key": True, "key_value": None, "key_label": "{length} {unit}", "key_pos": "top right",
        "key_x": 0.93, "key_y": 1.04, "key_size": 8.0,
        # A box behind the reference arrow and its label (render/label_box.py):
        # fill (None: none), edge color (None: none), edge width (pt) and the
        # padding between the arrow and its text and the box's edge (pt).
        "key_box": False, "key_box_color": "#FFFFFF", "key_box_edge": "#444444",
        "key_box_edge_width": 0.8, "key_box_pad": 3.0,
        # None: matches the plotted arrows' own fill/edge; "key_text_color"
        # None defaults to black, not the arrows' color (so it stays legible
        # off the map, on the figure's own background).
        "key_color": None, "key_text_color": None,
        # streamlines
        "stream_density": 1.4, "stream_width": 0.7, "stream_arrow": 0.8,
        # barbs
        "barb_density": 14, "barb_length": 5.0, "barb_width": 0.5, "flag_color": None,
    },
}
# Every layer's words in the legend (render/legend.py): none by default, so no
# entry; a contour layer's highlighted lines can have their own.
for _kind in DEFAULTS.values():
    _kind.setdefault("legend_label", "")
if "contour" in DEFAULTS:
    DEFAULTS["contour"].setdefault("hl_legend_label", "")


def settings_for(kind: str, stored: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The defaults for `kind`, overlaid with what the layer has stored."""
    original = stored
    stored = dict(stored or {})
    # Settings from before "discrete" became the colorbar style.
    if "discrete" in stored and "cbar_style" not in stored:
        stored["cbar_style"] = "discrete" if stored["discrete"] else "continuous"
    out = copy.deepcopy(DEFAULTS.get(kind, {}))
    for key, value in stored.items():
        if key in out:
            out[key] = value
    if out.get("extend") == "auto":
        out["extend"] = "both"                # ("Automatic" is gone: arrows at both ends)
    if "cmap" in out:
        before = out["cmap"]
        out["cmap"], out["reverse"] = split_cmap(out["cmap"], bool(out.get("reverse")))
        if out["cmap"] != before and isinstance(original, dict):
            # The name was "_r"-suffixed (from an old save, the Settings
            # page's default, or a fallback colormap list). Write the split
            # form back into the layer's own settings so this only happens
            # once: otherwise the next call re-derives "reverse" from the
            # still-suffixed name and the still-current "reverse" value,
            # flipping it again on every redraw (so a click on Reverse
            # looked like it did nothing, or took several clicks to show).
            original["cmap"] = out["cmap"]
            original["reverse"] = out["reverse"]
    return out


def split_cmap(spec: Any, reverse: bool = False) -> Tuple[Any, bool]:
    """A reversed matplotlib name ("RdBu_r") as its base name and a reverse flag.

    The colormap pickers list base names only, with Reverse beside them; a
    "_r" name would be missing from the list (and the list would show its
    first entry while the map used the reversed colormap).
    """
    if isinstance(spec, str) and spec.endswith("_r") and len(spec) > 2:
        return spec[:-2], not reverse
    return spec, reverse


def cbar_geometry(s: Dict[str, Any]) -> Tuple[float, float, float]:
    """(width, height, pad) of the colorbar, as fractions of the map."""
    w0, h0, p0 = CBAR_DEFAULTS[s.get("cbar_orientation", "horizontal")
                               if s.get("cbar_orientation") in CBAR_DEFAULTS else "horizontal"]
    def pick(key, default):
        value = s.get(key)
        try:
            return float(value) if value is not None else default
        except (TypeError, ValueError):
            return default
    return pick("cbar_width", w0), pick("cbar_height", h0), pick("cbar_pad", p0)


#: An axis label typed as this (No label beside its box) draws no label at
#: all, where an empty box would mean the automatic one (a Section's).
NO_LABEL = "{none}"


def is_no_label(text: Any) -> bool:
    """`text` is NO_LABEL (any case, spaces around)."""
    return isinstance(text, str) and text.strip().lower() == NO_LABEL


def options_for(stored: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """DEFAULT_OPTIONS overlaid with what the Plot page has stored."""
    out = copy.deepcopy(DEFAULT_OPTIONS)
    stored = stored or {}
    if "show_map" in stored:
        out["show_map"] = bool(stored["show_map"])
    if "show_overlays" in stored:
        out["show_overlays"] = bool(stored["show_overlays"])
    for key, value in (stored.get("overlay") or {}).items():
        if key in out["overlay"]:
            out["overlay"][key] = value
    for key, value in (stored.get("axes") or {}).items():
        if key in out["axes"]:
            # ({none}: no label; on a map that is an empty one.)
            out["axes"][key] = "" if is_no_label(value) else value
    for key, value in (stored.get("titles") or {}).items():
        if key in out["titles"]:
            out["titles"][key] = value
    if "thin" in stored:
        out["thin"] = bool(stored["thin"])
    if stored.get("stride"):
        out["stride"] = max(1, int(stored["stride"]))
    if stored.get("detail_scale"):
        out["detail_scale"] = min(1.0, max(0.05, float(stored["detail_scale"])))
    if "vector_correct" in stored:
        out["vector_correct"] = bool(stored["vector_correct"])
    if isinstance(stored.get("font_family"), str):
        out["font_family"] = stored["font_family"]
    for key, value in (stored.get("section") or {}).items():
        if key in out["section"]:
            out["section"][key] = value
    for key, value in (stored.get("legend") or {}).items():
        if key in out["legend"]:
            out["legend"][key] = value
    for key, value in (stored.get("regions") or {}).items():
        if key in out["regions"]:
            out["regions"][key] = value
    for key, value in (stored.get("inset") or {}).items():
        if key in out["inset"]:
            out["inset"][key] = copy.deepcopy(value)
    if isinstance(stored.get("frame"), dict):
        out["frame"] = {str(k): str(v) for k, v in stored["frame"].items()}
    if isinstance(stored.get("series_words"), dict):
        # A series member's words ({member}, {month}, {season}: core/series.py)
        out["series_words"] = {str(k): str(v) for k, v in stored["series_words"].items()}
    if isinstance(stored.get("annotations"), list):
        out["annotations"] = copy.deepcopy(stored["annotations"])
    if isinstance(stored.get("marks"), list):
        # Find extremes on a Section or Hovmöller: markers in the plot's x, y.
        out["marks"] = copy.deepcopy(stored["marks"])
    try:
        box = float(stored.get("box_aspect") or 0.0)
    except (TypeError, ValueError):
        box = 0.0
    if 0.02 <= box <= 50.0:
        out["box_aspect"] = box                # a Section's plot: height / width
    return out


def bare_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """The map with its features switched off: no fills, lines, gridlines or
    labels, just the frame. For 'Show layers > Map' switched off."""
    st = copy.deepcopy(state)
    c = st["content"]
    for key in ("coastlines", "borders", "lakes", "rivers", "gridlines", "labels",
                "capitals", "cities", "daynight"):
        if key in c:
            c[key] = False
    c["background"] = "none"
    if isinstance(c.get("countries"), dict):
        c["countries"] = {"mode": "land", "colors": {}, "names": {}}
    return st
