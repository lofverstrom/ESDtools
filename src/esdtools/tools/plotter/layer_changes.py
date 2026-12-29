"""
layer_changes.py

What did I change? A layer's settings that differ from their defaults, by
the box (card) they are set in on its tab: Colormap 2, Levels & range 1 ...
Each box's heading shows its count ("2 changed", the settings named in its
tooltip) and gets a Reset while it has changes.

    changed_by_card("filled", layer.settings)  # {"COLORMAP": ["cmap", "alpha"], ...}
    copy_style("filled", src.settings, "gridded", dst.settings, ["COLORMAP"])

No Qt: tested on its own (tests/test_layer_changes.py, which also checks
that every setting of every kind has a box).
"""
from __future__ import annotations

from typing import Callable, Dict, List

#: Kept beside the settings, not set in a box (links, automatic choices).
BOOKKEEPING = ("cbar_auto", "shading_auto", "levels_link", "levels_link_text", "draw_z",
               "cbar_sizes")      # (each orientation's sizes, remembered while switching)


def _starts(*prefixes: str) -> Callable[[str], bool]:
    return lambda key: any(key.startswith(p) for p in prefixes)


def _keys(*names: str) -> Callable[[str], bool]:
    return lambda key: key in names


#: Each box's settings, in the order the tab shows the boxes (the first that
#: matches owns a key). By kind: a contour layer's "color" is its lines' color.
RULES: Dict[str, List] = {
    "filled": [
        ("COLORBAR", _starts("cbar_", "colorbar")),
        ("HATCHING", _starts("hatch", "shading")),
        ("SIGNIFICANCE", _starts("sig_")),
        ("LEGEND", _keys("legend_label")),
        ("EDGE OF THE DATA", _keys("cyclic")),
        ("DRAWING ORDER", _keys("draw_order", "above_fill")),
        ("LEVELS & RANGE", lambda k: k in ("range", "level_mode", "levels_text", "levels_as",
                                           "n_levels", "interval", "sym_mode", "sym_value", "tails",
                                           "extend", "over_color", "under_color")
         or k.startswith("norm")),
        ("COLORMAP", lambda k: True),        # (cmap, reverse, one color, opacity, cells ...)
    ],
    "contour": [
        ("HIGHLIGHT", _starts("hl_")),
        ("LABELS", _starts("label")),
        ("LEGEND", _keys("legend_label")),
        ("EDGE OF THE DATA", _keys("cyclic")),
        ("DRAWING ORDER", _keys("draw_order", "above_fill")),
        ("LEVELS & RANGE", _keys("range", "level_mode", "levels_text", "levels_as", "n_levels",
                                 "interval", "sym_mode", "sym_value", "tails", "no_contours")),
        ("LINES", lambda k: True),           # (color, width, style, dashed negatives, opacity)
    ],
    "vector": [
        ("REFERENCE ARROW", _starts("key")),
        ("STREAMLINES", _starts("stream_")),
        ("BARBS", _starts("barb_")),
        ("LEGEND", _keys("legend_label")),
        ("DRAWING ORDER", _keys("draw_order", "above_fill")),
        ("COLORS", _keys("color", "edge_color", "edge_width", "flag_color", "alpha")),
        ("ARROWS", lambda k: True),
    ],
    "line": [
        ("ERROR BARS", _starts("err_")),
        ("TREND & Y AXIS", _keys("y_axis", "trend", "trend_from", "trend_to",
                                 "trend_legend")),
        ("LEGEND", _keys("legend_label")),
        ("DRAWING ORDER", _keys("draw_order", "above_fill")),
        ("LINE AND MARKERS", lambda k: True),
    ],
}
RULES["gridded"] = RULES["filled"]


def card_of(kind: str, key: str) -> str:
    """The box (its heading, upper case) that sets `key` on a `kind` layer's tab."""
    for title, owns in RULES.get(kind, RULES["filled"]):
        if owns(key):
            return title
    return ""


def defaults(kind: str) -> Dict:
    from esdtools.render import map_render as mr
    return mr.settings_for(kind, {})


def changed_keys(kind: str, settings: Dict) -> List[str]:
    """The settings that differ from their defaults (bookkeeping left out)."""
    base = defaults(kind)
    out = []
    for key, value in (settings or {}).items():
        if key in BOOKKEEPING or key.startswith("_"):
            continue
        if key in base and base[key] == value:
            continue
        if key not in base and value in (None, "", False):
            continue
        out.append(key)
    return out


def changed_by_card(kind: str, settings: Dict) -> Dict[str, List[str]]:
    """{box: [its changed settings]} (only boxes with changes)."""
    out: Dict[str, List[str]] = {}
    for key in changed_keys(kind, settings):
        title = card_of(kind, key)
        if title:
            out.setdefault(title, []).append(key)
    return out


def keys_of(kind: str, title: str) -> List[str]:
    """Every setting a box sets (for its Reset)."""
    title = title.upper()
    return [k for k in defaults(kind) if card_of(kind, k) == title]


def name_list(keys: List[str]) -> List[str]:
    """The settings' names, each once, in order: ["Opacity", "Colormap"]."""
    from esdtools.core.history_words import NAMES
    seen: List[str] = []
    for key in keys:
        words = NAMES.get(key, key.replace("_", " ").strip().capitalize())
        if words not in seen:
            seen.append(words)
    return seen


def name_values(keys: List[str], settings: Dict) -> List[str]:
    """Each setting's name and what it is now: ["Opacity: 0.7", "Colormap: RdBu"]
    (a long or odd value: the name alone)."""
    from esdtools.core.history_words import NAMES, _value
    out: List[str] = []
    for key in keys:
        words = NAMES.get(key, key.replace("_", " ").strip().capitalize())
        value = settings.get(key)
        if isinstance(value, bool):
            shown = "on" if value else "off"
        else:
            shown = _value(value) if value is not None else ""
        row = f"{words}: {shown}" if shown else words
        if row not in out:
            out.append(row)
    return out


def names(keys: List[str]) -> str:
    """The settings' names on one line: "Opacity, Colormap"."""
    return ", ".join(name_list(keys))


# ---------------------------------------------------------------------------
# Copy a layer's style (a layer's right-click › Copy style to…)
# ---------------------------------------------------------------------------
#: The boxes not ticked at first: they are the layer's own (its legend words,
#: its place among the others).
NOT_AT_FIRST = ("LEGEND", "DRAWING ORDER")


def parts(kind: str) -> List[str]:
    """The boxes of a `kind` layer's style, in the tab's order."""
    order = {"filled": ["COLORMAP", "LEVELS & RANGE", "COLORBAR", "HATCHING", "SIGNIFICANCE",
                        "LEGEND", "EDGE OF THE DATA", "DRAWING ORDER"],
             "contour": ["LEVELS & RANGE", "LINES", "HIGHLIGHT", "LABELS", "LEGEND",
                         "EDGE OF THE DATA", "DRAWING ORDER"],
             "vector": ["COLORS", "ARROWS", "REFERENCE ARROW", "STREAMLINES", "BARBS",
                        "LEGEND", "DRAWING ORDER"],
             "line": ["LINE AND MARKERS", "ERROR BARS", "TREND & Y AXIS", "LEGEND",
                      "DRAWING ORDER"]}
    return list(order.get(kind, order["filled"]))


def shared_keys(src_kind: str, dst_kind: str, part: str) -> List[str]:
    """The settings of box `part` (of a `src_kind` layer) that a `dst_kind`
    layer has too (a contour layer has no colormap)."""
    theirs = defaults(dst_kind)
    return [k for k in keys_of(src_kind, part) if k in theirs]


def copy_style(src_kind: str, src: Dict, dst_kind: str, dst: Dict,
               chosen: List[str]) -> List[str]:
    """`dst` (a layer's settings) takes `src`'s settings in the boxes `chosen`,
    where it has them: a setting at its default in `src` goes back to the
    default in `dst`. Returns the settings copied."""
    import copy as _copy
    done = []
    for part in chosen:
        for key in shared_keys(src_kind, dst_kind, part):
            if key in src:
                dst[key] = _copy.deepcopy(src[key])
            else:
                dst.pop(key, None)
            done.append(key)
    if "levels_text" in done:                   # (copied as numbers: not linked)
        for key in ("levels_link", "levels_link_text"):
            dst.pop(key, None)
    if "colorbar" in done:
        dst.pop("cbar_auto", None)
    return done
