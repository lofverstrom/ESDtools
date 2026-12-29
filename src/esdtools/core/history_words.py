"""
history_words.py

Undo, with names: what one step of undo changed, in a few words, from the
snapshots before and after it (workspace._snapshot): "Opacity 1 → 0.6",
"Projection → Robinson", "Coastlines off", "Pan and zoom", each with where
(Layer 1, Map, Overlays, Figure).

    words = step_words(before, after, layer_names=["Layer 1", "Layer 2"])
    words.short   # "Opacity"                (for the Undo button)
    words.full    # "Opacity 1 → 0.6"
    words.where   # "Layer 1"

No Qt: tested on its own (tests/test_history_words.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Sequence, Tuple

#: Settings' names as the tabs show them, where the key says it differently.
NAMES: Dict[str, str] = {
    "alpha": "Opacity", "cmap": "Colormap", "reverse": "Reverse colormap",
    "n_levels": "Number of levels", "levels_text": "Levels", "range": "Range", "tails": "Ends",
    "colorbar": "Colorbar", "linewidth": "Line width", "linestyle": "Line style",
    "one_color": "Line color", "no_contours": "Contour lines", "labels": "Labels",
    "hatch_pattern": "Hatching", "hatch_color": "Hatching color", "sig_show": "Significance",
    "norm": "Color scale", "level_mode": "Levels", "edge_width": "Outline width",
    "markersize": "Marker size", "key": "Arrow key", "projection": "Projection",
    "params": "Projection", "region": "Region", "coastlines": "Coastlines",
    "borders": "Borders", "lakes": "Lakes", "rivers": "Rivers", "gridlines": "Gridlines",
    "capitals": "Capitals", "cities": "Cities", "named_cities": "Cities", "daynight": "Day and night",
    "background": "Background", "scale": "Detail", "style": "Map style", "fill": "Fills",
    "land": "Land color", "ocean": "Ocean color", "titles": "Titles", "legend": "Legend",
    "aspect": "Aspect ratio", "stride": "Detail (1/N)", "thin": "Fit to view",
    "visible": "Shown", "vector_style": "Arrow style", "show_map": "Map shown",
    "show_overlays": "Overlays shown", "marks": "Markers", "annotations": "Notes on the map",
    "overlay": "Overlays", "label_style": "Gridline labels", "grid": "Gridlines",
    "lines": "Line styles", "city_style": "City style", "edge": "Map edge",
    "night": "Night shading", "countries": "Country colors", "shapes": "Shapes",
    "cells": "Grid cells", "dot_size": "Dot size", "dot_marker": "Dot shape",
    "dot_size_var": "Size by", "dot_size_min": "Smallest dot", "dot_size_max": "Biggest dot",
    "dot_size_legend": "Key of sizes", "dot_labels": "Labels", "dot_label_size": "Label size",
    "dot_filter_var": "Show only where", "dot_filter_op": "Show only where",
    "dot_filter_value": "Show only where",
    "err_mode": "Error bars", "err_var": "Error (±)", "err_lo": "Error low",
    "err_hi": "Error high", "err_style": "Error bars style", "err_color": "Error bars color",
    "err_alpha": "Error band opacity", "err_capsize": "Error caps",
    "y_axis": "Y axis", "trend": "Trend", "trend_from": "Trend from",
    "trend_to": "Trend to", "trend_legend": "Trend in the legend", "y2label": "Right axis label",
    "periods_text": "Shaded periods", "dates_text": "Marked dates",
    "period_color": "Periods color", "date_color": "Dates color",
    "width": "width", "color": "color", "size": "size",
}

#: Changes that are one thing to a student: the view moved.
VIEW_KEYS = ("zoom", "ox", "oy")
#: Where in the figure options a key belongs (the rest: Figure).
OVERLAY_KEYS = ("overlay", "marks", "annotations", "show_overlays")
#: A value shown in the words only if this short.
SHORT_VALUE = 14


@dataclass
class StepWords:
    short: str
    full: str
    where: str

    def menu_text(self) -> str:
        return f"{self.full}  ·  {self.where}" if self.where else self.full


def _flat(value: Any, path: Tuple = ()) -> Dict[Tuple, Any]:
    """Every leaf of nested dicts, by its path of keys (lists stay whole)."""
    if isinstance(value, dict):
        out: Dict[Tuple, Any] = {}
        for k, v in value.items():
            if str(k).startswith("_"):
                continue
            out.update(_flat(v, path + (k,)))
        return out
    return {path: value}


def _changes(before: Any, after: Any) -> List[Tuple[Tuple, Any, Any]]:
    a, b = _flat(before), _flat(after)
    missing = object()
    found = []
    for path in list(a) + [p for p in b if p not in a]:
        old, new = a.get(path, missing), b.get(path, missing)
        if old != new:
            found.append((path, None if old is missing else old, None if new is missing else new))
    return found


#: The figure's titles and axis labels, by their keys' first part.
TEXT_PARTS = {"left": "Left title", "center": "Title", "right": "Right title",
              "xlabel": "x-axis label", "ylabel": "y-axis label"}


def _text_name(group: str, key: str) -> str:
    """A title's or axis label's setting ('left_size': 'Left title size')."""
    whose = {"titles": "Title", "axes": "Axis labels", "legend": "Legend"}[group]
    if group == "legend" and key == "show":
        return "Legend"
    for part, words in TEXT_PARTS.items():
        if key == part:
            return words
        if key.startswith(part + "_"):
            whose, key = words, key[len(part) + 1:]
            break
    rest = NAMES.get(key, key.replace("_", " "))
    return f"{whose} {rest.lower()}"


def _name(path: Sequence) -> str:
    """The words for a key: the last named one, with its owner's when it is a
    plain word (Coastlines width)."""
    keys = [str(k) for k in path if not isinstance(k, int)]
    if not keys:
        return "Setting"
    if len(keys) == 2 and keys[0] in ("titles", "axes", "legend"):
        return _text_name(keys[0], keys[1])
    last = keys[-1]
    words = NAMES.get(last, last.replace("_", " ").strip().capitalize())
    if words.islower() and len(keys) > 1:      # (width, color: whose?)
        owner = NAMES.get(keys[-2], keys[-2].replace("_", " ").capitalize())
        return f"{owner} {words}"
    return words


def _value(v: Any) -> str:
    if v is None:
        return "default"
    if isinstance(v, float):
        return f"{v:g}"
    text = str(v)
    return text if len(text) <= SHORT_VALUE and not isinstance(v, (list, dict)) else ""


def _where(section: str, path: Sequence, layer_names: Sequence[str]) -> str:
    if section == "layers":
        i = path[0] if path and isinstance(path[0], int) else None
        if i is not None and 0 <= i < len(layer_names):
            return layer_names[i]
        return "A layer"
    if section == "figure":
        return "Overlays" if path and path[0] in OVERLAY_KEYS else "Figure"
    return "Map"


def _one(section: str, path: Tuple, old: Any, new: Any) -> Tuple[str, str]:
    """(short, full) for one change."""
    keys = path[1:] if section == "layers" else path
    if section == "layers" and keys and keys[0] == "settings":
        keys = keys[1:]
    if section == "layers" and keys == ("visible",):
        return ("showing" if new else "hiding"), ("Shown" if new else "Hidden")
    name = _name(keys)
    if isinstance(new, bool) and (isinstance(old, bool) or old is None):
        on = "on" if new else "off"
        return name, f"{name} {on}"
    if keys and keys[-1] == "projection":        # (its name, not its key)
        from esdtools.core.caption import projection_label
        old = projection_label({"projection": old}) if old else old
        new = projection_label({"projection": new}) if new else new
    a = "" if old is None else _value(old)
    b = _value(new)
    if isinstance(new, str) and isinstance(old, str) and (len(new) > SHORT_VALUE or
                                                          len(old) > SHORT_VALUE):
        return name, f"{name} changed" if old and new else (f"{name} added" if new else
                                                           f"{name} removed")
    if b:
        return name, (f"{name} {a} \u2192 {b}" if a else f"{name} \u2192 {b}")
    return name, name


def step_words(before: Dict[str, Any], after: Dict[str, Any],
               layer_names: Sequence[str] = ()) -> StepWords:
    """What changed from `before` to `after` (two snapshots), in words."""
    found: List[Tuple[str, Tuple, Any, Any]] = []
    for section in ("layers", "map", "figure"):
        b, a = (before or {}).get(section), (after or {}).get(section)
        if section == "layers":
            b = {i: x for i, x in enumerate(b or [])}
            a = {i: x for i, x in enumerate(a or [])}
        for path, old, new in _changes(b or {}, a or {}):
            found.append((section, path, old, new))
    if not found:
        return StepWords("change", "A change", "")
    view = [f for f in found if f[0] == "map" and f[1] and f[1][0] in VIEW_KEYS]
    if view and len(view) == len(found):
        return StepWords("Pan and zoom", "Pan and zoom", "Map")
    found = [f for f in found if f not in view] or found
    places = []
    for section, path, _o, _n in found:
        place = _where(section, path, layer_names)
        if place not in places:
            places.append(place)
    where = ", ".join(places[:2]) + (" …" if len(places) > 2 else "")
    # Layers shown or hidden: named by the layers ("Layer 2 hidden").
    seen = [f for f in found if f[0] == "layers" and f[1][1:] == ("visible",)]
    if seen and len(seen) == len(found):
        word = "shown" if all(f[3] for f in seen) else (
            "hidden" if not any(f[3] for f in seen) else "shown or hidden")
        verb = {"shown": "showing", "hidden": "hiding"}.get(word, "showing or hiding")
        return StepWords(verb, f"{where} {word}", "")
    section, path, old, new = found[0]
    short, full = _one(section, path, old, new)
    # (several leaves of one setting, as a line's color and width, or a
    # colormap and its Reverse: one name, the first's)
    names = {_one(s, p, o, n)[0] for s, p, o, n in found}
    key = short.lower().split()[-1] if short else ""
    others = [n for n in names if n != short and key not in n.lower()]
    if others:
        full = f"{short} and {len(others)} more"
    return StepWords(short, full, where)
