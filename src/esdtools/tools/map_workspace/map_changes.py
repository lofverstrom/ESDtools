"""
map_changes.py

What did I change? The Map and Overlays tabs' settings that differ from
what a new map starts with, by the box (card) they are set in, as a layer's
tab shows them (tools/plotter/layer_changes.py): "2 changed" beside a box's
heading, the settings named in its tooltip, a click its Reset.

    changes(map_state, start_state, figure, default_figure, items)
        -> {"MAP CONTENT": ["Coastlines: off", ...], "TITLES": [...], ...}

`start_state` is the map a new plot starts with (Settings: map style,
background, detail), so a preference is not a change. No Qt: tested on its
own (tests/test_map_changes.py).
"""
from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Tuple

#: The map content's keys, by the box that sets them.
CONTENT_CARDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("MAP CONTENT", ("background", "borders", "coastlines", "countries", "fill", "fill_scale",
                     "lakes", "line_scale", "lines", "relief_scale", "rivers", "scale",
                     "style")),
    ("GRIDLINES & LABELS", ("gridlines", "labels", "label_style", "grid")),
    ("VIEW", ("edge", "circular")),
    ("CITIES", ("capitals", "cities", "city_style", "named_cities")),
    ("DAY & NIGHT", ("daynight", "night")),
)
#: Keys inside the content's dicts that belong to another box.
MOVED = {("grid", "marked"): "MARKED LINES", ("edge", "figure_color"): "PLOT BACKGROUND"}
#: Keys worked out from others, not settings of their own: never a change.
#: (night.top: True when Draw over is Arrows, kept for older code; a map's
#: state has it, the map a new plot starts with may not.)
DERIVED = {("night", "top")}
#: The figure options' parts, by box.
FIGURE_CARDS = (("TITLES", "titles"), ("AXIS LABELS", "axes"), ("LEGEND", "legend"),
                ("STANDARD REGIONS", "regions"), ("MAP INSET", "inset"))
#: Words for some keys (the rest: the key with spaces).
NAMES = {"fill": "Land and ocean colors", "label_style": "Label settings", "lines": "Line styles",
         "edge": "Shape and frame", "figure_color": "Background", "marked": "Marked lines",
         "named_cities": "Named cities", "city_style": "City look", "daynight": "Day and night",
         "zoom": "Zoom", "ox": "Pan", "oy": "Pan", "region": "Region",
         # (the map inset's)
         "dx": "X", "dy": "Y", "coast": "Coastlines", "coast_color": "Coastline color",
         "coast_width": "Coastline width", "shade_alpha": "Shade opacity",
         "grid_color": "Gridline color", "grid_width": "Gridline width",
         "show_box": "Box on the map"}


def _plain(v: Any) -> Any:
    """Numbers as floats (8 and 8.0 are the same setting), all the way down."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def _same(a: Any, b: Any) -> bool:
    try:
        return json.dumps(_plain(a), sort_keys=True, default=str) == \
            json.dumps(_plain(b), sort_keys=True, default=str)
    except (TypeError, ValueError):
        return a == b


def _words(path: Iterable[str]) -> str:
    parts = [NAMES.get(p, str(p).replace("_", " ")) for p in path]
    text = ": ".join(dict.fromkeys(parts))              # (a name once)
    return text[:1].upper() + text[1:]


def _diff(now: Any, start: Any, path: Tuple[str, ...] = ()) -> List[Tuple[str, ...]]:
    """The paths (key, sub-key ...) where `now` differs from `start`."""
    if isinstance(now, dict) and isinstance(start, dict):
        out: List[Tuple[str, ...]] = []
        for k in sorted(set(now) | set(start), key=str):
            if k.startswith("_"):
                continue
            out += _diff(now.get(k), start.get(k), path + (k,))
        return out
    return [] if _same(now, start) else [path]


def changes(state: Optional[Dict[str, Any]], start: Optional[Dict[str, Any]],
            figure: Optional[Dict[str, Any]] = None,
            default_figure: Optional[Dict[str, Any]] = None,
            items: Iterable[Dict[str, Any]] = ()) -> Dict[str, List[str]]:
    """{box title: the settings in it not as a new map has them}."""
    out: Dict[str, List[str]] = {}

    def add(card: str, text: str) -> None:
        if text not in out.setdefault(card, []):
            out[card].append(text)

    state, start = state or {}, start or {}
    if state.get("projection") != start.get("projection"):
        add("PROJECTION", f"Projection: {state.get('projection')}")
    if state.get("projection") == start.get("projection"):
        for path in _diff(state.get("params") or {}, start.get("params") or {}):
            add("PARAMETERS", _words(path))
    for key in ("zoom", "ox", "oy", "region"):
        if not _same(state.get(key), start.get(key)):
            add("VIEW", _words((key,)))
    content, first = state.get("content") or {}, start.get("content") or {}
    for card, keys in CONTENT_CARDS:
        for key in keys:
            for path in _diff(content.get(key), first.get(key), (key,)):
                if tuple(path[:2]) in DERIVED:
                    continue
                where = MOVED.get(path[:2], card)
                add(where, _words(path[1:2] if where != card else path[:2]))
    figure, default_figure = figure or {}, default_figure or {}
    for card, key in FIGURE_CARDS:
        for path in _diff(figure.get(key) or {}, default_figure.get(key) or {}):
            add(card, _words(path))
    for i, it in enumerate(it for it in items or () if not it.get("grid")):
        what = str(it.get("kind", "item")).capitalize()
        name = str(it.get("text") or it.get("label") or "").strip()
        add("ON THE MAP", f"{i + 1}. {what}" + (f": {name[:30]}" if name else ""))
    return {k: v for k, v in out.items() if v}
