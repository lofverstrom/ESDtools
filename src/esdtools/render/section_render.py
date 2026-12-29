"""
section_render.py

Sections, Hovmöllers and lines: layers drawn against two of a variable's
dimensions (or one, for a line) on plain matplotlib axes instead of a map.
The layers' own settings (colormap, levels, norm, colorbar, contour lines)
are drawn by the same code as on the map (map_render._draw_field,
_draw_contour), so they look and behave the same; the axes come from the
Figure tab (map_render.DEFAULT_OPTIONS["section"]). No Qt.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from esdtools.render import map_render as mr
from esdtools.render.defaults import (
    _text_kw, text_part, title_gap, title_side_gap, ylabel_rotation,
)
from esdtools.core import timeline

#: Light and dark figure colors, like the map's (Projection Studio's palette).
_FALLBACK_PAL = {"figure": "#FFFFFF", "label": "#1B2638", "outline": "#5B6576",
                 "grid": "#C9D2DE"}


def _palette(state: Dict[str, Any]) -> Dict[str, str]:
    try:
        from esdtools.core import map_bridge as mb
        _pj, cg = mb.load()
        pal = dict(cg.palette(cg.normalize(state)["content"]))
        pal.setdefault("grid", pal.get("outline", "#C9D2DE"))
        return pal
    except Exception:                          # noqa: BLE001 - no Projection Studio
        return dict(_FALLBACK_PAL)


def kind_of(layers: Sequence[mr.LayerData]) -> str:
    """'map', 'section' or 'line': what the first layer needs."""
    for d in layers:
        return getattr(d, "view", "map")
    return "map"


def y_inverted(layers: Sequence[mr.LayerData], sec: Dict[str, Any]) -> bool:
    mode = sec.get("y_invert", "auto")
    if mode in (True, "yes", "on"):
        return True
    if mode in (False, "no", "off"):
        return False
    for d in layers:
        ax = _value_axis(d)[1]
        if ax is not None:
            # Down (depth, pressure) runs downwards; flipped on the Pre-process
            # page (Coordinates & dimensions), the other way.
            return bool(ax.down) != bool(getattr(ax, "flipped", False))
    return False


def x_inverted(layers: Sequence[mr.LayerData]) -> bool:
    """The x axis runs right to left: its dimension flipped on the Pre-process
    page (Coordinates & dimensions)."""
    for d in layers:
        ax = _value_axis(d)[0]
        if ax is not None:
            return bool(getattr(ax, "flipped", False))
    return False


def _value_axis(d: mr.LayerData):
    """(x axis, y axis) as drawn: a line along a vertical dimension (a
    profile) puts the values along x and the dimension up the y axis."""
    if d.view == "line":
        flip = d.settings.get("values_on", "auto")
        vertical = bool(getattr(d.xaxis, "vertical", False))
        if flip == "x" or (flip == "auto" and vertical):
            return None, d.xaxis
        return d.xaxis, None
    return d.xaxis, d.yaxis


def split_scale(lo: float, hi: float, split: float, low_share: float):
    """(forward, inverse) for a piecewise-linear axis: lo..split takes
    low_share of the axis, split..hi the rest."""
    import numpy as np
    f = min(0.95, max(0.05, float(low_share)))

    def forward(z):
        z = np.asarray(z, dtype=float)
        return np.where(z <= split, f * (z - lo) / (split - lo),
                        f + (1 - f) * (z - split) / (hi - split))

    def inverse(u):
        u = np.asarray(u, dtype=float)
        return np.where(u <= f, lo + u / f * (split - lo),
                        split + (u - f) / (1 - f) * (hi - split))
    return forward, inverse


def split_axis(ax, split, share, top_is_low: bool, color: str = "#888888",
               style: str = "--", width: float = 0.8) -> bool:
    """A stretched vertical axis (Figure tab › Axes › Stretch): the part from
    the top of the plot down to `split` takes `share` of the height (the
    upper 2000 m of an ocean as tall as the 4000 m below them), with a
    dashed line where the stretch changes. Nothing when `split` isn't inside
    the axis. Borrowed: matplotlib's FuncScale ("function" scale)."""
    if split is None:
        return False
    try:
        split = float(split)
        lo, hi = sorted(ax.get_ylim())
    except (TypeError, ValueError):
        return False
    if not lo < split < hi:
        return False
    low_share = float(share) if top_is_low else 1.0 - float(share)
    ax.set_yscale("function", functions=split_scale(lo, hi, split, low_share))
    ax.set_ylim(lo, hi)
    if style:                                  # ("" or None: no line)
        try:
            lw = max(0.1, float(width))
        except (TypeError, ValueError):
            lw = 0.8
        pattern = (0, (4, 3)) if style == "--" else style
        ax.axhline(split, color=color, linewidth=lw, linestyle=pattern, zorder=5)
    return True


def build_figure(state: Dict[str, Any], layers: Sequence[mr.LayerData], width_px: int,
                 height_px: int, dpi: float = 100.0, opts: Optional[Dict[str, Any]] = None,
                 into=None, bars_out: Optional[list] = None):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    opts = mr.options_for(opts)
    sec = opts["section"]
    pal = _palette(state)
    if sec.get("figure_color"):                # Figure tab › Plot background
        pal = dict(pal, figure=sec["figure_color"])
    text = pal["label"]
    if into is not None:                       # a panel of a bigger figure (composer.py)
        fig = into
        fig.set_facecolor(pal["figure"])
    else:
        fig = Figure(figsize=(width_px / dpi, height_px / dpi), dpi=dpi,
                     facecolor=pal["figure"])
        FigureCanvasAgg(fig)
    kind = kind_of(layers)
    layers = [d for d in layers if getattr(d, "view", "map") == kind]

    W_pt, H_pt = width_px / dpi * 72.0, height_px / dpi * 72.0
    tick_pt = _num(sec.get("tick_size"), 9.0, 4.0, 48.0)
    titles = opts.get("titles") or {}
    group = axis_group(sec)
    xpart, ypart = text_part(group, "xlabel", text), text_part(group, "ylabel", text)
    label_pad = _num(sec.get("label_pad"), 4.0, 0.0, 72.0)
    # The vertical axis label's own gap (Figure tab › Axis labels ›
    # Horizontal gap), else the same as the horizontal one's.
    ylabel_pad = label_pad if sec.get("ylabel_pad") is None else \
        _num(sec.get("ylabel_pad"), label_pad, 0.0, 72.0)
    # The titles' band (only as tall as the titles shown, as on a map): the
    # plot keeps its own shape under it when the Shape is set (box_aspect).
    title_h = 8.0
    for loc in ("left", "center", "right"):
        if titles.get(loc):
            part = text_part(titles, loc, text)
            title_h = max(title_h, part["size"] * 1.4 + title_gap(titles) + max(part["dy"], 0))
    # The tick labels and the axis titles, at their sizes and gap.
    ylab_w = ypart["size"] * 1.4 if ylabel_rotation(sec) in (90, 270) else \
        ypart["size"] * 0.6 * 10
    left = (10 + tick_pt * 0.62 * 7 + ylabel_pad + ylab_w + 4) / W_pt
    right = 1.0 - 16 / W_pt
    # A second axis on the right (line layers read on it): room for its
    # numbers and title, as on the left.
    on_right = [d for d in layers if d.kind == "line" and on_right_axis(d)]
    if on_right:
        right = 1.0 - (10 + tick_pt * 0.62 * 7 + ylabel_pad + ypart["size"] * 1.4 + 4) / W_pt
    top = 1.0 - (title_h + 6) / H_pt
    bottom = (8 + tick_pt * 1.4 + label_pad + xpart["size"] * 1.4 + 4) / H_pt
    # bars_out: the colorbars are made but handed back, not placed (and no
    # room kept for them): a multi-panel figure's shared colorbar (composer.py).
    fields = [] if bars_out is not None else [
        d for d in layers if d.kind in ("filled", "gridded") and d.settings.get("colorbar", True)]
    horiz = [d for d in fields if d.settings.get("cbar_orientation", "horizontal") != "vertical"]
    vert = [d for d in fields if d.settings.get("cbar_orientation") == "vertical"]
    if horiz:
        a = sum(mr._cbar_scale(d) * max(0.0, sum(mr.cbar_geometry(d.settings)[1:]))
                for d in horiz)
        t = sum(mr.cbar_text_room(d.settings, "horizontal", d.label) for d in horiz) / H_pt
        bottom = (bottom + a * top + t) / (1.0 + a)
    if vert:
        a = sum(mr._cbar_scale(d) * max(0.0, mr.cbar_geometry(d.settings)[0]
                                         + mr.cbar_geometry(d.settings)[2])
                for d in vert)
        t = sum(mr.cbar_text_room(d.settings, "vertical", d.label) for d in vert) / W_pt
        right = (right + a * left - t) / (1.0 + a)
    bottom, right = min(bottom, 0.6), max(right, left + 0.3)
    top = max(top, bottom + 0.2)
    ax = fig.add_axes([left, bottom, right - left, top - bottom])
    # The Plot page's Shape: the plot's own width : height (its box), the
    # titles, axis titles and colorbars round it, so adding a title doesn't
    # change the plot's shape. Borrowed: matplotlib's Axes.set_box_aspect
    # (https://matplotlib.org/stable/api/_as_gen/matplotlib.axes.Axes.set_box_aspect.html).
    box = opts.get("box_aspect")
    if box:
        try:
            ax.set_box_aspect(float(box))
        except (TypeError, ValueError):
            pass
    ax.set_facecolor(pal.get("background", pal["figure"]) if kind != "line" else pal["figure"])

    bars: List[mr._Bar] = []
    # Each layer's Drawing order (On top, At the bottom, by hand), as on a map.
    from esdtools.render.fields import draw_order
    layers = draw_order(layers)
    ax2 = None
    if on_right:
        # Borrowed: matplotlib's Axes.twinx, a second y axis sharing x
        # (https://matplotlib.org/stable/gallery/subplots_axes_and_figures/two_scales.html).
        ax2 = ax.twinx()
        if box:
            try:
                ax2.set_box_aspect(float(box))
            except (TypeError, ValueError):
                pass
        ax2.patch.set_visible(False)
    for pos, d in enumerate(layers):
        if d.kind in ("filled", "gridded"):
            bar = mr._draw_field(ax, d, None)
            if bar is not None:
                bar.owner = pos
                bars.append(bar)
        elif d.kind == "contour":
            mr._draw_contour(ax, d, None, labels=True)
        elif d.kind == "line":
            _draw_line(ax2 if (ax2 is not None and on_right_axis(d)) else ax, d)

    # The axes: labels, direction, scale, range.
    first = layers[0] if layers else None
    xa, ya = _value_axis(first) if first is not None else (None, None)
    value_label = first.label if first is not None else ""
    from esdtools.render.defaults import is_no_label
    # Empty: the automatic label; {none} (No label): none at all.
    xlabel = "" if is_no_label(sec.get("xlabel")) else (
        sec.get("xlabel") or (auto_label(xa, sec) if xa is not None else value_label))
    ylabel = "" if is_no_label(sec.get("ylabel")) else (
        sec.get("ylabel") or (auto_label(ya, sec) if ya is not None else value_label))
    from esdtools.core.unit_text import shown as shown_units
    units = shown_units(first.units) if first is not None else ""
    _axis_title(fig, ax.set_xlabel(mr.fill_units(xlabel, units), labelpad=label_pad,
                                   **_text_kw(xpart)), xpart)
    _axis_title(fig, ax.set_ylabel(mr.fill_units(ylabel, units), labelpad=ylabel_pad,
                                   rotation=ylabel_rotation(sec),
                                   **_text_kw(ypart)), ypart)
    if ylabel_rotation(sec) == 0:
        ax.yaxis.label.set_horizontalalignment("right")
    if sec.get("y_log"):
        ax.set_yscale("log")
        _plain_log_numbers(ax.yaxis)
    if sec.get("x_log"):
        ax.set_xscale("log")
        _plain_log_numbers(ax.xaxis)
    # The Ranges; on a log axis a bound at or below 0 is left out (the data's
    # own extent there): matplotlib can't show it, and said so on the console.
    def bounds(lo, hi, log):
        def ok(v):
            return v is not None and not (log and float(v) <= 0)
        return (lo if ok(lo) else None), (hi if ok(hi) else None)
    lo, hi = bounds(sec.get("x_min"), sec.get("x_max"), bool(sec.get("x_log")))
    if lo is not None or hi is not None:
        ax.set_xlim(left=lo, right=hi)
    lo, hi = bounds(sec.get("y_min"), sec.get("y_max"), bool(sec.get("y_log")))
    if lo is not None or hi is not None:
        ax.set_ylim(bottom=lo, top=hi)
    top_is_low = y_inverted(layers, sec)
    if not sec.get("y_log") and not (ya is not None and ya.is_time):
        split_axis(ax, sec.get("y_split"), sec.get("y_split_share", 0.5), top_is_low,
                   sec.get("y_split_color") or pal.get("outline", "#888888"),
                   style=sec.get("y_split_style", ""),
                   width=sec.get("y_split_width", 0.8))
    if top_is_low and not ax.yaxis_inverted():
        ax.invert_yaxis()
    if x_inverted(layers) and not ax.xaxis_inverted():
        ax.invert_xaxis()
    ax.tick_params(colors=text, labelsize=tick_pt)
    for spine in ax.spines.values():
        spine.set_edgecolor(pal["outline"])
    if xa is not None and xa.is_time:
        _year_ticks(ax, "x")
    if ya is not None and ya.is_time:
        _year_ticks(ax, "y")
    _tick_steps(ax, sec)
    for which, axis_info in (("x", xa), ("y", ya)):
        _degree_ticks(ax, which, axis_info, sec)
    minor = _tick_marks(ax, sec)
    grid = sec.get("grid", "auto")
    if grid is True or grid in ("on", "yes") or (grid == "auto" and kind == "line"):
        # Over a filled section, light lines on top; under a line plot.
        alpha = sec.get("grid_alpha")
        alpha = float(alpha) if alpha is not None else (0.5 if kind != "line" else 0.8)
        color = sec.get("grid_color") or pal.get("grid", "#C9D2DE")
        width = float(sec.get("grid_width") or 0.5)
        ax.grid(True, which="major", color=color, linewidth=width,
                linestyle=sec.get("grid_style") or "-", alpha=alpha)
        for name, on in minor.items():
            if on:
                # Fainter and thinner at the minor ticks.
                ax.grid(True, which="minor", axis=name, color=color, linewidth=width * 0.6,
                        linestyle=sec.get("grid_style") or "-", alpha=alpha * 0.5)
        ax.set_axisbelow(kind == "line")
    if ax2 is not None:
        _right_axis(ax2, on_right, sec, ypart, ylabel_pad, tick_pt, text, pal, fig)
    if xa is not None and kind in ("line", "section", "hovmoller"):
        # Shaded periods and marked dates along x (Figure tab), behind the data;
        # the range stays as it was (a period outside it doesn't widen it).
        from esdtools.core import line_extras as LE
        _periods_and_dates(ax, sec, LE.axis_time(xa), text, pal, tick_pt)
    if xa is not None and xa.ticks and xa.dim == "path":
        _path_corners(ax, xa.ticks, text, pal, tick_pt)
    if opts.get("marks") and opts.get("show_overlays", True) and kind != "line":
        draw_marks(ax, opts["marks"], text, pal.get("background", pal["figure"]))
    # The legend: the layers' Legend labels (render/legend.py); a line plot
    # of several lines names them by default, as before.
    from esdtools.render import legend as lg
    leg_opts = opts
    if kind == "line" and len(layers) > 1 and lg.settings(opts)["show"] == "auto":
        leg_opts = dict(opts, legend=dict(lg.settings(opts), show="on"))
    lg.draw_legend(ax2 if ax2 is not None else ax, layers, leg_opts, text_color=text,
                         face=pal.get("background", pal["figure"]),
                         edge=pal.get("outline", "#C9D2DE"))

    # The titles as on a map: each its own size, weight, slant, font and color
    # (⚙ Titles), the Gap above the plot, and a nudge.
    from matplotlib.transforms import ScaledTranslation
    for loc in ("left", "center", "right"):
        if titles.get(loc):
            part = text_part(titles, loc, text)
            words = timeline.fill(titles[loc], mr._frame_words(opts, layers))
            t = ax.set_title(words, loc=loc, y=1.0, pad=title_gap(titles) + part["dy"],
                             **_text_kw(part))
            dx = part["dx"] + title_side_gap(titles, loc)      # (Horizontal gap)
            if dx:
                t.set_transform(t.get_transform() + ScaledTranslation(
                    dx / 72.0, 0.0, fig.dpi_scale_trans))
    if bars_out is not None:
        bars_out.extend(bars)
        bars = []
    if bars:
        ax.apply_aspect()
        pos = ax.get_position()
        below = (tick_pt * 1.4 + label_pad + xpart["size"] * 1.4 + 4) / H_pt
        mr._place_colorbars(fig, pos, bars, pal, below, 6 / W_pt)
    fig._cp_section = {"xscale": ax.get_xscale(), "yscale": ax.get_yscale()}
    return fig


#: Find extremes' markers on a Section or Hovmöller (as on a map:
#: Overlays' FIND_LOOK): maxima red triangles, minima blue ones.
MARK_LOOK = {"max": ("^", "#E4572E"), "min": ("v", "#2E6FE4")}


def draw_marks(ax, marks, text_color: str = "#1B2638", halo: str = "#FFFFFF") -> None:
    """The extremes found on this plot (Overlays › Find extremes): a marker
    at each, and its label (the value) beside it."""
    import matplotlib.patheffects as pe
    for m in marks or []:
        try:
            x, y = float(m["x"]), float(m["y"])
        except (KeyError, TypeError, ValueError):
            continue
        marker, color = MARK_LOOK.get(m.get("kind"), MARK_LOOK["max"])
        ax.plot([x], [y], linestyle="none", marker=marker, markersize=9, color=color,
                markeredgecolor="#FFFFFF", markeredgewidth=1.0, zorder=15, clip_on=True)
        if m.get("label"):
            ax.annotate(str(m["label"]), (x, y), xytext=(7, 5), textcoords="offset points",
                        fontsize=8, color=text_color, zorder=16, annotation_clip=True,
                        path_effects=[pe.withStroke(linewidth=2.5, foreground=halo)])


def _num(value, default: float, lo: float, hi: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v)) if np.isfinite(v) else default


def axis_group(sec: Dict[str, Any]) -> Dict[str, Any]:
    """The Figure tab's axis titles as defaults.text_part reads them: the
    shared size and weight ("label_size", "label_weight") and each title's own
    (⚙ Axis titles: "xlabel_size", "ylabel_dx", ...)."""
    return {**sec, "size": _num(sec.get("label_size"), 10.0, 4.0, 48.0),
            "weight": sec.get("label_weight") or "normal",
            "style": sec.get("label_style") or "normal",
            "color": sec.get("label_color")}


def _axis_title(fig, label, part: Dict[str, Any]) -> None:
    """An axis title nudged by its ⚙ Axis titles dx, dy (points)."""
    if part["dx"] or part["dy"]:
        from matplotlib.transforms import ScaledTranslation
        label.set_transform(label.get_transform() + ScaledTranslation(
            part["dx"] / 72.0, part["dy"] / 72.0, fig.dpi_scale_trans))


def line_style(s) -> dict:
    """matplotlib's plot() keywords for a line layer's settings: a line, its
    markers alone (series "markers") or both; the markers' size, fill and
    edge."""
    series = s.get("series", "line")
    color = s.get("color", "#1B2638")
    marker = s.get("marker") or ("o" if series in ("markers", "both") else None)
    kw = dict(color=color, linewidth=float(s.get("linewidth", 1.6)),
              linestyle="none" if series == "markers" else s.get("linestyle", "-"),
              alpha=float(s.get("alpha", 1.0)), marker=marker)
    if marker:
        edge = s.get("marker_edge")
        kw.update(markersize=float(s.get("markersize", 5.0) or 5.0),
                  markerfacecolor=s.get("marker_color") or color,
                  markeredgecolor=edge if edge and edge != "none" else "none",
                  markeredgewidth=float(s.get("marker_edge_width", 0.8) or 0.0)
                  if edge and edge != "none" else 0.0)
    return kw


def error_style(s) -> dict:
    """A line's error bars' look (Error bars card): bars, a shaded band or
    both, their color (the line's unless set), the band's opacity, the caps."""
    style = s.get("err_style") if s.get("err_style") in ("bars", "band", "both") else "band"
    try:
        alpha = max(0.02, min(1.0, float(s.get("err_alpha", 0.25))))
    except (TypeError, ValueError):
        alpha = 0.25
    if s.get("_ghost"):
        alpha = 0.0                         # (Swipe compare's other side: not seen)
    try:
        caps = max(0.0, min(12.0, float(s.get("err_capsize", 3.0))))
    except (TypeError, ValueError):
        caps = 3.0
    try:
        width = max(0.4, 0.75 * float(s.get("linewidth", 1.6)))
    except (TypeError, ValueError):
        width = 1.2
    return {"style": style, "color": s.get("err_color") or s.get("color") or "#1B2638",
            "alpha": alpha, "caps": caps, "width": width}


def _draw_error(ax, d: mr.LayerData, x, y, profile: bool) -> None:
    """The line's error (d.err: low and high along it): a shaded band under
    the line, and/or a bar at each value."""
    lo, hi = (np.asarray(a, float) for a in d.err)
    st = error_style(d.settings)
    if st["style"] in ("band", "both"):
        fill = ax.fill_betweenx if profile else ax.fill_between
        fill(x, lo, hi, color=st["color"], alpha=st["alpha"], linewidth=0, zorder=1.5)
    if st["style"] in ("bars", "both"):
        spread = np.vstack([np.clip(y - lo, 0, None), np.clip(hi - y, 0, None)])
        kw = dict(fmt="none", ecolor=st["color"], elinewidth=st["width"],
                  capsize=st["caps"], capthick=st["width"], zorder=1.8,
                  alpha=float(d.settings.get("alpha", 1.0)))
        if profile:
            ax.errorbar(y, x, xerr=spread, **kw)
        else:
            ax.errorbar(x, y, yerr=spread, **kw)


def _draw_line(ax, d: mr.LayerData):
    s = d.settings
    x = np.asarray(d.lon, float)
    y = np.asarray(d.z, float)
    kw = line_style(s)
    kw["label"] = d.name
    xa, _ya = _value_axis(d)
    if getattr(d, "err", None) is not None:
        try:
            _draw_error(ax, d, x, y, profile=xa is None)
        except Exception:                      # noqa: BLE001 - the line itself is drawn
            import traceback
            traceback.print_exc()
    if xa is None:                         # a profile: values along x
        ax.plot(y, x, **kw)
    else:
        ax.plot(x, y, **kw)
        t = trend_of(d)
        if t is not None:
            # The trend: dashed, in the line's color, over the span fitted.
            xs = np.array([t.start, t.stop])
            ax.plot(xs, t.at(xs), color=kw.get("color", "#1B2638"), linestyle=(0, (5, 3)),
                    linewidth=max(1.0, 0.9 * float(kw.get("linewidth", 1.6))),
                    alpha=float(s.get("alpha", 1.0)), zorder=kw.get("zorder", 2) + 0.1)


def on_right_axis(d) -> bool:
    """A line read on the second (right) axis (its Trend & y axis card)."""
    return (getattr(d, "settings", None) or {}).get("y_axis") == "right" and \
        getattr(d, "kind", "") == "line" and _value_axis(d)[0] is not None


def trend_of(d):
    """A line's trend (core/line_extras.Trend) as its Trend card sets it, or None."""
    from esdtools.core import line_extras as LE
    s = getattr(d, "settings", None) or {}
    if s.get("trend", "off") != "linear" or getattr(d, "kind", "") != "line":
        return None
    xa, _ya = _value_axis(d)
    if xa is None or d.z is None:
        return None
    time = LE.axis_time(xa)
    return LE.fit(d.lon, d.z, LE.when(s.get("trend_from", ""), time),
                  LE.when(s.get("trend_to", ""), time, end=True))


def trend_words(d) -> str:
    """"+0.19 °C per decade" for a line's trend, or ""."""
    from esdtools.core import line_extras as LE
    from esdtools.core.unit_text import shown as shown_units
    t = trend_of(d)
    if t is None:
        return ""
    xa, _ya = _value_axis(d)
    return LE.words(t, shown_units(getattr(d, "units", "") or ""),
                    LE.axis_time(xa))


def _right_axis(ax2, layers, sec, ypart, pad, tick_pt, text, pal, fig) -> None:
    """The second axis: its title (Figure tab, else the first layer on it,
    with units), numbers and frame in the plot's colors."""
    from esdtools.core.unit_text import shown as shown_units
    from esdtools.render.defaults import is_no_label
    first = layers[0]
    label = "" if is_no_label(sec.get("y2label")) else (
        sec.get("y2label") or first.label or first.name)
    t = ax2.set_ylabel(mr.fill_units(label, shown_units(first.units)), labelpad=pad,
                       rotation=270, va="bottom", **_text_kw(ypart))
    _axis_title(fig, t, ypart)
    ax2.tick_params(colors=text, labelsize=tick_pt)
    for spine in ax2.spines.values():
        spine.set_edgecolor(pal["outline"])


def _periods_and_dates(ax, sec, time: bool, text: str, pal, tick_pt: float) -> None:
    """The Figure tab's shaded periods and marked dates (core/line_extras)."""
    import matplotlib.patheffects as pe
    from matplotlib.transforms import blended_transform_factory
    from esdtools.core import line_extras as LE
    spans, _bad = LE.periods(sec.get("periods_text", ""), time)
    dates, _bad2 = LE.marks(sec.get("dates_text", ""), time)
    if not spans and not dates:
        return
    xlim = ax.get_xlim()
    lo, hi = min(xlim), max(xlim)
    where = blended_transform_factory(ax.transData, ax.transAxes)
    halo = [pe.withStroke(linewidth=2.5, foreground=pal.get("figure", "#FFFFFF"))]
    size = max(6.0, 0.9 * tick_pt)
    shade = sec.get("period_color") or pal.get("outline", "#8A94A6")
    for p in spans:
        if p.stop < lo or p.start > hi:
            continue
        ax.axvspan(max(p.start, lo), min(p.stop, hi), color=shade, alpha=0.16, linewidth=0,
                   zorder=0.3)
        if p.label:
            mid = (max(p.start, lo) + min(p.stop, hi)) / 2
            ax.text(mid, 0.985, p.label, transform=where, ha="center", va="top",
                    fontsize=size, color=text, zorder=6, path_effects=halo, clip_on=True)
    line = sec.get("date_color") or pal.get("outline", "#5B6472")
    for m in dates:
        if not lo <= m.at <= hi:
            continue
        ax.axvline(m.at, color=line, linestyle=(0, (4, 3)), linewidth=0.9, zorder=1.2)
        if m.label:
            ax.text(m.at, 0.975, m.label + " ", transform=where, rotation=90, ha="right",
                    va="top", fontsize=size, color=text, zorder=6, path_effects=halo,
                    clip_on=True)
    ax.set_xlim(xlim)


def _path_corners(ax, ticks, text, pal, size) -> None:
    """A Section along a path: each corner named just inside the top of the
    plot (left- and right-aligned at the ends, so nothing is cut off), with a
    faint line down at each corner between the ends."""
    pos = [float(k) for k, _w in ticks]
    words = [str(w) for _k, w in ticks]
    lo, hi = min(pos), max(pos)
    for k, w in zip(pos, words, strict=True):
        if lo < k < hi:
            ax.axvline(k, color=pal.get("outline", "#444444"), lw=0.6, ls=(0, (3, 3)),
                       alpha=0.6, zorder=5)
        ha = "left" if k == lo else "right" if k == hi else "center"
        ax.text(k, 0.985, f" {w} " if ha == "center" else w, transform=ax.get_xaxis_transform(),
                ha=ha, va="top", fontsize=max(float(size) - 1.0, 6.0), color=text, zorder=6,
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.75))


def tick_value(sec: Dict[str, Any], key: str, axis: str):
    """⚙ Ticks: the horizontal axis' `key`, or the vertical one's (its own,
    "y_" + key, when set; else the horizontal one's)."""
    if axis == "y":
        own = sec.get(f"y_{key}")
        if own is not None:
            return own
    return sec.get(key)


def _tick_marks(ax, sec: Dict[str, Any]) -> Dict[str, bool]:
    """⚙ Ticks (tools/plotter/section_ticks.py), each axis on its own: the
    marks' direction, size, the top or right side, and minor ticks (the
    vertical axis' "y_" values, else the horizontal one's). Returns
    {"x": .., "y": ..}: whether that axis has grid lines at its minor ticks.
    Borrowed: matplotlib's tick_params and AutoMinorLocator
    (https://matplotlib.org/stable/api/ticker_api.html#matplotlib.ticker.AutoMinorLocator)."""
    from matplotlib.ticker import AutoMinorLocator, NullLocator
    out: Dict[str, bool] = {}
    for name, axis, scale, side, side_key in (
            ("x", ax.xaxis, ax.get_xscale(), "top", "ticks_top"),
            ("y", ax.yaxis, ax.get_yscale(), "right", "ticks_right")):
        def get(key):
            return tick_value(sec, key, name)
        direction = get("tick_dir") if get("tick_dir") in ("out", "in", "inout") else "out"
        kw = {"direction": direction, side: bool(sec.get(side_key))}
        for key, word in (("tick_length", "length"), ("tick_width", "width")):
            if get(key) is not None:
                kw[word] = _num(get(key), 0.0, 0.0, 30.0)
        ax.tick_params(axis=name, which="both", **kw)
        minor = get("minor") or "off"
        # A stretched axis ("function": split_axis) is even in its values
        # between the numbered ticks too: minor ticks as on a linear one.
        even = scale in ("linear", "function")
        if minor == "off" or not even:
            if even:
                axis.set_minor_locator(NullLocator())
        else:
            n = int(_num(get("minor_n"), 4, 1, 20)) if minor == "count" else None
            axis.set_minor_locator(AutoMinorLocator(n + 1 if n else None))
        if minor != "off":
            mkw = {"direction": direction, side: kw[side]}
            if get("minor_length") is not None:
                mkw["length"] = _num(get("minor_length"), 2.0, 0.0, 30.0)
            ax.tick_params(axis=name, which="minor", **mkw)
        out[name] = minor != "off" and bool(get("grid_minor"))
    return out


def _plain_log_numbers(axis) -> None:
    """A log axis' numbers as plain numbers (1000, 500, 100 hPa), not powers
    of ten (10³), with every tick the Figure tab lists (y_at) numbered, not
    only the powers of ten; the unnumbered minor ticks stay as marks.
    Borrowed: matplotlib.ticker.FuncFormatter and NullFormatter
    (https://matplotlib.org/stable/api/ticker_api.html)."""
    from matplotlib.ticker import FuncFormatter, NullFormatter
    axis.set_major_formatter(FuncFormatter(lambda v, _pos: f"{v:g}"))
    axis.set_minor_formatter(NullFormatter())


def _tick_steps(ax, sec: Dict[str, Any]) -> None:
    """The Figure tab's grid lines (and ticks): at the values listed in x_at
    / y_at; or every x_step along the horizontal axis, every y_step up the
    vertical, counted from x_from / y_from (0 when empty), in the axes' own
    units (a time axis: years). A step not on a log axis, nor so close
    they'd be thousands.
    Borrowed: matplotlib.ticker.FixedLocator and MultipleLocator(base, offset)
    (https://matplotlib.org/stable/api/ticker_api.html)."""
    from matplotlib.ticker import FixedLocator, MultipleLocator
    for which in ("x", "y"):
        axis = ax.xaxis if which == "x" else ax.yaxis
        at = [v for v in (sec.get(f"{which}_at") or []) if _finite(v)]
        if at:
            axis.set_major_locator(FixedLocator(sorted(float(v) for v in at)))
            continue
        try:
            step = float(sec.get(f"{which}_step") or 0.0)
            start = float(sec.get(f"{which}_from") or 0.0)
        except (TypeError, ValueError):
            continue
        if step <= 0 or (ax.get_xscale() if which == "x" else ax.get_yscale()) not in (
                "linear", "function"):
            continue
        lo, hi = ax.get_xlim() if which == "x" else ax.get_ylim()
        if abs(hi - lo) / step > 200:
            continue                           # (a step too small for this range)
        try:
            locator = MultipleLocator(step, start % step)
        except TypeError:                      # (matplotlib before 3.8: no offset)
            locator = MultipleLocator(step)
        axis.set_major_locator(locator)


def degree_format(axis_info, sec: Dict[str, Any]) -> str:
    """How a latitude or longitude axis' numbers read (Figure tab › ⚙ Axis
    labels): "ns" (30°S) or "signed" (-30); "ew" (120°W) or "360" (240);
    "" for any other axis."""
    geo = getattr(axis_info, "geo", "") if axis_info is not None else ""
    if geo == "lat":
        return "ns" if sec.get("label_lat_format") == "ns" else "signed"
    if geo == "lon":
        return "ew" if sec.get("label_lon_format") == "ew" else "360"
    return ""


def degree_text(value: float, form: str) -> str:
    """One tick's number: 30°S, 0°, 30°N ("ns"); 120°W, 0°, 60°E, 180° ("ew");
    240 ("360", the longitude from 0 to 360); -30 ("signed")."""
    v = round(float(value), 6)
    if form == "ns":
        return "0°" if v == 0 else f"{abs(v):g}°{'N' if v > 0 else 'S'}"
    if form == "ew":
        w = (v + 180.0) % 360.0 - 180.0       # (-180, 180]
        if w == -180.0:
            w = 180.0
        if w == 0 or w == 180.0:
            return f"{abs(w):g}°"
        return f"{abs(w):g}°{'E' if w > 0 else 'W'}"
    if form == "360":
        return f"{round(v % 360.0, 6):g}"
    return f"{v:g}"


def auto_label(axis_info, sec: Dict[str, Any]) -> str:
    """The automatic axis label: the dimension's name and units, without the
    units ("(°N)", "(°E)") when the numbers carry them (30°S, 120°W)."""
    label = str(getattr(axis_info, "label", "") or "")
    if degree_format(axis_info, sec) in ("ns", "ew"):
        for tail in (" (°N)", " (°E)"):
            if label.endswith(tail):
                return label[: -len(tail)]
    return label


def _degree_ticks(ax, which: str, axis_info, sec: Dict[str, Any]) -> None:
    """A latitude or longitude axis' numbers as ⚙ Axis labels sets them.
    Borrowed: matplotlib.ticker.FuncFormatter
    (https://matplotlib.org/stable/api/ticker_api.html)."""
    form = degree_format(axis_info, sec)
    if form in ("", "signed"):
        return                                 # (matplotlib's numbers, as before)
    from matplotlib.ticker import FuncFormatter
    axis = ax.xaxis if which == "x" else ax.yaxis
    axis.set_major_formatter(FuncFormatter(lambda v, _p: degree_text(v, form)))


def _finite(v) -> bool:
    try:
        return bool(np.isfinite(float(v)))
    except (TypeError, ValueError):
        return False


def _year_ticks(ax, which: str):
    """Decimal-year time axes labelled by year (or year-month when short)."""
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    axis = ax.xaxis if which == "x" else ax.yaxis
    lo, hi = (ax.get_xlim() if which == "x" else ax.get_ylim())
    span = abs(hi - lo)

    def fmt(v, _p):
        year = int(np.floor(v))
        if span > 4:
            return f"{year}"
        month = int((v - year) * 12) + 1
        return f"{year}-{min(month, 12):02d}"
    axis.set_major_locator(MaxNLocator(nbins=8, integer=span > 4))
    axis.set_major_formatter(FuncFormatter(fmt))


def probe(d: mr.LayerData, x: float, y: float):
    """(value, index, where-text) of the point nearest (x, y) on a Section
    (in the axes' own values), or None."""
    xs = np.asarray(d.lon, float)
    if d.view == "line":
        xa, _ya = _value_axis(d)
        along = y if xa is None else x
        if xs.size == 0:
            return None
        i = int(np.nanargmin(np.abs(xs - along)))
        return float(np.asarray(d.z)[i]), (i,), f"{xs[i]:.4g}"
    ys = np.asarray(d.lat, float)
    if xs.size == 0 or ys.size == 0:
        return None
    i = int(np.nanargmin(np.abs(xs - x)))
    j = int(np.nanargmin(np.abs(ys - y)))
    return float(np.asarray(d.z)[j, i]), (j, i), f"{xs[i]:.4g}, {ys[j]:.4g}"
