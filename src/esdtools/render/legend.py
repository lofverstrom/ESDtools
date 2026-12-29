"""
legend.py

The figure's legend: one entry per layer that has a Legend label (the
layer's tab › Legend label; empty by default, so no entry), laid out as the
Overlays tab's Legend card says (where, frame, colors, text size, columns,
a title).

Each layer is shown as it is drawn: a filled or gridded layer as a little
strip of its colormap, contour lines as a line in their color, width and
pattern (and the highlighted lines as their own entry when they have a
label), vectors as an arrow in their color, a line plot as its line.

Borrowed: matplotlib's Axes.legend, Legend's handler_map and HandlerBase
(https://matplotlib.org/stable/users/explain/axes/legend_guide.html), the
"implementing a custom legend handler" pattern.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple
from esdtools.core.text_breaks import breaks

#: Where the legend was drawn, for the interactive canvas (its X and Y
#: boxes show it): set `.sink` to a dict and render_view fills in
#: "corner", the legend's top-left corner in the plot's fractions.
CAPTURE = threading.local()

#: Where the legend goes: (words, matplotlib's loc, or "outside right/below").
LOCATIONS = (("Best place", "best"), ("Upper right", "upper right"),
             ("Upper left", "upper left"), ("Lower left", "lower left"),
             ("Lower right", "lower right"), ("Upper center", "upper center"),
             ("Lower center", "lower center"), ("Center left", "center left"),
             ("Center right", "center right"), ("Center", "center"),
             ("Outside, right", "outside right"), ("Outside, below", "outside below"),
             ("At x, y", "manual"))
#: Shown: when a layer has a label (auto), always (on: line plots name their
#: lines), or never (off: the default; Overlays › Legend › Show, or a layer
#: given a label, switches it on).
SHOW = (("When a layer has a label", "auto"), ("On", "on"), ("Off", "off"))

DEFAULTS: Dict[str, Any] = {
    "show": "off", "loc": "best", "title": "", "font_size": 12.0, "text_color": None,
    "frame": True, "face": None, "edge": None, "alpha": 0.85, "ncol": 1,
    # At X, Y: the top-left corner, as a share of the plot (0..1, outside
    # beyond); the room inside the box and between entries (text heights).
    "x": 0.02, "y": 0.98, "pad": 0.4, "spacing": 0.5,
    # The frame's line width (pt); the box's width as a share of the plot's
    # (0: as wide as its entries need; 1: the plot's width); each entry's
    # key (its line, arrow or colormap strip): its length and height, in
    # text heights (matplotlib's handlelength, handleheight).
    "edge_width": 0.8, "width": 0.0, "key_length": 2.0, "key_height": 0.7,
}


def _num(v, default: float, lo: float, hi: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, f)) if f == f else default


def placement(lg: Dict[str, Any]) -> Dict[str, Any]:
    """matplotlib's legend keywords for where it goes (and, with a Box
    width, how wide: mode="expand" over a box that wide)."""
    loc = str(lg.get("loc") or "best")
    width = _num(lg.get("width"), 0.0, 0.0, 3.0)
    if width > 0:
        return _wide_placement(lg, loc, width)
    if loc == "outside right":
        return {"loc": "upper left", "bbox_to_anchor": (1.02, 1.0), "borderaxespad": 0.0}
    if loc == "outside below":
        return {"loc": "upper center", "bbox_to_anchor": (0.5, -0.08), "borderaxespad": 0.0}
    if loc == "manual":
        return {"loc": "upper left", "borderaxespad": 0.0,
                "bbox_to_anchor": (_num(lg.get("x"), 0.02, -0.5, 1.5),
                                   _num(lg.get("y"), 0.98, -0.5, 1.5))}
    return {"loc": loc}


def _wide_placement(lg: Dict[str, Any], loc: str, width: float) -> Dict[str, Any]:
    """A legend `width` of the plot wide: matplotlib's mode="expand" over a
    box (x0, y, width, 0), its edge where `loc` puts the legend. Borrowed:
    matplotlib's legend guide, "mode: expand"
    (https://matplotlib.org/stable/users/explain/axes/legend_guide.html)."""
    pad = 0.02
    if loc == "manual":
        x0 = _num(lg.get("x"), 0.02, -0.5, 1.5)
        return {"loc": "upper left", "bbox_to_anchor": (x0, _num(lg.get("y"), 0.98, -0.5, 1.5),
                                                        width, 0.0),
                "mode": "expand", "borderaxespad": 0.0}
    if loc == "outside right":
        return {"loc": "upper left", "bbox_to_anchor": (1.02, 1.0, width, 0.0),
                "mode": "expand", "borderaxespad": 0.0}
    if loc == "outside below":
        return {"loc": "upper left", "bbox_to_anchor": (0.5 - width / 2, -0.08, width, 0.0),
                "mode": "expand", "borderaxespad": 0.0}
    words = "upper right" if loc == "best" else loc
    vert = "upper" if "upper" in words else "lower" if "lower" in words else "center"
    x0 = (pad if "left" in words else 1.0 - pad - width if "right" in words
          else 0.5 - width / 2)
    if width <= 1.0:
        x0 = max(0.0, min(x0, 1.0 - width))     # (the plot's width: edge to edge)
    y = {"upper": 1.0 - pad, "lower": pad, "center": 0.5}[vert]
    return {"loc": f"{vert} left", "bbox_to_anchor": (x0, y, width, 0.0), "mode": "expand",
            "borderaxespad": 0.0}


def settings(opts: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in ((opts or {}).get("legend") or {}).items() if k in DEFAULTS})
    return out


def entries(layers: Sequence[Any], opts: Optional[Dict[str, Any]] = None
            ) -> List[Tuple[Any, str, str]]:
    """(layer, label, what) for each entry: "what" is "main", or "highlight"
    for a contour layer's highlighted lines."""
    lg = settings(opts)
    if lg["show"] == "off":
        return []
    lines_by_name = lg["show"] == "on"
    out = []
    for d in layers:
        s = getattr(d, "settings", {}) or {}
        if s.get("_ghost"):
            continue                        # (Swipe compare's other side: render/swipe.py)
        label = str(s.get("legend_label") or "").strip()
        if not label and lines_by_name and getattr(d, "kind", "") == "line":
            label = str(getattr(d, "name", "") or "")
        if label and s.get("trend") == "linear" and s.get("trend_legend", True):
            # The line's trend, said after its name (core/line_extras).
            from esdtools.render.section_render import trend_words
            words = trend_words(d)
            if words:
                label = f"{label} (trend {words})"
        if label:
            out.append((d, label, "main"))
        hl = str(s.get("hl_legend_label") or "").strip()
        if hl and getattr(d, "kind", "") == "contour" and _hl_first(s) is not None:
            out.append((d, hl, "highlight"))
    return out


def _hl_first(s: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A contour layer's first highlighted line (its legend entry's look), or None."""
    from esdtools.render.fields import highlight_lines
    lines = highlight_lines(s)
    return lines[0] if lines else None


def legend_on(layers: Sequence[Any], opts: Optional[Dict[str, Any]] = None) -> bool:
    return bool(entries(layers, opts))


class CmapStrip:
    """A legend handle that stands for a colormap (drawn by CmapHandler)."""

    def __init__(self, cmap, alpha: float = 1.0):
        self.cmap, self.alpha = cmap, alpha

    def get_label(self) -> str:                # (matplotlib asks)
        return ""


def _handler_map():
    from matplotlib.legend_handler import HandlerBase
    from matplotlib.patches import Rectangle

    class CmapHandler(HandlerBase):
        """A strip of the colormap, in N little boxes, in the legend's handle box."""

        def create_artists(self, legend, orig, xdescent, ydescent, width, height,
                           fontsize, trans):
            n = 16
            boxes = []
            for i in range(n):
                r = Rectangle((xdescent * -1 + width * i / n, -ydescent), width / n + 0.2,
                              height, facecolor=orig.cmap((i + 0.5) / n), edgecolor="none",
                              alpha=orig.alpha, transform=trans)
                boxes.append(r)
            return boxes

    return {CmapStrip: CmapHandler()}


def handle_for(d, what: str = "main"):
    """The legend's picture of layer `d` (see the module)."""
    from matplotlib.lines import Line2D
    s = getattr(d, "settings", {}) or {}
    kind = getattr(d, "kind", "")
    if what == "highlight":
        first = _hl_first(s) or {}
        return Line2D([], [], color=first.get("color") or "#000000",
                      linewidth=float(first.get("width") or 2.0),
                      linestyle=first.get("style") or "-")
    if kind in ("filled", "gridded"):
        from esdtools.render.levels import make_cmap
        try:
            cmap = make_cmap(s.get("cmap"), bool(s.get("reverse")))
        except Exception:                      # noqa: BLE001 - its default then
            cmap = make_cmap("viridis")
        return CmapStrip(cmap, float(s.get("alpha", 1.0) or 1.0))
    if kind == "vector":
        return Line2D([], [], color=s.get("color") or "#1B2638", linestyle="none",
                      marker=r"$\rightarrow$", markersize=14)
    if kind == "line":
        from esdtools.render.section_render import line_style
        return Line2D([], [], **line_style(s))
    return Line2D([], [], color=s.get("color") or "#1B2638",
                  linewidth=float(s.get("linewidth", 1.0) or 1.0),
                  linestyle=s.get("linestyle") or "-", marker=s.get("marker") or None,
                  markersize=4)


def draw_legend(ax, layers: Sequence[Any], opts: Optional[Dict[str, Any]] = None,
                text_color: str = "#1B2638", face: str = "#FFFFFF", edge: str = "#C9D2DE"):
    """The legend on `ax` (as an artist of the axes, so it is drawn and saved
    with them), or None when no layer has a label."""
    found = entries(layers, opts)
    if not found:
        return None
    lg = settings(opts)
    handles = [handle_for(d, what) for d, _label, what in found]
    labels = [label for _d, label, _what in found]
    kw = placement(lg)
    try:
        size = max(4.0, min(48.0, float(lg["font_size"])))
    except (TypeError, ValueError):
        size = 12.0
    try:
        ncol = max(1, min(10, int(lg["ncol"])))
    except (TypeError, ValueError):
        ncol = 1
    try:
        alpha = max(0.0, min(1.0, float(lg["alpha"])))
    except (TypeError, ValueError):
        alpha = 0.85
    leg = ax.legend(handles, labels, handler_map=_handler_map(), fontsize=size, ncol=ncol,
                    frameon=bool(lg["frame"]), framealpha=alpha,
                    borderpad=_num(lg.get("pad"), 0.4, 0.0, 4.0),
                    labelspacing=_num(lg.get("spacing"), 0.5, 0.0, 4.0),
                    handlelength=_num(lg.get("key_length"), 2.0, 0.2, 10.0),
                    handleheight=_num(lg.get("key_height"), 0.7, 0.2, 5.0),
                    facecolor=lg["face"] or face, edgecolor=lg["edge"] or edge,
                    title=str(lg["title"] or "") or None, title_fontsize=size,
                    labelcolor=lg["text_color"] or text_color, **kw)
    if leg.get_title() is not None:
        leg.get_title().set_color(lg["text_color"] or text_color)
    leg.get_frame().set_linewidth(_num(lg.get("edge_width"), 0.8, 0.0, 10.0))
    leg.set_zorder(20)
    ax._cp_legend = leg                      # (placed_corner finds it)
    return leg


def placed_corner(fig) -> Optional[Tuple[float, float]]:
    """The legend's top-left corner as drawn, in its axes' fractions (0..1
    inside the plot), or None. Call after the figure is drawn."""
    for ax in fig.axes:
        leg = getattr(ax, "_cp_legend", None)
        if leg is None:
            continue
        try:
            bb = leg.get_window_extent()
            (x0, _y0), (_x1, y1) = ax.transAxes.inverted().transform(
                [[bb.x0, bb.y0], [bb.x1, bb.y1]])
            return (round(float(x0), 3), round(float(y1), 3))
        except Exception:                      # noqa: BLE001 - not shown, that's all
            return None
    return None


def record(layers: Sequence[Any], opts: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The entries as plain values, for an exported script (export_code):
    {"label", "kind": "cmap" | "line" | "arrow", "colors" (cmap: 8 hex
    colors), "color", "lw", "ls"}."""
    from matplotlib.colors import to_hex
    out = []
    for d, label, what in entries(layers, opts):
        h = handle_for(d, what)
        if isinstance(h, CmapStrip):
            out.append({"label": label, "kind": "cmap",
                        "colors": [to_hex(h.cmap((i + 0.5) / 8)) for i in range(8)]})
        elif h.get_linestyle() in ("None", "none", "") and h.get_marker() not in (None, "None"):
            out.append({"label": label, "kind": "arrow", "color": to_hex(h.get_color())})
        else:
            out.append({"label": label, "kind": "line", "color": to_hex(h.get_color()),
                        "lw": float(h.get_linewidth()), "ls": h.get_linestyle()})
    return out


def code_lines(rec: List[Dict[str, Any]], lg: Dict[str, Any], text_color: str,
               face: str, edge: str) -> List[str]:
    """The legend in an exported script (the colormap strips as a row of
    patches, matplotlib's HandlerTuple)."""
    if not rec:
        return []
    lines = ["from matplotlib.lines import Line2D",
             "from matplotlib.patches import Patch",
             "from matplotlib.legend_handler import HandlerTuple",
             "handles, labels = [], []"]
    for e in rec:
        if e["kind"] == "cmap":
            lines.append(f"handles.append(tuple(Patch(facecolor=c, edgecolor='none') "
                         f"for c in {e['colors']!r}))")
        elif e["kind"] == "arrow":
            lines.append(f"handles.append(Line2D([], [], color={e['color']!r}, linestyle='none', "
                         "marker=r'$\\rightarrow$', markersize=14))")
        else:
            lines.append(f"handles.append(Line2D([], [], color={e['color']!r}, "
                         f"linewidth={e['lw']:g}, linestyle={e['ls']!r}))")
        lines.append(f"labels.append({breaks(e['label'])!r})")   # (a typed \\n: a new line)
    where = ", ".join(f"{k}={v!r}" for k, v in placement(lg).items())
    where += (f", borderpad={_num(lg.get('pad'), 0.4, 0.0, 4.0):g}, "
              f"labelspacing={_num(lg.get('spacing'), 0.5, 0.0, 4.0):g}, "
              f"handlelength={_num(lg.get('key_length'), 2.0, 0.2, 10.0):g}, "
              f"handleheight={_num(lg.get('key_height'), 0.7, 0.2, 5.0):g}")
    title = str(lg.get("title") or "")
    lines.append(
        "leg = ax.legend(handles, labels, handler_map={tuple: HandlerTuple(ndivide=None, "
        f"pad=0)}}, {where}, fontsize={float(lg.get('font_size') or 12):g}, "
        f"ncol={int(lg.get('ncol') or 1)}, frameon={bool(lg.get('frame'))}, "
        f"framealpha={float(lg.get('alpha') if lg.get('alpha') is not None else 0.85):g}, "
        f"facecolor={(lg.get('face') or face)!r}, edgecolor={(lg.get('edge') or edge)!r}, "
        f"labelcolor={(lg.get('text_color') or text_color)!r}"
        + (f", title={breaks(title)!r}" if title else "") + ")")
    lines.append(f"leg.get_frame().set_linewidth({_num(lg.get('edge_width'), 0.8, 0.0, 10.0):g})")
    return lines
