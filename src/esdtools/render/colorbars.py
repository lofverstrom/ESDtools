"""
colorbars.py

Colorbars: what a layer hands over for one (_Bar), their ticks and
tick labels, their text sizes, and placing them round the map.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.render.defaults import cbar_geometry, MINOR_MODES, TICK_DIRS
from esdtools.render.layer_data import LayerData
from esdtools.render.levels import fill_units, parse_tick_labels


@dataclass
class _Bar:
    mappable: Any
    label: str
    orientation: str
    extend: str
    ticks: Optional[np.ndarray]
    width: float
    height: float
    pad: float
    scale: float
    font: Dict[str, Any] = field(default_factory=dict)
    record: Optional[Dict[str, Any]] = None
    #: Which layer it belongs to (its place in the list drawn), and its axes once placed.
    owner: int = -1
    cax: Any = None


def shaded(s: Dict[str, Any]) -> bool:
    """Whether a filled or gridded layer draws its colors (Hatching card:
    off, only the hatching; a gridded layer's cells as outlines only: off)."""
    return s.get("shading", True) is not False and s.get("cells") != "edges"


def one_color(s: Dict[str, Any]) -> str:
    """The one color a filled or gridded layer is drawn in instead of its
    colormap ("" when it uses the colormap)."""
    c = s.get("one_color")
    return c if isinstance(c, str) and c.startswith("#") else ""


def _bar_for(d: LayerData, mappable, extend: str = "neither", ticks=None,
             entry: Optional[Dict[str, Any]] = None) -> Optional[_Bar]:
    """The layer's colorbar, or None when it has none. With `mappable` None
    it is a stand-in that only takes up its place (a layer whose drawing is
    reused from before; see render_view)."""
    s = d.settings
    if not s.get("colorbar", True) or not shaded(s) or one_color(s):
        return None                            # (one color: nothing for a colorbar to say)
    width, height, pad = cbar_geometry(s)
    from esdtools.core.unit_text import shown as shown_units
    return _Bar(mappable, fill_units(s.get("cbar_label") or d.label, shown_units(d.units),
                                     getattr(d, "variable", ""), getattr(d, "long_name", "")),
                s.get("cbar_orientation", "horizontal"),
                extend, ticks, width, height, pad, float(s.get("cbar_scale") or 1.0),
                {"size": s.get("cbar_label_size"), "weight": s.get("cbar_label_weight", "normal"),
                 "family": s.get("cbar_label_family") or None,
                 "style": s.get("cbar_label_style", "normal"),
                 "color": s.get("cbar_label_color") or None,
                 "tick_size": s.get("cbar_tick_size"),
                 "tick_weight": s.get("cbar_tick_weight", "normal"),
                 "tick_family": s.get("cbar_tick_family") or None,
                 "tick_style": s.get("cbar_tick_style", "normal"),
                 "tick_color": s.get("cbar_tick_color") or None,
                 "marks": tick_marks(s), "label_gap": _pt(s.get("cbar_label_gap")),
                 "label_shift": _pt(s.get("cbar_label_shift")),
                 "tick_gap": _pt(s.get("cbar_tick_gap")),
                 "tick_shift": _pt(s.get("cbar_tick_shift"))}, entry)


def _pt(v) -> float:
    try:
        f = float(v or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return f if f == f else 0.0


def tick_marks(s: Dict[str, Any]) -> Dict[str, Any]:
    """A colorbar's tick-mark settings, checked, with the scale applied."""
    def num(key, default, lo, hi):
        try:
            v = float(s.get(key))
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, v)) if math.isfinite(v) else default

    scale = num("cbar_scale", 1.0, 0.3, 3.0)
    direction = s.get("cbar_tick_dir") if s.get("cbar_tick_dir") in TICK_DIRS else "out"
    minor = s.get("cbar_minor") if s.get("cbar_minor") in MINOR_MODES else "off"
    labels, _err = parse_tick_labels(s.get("cbar_tick_labels") or "")
    return {"dir": direction,
            "length": num("cbar_tick_length", 3.5 * scale, 0.0, 30.0),
            "width": num("cbar_tick_width", 0.8 * scale, 0.0, 10.0),
            "color": s.get("cbar_tick_mark_color") or None,
            "labels": labels,
            "rotation": num("cbar_tick_rotation", 0.0, -90.0, 90.0),
            "minor": minor,
            "minor_n": int(num("cbar_minor_n", 4, 1, 20)),
            "minor_length": num("cbar_minor_length", 2.0 * scale, 0.0, 30.0),
            "minor_width": num("cbar_minor_width", 0.6 * scale, 0.0, 10.0),
            "minor_dir": (s.get("cbar_minor_dir") if s.get("cbar_minor_dir") in TICK_DIRS
                          else direction),
            "minor_beyond": bool(s.get("cbar_minor_beyond", False))}


def style_colorbar_ticks(cb, orientation: str, marks: Dict[str, Any], label_color: str,
                         mark_color: str, label_size: float) -> None:
    """Direction, length, width and color of a colorbar's ticks, words for
    numbers, the numbers' angle, and minor ticks. The same function body is
    written into exported scripts (see export_code), so both agree."""
    from matplotlib.ticker import AutoMinorLocator, Locator, NullFormatter, NullLocator
    axis = cb.ax.xaxis if orientation != "vertical" else cb.ax.yaxis

    class _Within(Locator):
        """Another locator's ticks, only those between the first and last
        numbered (major) ticks: no minor ticks past the end ones."""

        def __init__(self, inner):
            self.inner = inner

        def set_axis(self, ax):
            super().set_axis(ax)
            self.inner.set_axis(ax)

        def __call__(self):
            vals = list(self.inner())
            majors = list(self.axis.get_majorticklocs()) if self.axis is not None else []
            if not majors:
                return vals
            lo, hi = min(majors), max(majors)
            eps = 1e-9 * max(abs(hi - lo), 1.0)
            return [v for v in vals if lo - eps <= v <= hi + eps]

    if marks["labels"]:
        cb.set_ticks([v for v, _t in marks["labels"]], labels=[t for _v, t in marks["labels"]])
    cb.ax.tick_params(which="both", colors=mark_color, labelcolor=label_color,
                      labelsize=label_size)
    cb.ax.tick_params(which="major", direction=marks["dir"], length=marks["length"],
                      width=marks["width"])
    if marks["minor"] == "off":
        axis.set_minor_locator(NullLocator())
    else:
        if marks["minor"] == "auto":
            cb.minorticks_on()
        else:
            axis.set_minor_locator(AutoMinorLocator(marks["minor_n"] + 1))
        if not marks.get("minor_beyond", False):
            axis.set_minor_locator(_Within(axis.get_minor_locator()))
        axis.set_minor_formatter(NullFormatter())
        cb.ax.tick_params(which="minor", direction=marks["minor_dir"],
                          length=marks["minor_length"], width=marks["minor_width"])
    angle = marks["rotation"]
    if angle:
        axis.set_tick_params(which="major", labelrotation=angle)
        for lbl in axis.get_majorticklabels():
            lbl.set_rotation_mode("anchor")
            if orientation != "vertical":
                lbl.set_ha("right" if angle > 0 else "left")
                lbl.set_va("top")
            else:
                lbl.set_ha("left")
                lbl.set_va("center")


def _cbar_scale(d) -> float:
    try:
        return float(d.settings.get("cbar_scale") or 1.0)
    except (TypeError, ValueError):
        return 1.0


#: A colorbar's text sizes at scale 1 (points) unless set: its label, its numbers.
LABEL_PT, TICK_PT = 12.0, 10.0


def _shift_text(fig, cb, orientation: str, font: Dict[str, Any]) -> None:
    """The colorbar's label and numbers moved as the Colorbar window says:
    the numbers further from the bar (tick_gap, on top of matplotlib's pad),
    and both along the bar (label_shift, tick_shift), in points. Borrowed:
    matplotlib's ScaledTranslation, an offset in inches added to a text's
    transform (https://matplotlib.org/stable/users/explain/artists/transforms_tutorial.html)."""
    from matplotlib.transforms import ScaledTranslation
    vertical = orientation == "vertical"
    axis = cb.ax.yaxis if vertical else cb.ax.xaxis
    gap = float(font.get("tick_gap") or 0.0)
    if gap:
        cb.ax.tick_params(which="major", pad=3.5 + gap)

    def along(text, pts):
        if not pts:
            return
        dx, dy = (0.0, pts / 72.0) if vertical else (pts / 72.0, 0.0)
        text.set_transform(text.get_transform() + ScaledTranslation(dx, dy,
                                                                    fig.dpi_scale_trans))
    along(axis.label, float(font.get("label_shift") or 0.0))
    shift = float(font.get("tick_shift") or 0.0)
    if shift:
        for tick in axis.get_major_ticks():
            along(tick.label1, shift)
            along(tick.label2, shift)


def cbar_font_sizes(s: Dict[str, Any]) -> Tuple[float, float]:
    """(label size, tick label size) of a colorbar, in points."""
    try:
        scale = float(s.get("cbar_scale") or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    label = s.get("cbar_label_size")
    tick = s.get("cbar_tick_size")
    # Defaults: 12 pt for the label and 10 pt for the numbers, times the scale.
    return float(label or LABEL_PT * scale), float(tick or TICK_PT * scale)


def cbar_text_room(s: Dict[str, Any], orientation: str, label: str = "x") -> float:
    """Points a colorbar's text needs beyond the bar itself: tick labels and
    the title (below a horizontal bar, to the right of a vertical one), with
    a little air, so the title is never cut off at the figure's edge."""
    label_pt, tick_pt = cbar_font_sizes(s)
    text = (s.get("cbar_label") or label or "").strip()
    lines = text.count("\n") + 1 if text else 0
    title = lines * label_pt * 1.3 + (4 if lines else 0)     # and matplotlib's labelpad
    # (Moved further from the bar: that much more room; closer: no less.)
    title += max(0.0, _pt(s.get("cbar_label_gap"))) + max(0.0, _pt(s.get("cbar_tick_gap")))
    marks = s.get("_marks") or tick_marks(s)
    # The longest number (or word), in characters: "-1234.5" by default.
    chars = max([len(t) for _v, t in marks["labels"]] or [7])
    width = tick_pt * 0.62 * chars             # the label's run of text
    height = tick_pt * 1.3                     # one line
    angle = math.radians(abs(marks["rotation"]))
    outward = marks["length"] if marks["dir"] in ("out", "inout") else 0.0
    if orientation == "vertical":
        across = width * math.cos(angle) + height * math.sin(angle)
    else:
        across = height * math.cos(angle) + width * math.sin(angle)
    ticks = across + outward + 5.5             # the labels, the tick marks and their pad
    return ticks + title + 8


def figure_inches(fig):
    """A figure's size in inches; a SubFigure (a panel, composer.py) has no
    get_size_inches: its box over the dpi, then."""
    if hasattr(fig, "get_size_inches"):
        return tuple(fig.get_size_inches())
    return (fig.bbox.width / fig.dpi, fig.bbox.height / fig.dpi)


def _place_colorbars(fig, pos, bars: List[_Bar], pal: Dict[str, str],
                     below: float = 0.0, beside: float = 0.0):
    """Put each colorbar against the map's drawn outline, as sized by the user.

    Sizes are fractions of the map, so a colorbar keeps its proportions
    whatever the projection's shape. Several horizontal bars stack downwards;
    several vertical ones stack to the right. `below` and `beside` (figure
    fractions) keep them clear of the gridline labels and axis titles.
    """
    text = pal["label"]
    W_pt, H_pt = (float(v) * 72.0 for v in figure_inches(fig))
    y_next = pos.y0 - below
    x_next = pos.x1 + beside
    for bar in bars:
        s = bar.scale
        # Scale multiplies the whole bar: its size as well as its text.
        w, h = bar.width * s * pos.width, bar.height * s * pos.height
        # Room for the tick labels and the title, in points (see cbar_text_room).
        font = bar.font or {}
        room = cbar_text_room({"cbar_scale": s, "cbar_label": bar.label,
                               "cbar_label_size": font.get("size"),
                               "cbar_tick_size": font.get("tick_size"),
                               "_marks": font.get("marks")}, bar.orientation)
        if bar.orientation == "vertical":
            h = min(h, pos.height)
            x = x_next + bar.pad * pos.width
            y = pos.y0 + (pos.height - h) / 2
            x_next = x + w + room / W_pt
        else:
            w = min(w, pos.width)
            x = pos.x0 + (pos.width - w) / 2
            y = y_next - bar.pad * pos.height - h
            y_next = y - room / H_pt
        if bar.mappable is None:              # a stand-in: its drawing is reused
            continue
        cax = fig.add_axes([x, y, max(w, 0.002), max(h, 0.002)])
        cax._cp_colorbar = True               # (draw.save's "Colorbars only" finds it)
        bar.cax = cax
        cb = fig.colorbar(bar.mappable, cax=cax, orientation=bar.orientation,
                          extend=bar.extend)
        if bar.ticks is not None:
            from matplotlib.ticker import FuncFormatter
            cb.set_ticks(list(bar.ticks))
            # Short numbers: 12.3 rather than 12.32338, 0.013 rather than 1.3e-2 x 10^0.
            fmt = FuncFormatter(lambda v, _p: f"{v:.4g}")
            (cb.ax.xaxis if bar.orientation != "vertical" else cb.ax.yaxis).set_major_formatter(fmt)
            (cb.ax.xaxis if bar.orientation != "vertical" else cb.ax.yaxis).set_minor_formatter(
                FuncFormatter(lambda v, _p: ""))
        font = bar.font or {}
        label_color = font.get("color") or text
        label_kw = {"fontsize": float(font.get("size") or LABEL_PT * s),
                    "fontweight": font.get("weight") or "normal",
                    "fontstyle": font.get("style") or "normal"}
        if font.get("family"):
            label_kw["fontfamily"] = font["family"]
        # (matplotlib's labelpad is 4 pt: the Gap is on top of it.)
        cb.set_label(bar.label, color=label_color,
                     labelpad=4.0 + float(font.get("label_gap") or 0.0), **label_kw)
        tick_color = font.get("tick_color") or text
        tick_size = float(font.get("tick_size") or TICK_PT * s)
        marks = font.get("marks") or tick_marks({})
        mark_color = marks.get("color") or tick_color
        style_colorbar_ticks(cb, bar.orientation, marks, tick_color, mark_color, tick_size)
        tick_kw = {"fontweight": font.get("tick_weight") or "normal",
                   "fontstyle": font.get("tick_style") or "normal"}
        if font.get("tick_family"):
            tick_kw["fontfamily"] = font["tick_family"]
        for lbl in list(cb.ax.get_xticklabels()) + list(cb.ax.get_yticklabels()):
            lbl.set_fontweight(tick_kw["fontweight"])
            lbl.set_fontstyle(tick_kw["fontstyle"])
            if "fontfamily" in tick_kw:
                lbl.set_fontfamily(tick_kw["fontfamily"])
        _shift_text(fig, cb, bar.orientation, font)
        cb.outline.set_edgecolor(pal["outline"])
        if bar.record is not None:
            bar.record["bar"] = {"rect": [x, y, max(w, 0.002), max(h, 0.002)],
                                 "orientation": bar.orientation, "extend": bar.extend,
                                 "ticks": None if bar.ticks is None else list(map(float, bar.ticks)),
                                 "label": bar.label, "label_kw": label_kw, "color": label_color,
                                 "tick_color": tick_color, "tick_kw": tick_kw,
                                 "tick_size": tick_size, "marks": marks,
                                 "mark_color": mark_color,
                                 "outline": pal["outline"]}
